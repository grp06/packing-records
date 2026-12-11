"""Continuous proposals for approximate regrouping. Numerical diagnostics
are search hints only. The two acceptance checks never rely on them.
"""

import warnings

import numpy as np
from scipy.optimize import OptimizeWarning, linprog
from scipy.sparse import csr_matrix

from . import spin_move as motion
from . import spin_step as pose


def pressure(w):
    """Which rigid pieces impede an inward move in one local linearization?

    Only near faces enter. At a corner choose one separation side. The dual
    can be nonunique, so rank by a rounded load and keep random controls.
    """
    x, S, N = pose.unpack(w)
    k = 3 * len(S)
    top = motion.score(x, S, N)
    fixed, alternatives = motion.contact(x, S, 0.04, 0.02, "hold")
    for group in alternatives:
        fixed.extend(max(group, key=lambda g: min(row[0] for row in g)))
    rows = []
    cols = []
    values = []
    rhs = []
    owners = []

    def add(b, p, terms):
        for j, a in terms:
            if a:
                rows.append(len(rhs))
                cols.append(j)
                values.append(a)
        rhs.append(b)
        owners.append(p)

    for gap, i, a, j, b in fixed:
        add(
            gap,
            (i, j),
            [(3 * i + t, -a[t]) for t in range(3)]
            + [(3 * j + t, -b[t]) for t in range(3)],
        )
    for i, V in enumerate(motion.corners(x, S)):
        for p in np.unique(V.reshape(-1, 2), axis=0):
            u = x[i, :2] + p
            for a in N if N is not None else [u / max(1e-20, np.linalg.norm(u))]:
                g = top - a @ u
                if g < 1:
                    add(
                        g,
                        (i,),
                        [
                            (3 * i, a[0]),
                            (3 * i + 1, a[1]),
                            (3 * i + 2, (p @ motion.J) @ a),
                            (k, 1),
                        ],
                    )
    A = csr_matrix((values, (rows, cols)), shape=(len(rhs), k + 1))
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=OptimizeWarning)
        z = motion.serial(
            linprog,
            np.r_[np.zeros(k), -1.0],
            A_ub=A,
            b_ub=rhs,
            bounds=[(-0.04, 0.04), (-0.04, 0.04), (-0.02, 0.02)] * len(S) + [(-2, 2)],
            method="highs-ds",
        )
    if not z.success:
        raise ValueError("pressure diagnostic failed")
    weight = np.zeros(len(S))
    for m, indices in zip(z.ineqlin.marginals, owners):
        for i in indices:
            weight[i] += abs(m)
    return [
        int(round(100 * np.sqrt(t / max(1e-12, float(weight.max()))))) for t in weight
    ]


def relax(w, menu, ids, seed, calls):
    x, S, N = pose.unpack(w)
    if ids is not None:
        x, S = menu.place(ids)
    # New groups can start in slight collision. A first constrained move
    # from there often costs much less than uniformly spreading the pieces.
    # Retain the best repaired shape separately, then rationalize all turns.
    span, turn = (0.17, 0.058) if ids is not None else (0.045, 0.021)
    y, _, history = motion.improve(
        x, S, N, seed, span, turn, calls, "hold", 0.0005, 0.0005, 0
    )
    return dict(w=pose.freeze(w, y, S), lp=sum(v[1] for v in history))
