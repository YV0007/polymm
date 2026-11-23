"""`polymm dashboard`: gather every number the research dashboard shows into ONE JSON file.

Why one file: the dashboard (a claude.ai artifact) reads attached files, and one upload per
refresh keeps the daily update a single step; each section of the page is a dataset that
picks its own key out of this file.

Sections (each a list of row objects, so every cell can be traced on the page):
    kpis            one row: the headline figures
    collection      per UTC day: rows recorded per table, GB on disk, source (laptop/server)
    quality         per day and family: strict clean share; per day: FAIL/WARN/PASS counts
    fair_scores     held-out fair-value scores per family, candidate and horizon (D-023)
    fair_minute     btc_15m skill by minute of the window
    fair_w          ŵ(τ): share of the model–book gap the mid closes
    fair_calib      btc_15m calibration bins
    markout_curve   average maker markout per family, reference (mid/fair) and horizon (D-024)
    markout_days    per-day markout at τ* and 60 s, with and without the rebate
    model_metrics   expectation model vs baselines (R², correlation)
    decision        drop the worst x % of fills by the model's score: edge of what is kept
    gate            Gate A verdict per family + the reasons
    checks          pass/fail of every automated check we run (incl. recorder health per day)
    recorder        per UTC day from the `health` table: holes, restarts, parse errors, WS cuts,
                    event-loop freezes, A1 mirror kept share
    history         the headline figures at every past export (for trends)
    cards           every stage's result card (src/polymm/cards.py): verdict, figures, charts, tables
    decisions       every D-NNN in docs/DECISIONS.md with its status, newest first
    changes         what changed at each build, newest first (src/polymm/dashboard_log.py)

Every build is also stored in `dashboard_log/` (tracked in git), so a replaced number stays
recoverable; see dashboard_log.py.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import polars as pl
import pyarrow.parquet as pq

from polymm import dashboard_log
from polymm.cards import collect as collect_cards

TABLES = {"book_events": "events", "trades": "events", "tob": "events", "spot_quotes": "spot", "spot_trades": "spot"}


def _rows(path: Path) -> int:
    n = 0
    for f in path.rglob("*.parquet"):
        try:
            n += pq.ParquetFile(f).metadata.num_rows
        except Exception:  # a file being written (.tmp is excluded by the glob) or truncated
            pass
    return n


def _gb(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e9


SERVER_CUT = "2026-11-07"   # the server store's first day (09:35:45.919 UTC); earlier rows are the laptop's


def source_of(day: str) -> str:
    """Which recorder a day's rows came from. Why by date: since 2026-11-10 data/ is a symlink to
    data_vps/, the one store of record, holding the laptop's rows before the server's first
    instant and the server's from then on (merge of 2026-11-10)."""
    if day < SERVER_CUT:
        return "laptop"
    if day == SERVER_CUT:
        return "laptop + server (cut 09:35 UTC)"
    return "server"


def collection(data_dirs: dict[str, Path]) -> list[dict]:
    """Rows per day and table, from the store of record (scanned once; `data_dirs` keeps the old
    shape, every root that is the same folder as an earlier one is skipped)."""
    days: dict[str, dict] = {}
    for root in _unique_roots(data_dirs):
        be = root / "events" / "book_events"
        if not be.exists():
            continue
        for d in sorted(p.name[3:] for p in be.glob("dt=*")):
            if d in days:
                continue
            row = {"date": d, "source": source_of(d)}
            for t, layer in TABLES.items():
                row[t] = _rows(root / layer / t / f"dt={d}")
            row["hours"] = len(list((be / f"dt={d}").glob("hour=*")))
            row["gb"] = round(sum(_gb(root / layer / t / f"dt={d}") for t, layer in TABLES.items())
                              + _gb(root / "raw" / "ws_market" / f"dt={d}") + _gb(root / "raw" / "binance" / f"dt={d}"), 3)
            days[d] = row
    return [days[d] for d in sorted(days)]


def _unique_roots(data_dirs: dict[str, Path] | Path) -> list[Path]:
    """Each physical folder once (data/ → data_vps/ is a symlink since 2026-11-10)."""
    roots = [data_dirs] if isinstance(data_dirs, Path) else list(data_dirs.values())
    seen, out = set(), []
    for r in roots:
        k = r.resolve() if r.exists() else r
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


_HEALTH_COUNTERS = ["parse_errors", "reconnects", "spot_reconnects", "gaps", "rows_delta", "mirror_dropped", "mirror_kept"]


def recorder_health(data_dirs: dict[str, Path]) -> list[dict]:
    """Per UTC day, from the recorder's own `health` table (one row every 10 s): did it
    run, did it parse, how often did the venue cut the feed, did our event loop freeze.

    Why from `health` and not logs: the table travels with the data in the nightly pull,
    so the dashboard can judge a day without logging into the server.
    Why diffs: the counters are cumulative since process start; a restart (uptime goes
    down) restarts them at 0, so on that row the delta is the new value itself.
    Same source rule as `collection`: a day on the server copy beats the laptop copy."""
    out: dict[str, dict] = {}
    for root in _unique_roots(data_dirs):
        base = root / "events" / "health"
        for dd in sorted(base.glob("dt=*")) if base.exists() else []:
            day = dd.name[3:]
            if day in out:
                continue
            files = sorted(dd.rglob("*.parquet"))
            if not files:
                continue
            # Why diagonal_relaxed: older files lack the columns added later (records.py rule).
            h = pl.concat([pl.read_parquet(f) for f in files], how="diagonal_relaxed").sort("ts_ns")
            restart = pl.col("uptime_s").diff().fill_null(0) < 0
            deltas = [pl.when(restart).then(pl.col(c)).otherwise(pl.col(c).diff()).fill_null(0).clip(0).sum().alias(c)
                      for c in _HEALTH_COUNTERS if c in h.columns]
            agg = h.select(
                pl.len().alias("rows"),
                ((pl.col("ts_ns").diff() / 1e9).max()).alias("max_gap_s"),
                restart.sum().alias("restarts"),
                pl.col("loop_lag_max_ms").max().alias("lag_max_ms") if "loop_lag_max_ms" in h.columns else pl.lit(None).alias("lag_max_ms"),
                (pl.col("loop_lag_max_ms") > 1000).sum().alias("lag_over_1s") if "loop_lag_max_ms" in h.columns else pl.lit(None).alias("lag_over_1s"),
                *deltas,
            ).row(0, named=True)
            mk, md = agg.get("mirror_kept") or 0, agg.get("mirror_dropped") or 0
            out[day] = {
                "date": day, "source": source_of(day), "health_rows": agg["rows"],
                "max_gap_s": round(agg["max_gap_s"] or 0, 1), "restarts": agg["restarts"],
                "parse_errors": agg.get("parse_errors"), "ws_cuts": agg.get("reconnects"),
                "spot_cuts": agg.get("spot_reconnects"), "gaps": agg.get("gaps"),
                "loop_lag_max_ms": round(agg["lag_max_ms"], 1) if agg["lag_max_ms"] is not None else None,
                "loop_lag_over_1s": agg["lag_over_1s"],
                "mirror_kept_pct": round(100 * mk / (mk + md), 3) if mk + md else None,
            }
    return [out[d] for d in sorted(out)]


def recorder_checks(rows: list[dict]) -> list[dict]:
    """One pass/fail row per day and question. Thresholds, and why:
    - health gap ≤ 60 s: rows come every 10 s; a planned deploy restart leaves a ~30 s hole
      (measured 11-07/11-08), anything longer means the recorder was down or frozen.
    - parse errors = 0: any error means the venue changed a message format.
    - WS cuts ≤ 24/day: venue-side `1013 slow consumer` cuts on btc_15m (D-022) run at ~15–20/day,
      each a ~1 s hole; more than one an hour means the feed is degrading.
    - event loop never frozen > 1 s: a freeze delays ts_recv on every message behind it.
    - mirror kept < 1 %: A1 assumes outcome 1 is almost always the exact mirror of outcome 0."""
    chk = []
    for r in rows:
        d = r["date"]
        chk.append({"area": "recorder", "check": f"{d}: health rows every 10 s, longest hole ≤ 60 s",
                    "result": f"{r['health_rows']} rows · longest hole {r['max_gap_s']} s · {r['restarts']} restarts",
                    "ok": r["max_gap_s"] <= 60})
        chk.append({"area": "recorder", "check": f"{d}: parse errors = 0", "result": str(r["parse_errors"]), "ok": r["parse_errors"] == 0})
        chk.append({"area": "recorder", "check": f"{d}: venue WS cuts ≤ 24 (spot cuts)",
                    "result": f"{r['ws_cuts']} ({r['spot_cuts']})", "ok": (r["ws_cuts"] or 0) <= 24})
        if r["loop_lag_max_ms"] is not None:
            chk.append({"area": "recorder", "check": f"{d}: event loop never frozen > 1 s",
                        "result": f"max {r['loop_lag_max_ms']:.0f} ms · {r['loop_lag_over_1s']} intervals > 1 s",
                        "ok": r["loop_lag_max_ms"] <= 1000})
        if r["mirror_kept_pct"] is not None:
            chk.append({"area": "recorder", "check": f"{d}: A1 outcome-1 rows kept < 1 %",
                        "result": f"{r['mirror_kept_pct']} %", "ok": r["mirror_kept_pct"] < 1})
    return chk


