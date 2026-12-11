"""Replay the matched CPU accounting and verify every positive circle layout."""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from decimal import Decimal
from pathlib import Path

from lab import neighbor_search as move
from lab.base import require, sha, strict

DATA = Path(__file__).resolve().parent / "experiment"
A, B = move.ARMS


def audit(batches, gains):
    with (DATA / "gains.csv").open() as f:
        records = list(csv.DictReader(f))
    index = {row["problem"]: row for row in records}
    require(len(index) == len(records) and index.keys() == gains.keys(), "gain index")
    seen, verified = set(), set()
    tally, scores, split = Counter(), Counter(), Counter()
    for i, batch in enumerate(batches, 1):
        rows = {row["key"]: row for row in batch["rows"]}
        require(
            i == batch["seq"]
            and len(rows) == len(batch["rows"])
            and not seen.intersection(rows),
            "repeated input",
        )
        seen.update(rows)
        order = batch["order"]
        misses = {k for k, r in rows.items() if r["first"]["status"] == "miss"}
        require(set(order) == misses and len(order) == len(misses), "control draw")
        ranked = sorted(order, key=lambda k: -rows[k]["pairs"])
        limit = sum(rows[k]["first"]["ns"] for k in order) // 4
        require(
            limit == batch["limit"] and 0 <= batch["fees"][A] <= batch["fees"][B],
            "budget or fees",
        )
        trials = {k: r["retry"] for k, r in rows.items() if "retry" in r}
        require(trials.keys() <= misses, "ineligible retry")
        done = {
            arm: move.inside(queue, trials, limit, batch["fees"][arm])
            for arm, queue in ((A, order), (B, ranked))
        }
        tally["ns"] += limit
        tally["miss"] += len(misses)
        wins = Counter()
        for arm in move.ARMS:
            tally[arm] += len(done[arm])
        for k, r in rows.items():
            for phase in ("first", "retry"):
                if phase not in r:
                    continue
                item = r[phase]
                require(
                    item["status"] in ("hit", "miss", "error") and item["ns"] > 0,
                    "invalid run",
                )
                if item["status"] == "error":
                    tally[phase + " errors"] += 1
                if item["status"] != "hit":
                    continue
                pts, line = gains[k], index[k]
                require(
                    k not in verified and r["height"] and not r["known"],
                    "unexpected positive",
                )
                verified.add(k)
                require(
                    len(pts) == r["n"]
                    and k
                    == ("csq_" if r["height"] == 10 else f"crc_{r['height']}00_")
                    + str(len(pts)),
                    "box or count",
                )
                radius = int(line["radius_grid"])
                full = dict(r, points=pts)
                require(
                    radius >= move.threshold(full)
                    and move.fits(full, pts, radius)
                    and not move.fits(full, pts, radius + 1),
                    "invalid radius " + k,
                )
                if phase == "first":
                    label = "shared opening"
                else:
                    arms = [a for a in move.ARMS if k in done[a]]
                    wins.update(arms)
                    label = " ".join(arms) or "late"
                    for arm in arms:
                        split[batch["pool"], arm] += 1
                require(
                    line["credited"] == label
                    and line["comparison"] == r["bar"]
                    and int(line["batch"]) == i
                    and line["phase"] == ("opening" if phase == "first" else phase),
                    "incorrect credit " + k,
                )
                tally[label + " hits"] += 1
        scores.update(wins)
        tally[
            "ahead " + (A if wins[A] > wins[B] else B if wins[B] > wins[A] else "tie")
        ] += 1
    require(
        len(batches) == 95 and len(seen) == 2250 and verified == set(gains),
        "incomplete export",
    )
    print(
        f"{len(batches)} batches, {len(seen)} problems, {tally['miss']} stalls, {tally['shared opening hits']} common opening gains"
    )
    print(
        f"Errors during openings  {tally['first errors']}    during retries  {tally['retry errors']}    late gains excluded  {tally['late hits']}"
    )
    for a in move.ARMS:
        print(
            f"{a:10} {scores[a]:2} gains from {tally[a]} on-time retries with {tally['ns'] / 1e9:.9f} CPU seconds available"
        )
    print(
        f"{tally['current neighbors hits']} shared gains. Batches ahead  {B} {tally['ahead ' + B]}, {A} {tally['ahead ' + A]}, tied {tally['ahead tie']}"
    )
    for pool in ("disk", "rectangle", "square", "large"):
        print(f"{pool:10} {B} {split[pool, B]:2}   {A} {split[pool, A]:2}")
    print(f"PASS  {len(verified)} layouts checked, including the late gain")


