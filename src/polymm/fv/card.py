"""Dashboard cards for the fair-value harness (D-054, D-060): one ladder card across every judged
run, plus one card per run. Reads only `reports/fv/<run>/` (written by `polymm-fv judge`).

Why one card per run, found by globbing: each harness run is a rung of the feature ladder; a new
run (the next feature batch) then shows up on the dashboard by itself the next time
`polymm dashboard` runs, and the ladder table puts it next to the earlier rungs.
"""
from __future__ import annotations

import json
from pathlib import Path

from polymm.cards import chart, file_date, kpi, read_csv, table
from polymm.fv import config as C

TAB, ORDER = "Fair-value forecast", 10
QUOTE_H = (0.25, 1.0)
NOTES = {"gap": "research/fv_gap.md", "gap_split": "research/fv_gap_split.md", "bands": "research/fv_bands_reading.md",
         "bands_bend": "research/fv_bend_reading.md", "perp_bands_bend": "research/fv_perp_reading.md", "spot_bands_bend_1114": "research/fv_perp_reading.md",
         "perp_base9": "research/fv_composite.md", "perp_base9_jc": "research/fv_composite.md", "comp_eq": "research/fv_composite.md", "comp_prec": "research/fv_composite.md", "comp_bnokx": "research/fv_composite.md"}
# Why the source decides the status (D-066, D-071): the harness's BTC series is the frozen C.BTC_SOURCE (the perp from
# 2026-11-25, the equal-weight composite from 2026-11-26); a run on another series is kept on the ladder as the record it
# was, marked superseded with the decision that replaced it, and never named as the best rung.
CURRENT_SOURCE = C.BTC_SOURCE
CURRENT_DECISION = {"perp": "D-066", "composite": "D-071"}.get(CURRENT_SOURCE, "D-066")
SUPERSEDED_BY = {"spot": "D-066", "perp": "D-071"}  # the decision that retired each older source


def _tag(R: dict) -> str:
    if R["current"]:
        return ""
    return f" (superseded by the {CURRENT_SOURCE} runs, {SUPERSEDED_BY.get(R['source'], CURRENT_DECISION)})"


def _runs(root: Path) -> list[Path]:
    # Why skip smoke*: the smoke run checks the pipeline on two days; its numbers are not a result.
    return sorted(p for p in root.glob("*") if (p / "run.json").exists() and (p / "d14_model.csv").exists()
                  and not p.name.startswith("smoke"))


def _pick(rows: list[dict], **kv) -> dict:
    return next((r for r in rows if all(r.get(k) == v for k, v in kv.items())), {})


def _run(p: Path) -> dict:
    run = json.loads((p / "run.json").read_text())
    d14 = read_csv(p / "d14_model.csv")
    dk = read_csv(p / "d14_kalman.csv") if (p / "d14_kalman.csv").exists() else []
    dt = read_csv(p / "d14_theo.csv") if (p / "d14_theo.csv").exists() else []
    folds = read_csv(p / "folds.csv")
    curves = read_csv(p / "curves.csv")
    days = run.get("days", [])
    # runs before D-066 have no btc_source key and were built from the spot
    source = run.get("btc_source") or run.get("config", {}).get("BTC_SOURCE", "spot")
    return {"name": p.name, "path": p, "run": run, "feats": run.get("feats", []), "days": days, "d14": d14, "dk": dk, "dt": dt, "source": source,
            "current": source == CURRENT_SOURCE,
            "folds": folds, "curves": curves, "as_of": file_date(p / "summary.csv", p / "d14_model.csv"),
            "period": f"{len(days)} days, {days[0]} → {days[-1][5:]}, {len(folds)} walk-forward folds" if days else ""}


def _gain(R: dict, bench: str, h: float, block: str = "all") -> dict:
    return _pick(R["d14"], bench=bench, block=block, h=h)


def _beta_curve(R: dict, feat: str) -> list[list[float]]:
    """Mean and fold sd of β(h) for the scored weighting (C.SCORED_WEIGHTING), the same numbers as the note's §2."""
    rows = [r for r in R["curves"] if r["weighting"] == C.SCORED_WEIGHTING and r["feat"] == feat]
    out = []
    for h in sorted({r["h"] for r in rows}):
        b = [r["beta"] for r in rows if r["h"] == h and r["beta"] is not None]
        if not b:
            continue
        m = sum(b) / len(b)
        sd = (sum((x - m) ** 2 for x in b) / (len(b) - 1)) ** 0.5 if len(b) > 1 else 0.0
        out.append([h, m, m - sd, m + sd])
    return out


