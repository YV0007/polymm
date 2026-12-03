"""Daily parse (D-042): raw frames of one UTC day → Parquet tables, hour by hour, plus checks.

   data/feeds/raw/<feed>/dt=D/hour=H/*.jsonl.zst  ──►  data/feeds/tables/<table>/dt=D/hour=H/part-<feed>.parquet
                                                  ──►  data/feeds/checks/dt=D/checks.json, checks.md

Hour by hour: the biggest hour (Binance perp best bid/ask, ~2.3 M rows) is ~200 MB in
memory; a day at once would be ~5 GB and grow with every feed added. Once a day and not
in the recorder: the recorder stays a stamping loop; a parser change is a re-parse of raw,
not lost data; and the checks need the whole hour to count gaps.
"""
from __future__ import annotations

import io
import json
import logging
import os
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import zstandard as zstd

from .parsers import PARSER_VERSION, SCHEMAS, Rows, new_rows, parse_line, to_table
from .spec import FEEDS

log = logging.getLogger(__name__)

# Which tables carry a venue stamp, for the staleness check (ts_recv − ts_venue, ms)
STALENESS_TABLES = [t for t, s in SCHEMAS.items() if "ts_venue" in s.names]


def hours_of(root: Path, feed: str, day: str) -> list[str]:
    d = root / "raw" / feed / f"dt={day}"
    return sorted(p.name.split("=")[1] for p in d.glob("hour=*")) if d.exists() else []


def iter_lines(path: Path):
    with open(path, "rb") as fh, zstd.ZstdDecompressor().stream_reader(fh) as r:
        for line in io.TextIOWrapper(r, encoding="utf-8", newline="\n", errors="replace"):
            yield line.encode()


CHUNK_ROWS = 300_000  # rows (over all tables) held in Python before they go to the Parquet writer
# Rows and not lines: a depth line is ~100 level rows; 200 000 depth lines were 20 M rows
# and 3.5 GB on the VPS (2026-11-15), the very peak the chunking was meant to remove


class _HourWriter:
    """One ParquetWriter per table of a feed-hour, opened on first use, closed by `close`.
    Streamed in chunks (D-044): the first parser held a whole hour as Python tuples and
    turned it into a table at the end; a 2.5 M-row Binance hour was ~2 GB that way and the
    VPS OOM-killed the parse of 2026-11-14 (4 GB box, two recorders beside it). A writer
    takes CHUNK_ROWS rows at a time, so memory is flat whatever the hour's size."""

    def __init__(self, root: Path, feed: str, day: str, hour: str):
        self.root, self.feed, self.day, self.hour = root, feed, day, hour
        self._w: dict[str, pq.ParquetWriter] = {}
        self.rows: dict[str, int] = defaultdict(int)

    def write(self, rows: Rows) -> None:
        for t, r in rows.items():
            if not r:
                continue
            tbl = to_table(t, r)
            if t not in self._w:
                d = self.root / "tables" / t / f"dt={self.day}" / f"hour={self.hour}"
                d.mkdir(parents=True, exist_ok=True)
                self._w[t] = pq.ParquetWriter(d / f"part-{self.feed}.parquet.tmp", tbl.schema, compression="zstd")
            self._w[t].write_table(tbl)
            self.rows[t] += tbl.num_rows
            r.clear()

    def close(self) -> None:
        for t, w in self._w.items():
            w.close()
            tmp = self.root / "tables" / t / f"dt={self.day}" / f"hour={self.hour}" / f"part-{self.feed}.parquet.tmp"
            os.replace(tmp, tmp.with_suffix(""))
        self._w.clear()


class _Staleness:
    """ts_recv − ts_venue in ms, every row of every stamped table of the hour (a float32 per
    row: a 2.5 M-row hour is 10 MB, not 2 GB of tuples)."""

    def __init__(self):
        self._acc: dict[str, list[np.ndarray]] = defaultdict(list)

    def update(self, rows: Rows) -> None:
        for t in STALENESS_TABLES:
            r = rows.get(t)
            if not r:
                continue
            i = SCHEMAS[t].get_field_index("ts_venue")
            d = np.fromiter(((x[0] - x[i]) / 1e6 for x in r if x[i] is not None), dtype=np.float32)
            if d.size:
                self._acc[t].append(d)

    def result(self) -> dict:
        out = {}
        for t, parts in self._acc.items():
            d = np.concatenate(parts)
            out[t] = {"n": int(d.size), "p50": round(float(np.quantile(d, 0.5)), 1), "p99": round(float(np.quantile(d, 0.99)), 1),
                      "min": round(float(d.min()), 1)}
        return out


