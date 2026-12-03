"""S0 of the nowcast plan (D-044): one 100 ms receive clock for every top-of-book source.

   feeds/tables/<venue tob>/dt=D/hour=H  spot/spot_quotes  events/tob + reference/markets
        ──► feeds/tables/grid_100ms/dt=D/hour=H/part-grid.parquet        36 000 rows per hour
        ──► feeds/tables/feeds_staleness/dt=D/part-day.parquet            source × hour quantiles
        ──► feeds/tables/feeds_clean_windows/dt=D/part-day.parquet        source: [t0, t1) usable

A grid, because every venue speaks on its own event clock, and the nowcast is about what WE
knew at time t. Row t of the grid holds, for each source, the last update whose receive stamp
is <= t, with that stamp kept (so age = t − ts_recv) and the venue's own stamp kept (so
staleness = ts_recv − ts_venue). Nothing is interpolated: a source that has not spoken since
t−3 s shows its 3 s old quote and an age of 3 s, and the model decides what that is worth.
100 ms, because the leads we are after are 50–300 ms (plan §3.3); a 1 s grid would average them
away (Epps effect); 10 ms would be 8.6 M rows a day for sources that update ~10×/s.
Binance spot's best bid/ask stream carries no venue stamp; its ts_venue is RECONSTRUCTED from the
spot depth stream's event times and update-ID ranges (`spot_venue_times`, D-047): ±10–25 ms, not exact.
Hour by hour with a carry: an hour of Binance best bid/ask is 2.5 M rows, a day is 50 M;
the first row of an hour takes its "last known" state from the previous hour's last grid row.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl

log = logging.getLogger(__name__)

STEP_NS = 100_000_000
HOUR_NS = 3_600_000_000_000
NS = 1_000_000_000
TABLE = "grid_100ms"
# The spot depth stream's own cadence, its own constant and not STEP_NS: the two are both 100 ms by coincidence.
# The grid step is our choice; the cadence is Binance's, and the perp depth stream no longer has one (depth@0ms
# since 2026-12-03, D-077: a message whenever the book changes). Only the spot path below may assume a spacing.
SPOT_DEPTH_CADENCE_NS = 100_000_000

# A source = one top-of-book stream reduced to (ts_recv, ts_venue, bid, ask, bid_sz, ask_sz).
# These columns rather than the venue's own names: the grid is read by models that loop over
# sources; one layout, prefixed by the source name, is what makes that loop a one-liner.
SOURCES = ["bn_perp", "bn_spot", "okx", "bybit", "cb", "hl"]
REFS = ["chainlink", "pyth", "twap60", "rtds_chainlink"]  # value-only sources (one price, no book)
COLS = ["ts_recv", "ts_venue", "bid", "ask", "bid_sz", "ask_sz"]
REF_COLS = ["ts_recv", "ts_venue", "ts_price", "px"]
PM_COLS = ["ts_recv", "ts_venue", "bid", "ask", "win"]

# Clean-window rules per source. silence_s: the longest quiet gap a healthy stream shows
# (every venue here updates many times a second; Chainlink/Pyth/TWAP once a second).
# stale_hi_ms: a 1 s bucket whose median staleness is above this is a queueing/transit
# incident, not the venue's normal path (set from the 2026-11-13 p50s × 3 + 300 ms margin).
RULES: dict[str, dict] = {
    "bn_perp": {"silence_s": 5, "stale_hi_ms": 700, "seq": "update_id"},
    "bn_spot": {"silence_s": 5, "stale_hi_ms": 700, "seq": "update_id"},  # stamp reconstructed (D-047)
    "okx": {"silence_s": 5, "stale_hi_ms": 700, "seq": "seq_id"},
    "bybit": {"silence_s": 5, "stale_hi_ms": 700, "seq": None},
    "cb": {"silence_s": 10, "stale_hi_ms": 500, "seq": "sequence"},
    "hl": {"silence_s": 10, "stale_hi_ms": 1500, "seq": None},
    "chainlink": {"silence_s": 10, "stale_hi_ms": 4000, "seq": None},
    "pyth": {"silence_s": 10, "stale_hi_ms": 1500, "seq": None},
    "twap60": {"silence_s": 10, "stale_hi_ms": 4000, "seq": None},
    "rtds_chainlink": {"silence_s": 10, "stale_hi_ms": 1500, "seq": None},
}
FEED_OF = {"bn_perp": "binance_perp_bbo", "okx": "okx", "bybit": "bybit", "cb": "coinbase", "hl": "hyperliquid",
           "chainlink": "polybolt", "twap60": "polybolt", "pyth": "polybolt_pyth", "rtds_chainlink": "rtds"}
MIN_WINDOW_S = 10
WARMUP_S = 2  # after a reconnect the first frames are the venue's catch-up, not live quotes


def hour_start_ns(day: str, hour: str) -> int:
    return int(datetime.strptime(f"{day} {hour}", "%Y-%m-%d %H").replace(tzinfo=timezone.utc).timestamp()) * NS


def _part(root: Path, table: str, day: str, hour: str) -> list[Path]:
    d = root / "feeds" / "tables" / table / f"dt={day}" / f"hour={hour}"
    return sorted(d.glob("*.parquet")) if d.exists() else []


def _layer(root: Path, layer: str, table: str, day: str, hour: str) -> list[Path]:
    d = root / layer / table / f"dt={day}" / f"hour={hour}"
    return sorted(d.glob("*.parquet")) if d.exists() else []


def _empty(cols: list[str], extra: dict | None = None) -> pl.DataFrame:
    sch = {"ts_recv": pl.Int64, "ts_venue": pl.Int64, "ts_price": pl.Int64, "px": pl.Float64, "bid": pl.Float64, "ask": pl.Float64,
           "bid_sz": pl.Float64, "ask_sz": pl.Float64, "win": pl.Int64, "seq": pl.Int64, "conn_id": pl.Int32}
    sch.update(extra or {})
    return pl.DataFrame(schema={c: sch[c] for c in cols})


# ---- loaders: one feed-hour → updates sorted by ts_recv ----------------------------------------


SOURCE_COLS = ["ts_recv", "ts_venue", "bid", "ask", "bid_sz", "ask_sz", "seq", "conn_id"]
RAW_COLS = ["ts_recv", "ts_venue", "seq", "conn_id"]  # what the clean-window and staleness passes need per update
PERP_RENAME = {"bid_qty": "bid_sz", "ask_qty": "ask_sz", "update_id": "seq"}


def load_source(root: Path, src: str, day: str, hour: str) -> pl.DataFrame:
    """Updates of one source in one hour: COLS (+ seq, conn_id) sorted by ts_recv, eagerly. Only the
    columns the grid and the clean windows need are read (Parquet is columnar: ~1/3 of the bytes).
    `build_hour` does not use this for the big sources (see `_source_query`); S1 and the spot path do."""
    if src == "bn_spot":
        return _load_spot(root, day, hour)
    q = _source_query(root, src, day, hour)
    return _empty(SOURCE_COLS) if q is None else q.collect().sort("ts_recv")


def _load_spot(root: Path, day: str, hour: str) -> pl.DataFrame:
    f = _layer(root, "spot", "spot_quotes", day, hour)
    if not f:
        return _empty(SOURCE_COLS)
    # symbol != "" because the main recorder stores its reconnect marker as a row with no symbol
    q = (pl.scan_parquet(f).filter((pl.col("symbol") == "BTCUSDT") & pl.col("bid").is_not_null())
         .select(pl.col("ts_recv_ns").alias("ts_recv"), pl.lit(None, pl.Int64).alias("ts_venue"), "bid", "ask",
                 pl.col("bid_qty").alias("bid_sz"), pl.col("ask_qty").alias("ask_sz"), pl.col("update_id").alias("seq"), "conn_id"))
    # Filter and sort inside the query: the spot hour is ~1 M updates; collecting first made three copies of it
    df = q.filter(pl.col("bid").is_not_null() & pl.col("ask").is_not_null()).sort("ts_recv").collect()
    return df.with_columns(spot_venue_times(root, day, hour, df["seq"].to_numpy()).alias("ts_venue"))


def _source_query(root: Path, src: str, day: str, hour: str) -> pl.LazyFrame | None:
    """The hour of one source as a lazy query (SOURCE_COLS, bid and ask present, not sorted), or None
    when the hour has no file. `load_source` collects and sorts it; `build_hour` reads the perp, the one
    source too big to collect whole on the VPS, chunk by chunk instead (`_perp_hour_chunked`, D-067)."""
    if src == "bn_perp":
        f = _part(root, "binance_perp_bbo", day, hour)
        if not f:
            return None
        q = pl.scan_parquet(f).rename(PERP_RENAME).select(SOURCE_COLS)
    elif src == "bn_spot":
        raise KeyError("bn_spot has no lazy path (spot_venue_times needs the seq array); use load_source")
    elif src == "okx":
        f = _part(root, "okx_bbo", day, hour)
        if not f:
            return None
        q = pl.scan_parquet(f).select("ts_recv", "ts_venue", "bid", "ask", "bid_sz", "ask_sz", pl.col("seq_id").alias("seq"), "conn_id")
    elif src == "bybit":
        f = _part(root, "bybit_ticker", day, hour)
        if not f:
            return None
        # Forward-fill: Bybit's ticker deltas carry only the fields that changed; a delta
        # with a new bid1 and no ask1 means "ask1 unchanged", so the last ask1 is still true
        q = (pl.scan_parquet(f).sort("ts_recv")
             .select("ts_recv", "ts_venue", pl.col("bid1").forward_fill().alias("bid"), pl.col("ask1").forward_fill().alias("ask"),
                     pl.col("bid1_size").forward_fill().alias("bid_sz"), pl.col("ask1_size").forward_fill().alias("ask_sz"),
                     pl.lit(None, pl.Int64).alias("seq"), "conn_id"))
    elif src == "cb":
        f = _part(root, "coinbase_ticker", day, hour)
        if not f:
            return None
        q = (pl.scan_parquet(f).filter(pl.col("product") == "BTC-USD")
             .select("ts_recv", "ts_venue", pl.col("best_bid").alias("bid"), pl.col("best_ask").alias("ask"), pl.col("best_bid_size").alias("bid_sz"),
                     pl.col("best_ask_size").alias("ask_sz"), pl.col("sequence").alias("seq"), "conn_id"))
    elif src == "hl":
        f = _part(root, "hl_bbo", day, hour)
        if not f:
            return None
        q = pl.scan_parquet(f).select("ts_recv", "ts_venue", "bid", "ask", "bid_sz", "ask_sz", pl.lit(None, pl.Int64).alias("seq"), "conn_id")
    else:
        raise KeyError(src)
    return q.filter(pl.col("bid").is_not_null() & pl.col("ask").is_not_null())


# ---- Binance spot: venue time from the depth stream's update IDs (D-047) -----------------------


def _prev_hour(day: str, hour: str) -> tuple[str, str]:
    if hour == "00":
        pday = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() - 86400
        return datetime.fromtimestamp(pday, tz=timezone.utc).strftime("%Y-%m-%d"), "23"
    return day, f"{int(hour) - 1:02d}"


def _spot_depth_msgs(root: Path, day: str, hour: str) -> pl.DataFrame:
    """One row per spot depth@100ms message: (first_id, last_id, ts_venue = Binance event time E)."""
    f = _part(root, "binance_depth", day, hour)
    if not f:
        return pl.DataFrame(schema={"first_id": pl.Int64, "last_id": pl.Int64, "ts_venue": pl.Int64})
    # The hour holds the perp file beside the spot one, and the two may carry different parser versions (the
    # `stream` column arrived with v2, D-077): a column one file lacks is filled with null, one it has in excess is
    # dropped, so a mixed hour scans; only market, the ids and E are read anyway
    return (pl.scan_parquet(f, missing_columns="insert", extra_columns="ignore")
            .filter((pl.col("market") == "spot") & pl.col("first_id").is_not_null())
            .group_by("first_id", "last_id").agg(pl.col("ts_venue").min()).sort("last_id").collect())


def spot_venue_times(root: Path, day: str, hour: str, ids: np.ndarray) -> pl.Series:
    """Venue time (ns) for Binance spot best bid/ask updates, from their book update IDs.

    The spot bookTicker message has an update ID `u` but no time. The spot depth@100ms stream sends,
    every ~100 ms, Binance's event time E and the range [U, u] of update IDs the message covers. So
    an update with ID q happened inside the message i whose range holds it, between E_{i-1} and E_i,
    and its position inside the ID range places it in time:

        t(q) = E_{i-1} + (q − U_i + 1) / (u_i − U_i + 1) · (E_i − E_{i-1})

    Interpolated rather than E_i taken as is: E_i is an upper bound, on average 50 ms late. Tested on the
    perp, where every quote has a true time (11-15 09:00, 2.6 M quotes): median error +0.8 ms, mean
    |error| 9 ms, 90 % within −26…+19 ms; E_i alone is +52 ms biased (research/s0_grid.md §5b).
    It does not depend on our pipe: only Binance's own numbers enter, so a backlog on our side
    does not move the estimate (receive time minus a typical delay would inherit it).

    Edge cases: the first message of the hour takes E_{i-1} from the previous hour's last message;
    when a message is missing (U_i ≠ u_{i-1} + 1, a dropped frame or a reconnect) or there is no
    previous one, E_{i-1} = E_i − 100 ms (the spot stream's cadence, SPOT_DEPTH_CADENCE_NS; the perp stream has
    none since D-077 and is not read here). An ID outside every message
    (depth stream down, or a gap) gets null, so the update has no venue time rather than a guess."""
    out = np.full(len(ids), -1, dtype=np.int64)
    m = _spot_depth_msgs(root, day, hour)
    if not m.height or not len(ids):
        return pl.Series(out, dtype=pl.Int64).set(pl.Series(np.ones(len(ids), dtype=bool)), None)
    U, u, E = (m[c].to_numpy().astype(np.int64) for c in ("first_id", "last_id", "ts_venue"))
    pm = _spot_depth_msgs(root, *_prev_hour(day, hour))
    first_prev = pm.tail(1) if pm.height else None
    e0 = int(first_prev["ts_venue"][0]) if first_prev is not None and int(first_prev["last_id"][0]) + 1 == U[0] else E[0] - SPOT_DEPTH_CADENCE_NS
    contiguous = np.r_[True, U[1:] == u[:-1] + 1]
    e_prev = np.where(contiguous, np.r_[e0, E[:-1]], E - SPOT_DEPTH_CADENCE_NS)
    q = np.nan_to_num(ids.astype(float), nan=-1).astype(np.int64)
    i = np.searchsorted(u, q, side="left")
    ok = (q >= 0) & (i < len(u))
    ok[ok] &= U[i[ok]] <= q[ok]
    j = i[ok]
    frac = (q[ok] - U[j] + 1) / (u[j] - U[j] + 1)
    out[ok] = (e_prev[j] + frac * (E[j] - e_prev[j])).astype(np.int64)
    return pl.Series(out, dtype=pl.Int64).set(pl.Series(~ok), None)



def load_ref(root: Path, src: str, day: str, hour: str) -> pl.DataFrame:
    """One reference price (Chainlink, Pyth, TWAP, RTDS Chainlink): REF_COLS + conn_id."""
    f = _part(root, "poly_reference_price", day, hour)
    cols = REF_COLS + ["conn_id"]
    if not f:
        return _empty(cols)
    # Snapshot rows are dropped: on (re)connect the server replays the last minute; those values
    # are true at ts_price but reached us now, so they would count as a 60 s staleness burst
    return (pl.scan_parquet(f).filter((pl.col("source") == src) & ~pl.col("snapshot") & pl.col("value").is_not_null())
            .select("ts_recv", "ts_venue", "ts_price", pl.col("value").alias("px"), "conn_id").collect().sort("ts_recv"))


def load_usdt(root: Path, day: str, hour: str) -> pl.DataFrame:
    """Coinbase USDT-USD: the basis between USD venues (Coinbase) and USDT venues (the rest)."""
    f = _part(root, "coinbase_ticker", day, hour)
    if not f:
        return _empty(["ts_recv", "ts_venue", "bid", "ask"])
    return (pl.scan_parquet(f).filter(pl.col("product") == "USDT-USD")
            .select("ts_recv", "ts_venue", pl.col("best_bid").alias("bid"), pl.col("best_ask").alias("ask")).collect().sort("ts_recv"))


def btc15m_up_tokens(root: Path, day: str) -> pl.DataFrame:
    """asset_id → window start (s) of every BTC 15m "Up" token the universe watcher saw up to
    and including `day` (a window's market is subscribed the day before when it spans midnight)."""
    base = root / "reference" / "markets"
    files = [p for d in sorted(base.glob("dt=*")) if d.name[3:] <= day for p in d.rglob("*.parquet")]
    if not files:
        return pl.DataFrame(schema={"asset_id": pl.String, "win": pl.Int64})
    # extra_columns="ignore": the universe watcher added columns over time (outcome_index on 11-07);
    # only four are read here, so newer files' extras must not fail the scan
    m = pl.scan_parquet(files, extra_columns="ignore").filter((pl.col("family") == "btc_15m") & (pl.col("outcome") == "Up")
                                      & pl.col("market_slug").str.starts_with("btc-updown-15m-"))
    return (m.select("asset_id", pl.col("market_slug").str.extract(r"(\d+)$").cast(pl.Int64).alias("win"))
            .unique().collect())


def load_pm(root: Path, day: str, hour: str, tokens: pl.DataFrame) -> pl.DataFrame:
    """Polymarket BTC 15m top of book (server-side best bid/ask of the Up token), with the
    window start each row belongs to. Sizes are not in this event; the replayed book has them."""
    f = _layer(root, "events", "tob", day, hour)
    if not f or not tokens.height:
        return _empty(PM_COLS)
    return (pl.scan_parquet(f).join(tokens.lazy(), on="asset_id", how="inner")
            .select(pl.col("ts_recv_ns").alias("ts_recv"), (pl.col("ts_exch_ms") * 1_000_000).alias("ts_venue"),
                    pl.col("best_bid").alias("bid"), pl.col("best_ask").alias("ask"), "win")
            .filter(pl.col("bid").is_not_null() & pl.col("ask").is_not_null()).collect().sort("ts_recv"))


# ---- the grid -------------------------------------------------------------------------------


def _last_per_bin(df: pl.DataFrame, cols: list[str], t0: int) -> pl.DataFrame:
    """Reduce updates to the last one per 100 ms bin, keyed by the grid time it is visible at
    (bin = ceil(ts_recv / step) · step: an update at 12:00:00.030 is known at the 12:00:00.100
    grid point, and one at exactly 12:00:00.100 at that point too). `df` need not be sorted:
    the last update is taken by ts_recv inside each bin, so chunks of an hour reduce the same way
    as the whole hour and two reductions compose (D-068)."""
    if not df.height:
        return pl.DataFrame(schema={"t": pl.Int64, **{c: df.schema[c] for c in cols}})
    return (df.with_columns((((pl.col("ts_recv") + STEP_NS - 1) // STEP_NS) * STEP_NS).alias("t"))
            .group_by("t").agg([pl.col(c).sort_by("ts_recv", maintain_order=True).last() for c in cols]).sort("t"))


CHUNK_ROWS = 300_000  # the parser's Parquet row-group size; one chunk of the perp hour is ~25 MB in memory


def _perp_hour_chunked(root: Path, day: str, hour: str, t0: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    """The perp hour reduced chunk by chunk: (raw RAW_COLS of every update, sorted by ts_recv; last update per bin).

    The perp best bid/ask is up to 8 M rows an hour (2026-11-25 15:00 UTC: 7.8 M). Collecting the hour
    (8 columns), sorting it (a second copy) and hashing it for the per-bin reduction peaked at ~1.8 GB on the
    VPS, where the two recorders leave ~1.8 GB free, and the nightly parse was OOM-killed (D-068). Reading one
    row group at a time keeps the transient at one chunk; what stays is the 4-column raw frame the clean-window
    and staleness passes need (~250 MB for 8 M rows) and the ~36 000 per-bin rows."""
    files = _part(root, "binance_perp_bbo", day, hour)
    if not files:
        return _empty(RAW_COLS), _last_per_bin(_empty(SOURCE_COLS), COLS, t0)
    raw_parts, bin_parts = [], []
    for f in files:
        scan = pl.scan_parquet(f).rename(PERP_RENAME).select(SOURCE_COLS)
        n_rows = scan.select(pl.len()).collect().item()
        for off in range(0, n_rows, CHUNK_ROWS):
            # Slicing on the scan: polars reads only the row groups the slice covers (the parser writes
            # CHUNK_ROWS-sized row groups), so one chunk is ~25 MB in memory and nothing else of the file
            c = scan.slice(off, CHUNK_ROWS).filter(pl.col("bid").is_not_null() & pl.col("ask").is_not_null()).collect()
            if not c.height:
                continue
            raw_parts.append(c.select(RAW_COLS))
            bin_parts.append(_last_per_bin(c, COLS, t0))
            del c
    if not raw_parts:
        return _empty(RAW_COLS), _last_per_bin(_empty(SOURCE_COLS), COLS, t0)
    # No rechunk: a contiguous copy of the 4-column frame (~230 MB on the busiest hour) would be the new peak;
    # the clean-window pass reads one column at a time, which copies 70 MB per column from the chunks instead
    raw = pl.concat(raw_parts, rechunk=False)
    del raw_parts
    # Checked before sorting: the recorder writes in receive order, so the hour is normally sorted already and
    # the check is one pass without a copy; a sort would double the frame for nothing
    raw = raw.set_sorted("ts_recv") if raw["ts_recv"].is_sorted() else raw.sort("ts_recv")
    bins = _last_per_bin(pl.concat(bin_parts), COLS, t0)  # a bin that straddles two chunks: the later update wins
    return raw, bins


def _join_source(grid: pl.DataFrame, upd: pl.DataFrame, cols: list[str], prefix: str, prev: dict | None) -> pl.DataFrame:
    """Left-join the per-bin last updates on the grid, forward-fill (a quote stands until the
    next update), seed the first rows from the previous hour's last state, prefix the names."""
    g = grid.join(upd, on="t", how="left")
    if prev:  # Without it the first seconds of every hour would read as "unknown"
        seed = {c: prev.get(f"{prefix}_{c}") for c in cols}
        g = g.with_columns([pl.when(pl.col("t") == grid["t"][0]).then(pl.coalesce(pl.col(c), pl.lit(seed[c]))).otherwise(pl.col(c)).alias(c) for c in cols])
    g = g.with_columns([pl.col(c).forward_fill() for c in cols])
    return g.rename({c: f"{prefix}_{c}" for c in cols})


def _micro(prefix: str) -> pl.Expr:
    b, a, bs, as_ = (pl.col(f"{prefix}_{c}") for c in ("bid", "ask", "bid_sz", "ask_sz"))
    return (a * bs + b * as_) / (bs + as_)


def build_hour(root: Path, day: str, hour: str, prev_state: dict | None, tokens: pl.DataFrame) -> tuple[pl.DataFrame, dict, dict]:
    """The hour's grid, the last row as a dict (the next hour's seed) and raw per-source frames
    the clean-window pass needs (ts_recv, seq, staleness, conn_id)."""
    t0 = hour_start_ns(day, hour)
    grid = pl.DataFrame({"t": pl.int_range(t0, t0 + HOUR_NS, STEP_NS, eager=True, dtype=pl.Int64)})
    raw: dict[str, pl.DataFrame] = {}
    for src in SOURCES:
        if src == "bn_perp":  # up to 8 M updates an hour: never collected whole (D-068)
            raw[src], upd = _perp_hour_chunked(root, day, hour, t0)
        else:  # the other sources are 10–300 k updates an hour; the spot path also needs the seq array eagerly
            u = load_source(root, src, day, hour)
            raw[src] = u.select(RAW_COLS)
            upd = _last_per_bin(u, COLS, t0)
            del u
        grid = _join_source(grid, upd, COLS, src, prev_state)
        grid = grid.with_columns(_micro(src).alias(f"{src}_micro"))
        del upd
    for src in REFS:
        u = load_ref(root, src, day, hour)
        raw[src] = u.select("ts_recv", "ts_venue", pl.lit(None, pl.Int64).alias("seq"), "conn_id")
        grid = _join_source(grid, _last_per_bin(u, REF_COLS, t0), REF_COLS, src, prev_state)
    u = load_usdt(root, day, hour)
    grid = _join_source(grid, _last_per_bin(u, ["ts_recv", "ts_venue", "bid", "ask"], t0), ["ts_recv", "ts_venue", "bid", "ask"], "usdt", prev_state)
    # Polymarket: the token of the window that contains t; never carried across windows
    pm = load_pm(root, day, hour, tokens)
    pmb = _last_per_bin(pm, PM_COLS, t0)
    grid = grid.with_columns(((pl.col("t") // NS) // 900 * 900).alias("win"))
    g = grid.join(pmb.rename({c: f"pm_{c}" for c in PM_COLS if c != "win"}), on=["t", "win"], how="left")
    if prev_state and prev_state.get("pm_ts_recv") is not None and prev_state.get("win") == int(g["win"][0]):
        g = g.with_columns([pl.when(pl.col("t") == t0).then(pl.coalesce(pl.col(c), pl.lit(prev_state[c]))).otherwise(pl.col(c)).alias(c)
                            for c in ("pm_ts_recv", "pm_ts_venue", "pm_bid", "pm_ask")])
    g = g.with_columns([pl.col(c).forward_fill().over("win") for c in ("pm_ts_recv", "pm_ts_venue", "pm_bid", "pm_ask")])
    g = g.with_columns(((pl.col("pm_bid") + pl.col("pm_ask")) / 2).alias("pm_mid"))
    last = g.tail(1).to_dicts()[0]
    return g, last, raw


# ---- clean windows ---------------------------------------------------------------------------


def _cuts(src: str, u: pl.DataFrame, reconnect_ts: list[int], t0: int) -> pl.DataFrame:
    """Every reason a source's stream is not trustworthy, as (t_cut, t_resume, reason).
    reconnect: from the marker until WARMUP_S after the first frame of the new connection.
    silence:   from the last frame before a gap > silence_s to the next frame (the venue, or
               the socket, was not delivering: a quote standing through it is stale, not calm).
    seq:       a sequence number that goes backwards or skips (a message we never got).
    stale:     a 1 s bucket whose median ts_recv − ts_venue is above stale_hi_ms."""
    r = RULES[src]
    parts = []
    # Numpy on single columns: `u` is every update of the hour (8 M rows for the perp); the previous version
    # filtered and re-columned the whole 4-column frame twice, ~430 MB of copies on top of the frame itself (D-068).
    # ts_recv has no nulls, so to_numpy is a zero-copy view; a diff is one 8-byte column.
    ts_np = u["ts_recv"].to_numpy()
    n = len(ts_np)

    def pairs(idx: np.ndarray, tt: np.ndarray, reason: str) -> pl.DataFrame:
        # idx indexes a diff: entry j compares row j and row j + 1, the cut runs from row j to row j + 1
        return pl.DataFrame({"t_cut": tt[idx], "t_resume": tt[idx + 1]}).with_columns(pl.lit(reason).alias("reason"))

    if n:
        big = np.flatnonzero(np.diff(ts_np) > r["silence_s"] * NS)
        if big.size:
            parts.append(pairs(big, ts_np, "silence"))
        # The hour's edges count too: a stream that stops at +600 s and never resumes has no
        # "next frame" to measure a gap to; the silence runs from its last frame to the hour end
        # (and merges with the next hour's leading silence, see merge_windows)
        if t0 + HOUR_NS - int(ts_np[-1]) > r["silence_s"] * NS:
            parts.append(pl.DataFrame({"t_cut": [int(ts_np[-1])], "t_resume": [t0 + HOUR_NS], "reason": ["silence"]}))
        if int(ts_np[0]) - t0 > r["silence_s"] * NS:
            parts.append(pl.DataFrame({"t_cut": [t0], "t_resume": [int(ts_np[0])], "reason": ["silence"]}))
        if r["seq"] and u["seq"].null_count() < n:
            # The closed interval is [previous frame, this frame): the lost message lived between the two,
            # so the quote standing through that interval may have been wrong
            if u["seq"].null_count():
                sub = u.select("ts_recv", "seq", "conn_id").filter(pl.col("seq").is_not_null())
                sq, cn, tt = sub["seq"].to_numpy(), sub["conn_id"].to_numpy(), sub["ts_recv"].to_numpy()
                del sub
            else:
                sq, cn, tt = u["seq"].to_numpy(), u["conn_id"].to_numpy(), ts_np
            # Shifted views are compared instead of np.diff: a boolean per row (1 byte) instead of an 8-byte difference
            bad = np.flatnonzero((sq[1:] <= sq[:-1]) & (cn[1:] == cn[:-1]))
            del sq, cn
            if bad.size:
                parts.append(pairs(bad, tt, "seq"))
        if r["stale_hi_ms"] and u["ts_venue"].null_count() < n:
            st = (u.lazy().select(((pl.col("ts_recv") - pl.col("ts_venue")) / 1e6).alias("stale"), (pl.col("ts_recv") // NS).alias("sec"))
                  .drop_nulls("stale").group_by("sec").agg(pl.col("stale").median().alias("med")).filter(pl.col("med") > r["stale_hi_ms"]).collect())
            if st.height:
                parts.append(st.select((pl.col("sec") * NS).alias("t_cut"), ((pl.col("sec") + 1) * NS).alias("t_resume"), pl.lit("stale").alias("reason")))
    for rt in reconnect_ts:
        k = int(np.searchsorted(ts_np, rt, side="right"))  # first frame after the marker (ts_recv is sorted)
        resume = int(ts_np[k]) + WARMUP_S * NS if k < n else t0 + HOUR_NS
        parts.append(pl.DataFrame({"t_cut": [rt], "t_resume": [resume], "reason": ["reconnect"]}))
    if not parts:
        return pl.DataFrame(schema={"t_cut": pl.Int64, "t_resume": pl.Int64, "reason": pl.String})
    return pl.concat([p.cast({"t_cut": pl.Int64, "t_resume": pl.Int64}) for p in parts]).sort("t_cut")


def reconnects_of(root: Path, feed: str, day: str, hour: str) -> list[int]:
    if feed == "bn_spot":
        f = _layer(root, "spot", "spot_quotes", day, hour)
        return pl.scan_parquet(f).filter(pl.col("symbol") == "").select("ts_recv_ns").collect()["ts_recv_ns"].to_list() if f else []
    f = _part(root, "feeds_reconnects", day, hour)
    return pl.scan_parquet(f).filter(pl.col("feed") == feed).select("ts_recv").collect()["ts_recv"].to_list() if f else []


def windows_from_cuts(src: str, cuts: pl.DataFrame, t0: int, t1: int, first_ts: int | None, last_ts: int | None, n: int) -> list[dict]:
    """[t0, t1) minus the cut intervals, merged, dropping windows shorter than MIN_WINDOW_S.
    A source with no update at all in the hour is one closed interval (reason "no_data")."""
    if first_ts is None:
        return [{"source": src, "t0": t0, "t1": t1, "clean": False, "reason": "no_data", "n_updates": 0}]
    closed: list[tuple[int, int, str]] = []
    for c in cuts.iter_rows(named=True):
        closed.append((max(c["t_cut"], t0), min(c["t_resume"], t1), c["reason"]))
    closed.sort()
    out: list[dict] = []
    cur = t0
    for a, b, reason in closed:
        if a > cur:
            out.append({"source": src, "t0": cur, "t1": a, "clean": True, "reason": "", "n_updates": 0})
        if out and not out[-1]["clean"] and out[-1]["t1"] >= a:  # overlapping cuts merge, reasons join
            out[-1]["t1"] = max(out[-1]["t1"], b)
            if reason not in out[-1]["reason"]:
                out[-1]["reason"] += "+" + reason
        else:
            out.append({"source": src, "t0": a, "t1": max(b, a), "clean": False, "reason": reason, "n_updates": 0})
        cur = max(cur, b)
    if cur < t1:
        out.append({"source": src, "t0": cur, "t1": t1, "clean": True, "reason": "", "n_updates": 0})
    out = [w for w in out if w["t1"] > w["t0"]]
    for w in out:  # short clean windows are not worth a test: mark them
        if w["clean"] and (w["t1"] - w["t0"]) < MIN_WINDOW_S * NS:
            w["clean"], w["reason"] = False, "short"
    return out


def clean_windows_hour(root: Path, raw: dict[str, pl.DataFrame], day: str, hour: str) -> pl.DataFrame:
    t0 = hour_start_ns(day, hour)
    rows: list[dict] = []
    for src, u in raw.items():
        rec = reconnects_of(root, FEED_OF.get(src, src), day, hour)
        cuts = _cuts(src, u, rec, t0)
        first = int(u["ts_recv"][0]) if u.height else None
        ws = windows_from_cuts(src, cuts, t0, t0 + HOUR_NS, first, int(u["ts_recv"][-1]) if u.height else None, u.height)
        if u.height:
            ts_np = u["ts_recv"].to_numpy()  # sorted: a window's count is the difference of two bisections
            for w in ws:
                w["n_updates"] = int(np.searchsorted(ts_np, w["t1"]) - np.searchsorted(ts_np, w["t0"]))
        rows += ws
    return pl.DataFrame(rows, schema={"source": pl.String, "t0": pl.Int64, "t1": pl.Int64, "clean": pl.Boolean, "reason": pl.String, "n_updates": pl.Int64})


def merge_windows(ws: pl.DataFrame) -> pl.DataFrame:
    """Join windows that touch across hour boundaries with the same status and reason."""
    if not ws.height:
        return ws
    out: list[dict] = []
    for r in ws.sort("source", "t0").iter_rows(named=True):
        p = out[-1] if out else None
        if p and p["source"] == r["source"] and p["t1"] == r["t0"] and p["clean"] == r["clean"] and p["reason"] == r["reason"]:
            p["t1"] = r["t1"]
            p["n_updates"] += r["n_updates"]
        else:
            out.append(dict(r))
    return pl.DataFrame(out, schema=ws.schema)


# ---- staleness ---------------------------------------------------------------------------


QS = [0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99]


def staleness_hour(raw: dict[str, pl.DataFrame], day: str, hour: str) -> pl.DataFrame:
    rows = []
    for src, u in raw.items():
        if not u.height or u["ts_venue"].null_count() == u.height:
            continue
        d = u.lazy().select(((pl.col("ts_recv") - pl.col("ts_venue")) / 1e6).alias("s")).drop_nulls().collect()["s"]
        rows.append({"source": src, "day": day, "hour": int(hour), "n": d.len(), "mean": float(d.mean()), "min": float(d.min()), "max": float(d.max()),
                     "neg_share": float((d < 0).mean()), **{f"p{int(q * 100):02d}": float(d.quantile(q)) for q in QS}})
    sch = {"source": pl.String, "day": pl.String, "hour": pl.Int32, "n": pl.Int64, "mean": pl.Float64, "min": pl.Float64, "max": pl.Float64,
           "neg_share": pl.Float64, **{f"p{int(q * 100):02d}": pl.Float64 for q in QS}}
    return pl.DataFrame(rows, schema=sch)


# ---- day driver ---------------------------------------------------------------------------


def hours_available(root: Path, day: str) -> list[str]:
    """Hours any grid source has a parsed table for (the parse writes closed hours only)."""
    hs: set[str] = set()
    for t in ("binance_perp_bbo", "okx_bbo", "bybit_ticker", "coinbase_ticker", "hl_bbo", "poly_reference_price"):
        d = root / "feeds" / "tables" / t / f"dt={day}"
        hs |= {p.name.split("=")[1] for p in d.glob("hour=*")} if d.exists() else set()
    return sorted(hs)


def _prev_state(root: Path, day: str, hour: str) -> dict | None:
    """Last grid row of the previous hour (same day, or the last hour of the day before)."""
    day, hour = _prev_hour(day, hour)
    f = _part(root, TABLE, day, hour)
    if not f:
        return None
    return pl.read_parquet(f[0]).tail(1).to_dicts()[0]


def build_day(root: Path, day: str, hours: list[str] | None = None, force: bool = False) -> dict:
    """Grid, staleness and clean windows for every parsed hour of `day`. Hours already built
    are skipped unless `force` (their table file is the record)."""
    t_start = time.perf_counter()
    tokens = btc15m_up_tokens(root, day)
    hours = hours or hours_available(root, day)
    ws_parts, st_parts, built = [], [], []
    prev = None
    for h in hours:
        out = root / "feeds" / "tables" / TABLE / f"dt={day}" / f"hour={h}"
        if out.exists() and any(out.glob("*.parquet")) and not force:
            prev = pl.read_parquet(next(out.glob("*.parquet"))).tail(1).to_dicts()[0]
            continue
        if prev is None:
            prev = _prev_state(root, day, h)
        g, prev, raw = build_hour(root, day, h, prev, tokens)
        out.mkdir(parents=True, exist_ok=True)
        tmp = out / "part-grid.parquet.tmp"
        g.write_parquet(tmp, compression="zstd")
        tmp.rename(out / "part-grid.parquet")
        ws_parts.append(clean_windows_hour(root, raw, day, h))
        st_parts.append(staleness_hour(raw, day, h))
        built.append(h)
        log.info("grid %s %s: %d rows, %d sources with data", day, h, g.height, sum(1 for u in raw.values() if u.height))
    for name, parts in (("feeds_clean_windows", ws_parts), ("feeds_staleness", st_parts)):
        d = root / "feeds" / "tables" / name / f"dt={day}"
        d.mkdir(parents=True, exist_ok=True)
        old = d / "part-day.parquet"
        prev_df = pl.read_parquet(old) if old.exists() else None
        new = pl.concat(parts) if parts else None
        if new is None and prev_df is None:
            continue
        df = pl.concat([x for x in (prev_df, new) if x is not None])
        if name == "feeds_clean_windows":
            # rebuilt hours replace their old windows, then touching windows are merged
            if prev_df is not None and built:
                lo = [hour_start_ns(day, h) for h in built]
                keep = prev_df.filter(~pl.any_horizontal([(pl.col("t0") >= x) & (pl.col("t0") < x + HOUR_NS) for x in lo]))
                df = pl.concat([keep, new]) if new is not None else keep
            df = merge_windows(df.unique(subset=["source", "t0"], keep="last"))
        else:
            df = df.unique(subset=["source", "day", "hour"], keep="last").sort("source", "hour")
        tmp = d / "part-day.parquet.tmp"
        df.write_parquet(tmp, compression="zstd")
        tmp.rename(old)
    return {"day": day, "hours_built": built, "seconds": round(time.perf_counter() - t_start, 1)}
