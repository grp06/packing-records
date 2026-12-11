"""Choose which cells should move together, using failed motions as cuts.

A Boolean master assigns cells to tiles and decides which way each
corner contact can separate. A linear program asks if the chosen assembly
can move inward. Its multipliers suggest which bonds have to change.
These are numerical search heuristics. Every finite motion is rechecked.
"""

import warnings
from collections import defaultdict
from itertools import combinations

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, OptimizeWarning, linprog, milp
from scipy.sparse import csr_matrix

from .spin_move import J, V, repair, score, serial


def points(x, S):
    if abs(x[:, 2]).max() > 1e-10:
        raise ValueError("need parallel tiles")
    return np.array(
        [p[:2] + v for p, (h, k) in zip(x, S) for v in [(0, 0), (h, 0), (0, k)]]
    )


def tiles(X, eps):
    for i, v in enumerate(X):
        r = X - v
        near = np.flatnonzero(abs(np.linalg.norm(r, axis=1) - 1) < eps)
        for j in near:
            if abs(r[j, 1]) >= eps:
                continue
            for k in near:
                if abs(r[k, 0]) < eps:
                    yield (
                        i,
                        int(j),
                        int(k),
                        int(np.sign(r[j, 0])),
                        int(np.sign(r[k, 1])),
                    )


def rows(X, N, eps):
    n = len(X)
    V0 = X[:, None] + V
    top = np.linalg.norm(V0, axis=2).max() if N is None else (V0 @ N.T).max()
    C = []

    def add(tag, terms, constant=0):
        C.append((tag, terms, constant))

    # Unit translations and spins at the cell centres. The last
    # variable represents inward motion at the exposed corners.
    for i, vs in enumerate(V0):
        for z in vs:
            for a in [z / top] if N is None else N:
                if a @ z >= top - eps:
                    add(
                        None,
                        [
                            (3 * i, a[0]),
                            (3 * i + 1, a[1]),
                            (3 * i + 2, ((z - X[i]) @ J) @ a),
                            (3 * n, 1.0),
                        ],
                    )
    ties = []
    for i, j in combinations(range(n), 2):
        r = X[j] - X[i]
        if abs(r).max() > 1 + eps:
            continue
        tight = np.flatnonzero(abs(r) >= 1 - eps)
        if not len(tight):
            raise ValueError("cell overlap")
        choice = len(ties)
        if len(tight) == 2:
            ties.append((i, j))
        for d in tight:
            a = np.eye(2)[d] * np.sign(r[d])
            u = a @ J
            lo = max(X[i] @ u, X[j] @ u) - 0.5
            hi = min(X[i] @ u, X[j] @ u) + 0.5
            for z in [0.5 * (lo + hi)] if hi - lo < eps else [lo, hi]:
                # The relative normal velocity must be nonnegative at
                # both ends of an edge, or in one direction at a corner.
                tag = ("corner", choice, int(d)) if len(tight) == 2 else None
                add(
                    tag,
                    [
                        (3 * i, a[0]),
                        (3 * i + 1, a[1]),
                        (3 * i + 2, X[i] @ u - z),
                        (3 * j, -a[0]),
                        (3 * j + 1, -a[1]),
                        (3 * j + 2, z - X[j] @ u),
                    ],
                )
    return C, ties


