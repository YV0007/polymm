"""`python -m polymm.screen universe | pull | measure | report`

    universe  Gamma open markets by 24 h volume, families        -> reports/screen/universe.parquet
    pull      per sampled market: book, prices, taker trades, OI  -> reports/screen/markets/<cond>/, sample.parquet, oi.json
    measure   per-market and per-family measures and score       -> reports/screen/{markets.parquet,families.parquet}
    report    summary.md, figures, note tables                    -> research/screen/

Why a module entry point: cli.py is being edited by other chats.
"""
from __future__ import annotations

import argparse
import asyncio
import glob
import json
import logging
from pathlib import Path

import polars as pl

OUT = Path("reports/screen")
FIG = Path("research/screen")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m polymm.screen")
    ap.add_argument("step", choices=["universe", "pull", "measure", "report"])
    ap.add_argument("--target", type=int, default=360)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    OUT.mkdir(parents=True, exist_ok=True)
    if a.step == "universe":
        from .universe import fetch_universe
        snaps = sorted(glob.glob("data_vps/reference/rewards/dt=*/markets.parquet"))
        u = fetch_universe(OUT, Path(snaps[-1]) if snaps else None)
        print(u.group_by("family").agg(pl.len().alias("markets"), pl.col("volume24h").sum().round(0)).sort("volume24h", descending=True))
    elif a.step == "pull":
        from .pull import pull, sample
        u = pl.read_parquet(OUT / "universe.parquet")
        s = sample(u, target=a.target)
        s.write_parquet(OUT / "sample.parquet")
        print(s.group_by("family").len().sort("len", descending=True))
        print(json.dumps(asyncio.run(pull(s, OUT)), indent=1))
    elif a.step == "measure":
        from .measure import run
        print(json.dumps(run(OUT), indent=1, default=str))
    else:
        from .report import report
        report(OUT, FIG)


if __name__ == "__main__":
    main()