def coordinates(data, row):
    pts = []
    for line in data.decode().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        j, x, y, *_ = line.split()
        require(int(j) == len(pts) + 1, "point order")
        pts.append([round(Decimal(v) * move.UNIT) for v in (x, y)])
    require(len(pts) == row["n"], "wrong point count")
    return pts


def race(batch, folder):
    """Re-run both strategies on a fresh clock using public coordinate archives."""
    import tarfile

    rows = batch["rows"]
    require(batch["pool"] != "disk", "native disk starts are not bundled")
    for stem in sorted({r["key"].rsplit("_", 1)[0] for r in rows}):
        targets = {r["source"]: r for r in rows if r["key"].rsplit("_", 1)[0] == stem}
        with tarfile.open(folder / (stem + ".tar.gz"), "r|gz") as archive:
            for item in archive:
                if not item.isfile() or item.size > 2_000_000:
                    continue
                data = archive.extractfile(item).read()
                row = targets.pop(sha(data), None)
                if row:
                    row["points"] = coordinates(data, row)
                if not targets:
                    break
        require(not targets, "missing or changed public input in " + stem)
    query = {k: batch[k] for k in ("seq", "seed", "family")}
    query["history"] = {}
    query["rows"] = [
        {k: r[k] for k in ("height", "known", "key", "source", "points", "bar")}
        for r in rows
    ]
    plan = move.run(dict(neighbors="open", batch=query))
    trials = move.run(dict(neighbors="retry", batch=query, plan=plan))
    print("Fresh trial", len(rows), "starts,", len(plan["counts"]), "stalls")
    print("Retry budget per strategy", plan["limit"], "CPU nanoseconds")
    for arm in move.ARMS:
        paid = move.inside(
            plan["orders"][arm], trials, plan["limit"], plan["fees"][arm]
        )
        wins = [k for k in paid if trials[k]["hit"]]
        print(arm, len(paid), "on-time attempts,", len(wins), "gains", *wins)
    same = plan["orders"][A] == batch["order"] and plan["counts"] == {
        r["key"]: r["pairs"] for r in rows if "pairs" in r
    }
    print("Same control draw and pair counts as recorded", same)


def replay(batches, gains, path):
    data = path.read_bytes()
    digest = sha(data)
    hits = [
        r for b in batches for r in b["rows"] if r["height"] and r["source"] == digest
    ]
    require(
        len(hits) == 1, "expected an unchanged Packomania input from the experiment"
    )
    row = hits[0]
    pts = coordinates(data, row)
    row["points"] = pts
    k = row["key"]
    for stage in ("first", "retry"):
        result = move.attempt(row, pts)
        status = "error" if "error" in result else "hit" if result["hit"] else "miss"
        print(k, stage, status)
        if stage in row:
            require(status == row[stage]["status"], "numerical outcome changed")
        if status == "error":
            break
        pts = result["points"]
        if status == "hit":
            if k in gains:
                require(pts == gains[k], "positive coordinates differ")
                print("Exact match with the exported layout")
            break
        if stage == "first":
            count = move.pairs(row, pts)
            print(count, "moving pairs")
            require(count == row["pairs"], "pair count differs")
            if "retry" not in row:
                break


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--race", type=int, choices=range(1, 96), metavar="BATCH")
    p.add_argument(
        "--archives",
        type=Path,
        default=Path("."),
        help="folder with Packomania .tar.gz files",
    )
    group.add_argument(
        "--replay", type=Path, help="original .txt file for an equal-circle problem"
    )
    args = p.parse_args()
    batches, gains = (
        strict((DATA / f"{name}.json").read_text()) for name in ("batches", "gains")
    )
    if args.race:
        race(batches[args.race - 1], args.archives)
    elif args.replay:
        replay(batches, gains, args.replay)
    else:
        audit(batches, gains)
