"""One joint move, then a timed choice of stalls. Both queues use the same solver."""

from __future__ import annotations

import math
import random
import warnings
from fractions import Fraction as F
from time import process_time_ns as clock
from typing import TypedDict

from .base import DISKS, require, split
from .catalog import weight
from .planner import pick_target

UNIT = 10**16
MARGIN = UNIT // 10**10
ARMS = ("current", "neighbors")


class Row(TypedDict):
    key: str
    bar: str
    points: list[list[int]]
    height: int
    known: bool
    source: str


def threshold(row: Row) -> int:
    # Passing the floor is strictly better by more than 10^-10, even at exact ties.
    return math.floor(F(row["bar"]) * UNIT) + MARGIN + 1


def ratios(row: Row) -> tuple[tuple[int, int], ...]:
    n = len(row["points"])
    if row["height"]:
        require(1 <= row["height"] <= 10, "bad box")
        return ((1, 1),) * n
    f, _, _, count = split(row["key"])
    require(f in DISKS and n == count, "wrong disk family or count")
    return weight(f, n)


def nearby(points, size):
    """Cells enclose the largest possible pair cutoff, including across zero."""
    cells = {}
    for i, (x, y) in enumerate(points):
        a, b = x // size, y // size
        for u in (a - 1, a, a + 1):
            for v in (b - 1, b, b + 1):
                for j in cells.get((u, v), ()):
                    h, k = points[j]
                    yield i, j, (x - h) ** 2 + (y - k) ** 2
        cells.setdefault((a, b), []).append(i)


def closer(d2: int, a: tuple[int, int], b: tuple[int, int], p: int, q: int) -> bool:
    """Is distance strictly below (p/q) times the sum of the two radius factors?"""
    i, j = a
    k, l = b
    if a == b:
        return d2 * q * q * j < 4 * p * p * i
    t = d2 * q * q * j * l - p * p * (i * l + k * j)
    return t < 0 or t * t < 4 * p**4 * i * k * j * l


def fits(row: Row, points: list[list[int]], radius: int) -> bool:
    """Exact circle-wall and circle-circle tests. Integer centers, rational squared radii."""
    require(
        type(radius) is int
        and radius > 0
        and len(row["points"]) == len(points) >= 2
        and all(len(z) == 2 and all(type(x) is int for x in z) for z in points),
        "invalid coordinates",
    )
    w = ratios(row)
    top = (row["height"] or 10) * UNIT // 20
    for (x, y), (a, b) in zip(points, w, strict=True):
        gap = min(UNIT // 2 - abs(x), top - abs(y))
        if gap < 0 or gap * gap * b < radius * radius * a:
            return False
    return not any(
        closer(d, w[i], w[j], radius, 1) for i, j, d in nearby(points, 2 * radius)
    )


def pairs(row: Row, points: list[list[int]]) -> int:
    """Both shifts exceed 0.001 of each disk's radius, starting gap below 10%."""
    t = F(row["bar"]) * UNIT
    p, q = t.numerator, t.denominator
    w = ratios(row)
    moved = []
    for i, ((x, y), (u, v)) in enumerate(zip(row["points"], points, strict=True)):
        a, b = w[i]
        if ((x - u) ** 2 + (y - v) ** 2) * 10**6 * q * q * b > p * p * a:
            moved.append(i)
    starts = [row["points"][i] for i in moved]
    return sum(
        closer(d, w[moved[i]], w[moved[j]], 11 * p, 10 * q)
        for i, j, d in nearby(starts, math.ceil(t * F(11, 5)))
    )


def joint(row: Row, points: list[list[int]]) -> list[list[int]]:
    """Separate close centers along their original normals, within 6% of each radius."""
    import numpy as np
    import scipy.sparse as sp
    from scipy import spatial
    from scipy.optimize import OptimizeWarning, linprog

    n = len(points)
    r = float(F(row["bar"]))
    x = np.asarray(points, dtype=float) / UNIT
    y = x / r
    w = np.sqrt([a / b for a, b in ratios(row)])
    shift = 0.06
    band = 1.05 + np.sqrt(2) * shift + 1e-9
    ij = spatial.KDTree(y).query_pairs(2 * band, output_type="ndarray")
    i, j = ij[np.lexsort((ij[:, 1], ij[:, 0]))].T
    length = np.linalg.norm(y[i] - y[j], axis=1)
    mask = length < (w[i] + w[j]) * band
    i, j, length = i[mask], j[mask], length[mask]
    require(np.all(length > 0), "coincident centers")
    normals = (y[i] - y[j]) / length[:, None]
    ws = w[i] + w[j]
    a = np.column_stack((2 * i, 2 * i + 1, 2 * j, 2 * j + 1))
    v = np.hstack((-normals * w[i, None], normals * w[j, None])) / ws[:, None]
    S = sp.csr_matrix(
        (v.ravel(), a.ravel(), 4 * np.arange(len(i) + 1)), shape=(len(i), 2 * n)
    )
    span = np.array([0.5, (row["height"] or 10) / 20]) / r
    wall = (
        np.r_[((span - y) / w[:, None]).ravel(), ((span + y) / w[:, None]).ravel()] - 1
    )
    active = np.flatnonzero(wall < shift + 0.05 + 1e-9)
    T = sp.csr_matrix(
        (
            np.where(active < 2 * n, 1.0, -1.0),
            (np.arange(len(active)), active % (2 * n)),
        ),
        shape=(len(active), 2 * n),
    )
    rhs = np.r_[length / ws - 1, wall[active]]
    M = sp.hstack([sp.vstack((S, T)), np.ones((len(rhs), 1))], format="csc")
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            category=OptimizeWarning,
            message="Unrecognized options detected:.*",
        )
        answer = linprog(
            np.r_[np.zeros(2 * n), -1.0],
            A_ub=M,
            b_ub=rhs,
            bounds=[(-shift, shift)] * (2 * n) + [(None, 0.05)],
            method="highs-ds",
            options={
                "threads": 1,
                "primal_feasibility_tolerance": 1e-10,
                "dual_feasibility_tolerance": 1e-10,
            },
        )
    if not answer.success:
        raise ArithmeticError(answer.message)
    out = x + r * w[:, None] * answer.x[:-1].reshape(-1, 2)
    require(np.isfinite(out).all(), "nonfinite solution")
    return np.rint(out * UNIT).astype(np.int64).tolist()


