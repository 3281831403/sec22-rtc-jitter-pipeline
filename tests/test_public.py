"""Public checks for the sec22-rtc-jitter-pipeline pipeline.

The batch below is generated deterministically so a failure is reproducible.
Nothing here measures a budget; it pins the contract the counted targets are
built on: what a batch reports about itself, what a hit looks like, how the
score floor narrows a result, that the payload round-trips and that the summary
carries the documented fields.
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jitterplan import cache, index, pipeline, query  # noqa: E402

CODECS = ("opus", "aac", "g722", "g729")
RATES = (100, 300, 600, 1200, 2400, 6000, 12000, 20000)
FRAMES = (10, 20, 40, 60)
JITTERS = (0, 20, 40, 60, 80, 120, 160, 240, 320)
LOSSES = (0, 100, 400, 1500, 4000, 12000)
KINDS = ('opus', 'aac', 'g722', 'g729')
CODECS = KINDS
LAYOUTS = KINDS
TIERS = KINDS
LANGS = KINDS

FLOORS = (100, 300, 500, 700)
TIGHT_FLOORS = (0, 100, 200, 300, 400, 500, 600, 700, 800, 900)
LIMITS = (3, 5, 8, 12)

PROFILES = index.PROFILES
PROFILE_BY_NAME = index.PROFILE_BY_NAME

_STREAM = re.compile(r"[a-z][a-z0-9_]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")


def make_lines(seed, n):
    """Deterministic batch of well formed manifest lines."""
    rng = random.Random(seed)
    lines = []
    for position in range(n):
        codec = rng.choice(KINDS)
        if rng.random() < 0.14:
            codec = codec.upper()
        lines.append(
            "v%04d|%s|%d|%d|%d|%d"
            % (
                position + 1,
                codec,
                rng.choice(RATES),
                rng.choice(FRAMES),
                rng.choice(JITTERS),
                rng.choice(LOSSES),
            )
        )
    return lines


def bad_lines():
    """Twenty malformed manifest lines covering the rejection reasons."""
    return ['not-a-manifest-line', 'v0001|opus|2400|20|40', 'v0001|opus|2400|20|40|100|extra', '', 'V0001|opus|2400|20|40|100', '0001|opus|2400|20|40|100', 'v|opus|2400|20|40|100', 'v0001|opusx|2400|20|40|100', 'v0001||2400|20|40|100', 'v0001|opus|50|20|40|100', 'v0001|opus|2400|30|40|100', 'v0001|opus|2400|x|40|100', 'v0001|opus|2400|20|400|100', 'v0001|opus|2400|20|x|100', 'v0001|opus|2400|20|40|25000', 'v0001|opus|2400|20|40|abc', 'v0001|opus|abc|20|40|100', 'v0001|opus|2400|20|40|100000', 'v0001|opus|2400|20|40|1s', '  ']


def malformed_six():
    """One malformed line per rejection reason."""
    return ['not-a-manifest-line', 'V0002|opus|2400|20|40|100', 'v0002|opusx|2400|20|40|100', 'v0002|opus|50|20|40|100', 'v0002|opus|2400|30|40|100', 'v0002|opus|2400|20|400|100']


def boundary_lines():
    """Accepted lines sitting exactly on the range boundaries."""
    return ['e001|g729|100|10|0|0', 'e002|g722|20000|60|320|20000']


def edge_lines():
    """Duplicate keys and out of range values around the edges."""
    return ['dupstream|opus|2400|20|40|100', 'dupstream|opus|2400|20|40|100', 'dupstream|aac|100|10|0|0', 'edgestream|g722|20000|60|320|20000', 'edgestream01|opus|99|20|40|100', 'edgestream02|opus|20001|20|40|100', 'edgestream03|opus|2400|30|40|100', 'edgestream04|opus|2400|20|321|100']


def batch_with_rejects(seed, total, bad):
    """A batch of ``total`` lines that carries ``bad`` malformed lines."""
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    noisy = bad_lines() * (bad // len(bad_lines()))
    return good[:half] + noisy + good[half:]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    clips = []
    for line in lines:
        parts = line.strip().split("|")
        if len(parts) != 6:
            continue
        stream, codec, kbps_text, frame_text, jitter_text, loss_text = parts
        if not _STREAM.match(stream):
            continue
        codec = codec.lower()
        if codec not in ("opus", "aac", "g722", "g729"):
            continue
        if not _DIGITS.match(kbps_text) or not _DIGITS.match(frame_text):
            continue
        if not _DIGITS.match(jitter_text) or not _DIGITS.match(loss_text):
            continue
        kbps, frame = int(kbps_text), int(frame_text)
        jitter, loss = int(jitter_text), int(loss_text)
        if not (100 <= kbps <= 20000):
            continue
        if frame not in (10, 20, 40, 60):
            continue
        if not (0 <= jitter <= 320):
            continue
        if not (0 <= loss <= 20000):
            continue
        clips.append(
            {
                "id": len(clips),
                "stream": stream,
                "codec": codec,
                "kbps": kbps,
                "frame": frame,
                "jitter": jitter,
                "loss": loss,
            }
        )
    return clips


def reference_score(clip, tgt):
    """Independent score model, shared with no implementation code."""
    score = (950 - 2 * clip["jitter"] - clip["loss"] // 100
        - clip["frame"] // 2)
    if score < 0:
        return 0
    if score > 1000:
        return 1000
    return int(score)


def reference_hits(clips, spec):
    """Independent answer for one request, used as ground truth."""
    tgt = PROFILE_BY_NAME[spec["profile"]]
    rows = []
    for clip in clips:
        if not (clip["frame"] <= tgt["frame"] and clip["jitter"] <= tgt["jitter"]
        and clip["loss"] <= tgt["loss"]):
            continue
        score = reference_score(clip, tgt)
        if score < spec["min_score"]:
            continue
        rows.append((score, clip))
    rows.sort(key=lambda pair: (-pair[0], pair[1]["stream"]))
    return [
        {
            "id": clip["stream"],
            "profile": tgt["name"],
            "quality": score,
            "kbps": clip["kbps"],
        }
        for score, clip in rows[: spec["limit"]]
    ]


def make_requests(seed, n, limit=None):
    """Deterministic requests: target, score floor and limit."""
    rng = random.Random(seed)
    floors = FLOORS if limit is None else TIGHT_FLOORS
    requests = []
    seen = set()
    attempts = 0
    while len(requests) < n:
        attempts += 1
        if attempts > 20000:
            raise ValueError("cannot build %d distinct requests" % n)
        spec = {
            "profile": rng.choice([tgt["name"] for tgt in PROFILES]),
            "min_score": rng.choice(floors),
            "limit": limit if limit is not None else rng.choice(LIMITS),
        }
        key = (spec["profile"], spec["min_score"], spec["limit"])
        if key in seen:
            continue
        seen.add(key)
        requests.append(spec)
    return requests


def expected_placements(clips):
    """How many item/target placements a correct build files."""
    total = 0
    for clip in clips:
        for tgt in PROFILES:
            if (clip["frame"] <= tgt["frame"] and clip["jitter"] <= tgt["jitter"]
        and clip["loss"] <= tgt["loss"]):
                total += 1
    return total


def top_kinds(clips, top=3):
    """Busiest kinds, count first and name as the tie breaker."""
    counts = {}
    for clip in clips:
        name = clip["codec"]
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:top]
    return [[name, count] for name, count in ranked]


def f1(got, want):
    """Identity level F1 between two answer lists."""
    got_ids = {hit["id"] for hit in got}
    want_ids = {hit["id"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def ids(hits):
    return [hit["id"] for hit in hits]


def test_batch_counts_clean_and_malformed():
    lines = make_lines(11, 40) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["streams"] == 40
    assert report["rejected"] == len(bad_lines())
    assert report["total"] == len(lines)
    assert sum(report["reject_reasons"].values()) == len(bad_lines())


def test_request_shape_and_order():
    lines = make_lines(12, 60)
    state = pipeline.build(lines)
    spec = {"profile": "p_safe", "min_score": 0, "limit": 5}
    answer = pipeline.plan(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    assert isinstance(hits, list) and len(hits) == 5
    for hit in hits:
        assert set(hit) == {"id", "profile", "quality", "kbps"}
        assert isinstance(hit["id"], str)
        assert hit["profile"] == "p_safe"
        assert isinstance(hit["quality"], int) and not isinstance(hit["quality"], bool)
        assert isinstance(hit["kbps"], int) and not isinstance(hit["kbps"], bool)
    order = [(-hit["quality"], hit["id"]) for hit in hits]
    assert order == sorted(order)


def test_score_floor_narrows_result():
    lines = make_lines(13, 80)
    clips = parse_reference(lines)
    state = pipeline.build(lines)
    for spec in (
        {"profile": "p_tight", "min_score": 300, "limit": 4},
        {"profile": "p_low", "min_score": 500, "limit": 3},
        {"profile": "p_bal", "min_score": 300, "limit": 6},
    ):
        got = ids(pipeline.plan(state, spec)["hits"])
        want = ids(reference_hits(clips, spec))
        assert got == want, spec


def test_serialized_payload_roundtrips():
    lines = make_lines(14, 60) + bad_lines()
    clips = parse_reference(lines)
    state = pipeline.build(lines)
    data = index.serialize(state["index"])
    assert isinstance(data, bytes) and data
    restored = index.deserialize(data)
    assert index.serialize(restored) == data
    for spec in (
        {"profile": "p_low", "min_score": 300, "limit": 4},
        {"profile": "p_bal", "min_score": 500, "limit": 2},
    ):
        from_copy = query.run(restored, cache.Cache(8), spec)
        assert ids(from_copy) == ids(reference_hits(clips, spec)), spec


def test_summary_schema_and_rendered_text():
    lines = make_lines(15, 50)
    state = pipeline.build(lines)
    assert pipeline.plan(state, {"profile": "p_tight", "min_score": 300, "limit": 3})["ok"] is True
    report = pipeline.summarize(state)
    expected = {
        "streams",
        "rejected",
        "reject_reasons",
        "total",
        "buffered",
        "requests",
        "emitted",
        "cache_hits",
        "cache_misses",
        "top_codecs",
        "version",
    }
    assert set(report) == expected
    assert report["version"] == "1"
    assert report["requests"] == 1
    assert report["streams"] == 50
    rendered = pipeline.text(state)
    parsed = json.loads(rendered)
    assert parsed == report
    assert parsed["top_codecs"]
    for entry in parsed["top_codecs"]:
        assert isinstance(entry, list) and len(entry) == 2
        assert isinstance(entry[0], str) and isinstance(entry[1], int)
