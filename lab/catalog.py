"""Squared radii relative to the largest disk."""

from functools import lru_cache


@lru_cache(maxsize=1000)
def weight(f, n):
    if f == "csqs":
        return tuple((1, n - i) for i in range(n))
    if f == "csqn":
        return tuple(((i + 1) ** 2, n * n) for i in range(n))
    if f == "csqr":
        return tuple((i + 1, n) for i in range(n))
    raise ValueError(f)
