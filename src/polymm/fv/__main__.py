"""`polymm-fv`: the fair-value harness (D-054).

  polymm-fv build  --days 2026-11-07..2026-11-19 [--feats g]                 per-day statistics into the cache
  polymm-fv judge  --days 2026-11-07..2026-11-19 [--feats g] [--name gap] [--leak]   walk-forward judge + report
  polymm-fv config                                                           print the frozen contract and its hash
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import date, timedelta
from pathlib import Path

from . import config as C


def parse_days(s: str) -> list[str]:
    if ".." in s:
        a, b = s.split("..")
        d0, d1 = date.fromisoformat(a), date.fromisoformat(b)
        return [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    return [x.strip() for x in s.split(",") if x.strip()]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="polymm-fv")
    ap.add_argument("--root", default="data_vps")
    ap.add_argument("--ref", default="reports/fair/reference/markets_ref.parquet")
    ap.add_argument("--cache", default="reports/fv/cache")
    ap.add_argument("--btc-source", default=C.BTC_SOURCE, choices=("perp", "spot"),
                    help="the BTC reference series lnB is built from (D-066); part of the frozen contract, so the hash and the cache keys follow it")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("build", "judge"):
        p = sub.add_parser(name)
        p.add_argument("--days", required=True)
        p.add_argument("--feats", default="g")
        p.add_argument("--name", default=None)
        p.add_argument("--out", default="reports/fv")
        p.add_argument("--leak", action="store_true")
    sub.add_parser("config")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    C.set_btc_source(a.btc_source)  # Why before anything else: config_hash() is read by the cache keys and run.json
    if a.cmd == "config":
        print(json.dumps({k: str(v) for k, v in C.frozen().items()}, indent=1)); print("hash", C.config_hash()); return
    from .judge import DayStore, leakage_tests, run_judge
    feats = a.feats.split(",")
    days = parse_days(a.days)
    store = DayStore(Path(a.root), Path(a.ref), Path(a.cache), feats)
    logging.info("btc source %s, config hash %s", C.BTC_SOURCE, C.config_hash())
    t0 = time.time()
    if a.cmd == "build":
        for d in days:
            s = store.pieces(d)["summary"]
            logging.info("%s rows %d score_ok %.3f fit_ok %.3f jump_rows %d", d, s["rows"], s["score_ok"], s["fit_ok"], s["jump_rows"])
        logging.info("built %d days in %.0f s", len(days), time.time() - t0); return
    from .report import write_report
    name = a.name or "+".join(feats)
    R = run_judge(store, days, feats)
    leak = leakage_tests(store, days, feats) if a.leak else None
    out = write_report(R, Path(a.out) / name, Path("research") / f"fv_{name}.md", Path("research") / "fv", name, leak)
    logging.info("judge done in %.0f s → %s", time.time() - t0, out)


if __name__ == "__main__":
    main()
