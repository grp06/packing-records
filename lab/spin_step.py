"""Run one bounded motion proposal. Only this layer needs scientific Python."""

import math
from fractions import Fraction as F
from random import Random

import numpy as np

from . import spin_check as ck
from . import spin_hinge as hinge
from . import spin_move as move
from .spin_program import BUDGET


def unpack(w):
    def angle(t):
        return 2 * math.atan(float(F(t)))

    x = np.array([(a / w["d"], b / w["d"], angle(t)) for a, b, h, k, t in w["pieces"]])
    signs = np.array([(h, k) for a, b, h, k, t in w["pieces"]], dtype=int)
    return x, signs, move.walls(w["m"], angle(w["rotation"]))


def freeze(w, x, S):
    # Rationalise every rotation without shearing the pieces. Since both
    # bars contain the anchor, a common outward scale can fix rounding.
    d = 10**13
    pieces = [
        [
            round(float(a) * d),
            round(float(b) * d),
            int(h),
            int(k),
            str(F(round(math.tan(c / 2) * d), d)),
        ]
        for (a, b, c), (h, k) in zip(x, S)
    ]
    return ck.stretch(dict(w, d=d, pieces=pieces))


def regroup(x, S, rng, cap=500):
    X = hinge.points(x, S)
    n = len(X)
    choices = [[] for _ in range(n)]
    for t in hinge.tiles(X, 1e-7):
        mask = sum(1 << v for v in t[:3])
        for v in t[:3]:
            choices[v].append((mask, t))
    for a in choices:
        rng.shuffle(a)
    nodes = 0

    def visit(rem, items):
        nonlocal nodes
        if nodes >= cap:
            return None
        nodes += 1
        if not rem:
            if any(
                not (i % 3 == 0 and j == i + 1 and k == i + 2)
                for i, j, k, h, g in items
            ):
                return items
            return None
        best = None
        m = rem
        while m:
            b = m & -m
            m ^= b
            v = [(u, t) for u, t in choices[b.bit_length() - 1] if u & rem == u]
            if not v:
                return None
            if best is None or len(v) < len(best):
                best = v
        for mask, t in best:
            v = visit(rem ^ mask, items + [t])
            if v is not None:
                return v
        return None

    a = visit((1 << n) - 1, [])
    if a is None:
        return x, S, nodes, False
    return (
        np.array([[*X[i], 0.0] for i, j, k, h, g in a]),
        np.array([[h, g] for i, j, k, h, g in a]),
        nodes,
        True,
    )


def run(w, action, seed, can_hinge):
    x, S, N = unpack(w)
    _, mode, span, turn, noise, rank = action
    r = Random(seed)
    counters = dict(
        lp=0,
        integer=0,
        nodes=0,
        cuts=0,
        groups=0,
        cover=0,
        changed=False,
        stalled=False,
        limited=False,
        route=mode,
    )
    flat = all(p[4] == "0" for p in w["pieces"])
    left = BUDGET
    if mode in ("hinge", "rejoin"):
        if not flat:
            # Parallel-only constructions would have no rigid interpretation
            # here. Fall back to a perturbed trial from the actual placement.
            mode = "drift"
            counters["route"] = "drift"
        elif mode == "hinge" and can_hinge and turn:
            p, h = hinge.search(x, S, N, seed=seed, rounds=3, limit=24)
            count = len(h["history"])
            calls = count + int(h["reason"] in ("node limit", "no assignment"))
            counters.update(
                integer=calls,
                lp=count,
                nodes=sum(v["nodes"] for v in h["history"]),
                cuts=sum(v["groups"] > 0 for v in h["history"]),
                groups=sum(v["groups"] for v in h["history"]),
                limited=h["reason"] in ("budget", "node limit"),
            )
            left -= 2 * calls + count
            if p is not None:
                _, _, x, S = hinge.advance(p, N)
                counters["changed"] = True
            mode = "batch"
        else:
            x, S, n, changed = regroup(x, S, r)
            counters.update(route="rejoin", cover=n, changed=changed, limited=n == 500)
            mode = "batch"
    if mode == "drift":
        # This can make a worse fit. A 'last' instruction can continue
        # from it. The original remains eligible as the arm's best result.
        k = r.choice(range(len(S)))
        x[k, 2] += r.choice((-1, 1)) * turn / 12000
        x[k, r.randrange(2)] += r.uniform(-1, 1) * span / 9000
        mode = "mix"
    y, _, trace = move.improve(
        x, S, N, seed, span / 1000, turn / 1000, left, mode, noise / 1000, 0.0005, rank
    )
    used = sum(v[1] for v in trace)
    counters["lp"] += used
    counters["limited"] |= used == left
    counters["stalled"] = bool(
        not trace or len(trace[-1]) == 3 or len(trace) == 1 and trace[-1][2] <= 1e-10
    )
    return dict(w=freeze(w, y, S), work=counters)
