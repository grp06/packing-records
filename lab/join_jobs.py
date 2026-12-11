"""Exchange rigid groupings across a whole layout and learn from the results.

Learning and replay import no numerical packages. Only proposing a motion
and measuring a local load use a numerical solver. Replay reconstructs all
discrete decisions and checks every returned geometry before using a label.
"""

from fractions import Fraction as F
from random import Random

from . import join_policy as rules
from . import spin_program as motion
from .base import require
from .join_cover import Menu, learn_pairs

PROBES = 5
SHORT = 6
FINISH = 24
assert 1 + PROBES * (1 + SHORT) + FINISH == motion.BUDGET * motion.STAGES


def is_rule(z):
    return type(z) is dict and "rank" in z


def loads(x, n):
    require(
        type(x) is list
        and len(x) == n
        and all(type(v) is int and 0 <= v <= 100 for v in x),
        "join pressure",
    )
    return x


def cut(rule, ids, load, prior, seed):
    k = min(rule["cut"], len(ids))
    order = list(range(len(ids)))
    Random(seed).shuffle(order)
    if rule["block"] == "pressure":
        order.sort(key=load.__getitem__, reverse=True)
    if rule["block"] in ("rare", "frequent"):
        order.sort(
            key=lambda p: sum(ids[p] in x["ids"] for x in prior),
            reverse=rule["block"] == "frequent",
        )
    return sorted(ids[i] for i in order[:k])


def arm(q, j, saved=None, *, limit=None, progress=None):
    """A probe prefix ends before planning the next probe. A failed search
    for another partition first appears with the final polishing step.
    """
    from copy import deepcopy

    from .spin_jobs import checked, key, smaller

    require(
        limit is None or (type(limit) is int and 1 <= limit <= PROBES + 1),
        "join prefix",
    )
    if saved is not None:
        require(
            type(saved["steps"]) is list
            and (limit or 1) <= len(saved["steps"]) <= PROBES + 1,
            "join rounds",
        )

    if saved is None:
        from . import join_move as move
    rule = q["programs"][j]
    require(rules.valid(rule), "join rule")
    start = q["start"]
    w = start["w"]
    m = w["m"]
    n = w["count"]
    menu = Menu(w)
    best = start
    parent = -1
    base = loads(move.pressure(w) if saved is None else saved["initial"], n)
    heat = [v for v in base for _ in range(3)]
    prior = []
    steps = []
    search = []

    def read(v, budget):
        require(type(v["lp"]) is int and 1 <= v["lp"] <= budget, "join budget")
        u = v["w"]
        require(
            key(u) == key(w) and u["rotation"] == w["rotation"], "changed join target"
        )
        return checked(u)

    def snapshot():
        examples, ties = learn_pairs(menu, prior, m, motion.clear)
        return dict(
            best=best,
            steps=steps,
            initial=base,
            search=search,
            lp=used,
            examples=examples,
            ties=ties,
        )

    used = 1
    for i in range(PROBES):
        seed = q["seed"] + i * 7919
        plan, features, spent = menu.plan(rule, seed, prior, heat)
        search.append(spent)
        if not plan:
            break
        ids = [p for cell, p in plan]
        if saved is not None:
            require(i < len(saved["steps"]), "missing join probe")
        v = (
            move.relax(w, menu, ids, seed, SHORT)
            if saved is None
            else saved["steps"][i]
        )
        a = read(v, SHORT)
        z = loads(move.pressure(a["w"]) if saved is None else v["load"], n)
        banned = cut(rule, ids, z, prior, seed + 71)
        for t, h in zip(ids, z):
            for k in menu.items[t][:3]:
                heat[k] = (heat[k] + 2 * h) // 3
        used += v["lp"] + 1
        prior.append(
            dict(
                ids=ids,
                path=plan,
                features=features,
                score=F(a["score"]),
                cut=banned,
                removed=False,
            )
        )
        steps.append(
            dict(w=a["w"], score=a["score"], ids=ids, cut=banned, load=z, lp=v["lp"])
        )
        if smaller(a, best):
            best = a
            parent = i
        if progress is not None or limit == len(steps):
            result = snapshot()
            if progress is not None:
                progress(deepcopy(result))
            if limit == len(steps):
                return result
    require(limit is None or limit == len(steps) + 1, "join prefix beyond final step")
    if saved is not None:
        require(len(saved["steps"]) == len(steps) + 1, "join final step")
    # If every new arrangement is temporarily worse, explore the closest
    # one anyway. The initial packing remains eligible independently.
    if parent < 0 and prior:
        parent = min(range(len(prior)), key=lambda i: prior[i]["score"])
    u = w if parent < 0 else steps[parent]["w"]
    v = (
        move.relax(u, menu, None, q["seed"] + PROBES * 7919, FINISH)
        if saved is None
        else saved["steps"][len(prior)]
    )
    a = read(v, FINISH)
    steps.append(dict(w=a["w"], score=a["score"], parent=parent, lp=v["lp"]))
    used += v["lp"]
    require(used <= 60, "total join budget")
    if smaller(a, best):
        best = a
    result = snapshot()
    if progress is not None:
        progress(deepcopy(result))
    return result
