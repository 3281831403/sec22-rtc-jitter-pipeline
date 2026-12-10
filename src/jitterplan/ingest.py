"""Intake for raw manifest lines.

A line is kept only when every segment checks out: six pipe separated
fields, a well formed stream name, a known codec (any capitalisation, stored
lower case), and digits that land inside the documented ranges for bitrate,
frame size, jitter and loss.  Anything else is dropped with a reason code and
never reaches the downstream stages, so a rejected line neither occupies an id
nor shifts the numbering of the lines that are kept.

One unit is charged per manifest line examined.
"""

from __future__ import annotations

import re

from . import Meter

CODECS = ('opus', 'aac', 'g722', 'g729')

KBPS_MIN = 100
KBPS_MAX = 20000
FRAMES = (10, 20, 40, 60)
JITTER_MAX = 320
LOSS_MAX = 20000

_STREAM = re.compile(r"[a-z][a-z0-9_]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")


def clean_codec(kind):
    """Normalise a kind spelling for storage and display."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def _digits(text):
    """Return the digits as an int, or ``None`` when the text is not digits."""
    if not _DIGITS.match(text):
        return None
    return int(text)


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        parts = line.strip().split("|")
        if len(parts) != 6:
            _bump(reasons, "bad_fields")
            continue
        stream, codec, kbps_text, frame_text, jitter_text, loss_text = parts
        if not _STREAM.match(stream):
            _bump(reasons, "bad_stream")
            continue
        codec = clean_codec(codec)
        if codec not in CODECS:
            _bump(reasons, "bad_codec")
            continue
        kbps = _digits(kbps_text)
        if kbps is None or not (KBPS_MIN <= kbps <= KBPS_MAX):
            _bump(reasons, "bad_kbps")
            continue
        frame = _digits(frame_text)
        if frame is None or frame not in FRAMES:
            _bump(reasons, "bad_frame")
            continue
        jitter = _digits(jitter_text)
        if jitter is None or not (0 <= jitter <= JITTER_MAX):
            _bump(reasons, "bad_jitter")
            continue
        loss = _digits(loss_text)
        if loss is None or not (0 <= loss <= LOSS_MAX):
            _bump(reasons, "bad_loss")
            continue
        records.append(
            {
                "id": len(records),
                "stream": stream,
                "codec": codec,
                "kbps": kbps,
                "frame": frame,
                "jitter": jitter,
                "loss": loss,
            }
        )
    return records, reasons
