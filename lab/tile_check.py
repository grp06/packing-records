"""Exact checks for L trominoes. All coordinates are integer multiples of 1/d."""

import math
from fractions import Fraction as Q
from itertools import combinations, product


def need(x, why):
    if not x:
        raise ValueError(why)


def cells(d, p):
    x, y, s, h = p
    return [(x, y), (x + d, y), (x + s * d, y + h * d)]


def measure(w):
    need(set(w) == {"count", "d", "pieces"}, "fields")
    n, d, P = w["count"], w["d"], w["pieces"]
    need(
        type(n) is int and 1 <= n <= 50 and type(d) is int and d.bit_length() <= 256,
        "tile bounds",
    )
    need(
        type(n) is int
        and type(d) is int
        and d > 0
        and n > 0
        and type(P) is list
        and len(P) == n,
        "scale and count",
    )
    a = []
    for p in P:
        need(
            type(p) is list
            and len(p) == 4
            and all(type(x) is int and x.bit_length() <= 256 for x in p)
            and p[2] in (0, 1)
            and p[3] in (-1, 1),
            "rigid unit L",
        )
        a.extend(cells(d, p))
    for (x, y), (u, v) in combinations(a, 2):
        need(abs(x - u) >= d or abs(y - v) >= d, "positive overlap")
    # A disk is convex. Each closed square is the hull of its four vertices.
    top = max(
        (x + i * d) ** 2 + (y + j * d) ** 2
        for x, y in a
        for i, j in product((0, 1), repeat=2)
    )
    return Q(top, d * d)


def envelope(w):
    # Independent check. Split each piece vertically into one long and one
    # short rectangle. Sweep the open x-slabs and count union area exactly.
    d = w["d"]
    boxes = []
    for x, y, s, h in w["pieces"]:
        a = x + s * d
        b = x + (1 - s) * d
        c = y + min(h, 0) * d
        boxes.extend([(a, a + d, c, c + 2 * d), (b, b + d, y, y + d)])
    cuts = sorted({t for x, u, y, v in boxes for t in (x, u)})
    area = 0
    for l, r in zip(cuts, cuts[1:]):
        end = None
        height = 0
        for y, v in sorted((y, v) for x, u, y, v in boxes if x <= l and u >= r):
            height += max(0, v - (y if end is None else max(y, end)))
            end = v if end is None else max(end, v)
        area += (r - l) * height
    need(area == 3 * w["count"] * d * d, "wrong area")
    return max(
        Q(max(abs(x), abs(u)), d) ** 2 + Q(max(abs(y), abs(v)), d) ** 2
        for x, u, y, v in boxes
    )


def upper(t, digits=10):
    a = 10**digits
    b = math.isqrt(t.numerator * a * a // t.denominator)
    if b * b * t.denominator < t.numerator * a * a:
        b += 1
    return str(b // a) + "." + str(b % a).zfill(digits)


def check(w, bar):
    t = measure(w)
    need(t == envelope(w), "independent check")
    need(t < Q(bar) ** 2, "misses the comparison")
    return t