def search(x, S, N, seed=0, rounds=36, eps=1e-7, prefer=0, limit=100, threshold=1e-8):
    rng = np.random.default_rng(seed)
    X = points(x, S)
    n = len(X)
    P = list(tiles(X, eps))
    C, corner = rows(X, N, eps)
    # One Boolean indication per candidate tile and two per corner.
    l = len(P)
    m = l + 2 * len(corner)
    cover = [[] for _ in X]
    bonds = defaultdict(list)
    old = set()
    for v, (i, j, k, h, g) in enumerate(P):
        for t in [i, j, k]:
            cover[t].append(v)
        for other in [j, k]:
            bonds[tuple(sorted((i, other)))].append(v)
        if i % 3 == 0 and j == i + 1 and k == i + 2:
            old.add(v)
    if len(old) * 3 != n:
        raise ValueError("lost the initial cover")
    for k in range(len(corner)):
        cover.append([l + 2 * k, l + 2 * k + 1])
    eq = []
    which = []
    for (i, j), ids in bonds.items():
        u = (X[j] - X[i]) @ J
        for k in range(3):
            v = [(3 * i + k, 1.0), (3 * j + k, -1.0)]
            if k < 2:
                v.append((3 * i + 2, u[k]))
            eq.append(v)
            which.append(ids)

    def matrix(rows, size):
        a = []
        b = []
        c = []
        for i, r in enumerate(rows):
            for j, v in r:
                a.append(i)
                b.append(j)
                c.append(v)
        return csr_matrix((c, (a, b)), shape=(len(rows), size))

    def label(tag):
        return [] if tag is None else [l + 2 * tag[1] + tag[2]]

    guards = [label(t) for t, q, h in C]
    A = matrix([q for _, q, _ in C], 3 * n + 1)
    E = matrix(eq, 3 * n + 1)
    coeff = rng.uniform(-1, 1, m)
    for t in old:
        coeff[t] -= prefer
    cuts = []
    bounds = []
    history = []
    best = 0
    proposal = None
    reason = "budget"
    for it in range(rounds):
        Z = matrix([[(j, 1.0) for j in v] for v in cover + cuts], m)
        lo = [1.0] * len(cover) + [-np.inf] * len(cuts)
        hi = [1.0] * len(cover) + bounds
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Unrecognized options.*")
            sol = serial(
                milp,
                coeff,
                integrality=np.ones(m),
                bounds=Bounds(0, 1),
                constraints=LinearConstraint(Z, lo, hi),
                options=dict(node_limit=limit, mip_rel_gap=0.03),
            )
        if sol.x is None:
            if sol.status == 2:
                reason = "no assignment"
            elif sol.status == 1:
                reason = "node limit"
            else:
                raise RuntimeError(sol.message)
            break
        picked = set(np.flatnonzero(sol.x > 0.5))
        if not all(sum(j in picked for j in v) == 1 for v in cover):
            raise ValueError("cover")
        I = [i for i, v in enumerate(guards) if not v or v[0] in picked]
        T = [i for i, v in enumerate(which) if any(j in picked for j in v)]
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=OptimizeWarning)
            z = serial(
                linprog,
                [0.0] * (3 * n) + [-1.0],
                A_ub=A[I],
                b_ub=np.zeros(len(I)),
                A_eq=E[T],
                b_eq=np.zeros(len(T)),
                bounds=[(-1.0, 1.0)] * (3 * n) + [(0.0, None)],
                method="highs-ds",
            )
        if not z.success:
            raise RuntimeError(z.message)
        rate = float(z.x[-1])
        if rate > best + 1e-9:
            best = rate
            tile = [P[i] for i in sorted(picked) if i < l]
            Y = np.array([[*X[i], 0.0] for i, j, k, h, g in tile])
            B = np.array([[h, g] for i, j, k, h, g in tile])
            velocity = np.array([z.x[3 * i : 3 * i + 3] for i, j, k, h, g in tile])
            proposal = Y, B, velocity
        # A factor is present when any of its listed tiles is selected.
        # Cover constraints guarantee that at most one can be selected.
        factors = [
            guards[i]
            for i, v in zip(I, z.ineqlin.marginals)
            if guards[i] and abs(v) > threshold
        ]
        factors.extend(
            which[i] for i, v in zip(T, z.eqlin.marginals) if abs(v) > threshold
        )
        groups = sorted(set(map(tuple, factors)))
        history.append(
            dict(rate=rate, groups=len(groups), nodes=int(sol.mip_node_count or 0))
        )
        if not groups:
            reason = "no active choice"
            break
        cuts.append([i for group in groups for i in group])
        bounds.append(len(groups) - 1)
    return proposal, dict(
        rate=best, history=history, reason=reason, tiles=len(P), corners=len(corner)
    )


def advance(proposal, N, step=0.1):
    x, S, v = proposal
    results = []
    for i in range(22):
        y, a = repair(x + (step * 2.0 ** (-i)) * v, S)
        results.append((score(y, S, N), i, y, S))
    return min(results, key=lambda z: z[0])
