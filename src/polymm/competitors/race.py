"""The race after a Binance jump: do the makers reprice the stale side before a taker hits it?

Jump = the first Binance tick at which |ln S_t / S_{t-1 s}| crosses the threshold (3 or 5 bps), 3 s refractory, on
Binance's venue clock. For the BTC 15m window open at that instant, on its Up token:
    t_touch  first top-of-book change that removes the stale level (up-jump: best ask rises; down-jump: best bid falls)
    t_trade  first taker trade on the stale side (up-jump: taker buys Up; down-jump: taker sells Up)
    takers win if t_trade <= t_touch (the level went because it was lifted, or was hit before it moved)
Clocks: Polymarket's ts_exch_ms (book and trades) against Binance's µs, both venue clocks; a constant offset of a
few ms between them is possible and would shift every number here by the same amount.
Money at stake per jump: shares traded on the stale side before t_touch × |move| × 1.45 ¢/bp (S1's pass-through for
small moves), and the realised adverse selection a60 of those same prints (stage 4, maker view).
"""
from __future__ import annotations

import glob
import json
import logging
from pathlib import Path

import numpy as np
import polars as pl

from polymm.takers.build import binance_series

log = logging.getLogger(__name__)

THRESHOLDS = (3.0, 5.0)
REFRACTORY_US = 3_000_000
HORIZON_MS = 10_000
PASS_C_PER_BP = 1.45