def quality(day_dirs: list[Path]) -> tuple[list[dict], list[dict]]:
    """Parse each day's quality.md: the FAIL/WARN/PASS line and the strict clean share rows."""
    status, clean = [], []
    for dd in day_dirs:
        q = dd / "quality.md"
        if not q.exists():
            continue
        txt = q.read_text()
        m = re.search(r"\*\*(\d+) FAIL · (\d+) WARN · (\d+) PASS · (\d+) SKIP\*\*", txt)
        if m:
            status.append({"date": dd.name, "fail": int(m[1]), "warn": int(m[2]), "pass": int(m[3]), "skip": int(m[4])})
        for fam, val in re.findall(r"\| coverage \| clean share \(strict\) \| (\w+) \| ([\d.]+) % \|", txt):
            clean.append({"date": dd.name, "family": fam, "strict_clean_pct": float(val)})
    return status, clean


def _records(p: Path, cols: list[str] | None = None, where: pl.Expr | None = None) -> list[dict]:
    if not p.exists():
        return []
    d = pl.read_parquet(p)
    if where is not None:
        d = d.filter(where)
    if cols:
        d = d.select([c for c in cols if c in d.columns])
    d = d.with_columns([pl.col(c).cast(pl.String) for c, t in d.schema.items() if t == pl.Categorical])
    out = []
    for r in d.iter_rows(named=True):
        out.append({k: (None if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))) else
                        round(v, 6) if isinstance(v, float) else v) for k, v in r.items()})
    return out


def markout_curve(p: Path) -> list[dict]:
    """table_signature has one row per (family, column, sample); columns are h_mid/h_fair (the
    spread captured at the fill, τ = 0), M<τ>_<ref> and M_res (to resolution). Long form for charts."""
    if not p.exists():
        return []
    s = pl.read_parquet(p).filter(pl.col("sample") == "balanced")
    rows = []
    for r in s.iter_rows(named=True):
        col = r["col"]
        m = re.fullmatch(r"(h|M(\d+))_(mid|fair)", col)
        if not m:
            continue
        tau = 0 if m[1] == "h" else int(m[2])
        rows.append({"family": r["family"], "ref": m[3], "tau": tau, "mean_c": round(r["mean"], 4),
                     "se_c": round(r["se"], 4), "n": r["n"], "clusters": r["n_clusters"]})
    return sorted(rows, key=lambda x: (x["family"], x["ref"], x["tau"]))


def run_tests(repo: Path) -> dict:
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=repo, capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or [""])[-1]
    passed = int(m[1]) if (m := re.search(r"(\d+) passed", last)) else 0
    failed = int(m[1]) if (m := re.search(r"(\d+) failed", last)) else 0
    return {"passed": passed, "failed": failed, "summary": last}


def queue_section(q_root: Path) -> tuple[dict, dict, list[dict]]:
    """Stage 5 (D-026): BTC 15m fill probability, toxicity and value by placement type and queue
    position, latency, our Gate A slice, plus the Q0 checks. Reads reports/queue only."""
    g = json.loads((q_root / "gate_ours.json").read_text()) if (q_root / "gate_ours.json").exists() else {}
    if not g:
        return {}, {}, []
    btc = pl.col("family") == "btc_15m"
    # Why two policies only: "stale" (cancel when left alone or the fair value crosses our price, 128 ms)
    # is what a quoter would run; "passive" (no cancel rule) shows what that rule is worth.
    pol = pl.col("policy").is_in(["stale", "passive"])
    fill = _records(q_root / "table_fill_type.parquet", ["policy", "family", "type", "model", "T", "n", "n_clusters", "mean", "se"], btc & pol)
    val = _records(q_root / "table_value_type.parquet", ["policy", "family", "type", "model", "tau", "n", "n_clusters", "mean", "se"], btc & pol)
    val_nr = _records(q_root / "table_value_type_norebate.parquet", ["policy", "family", "type", "model", "tau", "n", "mean", "se"], btc & pol)
    data = {
        "queue_fill": fill,
        "queue_value": [r | {"rebate": True} for r in val] + [r | {"rebate": False} for r in val_nr],
        "queue_value_x": _records(q_root / "table_value_x.parquet", ["policy", "qtb", "model", "tau", "n", "mean", "se"], pol),
        "queue_tox_x": _records(q_root / "table_tox_x.parquet", ["policy", "model", "qpos", "n", "h", "M1", "M60", "a1", "a1_se", "a60", "a60_se", "D1", "D60"], pol),
        "queue_cancel_latency": _records(q_root / "table_cancel_latency.parquet", ["type", "model", "tau", "lc_ms", "n", "mean", "se"]),
        "queue_latency": _records(q_root / "table_latency.parquet", ["policy", "col", "model", "T", "tau", "lat_ms", "n", "mean", "se"], pl.col("policy") == "stale"),
        "queue_gate": _records(q_root / "table_gate_ours.parquet", ["policy", "rebate", "model", "tau", "date", "n", "n_clusters", "mean", "se"], pol),
    }
    def pick(rows, **kv):
        return next((r for r in rows if all(r.get(k) == v for k, v in kv.items())), {})
    kp = {
        "queue_probes": g.get("probes"),
        "queue_fill60_touch": pick(fill, policy="stale", type="touch", model="matched", T=60).get("mean"),
        "queue_fill60_improve": pick(fill, policy="stale", type="improve", model="matched", T=60).get("mean"),
        "queue_v60_touch_c": pick(val, policy="stale", type="touch", model="matched", tau=60).get("mean"),
        "queue_v60_improve_c": pick(val, policy="stale", type="improve", model="matched", tau=60).get("mean"),
        "queue_v60_touch_passive_c": pick(val, policy="passive", type="touch", model="matched", tau=60).get("mean"),
        "queue_gate_ours": ((g.get("gate_ours") or {}).get("stale") or {}).get("no_rebate"),
    }
    chk = []
    for d, c in sorted(g.get("checks", {}).items()):
        chk += [
            {"area": "queue", "check": f"level stream {d}: size_before = previous size_after", "result": f"{c.get('continuity_break_share', 1) * 100:.3f} % breaks", "ok": c.get("continuity_break_share", 1) < 0.001},
            {"area": "queue", "check": f"traded volume linked to a book decrease {d}", "result": f"{c.get('linked_volume_share', 0) * 100:.1f} %", "ok": c.get("linked_volume_share", 0) >= 0.95},
            {"area": "queue", "check": f"level size = top-of-book size {d}", "result": f"bid {c.get('touch_size_match', {}).get('bid', 0) * 100:.2f} % · ask {c.get('touch_size_match', {}).get('ask', 0) * 100:.2f} %",
             "ok": min(c.get("touch_size_match", {}).get("bid", 0), c.get("touch_size_match", {}).get("ask", 0)) >= 0.99},
        ]
    return data, kp, chk


