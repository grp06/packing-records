"""Evolve small ordering programs and keep both sides of prospective tests.

Each program has expressions for ranking profiles, cells and placements.
A grammar bounds work and prevents generated code from touching files or
opening a network connection. No list of known winning sizes is embedded.
"""

from fractions import Fraction as F
from math import isqrt
from random import Random

from .base import dump, require, sha
from .tile_table import CASES

KEYS = ("profile", "cell", "move")
OPS = ("add", "sub", "min", "max", "mul")
BASE = dict(profile=["sub", 0, 3], cell=0, move=0, balance=True)
RANDOM = dict(profile=8, cell=8, move=8, balance=True)


def valid(x, depth=0):
    if type(x) is int:
        return 0 <= x < 9
    return (
        depth < 4
        and type(x) is list
        and len(x) == 3
        and x[0] in OPS
        and valid(x[1], depth + 1)
        and valid(x[2], depth + 1)
    )


def validate(p):
    require(
        type(p) is dict
        and set(p) == set(KEYS) | {"balance"}
        and type(p["balance"]) is bool
        and all(valid(p[k]) for k in KEYS),
        "tile program",
    )
    return p


def value(x, f):
    if type(x) is int:
        return f[x]
    op, a, b = x
    u = value(a, f)
    v = value(b, f)
    if op == "add":
        return u + v
    if op == "sub":
        return u - v
    if op == "min":
        return min(u, v)
    if op == "max":
        return max(u, v)
    return max(-100000, min(100000, u * v))


def budget(e):
    require(type(e) is int and 0 <= e <= 2, "tile effort")
    return [(180, 1300, 32), (380, 4300, 100), (1150, 11500, 200)][e]


def code(p):
    return sha(dump(p).encode())


def fresh():
    return dict(count=0, cases={}, programs={}, best={}, comparisons={}, offers=0)


def history(s, n):
    return s["cases"].get(
        str(n), dict(attempts=0, success=0, miss=0, peak=0, empty=0, last=0)
    )


def squared(x):
    return F(x["r2"])


def best(s, n):
    z = [(squared(r), int(k)) for k, r in s["best"].items() if int(k) >= n]
    return min(z) if z else (None, None)


def cutoff(s, bars, n):
    v, _ = best(s, n)
    a = bars[n][0] ** 2
    return min(a, v) if v is not None else a


def make(r, d=0):
    if d == 2 or r.randrange(3) == 0:
        return r.randrange(9)
    return [r.choice(OPS), make(r, d + 1), make(r, d + 1)]


def edit(x, y, r):
    k = r.randrange(5)
    if k == 0:
        return make(r)
    if k == 1:
        return y
    if k == 2 and type(x) is list:
        i = r.choice((1, 2))
        z = x.copy()
        z[i] = edit(z[i], y, r)
        return z
    if k == 3 and type(x) is list:
        return r.choice(x[1:])
    return [r.choice(OPS), x, r.choice((make(r), y, r.randrange(9)))]


def quality(v):
    # A decisive layout counts much more than mere progress in a dead end.
    return F(
        10 * (v["wins"] - v["losses"]) + v["deeper"] - v["shallower"], 4 + v["runs"]
    )


def invent(s, parent, r):
    recent = sorted(
        s["programs"].values(),
        key=lambda x: (quality(x), x["last"], code(x["rule"])),
        reverse=True,
    )[:16]
    for _ in range(40):
        child = parent.copy()
        donor = r.choice([BASE, RANDOM] + [x["rule"] for x in recent])
        for _ in range(r.choice((1, 1, 2, 3))):
            k = r.choice(KEYS)
            z = edit(child[k], donor[k], r)
            if valid(z):
                child[k] = z
        if r.randrange(8) == 0:
            child["balance"] = not child["balance"]
        if child != parent and code(child) not in s["programs"]:
            return validate(child)
    return validate(dict(profile=make(r), cell=make(r), move=make(r), balance=True))


