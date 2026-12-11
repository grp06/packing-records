"""An independent integer checker for unit L pieces in a disk."""

from fractions import Fraction as Q
from itertools import combinations
from math import gcd, isqrt


def need(ok, message):
    if not ok:
        raise ValueError(message)


def up(q, places=12):
    d = 10**places
    a, b = q.numerator * d * d, q.denominator
    t = isqrt(a // b)
    t += int(t * t * b < a)
    return f"{t // d}.{t % d:0{places}d}"


def cells(w):
    need(set(w) == {"count", "m", "rotation", "d", "pieces"}, "layout")
    n, d = w["count"], w["d"]
    need(type(w["m"]) is int and w["m"] == 0 and w["rotation"] == "0", "circle")
    need(type(n) is type(d) is int and 0 < n == len(w["pieces"]) and d > 0, "size")
    for item in w["pieces"]:
        x, y, h, k, t = item
        need(all(type(i) is int for i in (x, y, h, k)) and h * h == k * k == 1, "arms")
        need(type(t) is str and str(Q(t)) == t, "rotation")
        p, q = Q(t).as_integer_ratio()
        c, s, l = q * q - p * p, 2 * p * q, q * q + p * p
        g = gcd(c, s, l)
        c, s, l = c // g, s // g, l // g
        need(c * c + s * s == l * l, "unit")
        # With denominator 2dl, U,V are the two perpendicular half edges.
        u, v = (d * c, d * s), (-d * s, d * c)
        for a, b in ((0, 0), (h, 0), (0, k)):
            yield (
                2 * (l * x + a * u[0] + b * v[0]),
                2 * (l * y + a * u[1] + b * v[1]),
                2 * d * l,
                u,
                v,
            )


def disjoint(a, b):
    x, y, d, u, v = a
    z, t, e, r, s = b
    dx, dy = e * x - d * z, e * y - d * t
    # Two unit squares have circumradius sqrt(1/2).
    if dx * dx + dy * dy >= 2 * (d * e) ** 2:
        return True
    for i, j in (u, v, r, s):
        left = e * sum(abs(i * p + j * q) for p, q in (u, v))
        right = d * sum(abs(i * p + j * q) for p, q in (r, s))
        if abs(i * dx + j * dy) >= left + right:
            return True
    return False


def radii(w):
    """Squared distance to the farthest corner of each piece, retaining order."""
    squares = list(cells(w))
    need(all(disjoint(a, b) for a, b in combinations(squares, 2)), "overlap")
    values = []
    for x, y, d, u, v in squares:
        # The support in the direction of the centre gives the farthest corner.
        furthest = (
            x * x + y * y + d * d // 2 + 2 * sum(abs(x * i + y * j) for i, j in (u, v))
        )
        values.append(Q(furthest, d * d))
    return [max(values[i : i + 3]) for i in range(0, len(values), 3)]
