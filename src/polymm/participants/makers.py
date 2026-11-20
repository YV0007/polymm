"""Maker fills with wallets: every BTC 15m match, split into the wallets that provided liquidity,
each priced with the stage 4 book (mid before the fill and 1 / 5 / 60 s later).

    stage 4 markouts (one row per WS print: P, s, mid, m_tau, clean)  ─┐
    our WS trade tape (print -> transaction hash)                      ├─► one row per (match, maker wallet)
    Data API rows: all rows and taker rows per transaction             ─┘

Why reuse the stage 4 table instead of pricing again: its pre-trade book (the book before the
whole taker order arrived), clean windows and sign checks are already audited (D-024), so
the only new thing here is WHO the maker was. Every number below can be reproduced by summing
this table back to the stage 4 one (check 1 in the report).

Sign convention, the same as stage 4 (markouts/fills.py), applied to EACH maker's own row:
    s = +1  maker BOUGHT YES   (bought the YES token, or sold the NO token)
    s = -1  maker SOLD YES     (sold the YES token, or bought the NO token)
    P = the maker's price in YES terms = price on YES, 1 - price on NO
Why per maker and not the print's s, P: in a mint match the taker buys Up at 0.51 and the maker
buys DOWN at 0.49; in YES terms that maker SOLD YES at 0.51. The maker's own row says that directly.

Per fill, in cents per share:
    h      = 100 s (mid - P)              spread earned at the fill        (term 1)
    M_tau  = 100 s (m_tau - P)            markout after tau seconds        (terms 1 + 2)
    a_tau  = h - M_tau                    adverse selection                (term 2)
    M_res  = 100 s (V - P)                held to resolution, V in {0, 1}  (shown, never counted: D-039)
    reb    = 100 rebate_rate fee_rate P (1 - P)   estimated maker rebate   (term 4, partly)
"""
from __future__ import annotations

import glob
import json
import logging
from pathlib import Path

import polars as pl

log = logging.getLogger(__name__)

TAUS = (1, 5, 60)
FAMILY = "btc_15m"
MK_COLS = ["date", "family", "condition_id", "yes", "oi", "t_recv", "side_raw", "price_raw", "size", "s", "P", "bid", "ask", "mid",
           "spread_c", "minute", "tte_s", "outcome", "fee_rate", "fee_rebate_rate", "h_mid",
           *[f"m{k}_mid" for k in TAUS], *[f"M{k}_mid" for k in TAUS], "M_res"]


def load_prints(markouts: Path) -> pl.DataFrame:
    fs = sorted(glob.glob(str(markouts / "2026-*" / "markouts.parquet")))
    # Why the family filter: the stage 4 tables hold every recorded family (the BTC daily ladder and
    # the Fed December markets until D-041 paused them); this study is BTC 15m only
    return pl.concat([pl.read_parquet(f, columns=MK_COLS) for f in fs]).filter(pl.col("family") == FAMILY).drop("family")


def attach_tx(prints: pl.DataFrame, data: Path) -> pl.DataFrame:
    """Print -> transaction hash, through our own WS trade tape (the stage 4 table has no hash).
    Why this key: the stage 4 row IS a tape row (same receive ns, price, size, side), so the
    exact match is 1:1 except where two prints share all five fields; those are dropped."""
    out = []
    for date in prints["date"].unique().sort().to_list():
        conds = prints.filter(pl.col("date") == date)["condition_id"].unique().implode()
        ws = (pl.scan_parquet(str(data / "events" / "trades" / f"dt={date}" / "**" / "*.parquet"))
              .filter(pl.col("condition_id").is_in(conds))
              .select(pl.col("ts_recv_ns").alias("t_recv"), "condition_id", pl.col("price").alias("price_raw"), "size",
                      pl.col("side").alias("side_raw"), "tx_hash").collect())
        key = ["t_recv", "condition_id", "price_raw", "size", "side_raw"]
        ws = ws.filter(pl.len().over(key) == 1)
        out.append(prints.filter(pl.col("date") == date).join(ws, on=key, how="left"))
    return pl.concat(out)


def load_api(trades: Path) -> tuple[pl.DataFrame, pl.DataFrame]:
    rd = lambda mode: pl.scan_parquet(str(trades / f"mode={mode}" / "*.parquet")).collect()
    return rd("all"), rd("taker")


