"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: intake counters, request/cache counters and the busiest codecs.  It is
fully deterministic -- no wall clock or other ambient reading -- so two runs over
the same batch render byte-identical text.
"""

from __future__ import annotations

import json

_TOP_CODECS = 3


def _top_codecs(records):
    """Busiest codecs, count first and name as the tie breaker."""
    counts = {}
    for record in records:
        name = record["codec"]
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    return [[name, count] for name, count in ranked[:_TOP_CODECS]]


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache_stats = state["cache"].stats()
    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    return {
        "streams": accepted,
        "rejected": rejected,
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": accepted + rejected,
        "buffered": int(stats.get("buffered", 0)),
        "requests": int(stats.get("requests", 0)),
        "emitted": int(stats.get("emitted", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_codecs": _top_codecs(state["records"]),
        "version": "1",
    }


def render(report):
    """Render a summary as deterministic text."""
    return json.dumps(report, indent=1)
