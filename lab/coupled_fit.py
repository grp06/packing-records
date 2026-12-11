"""Joint cell assignment and motion. Validation needs only the standard library.

Use a fresh serial worker for numerical replay because HiGHS shares a
scheduler across calls. A positive noise scale perturbs the objective
with seeded Gaussian coefficients. Otherwise the seed has no effect.

Polygon predictions use side length. Disk predictions use radius.
The cover lists triples of input cells in output order, followed by the
two arm signs. Number cells from zero within the concatenation of elbow,
first arm and second arm for each input piece. Steps count correction LPs.
Iterations sums their reported simplex counts. Nodes records reported
MIP nodes, or zero if no count is available. Status 1 includes HiGHS
solution limits, which some SciPy versions report under code 4.
"""

import math
from fractions import Fraction
from itertools import combinations

from . import spin_check as ck

DEFAULTS = {
    "r": 0.04,
    "a": 0.04,
    "tol": 0.05,
    "limit": 100,
    "penalty": 0.0001,
    "fixed": False,
    "noise": 0.0,
    "correction": 0.025,
    "steps": 80,
    "force": False,
    "offset": None,
}
RANGES = {
    "r": (0.005, 0.20),
    "a": (0.005, 0.15),
    "tol": (0.005, 0.25),
    "limit": (1, 300),
    "penalty": (0, 0.02),
    "noise": (0, 0.001),
    "correction": (0.001, 0.08),
    "steps": (0, 160),
    "offset": (-0.15, 0.15),
}
MAX_ITER = 12000
NO_SOLUTION = {1: "no_incumbent", 2: "infeasible", 3: "unbounded", 4: "solver_error"}
FAILURES = set(NO_SOLUTION.values()) | {
    "invalid_cover",
    "numerical_failure",
    "invalid_candidate",
}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def number(v):
    return type(v) is int or (type(v) is float and math.isfinite(v))


POLYGON_DEFAULTS = dict(
    DEFAULTS,
    r=0.065,
    a=0.065,
    tol=0.10,
    penalty=-0.000025,
    noise=0.00005,
    correction=0.035,
    steps=90,
    limit=36,
    overlap=35.0,
)
POLYGON_RANGES = dict(RANGES, penalty=(-0.001, 0.001), overlap=(5, 100))


def normalize(rule, polygon=False):
    """Fill defaults and reject ambiguous or unbounded solver requests."""
    defaults = POLYGON_DEFAULTS if polygon else DEFAULTS
    need(type(rule) is dict and rule.keys() <= defaults.keys(), "coupled rule fields")
    q = dict(defaults, **rule)
    need(not polygon or q["offset"] is None, "polygon orientation is fixed")
    ranges = POLYGON_RANGES if polygon else RANGES
    for k, (lo, hi) in ranges.items():
        v = q[k]
        if k == "offset" and v is None:
            continue
        integer = k in ("limit", "steps")
        need(
            (type(v) is int if integer else number(v)) and lo <= v <= hi, "coupled " + k
        )
        if not integer:
            q[k] = float(v)
    need(
        type(q["fixed"]) is type(q["force"]) is bool
        and not (q["fixed"] and q["force"]),
        "coupled grouping flags",
    )
    return q


def wrap(angle):
    return angle - round(angle / (math.pi / 2)) * (math.pi / 2)


def prepare(w, q):
    """Reconstruct cell numbering, chart and candidate menu without a solver."""
    x = [
        [i / w["d"], j / w["d"], 2 * math.atan(float(Fraction(t)))]
        for i, j, h, k, t in w["pieces"]
    ]
    signs = [row[2:4] for row in w["pieces"]]
    if q["offset"] is not None:
        a = [4 * t for _, _, t in x]
        shift = (
            q["offset"]
            - math.atan2(math.fsum(map(math.sin, a)), math.fsum(map(math.cos, a))) / 4
        )
        c, b = math.cos(shift), math.sin(shift)
        x = [[c * i - b * j, b * i + c * j, t + shift] for i, j, t in x]
    # The common chart uses absolute small angles about the coordinate axes.
    # For general orientations use one chart at each cell's actual frame.
    axial = not w["m"] and max(abs(t) for _, _, t in x) <= min(q["a"], q["tol"])
    X = []
    theta = []
    U = []
    old = set()
    for n, ((i, j, t), (h, k)) in enumerate(zip(x, signs)):
        c, b = math.cos(t), math.sin(t)
        X.extend([(i, j), (i + h * c, j + h * b), (i - k * b, j + k * c)])
        theta.extend([0.0 if axial else t] * 3)
        U.extend([((1.0, 0.0), (0.0, 1.0)) if axial else ((c, b), (-b, c))] * 3)
        old.add((3 * n, 3 * n + 1, 3 * n + 2, h, k))
    P = []
    if q["fixed"]:
        P = sorted(old)
    else:
        tol = q["tol"]
        for i, (x0, y0) in enumerate(X):
            H, V = [], []
            (c, b), _ = U[i]
            for j, (x1, y1) in enumerate(X):
                dx, dy = x1 - x0, y1 - y0
                if (
                    abs(dx) > 2
                    or abs(dy) > 2
                    or abs(wrap(theta[j] - theta[i])) > 2 * q["a"] + 1e-12
                ):
                    continue
                u, v = c * dx + b * dy, c * dy - b * dx
                if max(abs(abs(u) - 1), abs(v)) <= tol:
                    H.append((j, 1 if u > 0 else -1))
                if max(abs(u), abs(abs(v) - 1)) <= tol:
                    V.append((j, 1 if v > 0 else -1))
            P.extend((i, j, k, h, v) for j, h in H for k, v in V)
        # Keep the original assignment even at an exact tolerance boundary.
        if not old.issubset(P):
            P = sorted(set(P) | old)
    return x, signs, X, theta, U, axial, P, old