def rewards_section(rw_root: Path) -> tuple[dict, dict, list[dict]]:
    """Stage 6 (D-029): the sector grid of liquidity-reward yields over every paying market, the top
    markets, and our recorded Fed pools (reward vs fill P&L per share). Reads reports/rewards only."""
    j = rw_root / "rewards.json"
    if not j.exists():
        return {}, {}, []
    R = json.loads(j.read_text())
    sector = _records(rw_root / "table_screen_sector.parquet",
                      ["sector", "markets", "pool_usd_day", "yield1k_med", "yield1k_p75", "yield1k_med_cons", "yield10k_med",
                       "markets_cons_over_0_2pct", "capacity_med_usd", "capacity_sum_usd", "jump_med_c", "days_to_end_med", "two_sided_only_share"])
    top = _records(rw_root / "table_screen_top.parquet",
                   ["sector", "question", "rate_per_day", "mid", "spread_c", "comp_central", "yield1k_central", "yield1k_high",
                    "yield10k_central", "capacity_usd", "days_to_end", "snaps"])[:25]
    # the headline day (latest recorded) only: 11-06's book was ~5x thinner, so pooled shares mislead
    hd = R.get("headline_day")
    pool = _records(rw_root / "table_pool_per_share.parquet",
                    ["question", "date", "policy", "model", "reward_c_per_share_side", "fill_c_per_share_side", "fill_c_per_share_side_se"],
                    pl.col("date") == hd) if hd else []
    data = {"rewards_sector": sector, "rewards_top": top, "rewards_pool": pool}
    best = max(sector, key=lambda r: r.get("yield1k_med") or 0) if sector else {}
    fed = next((r for r in pool if r.get("policy") == "passive" and r.get("model") == "matched" and "increase" in (r.get("question") or "")), {})
    sc = R.get("screen") or {}
    kp = {"rewards_live_markets": (R.get("live") or {}).get("markets"), "rewards_pool_usd_day": (R.get("live") or {}).get("pool_usd_day"),
          "rewards_recorded_pool_usd_day": sum(x.get("pool_usd_day") or 0 for x in R.get("recorded_with_pool") or []),
          "rewards_best_sector": best.get("sector"), "rewards_best_sector_yield1k": best.get("yield1k_med"),
          "rewards_fed_reward_c": fed.get("reward_c_per_share_side"), "rewards_fed_fill_c": fed.get("fill_c_per_share_side"),
          "rewards_fed_fill_c_se": fed.get("fill_c_per_share_side_se"), "rewards_screen_snaps": sc.get("snapshots")}
    chk = [{"area": "rewards", "check": "reward configuration snapshot is from the last 2 days", "result": str(R.get("config_day")),
            "ok": bool(R.get("config_day")) and (datetime.now(timezone.utc) - datetime.fromisoformat(R["config_day"]).replace(tzinfo=timezone.utc)).days <= 2},
           {"area": "rewards", "check": "screen used ≥ 3 book snapshots per market", "result": f"{sc.get('snapshots')} snapshots, {sc.get('markets_sampled')} markets",
            "ok": (sc.get("snapshots") or 0) >= 3}]
    return data, kp, chk


def sim_section(sim_root: Path) -> tuple[dict, dict, list[dict]]:
    """Stage 7 (D-032): the strategy ladder's walk-forward P&L per window with the four terms per
    filled share, the fill-model band, the latency curve, Gate B and the engine checks.
    Reads reports/sim only."""
    j = sim_root / "sim.json"
    if not j.exists():
        return {}, {}, []
    R = json.loads(j.read_text())
    rungs = _records(sim_root / "table_rungs.parquet")
    for r in rungs:
        sh = r.get("shares") or 0
        for c in ("c1_spread", "c2_adverse", "c3_inventory", "c4_rebate"):
            r[c + "_c"] = round(100 * r[c] / sh, 4) if sh and r.get(c) is not None else None
    keep = ["rung", "fold", "windows", "mean", "se", "pnl", "fills", "shares", "sharpe_w", "worst_window", "q_peak",
            "c1_spread_c", "c2_adverse_c", "c3_inventory_c", "c4_rebate_c"]
    rungs = [{k: r.get(k) for k in keep} for r in rungs]
    band = _records(sim_root / "table_band.parquet", ["rung", "fold", "model", "windows", "mean", "se"])
    lat = _records(sim_root / "table_latency.parquet", ["rung", "fold", "lat_ms", "mean", "se", "fills"])
    fed = _records(sim_root / "table_fed.parquet") if (sim_root / "table_fed.parquet").exists() else []
    gate = [{"rung": int(k), **v} for k, v in (R.get("gate_b_by_rung") or {}).items()]
    # Why fills > 0: a rung that sat out has mean exactly 0, which would "win" against losing rungs
    test = [r for r in rungs if r["fold"] == "test" and r.get("mean") is not None and (r.get("fills") or 0) > 0]
    best = max(test, key=lambda r: r["mean"]) if test else {}
    lb = next((r for r in rungs if r["fold"] == "lockbox" and r["rung"] == best.get("rung")), {})
    nogap = _records(sim_root / "table_rungs_nogap.parquet", ["rung", "fold", "windows", "mean", "se", "pnl"]) \
        if (sim_root / "table_rungs_nogap.parquet").exists() else []
    data = {"sim_rungs": rungs, "sim_rungs_nogap": nogap, "sim_band": band, "sim_latency": lat, "sim_gate": gate, "sim_fed": fed}
    kp = {"sim_gate_b": R.get("gate_b"), "sim_best_rung": best.get("rung"), "sim_best_mean": best.get("mean"), "sim_best_se": best.get("se"),
          "sim_best_lockbox_mean": lb.get("mean"), "sim_lockbox": R.get("lockbox"), "sim_test_days": ", ".join(R.get("test_days") or []),
          "sim_settings": R.get("settings"), "sim_lat_ms": R.get("lat_base_ms"), "sim_fair_mode": R.get("fair_mode") or "sec", "sim_engine": R.get("engine") or 1}
    chk = []
    ch = R.get("checks") or {}
    for d, c in sorted(ch.items()):
        inp = (c or {}).get("inputs") or {}
        if inp:
            chk.append({"area": "simulator", "check": f"{d}: ①+②+③ = hold-to-settlement P&L", "result": f"max error {inp.get('identity_err_max', 0):.1e}",
                        "ok": (inp.get("identity_err_max") or 0) < 1e-9})
            chk.append({"area": "simulator", "check": f"{d}: fair value at whole seconds = stage 3/4 walk-forward series", "result": str(inp.get("fair_grid_max_abs_err")),
                        "ok": inp.get("fair_grid_max_abs_err") == 0.0})
            # Why two keys: since D-038 the event stream rebuilds every whole second from the book, the
            # Stoikov table and the BTC model (`fair_grid_reproduced`); the old 1 s stream only checked
            # the tick formula at the second's own BTC price. Either way the number must be ~0.
            te = inp.get("fair_grid_reproduced_max_abs_err", inp.get("fair_tick_at_own_spot_max_abs_err"))
            what = "whole seconds rebuilt from book + table + BTC model" if "fair_grid_reproduced_max_abs_err" in inp else "tick formula at the second's own BTC price"
            chk.append({"area": "simulator", "check": f"{d}: {what} = that second's fair value", "result": str(te),
                        "ok": te is not None and te < 1e-6})
            chk.append({"area": "simulator", "check": f"{d}: no fills or order-log rows truncated", "result": str(inp.get("overflow_total")),
                        "ok": inp.get("overflow_total") == 0})
        if "do_nothing_fills" in (c or {}):
            chk.append({"area": "simulator", "check": f"{d}: do-nothing strategy has no fills", "result": str(c["do_nothing_fills"]), "ok": c["do_nothing_fills"] == 0})
        rep = (c or {}).get("stage5_reproduction") or {}
        if rep:
            ok = all(v.get("fill_qty_exact") == 1.0 and v.get("reject_agree") == 1.0 for k, v in rep.items() if isinstance(v, dict))
            chk.append({"area": "simulator", "check": f"{d}: stage-5 probes reproduced exactly", "result": f"{rep.get('probes')} probes, 3 cancel models", "ok": ok})
    viol = R.get("delay_violations") or []
    chk.append({"area": "simulator", "check": "more latency never pays (beyond 2 SE)", "result": f"{len(viol)} violations", "ok": not viol})
    nz = R.get("noise_check") or {}
    chk.append({"area": "simulator", "check": "a noise 'fair value' does not beat the true one", "result": f"{sum(v['noisy_not_better_2se'] for v in nz.values())} of {len(nz)}",
                "ok": all(v["noisy_not_better_2se"] for v in nz.values()) if nz else False})
    return data, kp, chk