class _Gaps:
    """Sequence checks a venue makes possible, kept across chunks. A gap = a message we did
    not receive."""

    def __init__(self, feed: str):
        self.feed = feed
        self.seen = None  # last (conn, …) key of the table being chained
        self.msgs = 0
        self.gaps = 0
        self.table = {"binance_perp_book": "binance_depth", "binance_spot_depth": "binance_depth", "bybit": "bybit_book",
                      "coinbase": "coinbase_heartbeat", "okx": "okx_bbo"}.get(feed)
        # A second chain for bybit: the feed carries two sequenced streams; the level-1 top (bybit_bbo) is checked on
        # `seq` (the cross sequence, non-decreasing across all book levels), `u` may repeat (3 s re-snapshots)
        self.bbo_seen = None
        self.bbo_msgs = 0
        self.bbo_decreases = 0
        self.streams: dict[str, int] = defaultdict(int)  # binance_depth: messages per cadence label (D-077)

    def update(self, rows: Rows) -> None:
        if self.feed == "bybit" and rows.get("bybit_bbo"):
            for r in rows["bybit_bbo"]:
                if r[9] is None:
                    continue
                self.bbo_msgs += 1
                if self.bbo_seen is not None and self.bbo_seen[0] == r[1] and r[9] < self.bbo_seen[1]:
                    self.bbo_decreases += 1
                self.bbo_seen = (r[1], r[9])
        t = self.table
        if not t or not rows.get(t):
            return
        if t == "binance_depth":
            # one row per level; the sequence is per message: collapse on (conn, first_id, last_id, prev)
            for r in rows[t]:
                key = (r[1], r[5], r[6], r[7])
                if key == self.seen:
                    continue
                self.msgs += 1
                self.streams[r[11] or "?"] += 1
                if self.seen is not None and self.seen[0] == key[0]:
                    # Cadence-free: pu == previous u (perp) or U == previous u + 1 (spot) holds whatever the spacing
                    ok = (key[3] == self.seen[2]) if self.feed == "binance_perp_book" else (key[1] == self.seen[2] + 1)
                    self.gaps += 0 if ok else 1
                self.seen = key
        elif t == "bybit_book":
            for r in rows[t]:
                key = (r[1], r[5])
                if key == self.seen:
                    continue
                self.msgs += 1
                if self.seen is not None and self.seen[0] == key[0] and r[4] == "delta" and key[1] != self.seen[1] + 1:
                    self.gaps += 1
                self.seen = key
        elif t == "coinbase_heartbeat":
            # consecutive heartbeats one second apart: count heartbeats and sequence resets
            for r in rows[t]:
                self.msgs += 1
                if self.seen is not None and r[1] == self.seen[0] and r[4] < self.seen[1]:
                    self.gaps += 1
                self.seen = (r[1], r[4])
        elif t == "okx_bbo":
            for r in rows[t]:
                if r[4] is None:
                    continue
                self.msgs += 1
                if self.seen is not None and r[4] <= self.seen:
                    self.gaps += 1
                self.seen = r[4]

    def result(self) -> dict:
        if not self.table or not self.msgs:
            return {}
        name = {"coinbase_heartbeat": "sequence_resets", "okx_bbo": "non_increasing"}.get(self.table, "gaps")
        out = {self.table: {"msgs": self.msgs, name: self.gaps}}
        if self.streams:
            out[self.table]["streams"] = dict(self.streams)
        if self.bbo_msgs:
            out["bybit_bbo"] = {"msgs": self.bbo_msgs, "seq_decreases": self.bbo_decreases}
        return out


def parse_hour(root: Path, feed: str, day: str, hour: str) -> dict:
    """Parse one feed-hour; write its tables in chunks; return its check numbers."""
    src = root / "raw" / feed / f"dt={day}" / f"hour={hour}"
    files = sorted(p for p in src.glob("*.jsonl.zst"))
    rows = new_rows()
    errors: list = []
    n_lines = 0
    writer, stale, gaps = _HourWriter(root, feed, day, hour), _Staleness(), _Gaps(feed)
    reconnects = 0

    def flush() -> None:
        nonlocal reconnects
        stale.update(rows)
        gaps.update(rows)
        reconnects += len(rows["feeds_reconnects"])
        writer.write(rows)

    for f in files:
        for line in iter_lines(f):
            n_lines += 1
            parse_line(feed, line, rows, errors)
            if n_lines % 1000 == 0 and sum(map(len, rows.values())) >= CHUNK_ROWS:
                flush()
    flush()
    writer.close()
    chk = {"lines": n_lines, "files": len(files), "rows": dict(writer.rows), "parse_errors": len(errors),
           "error_samples": [e for e in errors if e][:5], "reconnects": reconnects}
    chk["staleness_ms"] = stale.result()
    chk["gaps"] = gaps.result()
    return chk