def supported(menu, old, cells, max_nodes=120000, max_covers=2000):
    """Keep only groups occurring in a complete cover when enumeration finishes.

    On either limit return the entire original menu. A partial traversal
    could otherwise erase the starting layout or bias the search order.
    """
    choices = [[] for _ in range(cells)]
    for t in menu:
        mask = sum(1 << i for i in t[:3])
        for i in t[:3]:
            choices[i].append((mask, t))
    used = set()
    nodes = covers = 0

    def visit(left, path):
        nonlocal nodes, covers
        if nodes >= max_nodes or covers >= max_covers:
            return False
        nodes += 1
        if not left:
            covers += 1
            used.update(path)
            return True
        few = None
        bits = left
        while bits:
            bit = bits & -bits
            bits ^= bit
            options = [
                (b, t) for b, t in choices[bit.bit_length() - 1] if b & left == b
            ]
            if not options:
                return True
            if few is None or len(options) < len(few):
                few = options
                if len(few) == 1:
                    break
        return all(visit(left ^ b, path + [t]) for b, t in few)

    complete = visit((1 << cells) - 1, [])
    if complete:
        need(old <= used, "lost original cover")
    kept = [t for t in menu if t in used] if complete else menu
    return kept, dict(
        generated=len(menu), nodes=nodes, covers=covers if complete else None
    )


def measure(w):
    m, n, _ = ck.parse(w)
    need((22 if m else 24) <= n <= 50, "coupled piece count")
    return ck.measure(w)


def empty(before, polygon=False):
    return {
        **({"enumeration": None} if polygon else {}),
        "status": "failed",
        "reason": "numerical_failure",
        "tiles": 0,
        "corners": 0,
        "nodes": 0,
        "milp_status": None,
        "dual": None,
        "same": None,
        "pred": None,
        "objective": None,
        "chosen": [],
        "steps": 0,
        "iterations": 0,
        "before": str(before),
        "candidate": None,
    }


def outcome(score, before, polygon=False):
    return (
        "strict_gain"
        if score < before
        else (
            "same_score"
            if score == before
            else ("larger_side" if polygon else "larger_radius")
        )
    )


