"""One row per (print, maker wallet) on BTC 15m with the maker's own side, price, markouts and the Binance path around the fill.

    stage 4 markouts (one row per print, pre-trade book, mids later)      ─┐
    our WS trade tape (print -> transaction hash)                          ├─► reports/competitors/maker_fills.parquet
    Data API rows: all rows minus the taker row = the makers of the match  │
    Binance spot trades, venue clock (price at t ± Δ)                      ─┘

Why rebuild rather than read reports/participants/maker_fills.parquet: that table stops at 11-14 and belongs to another
chat's pipeline; the join is the same (D-045) and takes a minute.

Sign convention (maker view, D-024):
    s = +1 maker BOUGHT YES, -1 maker SOLD YES;  P = the maker's price in YES terms
    h   = 100 s (mid - P)        spread earned at the fill
    M_τ = 100 s (m_τ - P)        markout τ s later (terms 1 + 2);  a_τ = h - M_τ  adverse selection
    r_pre_Δ = -s · 1e4 · ln(S_t / S_{t-Δ})   bps BTC moved AGAINST the maker's fill in the Δ ms before it
    (+ = the maker was picked off after a move it had not repriced for); r_post_Δ likewise after the fill
    level: "touch" = filled at the pre-trade touch, "behind" = the taker swept past the touch to reach it,
           "improving" = inside the pre-trade spread (a quote that improved the touch)
"""
from __future__ import annotations

import glob
import json
import logging
from pathlib import Path

import polars as pl

from polymm.takers.build import PRE_MS, add_binance, binance_series

log = logging.getLogger(__name__)

FAMILY = "btc_15m"
TAUS = (1, 2, 5, 10, 30, 60)
LAT_MS = 150
STATES = [(d, x) for d in (1000, 2000, 5000) for x in (1, 3)]
MK_COLS = ["date", "condition_id", "yes", "t_recv", "t_exch_ms", "t_pre", "side_raw", "price_raw", "size", "taker_dir", "s", "P", "bid", "ask",
           "bid_sz", "ask_sz", "mid", "spread_c", "level_c", "q_touch", "size_vs_touch", "order_key", "order_levels", "order_size", "tte_s",
           "minute", "hour", "clean", "outcome", "fee_rate", "fee_rebate_rate", *[f"m{k}_mid" for k in TAUS], "t_start_s", "t_end_s"]


def load_prints(markouts: Path) -> pl.DataFrame:
    fs = sorted(glob.glob(str(markouts / "2026-*" / "markouts.parquet")))
    return pl.concat([pl.read_parquet(f, columns=["family", *MK_COLS]) for f in fs]).filter(pl.col("family") == FAMILY).drop("family")


def attach_tx(prints: pl.DataFrame, data: Path) -> pl.DataFrame:
    """Print -> transaction hash through our WS tape (D-045's key: the stage 4 row IS a tape row)."""
    out = []
    for d in prints["date"].unique().sort().to_list():
        p = prints.filter(pl.col("date") == d)
        ws = (pl.scan_parquet(str(data / "events" / "trades" / f"dt={d}" / "**" / "*.parquet"))
              .filter(pl.col("condition_id").is_in(p["condition_id"].unique().implode()))
              .select(pl.col("ts_recv_ns").alias("t_recv"), "condition_id", pl.col("price").alias("price_raw"), "size",
                      pl.col("side").alias("side_raw"), "tx_hash").collect())
        key = ["t_recv", "condition_id", "price_raw", "size", "side_raw"]
        out.append(p.join(ws.filter(pl.len().over(key) == 1), on=key, how="left"))
    return pl.concat(out)


def maker_rows(trades: Path) -> pl.DataFrame:
    """Maker rows = all rows minus the taker row of each transaction, count-based (D-045: an anti-join would delete a
    wallet that is taker and maker in the same transaction twice)."""
    rd = lambda m: pl.scan_parquet(str(trades / f"mode={m}" / "*.parquet")).select(
        "transaction_hash", "proxy_wallet", "token_id", "side", "price", "size").collect()
    key = ["transaction_hash", "proxy_wallet", "token_id", "side", "price", "size"]
    a = rd("all").group_by(key).agg(pl.len().alias("n_all"))
    t = rd("taker").group_by(key).agg(pl.len().alias("n_taker"))
    m = (a.join(t, on=key, how="left").with_columns(pl.col("n_taker").fill_null(0)).with_columns((pl.col("n_all") - pl.col("n_taker")).alias("n"))
         .filter(pl.col("n") > 0))
    return m.select(pl.col("transaction_hash").alias("tx_hash"), pl.col("proxy_wallet").alias("wallet"), pl.col("token_id").alias("mk_token"),
                    pl.col("side").alias("mk_side"), pl.col("price").alias("mk_price"), (pl.col("size") * pl.col("n")).alias("mk_size"))


