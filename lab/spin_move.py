"""Search motions of individually rotating L pieces.

The elbow centre lies in BOTH bars. Radially dilating these centres
(without resizing the bars) can repair every small rounding collision.
"""

import math
import warnings
from functools import lru_cache

import numpy as np
from scipy.optimize import OptimizeWarning, linprog
from scipy.sparse import csr_matrix

from .tile_policy import value


def serial(fn, *args, options=None, **kw):
    # An existing HiGHS pool can refuse a change of size. Keep the
    # serial algorithm, without trying to resize that process-wide pool.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Unrecognized options.*")
        opt = dict(options or {}, parallel=False)
        z = fn(*args, options=dict(opt, threads=1), **kw)
        if z.status == 4 and "Not Set" in z.message:
            z = fn(*args, options=opt, **kw)
        return z


J = np.array([[0.0, 1.0], [-1.0, 0.0]])
V = np.array([[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]])


def frame(x):
    c = np.cos(x[:, 2])
    s = np.sin(x[:, 2])
    return np.stack([np.stack([c, s], 1), np.stack([-s, c], 1)], 1)


def corners(x, S):
    a = frame(x)
    v = np.repeat(np.broadcast_to(V, (len(x), 1, 4, 2)), 2, axis=1).copy()
    for k in (0, 1):
        v[:, k, :, k] += S[:, k, None] * (S[:, k, None] * V[None, :, k] > 0)
    return np.einsum("naki,nij->nakj", v, a)


def walls(m, phi):
    if not m:
        return None
    a = np.arange(m) * (2 * math.pi / m) + phi
    return 2 * math.tan(math.pi / m) * np.stack([np.cos(a), np.sin(a)], 1)


@lru_cache(maxsize=100)
def allpairs(n):
    i, j = np.triu_indices(n, 1)
    return (
        np.repeat(i, 4),
        np.repeat(j, 4),
        np.tile([0, 0, 1, 1], len(i)),
        np.tile([0, 1, 0, 1], len(i)),
    )


def pairs(x, span=0):
    i, j, h, k = allpairs(len(x))
    keep = ((x[j, :2] - x[i, :2]) ** 2).sum(1) < (math.sqrt(10) + span + 0.01) ** 2
    return i[keep], j[keep], h[keep], k[keep]


def gapdata(x, S, span=0):
    i, j, h, k = pairs(x, span)
    v = corners(x, S)
    f = frame(x)
    # All four axes, each pointed towards the other elbow.
    a = np.concatenate((f[i], f[j]), axis=1)
    delta = x[j, :2] - x[i, :2]
    r = (delta[:, None, :] * a).sum(2)
    a = np.where(r[:, :, None] >= 0, a, -a)
    widths = (a @ v[i, h].swapaxes(1, 2)).max(2) - (a @ v[j, k].swapaxes(1, 2)).min(2)
    return i, j, h, k, a, np.abs(r), widths, v


def repair(x, S):
    i, j, h, k, a, r, w, v = gapdata(x, S)
    ratio = (w / np.maximum(1e-18, r)).min(1)
    t = max(float(ratio.max(initial=1)), 1.0)
    y = x.copy()
    y[:, :2] *= t
    return y, t


def score(x, S, N):
    points = corners(x, S) + x[:, None, None, :2]
    if N is None:
        return float(np.sqrt((points * points).sum(3).max()))
    return float((points @ N.T).max())


