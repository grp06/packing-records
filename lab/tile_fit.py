"""Slide a rigid assignment of L pieces and recover exact integer coordinates.

Each row has its own horizontal gaps. Differences between piece positions
come from ordering adjacent cells in the same row. Once the order is fixed,
longest paths give every required width, including indirect ones.
"""

from math import isqrt


def graph(P):
    n = len(P)
    if not n:
        raise ValueError("empty assignment")
    rows = {}
    for i, (x, y, s, h) in enumerate(P):
        for j, k in ((y, 0), (y, 1), (y + h, s)):
            rows.setdefault(j, []).append((x + k, i, k))
    dist = [{i: 0} for i in range(n)]
    for row in rows.values():
        row.sort()
        for (_, i, a), (_, j, b) in zip(row, row[1:]):
            if i != j:
                dist[i][j] = max(dist[i].get(j, -n - 1), 1 + a - b)
    for h in range(n):
        for a in dist:
            if h not in a:
                continue
            b = a[h]
            for j, v in tuple(dist[h].items()):
                a[j] = max(a.get(j, -n - 1), b + v)
    if any(a[i] > 0 for i, a in enumerate(dist)):
        raise ValueError("cyclic order")
    widths = {}
    ends = [((y, 0, 2), (y + h, s, s + 1)) for x, y, s, h in P]
    for i, row in enumerate(dist):
        for j, v in row.items():
            for a, l, _ in ends[i]:
                for b, _, r in ends[j]:
                    key = min(a, b), max(a, b)
                    widths[key] = max(widths.get(key, 0), v + r - l)
    return dist, ends, [(a, b, k) for (a, b), k in widths.items() if k > 0]


def realize(P, data, d, shift, top):
    dist, ends, widths = data
    reach = {}
    for group in ends:
        for y, l, r in group:
            v = max(abs(y * d + shift), abs((y + 1) * d + shift))
            if v * v > top:
                return None
            reach[y] = isqrt(top - v * v)
    if any(reach[a] + reach[b] < k * d for a, b, k in widths):
        return None
    lo = [max(-reach[y] - l * d for y, l, r in group) for group in ends]
    hi = [min(reach[y] - r * d for y, l, r in group) for group in ends]
    left = lo.copy()
    right = hi.copy()
    for i, row in enumerate(dist):
        for j, v in row.items():
            left[j] = max(left[j], lo[i] + d * v)
            right[i] = min(right[i], hi[j] - d * v)
    if any(x > y for x, y in zip(left, right)):
        raise ArithmeticError("width condition")
    return dict(
        count=len(P),
        d=d,
        pieces=[
            [(left[i] + right[i]) // 2, d * y + shift, s, h]
            for i, (_, y, s, h) in enumerate(P)
        ],
    )


def radius(widths, d, v, grid):
    # For a span of k horizontal units, put z between its two ends.
    # Minimize max(z^2+u,(k-z)^2+w). The continuous minimizer is
    # the crossing clipped to [0,k]. On the grid, test both neighbors.
    from fractions import Fraction

    p, q = 0, 1
    for a, b, k in widths:
        k *= d
        u = max(abs(a * d + v), abs((a + 1) * d + v)) ** 2
        w = max(abs(b * d + v), abs((b + 1) * d + v)) ** 2
        h = 2 * k
        t = max(0, min(k * h, k * k + w - u))
        if grid:
            z = t // h
            c = min(max(y * y + u, (k - y) ** 2 + w) for y in (z, z + 1))
            f = 1
        else:
            f = h * h
            c = max(t * t + u * f, (k * h - t) ** 2 + w * f)
        if c * q > p * f:
            p, q = c, f
    return p if grid else Fraction(p, q)


def fit(P, d=10**9):
    data = graph(P)
    widths = data[-1]
    # Before rounding x the minimum squared radius is convex in the
    # vertical shift. Locate its best grid shift by exact comparisons.
    l = -d * (1 + max(b for a, b, k in widths))
    r = -d * min(a for a, b, k in widths)
    while l < r:
        v = (l + r) // 2
        if radius(widths, d, v, False) <= radius(widths, d, v + 1, False):
            r = v
        else:
            l = v + 1
    # Horizontal rounding can change the preferred shift. This short
    # scan is a heuristic. The resulting coordinates are checked exactly.
    top, shift = min((radius(widths, d, v, True), v) for v in range(l - 2, l + 3))
    w = realize(P, data, d, shift, top)
    if w is None:
        raise ArithmeticError("integer reconstruction failed")
    return w