def maker_fills(prints: pl.DataFrame, makers: pl.DataFrame) -> pl.DataFrame:
    p = prints.filter(pl.col("tx_hash").is_not_null()).rename({"size": "print_size", "s": "print_s", "P": "print_P"})
    f = p.join(makers, on="tx_hash", how="inner")
    buys_yes = ((pl.col("mk_token") == pl.col("yes")) & (pl.col("mk_side") == "BUY")) | ((pl.col("mk_token") != pl.col("yes")) & (pl.col("mk_side") == "SELL"))
    f = f.with_columns(pl.when(buys_yes).then(1).otherwise(-1).alias("s"),
                       pl.when(pl.col("mk_token") == pl.col("yes")).then(pl.col("mk_price")).otherwise(1 - pl.col("mk_price")).alias("P"),
                       pl.col("mk_size").alias("size"))
    eps = 1e-4
    f = f.with_columns(
        (100 * pl.col("s") * (pl.col("mid") - pl.col("P"))).alias("h"),
        *[(100 * pl.col("s") * (pl.col(f"m{k}_mid") - pl.col("P"))).alias(f"M{k}") for k in TAUS],
        pl.when(pl.col("outcome").is_not_null()).then(100 * pl.col("s") * (pl.col("outcome").cast(pl.Float64) - pl.col("P"))).alias("M_res"),
        (100 * pl.col("fee_rebate_rate") * pl.col("fee_rate") * pl.col("P") * (1 - pl.col("P"))).alias("reb"),
        # the maker's own level vs the pre-trade touch: 0 at the touch, > 0 the taker swept past the touch, < 0 price-improving
        (100 * pl.when(pl.col("s") == -1).then(pl.col("P") - pl.col("ask")).otherwise(pl.col("bid") - pl.col("P"))).round(1).alias("level_c"),
        (pl.col("s") == pl.col("print_s")).alias("side_agrees"),
        (-pl.col("s")).alias("taker_dir"),   # Why: add_binance signs the BTC move by `taker_dir`; -s makes + = against the maker
    ).with_columns(*[(pl.col("h") - pl.col(f"M{k}")).alias(f"a{k}") for k in TAUS],
                   pl.when(pl.col("level_c").abs() < 0.05).then(pl.lit("touch")).when(pl.col("level_c") > 0).then(pl.lit("behind"))
                     .otherwise(pl.lit("improving")).alias("level"),
                   pl.when(pl.col("s") == -1).then(pl.col("P") >= pl.col("ask") - eps).otherwise(pl.col("P") <= pl.col("bid") + eps).alias("sign_ok"))
    return f


def add_states(f: pl.DataFrame) -> pl.DataFrame:
    """in_{Δ}_{x}: BTC moved ≥ x bps against the maker over (t-Δ, t-LAT]: the state a Binance-aware maker cancels in."""
    return f.with_columns(*[((pl.col(f"r_pre_{d}") - pl.col(f"r_pre_{LAT_MS}")) >= x).alias(f"in_{d}_{x}") for d, x in STATES])


def build(markouts: Path, data: Path, trades: Path, bn_hist: Path, bn_raw: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    prints = attach_tx(load_prints(markouts), data)
    makers = maker_rows(trades)
    parts = []
    for d in prints["date"].unique().sort().to_list():
        fd = maker_fills(prints.filter(pl.col("date") == d), makers)
        fd = add_states(add_binance(fd, binance_series(bn_hist, bn_raw, d)))
        parts.append(fd)
        log.info("%s: %d maker fills", d, fd.height)
    f = pl.concat(parts).drop("taker_dir")
    f.write_parquet(out / "maker_fills.parquet", compression="zstd")
    sz = (f.group_by("tx_hash").agg(pl.col("size").sum(), pl.col("print_size").first()))
    checks = {"prints": prints.height, "prints_with_tx": int(prints["tx_hash"].is_not_null().sum()),
              "prints_with_makers": f["tx_hash"].n_unique(), "maker_fills": f.height, "maker_wallets": f["wallet"].n_unique(),
              "dates": [f["date"].min(), f["date"].max()], "days": f["date"].n_unique(),
              "maker_size_eq_print": round(float(((sz["size"] - sz["print_size"]).abs() <= 0.011).mean()), 4),
              "side_agrees": round(float(f["side_agrees"].mean()), 4), "sign_ok": round(float(f["sign_ok"].mean()), 4),
              "level_shares": {k: round(v, 4) for k, v in f.group_by("level").agg(pl.col("size").sum() / f["size"].sum()).iter_rows()},
              "mean_h_c": round(float((f["h"] * f["size"]).sum() / f["size"].sum()), 4),
              "mean_a60_c": round(float((f["a60"] * f["size"]).sum() / f["size"].sum()), 4),
              "mean_M60_c": round(float((f["M60"] * f["size"]).sum() / f["size"].sum()), 4),
              "mean_r_pre_1000_against_bps": round(float(f["r_pre_1000"].mean()), 3)}
    (out / "build_checks.json").write_text(json.dumps(checks, indent=1))
    log.info("build: %s", checks)
    return checks
