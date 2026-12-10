"""Filing and scoring for streams.

Every accepted item is filed under each target profile whose ceilings can
carry it, and each profile's posting list is kept ordered best first (score
descending, stream name as the tie breaker) so a request can walk a short
prefix instead of the whole table.  The score is a plain estimate of how well
the item survives the target: frame size, jitter and loss all count against
it, clamped to the documented 0..1000 range.

Serialisation writes the structure out as a compact JSON payload compressed
with zlib: small enough to stay under the byte budget at ten times the
corpus, and fully deterministic so the same table always lands as the same
bytes.

One unit is charged per item filed.
"""

from __future__ import annotations

import json
import zlib

from . import Meter

PROFILES = (
    {"name": "p_tight", "frame": 10, "jitter": 40, "loss": 500},
    {"name": "p_low", "frame": 20, "jitter": 80, "loss": 2000},
    {"name": "p_bal", "frame": 40, "jitter": 160, "loss": 5000},
    {"name": "p_safe", "frame": 60, "jitter": 320, "loss": 20000},
)

PROFILE_BY_NAME = {tgt["name"]: tgt for tgt in PROFILES}


SCORE_MAX = 1000

_MAGIC = "JIT2"

_FIELDS = ("stream", "codec", "kbps", "frame", "jitter", "loss")


def score_of(record, tgt):
    """Predicted score for one item at one target."""
    score = (
        950
        - 2 * record["jitter"]
        - record["loss"] // 100
        - record["frame"] // 2
    )
    if score < 0:
        return 0
    if score > SCORE_MAX:
        return SCORE_MAX
    return int(score)


def feeds(record, tgt):
    """True when the item fits inside the target's ceilings."""
    return (
        record["frame"] <= tgt["frame"]
        and record["jitter"] <= tgt["jitter"]
        and record["loss"] <= tgt["loss"]
    )


def _structure(records, postings):
    return {
        "records": list(records),
        "profiles": [dict(tgt) for tgt in PROFILES],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def _file(records):
    postings = {}
    for tgt in PROFILES:
        ids = [record["id"] for record in records if feeds(record, tgt)]
        postings[tgt["name"]] = sorted(
            ids,
            key=lambda rid: (-score_of(records[rid], tgt), records[rid]["stream"]),
        )
    return postings


def build(records, meter=None):
    """File every item under each target that can carry it.

    One unit is charged per item; each profile's posting list comes out
    ordered best first.
    """
    meter = meter if meter is not None else Meter()
    for record in records:
        meter.charge(1)
    return _structure(records, _file(records))


def serialize(index):
    """Write the index out as bytes; deterministic for the same table."""
    payload = {
        "magic": _MAGIC,
        "records": [
            [record[field] for field in _FIELDS] for record in index["records"]
        ],
    }
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=True)
    return zlib.compress(text.encode("utf-8"), 9)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    try:
        payload = json.loads(zlib.decompress(bytes(data)).decode("utf-8"))
    except Exception:
        raise ValueError("unknown index payload")
    if not isinstance(payload, dict) or payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    records = []
    for position, row in enumerate(payload["records"]):
        record = dict(zip(_FIELDS, row))
        record["id"] = position
        records.append(record)
    return _structure(records, _file(records))