def diag_section(root: Path) -> tuple[dict, dict, list[dict]]:
    """Strategy diagnosis (D-034): what each lever is worth at most (oracles), the loss by how the
    fill happened, the markout curve of our fills against the average maker. Reads reports/sim_diag."""
    if not (root / "table_oracles.parquet").exists():
        return {}, {}, []
    orc = _records(root / "table_oracles.parquet", ["rung", "oracle", "mean", "gain_per_window", "gain_se"])
    mech = _records(root / "table_by_mech.parquet", ["rung", "mech", "fills", "share_of_shares", "c1_c", "c2_c", "adv_0_1s_c", "net_c", "usd", "share_of_pnl"])
    sig = _records(root / "table_signature.parquet", ["rung", "tau_ms", "markout_c"])
    ms = root / "table_maker_signature.parquet"
    if ms.exists():
        sig += [{"rung": "maker", **r} for r in _records(ms, ["tau_ms", "markout_c"], pl.col("tau_ms") <= 60000)]
    race = _records(root / "table_race_by_size.parquet") if (root / "table_race_by_size.parquet").exists() else []
    pred = _records(root / "table_predictability.parquet", ["test_day", "r2_oos", "corr"]) if (root / "table_predictability.parquet").exists() else []
    s1 = {r["tau_ms"]: r["markout_c"] for r in sig if r["rung"] == 1}
    get = lambda r, o: next((x for x in orc if x["rung"] == r and x["oracle"] == o), {})
    big = next((x for x in race if x.get("jump_size") == ">=4c"), {})
    kp = {"diag_loss_within_1s_r1": (s1[0] - s1[1000]) / (s1[0] - s1[60000]) if s1.get(0) is not None and s1.get(60000) not in (None, s1.get(0)) else None,
          "diag_base_r1": get(1, "base").get("mean"), "diag_lead1s_gain_r1": get(1, "fair_lead_1s").get("gain_per_window"),
          "diag_cancel0_gain_r1": get(1, "cancel0").get("gain_per_window"), "diag_lat0_gain_r1": get(1, "lat0").get("gain_per_window"),
          "diag_preempted_big": big.get("share_preempted_500ms"), "diag_preempted_big_control": big.get("share_opposite_500ms_control"),
          "diag_pred_r2": max((p["r2_oos"] for p in pred), default=None)}
    return {"diag_oracles": orc, "diag_mech": mech, "diag_signature": sig}, kp, []


def mm_benchmark(sim_root: Path, rung: int = 3, model: str = "pess") -> dict:
    """D-039: the benchmark to beat — a rung as a market maker, ① spread + ② adverse selection at 60 s + ④ rebate,
    ③ inventory left out, per 15-minute window under the pessimistic fill model, test days and lockbox.
    Why without ③: inventory P&L does not scale with volume, has fat tails (a 0/1 resolution) and is not an edge we
    can trade; the totals stay on the page, but only this number counts as market-making edge.
    Reads the per-event run: reports/sim once the refresh has rebuilt it on the event stream, else reports/sim_ev."""
    import polars as pl
    root = sim_root
    j = root / "sim.json"
    if not j.exists() or json.loads(j.read_text()).get("fair_mode", "sec") != "event":
        root = sim_root.parent / (sim_root.name + "_ev")
        j = root / "sim.json"
    if not j.exists():
        return {}
    R = json.loads(j.read_text())
    parts = [pl.read_parquet(root / d / "band_windows.parquet").with_columns(pl.lit(d).alias("date"))
             for d in R["dates"][1:] if (root / d / "band_windows.parquet").exists()]
    if not parts:
        return {}
    w = (pl.concat(parts, how="diagonal_relaxed").filter((pl.col("exp") == "band") & (pl.col("rung") == rung) & (pl.col("model") == model))
         .with_columns((pl.col("c1_spread") + pl.col("c2_adverse") + pl.col("c4_rebate")).alias("mm")))
    kp = {"mm_rung": rung, "mm_model": model, "mm_test_days": ", ".join(R.get("test_days") or []), "mm_lockbox": R.get("lockbox")}
    for fold in ("test", "lockbox"):
        g = w.filter(pl.col("fold") == fold)
        if g.height < 2:
            continue
        n, mu = g.height, g["mm"].mean()
        se = g["mm"].std() / n ** 0.5
        sh = g["shares"].sum()
        c = lambda col: round(100 * g[col].sum() / sh, 3) if sh else None
        kp.update({f"mm_{fold}_windows": n, f"mm_{fold}_mean": round(mu, 4), f"mm_{fold}_se": round(se, 4),
                   f"mm_{fold}_lo95": round(mu - 1.96 * se, 4), f"mm_{fold}_hi95": round(mu + 1.96 * se, 4),
                   f"mm_{fold}_c1_c": c("c1_spread"), f"mm_{fold}_c2_c": c("c2_adverse"), f"mm_{fold}_c4_c": c("c4_rebate"),
                   f"mm_{fold}_net_c": round(100 * g["mm"].sum() / sh, 3) if sh else None,
                   f"mm_{fold}_c3_mean": round(g["c3_inventory"].mean(), 4), f"mm_{fold}_total_mean": round(g["pnl"].mean(), 4)})
    # Why a verdict word: the page states it from the data, so it flips by itself the day the bound clears zero
    lo, lb = kp.get("mm_test_lo95"), kp.get("mm_lockbox_mean")
    kp["mm_beaten"] = "beaten" if lo is not None and lb is not None and lo > 0 and lb > 0 else "not beaten"
    return kp


def fair_ab_section(runs: dict[str, Path], diags: dict[str, Path]) -> tuple[dict, dict, list[dict]]:
    """D-038 A/B: the same strategy ladder (rungs 1 and 3, walk-forward selection, matched cancels, base latency)
    on each simulator fair-value stream, with the paired gain of the per-event stream over the 1 s grid on the same
    windows and the same engine, and the oracle ceilings on both streams. Reads reports/sim*, reports/sim_diag*."""
    import polars as pl
    cols = ["c1_spread", "c2_adverse", "c3_inventory"]
    W = {}
    rows = []
    for name, root in runs.items():
        j = root / "sim.json"
        if not j.exists():
            continue
        R = json.loads(j.read_text())
        # Why read the tags: reports/sim is whatever the last refresh produced; the label must come from the run, not the folder
        stream = "per event" if R.get("fair_mode", "sec") == "event" else "1 s grid + BTC ticks"
        engine = R.get("engine", 1)
        parts = [pl.read_parquet(root / d / "band_windows.parquet").with_columns(pl.lit(d).alias("date"))
                 for d in R["dates"][1:] if (root / d / "band_windows.parquet").exists()]
        if not parts:
            continue
        w = pl.concat(parts, how="diagonal_relaxed").filter((pl.col("exp") == "band") & (pl.col("model") == R.get("model_base", "matched")) & pl.col("rung").is_in([1, 3]))
        W[name] = w
        g = w.group_by("rung", "fold").agg(pl.len().alias("windows"), pl.col("pnl").mean().alias("mean"), (pl.col("pnl").std() / pl.len().sqrt()).alias("se"),
                                           pl.col("fills").sum().alias("fills"), pl.col("shares").sum().alias("shares"),
                                           *[(100 * pl.col(c).sum() / pl.col("shares").sum()).alias(c[:2] + "_c") for c in cols]).sort("rung", "fold")
        for r in g.iter_rows(named=True):
            rows.append({"run": name, "stream": stream, "engine": engine, **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}, "gain": None, "gain_se": None})
    # paired gain: per-event minus 1 s grid, same engine, same windows
    if "sim_ev" in W and "sim_sec" in W:
        key = ["rung", "fold", "date", "yes"]
        j = W["sim_ev"].select(*key, "pnl").join(W["sim_sec"].select(*key, pl.col("pnl").alias("pnl0")), on=key)
        g = j.group_by("rung", "fold").agg((pl.col("pnl") - pl.col("pnl0")).mean().alias("gain"), ((pl.col("pnl") - pl.col("pnl0")).std() / pl.len().sqrt()).alias("gain_se"))
        for r in g.iter_rows(named=True):
            for x in rows:
                if x["run"] == "sim_ev" and x["rung"] == r["rung"] and x["fold"] == r["fold"]:
                    x["gain"], x["gain_se"] = round(r["gain"], 4), round(r["gain_se"], 4)
    orc = []
    for name, root in diags.items():
        p = root / "table_oracles.parquet"
        if p.exists():
            dj = root / "diagnose.json"
            fm = (json.loads(dj.read_text()).get("fair_mode", "sec") if dj.exists() else "sec")
            stream = "per event" if fm == "event" else "1 s grid + BTC ticks"
            orc += [{"run": name, "stream": stream, **r} for r in _records(p, ["rung", "oracle", "windows", "mean", "gain_per_window", "gain_se"])]
    pick = lambda run, rung, fold: next((x for x in rows if x["run"] == run and x["rung"] == rung and x["fold"] == fold), {})
    opick = lambda run, rung, o: next((x for x in orc if x["run"] == run and x["rung"] == rung and x["oracle"] == o), {})
    ev_t, ev_l, sec_t = pick("sim_ev", 3, "test"), pick("sim_ev", 3, "lockbox"), pick("sim_sec", 3, "test")
    kp = {"ab_r3_sec_test": sec_t.get("mean"), "ab_r3_event_test": ev_t.get("mean"), "ab_r3_event_test_se": ev_t.get("se"),
          "ab_r3_event_lockbox": ev_l.get("mean"), "ab_r3_event_lockbox_se": ev_l.get("se"),
          "ab_r3_gain_test": ev_t.get("gain"), "ab_r3_gain_test_se": ev_t.get("gain_se"), "ab_r3_gain_lockbox": ev_l.get("gain"), "ab_r3_gain_lockbox_se": ev_l.get("gain_se"),
          "ab_r3_c2_sec": sec_t.get("c2_c"), "ab_r3_c2_event": ev_t.get("c2_c"),
          "ab_btc_lead_500_gain": opick("sim_diag_ev", 3, "btc_lead_500ms").get("gain_per_window"), "ab_btc_lead_500_se": opick("sim_diag_ev", 3, "btc_lead_500ms").get("gain_se"),
          "ab_fair_lead_1s_event": opick("sim_diag_ev", 3, "fair_lead_1s").get("gain_per_window"), "ab_fair_lead_1s_old": opick("sim_diag", 3, "fair_lead_1s").get("gain_per_window"),
          "ab_all_event": opick("sim_diag_ev", 3, "all").get("gain_per_window"), "ab_all_old": opick("sim_diag", 3, "all").get("gain_per_window")}
    return {"sim_fair_ab": rows, "sim_fair_ab_oracles": orc}, kp, []


