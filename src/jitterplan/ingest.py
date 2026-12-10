"""Intake for raw manifest lines.

A manifest line has six ``|`` separated segments::

    stream|codec|kbps|frame|jitter|loss

Intake is strict: a line is only kept when every segment matches the documented
contract.  A rejected line is counted once under a short reason code and never
reaches the index, so it cannot consume an id or skew the accounts.

Validation rules, applied in order (first failure wins):

* exactly six segments;
* ``stream`` matches ``[a-z][a-z0-9_]{1,15}``;
* ``codec`` (case insensitive) is one of :data:`CODECS`;
* the four numeric segments are 1-7 digit, non-negative integers;
* ``kbps`` is 100..20000, ``frame`` is one of 10/20/40/60,
  ``jitter`` is 0..320 and ``loss`` is 0..20000.

Each examined line costs one unit, whether it is kept or rejected.
"""

from __future__ import annotations

from . import Meter

CODECS = ('opus', 'g722', 'g729', 'aac')
_CODEC_SET = frozenset(CODECS)
_FRAME_SET = frozenset((10, 20, 40, 60))

_DIGIT_MAX = 7
_STREAM_BYTES = set(b"abcdefghijklmnopqrstuvwxyz0123456789_")
_STREAM_FIRST = set(b"abcdefghijklmnopqrstuvwxyz")


def clean_codec(kind):
    """Normalise a kind spelling: lower case, no surrounding whitespace."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def _nonneg_int(text):
    """Parse a 1..7 digit non-negative integer, else ``None``."""
    if not text or len(text) > _DIGIT_MAX:
        return None
    value = 0
    for ch in text:
        if ch < "0" or ch > "9":
            return None
        value = value * 10 + (ord(ch) - 48)
    return value


def _valid_stream(text):
    if not (2 <= len(text) <= 16):
        return False
    encoded = text.encode("utf-8", "ignore")
    if len(encoded) != len(text) or not encoded:
        return False
    if encoded[0] not in _STREAM_FIRST:
        return False
    return all(ch in _STREAM_BYTES for ch in encoded[1:])


def _validate(stream, codec_text, kbps_text, frame_text, jitter_text, loss_text):
    """Return ``(record_kwargs, reason)``; reason is empty when the line is kept."""
    if not _valid_stream(stream):
        return None, "bad_stream"
    codec = clean_codec(codec_text)
    if codec not in _CODEC_SET:
        return None, "bad_codec"
    kbps = _nonneg_int(kbps_text)
    frame = _nonneg_int(frame_text)
    jitter = _nonneg_int(jitter_text)
    loss = _nonneg_int(loss_text)
    if kbps is None or frame is None or jitter is None or loss is None:
        return None, "bad_number"
    if not (100 <= kbps <= 20000):
        return None, "bad_kbps"
    if frame not in _FRAME_SET:
        return None, "bad_frame"
    if not (0 <= jitter <= 320):
        return None, "bad_jitter"
    if not (0 <= loss <= 20000):
        return None, "bad_loss"
    return (
        {
            "stream": stream,
            "codec": codec,
            "kbps": kbps,
            "frame": frame,
            "jitter": jitter,
            "loss": loss,
        },
        "",
    )


def parse_lines(lines, meter=None):
    """Split raw lines into validated records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it.  Records carry the id assigned at acceptance time,
    starting at zero with no gaps, so rejected lines never shift later ids.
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
        kwargs, reason = _validate(*parts)
        if reason:
            _bump(reasons, reason)
            continue
        kwargs["id"] = len(records)
        records.append(kwargs)
    return records, reasons
