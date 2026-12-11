"""A bounded language of policies and a learner that writes new branches.

Only integer features, labelled comparisons and deterministic pseudorandom
choices enter the learner. Solver time is measured separately. The standard
library reviewer can regenerate the entire program from earlier outcomes.
"""

from fractions import Fraction as F
from math import isqrt

from . import tile_policy as expr
from .base import dump, require

MODES = ("batch", "hold", "lazy", "raw", "mix", "rejoin", "hinge", "drift")
SOURCE = ("best", "last", "start")
SPANS = (9, 24, 52, 96, 170)
TURNS = (0, 3, 9, 19, 36, 65)
NOISE = (0, 1, 8, 40)
FIXED = ["best", "batch", 52, 19, 1, 0]
STEADY = ["best", "hold", 24, 9, 0, 0]
ESCAPE = ["start", "rejoin", 96, 36, 8, 1]
FLEX = ["start", "hinge", 52, 19, 1, 0]
BASE = [FIXED, STEADY, ESCAPE, FLEX]
RECENT = 384
STAGES = 3
BUDGET = 20


def valid(z, depth=0):
    if type(z) is list:
        return (
            len(z) == 6
            and z[0] in SOURCE
            and z[1] in MODES
            and all(
                type(t) is int and t in a for t, a in zip(z[2:5], (SPANS, TURNS, NOISE))
            )
            and expr.valid(z[5])
        )
    return (
        depth < 2
        and type(z) is dict
        and set(z) == {"test", "cut", "yes", "no"}
        and expr.valid(z["test"])
        and type(z["cut"]) is int
        and abs(z["cut"]) < 10**13
        and valid(z["yes"], depth + 1)
        and valid(z["no"], depth + 1)
    )


def action(z, x):
    while isinstance(z, dict):
        z = z["yes" if expr.value(z["test"], x) <= z["cut"] else "no"]
    return z


