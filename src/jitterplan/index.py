"""Filing and scoring for streams.

Every accepted item is filed under each target profile, so a request can
walk a short list instead of the whole table.  The score is a plain estimate of
how well the item survives the target.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the table is still
moving.

One unit is charged per item and target placement.
"""

from __future__ import annotations

import json
import time

from . import Meter

PROFILES = (
    {"name": "p_tight", "frame": 10, "jitter": 40, "loss": 500},
    {"name": "p_low", "frame": 20, "jitter": 80, "loss": 2000},
    {"name": "p_bal", "frame": 40, "jitter": 160, "loss": 5000},
    {"name": "p_safe", "frame": 60, "jitter": 320, "loss": 20000},
)

PROFILE_BY_NAME = {tgt["name"]: tgt for tgt in PROFILES}


SCORE_MAX = 1000

_MAGIC = "JIT1"


def score_of(record, tgt):
    """Predicted score for one item at one target."""
    return round((950 - 2 * record["jitter"] - record["loss"] // 100), 3)


def feeds(record, tgt):
    """True when the item can be handled at all."""
    return True


def _structure(records, postings):
    return {
        "records": list(records),
        "profiles": [dict(tgt) for tgt in PROFILES],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every item under every target; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {tgt["name"]: [] for tgt in PROFILES}
    for record in records:
        for tgt in PROFILES:
            meter.charge(1)
            postings[tgt["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "written_at": round(time.time(), 6),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