def split_makers(all_rows: pl.DataFrame, taker_rows: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Maker rows = all rows minus the taker row of each transaction.
    Why count-based and not an anti-join: if a wallet has two identical rows in one transaction
    (one as taker, one as maker), an anti-join would delete both; subtracting counts keeps one."""
    key = ["transaction_hash", "proxy_wallet", "token_id", "side", "price", "size"]
    a = all_rows.group_by(key).agg(pl.len().alias("n_all"))
    t = taker_rows.group_by(key).agg(pl.len().alias("n_taker"))
    m = (a.join(t, on=key, how="left").with_columns(pl.col("n_taker").fill_null(0))
         .with_columns((pl.col("n_all") - pl.col("n_taker")).alias("n")).filter(pl.col("n") > 0))
    makers = m.select(*key, "n").with_columns(pl.col("size") * pl.col("n")).drop("n")
    return makers, taker_rows.select(key)


def maker_fills(prints: pl.DataFrame, makers: pl.DataFrame) -> pl.DataFrame:
    """One row per (print, maker wallet, token, side, price) with its own s, P and markouts."""
    p = prints.filter(pl.col("tx_hash").is_not_null())
    f = p.rename({"size": "print_size", "s": "print_s", "P": "print_P"}).join(
        makers.rename({"transaction_hash": "tx_hash", "proxy_wallet": "wallet", "side": "mk_side", "price": "mk_price"}),
        on="tx_hash", how="inner")
    maker_buys_yes = ((pl.col("token_id") == pl.col("yes")) & (pl.col("mk_side") == "BUY")) | \
                     ((pl.col("token_id") != pl.col("yes")) & (pl.col("mk_side") == "SELL"))
    f = f.with_columns(
        pl.when(maker_buys_yes).then(1).otherwise(-1).alias("s"),
        pl.when(pl.col("token_id") == pl.col("yes")).then(pl.col("mk_price")).otherwise(1 - pl.col("mk_price")).alias("P"),
    )
    # Why 1e-4 and not stage 4's 1e-9: the API's prices carry float noise (0.929999 for 0.93,
    # apparently derived from USD / size); on a 0.001 tick grid 1e-4 can never accept a wrong level
    eps = 1e-4
    f = f.with_columns(
        (100 * pl.col("s") * (pl.col("mid") - pl.col("P"))).alias("h"),
        *[(100 * pl.col("s") * (pl.col(f"m{k}_mid") - pl.col("P"))).alias(f"M{k}") for k in TAUS],
        pl.when(pl.col("outcome").is_not_null()).then(100 * pl.col("s") * (pl.col("outcome").cast(pl.Float64) - pl.col("P"))).alias("M_res"),
        (100 * pl.col("fee_rebate_rate") * pl.col("fee_rate") * pl.col("P") * (1 - pl.col("P"))).alias("reb"),
        # same test as stage 4: a maker sale prints at/above the prior ask, a purchase at/below the bid
        pl.when(pl.col("s") == -1).then(pl.col("P") >= pl.col("ask") - eps).otherwise(pl.col("P") <= pl.col("bid") + eps).alias("sign_ok"),
        (pl.col("s") == pl.col("print_s")).alias("side_agrees"),  # print_s is already the MAKER side (stage 4 convention)
    ).with_columns(*[(pl.col("h") - pl.col(f"M{k}")).alias(f"a{k}") for k in TAUS])
    return f.select("date", "condition_id", "t_recv", "tx_hash", "wallet", "token_id", "mk_side", "mk_price", "size", "s", "P",
                    "mid", "spread_c", "minute", "tte_s", "h", *[f"M{k}" for k in TAUS], *[f"a{k}" for k in TAUS], "M_res", "reb",
                    "sign_ok", "side_agrees", "print_size", "print_s", "print_P", "h_mid", *[f"M{k}_mid" for k in TAUS])


def build(markouts: Path, data: Path, trades: Path, out: Path) -> None:
    prints = attach_tx(load_prints(markouts), data)
    all_rows, taker_rows = load_api(trades)
    makers, takers = split_makers(all_rows, taker_rows)
    f = maker_fills(prints, makers)
    # taker fills too: the same print seen from the taker (markout = -print M), for the toxicity question later
    tk = takers.select(pl.col("transaction_hash").alias("tx_hash"), pl.col("proxy_wallet").alias("wallet"),
                       pl.col("size").alias("taker_size"))
    t = (prints.filter(pl.col("tx_hash").is_not_null()).join(tk, on="tx_hash", how="inner")
         .select("date", "condition_id", "t_recv", "tx_hash", "wallet", "taker_size", pl.col("size").alias("print_size"),
                 pl.col("s").alias("print_s"), *[(-pl.col(f"M{k}_mid")).alias(f"taker_M{k}") for k in TAUS]))
    f.write_parquet(out / "maker_fills.parquet", compression="zstd")
    t.write_parquet(out / "taker_fills.parquet", compression="zstd")
    # coverage: how much of the stage 4 tape and of the API maker volume ends up in the table
    api_tx = set(all_rows["transaction_hash"].unique().to_list())
    p_tx = prints.filter(pl.col("tx_hash").is_not_null())
    cov = {
        "prints": prints.height,
        "prints_with_tx": p_tx.height,
        "prints_tx_in_api": int(p_tx["tx_hash"].is_in(list(api_tx)).sum()),
        "prints_with_maker_rows": f["tx_hash"].n_unique(),
        "api_rows_all": all_rows.height, "api_rows_taker": taker_rows.height, "api_tx": len(api_tx),
        "maker_fills": f.height, "maker_wallets": f["wallet"].n_unique(),
        "maker_size_vs_print_size": round(float(f.group_by("tx_hash").agg(pl.col("size").sum(), pl.col("print_size").first())
                                               .select((pl.col("size") - pl.col("print_size")).abs() <= 0.011).to_series().mean()), 4),
        "side_agrees": round(float(f["side_agrees"].mean()), 4),
        "sign_ok": round(float(f["sign_ok"].mean()), 4),
        "taker_fills": t.height, "taker_wallets": t["wallet"].n_unique(),
    }
    (out / "build_checks.json").write_text(json.dumps(cov, indent=1))
    log.info("build: %s", cov)
