"""Cadence regimes of the Binance depth recording (D-077): which stream a `binance_depth` row came from.

The perp book was recorded from `btcusdt@depth@100ms` from 2026-11-13 and from the real-time diff stream
`btcusdt@depth@0ms` since the switch instant below; the spot book stays on `depth@100ms` (the public spot
feed has nothing faster). A historical back-fill at 100 ms (CryptoHFTData, 2025-07 → 2025-11) will use the
same `depth@100ms` label, so one column tells every regime apart and no later schema change is needed.

Every row keeps Binance's own `E`, `U`, `u`, `pu`, so the regimes mix soundly as long as a reader never
assumes 100 ms between messages: a 0 ms message arrives whenever the book changed (every ~26 ms when busy,
dynamically adjusted by Binance) and carries fewer levels; a 100 ms message is the batch of the last 100 ms,
in which a level that went A → B → A collapsed to nothing. That churn (≈ 30 % more observed level changes
on the fine stream) is exactly what the queue and cancel studies need.
"""
from __future__ import annotations

STREAM_0MS = "depth@0ms"
STREAM_100MS = "depth@100ms"

# First Binance event time `E` (ns since epoch, UTC) of the first depth@0ms message the recorder stored:
# 2026-12-03 13:25:11.721 UTC (E = 1796304311721 ms; received at ts_recv 1796304311857079755, U = 12320193332605,
# u = 12320193345154, pu = 12320193332497; the last depth@100ms message stored had E = 13:24:57.179, u = 12320189800791;
# the 14.5 s between them are the restart, re-anchored by the on-connect REST snapshot at 13:25:12).
# A constant, never recomputed: it is a fact about the recording, not about today's data. Rows with a perp event
# time at or after it are depth@0ms; before it, depth@100ms.
PERP_DEPTH_SWITCH_NS: int | None = 1_796_304_311_721_000_000


def stream_label(stream: str | None) -> str | None:
    """`btcusdt@depth@0ms` → `depth@0ms`: the label without the symbol, so one value covers every symbol
    and matches a vendor back-fill labelled by cadence alone. Unknown shapes are kept as sent (a label we
    did not expect is still information); None stays None."""
    if not stream:
        return None
    _, sep, rest = stream.partition("@")
    return rest if sep else stream


def perp_depth_stream_at(ts_venue_ns: int | None) -> str | None:
    """The perp stream a row of a file written before the `stream` column existed (parser v1) came from,
    by its event time against the switch instant. None when the row has no venue stamp or the switch is
    not recorded yet: a reader must then treat the regime as unknown, not guess."""
    if ts_venue_ns is None or PERP_DEPTH_SWITCH_NS is None:
        return None
    return STREAM_0MS if ts_venue_ns >= PERP_DEPTH_SWITCH_NS else STREAM_100MS