def floor_length(m, t, unit=10**12):
    v = F(t)
    return int(v * unit) if m else isqrt(v.numerator * unit * unit // v.denominator)


def features(q, i, best, prev):
    w = best["w"]
    m = w["m"]
    # Signs count orientations before rotation. Exact fractions determine
    # the distance to the public cutoff, with a cap for distant proposals.
    rotations = [p[4] for p in w["pieces"]]
    tilts = sum(t != "0" for t in rotations)
    v = floor_length(m, best["score"])
    bar = floor_length(m, q["public"])
    gap = min(100000, max(-100000, (v - bar) * 1000000 // max(1, bar)))
    return [
        m,
        w["count"],
        gap,
        tilts,
        len(set(rotations)),
        i,
        prev.get("reward", 0),
        int(prev.get("limited", False)),
        int(prev.get("stalled", False)),
    ]


def clear(m, x, y):
    # Is x smaller than y by more than one part in 10^10 in length?
    # Separate a search signal from literal comparisons of certificates.
    return F(x) < F(y) * F(10**10 - 1, 10**10) ** (1 if m else 2)


def reward(m, x, y):
    # Resolution affects program ranking only. Exact scores decide winners.
    a = floor_length(m, x)
    b = floor_length(m, y)
    if not clear(m, y, x):
        return 0
    return min(24, 1 + max(0, (a - b) * 10**10 // max(1, a)).bit_length())


def family(a):
    # Pool sparse evidence by operation and whether rotation is enabled.
    return a[1] + ("/turn" if a[3] else "/parallel")


def record(s, x, a, y, cost):
    k = family(a)
    h = s["rates"].setdefault(k, [0, 0, 0])
    h[0] += 1
    h[1] += y
    h[2] += cost
    data = s["recent"]
    data.append([x, a, y, cost])
    del data[:-RECENT]


def fit(s, r):
    """Induce a small tree predicting productive actions.

    Try arithmetic predicates and data-derived thresholds. Prefer a split
    only when the two groups favor different families strongly enough.
    Shrink tiny samples towards long-run returns. Scores are descriptive
    guides to exploration, not unbiased estimates of causal effects.
    """
    data = s["recent"]
    if not data:
        return r.choice(BASE)
    rates = s["rates"]
    codes = {id(a): dump(a) for _, a, _, _ in data}

    def leaf(rows):
        groups = {}
        for x, a, y, cost in rows:
            groups.setdefault(family(a), []).append((y, cost, a))

        def quality(k):
            n, y, c = rates[k]
            prior = (y + 6) * 1000 // (n + 4)
            v = groups[k]
            # Charge both continuous work and integer search.
            val = sum(h * 1000 - 10 * t for h, t, _ in v)
            return (val + 3 * prior) // (len(v) + 3)

        k = max(sorted(groups), key=quality)
        score = quality(k)
        choice = max(groups[k], key=lambda v: (v[0], -v[1], codes[id(v[2])]))[2]
        return score * len(rows), choice, k

    def build(rows, depth):
        value, a, k = leaf(rows)
        if depth == 2 or len(rows) < 12:
            return a
        best = value + 6000
        choice = None
        for test in [*range(9), *(expr.make(r) for _ in range(8))]:
            v = [expr.value(test, h[0]) for h in rows]
            cuts = sorted(set(v))[:-1]
            if len(cuts) > 4:
                cuts = [cuts[len(cuts) * i // 5] for i in range(1, 5)]
            for cut in cuts:
                if abs(cut) >= 10**13:
                    continue
                left = [h for h, t in zip(rows, v) if t <= cut]
                right = [h for h, t in zip(rows, v) if t > cut]
                if min(len(left), len(right)) < 4:
                    continue
                u, _, g = leaf(left)
                v1, _, h = leaf(right)
                if g != h and u + v1 > best:
                    best = u + v1
                    choice = test, cut, left, right
        if choice is None:
            return a
        test, cut, left, right = choice
        return dict(
            test=test, cut=cut, yes=build(left, depth + 1), no=build(right, depth + 1)
        )

    return build(data, 0)


def random_action(r):
    return [
        r.choice(SOURCE),
        r.choice(MODES),
        r.choice(SPANS),
        r.choice(TURNS),
        r.choice(NOISE),
        r.choice([0, 1, expr.make(r)]),
    ]


def leaves(z):
    return [z] if type(z) is list else leaves(z["yes"]) + leaves(z["no"])


def mutate(z, donor, r, depth=0):
    a = r.choice(leaves(donor)) if r.randrange(2) else random_action(r)
    if isinstance(z, dict):
        v = r.randrange(6)
        if v == 0:
            return r.choice((z["yes"], z["no"]))
        if v == 1:
            return dict(z, test=expr.edit(z["test"], expr.make(r), r))
        if v == 2:
            return dict(z, cut=z["cut"] + r.choice((-2, -1, 1, 2)))
        k = r.choice(("yes", "no"))
        return dict(z, **{k: mutate(z[k], donor, r, depth + 1)})
    if depth < 2 and r.randrange(3) == 0:
        test, cut = r.choice(
            [
                (0, 0),
                (2, 0),
                (3, 0),
                (5, 0),
                (5, 1),
                (6, 0),
                (7, 0),
                (8, 0),
                (expr.make(r), 0),
            ]
        )
        u, v = (a, z) if r.randrange(2) else (z, a)
        return dict(test=test, cut=cut, yes=u, no=v)
    out = z.copy()
    for _ in range(r.choice((1, 1, 2, 3))):
        k = r.randrange(6)
        out[k] = a[k] if k != 5 or r.randrange(2) else expr.edit(out[k], a[k], r)
    return out


def programs(s, r, i):
    def merit(h):
        return (F(h["wins"] - h["losses"], h["runs"] + 4), h["last"], expr.code(h["z"]))

    top = [v["z"] for v in sorted(s["programs"].values(), key=merit, reverse=True)[:10]]
    tree = fit(s, r)
    pool = [*BASE, tree, *top]
    parent = r.choice(top[:4] or BASE) if i % 3 else FIXED
    for attempt in range(80):
        if attempt == 0 and i % 4 == 1:
            z = tree
            how = "induced"
        else:
            base = tree if r.randrange(2) else parent
            z = mutate(base, r.choice(pool), r)
            how = "edited tree" if base is tree else "edited parent"
        if valid(z) and z != parent and expr.code(z) not in s["programs"]:
            break
    else:
        z = random_action(r)
        how = "exploration"
    require(valid(z) and valid(parent), "program syntax")
    return [z, parent], "fixed" if i % 3 == 0 else "parent", how
