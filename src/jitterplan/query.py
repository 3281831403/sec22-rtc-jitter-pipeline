"""Request validation and result assembly.

A request is checked before any work happens: exactly the three documented
keys, a known target name, an integer score floor inside 0..1000 and an
integer limit inside 1..50 (booleans are not integers here).  A request that
fails the check is turned away without touching the store, the stats or the
meter.

Assembly walks the target's posting list, which is already ordered best
first, and stops as soon as the limit is filled or the score floor cuts the
list off, so a request only ever examines the entries it emits (plus the one
entry that ends the walk).  The assembled answer is stored under the full
request key and handed back unchanged on a repeat; callers get a copy so the
stored answer can never be mutated from outside.

One unit is charged per item examined; a store hit charges nothing.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_FIELDS = ("profile", "min_score", "limit")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    if not isinstance(spec["profile"], str) or spec["profile"] not in index_mod.PROFILE_BY_NAME:
        return False, "bad_target"
    if not _is_int(spec["min_score"]) or not (0 <= spec["min_score"] <= SCORE_MAX):
        return False, "bad_floor"
    if not _is_int(spec["limit"]) or not (1 <= spec["limit"] <= LIMIT_MAX):
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["stream"],
        "profile": name,
        "quality": int(score),
        "kbps": record["kbps"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for one request."""
    meter = meter if meter is not None else Meter()
    name = spec["profile"]
    limit = spec["limit"]
    floor = spec["min_score"]
    tgt = index_mod.PROFILE_BY_NAME[name]

    cached = cache.get(spec)
    if cached is not None:
        return [dict(hit) for hit in cached]

    records = index["records"]
    hits = []
    for rid in index["postings"][name]:
        record = records[rid]
        meter.charge(1)
        score = index_mod.score_of(record, tgt)
        if score < floor:
            break
        hits.append(_hit(record, name, score))
        if len(hits) >= limit:
            break
    cache.put(spec, hits)
    return [dict(hit) for hit in hits]
