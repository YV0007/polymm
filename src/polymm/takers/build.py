"""One row per BTC 15m taker fill, with the taker's wallet and the Binance price path around it.

    stage 4 markouts (one row per print, maker view, pre-trade book, mids later)  ─┐
    our WS trade tape (print -> transaction hash)                                  ├─► reports/takers/fills.parquet
    Data API taker rows (hash -> wallet, side, token)                              │
    Binance spot trades, venue clock (price at t ± Δ)                              ─┘

Why build on the stage 4 table and not from raw: its pre-trade book, YES-equivalent sign and the
mids 1 … 60 s later are audited (D-024, D-045); this study only adds WHO took and WHAT BTC DID.

Clocks (D-046): the fill time is Polymarket's own match time `t_exch_ms` (our receive stamp is
11 ms later at the median, so this is a real venue clock), and Binance is read on ITS venue
clock (`ts_exch_us` of the trade files). Two venue clocks, no delivery delay of ours in between.
Both are NTP-synced exchange clocks; an offset of a few ms between them is possible and is
stated with every reaction-time number.

Sign convention (taker view):
    d = taker_dir = +1 taker BOUGHT YES ("Up"), -1 taker SOLD YES (sold Up or bought Down)
    r_pre_Δ  = d · 1e4 · ln(S_t / S_{t-Δ})      bps of BTC already moved in the taker's direction
    r_post_Δ = d · 1e4 · ln(S_{t+Δ} / S_t)      bps BTC moves in the taker's direction afterwards
    tM_τ     = -M_τ_mid                          taker markout, ¢ per share, mid τ s later vs price paid
A stale-quote sniper has r_pre large and r_post ≈ 0; an anticipator has r_post > 0; noise has neither.
"""
from __future__ import annotations

import glob
import io
import json
import logging
import zipfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

log = logging.getLogger(__name__)

FAMILY = "btc_15m"
# Why this grid: fine below 1 s to see the reaction time of fast takers (S1 found Polymarket's own
# dead time at 150–220 ms), then coarser out to 60 s to catch trend followers and the plateau.
PRE_MS = (50, 100, 150, 200, 250, 300, 400, 500, 750, 1000, 1500, 2000, 3000, 5000, 10000, 15000, 30000, 60000)
POST_MS = (100, 250, 500, 1000, 2000, 5000, 15000, 60000)
TAUS = (1, 2, 5, 10, 30, 60)
MK_COLS = ["date", "condition_id", "yes", "t_recv", "t_exch_ms", "t_pre", "side_raw", "price_raw", "size", "taker_dir", "s", "P",
           "bid", "ask", "bid_sz", "ask_sz", "mid", "micro", "fair0", "book0", "S0", "sigma_s", "btc5_adv", "order_key", "order_msgs",
           "order_size", "order_levels", "flow5_adv", "size_vs_touch", "q_touch", "spread_c", "tte_s", "minute", "hour", "clean",
           "outcome", "h_mid", *[f"M{k}_mid" for k in TAUS], "h_fair", *[f"M{k}_fair" for k in (1, 5, 60)], "fee_c", "rebate_c"]
BN_COLS = ["trade_id", "price", "qty", "quote_qty", "ts_exch_us", "buyer_is_maker", "best_match"]


def load_prints(markouts: Path) -> pl.DataFrame:
    fs = sorted(glob.glob(str(markouts / "2026-*" / "markouts.parquet")))
    return pl.concat([pl.read_parquet(f, columns=["family", *MK_COLS]) for f in fs]).filter(pl.col("family") == FAMILY).drop("family")


def attach_tx(prints: pl.DataFrame, data: Path) -> pl.DataFrame:
    """Print -> transaction hash through our WS tape (same key as D-045: the stage 4 row IS a tape row)."""
    out = []
    for d in prints["date"].unique().sort().to_list():
        p = prints.filter(pl.col("date") == d)
        conds = p["condition_id"].unique().implode()
        ws = (pl.scan_parquet(str(data / "events" / "trades" / f"dt={d}" / "**" / "*.parquet"))
              .filter(pl.col("condition_id").is_in(conds))
              .select(pl.col("ts_recv_ns").alias("t_recv"), "condition_id", pl.col("price").alias("price_raw"), "size",
                      pl.col("side").alias("side_raw"), "tx_hash").collect())
        key = ["t_recv", "condition_id", "price_raw", "size", "side_raw"]
        ws = ws.filter(pl.len().over(key) == 1)
        out.append(p.join(ws, on=key, how="left"))
    return pl.concat(out)