def jumps(bn: pl.DataFrame, thr: float) -> pl.DataFrame:
    """Threshold crossings of the 1 s move, first tick only, 3 s refractory."""
    b = bn.rename({"ts_exch_us": "t", "price": "S"}).sort("t")
    prev = b.select((pl.col("t") - 1_000_000).alias("t"), pl.col("S").alias("S_prev")).sort("t")
    # Why asof on the shifted time: S_prev = last price at or before t - 1 s, i.e. the 1 s backward move of every tick
    q = b.select(pl.col("t"), (pl.col("t") - 1_000_000).alias("_k")).sort("_k").join_asof(
        bn.rename({"ts_exch_us": "_k", "price": "S_prev"}).sort("_k"), on="_k", strategy="backward").sort("t")
    b = b.join(q.select("t", "S_prev"), on="t", how="left")
    b = b.with_columns((1e4 * (pl.col("S") / pl.col("S_prev")).log()).alias("mv")).with_columns(
        ((pl.col("mv").abs() >= thr) & (pl.col("mv").abs().shift(1) < thr)).alias("cross"))
    c = b.filter(pl.col("cross")).select("t", "mv", "S")
    t = c["t"].to_numpy()
    keep = np.zeros(len(t), dtype=bool)
    last = -10**18
    for i, ti in enumerate(t):           # Why a loop: refractory depends on the last KEPT event, not a fixed window
        if ti - last > REFRACTORY_US:
            keep[i] = True
            last = ti
    return c.filter(pl.Series(keep)).with_columns((pl.col("t") // 1000).alias("t_ms"), pl.col("mv").sign().cast(pl.Int32).alias("dir"),
                                                 pl.lit(thr).alias("thr"))


def _windows(markouts: Path, d: str) -> pl.DataFrame:
    m = pl.read_parquet(markouts / d / "markouts.parquet", columns=["family", "yes", "condition_id", "t_start_s", "t_end_s"])
    return m.filter(pl.col("family") == "btc_15m").unique(subset=["condition_id"]).select("yes", "condition_id", "t_start_s", "t_end_s")


def race_day(markouts: Path, data: Path, bn_hist: Path, bn_raw: Path, d: str) -> pl.DataFrame:
    bn = binance_series(bn_hist, bn_raw, d)
    day_lo = int(np.datetime64(d).astype("datetime64[us]").astype(np.int64)); day_hi = day_lo + 86_400_000_000
    js = pl.concat([jumps(bn.filter((pl.col("ts_exch_us") >= day_lo) & (pl.col("ts_exch_us") < day_hi)), thr) for thr in THRESHOLDS])
    win = _windows(markouts, d)
    js = (js.with_columns((pl.col("t_ms") // 1000).alias("t_s")).sort("t_s")
          .join_asof(win.sort("t_start_s"), left_on="t_s", right_on="t_start_s", strategy="backward")
          .filter(pl.col("t_s") < pl.col("t_end_s")))
    tob = (pl.scan_parquet(str(data / "events" / "tob" / f"dt={d}" / "**" / "*.parquet"))
           .filter(pl.col("asset_id").is_in(win["yes"].implode())).select("asset_id", "ts_exch_ms", "best_bid", "best_ask").collect()
           .sort("asset_id", "ts_exch_ms"))
    pr = (pl.read_parquet(markouts / d / "markouts.parquet", columns=["family", "condition_id", "t_exch_ms", "taker_dir", "size", "a60_mid", "M60_mid"])
          .filter(pl.col("family") == "btc_15m").sort("condition_id", "t_exch_ms"))
    rows = []
    for j in js.iter_rows(named=True):
        tb = tob.filter(pl.col("asset_id") == j["yes"])
        t, bid, ask = tb["ts_exch_ms"].to_numpy(), tb["best_bid"].to_numpy(), tb["best_ask"].to_numpy()
        i0 = np.searchsorted(t, j["t_ms"], side="right") - 1
        if i0 < 0:
            continue
        bid0, ask0 = bid[i0], ask[i0]
        i1 = np.searchsorted(t, j["t_ms"] + HORIZON_MS, side="right")
        seg_t = t[i0 + 1:i1]
        gone = (ask[i0 + 1:i1] > ask0 + 1e-9) if j["dir"] > 0 else (bid[i0 + 1:i1] < bid0 - 1e-9)
        t_touch = int(seg_t[np.argmax(gone)]) if gone.any() else None
        p = pr.filter((pl.col("condition_id") == j["condition_id"]) & (pl.col("taker_dir") == j["dir"]) &
                      (pl.col("t_exch_ms") > j["t_ms"]) & (pl.col("t_exch_ms") <= j["t_ms"] + HORIZON_MS))
        t_trade = int(p["t_exch_ms"][0]) if p.height else None
        before = p.filter(pl.col("t_exch_ms") <= (t_touch if t_touch is not None else j["t_ms"] + HORIZON_MS))
        rows.append({"date": d, "thr": j["thr"], "t_ms": j["t_ms"], "mv_bps": j["mv"], "dir": j["dir"], "condition_id": j["condition_id"],
                     "sec_in_window": j["t_s"] - j["t_start_s"], "bid0": bid0, "ask0": ask0, "spread0_c": round(100 * (ask0 - bid0), 1),
                     "dt_touch_ms": None if t_touch is None else t_touch - j["t_ms"], "dt_trade_ms": None if t_trade is None else t_trade - j["t_ms"],
                     "takers_win": (t_trade is not None) and (t_touch is None or t_trade <= t_touch),
                     "shares_before_touch": float(before["size"].sum()), "stake_usd": float(before["size"].sum()) * abs(j["mv"]) * PASS_C_PER_BP / 100,
                     "a60_usd_before_touch": float((before["size"] * before["a60_mid"]).sum() / 100),
                     "M60_usd_before_touch": float((before["size"] * before["M60_mid"]).sum() / 100),
                     "trades_2s": int(p.filter(pl.col("t_exch_ms") <= j["t_ms"] + 2000).height)})
    return pl.DataFrame(rows)


def summarise(j: pl.DataFrame) -> dict[str, pl.DataFrame]:
    q = lambda c, p: pl.col(c).quantile(p).alias(f"{c}_p{int(100*p)}")
    def agg(g):
        return g.agg(pl.len().alias("jumps"), pl.col("takers_win").mean().alias("takers_win"), (pl.col("dt_trade_ms").is_not_null()).mean().alias("hit_within_10s"),
                     (pl.col("trades_2s") > 0).mean().alias("hit_within_2s"), pl.col("dt_touch_ms").is_null().mean().alias("touch_never_moved"),
                     q("dt_touch_ms", .25), q("dt_touch_ms", .5), q("dt_touch_ms", .75), q("dt_trade_ms", .25), q("dt_trade_ms", .5), q("dt_trade_ms", .75),
                     pl.col("shares_before_touch").mean().alias("shares_before_touch_mean"), pl.col("stake_usd").sum().alias("stake_usd"),
                     pl.col("a60_usd_before_touch").sum().alias("a60_usd_before_touch"), pl.col("M60_usd_before_touch").sum().alias("maker_M60_usd_before_touch"))
    jj = j.with_columns(pl.when(pl.col("mv_bps").abs() < 5).then(pl.lit("3-5")).when(pl.col("mv_bps").abs() < 10).then(pl.lit("5-10")).otherwise(pl.lit("10+")).alias("size_bps"),
                        pl.when(pl.col("sec_in_window") >= 780).then(pl.lit("last 2 min")).when(pl.col("sec_in_window") < 60).then(pl.lit("first min")).otherwise(pl.lit("middle")).alias("phase"))
    j3 = jj.filter(pl.col("thr") == 3.0)
    return {"race_by_day": agg(j3.group_by("date")).sort("date"), "race_by_size": agg(j3.group_by("size_bps")).sort("size_bps"),
            "race_by_phase": agg(j3.group_by("phase")).sort("phase"), "race_by_thr": agg(jj.group_by("thr")).sort("thr"),
            "race_by_spread": agg(j3.with_columns(pl.when(pl.col("spread0_c") <= 1.05).then(pl.lit("1 tick")).otherwise(pl.lit("wider")).alias("spread")).group_by("spread")).sort("spread")}


def run(markouts: Path, data: Path, bn_hist: Path, bn_raw: Path, out: Path) -> dict:
    days = sorted(p.name for p in markouts.glob("2026-*") if (p / "markouts.parquet").exists())
    parts = []
    for d in days:
        jd = race_day(markouts, data, bn_hist, bn_raw, d)
        parts.append(jd)
        log.info("%s: %d jumps", d, jd.height)
    j = pl.concat(parts)
    j.write_parquet(out / "jumps.parquet")
    (out / "tables").mkdir(exist_ok=True)
    tabs = summarise(j)
    for k, t in tabs.items():
        t.write_csv(out / "tables" / f"{k}.csv")
    j3 = j.filter(pl.col("thr") == 3.0)
    res = {"days": len(days), "jumps_3bp": j3.height, "jumps_5bp": j.filter(pl.col("thr") == 5.0).height,
           "takers_win_3bp": round(float(j3["takers_win"].mean()), 3), "touch_p50_ms": float(j3["dt_touch_ms"].median()),
           "trade_p50_ms": float(j3["dt_trade_ms"].median()), "stake_usd_3bp": round(float(j3["stake_usd"].sum()), 0),
           "a60_usd_before_touch_3bp": round(float(j3["a60_usd_before_touch"].sum()), 0)}
    (out / "race_checks.json").write_text(json.dumps(res, indent=1))
    return res
