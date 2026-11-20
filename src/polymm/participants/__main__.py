"""`python -m polymm.participants download | build | report`

    download  every BTC 15m market in the stage 4 markout tables -> data/backfill/wallet_trades/
    build     maker fills with wallets and markouts               -> reports/participants/maker_fills.parquet
    report    per-wallet league table, quantiles, checks         -> reports/participants/{wallets.parquet,summary.md,checks.json}

Why its own entry point and not `polymm` in cli.py: cli.py is being edited by other chats; a
module entry point keeps this study out of their files until it is worth wiring in.
"""
from __future__ import annotations

import argparse
import asyncio
import glob
import json
import logging
from pathlib import Path

import polars as pl

DATA = Path("data_vps")
TRADES = DATA / "backfill" / "wallet_trades"
MARKOUTS = Path("reports/markouts")
OUT = Path("reports/participants")


def _markets() -> list[str]:
    fs = sorted(glob.glob(str(MARKOUTS / "2026-*" / "markouts.parquet")))
    m = pl.concat([pl.read_parquet(f, columns=["family", "condition_id"]) for f in fs]).filter(pl.col("family") == "btc_15m")
    return m["condition_id"].unique().sort().to_list()


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m polymm.participants")
    ap.add_argument("step", choices=["download", "build", "report"])
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    OUT.mkdir(parents=True, exist_ok=True)
    if a.step == "download":
        from .download import download
        stats = asyncio.run(download(_markets(), TRADES))
        print(json.dumps(stats, indent=1))
    elif a.step == "build":
        from .makers import build
        build(MARKOUTS, DATA, TRADES, OUT)
    else:
        from .report import report
        report(OUT)


if __name__ == "__main__":
    main()