def load_takers(trades: Path) -> pl.DataFrame:
    t = pl.scan_parquet(str(trades / "mode=taker" / "*.parquet")).select(
        pl.col("transaction_hash").alias("tx_hash"), pl.col("proxy_wallet").alias("wallet"), pl.col("size").alias("api_size"),
        pl.col("side").alias("api_side"), pl.col("outcome").alias("api_outcome"), pl.col("token_id").alias("api_token"),
        pl.col("timestamp").alias("api_ts")).collect()
    # Why unique on hash: the API gives exactly one taker row per transaction (checked: 0 duplicates),
    # but a repeated download page could duplicate a row; keep one
    return t.unique(subset=["tx_hash"])


def binance_day(bn_hist: Path, bn_raw: Path, d: str) -> pl.DataFrame | None:
    """Binance spot BTCUSDT trades of one day on the venue clock: (ts_us, price), last price per µs."""
    pq = bn_hist / "symbol=BTCUSDT" / f"{d}.parquet"
    if pq.exists():
        df = pl.read_parquet(pq, columns=["ts_exch_us", "price"])
    else:
        z = bn_raw / f"BTCUSDT-trades-{d}.zip"
        if not z.exists():
            return None
        # Why read the zip directly: the parsed copy (`spot_trades_hist`) stops at 11-13 and belongs to
        # another pipeline; the official daily file is the same data with a µs venue stamp
        with zipfile.ZipFile(z) as zf:
            name = zf.namelist()[0]
            with zf.open(name) as fh:
                df = pl.read_csv(io.BytesIO(fh.read()), has_header=False, new_columns=BN_COLS,
                                 schema_overrides={"trade_id": pl.Int64, "price": pl.Float64, "ts_exch_us": pl.Int64}
                                 ).select("ts_exch_us", "price")
    return df.group_by("ts_exch_us").agg(pl.col("price").last()).sort("ts_exch_us")


def binance_series(bn_hist: Path, bn_raw: Path, d: str) -> pl.DataFrame:
    """The day plus the edges of its neighbours, so fills near midnight still see ± 60 s."""
    day = date.fromisoformat(d)
    parts = []
    for off in (-1, 0, 1):
        s = binance_day(bn_hist, bn_raw, (day + timedelta(days=off)).isoformat())
        if s is None:
            continue
        if off == -1:
            lo = int((np.datetime64(day) - np.timedelta64(2, "m")).astype("datetime64[us]").astype(np.int64))
            s = s.filter(pl.col("ts_exch_us") >= lo)
        if off == 1:
            hi = int((np.datetime64(day + timedelta(days=1)) + np.timedelta64(2, "m")).astype("datetime64[us]").astype(np.int64))
            s = s.filter(pl.col("ts_exch_us") <= hi)
        parts.append(s)
    return pl.concat(parts).sort("ts_exch_us")


def add_binance(f: pl.DataFrame, bn: pl.DataFrame) -> pl.DataFrame:
    """S at t and at every t ± Δ by as-of join (last Binance trade at or before the instant)."""
    f = f.with_row_index("_i").with_columns((pl.col("t_exch_ms") * 1000).alias("_t_us"))
    bn = bn.rename({"ts_exch_us": "_k", "price": "_S"})

    def at(off_ms: int, name: str) -> pl.DataFrame:
        q = f.select("_i", (pl.col("_t_us") + off_ms * 1000).alias("_k")).sort("_k")
        return q.join_asof(bn, on="_k", strategy="backward").select("_i", pl.col("_S").alias(name))

    out = f
    for off, name in [(0, "S_t"), *[(-m, f"S_m{m}") for m in PRE_MS], *[(m, f"S_p{m}") for m in POST_MS]]:
        out = out.join(at(off, name), on="_i", how="left")
    d = pl.col("taker_dir")
    out = out.with_columns(
        *[(d * 1e4 * (pl.col("S_t") / pl.col(f"S_m{m}")).log()).alias(f"r_pre_{m}") for m in PRE_MS],
        *[(d * 1e4 * (pl.col(f"S_p{m}") / pl.col("S_t")).log()).alias(f"r_post_{m}") for m in POST_MS],
    ).drop([f"S_m{m}" for m in PRE_MS] + [f"S_p{m}" for m in POST_MS] + ["_i", "_t_us"])
    return out


