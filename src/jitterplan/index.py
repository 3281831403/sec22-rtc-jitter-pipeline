"""Filing, scoring and a compact deterministic payload format.

Every accepted item is filed under each target profile whose frame, jitter and
loss ceilings can carry it.  The four profile regions are nested (``p_tight`` is
the strictest, ``p_safe`` the most permissive), so each profile's posting list is
a short, pre-filtered list a request can walk instead of scanning the whole
table.  Each list is kept in answer order -- best score first, stream name as the
deterministic tie breaker.

The score mirrors the planner's ground-truth model and depends only on the item::

    clamp(950 - 2 * jitter - loss // 100 - frame // 2, 0, 1000)

The payload is a length prefixed binary format rather than pretty-printed JSON:
it carries no wall clock field, so the same index always serialises to the same
bytes and a deserialise/serialise round trip is byte identical.

One unit is charged per item filed into the index.
"""

from __future__ import annotations

from . import Meter

PROFILES = (
    {"name": "p_tight", "frame": 10, "jitter": 40, "loss": 500},
    {"name": "p_low", "frame": 20, "jitter": 80, "loss": 2000},
    {"name": "p_bal", "frame": 40, "jitter": 160, "loss": 5000},
    {"name": "p_safe", "frame": 60, "jitter": 320, "loss": 20000},
)

PROFILE_BY_NAME = {tgt["name"]: tgt for tgt in PROFILES}

SCORE_MAX = 1000
SCORE_MIN = 0

_MAGIC = b"JIT1"
_CODECS = ("opus", "aac", "g722", "g729")
_CODEC_ID = {name: position for position, name in enumerate(_CODECS)}
_FRAME_ID = {10: 0, 20: 1, 40: 2, 60: 3}
_FRAME_BY_ID = {position: frame for frame, position in _FRAME_ID.items()}


def score_of(record, tgt=None):
    """Predicted score for one item (the target cannot change the model)."""
    score = 950 - 2 * record["jitter"] - record["loss"] // 100 - record["frame"] // 2
    if score < SCORE_MIN:
        return SCORE_MIN
    if score > SCORE_MAX:
        return SCORE_MAX
    return score


def feeds(record, tgt):
    """True when the item fits inside the target's frame/jitter/loss ceilings."""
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


def _build_postings(records):
    """File every item under every profile that can carry it, answer ordered."""
    postings = {tgt["name"]: [] for tgt in PROFILES}
    for record in records:
        for tgt in PROFILES:
            if feeds(record, tgt):
                postings[tgt["name"]].append(record)
    for name in postings:
        postings[name].sort(key=lambda record: (-score_of(record), record["stream"]))
    return postings


def build(records, meter=None):
    """File every item under the profiles that carry it; one unit per item."""
    meter = meter if meter is not None else Meter()
    for record in records:
        meter.charge(1)
    postings = _build_postings(records)
    return _structure(records, postings)


def _encode_uvarint(value):
    chunks = bytearray()
    while value >= 0x80:
        chunks.append((value & 0x7F) | 0x80)
        value >>= 7
    chunks.append(value)
    return bytes(chunks)


def _decode_uvarint(data, position):
    value = 0
    shift = 0
    while True:
        if position >= len(data):
            raise ValueError("truncated index payload")
        byte = data[position]
        position += 1
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return value, position
        shift += 7
        if shift > 35:
            raise ValueError("integer too wide in index payload")


def serialize(index):
    """Write the index out as deterministic, length prefixed bytes."""
    out = bytearray(_MAGIC)
    records = index["records"]
    if len(records) > 0xFFFF:
        raise ValueError("index holds more records than the payload can encode")
    out.append(len(records) & 0xFF)
    out.append((len(records) >> 8) & 0xFF)
    for record in records:
        stream = record["stream"].encode("utf-8")
        out.append(len(stream))
        out.extend(stream)
        codec_code = _CODEC_ID[record["codec"]]
        frame_code = _FRAME_ID[record["frame"]]
        out.append((frame_code << 2) | codec_code)
        out.extend(_encode_uvarint(record["kbps"]))
        out.extend(_encode_uvarint(record["jitter"]))
        out.extend(_encode_uvarint(record["loss"]))
    return bytes(out)


def deserialize(data):
    """Rebuild an index produced by :func:`serialize`."""
    if data[:4] != _MAGIC:
        raise ValueError("unknown index payload")
    position = 4
    if position + 2 > len(data):
        raise ValueError("truncated index payload")
    count = data[position] | (data[position + 1] << 8)
    position += 2
    records = []
    for record_id in range(count):
        if position >= len(data):
            raise ValueError("truncated index payload")
        stream_len = data[position]
        position += 1
        stream = data[position:position + stream_len].decode("utf-8")
        position += stream_len
        packed = data[position]
        position += 1
        codec = _CODECS[packed & 0x03]
        frame = _FRAME_BY_ID[packed >> 2]
        kbps, position = _decode_uvarint(data, position)
        jitter, position = _decode_uvarint(data, position)
        loss, position = _decode_uvarint(data, position)
        records.append(
            {
                "id": record_id,
                "stream": stream,
                "codec": codec,
                "kbps": kbps,
                "frame": frame,
                "jitter": jitter,
                "loss": loss,
            }
        )
    postings = _build_postings(records)
    return _structure(records, postings)
