"""`polymm-feeds`: the external-feeds pipeline (D-042).

  polymm-feeds record  [-c config.yaml] [--feeds a,b]        24/7 on the VPS, raw only
  polymm-feeds parse   [--date YYYY-MM-DD|yesterday] [--force] [--feeds a,b]   then the 100 ms grid (D-044)
  polymm-feeds grid    [--date YYYY-MM-DD|yesterday] [--hours 03,04] [--force]
  polymm-feeds s0      --days D1,D2 [--out research/s0] [--example 2026-11-14T14:30:00]   the S0 report tables + PNGs
  polymm-feeds s1      --days D1,D2 [--hy-hours 2026-11-14T02,...] [--out research/s1] [--lags 10]   price discovery (D-048)
  polymm-feeds s2      --days D1,D2 [--out research/s2]   the settlement price: oracles, TWAP rebuild, τ_eff law (D-049)
  polymm-feeds s3      --days D1,D2 [--out research/s3]   the settlement currency: USDT/USD, venue premiums, conversion test (D-050)
  polymm-feeds s4      --days D1,D2,D3 [--out research/s4]   static composite: lags, noise, weights, walk-forward vs Chainlink (D-051)
  polymm-feeds s5      --days D1,D2,D3 [--out research/s5] [--sim-days D2,D3]   nowcast in contract units, κ(h) vs the book, simulator rerun (D-052)
  polymm-feeds upload  [--root data] [--layers ...] [--prune-days N] [--dry]
  polymm-feeds fetch   --prefix feeds/tables/binance_perp_bbo/dt=2026-11-20 [--prefix ...] [--root data] [--workers N]
  polymm-feeds calendar [--from D --to D]
Why its own entry point: `polymm.cli` is the Polymarket recorder's; this pipeline deploys,
restarts and fails on its own.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import date
from pathlib import Path

from ..config import load_config
from .upload import FETCH_WORKERS  # Why here: the --workers help text needs the default when the parser is built


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="polymm-feeds")
    ap.add_argument("-c", "--config", default="config.yaml")
    ap.add_argument("--s3-env", default="~/.config/polymm/s3.env")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--feeds", default=None, help="comma list; default all")
    p = sub.add_parser("parse")
    p.add_argument("--date", default="yesterday")
    p.add_argument("--feeds", default=None)
    p.add_argument("--force", action="store_true")
    g = sub.add_parser("grid")
    g.add_argument("--date", default="yesterday")
    g.add_argument("--hours", default=None, help="comma list of HH; default every parsed hour")
    g.add_argument("--force", action="store_true")
    s0 = sub.add_parser("s0")
    s0.add_argument("--days", required=True)
    s0.add_argument("--out", default="research/s0")
    s0.add_argument("--example", default=None)
    s1 = sub.add_parser("s1")
    s1.add_argument("--days", required=True)
    s1.add_argument("--hy-hours", default=None, help="comma list of YYYY-MM-DDTHH for the tick-level Hayashi–Yoshida; default the eight of D-048")
    s1.add_argument("--out", default="research/s1")
    s1.add_argument("--lags", type=int, default=10)
    s2 = sub.add_parser("s2")
    s2.add_argument("--days", required=True)
    s2.add_argument("--out", default="research/s2")
    s3 = sub.add_parser("s3")
    s3.add_argument("--days", required=True)
    s3.add_argument("--out", default="research/s3")
    s4 = sub.add_parser("s4")
    s4.add_argument("--days", required=True, help="the first day only trains; each later day is scored with parameters from the days before it")
    s4.add_argument("--out", default="research/s4")
    s5 = sub.add_parser("s5")
    s5.add_argument("--days", required=True, help="the first day only trains λ and κ; each later day is scored with parameters from the days before it")
    s5.add_argument("--out", default="research/s5")
    s5.add_argument("--streams", default="reports/s5", help="per-day nowcast series for the simulator rerun (step 4), never in git")
    s5.add_argument("--sim-days", default=None, help="comma list: rerun rung 3 in the simulator on these days with the nowcast as the fair value")
    u = sub.add_parser("upload")
    u.add_argument("--root", default=None, help="data root; default the config's data dir")
    u.add_argument("--layers", default=None, help="comma list; default raw,events,spot,reference,backfill,feeds")
    u.add_argument("--prune-days", type=int, default=None, help="delete uploaded partitions older than N days (of --prune-layers)")
    u.add_argument("--prune-layers", default="feeds", help="comma list of layers --prune-days applies to; default feeds")
    u.add_argument("--dry", action="store_true")
    f = sub.add_parser("fetch", help="download every object under the prefixes that is missing locally or differs in size")
    f.add_argument("--prefix", action="append", required=True)
    f.add_argument("--root", default=None)
    f.add_argument("--workers", type=int, default=None, help=f"downloads in flight (default {FETCH_WORKERS}); the fetch is bound by round trips, not bytes")
    f.add_argument("--dry", action="store_true")
    pu = sub.add_parser("push", help="upload every file under root/<prefix> the bucket lacks (by size)")
    pu.add_argument("--prefix", action="append", required=True)
    pu.add_argument("--root", default=None)
    pu.add_argument("--exclude", action="append", default=[], help="skip paths containing this fragment")
    pu.add_argument("--dry", action="store_true")
    ev = sub.add_parser("evict", help="delete local files the bucket holds at the same size")
    ev.add_argument("--prefix", action="append", required=True)
    ev.add_argument("--root", default=None)
    ev.add_argument("--include", action="append", default=[], help="only paths containing this fragment")
    ev.add_argument("--dry", action="store_true")
    c = sub.add_parser("calendar")
    c.add_argument("--from", dest="start", default=None)
    c.add_argument("--to", dest="end", default=None)
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per REST poll otherwise
    data = cfg.data_dir

    if a.cmd == "record":
        from .recorder import FeedRecorder

        feeds = a.feeds.split(",") if a.feeds else None
        logging.getLogger().addHandler(logging.FileHandler(cfg.log_dir / "feeds.log"))
        asyncio.run(FeedRecorder(data, feeds).run())
    elif a.cmd == "parse":
        from .parse import parse_day, yesterday

        day = yesterday() if a.date == "yesterday" else a.date
        chk = parse_day(data / "feeds", day, a.feeds.split(",") if a.feeds else None, a.force)
        print((data / "feeds" / "checks" / f"dt={day}" / "checks.md").read_text())
        print(f"{chk['seconds']} s")
        from .grid import build_day

        # Why after the parse, in the same run: the grid reads the hour tables just written;
        # a grid failure must not mark the parse failed (the tables are the valuable part)
        try:
            print(build_day(data, day))
        except Exception:
            logging.getLogger(__name__).exception("grid %s failed", day)
    elif a.cmd == "grid":
        from .grid import build_day
        from .parse import yesterday

        day = yesterday() if a.date == "yesterday" else a.date
        print(build_day(data, day, a.hours.split(",") if a.hours else None, a.force))
    elif a.cmd == "s0":
        from .s0_report import run

        print(run(data, a.days.split(","), Path(a.out), a.example))
    elif a.cmd == "s1":
        from .s1_discovery import run

        print(run(data, a.days.split(","), Path(a.out), a.hy_hours.split(",") if a.hy_hours else None, a.lags))
    elif a.cmd == "s2":
        from .s2_settlement import run

        print(run(data, a.days.split(","), Path(a.out)))
    elif a.cmd == "s3":
        from .s3_currency import run

        print(run(data, a.days.split(","), Path(a.out)))
    elif a.cmd == "s4":
        from .s4_composite import run

        print(run(data, a.days.split(","), Path(a.out)))
    elif a.cmd == "s5":
        from .s5_nowcast import run

        print(run(data, a.days.split(","), Path(a.out), Path(a.streams)))
        if a.sim_days:
            from ..sim.nowcast import run as run_sim

            print(run_sim(a.sim_days.split(","), Path(a.streams), Path(a.out)))
    elif a.cmd == "upload":
        from .upload import DEFAULT_LAYERS, run_upload

        root = Path(a.root) if a.root else data
        layers = tuple(a.layers.split(",")) if a.layers else DEFAULT_LAYERS
        print(run_upload(root, a.s3_env, layers, a.prune_days, tuple(a.prune_layers.split(",")), dry=a.dry))
    elif a.cmd == "fetch":
        from .upload import run_fetch

        print(run_fetch(Path(a.root) if a.root else data, a.s3_env, a.prefix, a.dry, workers=a.workers or FETCH_WORKERS))
    elif a.cmd == "push":
        from .upload import run_push

        print(run_push(Path(a.root) if a.root else data, a.s3_env, a.prefix, tuple(a.exclude), a.dry))
    elif a.cmd == "evict":
        from .upload import run_evict

        print(run_evict(Path(a.root) if a.root else data, a.s3_env, a.prefix, tuple(a.include), a.dry))
    elif a.cmd == "calendar":
        from .calendar import load_calendar

        with __import__("polars").Config(tbl_rows=200, fmt_str_lengths=60):
            print(load_calendar(date.fromisoformat(a.start) if a.start else None, date.fromisoformat(a.end) if a.end else None))


if __name__ == "__main__":
    main()
