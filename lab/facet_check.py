"""Exact containment in an oriented regular polygon. Standard Python.

Primary method: dyadic enclosures of algebraic normals and direct support
on two rectangles. The second checker uses trigonometric series, unit
squares, polygon edges and a sweep. Every claimed side rounds outward.
"""

import math
from fractions import Fraction as F
from functools import lru_cache
from itertools import combinations

B = 1 << 100
NAMES = {3: "Lintri", 5: "Linpen", 6: "Linhex", 8: "Linoct"}


def need(v, t):
    if not v:
        raise ValueError(t)


def interval(z):
    if type(z) is tuple:
        return z
    q = F(z) * B
    return (math.floor(q), math.ceil(q))


def add(*terms):
    x = [interval(t) for t in terms]
    return tuple(map(sum, zip(*x)))


def neg(x):
    l, h = interval(x)
    return -h, -l


def mul(*terms):
    a = b = B
    for t in terms:
        u, v = interval(t)
        p = (a * u, a * v, b * u, b * v)
        a = min(p) // B
        b = -(-max(p) // B)
    return a, b


def inv(x):
    a, b = interval(x)
    need(0 < a <= b, "positive denominator")
    return B * B // b, -(-B * B // a)


def root(x):
    a, b = interval(x)
    need(a >= 0, "radical")
    s = math.isqrt(b * B)
    return math.isqrt(a * B), s + (s * s != b * B)


def angle(t):
    u = F(t)
    return (1 - u * u) / (1 + u * u), 2 * u / (1 + u * u)


def rotate(a, b, x, y):
    return add(mul(a, x), neg(mul(b, y))), add(mul(b, x), mul(a, y))


@lru_cache(maxsize=1024)
def coeff(m, t):
    if m in (3, 6):
        a = F(-1 if m == 3 else 1, 2)
        b = mul(root(3), F(1, 2))
        scale = mul(2, root(3) if m == 3 else inv(root(3)))
    elif m == 8:
        a = b = inv(root(2))
        scale = mul(2, add(root(2), -1))
    elif m == 5:
        r = root(5)
        a = mul(add(r, -1), F(1, 4))
        b = mul(root(add(10, mul(2, r))), F(1, 4))
        scale = mul(2, root(add(5, mul(-2, r))))
    else:
        raise ValueError("polygon")
    x, y = angle(t)
    out = []
    for _ in range(m):
        out.append((mul(x, scale), mul(y, scale)))
        x, y = rotate(a, b, x, y)
    return out


def units(w):
    need(set(w) == {"m", "count", "rotation", "d", "pieces"}, "shape fields")
    n, d, P = w["count"], w["d"], w["pieces"]
    need(
        type(w["m"]) is int
        and w["m"] in NAMES
        and type(n) is int
        and 1 <= n <= 50
        and type(d) is int
        and d > 0
        and d.bit_length() <= 256
        and type(P) is list
        and len(P) == n,
        "shape header",
    )
    t = w["rotation"]
    need(type(t) is str and len(t) < 200 and str(F(t)) == t, "rotation parameter")
    for p in P:
        need(
            type(p) is list
            and len(p) == 4
            and all(type(v) is int and v.bit_length() <= 256 for v in p)
            and p[2] in (0, 1)
            and p[3] in (-1, 1),
            "piece",
        )
    return n, d, P


def evaluate(w):
    _, d, P = units(w)
    boxes = []
    for x, y, s, h in P:
        boxes.extend(
            [
                (x, x + 2 * d, y, y + d),
                (x + s * d, x + (s + 1) * d, y + h * d, y + (h + 1) * d),
            ]
        )
    for (a, b, c, e), (f, g, h, k) in combinations(boxes, 2):
        need(b <= f or g <= a or e <= h or k <= c, "rectangle interiors")
    best = 0
    for (a, b), (u, v) in coeff(w["m"], w["rotation"]):
        for x, y, z, h in boxes:
            m = max(a * x, a * y, b * x, b * y) + max(u * z, u * h, v * z, v * h)
            best = max(m, best)
    return F(best, d * B)


def upper(v, n=10):
    d = 10**n
    a = math.ceil(v * d)
    return str(a // d) + "." + str(a % d).zfill(n)


def arctan_recip(u):
    # Consecutive partial sums enclose arctan for these positive arguments.
    a = sum(F((-1) ** i, (2 * i + 1) * u ** (2 * i + 1)) for i in range(33))
    b = a - F(1, 67 * u**67)
    return (interval(b)[0], interval(a)[1])


@lru_cache(maxsize=1024)
def trig(p):
    # Machin's formula and Taylor polynomials. Reduce to [-pi,pi].
    p = (p + 1) % 2 - 1
    pi = add(mul(16, arctan_recip(5)), mul(-4, arctan_recip(239)))
    x = mul(p, pi)
    need(-4 * B <= x[0] <= x[1] <= 4 * B, "series range")
    # Form both Taylor sums directly with exact integer outward rounding.
    q = (B, B)
    c = []
    s = []
    for j in range(73):
        (s if j % 2 else c).append(q if j % 4 < 2 else neg(q))
        q = mul(q, x, F(1, j + 1))
    e = math.ceil(F(4**73 * B, math.factorial(73)))
    return add(*c, (-e, e)), add(*s, (-e, e))


def crosscheck(w, side):
    n, d, P = units(w)
    m = w["m"]
    squares = [
        (x + i * d, y + j * d) for x, y, s, h in P for i, j in [(0, 0), (1, 0), (s, h)]
    ]
    cuts = sorted(set(t for x, y in squares for t in (x, x + d)))
    area = 0
    for l, r in zip(cuts, cuts[1:]):
        y = sorted(y for x, y in squares if x <= l and r <= x + d)
        need(all(b >= a + d for a, b in zip(y, y[1:])), "overlap in vertical slice")
        area += (r - l) * d * len(y)
    need(area == 3 * n * d * d, "area")
    # Circumradius = side/(2 sin(pi/m)). The first two vertices
    # straddle the specified outward normal, in counterclockwise order.
    R = mul(F(side), inv(mul(2, trig(F(1, m))[1])))
    t = F(w["rotation"])
    a = t.numerator
    b = t.denominator
    u = F(b * b - a * a, b * b + a * a)
    v = F(2 * a * b, b * b + a * a)
    vertices = []
    for j in range(m):
        c, s = trig(F(2 * j - 1, m))
        vertices.append(
            (mul(R, add(mul(c, u), mul(s, -v))), mul(R, add(mul(s, u), mul(c, v))))
        )
    pts = {
        (F(x + i * d, d), F(y + j * d, d))
        for x, y in squares
        for i in (0, 1)
        for j in (0, 1)
    }
    for (a, b), (c, e) in zip(vertices, vertices[1:] + vertices[:1]):
        dx = add(c, neg(a))
        dy = add(e, neg(b))
        for x, y in pts:
            v = add(mul(dx, add(y, neg(b))), neg(mul(dy, add(x, neg(a)))))
            need(v[0] > 0, "not certified strictly inside every edge")
    return len(pts) * m


def bound(w):
    v = evaluate(w)
    return upper(v + F(1, 10**22), 12)


def certify(w):
    t = bound(w)
    crosscheck(w, t)
    return t
