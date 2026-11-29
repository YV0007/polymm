"""The precision-weighted perp composite as the harness BTC source (D-070): BTC_SOURCE = "composite".

    binance_perp_bbo (per event)  okx_bbo (10 ms pushes)  bybit_book (20 ms, top rebuilt from the 50-level book)
        ──► one (t, ts, px, conn) frame per venue per day, cached   ──► 100 ms log-price increments per venue
        ──► Δc_t = Σ_i w_i Δln v_{i,t} over the venues valid at t (weights renormalised)   ──► ln c_t = ln B_perp(t_first) + Σ Δc

Why a composite at all (S1, D-048): the three perps co-lead price discovery within ±20 ms, yet their 100 ms increments
correlate only 0.42–0.59, so each venue's top of book carries idiosyncratic noise (its own queue, its own stale
levels, its own stamping jitter) on top of the common BTC move. A feature built from one venue sees that venue's
noise as a "move" the book will not follow: the fitted pass-through is attenuated (errors in variables) and the
forecast carries noise that is never transmitted. Averaging independent noises shrinks them by the inverse of the
precision-weighted count; the common move stays.

Why increments and not levels: the venues sit at different levels (the Binance perp is ~5 bp below the spot, OKX and
Bybit differ by their own basis), so a level average would jump whenever a venue drops out. Increments are basis-free;
the level is anchored once, to Binance's, so the digital slope reads a price within a bp of the perp's.

Why "drop, never zero" for a stale venue: a venue whose last quote is older than STALE_S has stopped telling us anything;
a zero increment from it would say "the price did not move" and pull the composite toward standing still exactly when
the others are moving. The weights of the remaining venues are renormalised for that bin instead.

Why the three-cornered hat for the weights: with Δv_i = ΔB + Δe_i and independent noises, Cov(Δv_i, Δv_j) = Var(ΔB)
for i ≠ j and Var(Δv_i) = Var(ΔB) + Var(Δe_i); three venues give three covariances for one unknown (averaged) and
then each venue's noise variance by subtraction. The weights w_i ∝ 1/Var(Δe_i) are the minimum-variance unbiased
combination; they are fitted on the previous day's increments only (walk-forward), equal on the first day.
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from . import config as C
from . import data as D

log = logging.getLogger(__name__)

NS = D.NS
STEP_NS = D.STEP_NS
CACHE = Path("reports/fv/cache/composite")  # per-venue bin frames and per-day weights; small, rebuilt from the bucket at will
SHORT = {"binance_perp_bbo": "bn", "okx_bbo": "okx", "bybit_book": "bybit", "bybit_bbo": "bybit1"}  # bybit1: the 10 ms level-1 top (D-069)
REPLAY_CHUNK = 500_000  # rows of the Bybit level table turned into Python lists at a time (≈ 90 MB), never the whole hour


# ---- Bybit: the top of the 50-level book, rebuilt from snapshot + delta rows --------------------------------------------


def _bybit_hours(t0: int, t1: int) -> list[tuple[str, str]]:
    """(day, hour) of every hour file from the one holding t0 to the one holding t1 (the recorder rotates a few
    seconds after the hour, so the last seconds of a range sit in the next hour's file)."""
    out = []
    h = datetime.fromtimestamp(t0 // NS, tz=timezone.utc).replace(minute=0, second=0, microsecond=0)
    end = datetime.fromtimestamp(t1 // NS, tz=timezone.utc)
    while h <= end:
        out.append((h.strftime("%Y-%m-%d"), h.strftime("%H")))
        h += timedelta(hours=1)
    return out


def replay_bybit_top(frames: pl.DataFrame, state: dict) -> list[tuple[int, int, float, float]]:
    """Level rows of one hour (ts_recv, conn_id, kind, side, price, size, sorted by ts_recv) → one (ts_recv, conn,
    best bid, best ask) per message, carrying `state` ({"bids": {price: size}, "asks": {...}, "conn": id}) across hours.

    Why a message = a run of equal ts_recv: every level of one frame was stamped once by the recorder, and no two
    frames share a nanosecond. Why reset on a snapshot or a new connection: Bybit sends a snapshot after each
    subscribe and when its own book was rebuilt (docs: "overwrite your local orderbook"); a new conn_id without a
    snapshot row yet means the old book is the old connection's. Why the dicts stay at 50 levels: the venue sends a
    size-0 delta for every level that leaves the 50-level window (checked on 2026-11-20 14:00: 166 309 messages,
    both dicts exactly 50 keys throughout, 0 crossed tops), so max(bids) / min(asks) are the venue's best levels."""
    bids, asks = state["bids"], state["asks"]
    cur_ts, cur_conn = None, state.get("conn")
    out: list[tuple[int, int, float, float]] = []
    for off in range(0, frames.height, REPLAY_CHUNK):
        ch = frames.slice(off, REPLAY_CHUNK)
        cols = [ch[c].to_list() for c in ("ts_recv", "conn_id", "kind", "side", "price", "size")]
        for ts, conn, kind, side, p, sz in zip(*cols):
            if ts != cur_ts:
                if cur_ts is not None and bids and asks:
                    out.append((cur_ts, cur_conn, max(bids), min(asks)))
                if kind == "snapshot" or conn != cur_conn:
                    bids.clear(); asks.clear()
                cur_ts, cur_conn = ts, conn
            d = bids if side == "bid" else asks
            if sz > 0:
                d[p] = sz
            else:
                d.pop(p, None)
    if cur_ts is not None and bids and asks:
        out.append((cur_ts, cur_conn, max(bids), min(asks)))
    state["conn"] = cur_conn
    return out


def bybit_top_bins(root: Path, t0: int, t1: int) -> pl.DataFrame:
    """Last Bybit top-of-book mid per 100 ms bin inside [t0, t1) ns, from feeds/tables/bybit_book, hour by hour with the
    book state carried across hours. Same frame as `D.venue_bins`. The first hour starts from an empty book: its top
    is right from the first message that touches both sides (one or two frames), and t0 sits PRE_DAY_S before the day."""
    state = {"bids": {}, "asks": {}, "conn": None}
    parts = []
    for day, hour in _bybit_hours(t0, t1):
        f = root / "feeds" / "tables" / "bybit_book" / f"dt={day}" / f"hour={hour}" / "part-bybit.parquet"
        if not f.exists():
            continue
        fr = pl.read_parquet(f, columns=["ts_recv", "conn_id", "kind", "side", "price", "size"])
        if not fr["ts_recv"].is_sorted():
            fr = fr.sort("ts_recv", maintain_order=True)
        top = replay_bybit_top(fr, state)
        del fr
        if not top:
            continue
        tf = pl.DataFrame({"ts": [r[0] for r in top], "conn": [r[1] for r in top], "bid": [r[2] for r in top], "ask": [r[3] for r in top]},
                          schema={"ts": pl.Int64, "conn": pl.Int32, "bid": pl.Float64, "ask": pl.Float64})
        tf = (tf.filter((pl.col("ts") >= t0) & (pl.col("ts") < t1) & (pl.col("bid") > 0) & (pl.col("ask") > 0))
              .select(D._bin_of(pl.col("ts")).alias("t"), "ts", ((pl.col("bid") + pl.col("ask")) / 2).alias("px"), "conn")
              .filter(pl.col("t") < t1).group_by("t").agg(pl.col("ts", "px", "conn").sort_by("ts").last()))
        parts.append(tf)
    if not parts:
        return pl.DataFrame(schema=D.BTC_BINS_SCHEMA)
    out = pl.concat(parts)
    return out.group_by("t").agg(pl.col("ts", "px", "conn").sort_by("ts").last()).sort("t").cast(D.BTC_BINS_SCHEMA)


# ---- per-venue bin frames, cached per day ------------------------------------------------------------------------------


def day_range(day: str) -> tuple[int, int]:
    """The ns range `build_day` asks for: PRE_DAY_S before the day to its end."""
    d0, d1 = D.day_bounds(day)
    return (d0 - C.PRE_DAY_S) * NS, d1 * NS


def venue_bins_cached(root: Path, table: str, day: str, cache: Path = CACHE) -> pl.DataFrame:
    """The (t, ts, px, conn) frame of one venue for one day's range, from the cache or built from the feeds tables.
    Why cache: the three runs (equal, precision, two-venue) and the previous-day weights all read the same frames; a
    perp day is ~90 M rows to reduce, the Bybit replay ~1 min a day. A frame is ≤ 880 000 rows, ~10 MB in Parquet,
    so the eleven days of three venues stay on the laptop after the partitions are evicted (D-063)."""
    f = cache / "venue_bins" / table / f"{day}.parquet"
    if f.exists():
        return pl.read_parquet(f)
    t0, t1 = day_range(day)
    tt = time.perf_counter()
    df = bybit_top_bins(root, t0, t1) if table == "bybit_book" else D.venue_bins(root, t0, t1, table)
    if df.height == 0:
        # Why not cache an empty day: no files under feeds/tables/<table>/dt=<day> means either the venue was not recorded
        # yet (bybit_bbo starts 2026-11-26 13:02 UTC, D-069) or the partition was simply not fetched (D-063: fetch, use,
        # evict). A cached empty frame would turn the second case into the first for good, and every later run would
        # silently build the composite without that venue under the same hash. Rebuilding an absent day costs one glob.
        log.warning("venue bins %s %s: no rows (partition absent or venue not recorded yet); not cached, the venue is dropped for this day", table, day)
        return df
    f.parent.mkdir(parents=True, exist_ok=True)
    df.write_parquet(f)
    log.info("venue bins %s %s: %d bins in %.0f s", table, day, df.height, time.perf_counter() - tt)
    return df


def on_grid(frame: pl.DataFrame, t0: int, t1: int, stale_s: float, warm_s: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A bin frame → (ln px carried forward, ts of the carried quote, valid) on the grid [t0, t1).
    valid = a quote exists, is at most stale_s old at the bin's close, and not within warm_s after a reconnect."""
    grid_t = np.arange(t0, t1, STEP_NS, dtype=np.int64)
    n = len(grid_t)
    pos = D.place(grid_t, frame["t"].to_numpy())
    present = np.zeros(n, dtype=bool); present[pos] = True
    px_u, ts_u = np.full(n, np.nan), np.full(n, -1, dtype=np.int64)
    px_u[pos], ts_u[pos] = frame["px"].to_numpy(), frame["ts"].to_numpy()
    last = D.ffill_idx(present)
    has = last >= 0
    li = np.where(has, last, 0)
    px, ts = px_u[li], ts_u[li]
    age = (grid_t - ts) / NS
    warm = D.warmup_mask(grid_t, pos, frame["conn"].to_numpy(), warm_s)
    valid = has & (px > 0) & (age <= stale_s) & ~warm
    return np.where(valid, np.log(px), np.nan), np.where(valid, ts, -1), valid


# ---- the weights -------------------------------------------------------------------------------------------------------


def three_cornered_hat(incs: dict[str, np.ndarray], floor: float) -> dict:
    """Noise variances and precision weights from the venues' increments (bins where every venue has one).
    Var(ΔB) = mean of the pairwise covariances; Var(Δe_i) = Var(Δv_i) − Var(ΔB), floored at floor·Var(Δv_i) so one venue
    can never take the whole weight on a sampling fluke; w_i ∝ 1/Var(Δe_i), Σ w = 1. Two venues work too (one covariance)."""
    names = list(incs)
    X = np.vstack([incs[k] for k in names])
    ok = np.all(np.isfinite(X), axis=0)
    X = X[:, ok]
    n = X.shape[1]
    if n < 100 or len(names) < 2:
        w = np.full(len(names), 1.0 / len(names))
        return {"n": int(n), "weights": dict(zip(names, w.tolist())), "var_b": float("nan"), "noise_var": {}, "noise_share": {}, "fallback": True}
    V = np.cov(X)
    k = len(names)
    var_b = float((V.sum() - np.trace(V)) / (k * (k - 1)))
    noise = np.array([max(V[i, i] - var_b, floor * V[i, i]) for i in range(k)])
    w = (1.0 / noise) / np.sum(1.0 / noise)
    return {"n": int(n), "weights": dict(zip(names, w.tolist())), "var_b": var_b, "venue_var": dict(zip(names, np.diag(V).tolist())),
            "noise_var": dict(zip(names, noise.tolist())), "noise_share": dict(zip(names, (noise / np.diag(V)).tolist())),
            "corr": {f"{a}|{b}": float(V[i, j] / np.sqrt(V[i, i] * V[j, j])) for i, a in enumerate(names) for j, b in enumerate(names) if i < j},
            "fallback": False}


def increments(frames: dict[str, pl.DataFrame], t0: int, t1: int, stale_s: float, warm_s: float) -> dict:
    """Per venue on the grid: ln px, ts, valid, and the 1-bin increment (finite only where valid at t and t − 1)."""
    out = {}
    for name, fr in frames.items():
        lnv, ts, valid = on_grid(fr, t0, t1, stale_s, warm_s)
        inc = np.full(len(lnv), np.nan)
        inc[1:] = np.where(valid[1:] & valid[:-1], lnv[1:] - lnv[:-1], np.nan)
        out[name] = {"lnv": lnv, "ts": ts, "valid": valid, "inc": inc}
    return out


def weights_for_day(root: Path, day: str, venues: tuple[str, ...], mode: str, floor: float, cache: Path = CACHE) -> dict:
    """Equal weights, or the three-cornered hat on the previous day's increments (walk-forward: nothing of `day` is used).
    The previous day's frames come from the cache or are built; a previous day with no data → equal weights, flagged."""
    k = len(venues)
    if mode == "equal":
        return {"day": day, "mode": mode, "weights": {v: 1.0 / k for v in venues}, "fit_day": None, "fallback": False}
    prev = (datetime.strptime(day, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
    t0, t1 = day_range(prev)
    frames = {v: venue_bins_cached(root, v, prev, cache) for v in venues}
    if any(fr.height == 0 for fr in frames.values()):
        return {"day": day, "mode": mode, "weights": {v: 1.0 / k for v in venues}, "fit_day": prev, "fallback": True}
    inc = increments(frames, t0, t1, C.composite()["stale_s"], C.RECONNECT_WARMUP_S)
    hat = three_cornered_hat({v: inc[v]["inc"] for v in venues}, floor)
    return {"day": day, "mode": mode, "fit_day": prev, **hat}


# ---- the composite -----------------------------------------------------------------------------------------------------


def compose(frames: dict[str, pl.DataFrame], weights: dict[str, float], t0: int, t1: int, anchor: str,
            stale_s: float = 0.7, warm_s: float = C.RECONNECT_WARMUP_S) -> tuple[pl.DataFrame, dict]:
    """The composite bin frame (t, ts, px, conn) on [t0, t1) from the venues' bin frames, plus coverage numbers.

    Δc_t = Σ_i w_i Δln v_{i,t} / Σ_i w_i over the venues with an increment at t. ln c starts at the anchor venue's first
    valid bin and cumulates Δc. A bin where no venue has a 1-bin increment but some venue is valid (a venue just came
    back, the others were out) is bridged with the heaviest venue valid at that bin and at the last defined bin, by
    its own move over the gap; a bin where no venue is valid is undefined (no row), and the level resumes afterwards
    from the bridge, never from a zero increment."""
    names = [v for v in frames if v in weights]
    inc = increments({v: frames[v] for v in names}, t0, t1, stale_s, warm_s)
    n = (t1 - t0) // STEP_NS
    W = np.array([weights[v] for v in names])
    I = np.vstack([inc[v]["inc"] for v in names])  # (k, n)
    has = np.isfinite(I)
    wsum = (W[:, None] * has).sum(axis=0)
    dc = np.where(wsum > 0, np.nansum(W[:, None] * np.where(has, I, 0.0), axis=0) / np.where(wsum > 0, wsum, 1.0), np.nan)
    valid = np.vstack([inc[v]["valid"] for v in names])
    any_valid = valid.any(axis=0)
    order = np.argsort(-W)  # bridge preference: heaviest venue first
    lnc = np.full(n, np.nan)
    a = anchor if anchor in names else names[0]
    first = np.flatnonzero(inc[a]["valid"])
    if len(first) == 0:
        return pl.DataFrame(schema=D.BTC_BINS_SCHEMA), {"bins": int(n), "defined": 0}
    i0 = int(first[0])
    lnc[i0] = inc[a]["lnv"][i0]
    level, last_def = lnc[i0], i0
    gaps = np.flatnonzero(~np.isfinite(dc[i0 + 1:])) + i0 + 1
    seg = i0 + 1
    bridges = undefined = 0
    for p in list(gaps) + [n]:
        if p > seg:  # a run of finite increments: cumulate from the last defined level
            lnc[seg:p] = level + np.cumsum(dc[seg:p])
            level, last_def = lnc[p - 1], p - 1
        if p == n:
            break
        if any_valid[p]:
            j = next((int(j) for j in order if valid[j, p] and valid[j, last_def]), None)
            if j is not None:
                level = level + inc[names[j]]["lnv"][p] - inc[names[j]]["lnv"][last_def]
                lnc[p], last_def = level, p
                bridges += 1
            else:  # valid venues at p, none of them valid at the last defined bin: re-anchor to the heaviest
                j = next(int(j) for j in order if valid[j, p])
                level = inc[names[j]]["lnv"][p]
                lnc[p], last_def = level, p
                bridges += 1
        else:
            undefined += 1
        seg = p + 1
    defined = np.isfinite(lnc)
    ts_all = np.vstack([inc[v]["ts"] for v in names])
    ts = np.where(valid, ts_all, -1).max(axis=0)
    grid_t = np.arange(t0, t1, STEP_NS, dtype=np.int64)
    out = pl.DataFrame({"t": grid_t[defined], "ts": ts[defined], "px": np.exp(lnc[defined]), "conn": np.zeros(int(defined.sum()), dtype=np.int32)},
                       schema=D.BTC_BINS_SCHEMA)
    cov = {"bins": int(n), "defined": int(defined.sum()), "all_valid": int(valid.all(axis=0).sum()), "bridges": bridges, "undefined": undefined,
           "valid": {v: float(inc[v]["valid"].mean()) for v in names}, "anchor": a,
           "anchor_level_diff_bp": float(np.nanmean(np.abs(lnc - inc[a]["lnv"])[defined & inc[a]["valid"]]) * 1e4)}
    return out, cov


def composite_bins(root: Path, t0: int, t1: int, cache: Path = CACHE) -> pl.DataFrame:
    """`D.btc_bins` for BTC_SOURCE = "composite": the day is the one `build_day` asked for (t0 = day start − PRE_DAY_S)."""
    cfg = C.composite()
    day = datetime.fromtimestamp(t0 // NS + C.PRE_DAY_S, tz=timezone.utc).strftime("%Y-%m-%d")
    venues = tuple(cfg["venues"])
    frames = {v: venue_bins_cached(root, v, day, cache) for v in venues}
    wd = weights_for_day(root, day, venues, cfg["weights"], cfg["noise_floor"], cache)
    out, cov = compose(frames, wd["weights"], t0, t1, anchor=venues[0], stale_s=cfg["stale_s"])
    absent = [v for v in venues if frames[v].height == 0]  # a venue with no rows that day: "drop, never zero" leaves it out
    rec = {"day": day, "config_hash": C.config_hash(), "venues": list(venues), "absent_venues": absent, **wd, "coverage": cov}
    d = cache / "runs" / C.config_hash()
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{day}.json").write_text(json.dumps(rec, indent=1, default=str))
    log.info("composite %s: weights %s, defined %.4f, all valid %.4f, bridges %d%s", day,
             {SHORT.get(k, k): round(v, 3) for k, v in wd["weights"].items()}, cov["defined"] / cov["bins"], cov["all_valid"] / cov["bins"], cov["bridges"],
             f", ABSENT {absent}" if absent else "")
    if absent and len(venues) - len(absent) < 2:
        # Why raise: with one venue left the "composite" is that venue's own series, another contract than the hash says
        raise RuntimeError(f"composite {day}: only {len(venues) - len(absent)} venue(s) have data ({absent} absent); fetch the partitions first")
    return out


# ---- CLI: warm the per-venue cache ---------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m polymm.fv.composite", description="build the per-venue bin caches for days (fetch, use, evict: D-063)")
    ap.add_argument("--root", default="data_vps")
    ap.add_argument("--days", required=True)
    ap.add_argument("--venues", default="binance_perp_bbo,okx_bbo,bybit_book")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    from .__main__ import parse_days
    for day in parse_days(a.days):
        for v in a.venues.split(","):
            fr = venue_bins_cached(Path(a.root), v, day)
            log.info("%s %s: %d bins", day, v, fr.height)


if __name__ == "__main__":
    main()