def checked(w, rule, result):
    polygon = bool(w["m"])
    q = normalize(rule, polygon)
    before = measure(w)
    n = w["count"]
    need(type(result) is dict and set(result) == {"w", "diagnostics"}, "coupled result")
    v, d = result["w"], result["diagnostics"]
    need(
        type(d) is dict and d.keys() == empty(before, polygon).keys(),
        "coupled diagnostics",
    )
    need(d["before"] == str(before), "coupled start")
    limits = {
        "tiles": 3 * n * (3 * n - 1) * (3 * n - 2),
        "corners": math.comb(3 * n, 2),
        "nodes": q["limit"],
        "steps": q["steps"],
        "iterations": MAX_ITER * q["steps"],
    }
    for k, hi in limits.items():
        need(type(d[k]) is int and 0 <= d[k] <= hi, "coupled " + k)
    need(d["iterations"] <= MAX_ITER * d["steps"], "coupled correction work")
    need(d["tiles"] or not d["corners"], "coupled unused choices")
    st = d["milp_status"]
    need(st is None or (type(st) is int and st in range(5)), "coupled solver status")
    for k in ("dual", "objective", "pred"):
        need(d[k] is None or (number(d[k]) and abs(d[k]) < 1e100), "coupled " + k)
    if st is None:
        need(d["nodes"] == 0 and d["dual"] is None, "coupled unused solver")
    else:
        need(d["tiles"] >= n, "coupled solver options")
    if polygon and not d["tiles"]:
        need(d["enumeration"] is None, "unused polygon menu")
    if d["tiles"]:
        _, _, X, _, _, axial, menu, old = prepare(w, q)
        if polygon:
            from .base import dump

            menu, counts = supported(menu, old, len(X))
            need(dump(d["enumeration"]) == dump(counts), "polygon cover enumeration")
        if axial and st is not None:
            corners = sum(
                1
                for (x, y), (u, v) in combinations(X, 2)
                if max(abs(x - u), abs(y - v)) <= 1 + 2 * q["r"] + 1.5 * q["a"]
                and min(abs(x - u), abs(y - v)) > 1 - 2 * q["r"] - 1.5 * q["a"]
            )
            need(d["corners"] == corners, "coupled axial corner count")
        need(len(menu) == d["tiles"], "coupled menu size")
    chosen = d["chosen"]
    need(type(chosen) is list, "coupled choices")
    if chosen:
        need(
            len(chosen) == n
            and st in (0, 1)
            and d["pred"] is not None
            and d["objective"] is not None,
            "coupled solution",
        )
        start = float(before) if polygon else math.sqrt(before)
        low, high = (-0.6, 0.6) if polygon else (-0.2, 0.1)
        need(
            start + low - 0.00001 <= d["pred"] <= start + high + 0.00001,
            "coupled prediction",
        )
        if d["dual"] is not None:
            need(
                d["dual"] <= d["objective"] + 1e-5 * (1 + abs(d["objective"])),
                "coupled objective bound",
            )
        seen = []
        for row in chosen:
            need(
                type(row) is list
                and len(row) == 5
                and all(type(j) is int for j in row)
                and row[3] in (-1, 1)
                and row[4] in (-1, 1),
                "coupled group",
            )
            seen.extend(row[:3])
        need(
            sorted(seen) == list(range(3 * n)) and chosen == sorted(chosen),
            "coupled cover",
        )
        need(set(map(tuple, chosen)).issubset(menu), "coupled group outside menu")
        same = len(old.intersection(map(tuple, chosen)))
        need(
            type(d["same"]) is int and d["same"] == same and d["tiles"] >= 2 * n - same,
            "coupled original groups",
        )
        if not q["noise"]:
            objective = (
                d["pred"] - start + q["penalty"] * (n - same) / (1 if polygon else n)
            )
            need(
                abs(d["objective"] - objective) <= 1e-5 + 4 * math.ulp(start),
                "coupled objective",
            )
        need(
            (not q["fixed"] or same == n) and (not q["force"] or same < n),
            "coupled requested groups",
        )
    else:
        need(
            d["same"] is d["pred"] is d["objective"] is None and not d["steps"],
            "coupled absent cover",
        )
    if d["status"] == "failed":
        need(
            d["reason"] in FAILURES and d["candidate"] is None and v == w,
            "coupled failure",
        )
        # Python equality alone would equate bool and int inside a copied layout.
        ck.parse(v)
        if d["reason"] in NO_SOLUTION.values():
            need(
                d["reason"] == NO_SOLUTION.get(st) and not chosen, "coupled no solution"
            )
        if d["reason"] == "numerical_failure":
            need(st is None or bool(chosen), "coupled numerical failure")
        if d["reason"] == "invalid_cover":
            need(st in (0, 1) and not chosen, "coupled discarded cover")
        if d["reason"] == "invalid_candidate":
            need(bool(chosen), "coupled discarded candidate")
        return
    need(bool(chosen) and v["count"] == n, "coupled returned grouping")
    need(v["m"] == w["m"] and v["rotation"] == w["rotation"], "changed container")
    score = measure(v)
    need(
        all(r[3:] == p[2:4] for r, p in zip(chosen, v["pieces"])),
        "coupled returned signs",
    )
    reason = outcome(score, before, polygon)
    need(
        d["status"] == ("improved" if score < before else "other")
        and d["reason"] == reason
        and d["candidate"] == str(score),
        "coupled score",
    )


def check(w, rule, result):
    """Check geometry and trace consistency. Re-run fit to verify the numerical path."""
    try:
        checked(w, rule, result)
    except (KeyError, TypeError, IndexError, ArithmeticError) as exc:
        raise ValueError("malformed coupled result") from exc


def fit(w, rule, seed):
    """Return a verified proposal even on a loss. On failure return the input."""
    polygon = bool(w["m"])
    q = normalize(rule, polygon)
    need(type(seed) is int, "coupled seed")
    before = measure(w)
    if polygon:
        from . import coupled_polygon as motion
    else:
        from . import coupled_motion as motion

    d = empty(before, polygon)
    result = {"w": w, "diagnostics": d}
    try:
        v = motion.propose(w, q, seed % (2**64), d)
    except (ArithmeticError, ValueError):
        v = None
    if v is not None:
        try:
            score, _ = ck.verify(v)
        except (ValueError, ArithmeticError):
            d["reason"] = "invalid_candidate"
        else:
            result["w"] = v
            d.update(
                candidate=str(score),
                status="improved" if score < before else "other",
                reason=outcome(score, before, polygon),
            )
    check(w, q, result)
    return result
