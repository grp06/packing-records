"""Check candidate L layouts, reproduce their last search step or try new moves."""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from random import Random

from lab import integer_check, spin_check
from lab.base import require, strict

ROOT = Path(__file__).resolve().parent
for var in (
    "VECLIB_MAXIMUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ[var] = "1"
os.environ["LP_METHOD"] = "highs-ipm"


def read(path):
    return strict(path.read_text())


def check(w):
    """Reconcile the exact squared radius from two geometric implementations."""
    sq, upper = spin_check.verify(w)
    require(sq == max(integer_check.radii(w)), "inconsistent measurements")
    return sq, upper


def verify(table=None):
    with (ROOT / "results.csv").open() as f:
        rows = list(csv.DictReader(f))
    ids = [int(v["n"]) for v in rows]
    require(ids == sorted(set(range(25, 51)) - {29, 31}), "wrong problem set")
    if table:
        from lab import tile_table
        from lab.base import sha

        raw = table.read_bytes()
        source = tile_table.parse(raw)
        print(
            "Same page snapshot"
            if sha(raw) == tile_table.PIN
            else "Page hash changed, checking rows"
        )
        for r in rows:
            entry = source[int(r["n"])]
            require(
                entry["display"] + "+" == r["listed"]
                and entry["credit"].split(" in ")[0] == r["credited_to"],
                "table changed for " + r["n"],
            )
    pairs = 0
    for row, n in zip(rows, ids, strict=True):
        w = read(ROOT / f"layouts/{n}.json")
        require(w["count"] == n, "wrong count")
        sq, upper = check(w)
        require(
            str(sq) == row["squared_radius"] and upper == row["radius_upper"],
            "wrong radius",
        )
        require(integer_check.up(sq, 5) == row["submit"], "bad five-place bound")
        listed = Fraction(row["listed"].removesuffix("+"))
        require(
            Fraction(row["submit"]) + Fraction(1, 100000) < listed, "margin too small"
        )
        require(
            f"{float((1 - Fraction(upper) / listed) * 100):.6f}"
            == row["percent_smaller"],
            "wrong gain",
        )
        pairs += n * (n - 1) // 2
        print(f"{n:2} pieces   verified radius <= {upper}   listed {row['listed']}")
    print(f"PASS  {len(rows)} layouts, {pairs:,} pairs of pieces")


def replay(n):
    from lab import coupled_policy, join_jobs, spin_jobs

    path = ROOT / f"replays/{n}.json"
    require(path.is_file(), "no numerical replay for this size")
    case = read(path)
    q, j = case["query"], case["arm"]
    require(spin_jobs.checked(q["start"]["w"]) == q["start"], "bad starting score")
    policy = q["programs"][j]
    if coupled_policy.is_rule(policy):
        result = coupled_policy.arm(q, j, limit=1 if case["partial"] else 2)
    elif join_jobs.is_rule(policy):
        result = join_jobs.arm(q, j)
    else:
        result = spin_jobs.arm(q, j)
    w = result["best"]["w"]
    _, upper = check(w)
    require(
        w == read(ROOT / f"layouts/{n}.json"),
        f"numerical replay differs for {n} pieces",
    )
    print(
        f"PASS  {n} pieces   {q['start']['upper']} to {upper}   exact coordinate match",
        flush=True,
    )


def build(n, seed):
    """Find a feasible axis-aligned start without loading past solutions."""
    from math import pi, sqrt

    from lab import tile_policy, tile_search

    for step in range(18):
        radius = sqrt(3 * n / pi) + 0.28 + 0.035 * step
        pool = tile_search.profiles(n, radius, seed)
        trial = tile_search.search(dict(seed=seed, effort=1), tile_policy.BASE, pool)
        if trial["w"] is not None:
            return spin_check.from_flat(trial["w"])
    raise ValueError("No starting layout found. Try another seed.")


def search(n, rounds, seed, out, resume):
    """Compete two policies each round, then feed the observed results back to the designer."""
    from lab import coupled_policy as policy
    from lab import spin_jobs

    require(rounds >= 1 and n in range(24, 51), "invalid problem or round count")
    if resume:
        w = read(resume)
        require(w["count"] == n, "wrong input size")
    else:
        w = build(n, seed)
    print(f"Starting radius  {check(w)[1]}", flush=True)
    best = spin_jobs.checked(w)
    rng = Random(seed)
    state = policy.fresh(0)
    out.mkdir(parents=True, exist_ok=False)
    for i in range(1, rounds + 1):
        programs, control, how = policy.design(state, rng)
        q = dict(
            id=i,
            key=f"R0-{n}",
            start=best,
            programs=programs,
            seed=rng.getrandbits(31),
            reverse=bool(i % 2),
            how=how,
        )
        result = spin_jobs.run(q)
        policy.observe({"coupled": state}, q, result)
        for arm in result["outputs"]:
            candidate = arm["best"]
            if spin_jobs.smaller(candidate, best):
                check(candidate["w"])
                best = candidate
        record = dict(query=q, control=control, result=result)
        (out / f"{i:04}.json").write_text(json.dumps(record) + "\n")
        (out / "best.json").write_text(json.dumps(best["w"]) + "\n")
        print(f"Round {i}  {best['upper']}  {how} vs {control}", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("verify").add_argument(
        "--table", type=Path, help="compare against a downloaded L table"
    )
    r = sub.add_parser("replay")
    r.add_argument("size", help="number of pieces or all")
    s = sub.add_parser("search")
    s.add_argument("size", type=int)
    s.add_argument("--rounds", type=int, default=4)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument(
        "--resume",
        type=Path,
        help="start from a supplied layout instead of an empty disk",
    )
    s.add_argument("--out", type=Path, required=True, help="new output directory")
    args = p.parse_args()
    if args.command == "verify":
        verify(args.table)
    elif args.command == "search":
        search(args.size, args.rounds, args.seed, args.out, args.resume)
    elif args.size == "all":
        for path in sorted((ROOT / "replays").glob("*.json")):
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "run.py"), "replay", path.stem],
                check=True,
            )
    else:
        replay(int(args.size))


if __name__ == "__main__":
    main()
