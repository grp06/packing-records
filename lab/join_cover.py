"""Reassemble even tilted Ls into different rigid groups before relaxation.

Labels follow the original unit cells. An approximate grouping is only a
proposal. Its complete partition, reversible exclusions and program choices
can be reconstructed without the numerical optimizer.
"""

from fractions import Fraction as F
from math import isqrt
from random import Random

from . import tile_policy as expr
from .base import require

D = 10**6
LIMIT = 640


def build(w):
    """Elbow directions inherited from the owner of each candidate elbow.

    Centres rounded to this integer grid are used for proposing neighbors
    only. The numerical start uses a common translation least-squares fit
    to the three desired centres. Unchanged pieces retain their input pose.
    """
    dots = []
    frames = []
    for X, Y, h, k, t in w["pieces"]:
        z = F(t)
        c = (1 - z * z) / (1 + z * z)
        s = 2 * z / (1 + z * z)
        frames.append((round(c * D), round(s * D)))
        for a, b in ((0, 0), (h, 0), (0, k)):
            dots.append(
                (
                    round(D * (F(X, w["d"]) + c * a - s * b)),
                    round(D * (F(Y, w["d"]) + s * a + c * b)),
                )
            )
    return dots, frames


class Menu:
    def __init__(self, w):
        self.w = w
        self.n = w["count"]
        self.dots, frames = build(w)
        self.items = []
        self.by = [[] for _ in self.dots]
        self.original = []
        # Unit-square centres in a valid packing are at least one apart.
        # Each target disk below has diameter less than one.
        limit = 350000**2
        for a, (x, y) in enumerate(self.dots):
            u, v = frames[a // 3]
            options = []
            for dx, dy in ((u, v), (-v, u)):
                choices = []
                for sign in (-1, 1):
                    tx = x + sign * dx
                    ty = y + sign * dy
                    for b, (X, Y) in enumerate(self.dots):
                        d = (tx - X) ** 2 + (ty - Y) ** 2
                        if d <= limit:
                            choices.append((b, sign, d))
                options.append(choices)
            for b, h, d1 in options[0]:
                for c, k, d2 in options[1]:
                    require(len({a, b, c}) == 3, "reused cell")
                    orig = a % 3 == 0 and b == a + 1 and c == a + 2
                    j = len(self.items)
                    if orig:
                        self.original.append(j)
                    for i in (a, b, c):
                        self.by[i].append(j)
                    self.items.append((a, b, c, h, k, orig, isqrt(max(d1, d2))))
        require(len(self.original) == self.n, "missing initial partition")
        self.masks = [(1 << a) | (1 << b) | (1 << c) for a, b, c, *_ in self.items]
        self.dist = [isqrt(x * x + y * y) for x, y in self.dots]
        self.radius = max(self.dist) or 1

    def place(self, indices):
        """Numerical input only. This placement can have overlaps."""
        import math

        import numpy as np

        points = []
        signs = []
        for j in indices:
            a, b, c, h, k, orig, _ = self.items[j]
            X, Y, _, _, t = self.w["pieces"][a // 3]
            q = 2 * math.atan(float(F(t)))
            if orig:
                x = X / self.w["d"]
                y = Y / self.w["d"]
            else:
                x = (
                    sum(self.dots[i][0] for i in (a, b, c)) / D
                    - h * math.cos(q)
                    + k * math.sin(q)
                ) / 3
                y = (
                    sum(self.dots[i][1] for i in (a, b, c)) / D
                    - h * math.sin(q)
                    - k * math.cos(q)
                ) / 3
            points.append([x, y, q])
            signs.append([h, k])
        return np.array(points), np.array(signs)

    def features(self, prior, heat, seed):
        r = Random(seed)
        top = min(prior, key=lambda e: e["score"])["ids"] if prior else self.original
        out = []
        for j, (a, b, c, h, k, orig, d) in enumerate(self.items):
            cells = (a, b, c)
            pressure = max(heat[i] for i in cells)
            uses = sum(j in e["ids"] for e in prior)
            # A high value means the join moved a limiting cell to a new owner.
            changed = pressure if not orig else 0
            out.append(
                [
                    100 * int(orig),
                    pressure,
                    changed,
                    round(100 * max(self.dist[i] for i in cells) / self.radius),
                    d // 3500,
                    uses * 20,
                    100 * int(j in top),
                    len({i // 3 for i in cells}) * 30,
                    r.randint(0, 100),
                ]
            )
        return out

    def plan(self, rule, seed, prior, heat):
        f = self.features(prior, heat, seed)
        # The jitter is also a deterministic last tie break between siblings.
        ranks = [(expr.value(rule["rank"], v), v[8], k) for k, v in enumerate(f)]
        permanent = [self.original] + [e["ids"] for e in prior]
        temp = [i for i, e in enumerate(prior) if not e["removed"]]
        work = 0
        removed = []
        limited = False
        while True:
            bans = permanent + [prior[i]["cut"] for i in temp]
            got, n, limit = self.solve(ranks, rule["radius"] * 1000, bans)
            work += n
            limited |= limit
            if got or not temp:
                break
            # Abandon the oldest local exclusion. No failure excludes a
            # configuration outside this arm or has any proof significance.
            removed.append(temp.pop(0))
        for i in removed:
            prior[i]["removed"] = True
        return got, f, dict(nodes=work, released=removed, limited=limited)

    def solve(self, ranks, radius, bans):
        # An item bit mask is separate from its three-cell mask.
        forbid = [sum(1 << j for j in items) for items in bans if items]
        choices = [
            sorted(
                (j for j in js if self.items[j][5] or self.items[j][6] <= radius),
                key=ranks.__getitem__,
                reverse=True,
            )
            for js in self.by
        ]
        nodes = 0

        def visit(left, used):
            nonlocal nodes
            if nodes >= LIMIT:
                return None
            nodes += 1
            if any(used & t == t for t in forbid):
                return None
            if not left:
                return []
            best = None
            bits = left
            while bits:
                v = bits & -bits
                bits ^= v
                i = v.bit_length() - 1
                can = [j for j in choices[i] if self.masks[j] & left == self.masks[j]]
                if not can:
                    return None
                if best is None or len(can) < len(best):
                    best = can
                    cell = i
                    if len(can) == 1:
                        break
            for j in best:
                child = visit(left ^ self.masks[j], used | (1 << j))
                if child is not None:
                    return [(cell, j)] + child
                if nodes >= LIMIT:
                    return None
            return None

        z = visit((1 << (self.n * 3)) - 1, 0)
        return z, nodes, nodes >= LIMIT and not z


def learn_pairs(menu, prior, m, clear):
    """A matched pair supplies a noisy preference, never a proof of cause.

    Take the first decision on one path inconsistent with the other full
    partition. Both choices could extend the COMMON prefix before temporary
    bans. Re-evaluate both on the same features at that decision. Retain ties
    in the comparison counts. Never manufacture a label for an empty search.
    """
    examples = []
    ties = 0
    for i, a in enumerate(prior):
        for b in prior[:i]:
            first = clear(m, a["score"], b["score"])
            if not first and not clear(m, b["score"], a["score"]):
                ties += 1
                continue
            for source, other, prefer in [(a, b, first), (b, a, not first)]:
                for cell, j in source["path"]:
                    if j in other["ids"]:
                        continue
                    k = next(t for t in menu.by[cell] if t in other["ids"])
                    v = [source["features"][j], source["features"][k]]
                    examples.append(v if prefer else v[::-1])
                    break
    return examples, ties
