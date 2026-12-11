"""Induce arithmetic preferences by comparing different partitions.

Bottom-up program search reuses subexpressions and merges identical
behaviour on the training sample. Scores guide future proposals only.
"""

from fractions import Fraction as F
from random import Random

from . import spin_program as motion
from . import tile_policy as expr
from .base import dump, require

RADII = (20, 65, 135, 230, 350)
CUTS = (1, 2, 4, 8, 12)
KINDS = ("pressure", "random", "rare", "frequent")
BLIND = dict(rank=8, radius=135, cut=4, block="random")
BASE = dict(rank=["sub", ["add", 2, 8], 4], radius=135, cut=4, block="pressure")
MEMORY = 512


def valid(z):
    return (
        type(z) is dict
        and set(z) == set(BASE)
        and expr.valid(z["rank"])
        and type(z["radius"]) is int
        and z["radius"] in RADII
        and type(z["cut"]) is int
        and z["cut"] in CUTS
        and z["block"] in KINDS
    )


def fresh(offset):
    return dict(
        offset=offset,
        pairs=0,
        programs={},
        recent=[],
        labels=0,
        ties=0,
        empty=0,
        exhausted=0,
        probes=0,
        relaxed=0,
        effort=0,
        trained=0,
    )


def cost(z):
    return 0 if type(z) is int else 1 + cost(z[1]) + cost(z[2])


def infer(data, r):
    # Behavioural equivalence is local to this training sample. A discarded
    # expression can return in a later round. Resampling limits the expense
    # and changes the mistakes a newly induced program needs to explain.
    if not data:
        return BASE["rank"]
    rows = r.sample(data, min(72, len(data)))
    # Feature 8 is independent jitter. Do not learn from accidental correlations
    # with a random tie break. Mutation can still use it for exploration.
    scored = {}

    def add(z, values):
        if not expr.valid(z):
            return
        signature = tuple((a > b) - (a < b) for a, b in values)
        key = (8 * sum(signature) - cost(z), -cost(z), dump(z))
        if signature not in scored or key > scored[signature][0]:
            scored[signature] = (key, z, values)

    for j in range(8):
        add(j, [(a[j], b[j]) for a, b in rows])
    for depth in range(4):
        pool = sorted(scored.values(), key=lambda t: t[0], reverse=True)
        top = pool[:7]
        other = pool[:10] + r.sample(pool[10:], min(3, max(0, len(pool) - 10)))
        for _, a, A in top:
            for _, b, B in other:
                for op in ("sub", "add", "min", "max", "mul"):
                    z = [op, a, b]
                    if not expr.valid(z) or cost(z) > 9:
                        continue
                    f = {
                        "sub": lambda x, y: x - y,
                        "add": lambda x, y: x + y,
                        "min": min,
                        "max": max,
                        "mul": lambda x, y: max(-100000, min(100000, x * y)),
                    }[op]
                    add(z, [(f(h, j), f(i, k)) for (h, i), (j, k) in zip(A, B)])
    return max(scored.values(), key=lambda t: t[0])[1]


def choose(h, i):
    # First collect a balanced mix. Later adjust the share according to
    # direct comparisons with ordinary turns, retaining both alternatives.
    k = i - h["joins"]["offset"]
    if k <= 36:
        return k % 2 == 1
    j = (k - 1) % 6
    if j < 2:
        return j == 0
    g = h["comparisons"].get("ordinary turns", {})
    a, b = g.get("better", 0), g.get("worse", 0)
    return Random(880392 + i).randrange(6 + a + b) < 3 + a


def opponent(i):
    order = [0, 1, 2]
    Random(97671 + i // 3).shuffle(order)
    return order[i % 3]


def blind(z):
    return z["rank"] == 8 and z["block"] == "random"


def programs(h, r):
    s = h["joins"]
    i = s["pairs"]
    control = opponent(i)

    # A common starting layout and the same cap of 60 continuous solves.
    # Only the blind control isolates ranking plus temporary exclusions.
    def merit(a):
        return (F(a["wins"] - a["losses"], a["runs"] + 4), a["last"], expr.code(a["z"]))

    top = [
        a["z"]
        for a in sorted(s["programs"].values(), key=merit, reverse=True)[:8]
        if not blind(a["z"])
    ]
    parent = r.choice(top[:4] or [BASE])
    how = "edited join rule"
    if i % 3 != 2 and s["recent"]:
        z = dict(parent, rank=infer(s["recent"], r))
        how = "learned join rule"
        if i % 3:
            z.update(radius=r.choice(RADII), cut=r.choice(CUTS), block=r.choice(KINDS))
    elif i == 0:
        z = BASE
        how = "initial join rule"
    else:
        z = parent
    for k in range(80):
        if valid(z) and not blind(z) and expr.code(z) not in s["programs"]:
            break
        if how == "learned join rule" and k < 12:
            z = dict(
                z, radius=r.choice(RADII), cut=r.choice(CUTS), block=r.choice(KINDS)
            )
            continue
        e = r.choice([expr.make(r), r.choice(top or [BASE])["rank"]])
        rank = expr.edit(parent["rank"], e, r) if r.randrange(2) else e
        z = dict(
            parent,
            rank=rank,
            radius=r.choice(RADII),
            cut=r.choice(CUTS),
            block=r.choice(KINDS),
        )
        how = "edited join rule"
    require(valid(z), "join syntax")
    if blind(z) or z == parent and control == 2:
        z = dict(BASE, rank=["add", 2, ["sub", 8, 5]])
        how = "fallback join rule"
        if z == parent:
            z = BASE
    if control == 1:
        return [z, motion.FIXED], "ordinary turns", how
    if control == 2:
        return [z, parent], "earlier join rule", how
    # Equal menu radius. Jitter ranks the alternatives. Random exclusions
    # have the same requested size. The partitions themselves can differ.
    return [z, dict(BLIND, radius=z["radius"], cut=z["cut"])], "random joins", how


def record(s, z, a, i, win, loss):
    v = s["programs"].setdefault(
        expr.code(z), dict(z=z, wins=0, losses=0, runs=0, last=0)
    )
    v["wins"] += int(win)
    v["losses"] += int(loss)
    v["runs"] += 1
    v["last"] = i
    s["labels"] += len(a["examples"])
    s["ties"] += a["ties"]
    s["recent"].extend(a["examples"])
    del s["recent"][:-MEMORY]
    s["probes"] += len(a["steps"]) - 1
    s["empty"] += int(len(a["steps"]) == 1)
    s["effort"] += a["lp"]
    for e in a["search"]:
        s["exhausted"] += int(e["limited"])
        s["relaxed"] += len(e["released"])
