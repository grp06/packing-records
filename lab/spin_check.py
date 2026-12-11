"""Check individually rotated L trominoes. No numerical search imports."""

from fractions import Fraction as F
from itertools import combinations
from math import isqrt, lcm

from . import facet_check as R
from .facet_check import need


def parse(w):
    need(set(w) == {"m", "count", "rotation", "d", "pieces"}, "layout fields")
    m, n, d = w["m"], w["count"], w["d"]
    need(
        type(m) is type(n) is type(d) is int
        and m in (0, 3, 5, 6, 8)
        and 1 <= n <= 80
        and 0 < d < 2**300,
        "layout",
    )
    need(type(w["pieces"]) is list and n == len(w["pieces"]), "count")

    def angle(s, limit):
        need(type(s) is str and len(s) < limit and str(F(s)) == s, "angle")

    # from_flat preserves the container rotation accepted by facet_check.units.
    angle(w["rotation"], 200)
    need(m or w["rotation"] == "0", "circle convention")
    for v in w["pieces"]:
        need(type(v) is list and len(v) == 5, "placement")
        x, y, h, k, t = v
        need(
            all(type(u) is int and u.bit_length() <= 300 for u in v[:4])
            and h in (-1, 1)
            and k in (-1, 1),
            "placement fields",
        )
        angle(t, 185)
    return m, n, d


def bars(p):
    X, Y, h, k, t = p
    a, b = F(t).as_integer_ratio()
    c = b * b - a * a
    s = 2 * a * b
    directions = [(c, s), (-s, c)]
    result = []
    # Local integer units are half a side. The two dominoes share the elbow.
    for dx, dy in [(h, 0), (0, k)]:
        v = [
            (c * i - s * j, s * i + c * j)
            for i in (dx - 1 - abs(dx), dx + 1 + abs(dx))
            for j in (dy - 1 - abs(dy), dy + 1 + abs(dy))
        ]
        result.append(v)
    return X, Y, directions, 2 * (a * a + b * b), result


def scale(w):
    """Least common radial expansion >=1 that separates every pair.

    The origin of each piece is interior to both of its bars. Along any
    candidate separating direction the required support gap is positive.
    Increasing a positive centre distance preserves that separation.
    """
    m, n, d = parse(w)
    items = [bars(p) for p in w["pieces"]]
    best = F(1)
    for (x, y, U, g, P), (a, b, V, h, Q) in combinations(items, 2):
        dx, dy = a - x, b - y
        # Both bars lie within sqrt(5/2) of the elbow centre.
        if dx * dx + dy * dy >= 10 * d * d:
            continue
        need(dx or dy, "coincident elbows")
        for p in P:
            for q in Q:
                z = None
                for i, j in U + V:
                    dist = i * dx + j * dy
                    if not dist:
                        continue
                    if dist < 0:
                        i, j, dist = -i, -j, -dist
                    top = h * max(i * r + j * s for r, s in p) - g * min(
                        i * r + j * s for r, s in q
                    )
                    u = F(top * d, g * h * dist)
                    z = u if z is None or u < z else z
                    if z <= best:
                        break
                need(z is not None, "missing axis")
                best = max(best, z)
    return best


def stretch(w):
    v = scale(w)
    if v == 1:
        return w
    a, b = v.as_integer_ratio()
    return dict(
        w,
        d=w["d"] * b,
        pieces=[[x * a, y * a, h, k, t] for x, y, h, k, t in w["pieces"]],
    )


def measure(w):
    m, n, d = parse(w)
    need(scale(w) == 1, "overlapping bars")
    top = F(0)
    if m:
        walls = R.coeff(m, w["rotation"])
    for p in w["pieces"]:
        x, y, _, g, blocks = bars(p)
        h = d * g
        for v in blocks:
            for a, b in v:
                i, j = x * g + a * d, y * g + b * d
                if not m:
                    top = max(top, F(i * i + j * j, h * h))
                else:
                    z = max(
                        max(l * i, r * i) + max(s * j, t * j)
                        for (l, r), (s, t) in walls
                    )
                    top = max(top, F(z, h * R.B))
    return top


