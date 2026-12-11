"""Use the visible counts and radii. Some picture filenames repeat."""

import html
import re
from fractions import Fraction as F

from .base import require

HOST = "https://erich-friedman.github.io/packing/lincir/"
FILE = "lincir.html"
PIN = "74c415735ebb6702e5283649be1cea10b52552f677f9ba0aae35122db5be6939"
CASES = tuple(range(24, 51))


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", s)).split())


def parse(data):
    s = data.decode("latin1")
    require(
        len(data) < 500000
        and "short side 1" in clean(s)
        and "L's in Circles" in clean(s),
        "L table or units",
    )
    result = {}
    for block in re.findall(r"<table\b[^>]*>(.*?)</table\s*>", s, re.S | re.I):
        lines = re.split(r"<tr\b[^>]*>", block, flags=re.I)[1:]
        if len(lines) != 2:
            continue

        def cells(row):
            return [
                x
                for x in map(clean, re.split(r"<td\b[^>]*>", row, flags=re.I)[1:])
                if x
            ]

        labels = cells(lines[0])
        caps = cells(lines[1])
        if not any(
            re.fullmatch(r"\d+\.?", x) and int(x.rstrip(".")) >= 24 for x in labels
        ):
            continue
        require(len(labels) == len(caps), "ambiguous tile captions")
        for x, c in zip(labels, caps):
            require(re.fullmatch(r"\d+\.?", x), "ambiguous count")
            n = int(x.rstrip("."))
            if n < 24:
                continue
            require(
                n not in result and re.match(r"^r\s*=", c), "missing or repeated radius"
            )
            parts = re.split(r"\s+Found by\s+", c, flags=re.I)
            m = re.search(r"=\s*(\d+\.\d{4,})\s*\+\s*$", parts[0])
            require(m is not None, "unrecognized tile radius " + x)
            v = m[1]
            q = F(v) - F(1, 10 ** len(v.split(".")[1]))
            require(4 < q < 100 and n < 2000, "implausible radius or count")
            result[n] = dict(
                display=v,
                guard=str(q),
                credit=parts[-1][:200] if len(parts) > 1 else "",
            )
    require(set(CASES) <= result.keys(), "incomplete tile comparisons")
    return result


def bars(tables):
    # Source changes never erase a stronger earlier comparison. Dropping
    # pieces is free. A larger count can therefore strengthen every cutoff.
    return {
        n: min(
            (F(r["guard"]), m, h, r["display"], r["credit"])
            for h, data in tables.items()
            for m, r in data.items()
            if m >= n
        )
        for n in CASES
    }