def taker_view(f: pl.DataFrame) -> pl.DataFrame:
    """Taker markouts in ¢ per share and the ex-ante gap of the hit quote to the 1 s fair value."""
    d = pl.col("taker_dir")
    return f.with_columns(
        *[(-pl.col(f"M{k}_mid")).alias(f"tM{k}") for k in TAUS],
        *[(-pl.col(f"M{k}_fair")).alias(f"tM{k}_fair") for k in (1, 5, 60)],
        (-pl.col("h_mid")).alias("t_h"),                       # minus the half-spread paid vs the pre-trade mid
        (d * 100 * (pl.col("fair0") - pl.col("P"))).alias("gap0_c"),  # 1 s fair value minus price paid, taker's favour
        (d * 100 * (pl.col("mid") - pl.col("P"))).alias("edge_mid_c"),
        pl.when(pl.col("outcome").is_not_null()).then(d * 100 * (pl.col("outcome").cast(pl.Float64) - pl.col("P"))).alias("tM_res"),
        (pl.col("size") * pl.col("P")).alias("usd"),
    )


def build(markouts: Path, data: Path, trades: Path, bn_hist: Path, bn_raw: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    prints = attach_tx(load_prints(markouts), data)
    takers = load_takers(trades)
    f = prints.join(takers, on="tx_hash", how="left")
    # direction check: the API row says which token and side the taker traded; it must agree with stage 4's d
    api_buys_yes = ((pl.col("api_token") == pl.col("yes")) & (pl.col("api_side") == "BUY")) | \
                   ((pl.col("api_token") != pl.col("yes")) & (pl.col("api_side") == "SELL"))
    f = f.with_columns(pl.when(pl.col("api_side").is_null()).then(None).otherwise(
        pl.when(api_buys_yes).then(1).otherwise(-1) == pl.col("taker_dir")).alias("dir_agrees"))
    parts = []
    for d in f["date"].unique().sort().to_list():
        bn = binance_series(bn_hist, bn_raw, d)
        fd = add_binance(f.filter(pl.col("date") == d), bn)
        parts.append(fd)
        log.info("%s: %d fills, %d Binance ticks", d, fd.height, bn.height)
    f = taker_view(pl.concat(parts))
    f.write_parquet(out / "fills.parquet", compression="zstd")
    with_w = f.filter(pl.col("wallet").is_not_null())
    checks = {
        "prints": f.height, "prints_with_tx": int(f["tx_hash"].is_not_null().sum()),
        "prints_with_wallet": with_w.height, "wallets": with_w["wallet"].n_unique(),
        "days": f["date"].n_unique(), "dates": [f["date"].min(), f["date"].max()],
        "dir_agrees": round(float(with_w["dir_agrees"].mean()), 5),
        "api_size_eq_print_size": round(float(((with_w["api_size"] - with_w["size"]).abs() <= 0.011).mean()), 4),
        "yes_is_up": round(float((with_w.filter(pl.col("api_token") == pl.col("yes"))["api_outcome"] == "Up").mean()), 4),
        "binance_missing_S_t": round(float(f["S_t"].is_null().mean()), 5),
        # sanity on the sign convention: takers who buy Up after BTC rose should show r_pre_1000 > 0 on average
        "mean_r_pre_1000_bps": round(float(f["r_pre_1000"].mean()), 3),
        "mean_r_post_1000_bps": round(float(f["r_post_1000"].mean()), 3),
        "mean_tM1_c": round(float((f["tM1"] * f["size"]).sum() / f["size"].sum()), 4),
        "mean_tM60_c": round(float((f["tM60"] * f["size"]).sum() / f["size"].sum()), 4),
    }
    (out / "build_checks.json").write_text(json.dumps(checks, indent=1))
    log.info("build: %s", checks)
    return checks
