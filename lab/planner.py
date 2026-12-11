from .base import require


def sample(rng, row, explore=0.22):
    if not row:
        return rng.betavariate(1.3, 4)
    n, w, c = row["n"], row["w"], row["cost"]
    mass = min(n, 60)
    avg = min(1, max(0, w / max(n, 1)))
    # Discount correlated repeats. A cheap loss is still a loss.
    quality = rng.betavariate(1 + mass * avg, 4 + mass * (1 - avg))
    return quality / (0.5 + c / max(n, 1)) ** explore


def pick_target(rng, eligible, hist, fam):
    """The live target lottery, also used with a frozen set of stalled layouts."""
    require(eligible, "no open targets")
    groups = sorted({r["grp"] for r in eligible.values()})
    # Keep some budget in all families even if a fast numerical kernel dominates.
    group = (
        rng.choice(groups)
        if rng.random() < 0.58
        else max(groups, key=lambda g: sample(rng, fam.get(g), 0.16))
    )
    opts = [k for k, r in eligible.items() if r["grp"] == group]
    mode = rng.random()
    if mode < 0.25:
        n = min(hist[k]["n"] if k in hist else 0 for k in opts)
        return rng.choice([k for k in opts if (hist[k]["n"] if k in hist else 0) == n])
    if mode < 0.42:
        return rng.choice(opts)

    def rate(k):
        x = sample(rng, hist.get(k), 0.12)
        if eligible[k]["own"] is None:
            x *= 1.25
        if eligible[k]["leader"] != k:
            x *= 1.12
        return x

    return max(opts, key=rate)
