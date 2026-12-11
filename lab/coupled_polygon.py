"""Choose a cover and motion together inside a regular polygon.

Each cell has its own angle chart. Project each moving vertex onto the
actual tray normals, scaled to side length. Correction can spend temporary
overlap slack. Only the separately checked rational result can be retained.
"""

import math
from fractions import Fraction

import numpy as np
from scipy import sparse
from scipy.optimize import linprog

from . import coupled_motion as cm
from .coupled_fit import MAX_ITER, prepare, supported
from .spin_move import walls
from .spin_step import freeze


def wall(x, s, normals):
    points, spin = cm.vertices(x, s)
    return (points @ normals.T).ravel(), np.column_stack(
        (np.tile(normals, (len(points), 1)), (spin @ normals.T).ravel())
    )


def merit(x, s, normals, penalty):
    size = wall(x, s, normals)[0].max()
    gap = cm.gaps(x, s, 0.001)[-1]
    overlap = max(0.0, -gap.max(axis=1).min(initial=0.0))
    return float(size + penalty * overlap), float(overlap)


def linear(x, s, normals, r, penalty):
    # One common nonnegative slack covers the worst current collision.
    # The wall variable remains free. Pinning an angle would remove real
    # degrees of freedom here because the tray does not co-rotate.
    p, q, g, J, _ = cm.gaps(x, s, max(0.003, 9 * r))
    d, a = wall(x, s, normals)
    top = d.max()
    wi = np.flatnonzero(d > top - max(0.01, 12 * r))
    n = 3 * len(x)
    A = np.zeros((2 * len(p) + len(wi), n + 2))
    ids = np.repeat(np.column_stack((p // 2, q // 2)), 2, axis=0)
    cols = (ids[:, :, None] * 3 + np.arange(3)).reshape(-1, 6)
    A[np.arange(len(cols))[:, None], cols] = -J.reshape(-1, 6)
    A[: len(cols), -1] = -1
    A[
        len(cols) + np.arange(len(wi))[:, None],
        (wi // (8 * len(normals)))[:, None] * 3 + np.arange(3),
    ] = a[wi]
    A[len(cols) :, -2] = -1
    A = sparse.bmat(
        [
            [sparse.csr_matrix(A), None],
            [sparse.eye(n, n + 2), -sparse.eye(n)],
            [-sparse.eye(n, n + 2), -sparse.eye(n)],
        ],
        format="csr",
    )
    z = cm.solve(
        linprog,
        np.r_[np.zeros(n), 1.0, penalty, np.full(n, 1e-6)],
        A_ub=A,
        b_ub=np.r_[g.ravel(), top - d[wi], np.zeros(2 * n)],
        bounds=[(-r, r)] * n + [(None, None), (0, None)] + [(0, r)] * n,
        method="highs-ds",
        options={
            "maxiter": MAX_ITER,
            "primal_feasibility_tolerance": 1e-10,
            "dual_feasibility_tolerance": 1e-10,
        },
    )
    return z, top


def repair(x, s, normals, q, d):
    r = q["correction"]
    penalty = q["overlap"]
    now, bad = merit(x, s, normals, penalty)
    n = 3 * len(x)
    for _ in range(q["steps"]):
        z, top = linear(x, s, normals, r, penalty)
        d["steps"] += 1
        d["iterations"] += int(z.nit or 0)
        if not z.success:
            break
        pred = top + z.x[n] + penalty * z.x[n + 1]
        if now - pred < 1e-11:
            break
        y = x + z.x[:n].reshape(-1, 3)
        score, overlap = merit(y, s, normals, penalty)
        quality = (now - score) / (now - pred)
        if score < now:
            x, now, bad = y, score, overlap
        if quality < 0.1:
            r *= 0.25
        elif quality > 0.72:
            r = min(0.14, r * 1.6)
        if r < 2e-11:
            break
    return x, bad


def joint(w, normals, q, seed, d):
    x, s, X, theta, U, axial, menu, old = prepare(w, q)
    menu, counts = supported(menu, old, len(X))
    d.update(tiles=len(menu), enumeration=counts)
    x, s, X, theta, U = map(np.asarray, (x, s, X, theta, U))
    start = wall(x, s, normals)[0].max()
    n = 3 * len(X)
    rng = np.random.default_rng(seed)
    prices = [
        0.0 if t in old else float(rng.normal(q["penalty"], q["noise"])) for t in menu
    ]
    M = cm.Model(len(X), q["r"], q["a"], prices)
    M.low[n], M.high[n] = -0.6, 0.6
    shared = cm.link(M, q, X, theta, U, axial, menu, old, polygon=True)
    for i, p in enumerate(X):
        for v in cm.V @ U[i] / 2:
            for u in normals:
                b = u @ (p + v) - start
                spin = u @ (v @ cm.ROT)
                # Omit only rows inactive throughout the linearized box.
                if b < M.low[n] - q["r"] * abs(u).sum() - q["a"] * abs(spin):
                    continue
                M.add(
                    [(n, 1), (3 * i, -u[0]), (3 * i + 1, -u[1]), (3 * i + 2, -spin)], b
                )
    cm.local_contacts(M, X, U, theta, q, d, shared)
    z = M.run(dict(q, noise=0), seed)
    return cm.solution(z, d, X, theta, menu, old, start)


def propose(w, q, seed, d):
    normals = walls(w["m"], 2 * math.atan(float(Fraction(w["rotation"]))))
    with np.errstate(divide="raise", invalid="raise", over="raise"):
        result = joint(w, normals, q, seed, d)
        if result is None:
            return None
        d["reason"] = "invalid_candidate"
        x, s = result
        y, bad = repair(x, s, normals, q, d)
        if bad >= 0.005:
            return None
        v = freeze(w, y, s)
        # Near the half-angle chart pole an exact repair can have an
        # enormous denominator. Round the expansion upward in that case.
        if v["d"].bit_length() > 300 or any(
            t.bit_length() > 300 for p in v["pieces"] for t in p[:2]
        ):
            return cm.freeze(y, s, w["m"], w["rotation"])
        return v
