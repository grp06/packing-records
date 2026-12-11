"""A check of the grid, infinitesimal motion and finite rational path."""

import itertools
import json
import math
from fractions import Fraction as F
from pathlib import Path


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def load(p):
    return json.loads(Path(p).read_bytes())


def velocity():
    z = load("vel-40-9-1.json")
    need(
        z["n"] == 40
        and z["D"] == 9
        and z["holes"] == [[1, 1]]
        and len(z["selected"]) == 40,
        "grid header",
    )
    cells = {}
    for x, y, h, k, L, H, B, T in z["selected"]:
        need(
            all(type(a) is int for a in [x, y, h, k, L, H, B, T])
            and max(map(abs, [L, H, B, T])) <= 9,
            "integer velocities",
        )
        need(abs(h) == abs(k) == 1 and L - H == T - B, "rigid rotation")
        w = L - H
        for i, j in [(0, 0), (h, 0), (0, k)]:
            p = x + i, y + j
            need(p not in cells, "duplicate cell")
            cells[p] = (L + H - 2 * j * w, B + T + 2 * i * w, w)
    need(
        set(cells)
        == {
            (i, j)
            for i in range(-6, 7)
            for j in range(-6, 7)
            if (2 * abs(i) + 1) ** 2 + (2 * abs(j) + 1) ** 2 <= 178
        }
        - {(1, 1)},
        "punctured grid",
    )

    def speed(p, dx, dy):
        u, v, w = cells[p]
        return u - w * dy, v + w * dx

    wall = []
    for p in cells:
        x, y = p
        for i, j in itertools.product([-1, 1], repeat=2):
            a, b = 2 * x + i, 2 * y + j
            if a * a + b * b == 178:
                u, v = speed(p, i, j)
                rate = a * u + b * v
                need(rate < 0, "limiting corner")
                wall.append([a, b, u, v, rate])
        for i, j in [(1, 0), (0, 1), (1, 1), (-1, 1)]:
            q = x + i, y + j
            if q not in cells:
                continue
            if i and j:
                u, v = speed(p, i, j)
                a, b = speed(q, -i, -j)
                need(i * (a - u) >= 0 or j * (b - v) >= 0, "corner motion")
            elif i:
                need(
                    all(speed(p, 1, t)[0] <= speed(q, -1, t)[0] for t in [-1, 1]),
                    "horizontal separation",
                )
            else:
                need(
                    all(speed(p, t, 1)[1] <= speed(q, t, -1)[1] for t in [-1, 1]),
                    "vertical separation",
                )
    print(
        "PASS grid velocities",
        len(wall),
        "limiting corners, doubled positions, doubled velocities and four times radial dot product",
        wall,
    )
    return z["selected"]


# Low-order first. All polynomial arithmetic is integral.
def add(*p):
    return tuple(sum(v) for v in itertools.zip_longest(*p, fillvalue=0))


def mul(*p):
    z = (1,)
    for b in p:
        if type(b) is int:
            b = (b,)
        c = [0] * (len(z) + len(b) - 1)
        for i, x in enumerate(z):
            for j, y in enumerate(b):
                c[i + j] += x * y
        z = tuple(c)
    return z


def good(p, strict_end=False):
    # k-th Bernstein coefficient times n! Never rely on sampled signs.
    n = len(p) - 1
    return (not strict_end or sum(p) > 0) and all(
        sum(
            p[i] * math.comb(k, i) * math.factorial(i) * math.factorial(n - i)
            for i in range(k + 1)
        )
        >= 0
        for k in range(n + 1)
    )


def vs(a, b):
    return tuple(mul(a, x) for x in b)


def va(*q):
    return tuple(add(*x) for x in zip(*q))


def dot(x, y):
    return add(*(mul(a, b) for a, b in zip(x, y)))


def trajectory(rows, z):
    s = z["inverse_step"]
    D = z["d"]
    need(
        type(s) is int and type(D) is int and s > 0 and D > 0 and D % (2 * s) == 0,
        "positive scale",
    )
    cells = []
    worst = F(0)
    w = []
    for (x, y, h, k, L, H, B, T), (X, Y) in zip(rows, z["ends"], strict=True):
        need(type(X) is int and type(Y) is int, "integer endpoints")
        w0 = L - H
        t = 2 * s
        w.append([X, Y, h, k, str(F(w0, t))])
        gx = (L + H) * D // t
        gy = (B + T) * D // t
        c = ((x * D, gx, X - x * D - gx), (y * D, gy, Y - y * D - gy))
        d = (t * t, 0, w0 * w0)
        a = ((t * t, 0, -w0 * w0), (0, 2 * t * w0))
        b = (mul(-1, a[1]), a[0])
        den = mul(2 * D, d)
        for i, j in [(0, 0), (h, 0), (0, k)]:
            v = va(vs(mul(2, d), c), vs(2 * D * i, a), vs(2 * D * j, b))
            cells.append(((x + i, y + j), v, a, b, d))
            for f, g in itertools.product([-1, 1], repeat=2):
                point = va(v, vs(D * f, a), vs(D * g, b))
                for p, l in zip(point, [2 * (x + i) + f, 2 * (y + j) + g]):
                    offset = add(mul(2, p), mul(-l, den))
                    need(
                        all(good(add(den, mul(sgn * 2, offset))) for sgn in [-1, 1]),
                        "corner stays within a quarter unit in each coordinate",
                    )
                gap = add(mul(89, den, den), mul(-2, dot(point, point)))
                need(good(gap, True), "inside initial radius at all positive times")
                worst = max(worst, F(sum(dot(point, point)), sum(den) ** 2))

    def axis(p, q, axis, sign):
        _, u, a, b, d = p
        _, v, e, f, g = q
        # Test signed center displacement along an axis of p. Centers have
        # denominator 2D*d or 2D*g. Axes have denominator d or g.
        left = add(
            mul(sign, dot(axis, va(vs(d, v), vs(mul(-1, g), u)))), mul(-D, d, d, g)
        )
        for m, n in itertools.product([-1, 1], repeat=2):
            if not good(
                add(left, mul(-D * m, d, dot(axis, e)), mul(-D * n, d, dot(axis, f)))
            ):
                return False
        return True

    for p, q in itertools.combinations(cells, 2):
        if max(abs(i - j) for i, j in zip(p[0], q[0])) >= 2:
            continue
        ok = any(
            axis(r, s, a, t)
            for r, s in [(p, q), (q, p)]
            for a in r[2:4]
            for t in [-1, 1]
        )
        need(ok, f"path overlap undecided {p[0]} {q[0]}")
    return worst, dict(m=0, count=40, d=D, rotation="0", pieces=w)


if __name__ == "__main__":
    rows = velocity()
    q, w = trajectory(rows, load("path.json"))
    need(w == load("path-end.json"), "endpoint")
    print("PASS strictly smaller along the full positive path. Final exact square", q)