def upper(t, polygon, digits=12):
    d = 10**digits
    if polygon:
        k = 1 + (t * d).__floor__()
    else:
        k = isqrt(t.numerator * d * d // t.denominator)
        if k * k * t.denominator < t.numerator * d * d:
            k += 1
    return str(k // d) + "." + str(k % d).zfill(digits)


def cells(p, d):
    X, Y, h, k, t = p
    # Recover the rotated unit vectors directly from the half-angle.
    z = F(t)
    a = 2 / (1 + z * z) - 1
    b = (1 + a) * z
    need(a * a + b * b == 1, "unit frame")
    x, y = F(X, d), F(Y, d)
    for i, j in [(0, 0), (h, 0), (0, k)]:
        u = x + a * i - b * j - (a - b) / 2
        v = y + b * i + a * j - (a + b) / 2
        yield [(u, v), (u + a, v + b), (u + a - b, v + a + b), (u - b, v + a)]


def det(p, q, r):
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def disjoint(a, b):
    # Clip one unit square against the four edges of the other.
    v = a
    for p, q in zip(b, b[1:] + b[:1]):
        if len(v) < 3:
            return
        out = []
        for x, y in zip(v, v[1:] + v[:1]):
            c = det(p, q, x)
            e = det(p, q, y)
            if c >= 0:
                out.append(x)
            if (c > 0 > e) or (e > 0 > c):
                t = c / (c - e)
                out.append((x[0] + t * (y[0] - x[0]), x[1] + t * (y[1] - x[1])))
        v = out
    if len(v) >= 3:
        need(
            sum(p[0] * q[1] - p[1] * q[0] for p, q in zip(v, v[1:] + v[:1])) == 0,
            "positive intersection area",
        )


def hull(m, t, side):
    r = R.mul(F(side), R.inv(R.mul(2, R.trig(F(1, m))[1])))
    u = F(t)
    a = (1 - u * u) / (1 + u * u)
    b = 2 * u / (1 + u * u)
    verts = []
    for k in range(m):
        c, s = R.trig(F(2 * k - 1, m))
        verts.append(
            (
                R.mul(r, R.add(R.mul(a, c), R.mul(-b, s))),
                R.mul(r, R.add(R.mul(b, c), R.mul(a, s))),
            )
        )
    return verts


def integer_square(q):
    d = lcm(*(u.denominator for p in q for u in p))
    return d, [(int(x * d), int(y * d)) for x, y in q]


def empty_clip(A, B):
    # One clip against a directed edge suffices if every vertex of B
    # is outside or on that edge. Clear denominators once per square.
    d, q = A
    f, r = B
    for (x, y), (a, b) in zip(q, q[1:] + q[:1]):
        g = (a - x) * y - (b - y) * x
        if all(((a - x) * v - (b - y) * u) * d <= g * f for u, v in r):
            return True
    return False


def audit(w, side):
    m, n, d = parse(w)
    need(F(side) > 0, "container size")
    boxes = []
    points = set()
    for v in w["pieces"]:
        for q in cells(v, d):
            need(det(q[0], q[1], q[2]) == det(q[0], q[2], q[3]) == 1, "unit area")
            x, y = zip(*q)
            boxes.append((min(x), max(x), min(y), max(y), q, integer_square(q)))
            points.update(q)
    for (a, b, c, e, q, Q), (i, j, k, l, r, R0) in combinations(boxes, 2):
        if a < j and i < b and c < l and k < e:
            if not empty_clip(Q, R0) and not empty_clip(R0, Q):
                disjoint(q, r)
    if not m:
        top = max(x * x + y * y for x, y in points)
        need(top <= F(side) ** 2, "outside circle")
        return top
    v = hull(m, w["rotation"], side)
    for (a, b), (c, e) in zip(v, v[1:] + v[:1]):
        dx = R.add(c, R.neg(a))
        dy = R.add(e, R.neg(b))
        for x, y in points:
            h = R.add(
                R.mul(dx, R.add(y, R.neg(b))), R.neg(R.mul(dy, R.add(x, R.neg(a))))
            )
            need(h[0] > 0, "outside or undecided polygon")
    return None


def verify(w):
    t = measure(w)
    u = upper(t, w["m"])
    z = audit(w, u)
    need(w["m"] or z == t, "different radius")
    return t, u


def from_flat(w):
    # Use the elbow cell centre as origin. Adding one half requires
    # doubling the denominator but introduces no rounding.
    z = dict(
        m=w.get("m", 0), rotation=w.get("rotation", "0"), count=w["count"], d=2 * w["d"]
    )
    z["pieces"] = [
        [2 * x + (2 * s + 1) * w["d"], 2 * y + w["d"], 1 - 2 * s, h, "0"]
        for x, y, s, h in w["pieces"]
    ]
    return z
