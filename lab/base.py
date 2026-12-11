"""Shared serialization and validation."""

import hashlib
import json

DISKS = ("csqs", "csqn", "csqr")


def split(key):
    require(key[:4] in DISKS and key[4:].isdigit(), "invalid disk key")
    return key[:4], 0, 0, int(key[4:])


def dump(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def strict(text):
    def pairs(p):
        if len(dict(p)) != len(p):
            raise ValueError("duplicate key")
        return dict(p)

    def bad(x):
        raise ValueError("non-finite number")

    return json.loads(text, object_pairs_hook=pairs, parse_constant=bad)


def require(test, why):
    if not test:
        raise ValueError(why)