def nowcast_s0_section(s0_root: Path) -> tuple[dict, dict, list[dict]]:
    """S0 of the nowcast plan (D-044): the joint 100 ms clock. Reads research/s0/*.csv written by
    `polymm-feeds s0`; never recomputes. Headline: how much of the day the first venue set is clean
    together, and each source's staleness p50 / worst-hour p99 (the lag priors)."""
    import csv

    def rows(name):
        f = s0_root / f"{name}.csv"
        if not f.exists():
            return []
        out = []
        for r in csv.DictReader(f.open()):
            o = {}
            for k, v in r.items():
                try:
                    o[k] = float(v) if v not in ("", None) and k not in ("day", "source", "sources", "reason") else (v or None)
                except ValueError:
                    o[k] = v
            out.append(o)
        return out

    st, inter, cov, ll, an = rows("staleness_pooled"), rows("intersection"), rows("coverage"), [r for r in rows("leadlag_clocks") if r.get("clock") == "venue"], rows("anomalies")  # Why venue: D-046
    full = [r for r in inter if r.get("recorded_h", 0) >= 23.5]
    last = (full or inter)[-1] if inter else {}
    perp = next((r for r in st if r["source"] == "bn_perp"), {})
    cl = next((r for r in st if r["source"] == "chainlink"), {})
    kpis = {"s0_days_on_grid": len({r["day"] for r in cov}), "s0_six_clean_pct": last.get("all_clean_pct_of_recorded"),
            "s0_six_longest_min": last.get("longest_min"), "s0_bn_perp_p50_ms": perp.get("p50_ms"), "s0_bn_perp_p99_worst_ms": perp.get("p99_worst_hour_ms"),
            "s0_chainlink_p50_ms": cl.get("p50_ms")}
    crossed = sum(r.get("crossed_or_locked") or 0 for r in an if r["source"] != "pm")
    chk = []
    if st:
        chk.append({"area": "feeds", "check": "no crossed or locked books on any venue (clean grid points)", "result": f"{int(crossed)} crossed", "ok": crossed == 0})
        chk.append({"area": "feeds", "check": "no venue clock ahead of ours (negative staleness share)", "result": f"max {max(r.get('neg_share') or 0 for r in st):.4f}", "ok": max(r.get("neg_share") or 0 for r in st) < 0.001})
    if last:
        chk.append({"area": "feeds", "check": f"first venue set clean together ≥ 90 % of the last full day ({last.get('day')})", "result": f"{last.get('all_clean_pct_of_recorded')} %", "ok": (last.get("all_clean_pct_of_recorded") or 0) >= 90})
    return {"s0_staleness": st, "s0_intersection": inter, "s0_coverage": cov, "s0_leadlag": ll}, kpis, chk


def nowcast_s1_section(s1_root: Path) -> tuple[dict, dict, list[dict]]:
    """S1 of the nowcast plan (D-048): price discovery on venue time. Reads research/s1/*.csv written by
    `polymm-feeds s1`; never recomputes. Headline: the Polymarket book's half-response time to a perp move,
    the speed window (that minus our perp staleness), and who leads (HY lags, ordering-averaged IS)."""
    import csv

    def rows(name, keep=None, where=None):
        f = s1_root / f"{name}.csv"
        if not f.exists():
            return []
        out = []
        for r in csv.DictReader(f.open()):
            if where and not where(r):
                continue
            o = {}
            for k, v in r.items():
                if keep and k not in keep:
                    continue
                try:
                    o[k] = round(float(v), 4) if v not in ("", None) else None
                except ValueError:
                    o[k] = v
            out.append(o)
        return out

    hy = rows("hy_pooled", ["y", "theta_ms", "theta_median_ms", "theta_min_ms", "theta_max_ms", "rho_max", "llr", "hours"])
    shares = rows("is_regimes", ["kind", "regime", "hours", "venue", "is_lo", "is_hi", "is_avg", "cs"], lambda r: r["kind"] in ("all", "session", "day"))
    pm = rows("pm_table")
    # Why 1 and 2 bp only on the curve: the 5 bp bucket has 195 events in 4 hours, shown in the note, not tracked
    pm_curve = rows("pm_response_agg", ["thr_bp", "h_ms", "mean", "se", "events"], lambda r: r["thr_bp"] in ("1.0", "2.0"))
    resp = rows("response_agg", ["target", "h_ms", "mean", "se"], lambda r: r["base"] == "bn_perp")
    stab = rows("is_stability")
    p1 = next((r for r in pm if r.get("perp_move_bp") == 1.0), {})
    g = {r["y"]: r for r in hy}
    perp_all = next((r for r in shares if r["kind"] == "all" and r["venue"] == "bn_perp"), {})
    kpis = {"s1_pm_t50_ms": p1.get("t50_ms"), "s1_pm_t80_ms": p1.get("t80_ms"), "s1_pm_cents_per_bp": p1.get("resp_5s_cents_per_bp"),
            "s1_speed_window_ms": p1.get("speed_edge_t50_ms"), "s1_pm_lag_ms": g.get("pm", {}).get("theta_median_ms"),
            "s1_cb_lag_ms": g.get("cb", {}).get("theta_median_ms"), "s1_hl_lag_ms": g.get("hl", {}).get("theta_median_ms"),
            "s1_okx_lag_ms": g.get("okx", {}).get("theta_median_ms"), "s1_perp_is_avg": perp_all.get("is_avg")}
    chk = []
    # Why skip empty values: a day whose tables were not in the bucket yet (11-20 on 2026-11-21) has no ranking
    days = [r["value"] for r in stab if str(r.get("stat", "")).endswith("ranking by median IS midpoint") and r.get("value")]
    if days:
        # Why groups, not the exact order: the three perps are co-leaders with near-equal shares, so their
        # order swaps from day to day (perp/OKX on 11-14) without meaning anything; a change of the leading
        # GROUP or of the followers' order would
        def groups(v):
            o = [x.strip() for x in v.split(">")]
            return (frozenset(o[:3]), tuple(o[3:]))
        gs = {groups(v) for v in days}
        chk.append({"area": "nowcast", "check": "same leading group (top 3) and same follower order by information share on every day (S1)",
                    "result": f"{len(gs)} distinct of {len(days)} days", "ok": len(gs) == 1})
    cb = g.get("cb")
    if cb:
        chk.append({"area": "nowcast", "check": "Coinbase lag behind Binance perp within 50–120 ms in every HY hour (S1)",
                    "result": f"{cb['theta_min_ms']:.0f}–{cb['theta_max_ms']:.0f} ms", "ok": 50 <= cb["theta_min_ms"] and cb["theta_max_ms"] <= 120})
    return {"s1_hy": hy, "s1_shares": shares, "s1_pm": pm, "s1_pm_curve": pm_curve, "s1_response": resp}, kpis, chk


