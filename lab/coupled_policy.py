"""Invent two-stage programs for simultaneously grouping and moving L pieces.

All training and scheduling decisions can be reconstructed with standard Python.
CPU time and numerical optimizer predictions are diagnostics only.
"""

from fractions import Fraction as F

from . import join_policy
from . import spin_program as motion
from .base import dump, require, sha

# A recipe is a list of indices. Its meaning is frozen by the activation event.
GRID = (
    (0.04, 0.018, 0.08, 0.13, 0.18),  # positional trust radius
    (0.04, 0.018, 0.08, 0.12),  # angular trust radius
    (0.05, 0.025, 0.09, 0.14),
    (0.0001, 0.0, 0.0005, 0.001),
    (0.0, 0.00001, 0.0001),
    (0.025, 0.01, 0.05),
    (None, -0.06, 0.06),
    (False, True),  # require a different grouping
)
# Polygon recipes have their own meanings and history. Keep the index
# ranges identical so evolution can reuse the same bounded syntax.
POLYGON_GRID = (
    (0.065, 0.03, 0.10, 0.14, 0.18),
    (0.065, 0.03, 0.09, 0.12),
    (0.10, 0.05, 0.14, 0.18),
    (-0.000025, 0.0, 0.00005, -0.0001),  # cost per new triple
    (0.00005, 0.0, 0.00015),  # jitter on new triples only
    (0.035, 0.018, 0.06),
    (35.0, 15.0, 65.0),  # overlap cost in the repair LP
    (False, True),
)
assert tuple(map(len, POLYGON_GRID)) == tuple(map(len, GRID))
BASE = [0] * len(GRID)
WIDE = [2, 1, 2, 1, 0, 0, 0, 0]
FEATURES = (
    "improvement",
    "valid",
    "changed groups",
    "menu width",
    "node limit",
    "correction work",
)
MEMORY = 128


def fresh(offset):
    return dict(
        offset=offset,
        attempts=0,
        errors=0,
        examples=0,
        learned=0,
        invalid=0,
        rules={},
        cases={},
        recent=[],
    )


def is_rule(z):
    return type(z) is dict and z.get("coupled") in (1, 2)


def valid_recipe(x):
    return (
        type(x) is list
        and len(x) == len(GRID)
        and all(type(j) is int and 0 <= j < len(g) for j, g in zip(x, GRID))
    )


def valid(z):
    if (
        not is_rule(z)
        or type(z["coupled"]) is not int
        or set(z) != {"coupled", "open", "weights", "threshold", "yes", "no", "fixed"}
    ):
        return False
    if type(z["fixed"]) is not bool or not valid_recipe(z["open"]):
        return False
    w = z["weights"]
    if not (
        type(w) is list
        and len(w) == len(FEATURES)
        and any(w)
        and all(type(x) is int and abs(x) <= 3 for x in w)
        and type(z["threshold"]) is int
        and abs(z["threshold"]) <= 1000
    ):
        return False
    for k in ("yes", "no"):
        v = z[k]
        if not (
            type(v) is list
            and len(v) == 2
            and v[0] in ("start", "latest")
            and valid_recipe(v[1])
        ):
            return False
    return True


def decode(recipe, fixed, polygon=False):
    require(valid_recipe(recipe) and type(fixed) is bool, "joint recipe")
    if polygon:
        r, a, t, p, n, c, o, f = [g[j] for g, j in zip(POLYGON_GRID, recipe)]
        return dict(
            r=r,
            a=a,
            tol=t,
            penalty=p,
            noise=n,
            correction=c,
            overlap=o,
            force=f and not fixed,
            fixed=fixed,
            limit=36,
            steps=90,
        )
    r, a, t, p, n, c, o, f = [g[j] for g, j in zip(GRID, recipe)]
    return dict(
        r=r,
        a=a,
        tol=t,
        penalty=p,
        noise=n,
        correction=c,
        offset=o,
        force=f and not fixed,
        fixed=fixed,
        limit=100,
        steps=80,
    )


def gain(before, after, m):
    return motion.reward(m, before, after) - motion.reward(m, after, before)