def attempt(row, points):
    start = clock()
    try:
        z = joint(row, points)
        hit = fits(row, z, threshold(row))
        result = {"points": z, "hit": hit}
    except ArithmeticError as exc:
        result = {"error": str(exc)[:300], "hit": False}
    return dict(result, ns=clock() - start)


def orders(q, first):
    """Retain the scheduler's real draw for every tie. Time both decisions."""
    start = clock()
    todo = {
        r["key"]: r
        for r in q["rows"]
        if not first[r["key"]]["hit"] and "error" not in first[r["key"]]
    }
    candidates = {
        k: {
            "grp": "disk",
            "own": True if r["known"] else None,
            "leader": r.get("leader", k),
        }
        for k, r in todo.items()
    }
    rng = random.Random(q["seed"])
    original = []
    while candidates:
        k = pick_target(rng, candidates, q["history"], q["family"])
        original.append(k)
        del candidates[k]
    base = clock() - start
    count = {k: pairs(todo[k], first[k]["points"]) for k in original}
    priority = sorted(original, key=lambda k: -count[k])
    return {
        "orders": {"current": original, "neighbors": priority},
        "counts": count,
        "fees": {"current": base, "neighbors": clock() - start},
        "limit": sum(first[k]["ns"] for k in original) // 4,
    }


def opening(q):
    first = {row["key"]: attempt(row, row["points"]) for row in q["rows"]}
    return dict(first=first, **orders(q, first))


def inside(order, tried, limit, fee):
    """Debit the crossing move. No partial credit, skipping ahead or free retries."""
    done = []
    for k in order:
        if fee >= limit:
            break
        fee += tried[k]["ns"]
        if fee <= limit:
            done.append(k)
    return done


def retry(q, plan):
    """Run only the union of the two paid prefixes, alternating who goes first."""
    rows = {r["key"]: r for r in q["rows"]}
    tried = {}
    paid = plan["fees"].copy()
    queues = {a: iter(plan["orders"][a]) for a in ARMS}
    turns = ARMS if q["seq"] % 2 else ARMS[::-1]
    while True:
        moved = False
        for arm in turns:
            if paid[arm] >= plan["limit"]:
                continue
            k = next(queues[arm], None)
            if k is None:
                continue
            if k not in tried:
                tried[k] = attempt(rows[k], plan["first"][k]["points"])
            paid[arm] += tried[k]["ns"]
            moved = True
        if not moved:
            return tried


def run(query):
    # Pay import and solver startup once, outside both search clocks.
    joint(
        Row(
            key="warm",
            height=10,
            bar="1/4",
            points=[[-UNIT // 4, 0], [UNIT // 4, 0]],
            known=False,
            source="warm",
        ),
        [[-UNIT // 4, 0], [UNIT // 4, 0]],
    )
    q = query["batch"]
    if query["neighbors"] == "open":
        return opening(q)
    require(query["neighbors"] == "retry", "bad phase")
    return retry(q, query["plan"])