def contact(x, S, span, turn, mode):
    # Each alternative is a list of inequalities g0 + a.delta_i +
    # b.delta_j >= 0. At parallel faces use the limiting velocities
    # at the two ends of their common tangential interval.
    i, j, h, k, A, r, w, v = gapdata(x, S, 3 * span)
    gap = r - w
    cut = 2.86 * span + 3.4 * turn + 0.00001
    fixed = []
    choices = []
    for z in np.flatnonzero(gap.max(1) < cut):
        p = int(i[z])
        q = int(j[z])
        u = x[p, :2] + v[p, h[z]]
        t = x[q, :2] + v[q, k[z]]

        def side(l):
            a = A[z, l]
            f = a @ J
            if l < 2:
                g = (t @ a) - (u @ a).max()
                return [
                    (
                        g[d],
                        p,
                        (-a[0], -a[1], (t[d] - x[p, :2]) @ f),
                        q,
                        (a[0], a[1], -(t[d] - x[q, :2]) @ f),
                    )
                    for d in np.flatnonzero(g <= cut + 0.00001)
                ]
            g = (t @ a).min() - (u @ a)
            return [
                (
                    g[d],
                    p,
                    (-a[0], -a[1], (u[d] - x[p, :2]) @ f),
                    q,
                    (a[0], a[1], -(u[d] - x[q, :2]) @ f),
                )
                for d in np.flatnonzero(g <= cut + 0.00001)
            ]

        options = []
        for l in range(2):
            group = [b for b in (l, l + 2) if gap[z, b] >= -cut]
            if not group:
                continue
            a = A[z, l]
            f = a @ J
            if len(group) == 2 and a @ A[z, l + 2] > 1 - 1e-14 and mode != "raw":
                lo = max((u @ f).min(), (t @ f).min())
                hi = min((u @ f).max(), (t @ f).max())
                if lo <= hi + 1e-13:
                    options.append(
                        [
                            (
                                gap[z, l],
                                p,
                                (-a[0], -a[1], y - x[p, :2] @ f),
                                q,
                                (a[0], a[1], -y + x[q, :2] @ f),
                            )
                            for y in (lo, hi)
                        ]
                    )
                    continue
            options.extend(side(b) for b in group)
        if not options:
            options = [side(gap[z].argmax())]
        if len(options) == 1:
            fixed.extend(options[0])
        else:
            choices.append(options)
    return fixed, choices


def propose(x, S, N, span, turn, seed, limit, mode, noise, penalty, rank):
    rng = np.random.default_rng(seed)
    n = len(x)
    k = 3 * n
    start = score(x, S, N)
    fixed, choices = contact(x, S, span, turn, mode)
    rows = []
    rhs = []
    cols = []
    val = []

    def add(h, terms):
        j = len(rhs)
        rhs.append(h)
        for i, a in terms:
            if a:
                rows.append(j)
                cols.append(i)
                val.append(a)
        return j

    v = corners(x, S)
    for i in range(n):
        for q in np.unique(v[i].reshape(-1, 2), axis=0):
            p = x[i, :2] + q
            for a in N if N is not None else [p / max(1e-30, np.linalg.norm(p))]:
                if a @ p < start - max(1.0, 10 * span + 10 * turn):
                    continue
                add(
                    start - a @ p,
                    [
                        (3 * i, a[0]),
                        (3 * i + 1, a[1]),
                        (3 * i + 2, (q @ J) @ a),
                        (k, -1.0),
                    ],
                )
    for i in range(k):
        add(0, [(i, 1), (k + 1 + i, -1)])
        add(0, [(i, -1), (k + 1 + i, -1)])

    def inequality(c):
        g, i, a, j, b = c
        return add(
            g,
            [(3 * i + t, -a[t]) for t in range(3)]
            + [(3 * j + t, -b[t]) for t in range(3)],
        )

    for c in fixed:
        inequality(c)
    if mode in ("hold", "mix"):
        for g in choices:

            def merit(o):
                return min((v[0] for v in o), default=100) + (
                    rng.uniform(-1, 1) * (1e-9 if mode == "hold" else 0.003 * span)
                )

            for c in max(g, key=merit):
                inequality(c)
        choices = []
    base = len(rhs)
    disj = [[[inequality(c) for c in v] for v in g] for g in choices]
    M = csr_matrix((val, (rows, cols)), shape=(len(rhs), 2 * k + 1))
    b = np.array(rhs)
    obj = np.r_[rng.normal(size=k) * noise / n, 1.0, np.full(k, penalty / n)]
    bounds = (
        [(-span, span), (-span, span), (-turn, turn)] * n + [(-2, 2)] + [(0, None)] * k
    )
    # Lazy disjunctions. Batch additional decisions along the best
    # branch when the local LP allowance is running out.
    count = 0
    stack = [(list(range(base)), set())]
    while stack and count < limit:
        keep, taken = stack.pop()
        count += 1
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=OptimizeWarning)
            q = serial(
                linprog,
                obj,
                A_ub=M[keep],
                b_ub=b[keep],
                bounds=bounds,
                method="highs-ds",
                options=dict(
                    primal_feasibility_tolerance=1e-9, dual_feasibility_tolerance=1e-9
                ),
            )
        if not q.success:
            if q.status != 2:
                raise RuntimeError(q.message)
            continue
        slack = b - M @ q.x
        bad = []
        for j, groups in enumerate(disj):
            if j in taken:
                continue
            opts = sorted(
                ((min((slack[h] for h in g), default=100), g) for g in groups),
                reverse=True,
            )
            if opts[0][0] < -1e-8:
                bad.append((opts[0][0], j, opts))
        if not bad:
            return q.x[:k].reshape(n, 3), -q.x[k], count

        def priority(item):
            loss, j, opts = item
            g = opts[0][1]
            features = (
                round(-loss * 10000),
                len(opts),
                len(g),
                round(min((b[h] for h in g), default=0) * 10000),
                round((opts[0][0] - opts[-1][0]) * 10000),
                j,
                count,
                1,
                int(rng.integers(-500, 501)),
            )
            return value(rank, features)

        bad.sort(key=priority, reverse=True)
        if len(bad) >= limit - count - 1 or mode == "batch":
            # Prefer a currently viable branch when the objective tie is close.
            more = [
                h
                for _, j, opts in bad
                for h in max(
                    opts,
                    key=lambda v: v[0] + min(0, min((b[h] for h in v[1]), default=0)),
                )[1]
            ]
            stack.append((keep + more, taken | {j for _, j, opts in bad}))
        else:
            _, j, opts = bad[0]
            for _, g in reversed(opts):
                stack.append((keep + g, taken | {j}))
    return None, 0, count


