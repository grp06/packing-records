"""Disk proposals and shared motion constraints for freely rotating L trominoes.

A mixed integer solve selects a cover by triples and their common first
order motion. Then continuous steps recompute the actual rotating bars.
Neither linearization is a feasibility test. coupled_fit verifies the
returned rational coordinates independently.
"""

import math
import warnings
from fractions import Fraction as F
from itertools import combinations

import numpy as np
from scipy import sparse
from scipy.optimize import Bounds, LinearConstraint, OptimizeWarning, linprog, milp

from . import spin_check as ck
from .coupled_fit import MAX_ITER, NO_SOLUTION, prepare, wrap

ROT = np.array([[0.0, 1.0], [-1.0, 0.0]])
WIDTH = np.array([[1.0, 0.5], [0.5, 1.0]])
V = np.array([[-1, -1], [-1, 1], [1, -1], [1, 1]])


def frames(x):
    a = np.stack((np.cos(x[:, 2]), np.sin(x[:, 2])), axis=1)
    return np.stack((a, a @ ROT), axis=1)


def vertices(x, s):
    f = frames(x)
    o = (f * s[:, :, None]).reshape(-1, 2) * 0.5
    b = np.repeat(x[:, :2], 2, axis=0) + o
    B = np.arange(len(b))
    v = np.einsum("nvi,nij->nvj", V * WIDTH[B % 2, None, :], f[B // 2])
    y = (b[:, None, :] + v).reshape(-1, 2)
    return y, (v + o[:, None, :]).reshape(-1, 2) @ ROT


def wall(x, s):
    y, spin = vertices(x, s)
    d = np.linalg.norm(y, axis=1)
    e = y / np.where(d > 0, d, 1.0)[:, None]
    jac = np.column_stack((e, np.sum(e * spin, axis=1)))
    return d, jac


def gaps(x, s, window):
    """Linearize both possible signs of the relative turn at near bar contacts.

    Match the second rectangle's axes to the first modulo a quarter turn.
    At parallel faces the two one-sided derivatives can have different
    controlling normals. A divided difference avoids subtracting tiny gaps.
    """
    f = frames(x)
    o = (f * s[:, :, None]).reshape(-1, 2) * 0.5
    b = np.repeat(x[:, :2], 2, axis=0) + o
    J, K = np.triu_indices(len(b), 1)
    v = b[K] - b[J]
    m = (J // 2 != K // 2) & (np.sum(v * v, axis=1) < (math.sqrt(5) + window) ** 2)
    i, j, v = J[m], K[m], v[m]
    return contact_rows(
        i,
        j,
        v,
        np.repeat(f, 2, axis=0),
        np.repeat(x[:, 2], 2),
        WIDTH[np.arange(len(b)) % 2],
        o,
        window,
    )


def contact_rows(i, j, v, f, angle, width, o, window, both=False):
    """Rows for two rectangles. Also used for the individual square cells."""
    a = angle[j] - angle[i]
    turns = np.rint(a / (math.pi / 2)).astype(int)
    a -= turns * (math.pi / 2)
    co, si = np.cos(a), np.sin(a)
    u = f[i]
    t = f[j].copy()
    w = width[j].copy()
    for k, M in enumerate((-ROT, -np.eye(2), ROT), 1):
        mask = turns % 4 == k
        t[mask] = M @ t[mask]
    odd = turns % 2 != 0
    w[odd] = w[odd, ::-1]
    W = width[i], w
    sign = [
        np.where(np.sum(normal * v[:, None, :], axis=2) < 0, -1.0, 1.0)
        for normal in (u, t)
    ]
    g = np.empty((len(i), 2, 2, 2))
    for l, normal in enumerate((u, t)):
        h = (
            sign[l] * np.sum(normal * v[:, None, :], axis=2)
            - W[l]
            - co[:, None] * W[1 - l]
        )
        z = si[:, None] * W[1 - l][:, ::-1]
        g[:, :, 0, l] = h + z
        g[:, :, 1, l] = h - z
    choices = g.max(axis=3).min(axis=2)
    rows = np.flatnonzero(choices.max(axis=1) < window)
    if both:
        rows = np.repeat(rows, 2)
        axis = np.arange(len(rows)) % 2
    else:
        axis = choices.argmax(axis=1)[rows]
    vals = g[rows, axis]
    vi = v[rows]
    sg = sign[0][rows, axis]
    sj = sign[1][rows, axis]
    sn, cs = si[rows], co[rows]
    P, Q = i[rows], j[rows]
    wi, wj = W[0][rows, axis], W[1][rows, axis]
    hi, hj = W[0][rows, 1 - axis], W[1][rows, 1 - axis]
    e = u[rows, axis] * sg[:, None]
    base = np.sum(vi * ((sn / (1 + cs))[:, None] * e - e @ ROT), axis=1) + (
        sn / (1 + cs)
    ) * (wj - wi)
    side = np.array([-1.0, 1.0])
    owner = ((base[:, None] * side + (hi - hj)[:, None]) < 0).astype(int)
    idx = np.arange(len(rows))[:, None], [0, 1]
    actual = vals[(*idx, owner)]
    mask = (actual < choices[rows, axis, None] - 1e-12) | (sg != sj)[:, None]
    owner = np.where(mask, vals.argmax(axis=2), owner)
    normals = np.where(
        owner[:, :, None], t[rows, axis, None, :] * sj[:, None, None], e[:, None, :]
    )
    dwidth = -sn[:, None] * np.where(owner, wi[:, None], wj[:, None]) + side * cs[
        :, None
    ] * np.where(owner, hi[:, None], hj[:, None])
    spin = np.sum((normals @ ROT) * vi[:, None, :], axis=2)
    di = (
        -np.sum(normals * (o[P] @ ROT)[:, None, :], axis=2)
        + (1 - owner) * spin
        + dwidth
    )
    dj = np.sum(normals * (o[Q] @ ROT)[:, None, :], axis=2) + owner * spin - dwidth
    jac = np.concatenate((-normals, di[:, :, None], normals, dj[:, :, None]), axis=2)
    return P, Q, vals[(*idx, owner)], jac, choices[rows]


def merit(x, s):
    d = wall(x, s)[0].max()
    g = gaps(x, s, 0.001)[-1]
    return d + 15 * max(0.0, -g.max(axis=1).min(initial=0.0))


def solve(fn, *args, options, **kw):
    # Explicitly request one thread, including the MIP solver. Never retry
    # with an unspecified pool size if another client initialized HiGHS.
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message="Unrecognized options.*", category=OptimizeWarning
        )
        warnings.filterwarnings(
            "ignore", message="Unrecognized options.*", category=RuntimeWarning
        )
        z = fn(*args, options=dict(options, threads=1, parallel=False), **kw)
    if z.status == 4 and "Not Set" in z.message:
        raise RuntimeError(
            "HiGHS could not start serially. Run this fit in a fresh worker with one thread."
        )
    return z


def linear(x, s, r):
    P, Q, g, J, _ = gaps(x, s, max(0.003, 9 * r))
    d, a = wall(x, s)
    top = d.max()
    w = np.flatnonzero(d > top - max(0.01, 6 * r))
    n = 3 * len(x)
    nr = 2 * len(P) + len(w)
    A = np.zeros((nr, n + 1))
    ids = np.repeat(np.column_stack((P // 2, Q // 2)), 2, axis=0)
    cols = (ids[:, :, None] * 3 + np.arange(3)).reshape(-1, 6)
    A[np.arange(len(cols))[:, None], cols] = -J.reshape(-1, 6)
    A[2 * len(P) + np.arange(len(w))[:, None], (w // 8)[:, None] * 3 + np.arange(3)] = (
        a[w]
    )
    A[2 * len(P) :, -1] = -1
    # Penalize the absolute step weakly to choose sparse motions on flat faces.
    A = sparse.bmat(
        [
            [sparse.csr_matrix(A), None],
            [sparse.eye(n, n + 1), -sparse.eye(n)],
            [-sparse.eye(n, n + 1), -sparse.eye(n)],
        ],
        format="csr",
    )
    rhs = np.r_[g.ravel(), top - d[w], np.zeros(2 * n)]
    c = np.r_[np.zeros(n), 1.0, np.full(n, 1e-6)]
    bounds = [(-r, r)] * n + [(None, None)] + [(0, r)] * n
    bounds[2] = (0, 0)  # remove common rotational freedom
    z = solve(
        linprog,
        c,
        A_ub=A,
        b_ub=rhs,
        bounds=bounds,
        method="highs-ds",
        options={
            "maxiter": MAX_ITER,
            "primal_feasibility_tolerance": 1e-10,
            "dual_feasibility_tolerance": 1e-10,
        },
    )
    return z, top


def correct(x, s, q, d):
    r = q["correction"]
    score = merit(x, s)
    n = 3 * len(x)
    for _ in range(q["steps"]):
        z, top = linear(x, s, r)
        d["steps"] += 1
        d["iterations"] += int(z.nit or 0)
        if not z.success:
            break
        pred = score - top - z.x[n]
        if pred < 1e-11:
            break
        y = x + z.x[:n].reshape(-1, 3)
        new = merit(y, s)
        gain = score - new
        if gain > 0:
            x, score = y, new
        if gain < 0.1 * pred:
            r *= 0.25
        elif gain > 0.72 * pred:
            r = min(0.08, r * 1.6)
        if r < 2e-11:
            break
    return x


class Model:
    """Sparse inequalities and optional implications with bounds from the box."""

    def __init__(self, n, r, a, costs):
        self.low = [-r, -r, -a] * n + [-0.2] + [0] * len(costs)
        self.high = [r, r, a] * n + [0.1] + [1] * len(costs)
        self.c = [0.0] * (3 * n) + [1.0] + costs
        self.ints = [0] * (3 * n + 1) + [1] * len(costs)
        self.rows, self.cols, self.values, self.lb, self.ub = [], [], [], [], []

    def bit(self):
        self.low.append(0)
        self.high.append(1)
        self.c.append(0.0)
        self.ints.append(1)
        return len(self.c) - 1

    def add(self, q, lo, hi=np.inf, guard=None, active=1, skip=()):
        if guard is not None or skip:
            h = lo - sum(v * (self.low[i] if v >= 0 else self.high[i]) for i, v in q)
            if h <= 0:
                return
            if guard is not None:
                if active:
                    q = q + [(guard, -h)]
                    lo -= h
                else:
                    q = q + [(guard, h)]
            q = q + [(bit, h) for bit in skip]
        self.rows.extend([len(self.lb)] * len(q))
        self.cols.extend(i for i, v in q)
        self.values.extend(v for i, v in q)
        self.lb.append(lo)
        self.ub.append(hi)

    def run(self, q, seed):
        c = self.c
        if q["noise"]:
            c = (
                np.asarray(c)
                + np.random.default_rng(seed).normal(size=len(c)) * q["noise"]
            )
        A = sparse.coo_matrix(
            (self.values, (self.rows, self.cols)), shape=(len(self.lb), len(c))
        ).tocsr()
        return solve(
            milp,
            c,
            integrality=self.ints,
            bounds=Bounds(self.low, self.high),
            constraints=LinearConstraint(A, self.lb, self.ub),
            options={"node_limit": q["limit"], "mip_rel_gap": 1e-5},
        )


def axial_contacts(M, X, q, d):
    """Pilot linearization around parallel squares, with an axis bit at corners."""
    r, a, tol = q["r"], q["a"], q["tol"]
    for i, j in combinations(range(len(X)), 2):
        b = X[j] - X[i]
        if max(abs(b)) > 1 + 2 * r + 1.5 * a:
            continue
        alternatives = [k for k in range(2) if abs(b[k]) > 1 - 2 * r - 1.5 * a]
        if not alternatives:
            raise ValueError("outside axial chart")
        guard = None
        if len(alternatives) == 2:
            guard = M.bit()
            d["corners"] += 1
        for k in alternatives:
            sg = np.sign(b[k])
            z = sg * (b @ (np.eye(2)[k] @ ROT))
            if abs(z) <= tol:
                z = 0.0
            for side in [-1, 1]:
                terms = [
                    (3 * j + k, sg),
                    (3 * i + k, -sg),
                    (3 * i + 2, 0.5 * side),
                    (3 * j + 2, -0.5 * side),
                    (3 * (j if z * side > 0 else i) + 2, z),
                ]
                M.add(terms, 1 - abs(b[k]), guard=guard, active=k)


def local_contacts(M, X, U, theta, q, d, share):
    """For mixed input orientations test both pairs of near-aligned normals.

    Discard a branch only when the motion box cannot satisfy its rows.
    A selected triple already joins its own cells and disables these rows.
    """
    reach = math.sqrt(2) * (1 + 2 * q["r"]) + 0.01
    i, j = np.triu_indices(len(X), 1)
    v = X[j] - X[i]
    keep = np.sum(v * v, axis=1) <= reach**2
    P, Q, g, J, _ = contact_rows(
        i[keep],
        j[keep],
        v[keep],
        U,
        theta,
        np.full_like(X, 0.5),
        np.zeros_like(X),
        np.inf,
        both=True,
    )
    for t in range(0, len(P), 2):
        i, j = int(P[t]), int(Q[t])
        cols = [3 * p + k for p in (i, j) for k in range(3)]
        choices = []
        for h in [t, t + 1]:
            rows = [(list(zip(cols, row)), -gap) for row, gap in zip(J[h], g[h])]
            if all(
                sum(abs(a) * M.high[k] for k, a in terms) >= rhs - 1e-10
                for terms, rhs in rows
            ):
                choices.append(rows)
        skip = share.get((i, j), ())
        if not choices:
            M.add([(bit, 1) for bit in skip], 1)
            continue
        guard = None
        if len(choices) == 2:
            d["corners"] += 1
            guard = M.bit()
        for side, rows in enumerate(choices):
            for terms, rhs in rows:
                M.add(terms, rhs, guard=guard, active=side, skip=skip)


def link(M, q, X, theta, U, axial, P, old, polygon=False):
    N = 3 * len(X)
    load = [[] for i in X]
    share = {}
    # Selecting a triple ties each arm to its elbow. A quarter turn
    # leaves a square unchanged, so only the angle modulo pi/2 matters.
    for z, (i, j, k, h, v) in enumerate(P):
        bit = N + 1 + z
        for p in [i, j, k]:
            load[p].append((bit, 1))
        if not axial:
            for pair in combinations(sorted((i, j, k)), 2):
                share.setdefault(pair, []).append(bit)
        for p, axis, sign in [(j, 0, h), (k, 1, v)]:
            u = sign * U[i, axis]
            for component in range(3):
                terms = [(3 * p + component, 1), (3 * i + component, -1)]
                rhs = wrap(theta[i] - theta[p])
                if component < 2:
                    # Preserve the evaluation order used by each recorded experiment.
                    if polygon:
                        rhs = u[component] + X[i, component] - X[p, component]
                    else:
                        rhs = u[component] - (X[p, component] - X[i, component])
                    if polygon or (u @ ROT)[component]:
                        terms.append((3 * i + 2, -(u @ ROT)[component]))
                for direction in (-1, 1):
                    M.add(
                        [(col, direction * coefficient) for col, coefficient in terms],
                        direction * rhs,
                        guard=bit,
                    )
    for row in load:
        M.add(row, 1, 1)
    if q["force"]:
        M.add([(N + 1 + j, -1) for j, p in enumerate(P) if p in old], 1 - len(old))
    return share


def solution(z, d, X, theta, P, old, start):
    n = len(X)
    N = 3 * n
    # SciPy can label HiGHS solution limits as an unrecognized status.
    # Keep a usable incumbent and expose the limit to the learning policy.
    status = int(z.status)
    if status == 4 and "HiGHS Status 16:" in z.message:
        status = 1
    dual = z.mip_dual_bound
    d.update(
        milp_status=status,
        nodes=int(z.mip_node_count or 0),
        dual=float(dual) if dual is not None and math.isfinite(dual) else None,
    )
    if status == 0 and z.x is None:
        raise RuntimeError("HiGHS reported an optimum without coordinates")
    if status not in (0, 1) or z.x is None:
        d["reason"] = NO_SOLUTION[status]
        return None
    use = [p for j, p in enumerate(P) if z.x[N + 1 + j] > 0.5]
    if len(use) != len(old) or sorted(t for p in use for t in p[:3]) != list(range(n)):
        d["reason"] = "invalid_cover"
        return None
    d.update(
        same=len(old.intersection(use)),
        pred=float(start + z.x[N]),
        objective=float(z.fun),
        chosen=[list(p) for p in use],
    )
    Y = z.x[:N].reshape(-1, 3).copy()
    Y[:, :2] += X
    Y[:, 2] += theta
    return Y[[p[0] for p in use]], np.array([p[3:] for p in use])


def joint(w, q, seed, d):
    x, s, X, theta, U, axial, P, old = prepare(w, q)
    x, s, X, theta, U = map(np.asarray, (x, s, X, theta, U))
    n = len(X)
    d["tiles"] = len(P)
    N = 3 * n
    start = wall(x, s)[0].max()
    M = Model(n, q["r"], q["a"], [0 if p in old else q["penalty"] / len(x) for p in P])
    share = link(M, q, X, theta, U, axial, P, old)
    for i in range(n):
        for v in V @ U[i] / 2:
            p = X[i] + v
            radius = np.linalg.norm(p)
            if radius > start - 0.4:
                u = p / radius
                M.add(
                    [
                        (N, 1),
                        (3 * i, -u[0]),
                        (3 * i + 1, -u[1]),
                        (3 * i + 2, -u @ (v @ ROT)),
                    ],
                    radius - start,
                )
    if axial:
        axial_contacts(M, X, q, d)
    else:
        local_contacts(M, X, U, theta, q, d, share)
    z = M.run(q, seed)
    return solution(z, d, X, theta, P, old, start)


def freeze(x, s, m=0, rotation="0"):
    # Round each turn via its half-angle tangent. If needed, raise the
    # exact minimum radial expansion to an 18-place rational grid to
    # keep the output integers short. Recheck every pair afterwards.
    D = 10**15
    pieces = [
        [
            round(i * D),
            round(j * D),
            int(h),
            int(k),
            str(F(round(math.tan(a / 2) * D), D)),
        ]
        for (i, j, a), (h, k) in zip(x, s)
    ]
    w = {"m": m, "count": len(x), "d": D, "rotation": rotation, "pieces": pieces}
    scale = ck.scale(w)
    if scale > 1:
        g = 10**18
        p = math.ceil(scale * g)
        w.update(d=D * g, pieces=[[i * p, j * p, h, k, t] for i, j, h, k, t in pieces])
    return w


def propose(w, q, seed, d):
    with np.errstate(divide="raise", invalid="raise", over="raise"):
        proposal = joint(w, q, seed, d)
        if proposal is None:
            return None
        x, s = proposal
        y = correct(x, s, q, d)
        d["reason"] = "invalid_candidate"
        return freeze(y, s)