def nowcast_s2_section(s2_root: Path) -> tuple[dict, dict, list[dict]]:
    """S2 of the nowcast plan (D-049): the settlement price. Reads research/s2/*.csv written by
    `polymm-feeds s2`; never recomputes. Headline: the rebuild of finalPrice (checkpoint 1), the
    forecast-error law by seconds to the end (checkpoint 2), Chainlink's lag and venue mix."""
    import csv

    def rows(name, where=None):
        f = s2_root / f"{name}.csv"
        if not f.exists():
            return []
        out = []
        for r in csv.DictReader(f.open()):
            if where and not where(r):
                continue
            o = {}
            for k, v in r.items():
                try:
                    o[k] = round(float(v), 4) if v not in ("", None) else None
                except ValueError:
                    o[k] = v
            out.append(o)
        return out

    reb = rows("rebuild_summary")
    fc = rows("forecast_by_m")
    mix = rows("venue_mix", lambda r: r["oracle"] in ("chainlink", "pyth"))
    ker = rows("lag_kernel")
    stream = next((r for r in reb if r["rebuild"] == "twap_stream"), {})
    clmix = next((r for r in reb if r["rebuild"] == "cl_mix"), {})
    comp = next((r for r in reb if r["rebuild"] == "composite"), {})
    point = next((r for r in reb if r["rebuild"] == "cl_point"), {})
    at = lambda m, k: next((r.get(k) for r in fc if r.get("m_s") == m), None)  # noqa: E731
    lag = {r["oracle"]: r.get("level_lag_s") for r in ker}
    n_final = len(rows("rebuild_windows", lambda r: r["kind"] == "final"))  # Why not n/2: 203 ends but 202 starts
    kpis = {"s2_windows": n_final or None, "s2_stream_max_bp": stream.get("max_abs_bp"), "s2_cl_rebuild_max_bp": clmix.get("max_abs_bp"),
            "s2_comp_rebuild_median_bp": comp.get("median_abs_bp"), "s2_point_median_bp": point.get("median_abs_bp"), "s2_point_max_bp": point.get("max_abs_bp"),
            "s2_cl_lag_s": lag.get("chainlink"), "s2_pyth_lag_s": lag.get("pyth"), "s2_vr_60": at(60, "vr_tau_eff"),
            "s2_cents_30_true": at(30, "cents_per_bp_atm_realised"), "s2_cents_30_naive": at(30, "cents_per_bp_atm_naive")}
    chk = []
    if stream:
        chk.append({"area": "nowcast", "check": "finalPrice / priceToBeat equal the recorded TWAP stream on every resolved window (S2)", "result": f"max {stream['max_abs_bp']} bp on {int(stream['n'])} boundaries", "ok": stream["max_abs_bp"] < 1e-6})
    if clmix:
        chk.append({"area": "nowcast", "check": "TWAP rebuilt from our 1 s Chainlink within 2 bp of every finalPrice (S2, G3)", "result": f"max {clmix['max_abs_bp']} bp", "ok": clmix["max_abs_bp"] < 2})
    return {"s2_rebuild": reb, "s2_forecast": fc, "s2_mix": mix}, kpis, chk


def nowcast_s3_section(s3_root: Path) -> tuple[dict, dict, list[dict]]:
    """S3 of the nowcast plan (D-050): the settlement currency. Reads research/s3/*.csv written by
    `polymm-feeds s3`; never recomputes. Headline: the USDT/USD level, how slowly it moves next to BTC,
    the perp premium, and the settlement rebuild under each conversion."""
    import csv

    def rows(name):
        f = s3_root / f"{name}.csv"
        if not f.exists():
            return []
        out = []
        for r in csv.DictReader(f.open()):
            o = {}
            for k, v in r.items():
                try:
                    o[k] = round(float(v), 4) if v not in ("", None) else None
                except ValueError:
                    o[k] = v
            out.append(o)
        return out

    lv, ht, gp, rb = rows("beta_levels"), rows("beta_horizons"), rows("gaps"), rows("rebuild")
    last = lv[-1] if lv else {}
    h60 = next((r for r in ht if r.get("horizon_s") == 60), {})
    perp = next((r for r in gp if r.get("gap") == "bn_perp − cb"), {})
    none = next((r for r in rb if r.get("conversion") == "none"), {})
    best = next((r for r in rb if r.get("conversion") == "live_beta_60s_median"), {})
    kpis = {"s3_beta_last_day_bp": last.get("median_bp"), "s3_usdt_usd": last.get("usdt_usd_median"), "s3_beta_share_60s_pct": None if not h60 else round(100 * h60["beta_share_of_btc_std"], 2),
            "s3_perp_premium_bp": perp.get("premium_bp"), "s3_rebuild_none_median_bp": none.get("median_abs_bp"), "s3_rebuild_best_median_bp": best.get("median_abs_bp"),
            "s3_rebuild_best_max_bp": best.get("max_abs_bp")}
    chk = []
    if lv:
        worst = max(abs(r.get("min_bp") or 0) for r in lv)
        chk.append({"area": "nowcast", "check": "USDT/USD within 30 bp of the dollar on every day (S3 de-peg guard)", "result": f"worst {worst:.1f} bp", "ok": worst < 30})
    return {"s3_gaps": gp, "s3_rebuild": rb, "s3_horizons": ht}, kpis, chk


def nowcast_s4_section(s4_root: Path) -> tuple[dict, dict, list[dict]]:
    """S4 step 1 of the nowcast plan (D-051): the static composite. Reads research/s4/*.csv written by
    `polymm-feeds s4`; never recomputes. Headline: RMSE vs the Chainlink print on the lockbox day for the
    Binance perp alone and for the composite, the skill with its band, the weights, the settlement rebuild."""
    import csv

    def rows(name):
        f = s4_root / f"{name}.csv"
        if not f.exists():
            return []
        out = []
        for r in csv.DictReader(f.open()):
            o = {}
            for k, v in r.items():
                try:
                    o[k] = round(float(v), 4) if v not in ("", None) else None
                except ValueError:
                    o[k] = v
            out.append(o)
        return out

    sc, rb, wt, vn = rows("scores"), rows("rebuild"), rows("weights"), rows("venues")
    if not sc:
        return {}, {}, []
    lock = [r for r in sc if r.get("fold") == "lockbox"]
    day = lock[0]["day"] if lock else None
    get = lambda rr, rung: next((r for r in rr if r.get("rung") == rung and r.get("day") == day), {})
    r0, r1, best = get(sc, "R0 perp mid, no lag"), get(sc, "R1 perp micro, lag"), get(sc, "R2s least squares, smoothed")
    tb, t1 = get(rb, "R2s least squares, smoothed"), get(rb, "R1 perp micro, lag")
    w = next((r for r in wt if r.get("day") == day and r.get("method") == "w_ls_smooth"), {})
    kpis = {"s4_lockbox": day, "s4_rmse_perp_bp": r1.get("rmse_bp"), "s4_rmse_perp_mid_bp": r0.get("rmse_bp"), "s4_rmse_comp_bp": best.get("rmse_bp"),
            "s4_skill_vs_perp": best.get("skill_vs_R1"), "s4_skill_vs_perp_lo": best.get("skill_vs_R1_lo"), "s4_skill_vs_perp_hi": best.get("skill_vs_R1_hi"),
            "s4_rmse_comp_c_30s": best.get("rmse_c_30s"), "s4_rmse_perp_c_30s": r1.get("rmse_c_30s"),
            "s4_rebuild_comp_max_bp": tb.get("max_abs_bp"), "s4_rebuild_perp_max_bp": t1.get("max_abs_bp"),
            "s4_w_cb": w.get("cb"), "s4_w_spot": w.get("bn_spot"), "s4_w_perps": None if not w else round((w.get("bn_perp") or 0) + (w.get("okx") or 0) + (w.get("bybit") or 0), 4)}
    chk = []
    tests = [r for r in sc if r.get("rung") == "R2s least squares, smoothed"]
    if tests:
        chk.append({"area": "nowcast", "check": "S4 composite beats the Binance perp vs Chainlink on every scored day (skill band above 0)",
                    "result": ", ".join(f"{r['day']}: {r['skill_vs_R1']:.2f} [{r['skill_vs_R1_lo']:.2f}, {r['skill_vs_R1_hi']:.2f}]" for r in tests),
                    "ok": all((r.get("skill_vs_R1_lo") or -1) > 0 for r in tests)})
    return {"s4_scores": sc, "s4_rebuild": rb, "s4_weights": wt, "s4_venues": vn}, kpis, chk


