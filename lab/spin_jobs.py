"""Evaluate two competing rotation programs on a common parent."""

from fractions import Fraction as F
from functools import lru_cache
from time import process_time_ns

from . import coupled_policy as joint
from . import join_jobs as join
from . import spin_check as ck
from . import spin_program as prog
from .base import dump, require, strict


def key(w):
    return f"{w['m']}-{w['count']}"


@lru_cache(maxsize=64)
def validated(data):
    w = strict(data)
    require(w["m"] == 0 and 24 <= w["count"] <= 50, "expected L pieces in a circle")
    t, u = ck.verify(w)
    return str(t), u


def checked(w):
    t, u = validated(dump(w))
    return dict(w=w, score=t, upper=u)


def smaller(x, y):
    return F(x["score"]) < F(y["score"])


def work(a, start, can_hinge, z):
    counts = {"lp", "integer", "nodes", "cuts", "groups", "cover"}
    flags = {"changed", "limited", "stalled"}
    require(
        set(z) == counts | flags | {"route"}
        and all(type(z[k]) is int and z[k] >= 0 for k in counts)
        and all(type(z[k]) is bool for k in flags),
        "motion work fields",
    )
    mode = a[1]
    if mode in ("hinge", "rejoin"):
        if any(p[4] != "0" for p in start["w"]["pieces"]):
            mode = "drift"
        elif not can_hinge or not a[3]:
            mode = "rejoin"
    require(
        z["route"] == mode
        and z["lp"] + 2 * z["integer"] <= prog.BUDGET
        and z["lp"] >= 1
        and z["cover"] <= 500
        and z["integer"] <= 3
        and z["cuts"] <= z["integer"]
        and z["nodes"] <= 24 * z["integer"],
        "rotation budget",
    )
    require(
        (mode == "hinge") == bool(z["integer"])
        and (mode == "rejoin") == bool(z["cover"]),
        "wrong solver",
    )
    return z["lp"] + 2 * z["integer"] + z["nodes"] // 4 + z["cover"] // 40


def arm(q, j, saved=None, *, limit=None, progress=None):
    from copy import deepcopy

    count = prog.STAGES if limit is None else limit
    require(type(count) is int and 1 <= count <= prog.STAGES, "motion prefix")
    z = q["programs"][j]
    require(prog.valid(z), "invalid motion program")
    begin = q["start"]
    best = last = begin
    prev = {}
    can_hinge = True
    steps = []
    if saved is not None:
        require(
            type(saved) is list and count <= len(saved) <= prog.STAGES, "motion rounds"
        )
    for i in range(count):
        x = prog.features(q, i, best, prev)
        a = prog.action(z, x)
        source = {"best": best, "start": begin, "last": last}[a[0]]
        seed = q["seed"] + 7919 * i
        if saved is None:
            from .spin_step import run as move

            v = move(source["w"], a, seed, can_hinge)
        else:
            v = saved[i]
        w = v["w"]
        require(
            key(w) == key(begin["w"]) and w["rotation"] == begin["w"]["rotation"],
            "changed problem",
        )
        y = checked(w)
        c = work(a, source, can_hinge, v["work"])
        can_hinge &= not bool(v["work"]["integer"])
        reward = prog.reward(w["m"], best["score"], y["score"])
        prev = dict(
            reward=reward, limited=v["work"]["limited"], stalled=v["work"]["stalled"]
        )
        steps.append(
            dict(
                features=x,
                action=a,
                reward=reward,
                cost=c,
                work=v["work"],
                w=w,
                score=y["score"],
            )
        )
        last = y
        if smaller(y, best):
            best = y
        if progress is not None:
            progress(deepcopy(dict(best=best, steps=steps)))
    return dict(best=best, steps=steps)


def run(q, progress=None):
    out = [None, None]
    ns = [0, 0]
    for j in [1, 0] if q["reverse"] else [0, 1]:
        t = process_time_ns()
        z = q["programs"][j]
        fn = joint.arm if joint.is_rule(z) else join.arm if join.is_rule(z) else arm
        out[j] = fn(q, j, progress=lambda a: progress(j, a)) if progress else fn(q, j)
        ns[j] = process_time_ns() - t
    return dict(outputs=out, ns=ns)