def plan(s, bars, source_count):
    number = s["count"] + 1
    r = Random(0x534C494445 + number)
    # Every size gets an initial visit and continues to receive coverage.
    unseen = [n for n in CASES if not history(s, n)["attempts"]]
    if unseen:
        n = r.choice(unseen)
        reason = "first pass"
    elif number % 5 == 0:
        n = min(CASES, key=lambda n: history(s, n)["last"])
        reason = "oldest"
    else:

        def merit(n):
            a = history(s, n)
            return (
                r.betavariate(1 + a["success"], 2 + a["attempts"] - a["success"])
                + 0.18 * a["peak"] / n
                - 0.13 * min(1, a["empty"] / a["attempts"])
                - 0.035 * min(6, a["miss"])
                + 0.003 * min(55, number - a["last"])
            )

        n = max(CASES, key=merit)
        reason = "learned"
    a = history(s, n)
    limit = cutoff(s, bars, n)
    radius = isqrt((limit.numerator * 10**18 - 1) // limit.denominator)
    # A looser trial can teach an ordering or yield a layout that tightens
    # past the comparison after its coordinates slide.
    shift = 0
    if a["attempts"]:
        shift = r.choice(
            [0, 0, -30000, -400000, -2500000, -10000000]
            + ([3000000, 12000000, 28000000] if a["miss"] else [])
        )
    effort = (
        1 if not a["attempts"] else r.choice([0, 1, 1, 2] + [2] * min(2, a["miss"]))
    )
    ranked = sorted(
        s["programs"].values(),
        key=lambda x: (quality(x), x["last"], code(x["rule"])),
        reverse=True,
    )
    parent = BASE
    if ranked and number % 4:
        parent = r.choice(ranked[: r.choice([1, 3, 7])])["rule"]
    child = invent(s, parent, r)
    control = "random" if number % 4 == 0 else "parent"
    ref = RANDOM if control == "random" else parent
    return dict(
        id=number,
        key=f"L{n}",
        tile=True,
        n=n,
        seed=r.getrandbits(31),
        reason=reason,
        radius=radius + shift,
        cutoff=str(limit),
        effort=effort,
        parent=parent,
        control=control,
        programs=[child, ref],
        reverse=bool(r.getrandbits(1)),
        sources=source_count,
    )


def rank(x):
    return (1, -squared(x)) if x["w"] else (0, 0)


def promote(s, n, w, r2, where):
    k = str(n)
    old = s["best"].get(k)
    if old is None or F(r2) < squared(old):
        s["best"][k] = dict(w=w, r2=r2, origin=where)


def learn(s, q, outputs):
    i = q["id"]
    n = q["n"]
    require(i == s["count"] + 1 and len(outputs) == 2, "tile history order")
    a = history(s, n)
    a["last"] = i
    a["attempts"] += 1
    won = any(x["w"] and squared(x) < F(q["cutoff"]) for x in outputs)
    a["success"] += int(won)
    a["miss"] = 0 if won else a["miss"] + 1
    a["empty"] += int(not outputs[0]["profiles"])
    a["peak"] = max(a["peak"], *(x["peak"] for x in outputs))
    s["cases"][str(n)] = a
    s["count"] = i
    g = s["comparisons"].setdefault(
        q["control"],
        dict(
            better=0,
            worse=0,
            tie=0,
            child_above=0,
            reference_above=0,
            child_nodes=0,
            reference_nodes=0,
        ),
    )
    for j, (p, x) in enumerate(zip(q["programs"], outputs)):
        y = outputs[1 - j]
        h = s["programs"].setdefault(
            code(p),
            dict(rule=p, runs=0, last=0, wins=0, losses=0, deeper=0, shallower=0),
        )
        h["last"] = i
        h["runs"] += 1
        if rank(x) > rank(y):
            h["wins"] += 1
        elif rank(x) < rank(y):
            h["losses"] += 1
        elif x["peak"] > y["peak"]:
            h["deeper"] += 1
        elif x["peak"] < y["peak"]:
            h["shallower"] += 1
        side = "reference" if j else "child"
        g[side + "_nodes"] += x["nodes"]
        if x["w"]:
            if squared(x) < F(q["cutoff"]):
                g[side + "_above"] += 1
            promote(s, n, x["w"], x["r2"], dict(pair=i, arm=j))
    u, v = map(rank, outputs)
    g["better" if u > v else "worse" if u < v else "tie"] += 1