def nowcast_s5_section(s5_root: Path) -> tuple[dict, dict, list[dict]]:
    """S5 steps 2–4 of the nowcast plan (D-052): the nowcast in contract units, κ(h) against the book, and the
    simulator rerun. Reads research/s5/*.csv written by `polymm-feeds s5`; never recomputes. Headline on the
    lockbox day: κ(1 s) with its band, the book's catch-up on the model's move, the gap to the book, the Brier
    difference to the book; and rung 3's market-making edge (①+②+④, pessimistic) base vs the lead variant."""
    import csv

    def rows(name):
        f = s5_root / f"{name}.csv"
        if not f.exists():
            return []
        out = []
        for r in csv.DictReader(f.open()):
            o = {}
            for k, v in r.items():
                try:
                    o[k] = round(float(v), 4) if v not in ("", None) else None
                except ValueError:
                    o[k] = v
            out.append(o)
        return out

    kap, cu, gap, cal, lam, sim, dl = rows("kappa"), rows("catchup"), rows("book_gap"), rows("calibration"), rows("lambda"), rows("sim_rung3"), rows("delta_check")
    if not kap:
        return {}, {}, []
    day = next((r["day"] for r in lam if r.get("fold") == "lockbox"), kap[-1]["day"])
    k1 = next((r for r in kap if r["day"] == day and r["version"] == "b" and r["horizon"] == "1 s"), {})
    k5 = next((r for r in kap if r["day"] == day and r["version"] == "b" and r["horizon"] == "5 s"), {})
    c1 = next((r for r in cu if r["day"] == day and r.get("horizon_s") == 1.0), {})
    c10 = next((r for r in cu if r["day"] == day and r.get("horizon_s") == 10.0), {})
    g5 = next((r for r in gap if r["day"] == day and r["version"] == "b" and r["ttg"] == "> 5 min"), {})
    br = next((r for r in cal if r["day"] == day and r["version"] == "b" and r["ttg"] == "all"), {})
    d5 = next((r for r in dl if r["day"] == day and r["ttg"] == "> 5 min"), {})
    kpis = {"s5_lockbox": day, "s5_lambda": next((r["lambda"] for r in lam if r["day"] == day), None),
            "s5_kappa_1s": k1.get("kappa"), "s5_kappa_1s_lo": k1.get("kappa_lo"), "s5_kappa_1s_hi": k1.get("kappa_hi"), "s5_r2_oos_1s_pct": None if k1.get("r2_oos") is None else round(100 * k1["r2_oos"], 2),
            "s5_kappa_5s": k5.get("kappa"), "s5_catchup_1s": c1.get("slope"), "s5_catchup_10s": c10.get("slope"), "s5_lead_slope_1s": d5.get("slope"),
            "s5_gap_rms_c": g5.get("rms_gap_c"), "s5_gap_median_c": g5.get("median_abs_gap_c"), "s5_gap_beyond_half_spread_pct": None if not g5 else round(100 * g5["share_gap_beyond_half_spread"], 1),
            "s5_brier_diff": br.get("brier_diff"), "s5_brier_diff_lo": br.get("brier_diff_lo"), "s5_brier_diff_hi": br.get("brier_diff_hi")}
    chk = [{"area": "nowcast", "check": "S5 κ(1 s) band excludes 0 on every scored day (the book moves toward the nowcast at all)",
            "result": ", ".join(f"{r['day']}: {r['kappa']:.3f} [{r['kappa_lo']:.3f}, {r['kappa_hi']:.3f}]" for r in kap if r["version"] == "b" and r["horizon"] == "1 s"),
            "ok": all((r.get("kappa_lo") or -1) > 0 for r in kap if r["version"] == "b" and r["horizon"] == "1 s")}]
    if sim:
        pess = [r for r in sim if r["model"] == "pess"]
        days = sorted({r["date"] for r in pess})
        base = {r["date"]: r for r in pess if r["variant"] == "base"}
        lead = {r["date"]: r for r in pess if str(r["variant"]).startswith("lead")}
        if base and lead:
            # Why only the days that have a lead run: the lead's c is fitted on the days before, so the first
            # simulated day has none; comparing base over two days with lead over one would mix the days
            days = [d for d in days if d in lead and d in base]
            n = sum(base[d]["windows"] for d in days)
            kpis["s5_sim_days"] = ", ".join(days)
            kpis["s5_sim_base_mm_per_window"] = round(sum(base[d]["mm_edge"] for d in days) / n, 4)
            kpis["s5_sim_lead_mm_per_window"] = round(sum(lead[d]["mm_edge"] for d in days) / n, 4)
            kpis["s5_sim_lead_minus_base_per_window"] = round(sum(lead[d]["mm_minus_base_per_window"] * lead[d]["windows"] for d in days) / n, 4)
            kpis["s5_sim_base_c2_per_share_c"] = round(sum(base[d]["c2_adverse"] for d in days) / max(sum(base[d]["shares"] for d in days), 1e-9) * 100, 3)
            kpis["s5_sim_lead_c2_per_share_c"] = round(sum(lead[d]["c2_adverse"] for d in days) / max(sum(lead[d]["shares"] for d in days), 1e-9) * 100, 3)
            chk.append({"area": "nowcast", "check": "S5 step 4: rung 3 with the lead nowcast does not lose vs base on ①+②+④ (pessimistic fills, paired by window)",
                        "result": ", ".join(f"{d}: {lead[d]['mm_minus_base_per_window']:+.3f} ± {lead[d]['mm_minus_base_se'] or 0:.3f} $/window" for d in days if d in lead),
                        "ok": all(lead[d]["mm_minus_base_per_window"] + 2 * (lead[d]["mm_minus_base_se"] or 0) >= 0 for d in days if d in lead)})
    return {"s5_kappa": kap, "s5_catchup": cu, "s5_gap": gap, "s5_calibration": cal, "s5_sim": sim, "s5_lambda": lam}, kpis, chk