def parse_day(root: Path, day: str, feeds: list[str] | None = None, force: bool = False) -> dict:
    """All feeds of a day. Skips feed-hours whose output already carries PARSER_VERSION."""
    t0 = time.perf_counter()
    feeds = feeds or list(FEEDS)
    checks: dict = {"day": day, "parser_version": PARSER_VERSION, "feeds": {}}
    for feed in feeds:
        fc = {}
        for hour in hours_of(root, feed, day):
            if not hour_closed(day, hour):
                # A table written from a half-recorded hour would carry PARSER_VERSION and
                # never be redone; the hour is parsed once its last raw file is rotated and flushed
                fc[hour] = {"skipped": "hour still open"}
                continue
            if not force and _done(root, feed, day, hour):
                fc[hour] = {"skipped": "already parsed with this version"}
                continue
            try:
                fc[hour] = parse_hour(root, feed, day, hour)
            except Exception as e:  # a broken hour must not stop the other 23
                log.exception("parse %s %s %s failed", feed, day, hour)
                fc[hour] = {"failed": repr(e)}
            log.info("parsed %s %s %s: %s", feed, day, hour, {k: v for k, v in fc[hour].items() if k in ("lines", "parse_errors", "reconnects")})
        checks["feeds"][feed] = fc
    checks["seconds"] = round(time.perf_counter() - t0, 1)
    out = root / "checks" / f"dt={day}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "checks.json").write_text(json.dumps(checks, indent=1))
    (out / "checks.md").write_text(checks_md(checks))
    return checks


def hour_closed(day: str, hour: str, now: float | None = None, grace_s: float = 300) -> bool:
    end = datetime.strptime(f"{day} {hour}", "%Y-%m-%d %H").replace(tzinfo=timezone.utc).timestamp() + 3600
    return end + grace_s <= (now if now is not None else time.time())


def _done(root: Path, feed: str, day: str, hour: str) -> bool:
    """Parsed already if any table file of this feed-hour exists with the current version
    (hours with zero rows leave no file and are re-parsed: cheap)."""
    for t in SCHEMAS:
        f = root / "tables" / t / f"dt={day}" / f"hour={hour}" / f"part-{feed}.parquet"
        if f.exists():
            md = pq.read_schema(f).metadata or {}
            return md.get(b"parser_version") == str(PARSER_VERSION).encode()
    return False


def checks_md(c: dict) -> str:
    L = [f"# Feeds parse — {c['day']} (parser v{c['parser_version']}, {c.get('seconds', 0)} s)", "",
         "| feed | hours | lines | rows | parse errors | reconnects | gaps | staleness ms, p50/p99 per table |", "|---|---|---|---|---|---|---|---|"]
    for feed, hrs in c["feeds"].items():
        done = [h for h in hrs.values() if "lines" in h]
        lines = sum(h["lines"] for h in done)
        rows = sum(sum(h["rows"].values()) for h in done)
        errs = sum(h["parse_errors"] for h in done)
        rec = sum(h["reconnects"] for h in done)
        gaps = defaultdict(int)
        for h in done:
            for t, g in h["gaps"].items():
                for k, v in g.items():
                    if isinstance(v, dict):  # messages per cadence label (D-077): shown beside the gaps, one line per day
                        for k2, v2 in v.items():
                            gaps[f"{t}.{k2}"] += v2
                    elif k != "msgs":
                        gaps[f"{t}.{k}"] += v
        # staleness pooled over the hours: n-weighted p50 and the worst p99, per table
        acc: dict[str, list] = defaultdict(list)
        for h in done:
            for t, s in h["staleness_ms"].items():
                acc[t].append(s)
        st = "; ".join(f"{t.replace('binance_', '').replace('deribit_', '')} {sum(s['p50'] * s['n'] for s in v) / sum(s['n'] for s in v):.0f}/{max(s['p99'] for s in v):.0f}"
                       for t, v in sorted(acc.items(), key=lambda kv: -sum(s['n'] for s in kv[1]))[:4])
        L.append(f"| {feed} | {len(done)}/{len(hrs)} | {lines} | {rows} | {errs} | {rec} | {dict(gaps) or '–'} | {st} |")
    return "\n".join(L) + "\n"


def yesterday() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
