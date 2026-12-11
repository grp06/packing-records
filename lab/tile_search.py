"""Search layouts of nonconvex L trominoes in a disk.

The two long edges of a horizontal domino need not line up with a
common grid. Propagate its allowed interval whenever it gains a neighbor.
A search failure never certifies that the requested radius is impossible.
"""

from functools import lru_cache
from math import isqrt, log, sqrt
from random import Random

from . import tile_check, tile_fit
from .tile_policy import validate, value

GRID = 10_000_000


def phases(r):
    # If a chain fixes the separation of two outside corners, that span
    # is integral. Sample the intervals between possible changes of order.
    t = [0.0, 0.5]
    for m in range(1, int(2 * r) + 1):
        for d in range(int(2 * r) + 1):
            a = r * r / (m * m + d * d) - 0.25
            if a < 0:
                break
            v = m * sqrt(a) - d / 2
            t.append(abs(v - round(v)))
    t.sort()
    return [0.0, 0.5] + [(x + y) / 2 for x, y in zip(t, t[1:]) if y - x > 1e-11]


def bands(radius, t):
    # Scale the geometry once. All bound propagation then uses integers.
    d = GRID
    y0 = round(t * d)
    r = int(radius * d)
    out = []
    for i in range(-int(radius) - 2, int(radius) + 1):
        y = i * d + y0
        v = r * r - max(abs(y), abs(y + d)) ** 2
        if v >= 0:
            w = isqrt(v)
            if 2 * w >= d:
                out.append((i, w, 2 * w // d))
    return out


def step(incoming, used, next_limit):
    # 2p+q cells here force p+2q in the next row.
    return {
        2 * (used - u) - 3 * p
        for u in incoming
        if u <= used
        for p in range((used - u) // 2 + 1)
        if 2 * (used - u) - 3 * p <= next_limit
    }


def possible(counts):
    left = {0}
    for i, n in enumerate(counts):
        left = step(left, n, counts[i + 1] if i + 1 < len(counts) else 0)
        if not left:
            return False
    return True


def profiles(n, r, seed, limit=480):
    rng = Random(seed)
    samples = phases(r)
    rng.shuffle(samples)
    pool = []
    seen = set()
    for t in samples:
        rows = bands(r, t)
        spare = sum(k for i, w, k in rows) - 3 * n
        if spare < 0:
            continue
        # Keep work bounded even for looser exploratory circles.
        work = 0

        def visit(j, holes, counts, inc):
            nonlocal work
            work += 1
            if work > 2100 or len(pool) >= limit:
                return
            if j == len(rows):
                if holes:
                    return
                ids = [a for a, v in enumerate(counts) if v]
                a, b = ids[0], ids[-1] + 1
                cc = counts[a:b]
                ww = [w for _, w, _ in rows[a:b]]
                # Duplicate integer span bounds imply the same possible orders.
                k = (
                    cc,
                    tuple(
                        (x + y) // GRID for i, x in enumerate(ww) for y in ww[: i + 1]
                    ),
                )
                if k in seen:
                    return
                seen.add(k)
                gaps = [2 * w / GRID - c for c, w in zip(cc, ww) if c]
                f = (
                    round(
                        100
                        * sum(
                            log(0.03 + g) * sqrt(c)
                            for g, c in zip(
                                [2 * w / GRID - c for c, w in zip(cc, ww)], cc
                            )
                        )
                        / n
                    ),
                    round(100 * min(gaps)),
                    round(100 * max(gaps)),
                    sum(x == 1 for x in cc) * 10,
                    sum(x % 2 for x in cc),
                    sum(abs(x - y) for x, y in zip(cc, cc[::-1])),
                    len(cc),
                    round(100 * t),
                    rng.randrange(-20, 21),
                )
                pool.append((rows[a:b], cc, f))
                return
            cap = rows[j][2]
            nxt = rows[j + 1][2] if j + 1 < len(rows) else 0
            options = list(range(min(holes, cap) + 1))
            rng.shuffle(options)
            for h in options:
                v = step(inc, cap - h, nxt)
                if v:
                    visit(j + 1, holes - h, counts + (cap - h,), v)

        visit(0, spare, (), {0})
        if len(pool) >= limit:
            break
    return pool


def cover(rows, counts, rule, seed, budget):
    d = GRID
    lo = []
    hi = []
    before = []
    after = []
    band = []
    offset = []
    remaining = list(counts)
    for j, (band_info, n) in enumerate(zip(rows, counts)):
        # Circular profiles are symmetric. Polygon profiles provide the
        # left and right endpoints separately in the same integer units.
        _, w, _ = band_info
        left, right = w if isinstance(w, tuple) else (-w, w)
        offset.append(len(lo))
        for k in range(n):
            i = len(lo)
            before.append(i - 1 if k else -1)
            after.append(i + 1 if k + 1 < n else -1)
            lo.append(k * d + left)
            hi.append((k - n) * d + right)
            band.append(j)
    n = len(lo)
    choices = [[] for _ in lo]
    rng = Random(seed)
    for j, nj in enumerate(counts):
        for h in (j - 1, j + 1):
            if not 0 <= h < len(counts):
                continue
            for k in range(nj - 1):
                a = offset[j] + k
                b = a + 1
                for u in range(counts[h]):
                    c = offset[h] + u
                    for s in (0, 1):
                        gap = min(hi[a], hi[b] - d, hi[c] - s * d) - max(
                            lo[a], lo[b] - d, lo[c] - s * d
                        )
                        if gap < 0:
                            continue
                        features = (
                            gap * 20 // d,
                            abs(2 * k + 2 - nj),
                            abs(2 * j + 1 - len(counts)),
                            nj,
                            counts[h],
                            (h - j) * 10,
                            s * 10,
                            (k + j) % 2 * 10,
                            rng.randrange(-20, 21),
                        )
                        item = (
                            value(rule["move"], features),
                            rng.getrandbits(30),
                            a,
                            b,
                            c,
                            s,
                        )
                        for i in (a, b, c):
                            choices[i].append(item)
    for items in choices:
        items.sort(reverse=True)
    ties = [[] for _ in lo]
    used = bytearray(n)
    trail = []
    picked = []
    nodes = dead = peak = 0
    allowed = lru_cache(maxsize=2000)(possible)

    def bind(a, b, c, s):
        ties[a].extend(((b, d), (c, s * d)))
        ties[b].append((a, -d))
        ties[c].append((a, -s * d))
        todo = [a, b, c]
        while todo:
            i = todo.pop()
            l = lo[i]
            u = hi[i]
            if before[i] >= 0:
                l = max(l, lo[before[i]] + d)
            if after[i] >= 0:
                u = min(u, hi[after[i]] - d)
            for j, v in ties[i]:
                l = max(l, lo[j] - v)
                u = min(u, hi[j] - v)
            if l > u:
                return False
            if l != lo[i] or u != hi[i]:
                trail.append((i, lo[i], hi[i]))
                lo[i] = l
                hi[i] = u
                if before[i] >= 0:
                    todo.append(before[i])
                if after[i] >= 0:
                    todo.append(after[i])
                todo.extend(j for j, _ in ties[i])
        return True

    order = sorted(
        range(n),
        key=lambda i: value(
            rule["cell"],
            (
                abs(2 * band[i] + 1 - len(rows)),
                abs(2 * (i - offset[band[i]]) + 1 - counts[band[i]]),
                len(choices[i]),
                counts[band[i]],
                int(before[i] < 0 or after[i] < 0) * 10,
                band[i],
                i % 2 * 10,
                (hi[i] - lo[i]) * 20 // d,
                rng.randrange(-20, 21),
            ),
        ),
        reverse=True,
    )

    def walk():
        nonlocal nodes, dead, peak
        if nodes >= budget:
            return None
        nodes += 1
        peak = max(peak, len(picked))
        if 3 * len(picked) == n:
            return [
                (lo[a], rows[band[a]][0], s, band[c] - band[a]) for a, b, c, s in picked
            ]
        if rule["balance"] and not allowed(tuple(remaining)):
            return None
        least = n * n + 1
        options = None
        for i in order:
            if used[i]:
                continue
            good = []
            for _, __, a, b, c, s in choices[i]:
                if used[a] or used[b] or used[c]:
                    continue
                if max(lo[a], lo[b] - d, lo[c] - s * d) <= min(
                    hi[a], hi[b] - d, hi[c] - s * d
                ):
                    good.append((a, b, c, s))
                    if len(good) >= least:
                        break
            if not good:
                dead += 1
                return None
            if len(good) < least:
                least = len(good)
                options = good
        for a, b, c, s in options:
            if nodes >= budget:
                break
            old = len(trail)
            if bind(a, b, c, s):
                picked.append((a, b, c, s))
                used[a] = used[b] = used[c] = 1
                j = band[a]
                h = band[c]
                remaining[j] -= 2
                remaining[h] -= 1
                z = walk()
                if z is not None:
                    return z
                remaining[j] += 2
                remaining[h] += 1
                used[a] = used[b] = used[c] = 0
                picked.pop()
            ties[a].pop()
            ties[a].pop()
            ties[b].pop()
            ties[c].pop()
            while len(trail) > old:
                i, l, u = trail.pop()
                lo[i] = l
                hi[i] = u
        return None

    p = walk()
    return p, nodes, dead, peak


def search(q, rule, pool):
    validate(rule)
    from .tile_policy import budget

    nodes = tried = capped = peak = dead = 0
    per, total, limit = budget(q["effort"])
    winner = None
    score = None
    hit = None
    # Identical input pool, random tie seeds and node caps for each arm.
    ids = sorted(
        range(len(pool)), key=lambda i: value(rule["profile"], pool[i][2]), reverse=True
    )
    for i in ids:
        if tried >= limit or nodes >= total:
            break
        rows, cc, _ = pool[i]
        b = min(per, total - nodes)
        p, v, f, h = cover(rows, cc, rule, q["seed"] + i, b)
        tried += 1
        nodes += v
        dead += f
        peak = max(peak, h)
        capped += int(v == b and p is None)
        if p is None:
            continue
        w = tile_fit.fit(p)
        r = tile_check.measure(w)
        if score is None or r < score:
            winner = w
            score = r
            hit = i
        # Continue through a few more layouts only in the deeper arm.
        if q["effort"] < 2 or tried >= limit // 2:
            break
    return dict(
        profiles=len(pool),
        tried=tried,
        nodes=nodes,
        dead=dead,
        capped=capped,
        peak=peak,
        chosen=hit,
        w=winner,
        r2=str(score) if score is not None else None,
    )
