"""`python -m polymm.competitors build | makers | race | report`

    build   maker fills with wallet, level, Binance path     -> reports/competitors/maker_fills.parquet
    makers  per-maker profiles, pick-off exposure, tables    -> reports/competitors/{makers.parquet,tables/*.csv,checks.json}
    race    the race after a Binance jump (book level)       -> reports/competitors/{jumps.parquet,tables/race_*.csv}
    report  summary.md + figures                             -> research/competitors/
"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

DATA = Path("data_vps")
TRADES = DATA / "backfill" / "wallet_trades"
BN_HIST = DATA / "backfill" / "spot_trades_hist"
BN_RAW = DATA / "backfill" / "binance_raw"
MARKOUTS = Path("reports/markouts")
OUT = Path("reports/competitors")
FIG = Path("research/competitors")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m polymm.competitors")
    ap.add_argument("step", choices=["build", "makers", "race", "report"])
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    OUT.mkdir(parents=True, exist_ok=True)
    if a.step == "build":
        from .build import build
        print(json.dumps(build(MARKOUTS, DATA, TRADES, BN_HIST, BN_RAW, OUT), indent=1))
    elif a.step == "makers":
        from .makers import run
        print(json.dumps(run(OUT), indent=1, default=str))
    elif a.step == "race":
        from .race import run
        print(json.dumps(run(MARKOUTS, DATA, BN_HIST, BN_RAW, OUT), indent=1, default=str))
    else:
        from .report import report
        report(OUT, FIG)


if __name__ == "__main__":
    main()