def _vs_zero_series(rows: list[dict], name: str) -> dict:
    """Paired RMS-error gain over the zero forecast by horizon, ±2 SE (positive = better than 'no move')."""
    pts = [[r["h"], r["mean"], r["mean"] - 2 * (r["se"] or 0), r["mean"] + 2 * (r["se"] or 0)]
           for r in sorted(rows, key=lambda r: r["h"]) if r.get("bench") == "zero" and r.get("block") == "all"]
    return {"name": name, "points": pts}


def run_card(R: dict) -> dict:
    z25, z1 = _gain(R, "zero", 0.25), _gain(R, "zero", 1.0)
    k25, k1 = _gain(R, "kalman", 0.25), _gain(R, "kalman", 1.0)
    feats = ", ".join(R["feats"])
    plateaus = {f: [r.get(f"plateau_{f}") for r in R["folds"] if r.get(f"plateau_{f}") is not None] for f in R["feats"]}
    t50 = {f: [r.get(f"t50_{f}") for r in R["folds"] if r.get(f"t50_{f}") is not None] for f in R["feats"]}
    def msd(xs: list[float]) -> tuple:
        # Why mean ± fold sd: the same summary D-060 quotes (plateau 0.106 ± 0.058), so the card and the decision agree.
        if not xs:
            return None, None
        m = sum(xs) / len(xs)
        return m, ((sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5 if len(xs) > 1 else None)
    beats_k = (k1.get("mean") or 0) > 0 and (k1.get("wins") or 0) >= (k1.get("sign_threshold") or 99)
    verdict = (f"BTC from the {'perp composite' if R['source'] == 'composite' else 'Binance ' + R['source']}{_tag(R)}: features [{feats}] beat the no-move forecast at 1 s by {z1.get('mean', 0):+.3f} ¢ RMS "
               f"({z1.get('wins')}/{z1.get('n')} folds, t = {z1.get('t', 0):.1f}) and "
               f"{'beat' if beats_k else 'lose to'} the Kalman benchmark by {abs(k1.get('mean') or 0):.3f} ¢ "
               f"({k1.get('wins')}/{k1.get('n')} folds won).")
    kp = [kpi("vs no-move, 0.25 s", z25.get("mean"), "¢", "signed3", se=z25.get("se"), tone="good" if (z25.get("t") or 0) >= 2 else "neutral", note=f"t = {z25.get('t', 0):.1f}"),
          kpi("vs no-move, 1 s", z1.get("mean"), "¢", "signed3", se=z1.get("se"), tone="good" if (z1.get("t") or 0) >= 2 else "neutral", note=f"t = {z1.get('t', 0):.1f}"),
          kpi("vs Kalman, 0.25 s", k25.get("mean"), "¢", "signed3", se=k25.get("se"), tone="good" if (k25.get("mean") or 0) > 0 else "bad", note=f"{k25.get('wins')}/{k25.get('n')} folds won"),
          kpi("vs Kalman, 1 s", k1.get("mean"), "¢", "signed3", se=k1.get("se"), tone="good" if (k1.get("mean") or 0) > 0 else "bad", note=f"{k1.get('wins')}/{k1.get('n')} folds won")]
    for f in R["feats"]:
        pm, psd = msd(plateaus[f])
        tm, _ = msd(t50[f])
        kp.append(kpi(f"plateau β({f})", pm, "", "f3", se=psd, note=f"± fold sd; half-time {tm or 0:.2f} s"))
    charts = [chart("Error improvement over the no-move forecast, by horizon", "line",
                    [_vs_zero_series(R["d14"], f"linear core ({C.SCORED_WEIGHTING[:2]})"), _vs_zero_series(R["dk"], "Kalman benchmark"), _vs_zero_series(R["dt"], "theo (π = 1)")],
                    "horizon h (s)", "RMS gain vs no-move (¢)", x_log=True,
                    note="Paired by test day, band = ±2 SE. Above zero = better than assuming the mid does not move."),
              chart("Fitted response curve β(h)", "line", [{"name": f, "points": _beta_curve(R, f)} for f in R["feats"]],
                    "horizon h (s)", "β (share of the feature that shows up in the mid)", x_log=True,
                    note=f"Mean over walk-forward folds, band = fold sd, scored weighting {C.SCORED_WEIGHTING[:2]} (D-062).")]
    acc = [r for r in R["d14"] if r.get("block") in ("all", "jump") and r.get("h") in QUOTE_H]
    tables = [table("Acceptance test (D14) at the quote horizons", [("bench", "vs"), ("block", "rows"), ("h", "h (s)", "f2"), ("wins", "folds won", "int"),
                                                                    ("n", "folds", "int"), ("mean", "gain ¢", "signed3"), ("t", "t", "f1"), ("tier", "tier", "text")], acc,
                    note="Positive gain = the linear core has the smaller RMS cent error. Tiers: clearly t ≥ 3.6, marginal t ≥ 2.0.")]
    return {"id": f"fv-run-{R['name'].replace('_', '-')}", "tab": TAB, "order": ORDER + 1, "title": f"Harness run · {R['name']} · features [{feats}] · BTC {R['source']}",
            "status": "current" if R["current"] else "superseded",
            "decision": CURRENT_DECISION if R["current"] else SUPERSEDED_BY.get(R["source"], "D-060"), "as_of": R["as_of"], "period": R["period"], "verdict": verdict,
            "source": NOTES.get(R["name"], f"reports/fv/{R['name']}/"), "kpis": kp, "charts": charts, "tables": tables}


def ladder_card(runs: list[dict]) -> dict:
    rows = []
    for R in runs:
        z25, z1, k25, k1 = _gain(R, "zero", 0.25), _gain(R, "zero", 1.0), _gain(R, "kalman", 0.25), _gain(R, "kalman", 1.0)
        rows.append({"run": R["name"], "feats": ", ".join(R["feats"]), "source": R["source"] + ("" if R["current"] else " (superseded)"), "as_of": R["as_of"],
                     "days": f"{R['days'][0][5:]} → {R['days'][-1][5:]}" if R["days"] else "", "folds": len(R["folds"]),
                     "z25": z25.get("mean"), "z1": z1.get("mean"), "z1_t": z1.get("t"), "k25": k25.get("mean"), "k1": k1.get("mean"),
                     "k1_wins": f"{k1.get('wins')}/{k1.get('n')}"})
    # Why only current runs compete for "best": gains on different BTC series and different days are not one ladder (D-066)
    cur = [R for R in runs if R["current"]] or runs
    cur_rows = [r for r, R in zip(rows, runs) if R in cur]
    best = max(cur_rows, key=lambda r: r["k1"] if r["k1"] is not None else -9)
    kal = _pick(cur[-1]["dk"], bench="zero", block="all", h=1.0)
    verdict = (f"{len(rows)} judged run{'s' if len(rows) != 1 else ''} ({len(cur_rows)} on the Binance {CURRENT_SOURCE}, the BTC source since D-066); "
               f"the best against the Kalman benchmark at 1 s is '{best['run']}' at {best['k1']:+.3f} ¢ — {'ahead of' if best['k1'] > 0 else 'still behind'} it. "
               f"The Kalman itself beats no-move by {kal.get('mean', 0):+.3f} ¢ at 1 s on those days.")
    return {"id": "fv-ladder", "tab": TAB, "order": ORDER, "title": "Feature ladder: every harness run against the benchmarks",
            "status": "current", "decision": "D-066", "as_of": max(r["as_of"] for r in rows), "period": cur[-1]["period"],
            "verdict": verdict, "source": "research/fv_architecture.md",
            "kpis": [kpi("runs judged", len(rows), fmt="int"),
                     kpi("best vs Kalman, 1 s", best["k1"], "¢", "signed3", tone="good" if best["k1"] > 0 else "bad", note=best["run"]),
                     kpi("Kalman vs no-move, 1 s", kal.get("mean"), "¢", "signed3", se=kal.get("se"), note="the benchmark to beat")],
            "tables": [table("Ladder (RMS cent gain; positive = the run is better)",
                             [("run", "run", "text"), ("feats", "features", "text"), ("source", "BTC source", "text"), ("days", "days", "text"), ("as_of", "run on", "text"), ("folds", "folds", "int"),
                              ("z25", "vs no-move 0.25 s", "signed3"), ("z1", "vs no-move 1 s", "signed3"), ("z1_t", "t", "f1"),
                              ("k25", "vs Kalman 0.25 s", "signed3"), ("k1", "vs Kalman 1 s", "signed3"), ("k1_wins", "folds won vs Kalman", "text")], rows)],
            "next": f"Latest rung '{cur_rows[-1]['run']}'; the Kalman stays the benchmark to beat (D-060). Reading of the latest run: {NOTES.get(cur_rows[-1]['run'], 'reports/fv/' + cur_rows[-1]['run'] + '/')}."}


def build(repo: Path) -> list[dict]:
    runs = [_run(p) for p in _runs(repo / "reports" / "fv")]
    if not runs:
        return []
    runs.sort(key=lambda R: (R["as_of"], R["name"]))
    return [ladder_card(runs)] + [run_card(R) for R in runs]
