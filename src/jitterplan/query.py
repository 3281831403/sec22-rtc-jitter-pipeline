"""Request validation and result assembly.

Validation is exact: a request must be a dict with the three documented keys, a
known profile name, a non-boolean integer score floor in ``0..1000`` and a
non-boolean integer limit in ``1..50``.  Anything else is refused before any
state is touched, so a bad request can neither read nor mutate the cache, the
meter or the counters.

Assembly walks the target profile's posting list, which is already filtered to
the profile's ceilings and kept in answer order (score descending, stream name
as the tie breaker).  The walk counts one unit per item examined and stops as
soon as ``limit`` items at or above the score floor have been found; only those
qualifying items are emitted.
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
    floor = spec["min_score"]
    if not _is_int(floor) or not (0 <= floor <= SCORE_MAX):
        return False, "bad_floor"
    limit = spec["limit"]
    if not _is_int(limit) or not (1 <= limit <= LIMIT_MAX):
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["stream"],
        "profile": name,
        "quality": score,
        "kbps": record["kbps"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for one validated request."""
    meter = meter if meter is not None else Meter()
    cached = cache.get(spec)
    if cached is not None:
        return cached

    name = spec["profile"]
    limit = spec["limit"]
    floor = spec["min_score"]
    tgt = index_mod.PROFILE_BY_NAME[name]

    hits = []
    for record in index["postings"][name]:
        meter.charge(1)
        score = index_mod.score_of(record, tgt)
        if score < floor:
            continue
        hits.append(_hit(record, name, score))
        if len(hits) >= limit:
            break

    cache.put(spec, hits)
    return hits
