# Which failed packings deserve a second try?

Give every problem one move. For the ones that stall, count pairs of nearby circles that both moved. Try the layouts with the most such pairs first. This changes which jobs get another chance while keeping the numerical solver fixed.

On the [95 planned batches](protocol.md), the new order beat **31** frozen benchmarks on retries. The existing order beat **12**. Ten were shared, 21 were exclusive to the new order and two were exclusive to the old one. That is 33 distinct retry gains. These are benchmark comparisons, with priority and pending submissions unresolved.

| Problem group | Starts | Moving neighbors | Existing order |
|---|---:|---:|---:|
| Unequal circles in squares, previously searched | 183 | 0 | 0 |
| Equal circles in rectangles | 856 | 5 | 1 |
| Equal circles in squares up to 1,000 | 958 | 19 | 7 |
| Equal circles in larger squares up to 2,000 | 253 | 7 | 4 |
| **Total** | **2,250** | **31** | **12** |

The common opening gave 132 improvements, 2,113 stalls and five solver errors. Both strategies received **223.674909 seconds of single-thread CPU time** for retries, summed over batches. The new order finished 480 retries versus 528 under the existing order. It led in 17 batches and tied in 78. One retry failed and one positive result finished too late to count. Seven subsequent rolling batches on 149 saved starts scored 0–0 and are outside this fixed comparison.

This is one frozen draw of the existing scheduler. On the 2,067 equal-circle inputs there was no previous per-case history, so its order was effectively random. Related sizes share structure. This test supports prioritizing these retries on these data. It cannot show that successive generations generally improve, or that the rule helped the L search.

## Recheck the score

From the repository root, run `python3 -BS circles.py`. It sorts the saved control order by moving-pair count, preserves ties, debits ranking costs, charges the same measured duration for shared work and stops at each budget. Each budget is a quarter of CPU time spent on valid stalls for that batch. Every credited radius must exceed the frozen comparison by more than 0.0000000001.

* [batches.json](batches.json) holds the orders, costs in nanoseconds, thresholds, counts, input hashes and outcomes. The counts and times are recorded observations. The offline audit does not regenerate timing or re-solve negative cases.
* [gains.csv](gains.csv) credits the starting constructors and labels every positive result. [gains.json](gains.json) holds my optimized centers for the 166 positives including the late one. Divide each integer coordinate and each grid radius by 10¹⁶. Boxes of width 1 are centered at the origin. Height is the stored integer divided by 10 for equal circles. The verifier tests walls and pair separations and rejects the next larger grid radius.
* [The solver and scheduling rule](../lab/neighbor_search.py) use pairs initially less than 1.1 times their summed radii apart. Both centers must move by more than 0.001 of their own radius. The existing [lottery](../lab/planner.py) supplies the tie order.

## Try it on your own CPU

Install the [numerical requirements](../requirements.txt) first. These examples use the original Packomania input files. A changed file fails the SHA-256 check. The archive downloads are optional.

```sh
curl -fsSL https://www.packomania.com/crc_700/txt/crc_0.700000000000_coords.tar.gz -o crc_700.tar.gz
tar -xOf crc_700.tar.gz crc114_0.700000000000.txt > 114.txt
python circles.py --replay 114.txt
```

For these 114 circles in a 1 × 0.7 rectangle the first move missed. Thirteen nearby pairs moved. That moved this problem from 22nd to first in batch 41, and the retry cleared the comparison. To measure both strategies on that full batch, download all eight rectangle archives.

```sh
mkdir -p archives
for h in 1 2 3 4 5 6 7 8; do
  curl -fsSL "https://www.packomania.com/crc_${h}00/txt/crc_0.${h}00000000000_coords.tar.gz" -o "archives/crc_${h}00.tar.gz"
done
python circles.py --race 41 --archives archives
```

Other equal-circle batches work with their matching archives. For squares, save [this archive](https://www.packomania.com/csq/txt/csq_coords.tar.gz) as `archives/csq.tar.gz`. New timings change which jobs finish. The 183 unequal-circle starts rely on private prior search history and are included in the accounting only.

## Credits and limits

I started from coordinates maintained by Eckard Specht and the contributors to [Packomania](https://www.packomania.com/). Each positive result links to the relevant source row and constructor. I moved the centers, converted to an integer grid and recomputed radii. The original archives are outside this repository. Check [pending requests](https://www.packomania.com/pending-requests.html) before interpreting any difference as a candidate for the table.

The comparison floors combine published values, rounding guards and stronger bounds obtained by deleting circles or scaling taller boxes to fit. Additional comparisons came from [Moki & Julio, circle packing records](https://github.com/Hashirama1337s/moki-julio-circle-packing/tree/748869dd623bc69ebe2d8f9ad34110147e391757) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [Vidit Patankar](https://github.com/vidigoat/optimization-records/tree/e3bae2ea40c8b1f764a1ba08bcd21fe513b2c45d) and [André Müller](https://github.com/muellan/packing). The derived comparisons are my calculations. No endorsement is implied.
