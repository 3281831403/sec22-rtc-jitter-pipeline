"""Realtime jitter buffer profile planning pipeline

A realtime gateway keeps a few jitter buffer profiles with their own frame
size, jitter and loss ceilings.  Streams are filed under the profiles that
can carry them, and a request picks the smoothest streams for one profile.

Stages talk to each other through plain dicts.  The shapes below are part of the
public contract and must stay stable:

    Record = {"id": int, "stream": str, "codec": str, "kbps": int,
              "frame": int, "jitter": int, "loss": int}
    Hit    = {"id": str, "profile": str, "quality": int, "kbps": int}
    Request = {"profile": str, "min_score": int, "limit": int}
    State  = see :mod:`jitterplan.pipeline`

Target profiles are ``p_tight``, ``p_low``, ``p_bal`` and ``p_safe``; the
profile table lives in :mod:`jitterplan.index`.

Work is accounted in abstract units.  Every stage charges a unit for each item
it touches (a manifest line, a filed item, a posting entry, an emitted hit).
When a caller supplies a meter the stage charges that one, otherwise it charges
a throw-away meter; that keeps the accounting free of module level state and
reproducible from run to run.
"""

__all__ = ["Meter", "__version__"]

__version__ = "1"


class Meter:
    """Accumulates abstract work units."""

    __slots__ = ("ops",)

    def __init__(self):
        self.ops = 0

    def charge(self, units=1):
        units = int(units)
        if units > 0:
            self.ops += units

    def reset(self):
        self.ops = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Meter(ops=%d)" % self.ops
