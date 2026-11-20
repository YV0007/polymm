"""`python -m polymm.takers build | wallets | report`

    build    taker fills with wallet + Binance path   -> reports/takers/fills.parquet, build_checks.json
    wallets  per-wallet profile, taxonomy, tests      -> reports/takers/wallets.parquet, tables/*.csv, checks.json
    report   summary.md and figures                   -> reports/takers/summary.md, research/takers/*.png

Why a module entry point: cli.py is being edited by other chats (same reason as polymm.participants).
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
OUT = Path("reports/takers")
FIG = Path("research/takers")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m polymm.takers")
    ap.add_argument("step", choices=["build", "wallets", "report", "trigger"])
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    OUT.mkdir(parents=True, exist_ok=True)
    if a.step == "build":
        from .build import build
        print(json.dumps(build(MARKOUTS, DATA, TRADES, BN_HIST, BN_RAW, OUT), indent=1))
    elif a.step == "wallets":
        from .wallets import run
        print(json.dumps(run(OUT), indent=1, default=str))
    elif a.step == "trigger":
        from .trigger import run as trig
        print(json.dumps(trig(OUT, FIG), indent=1, default=str))
    else:
        from .report import report
        report(OUT, FIG)


if __name__ == "__main__":
    main()