def build(repo: Path, out: Path, fair_root: Path, mk_root: Path, data_dirs: dict[str, Path], tests: bool = True,
          q_root: Path = Path("reports/queue"), rw_root: Path = Path("reports/rewards"), sim_root: Path = Path("reports/sim"), diag_root: Path = Path("reports/sim_diag")) -> dict:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    if not commit and (repo / "DEPLOYED_COMMIT").exists():
        # Why: the burst server gets `git archive HEAD` (no .git) plus this file (D-043, D-063)
        commit = (repo / "DEPLOYED_COMMIT").read_text().strip()[:7]
    fair_params = json.loads((fair_root / "fair_params.json").read_text()) if (fair_root / "fair_params.json").exists() else {}
    gate = json.loads((mk_root / "gate.json").read_text()) if (mk_root / "gate.json").exists() else {}
    coll = collection(data_dirs)
    day_dirs = sorted(p for p in fair_root.glob("20*-*-*") if p.is_dir())
    q_status, q_clean = quality(day_dirs)
    fair_scores = _records(fair_root / "table_headline.parquet",
                           ["family", "cand", "tau", "n", "n_clusters", "skill", "skill_se", "b", "b_se", "hit", "brier", "brier_mid"])
    t = run_tests(repo) if tests else {"passed": None, "failed": None, "summary": "not run"}

    def pick(rows, **kv):
        for r in rows:
            if all(r.get(k) == v for k, v in kv.items()):
                return r
        return {}

    f30 = pick(fair_scores, family="btc_15m", cand="x_fair", tau=30)
    s30 = pick(fair_scores, family="btc_15m", cand="x_stoikov", tau=30)
    curve = markout_curve(mk_root / "table_signature.parquet")
    h0 = pick(curve, family="btc_15m", ref="fair", tau=0)
    m1 = pick(curve, family="btc_15m", ref="fair", tau=1)
    m60 = pick(curve, family="btc_15m", ref="fair", tau=60)
    dec = _records(mk_root / "table_decision.parquet")
    keep_half = pick(dec, family="btc_15m", scorer="ridge", drop=0.5)
    all_fills = pick(dec, family="btc_15m", scorer="const", drop=0.0)
    checks = gate.get("checks", {})
    kpis = {
        "generated_at": now, "commit": commit,
        "data_through": max((r["date"] for r in coll), default=None),
        "days_recorded": len(coll), "gb_recorded": round(sum(r["gb"] for r in coll), 2),
        "book_rows_m": round(sum(r["book_events"] for r in coll) / 1e6, 1),
        "fills_analyzed": gate.get("fills_used"),
        "fair_test_days": ", ".join(fair_params.get("dates", [])[1:]),
        "fair_skill30_15m": f30.get("skill"), "fair_skill30_15m_se": f30.get("skill_se"),
        "stoikov_skill30_15m": s30.get("skill"),
        "fair_brier_15m": f30.get("brier"), "mid_brier_15m": f30.get("brier_mid"),
        "h_fair_15m_c": h0.get("mean_c"), "m1_fair_15m_c": m1.get("mean_c"), "m60_fair_15m_c": m60.get("mean_c"),
        "edge_all_15m_c": all_fills.get("edge_c"), "edge_keep_half_15m_c": keep_half.get("edge_c"),
        "gate_verdict": gate.get("verdict"), "gate_15m": gate.get("verdict_family", {}).get("btc_15m"),
        "tau_star_15m_s": gate.get("tau_star", {}).get("btc_15m"),
        "tests_passed": t["passed"], "tests_failed": t["failed"],
    }
    # checks: everything automated that can pass or fail, one row each
    chk = []
    for r in q_status:
        chk.append({"area": "data quality", "check": f"quality report {r['date']}", "result": f"{r['fail']} FAIL · {r['warn']} WARN · {r['pass']} PASS",
                    "ok": r["fail"] == 0})
    fs = fair_root / "summary.md"
    if fs.exists():
        txt = fs.read_text()
        if (m := re.search(r"reference: `(\{.*?\})`", txt)):
            ref = ast.literal_eval(m[1])  # a dict literal in our own summary file
            chk += [
                {"area": "fair value", "check": "15m strike chain: finalPrice(k) = priceToBeat(k+1)", "result": f"{ref['chain_pairs'] - ref['chain_mismatch']} of {ref['chain_pairs']}", "ok": ref["chain_mismatch"] == 0},
                {"area": "fair value", "check": "Up iff final ≥ strike", "result": f"{ref['rule_checked'] - ref['rule_mismatch']} of {ref['rule_checked']}", "ok": ref["rule_mismatch"] == 0},
                {"area": "fair value", "check": "Gamma outcome = our recorded resolution", "result": f"{ref['ws_resolutions_compared'] - ref['ws_resolution_mismatch']} of {ref['ws_resolutions_compared']}", "ok": ref["ws_resolution_mismatch"] == 0},
                {"area": "fair value", "check": "ladder strikes parsed", "result": f"{ref['ladder_markets'] - ref['ladder_strike_missing']} of {ref['ladder_markets']}", "ok": ref["ladder_strike_missing"] == 0},
            ]
        chk.append({"area": "fair value", "check": "no input received after t (lookahead)", "result": "asserted on every row", "ok": "inputs " in txt})
    for d, c in sorted(checks.items()):
        chk.append({"area": "adverse selection", "check": f"fills {d}: trade side consistent with the book", "result": f"{c.get('sign_ok', 0) * 100:.1f} %", "ok": c.get("sign_ok", 0) >= 0.95})
    q_data, q_kpis, q_chk = queue_section(q_root)
    kpis.update(q_kpis)
    chk += q_chk
    r_data, r_kpis, r_chk = rewards_section(rw_root)
    kpis.update(r_kpis)
    chk += r_chk
    s_data, s_kpis, s_chk = sim_section(sim_root)
    kpis.update(s_kpis)
    chk += s_chk
    # Why prefer `<diag_root>_ev`: D-038's diagnosis ran on the event stream the simulator now uses; the
    # older one (1 s stream, 4 days) stays on disk for research/strategy_diagnosis.md but is no longer current.
    diag_ev = diag_root.parent / (diag_root.name + "_ev")
    g_data, g_kpis, _ = diag_section(diag_ev if (diag_ev / "table_oracles.parquet").exists() else diag_root)
    kpis.update(g_kpis)
    ab_data, ab_kpis, _ = fair_ab_section({"sim": sim_root, "sim_sec": sim_root.parent / "sim_sec", "sim_ev": sim_root.parent / "sim_ev"},
                                          {"sim_diag": diag_root, "sim_diag_ev": diag_root.parent / "sim_diag_ev"})
    kpis.update(ab_kpis)
    kpis.update(mm_benchmark(sim_root))
    n_data, n_kpis, n_chk = nowcast_s0_section(repo / "research" / "s0")
    kpis.update(n_kpis)
    chk += n_chk
    s1_data, s1_kpis, s1_chk = nowcast_s1_section(repo / "research" / "s1")
    kpis.update(s1_kpis)
    chk += s1_chk
    s2_data, s2_kpis, s2_chk = nowcast_s2_section(repo / "research" / "s2")
    kpis.update(s2_kpis)
    chk += s2_chk
    s3_data, s3_kpis, s3_chk = nowcast_s3_section(repo / "research" / "s3")
    kpis.update(s3_kpis)
    chk += s3_chk
    s4_data, s4_kpis, s4_chk = nowcast_s4_section(repo / "research" / "s4")
    kpis.update(s4_kpis)
    chk += s4_chk
    s5_data, s5_kpis, s5_chk = nowcast_s5_section(repo / "research" / "s5")
    kpis.update(s5_kpis)
    chk += s5_chk
    rec = recorder_health(data_dirs)
    chk += recorder_checks(rec)
    chk.append({"area": "code", "check": "test suite", "result": t["summary"], "ok": bool(t["passed"]) and not t["failed"]})
    # Result cards (src/polymm/cards.py): every stage's own card.py, found by discovery; the previous
    # build is the fallback for a card whose builder fails, and the base of the change log.
    prev = dashboard_log.previous(repo, fallback=out)
    cards, c_chk = collect_cards(repo, (prev or {}).get("cards"))
    chk += c_chk
    decs = dashboard_log.decisions(repo / "docs" / "DECISIONS.md")
    cur = [c for c in cards if c["status"] in ("current", "partial")]
    # Why the newest current card as the headline: the header must say what the latest result is,
    # not a fixed sentence about one stage that goes stale when the research moves on.
    head = max(cur, key=lambda c: (c["as_of"], -c["order"]), default={})
    kpis.update({"cards_current": len(cur), "cards_total": len(cards),
                 "headline": head.get("verdict"), "headline_title": head.get("title"), "headline_card": head.get("id"),
                 "headline_as_of": head.get("as_of"), "headline_decision": head.get("decision"),
                 "last_decision": decs[0]["id"] if decs else None, "last_decision_date": decs[0]["date"] if decs else None,
                 "checks_failing": sum(1 for c in chk if not c.get("ok")), "checks_total": len(chk)})
    # history: one snapshot per data date (a rerun on the same data replaces it). Why in dashboard_log/:
    # it is tracked in git there; reports/ is not (the first run migrates the old file).
    hist_path = repo / dashboard_log.LOG_DIR / "history.json"
    old_hist = out.parent / "history.json"
    src = hist_path if hist_path.exists() else old_hist
    hist = json.loads(src.read_text()) if src.exists() else []
    snap = {k: kpis[k] for k in ("data_through", "generated_at", "days_recorded", "fills_analyzed", "fair_skill30_15m",
                                 "fair_brier_15m", "m1_fair_15m_c", "edge_keep_half_15m_c", "tests_passed")}
    hist = [h for h in hist if h.get("data_through") != snap["data_through"]] + [snap]
    hist.sort(key=lambda h: h.get("data_through") or "")
    data = {
        "kpis": [kpis],
        "collection": coll,
        "quality": q_status,
        "clean": q_clean,
        "fair_scores": fair_scores,
        "fair_minute": _records(fair_root / "table_by_minute_15m.parquet", ["cand", "min_b", "tau", "n", "skill", "skill_se", "hit"]),
        "fair_w": _records(fair_root / "table_w_hat.parquet", ["family", "min_b", "absd_b", "hte_b", "tau", "w_hat", "w_se", "n"]),
        "fair_calib": _records(fair_root / "table_calibration_15m.parquet", ["col", "bin", "pred", "obs", "n", "brier"]),
        "markout_curve": curve,
        "markout_days": _records(mk_root / "table_gate_unconditional.parquet",
                                 ["family", "scope", "tau", "n", "h_fair", "M", "M_se", "M_reb", "M_reb_se", "M60", "M60_se", "M60_reb", "M60_reb_se"]),
        "model_metrics": _records(mk_root / "table_model_metrics.parquet"),
        "decision": [r for r in dec if r["family"] == "btc_15m"],
        "gate": [{"family": f, "verdict": v, "tau_star_s": gate.get("tau_star", {}).get(f),
                  "reasons": " | ".join(x for x in gate.get("verdict_why", []) if f in x)} for f, v in gate.get("verdict_family", {}).items()],
        "checks": chk,
        "cards": cards,
        "decisions": decs,
        "recorder": rec,
        "history": hist,
        **q_data,
        **ab_data,
        **r_data,
        **s_data,
        **g_data,
        **n_data,
        **s1_data,
        **s2_data,
        **s3_data,
        **s4_data,
        **s5_data,
    }
    data["changes"] = dashboard_log.record(repo, data, prev)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, default=str))
    tmp.replace(out)
    hist_path.parent.mkdir(exist_ok=True)
    hist_path.write_text(json.dumps(hist, indent=1))
    dashboard_log.store(repo, data)
    return data