def features(start, step):
    z = step["diagnostics"]
    n = start["w"]["count"]
    same = z["same"]
    return [
        gain(start["score"], step["score"], start["w"]["m"]),
        int(z["candidate"] is not None),
        0 if same is None else 20 * (n - same) // n,
        min(30, z["tiles"] // n),
        int(z["milp_status"] == 1),
        min(16, z["steps"] // 5),
    ]


def dot(x, y):
    return sum(a * b for a, b in zip(x, y, strict=True))


def branch(rule, x):
    return "yes" if dot(rule["weights"], x) >= rule["threshold"] else "no"


def mutate(a, r):
    b = list(a)
    for i in r.sample(range(len(b)), r.choice([1, 1, 2, 3])):
        b[i] = r.choice([j for j in range(len(GRID[i])) if j != b[i]])
    return b


def fit(rows, r):
    """Search integer tests on the first result and splice successful continuations.

    For each side of each test choose a recorded continuation by its mean
    signed reward with two zero observations of shrinkage. Charge each split
    a penalty. Unseen branches fall back to trying another grouping. Ties
    and losses affect both the fitted rewards and the selected test.
    """
    fallback = ([1, 0, 0, 0, 0, 0], 1, ["latest", BASE], ["start", WIDE])
    if not rows:
        return fallback

    def best(part, default):
        sums = {}
        for row in part:
            action = row["action"]
            count, total, _ = sums.get(dump(action), (2, 0, action))
            sums[dump(action)] = (count + 1, total + row["reward"], action)
        if not sums:
            return F(0), default
        v, _, a = max((F(t, n), k, a) for k, (n, t, a) in sums.items())
        # Avoid replaying a consistently losing action on an entire branch.
        if v < 0:
            return F(0), default
        return v, a

    prior, action = best(rows, fallback[3])
    # A constant rule can be represented by giving both sides the same body.
    result = (fallback[0], 1, action, action)
    merit = prior * len(rows)
    candidates = []
    for i in range(len(FEATURES)):
        w = [int(j == i) for j in range(len(FEATURES))]
        candidates.append(w)
    for _ in range(18):
        w = [0] * len(FEATURES)
        for i in r.sample(range(len(w)), r.choice([2, 3])):
            w[i] = r.choice([-3, -2, -1, 1, 2, 3])
        candidates.append(w)
    for w in candidates:
        scores = [dot(w, v["x"]) for v in rows]
        cuts = sorted(set(scores))[1:]
        for t in cuts if len(cuts) <= 5 else r.sample(cuts, 5):
            yes = [v for a, v in zip(scores, rows) if a >= t]
            no = [v for a, v in zip(scores, rows) if a < t]
            u, a = best(yes, fallback[2])
            v, b = best(no, fallback[3])
            score = len(yes) * u + len(no) * v - 1
            if score > merit:
                merit = score
                result = (w, t, a, b)
    return result


def design(state, r, polygon=False):
    kind = 2 if polygon else 1
    rows = state["recent"]
    w, t, a, b = fit(rows, r)
    first = BASE
    if rows:
        # The first choice gets credit for the whole two-step trajectory.
        totals = {}
        for row in rows:
            count, value = totals.get(tuple(row["open"]), (3, 0))
            totals[tuple(row["open"])] = (count + 1, value + row["total"])
        top = sorted(
            totals, key=lambda k: (F(totals[k][1], totals[k][0]), k), reverse=True
        )
        first = list(r.choice(top[:3]))
        if r.randrange(4):
            first = mutate(first, r)
        if r.randrange(2):
            if r.randrange(2):
                a = [r.choice(["start", "latest"]), mutate(a[1], r)]
            else:
                b = [r.choice(["start", "latest"]), mutate(b[1], r)]
    rule = dict(
        coupled=kind, open=first, weights=w, threshold=t, yes=a, no=b, fixed=False
    )
    # Compare opening the grouping, a previously available discrete search,
    # the response to the first outcome, and the initial unlearned program.
    control = state["attempts"] % 4
    if control == 0:
        other, name = dict(rule, fixed=True), "same policy with fixed grouping"
    elif control == 1:
        other, name = join_policy.BASE, "separate grouping then motion"
    elif control == 2 and a != b:
        other, name = dict(rule, yes=b, no=a), "reversed response"
    else:
        other = dict(
            coupled=kind,
            open=BASE,
            weights=[1, 0, 0, 0, 0, 0],
            threshold=1,
            yes=["latest", BASE],
            no=["start", WIDE],
            fixed=False,
        )
        name = "initial joint policy"
        if rule == other:
            rule = dict(rule, open=mutate(first, r))
    require(valid(rule) and (valid(other) or other == join_policy.BASE), "joint design")
    prefix = "polygon " if polygon else ""
    return (
        [rule, other],
        prefix + name,
        prefix + ("learned joint policy" if rows else "initial joint search"),
    )


def arm(q, j, saved=None, *, limit=None, progress=None):
    """The first checked step already determines the next branch."""
    from copy import deepcopy

    from . import coupled_fit
    from .spin_jobs import checked, key, smaller

    count = 2 if limit is None else limit
    require(type(count) is int and 1 <= count <= 2, "joint prefix")
    if saved is not None:
        require(
            type(saved["steps"]) is list and count <= len(saved["steps"]) <= 2,
            "joint rounds",
        )
    z = q["programs"][j]
    require(valid(z), "joint program")
    start = q["start"]
    polygon = z["coupled"] == 2
    require(
        bool(start["w"]["m"]) == polygon and key(start["w"]) == q["key"][1:],
        "joint container",
    )
    best = start
    steps = []

    def step(which, recipe, index):
        nonlocal best
        parent = start if which == "start" else steps[-1]
        rule = decode(recipe, z["fixed"], polygon)
        seed = q["seed"] + 7919 * index
        if saved is None:
            value = coupled_fit.fit(parent["w"], rule, seed)
        else:
            a = saved["steps"][index]
            value = dict(w=a["w"], diagnostics=a["diagnostics"])
        coupled_fit.check(parent["w"], rule, value)
        w = value["w"]
        require(
            key(w) == key(start["w"]) and w["rotation"] == start["w"]["rotation"],
            "joint output",
        )
        x = checked(w)
        steps.append(
            dict(
                **x,
                diagnostics=value["diagnostics"],
                source=which,
                recipe=recipe,
                seed=seed,
            )
        )
        if smaller(x, best):
            best = x

    step("start", z["open"], 0)
    x = features(start, steps[0])
    name = branch(z, x)
    first = dict(best=best, steps=steps, features=x, branch=name)
    if progress is not None:
        progress(deepcopy(first))
    if count == 1:
        return first
    step(*z[name], 1)
    result = dict(best=best, steps=steps, features=x, branch=name)
    if progress is not None:
        progress(deepcopy(result))
    return result


def observe(h, q, result):

    k = q["key"][1:]
    m = int(k.split("-")[0])
    s = h["polygon_joint" if m else "coupled"]
    s["attempts"] += 1
    state = s["cases"].setdefault(k, dict(last=0, miss=0))
    state["last"] = q["id"]
    state["miss"] += 1
    if "error" in result:
        s["errors"] += 1
        return
    s["learned"] += int(
        q["how"] == ("polygon learned joint policy" if m else "learned joint policy")
    )
    for j, z in enumerate(q["programs"]):
        a = result["outputs"][j]
        if motion.clear(m, a["best"]["score"], q["start"]["score"]):
            state["miss"] = 0
        if not is_rule(z):
            continue
        s["rules"][sha(dump(z).encode())] = True
        first, last = a["steps"]
        s["invalid"] += sum(
            t["diagnostics"]["candidate"] is None for t in (first, last)
        )
        if z["fixed"]:
            continue
        # Credit the second action only for what it adds beyond both starts.
        base = min((q["start"]["score"], first["score"]), key=F)
        reward = gain(base, last["score"], m)
        total = gain(q["start"]["score"], a["best"]["score"], m)
        if last["diagnostics"]["candidate"] is None:
            reward = -12
        if first["diagnostics"]["candidate"] is None:
            total -= 6
        if last["diagnostics"]["candidate"] is None:
            total -= 6
        rival = result["outputs"][1 - j]["best"]["score"]
        total += gain(rival, a["best"]["score"], m)
        s["recent"].append(
            dict(
                pair=q["id"],
                open=z["open"],
                x=a["features"],
                action=z[a["branch"]],
                reward=reward,
                total=total,
            )
        )
        s["examples"] += 1
    del s["recent"][:-MEMORY]