def improve(x, S, N, seed, span, turn, limit, mode, noise, penalty, rank):
    # The iterates can have second-order overlap. Keep their common
    # radial repairs separately, so repairs never dictate which contacts
    # the next step must preserve.
    best, _ = repair(x, S)
    top = score(best, S, N)
    history = []
    stale = 0
    step = span
    rot = turn
    left = limit
    for k in range(limit):
        if left <= 0:
            break
        op = mode if k == 0 or (k % 7 == 0 and mode != "hold") else "hold"
        z, pred, calls = propose(
            x, S, N, step, rot, seed + 193 * k, min(left, 12), op, noise, penalty, rank
        )
        left -= calls
        if z is None:
            history.append([op, calls, "no step"])
            x = best.copy()
            step *= 0.5
            rot *= 0.5
            if len(history) >= 2 and len(history[-2]) == 3:
                break
            continue
        y = x + z
        candidate, fac = repair(y, S)
        s = score(candidate, S, N)
        if s + 1e-12 < top:
            top = s
            best = candidate
            stale = 0
        else:
            stale += 1
        history.append([op, calls, pred, step, rot, s, fac, top])
        # Compare departure from the linear prediction to the size
        # of the predicted step. A growing error calls for shorter moves.
        raw = score(x, S, N)
        err = max(0, s - (raw - pred))
        if fac > 1.03 or s > top + max(0.01, step * 0.65):
            x = best.copy()
            step *= 0.42
            rot *= 0.42
        else:
            x = y
            if err > max(1e-10, 0.4 * abs(pred)):
                step *= 0.70
                rot *= 0.70
            elif abs(pred) > 0.001 and err < 0.1 * abs(pred):
                step = min(span * 1.7, step * 1.15)
                rot = min(turn * 1.7, rot * 1.15)
        if np.max(np.abs(z)) < 2e-9 or step < 1e-7 or stale >= 9:
            break
    return best, top, history
