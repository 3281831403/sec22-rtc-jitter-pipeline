"""Bounded store for assembled request results.

A cached answer is only reusable when the profile, score floor and limit all
match, so the cache key carries all three.  The resident count never exceeds the
capacity: when a new key arrives at a full store the oldest resident is evicted
(first in, first out -- deterministic, no random victim).  A capacity of zero
disables storage entirely, so even the first entry is never retained.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec["profile"], spec["min_score"], spec["limit"])

    def get(self, spec):
        key = self.key_of(spec)
        value = self._data.get(key)
        if value is None:
            self.misses += 1
            return None
        self.hits += 1
        return value

    def put(self, spec, value):
        if self.capacity <= 0:
            return
        key = self.key_of(spec)
        if key in self._data:
            self._data[key] = value
            self._data.move_to_end(key)
            return
        if len(self._data) >= self.capacity:
            self._data.popitem(last=False)
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data.keys())
