"""E18: tables and plots of one judge run → reports/fv/<name>/ (CSV, PNG, md) and research/fv_<name>.md (+ PNGs in research/fv/).

The research note is the review surface: headline numbers against the predictions in research/fv_gap_feature.md,
the curve with its error bars, the D13 and D14 tables, the breakdowns, the leakage tests, the config hash.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import matplotlib
import numpy as np
import polars as pl

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from . import config as C

COLORS = {"zero": "#8a8a8a", "theo": "#e08a1e", "kalman": "#2b6cb0", "model": "#1f8a4c", "W1": "#b07cc6", "W2": "#c6a37c", "W3": "#c6a37c", "free": "#1f8a4c"}
# Why a map: each rung of the feature ladder was pre-registered in its own note; the report must point at the right one.
PREDICTIONS = {"gap": "research/fv_gap_feature.md §1", "gap_split": "research/fv_gap_feature.md §3.4", "bands": "research/fv_gap_synthesis.md §7"}
LABELS = {"zero": "(a) zero", "theo": "(b) theo", "kalman": "(c) Kalman", "model": "linear core (W2)", "W1": "W1 no weights", "W2": "W2 horizon weights", "W3": "W3 horizon weights + Huber"}


def _md(df: pl.DataFrame, floatfmt: str = "{:.4f}") -> str:
    cols = df.columns
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.iter_rows():
        cells = []
        for v in row:
            if isinstance(v, float):
                cells.append("nan" if not np.isfinite(v) else floatfmt.format(v))
            else:
                cells.append(str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _mean_curve(curves: pl.DataFrame, weighting: str, feat: str) -> tuple[np.ndarray, np.ndarray]:
    c = curves.filter((pl.col("weighting") == weighting) & (pl.col("feat") == feat)).group_by("h").agg(pl.col("beta").mean().alias("m"), pl.col("beta").std().alias("s")).sort("h")
    return c["m"].to_numpy(), c["s"].fill_null(0.0).to_numpy()


def plot_curves(R: dict, out: Path) -> None:
    feats = R["feats"]
    hs = np.asarray(C.HORIZONS_S)
    ncol = min(len(feats), 4)  # Why: seven band columns in one row would be 45 inches wide; wrap at four
    nrow = (len(feats) + ncol - 1) // ncol
    fig, axes = plt.subplots(nrow, ncol, figsize=(6.5 * ncol, 4.6 * nrow), squeeze=False)
    for ax in axes.ravel()[len(feats):]:
        ax.set_visible(False)
    for ax, feat in zip(axes.ravel(), feats):
        for w, col, lab in (("W1_none", COLORS["W1"], "W1 none"), ("W2_horizon", COLORS["W2"], "W2 1/σ_h²"), ("W3_horizon_huber", COLORS["model"], "W3 1/σ_h² + Huber")):
            m, s = _mean_curve(R["curves"], w, feat)
            ax.plot(hs, m, "-", color=col, lw=2 if w == C.SCORED_WEIGHTING else 1.4, label=lab)
            if w == C.SCORED_WEIGHTING:
                ax.fill_between(hs, m - s, m + s, color=col, alpha=0.15, lw=0)
        m, s = _mean_curve(R["curves"], "free", feat)
        ax.errorbar(hs, m, yerr=s, fmt="o", color="#222", ms=4, capsize=2, label="free per-horizon fit")
        ax.axhline(0, color="#999", lw=0.6)
        ax.set_xscale("log"); ax.set_xlabel("horizon h (s)"); ax.set_ylabel(f"β(h): response to one unit of {feat}")
        ax.set_title(f"{feat}: impulse-response curve, mean over {len(R['folds'])} folds, band = fold sd ({C.SCORED_WEIGHTING[:2]})")
        ax.legend(fontsize=8, loc="upper left"); ax.grid(alpha=0.25)
    fig.tight_layout(); fig.savefig(out, dpi=130); plt.close(fig)


def plot_errors(R: dict, out: Path) -> None:
    summ = R["summary"].filter((pl.col("metric") == "cent_rmse") & (pl.col("block") == "all"))
    hs = np.asarray(C.HORIZONS_S)
    fig, ax = plt.subplots(1, 2, figsize=(12.5, 4.6))
    for cand in ("zero", "theo", "kalman", "model"):
        c = summ.filter(pl.col("cand") == cand).sort("h")
        ax[0].plot(c["h"], c["mean"], "o-", color=COLORS[cand], ms=4, lw=1.6, label=LABELS[cand])
    ax[0].set_xscale("log"); ax[0].set_yscale("log"); ax[0].set_xlabel("horizon h (s)"); ax[0].set_ylabel("RMS cent error of the forecast mid")
    ax[0].set_title("cent error by horizon, all scored rows"); ax[0].legend(fontsize=8); ax[0].grid(alpha=0.25)
    for cand in ("kalman", "model"):
        d = R["d14_" + ("model" if cand == "model" else "kalman")].filter((pl.col("bench") == "zero") & (pl.col("block") == "all")).sort("h")
        ax[1].errorbar(d["h"], d["mean"], yerr=d["sd"], fmt="o-", color=COLORS[cand], ms=4, lw=1.6, capsize=2, label=f"{LABELS[cand]} minus zero")
    ax[1].axhline(0, color="#999", lw=0.8)
    ax[1].set_xscale("log"); ax[1].set_xlabel("horizon h (s)"); ax[1].set_ylabel("gain in RMS cents vs the zero forecast (+ = better)")
    ax[1].set_title("paired gain per horizon, bars = sd across test days"); ax[1].legend(fontsize=8); ax[1].grid(alpha=0.25)
    fig.tight_layout(); fig.savefig(out, dpi=130); plt.close(fig)


def plot_folds(R: dict, out: Path) -> None:
    from .judge import paired_gains
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.4))
    for ax, h in zip(axes, C.QUOTE_HORIZONS_S):
        gz = paired_gains(R["rows"], "model", "zero", "all").filter(pl.col("h") == h).sort("day")
        gk = paired_gains(R["rows"], "model", "kalman", "all").filter(pl.col("h") == h).sort("day")
        days = gz["day"].to_list()
        xi = np.arange(len(days))
        ax.bar(xi - 0.2, gz["gain"], 0.4, color=COLORS["model"], label="vs zero")
        ax.bar(xi + 0.2, gk["gain"], 0.4, color=COLORS["kalman"], label="vs Kalman")
        for i, d in enumerate(days):
            if d in R["jump_days"]:
                ax.annotate("jump day", (i, 0), xytext=(0, -18), textcoords="offset points", ha="center", fontsize=7, color="#b00")
        ax.axhline(0, color="#666", lw=0.8)
        ax.set_xticks(xi); ax.set_xticklabels([d[5:] for d in days], rotation=45, fontsize=8)
        ax.set_title(f"h = {h} s: gain of the linear core per test day (RMS cents)"); ax.set_ylabel("gain (+ = model better)"); ax.legend(fontsize=8); ax.grid(axis="y", alpha=0.25)
    fig.tight_layout(); fig.savefig(out, dpi=130); plt.close(fig)


def plot_breakdown(R: dict, out: Path) -> None:
    from .judge import paired_gains
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.4))
    groups = (("tau:", "time to expiry"), ("sess:", "session (UTC)"), ("move:", "|1 s BTC move|"))
    for ax, (prefix, title) in zip(axes, groups):
        blocks = sorted({b for b in R["rows"]["block"].unique().to_list() if b.startswith(prefix)}, key=lambda b: R["rows"].filter(pl.col("block") == b)["block"].first())
        if prefix == "move:":
            blocks = [b for b in [f"move:{C.MOVE_BUCKETS_BP[i]}-{'inf' if np.isinf(C.MOVE_BUCKETS_BP[i + 1]) else C.MOVE_BUCKETS_BP[i + 1]}bp" for i in range(len(C.MOVE_BUCKETS_BP) - 1)] if b in blocks]
        if prefix == "tau:":
            blocks = [b for b in [f"tau:{a}-{c}s" for a, c in C.TAU_BUCKETS_S] if b in blocks]
        if prefix == "sess:":
            blocks = [b for b in [f"sess:{n}" for n, _, _ in C.SESSIONS_UTC] if b in blocks]
        xi = np.arange(len(blocks))
        for k, (h, off) in enumerate(zip(C.QUOTE_HORIZONS_S, (-0.2, 0.2))):
            means, sds = [], []
            for b in blocks:
                g = paired_gains(R["rows"], "model", "zero", b).filter(pl.col("h") == h)["gain"].to_numpy()
                means.append(g.mean() if len(g) else np.nan); sds.append(g.std(ddof=1) if len(g) > 1 else 0)
            ax.bar(xi + off, means, 0.4, yerr=sds, capsize=2, color=[COLORS["model"], COLORS["kalman"]][k], label=f"h = {h} s")
        ax.axhline(0, color="#666", lw=0.8)
        ax.set_xticks(xi); ax.set_xticklabels([b.split(":", 1)[1] for b in blocks], fontsize=8)
        ax.set_title(f"gain vs zero by {title}"); ax.set_ylabel("RMS cents, + = model better"); ax.legend(fontsize=8); ax.grid(axis="y", alpha=0.25)
    fig.tight_layout(); fig.savefig(out, dpi=130); plt.close(fig)


def write_report(R: dict, out_dir: Path, research_md: Path, png_dir: Path, name: str, leak: pl.DataFrame | None = None) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True); png_dir.mkdir(parents=True, exist_ok=True)
    R["rows"].write_csv(out_dir / "rows.csv"); R["curves"].write_csv(out_dir / "curves.csv"); R["summary"].write_csv(out_dir / "summary.csv")
    for k in ("d13", "d14_model", "d14_kalman", "d14_theo", "d13_errors"):
        R[k].write_csv(out_dir / f"{k}.csv")
    pl.DataFrame([{"day": d, **s} for d, s in R["summaries"].items()]).write_csv(out_dir / "days.csv")
    folds = pl.DataFrame([{"fold": f["fold"], "test_day": f["test_day"], "n_train": f["n_train"], "lam_scored": f["fits"][C.SCORED_WEIGHTING]["lam"],
                           "kalman_kappa": f["kalman"][0], "kalman_gain": f["kalman"][1], "kalman_pass": f["kalman"][2],
                           **{f"plateau_{ft}": float(f["fits"][C.SCORED_WEIGHTING]["plateau"][j]) for j, ft in enumerate(R["feats"])},
                           **{f"t50_{ft}": float(f["fits"][C.SCORED_WEIGHTING]["half_time"][j]) for j, ft in enumerate(R["feats"])}} for f in R["folds"]])
    folds.write_csv(out_dir / "folds.csv")
    if leak is not None:
        leak.write_csv(out_dir / "leakage.csv")
    with open(out_dir / "run.json", "w") as f:
        json.dump({"config_hash": R["config_hash"], "btc_source": C.BTC_SOURCE, "days": R["days"], "feats": R["feats"], "jump_days": R["jump_days"],
                   "config": {k: str(v) for k, v in C.frozen().items()}}, f, indent=1)
    plots = {"curves": plot_curves, "errors": plot_errors, "folds": plot_folds, "breakdown": plot_breakdown}
    for pname, fn in plots.items():
        fn(R, out_dir / f"{pname}.png")
        shutil.copy(out_dir / f"{pname}.png", png_dir / f"{name}_{pname}.png")

    # ---- the note ----
    rel = Path(png_dir.name)
    summ = R["summary"]
    n_folds = len(R["folds"])
    md = [f"# Fair-value harness, phase 1 run: features {R['feats']}", "",
          f"> Generated by `polymm-fv judge` on {C.FREEZE_DATE}; config hash `{R['config_hash']}`; BTC source `{C.BTC_SOURCE}` (D-066); days {R['days'][0]} → {R['days'][-1]} "
          f"({len(R['days'])} days, {n_folds} walk-forward folds, min {C.MIN_TRAIN_DAYS} training days); jump days {R['jump_days']}. "
          f"Tables and CSVs under `{out_dir}`. Predictions to compare with: `{PREDICTIONS.get(name, 'research/fv_gap_feature.md §1')}`.", ""]

    md += ["## 1. Headline: RMS cent error at the quote horizons, mean over test days", ""]
    head = summ.filter((pl.col("metric") == "cent_rmse") & (pl.col("block") == "all") & pl.col("h").is_in(list(C.QUOTE_HORIZONS_S)))
    md += [_md(head.pivot(on="cand", index="h", values="mean").select(["h"] + [c for c in ("zero", "theo", "kalman", "model", "W1", "W3") if c in head["cand"].unique().to_list()])), ""]
    md += ["Same, on jump rows (|1 s BTC move| ≥ 1 bp):", ""]
    hj = summ.filter((pl.col("metric") == "cent_rmse") & (pl.col("block") == "jump") & pl.col("h").is_in(list(C.QUOTE_HORIZONS_S)))
    md += [_md(hj.pivot(on="cand", index="h", values="mean").select(["h"] + [c for c in ("zero", "theo", "kalman", "model") if c in hj["cand"].unique().to_list()])), ""]
    md += ["Mean absolute cent error (shown, not scored: it rewards the tick floor):", ""]
    hm = summ.filter((pl.col("metric") == "cent_mae") & (pl.col("block") == "all") & pl.col("h").is_in(list(C.QUOTE_HORIZONS_S)))
    md += [_md(hm.pivot(on="cand", index="h", values="mean").select(["h"] + [c for c in ("zero", "theo", "kalman", "model") if c in hm["cand"].unique().to_list()])), ""]

    md += ["## 2. The curve", "", f"![curves]({rel}/{name}_curves.png)", ""]
    c3 = R["curves"].filter(pl.col("weighting") == C.SCORED_WEIGHTING).group_by(["feat", "h"]).agg(pl.col("beta").mean().alias("beta"), pl.col("beta").std().alias("fold_sd")).sort("feat", "h")
    md += [_md(c3), ""]
    md += [_md(folds.select([c for c in folds.columns if c.startswith(("fold", "test_day", "lam", "plateau", "t50"))]), "{:.3f}"), ""]

    md += ["## 3. D14 acceptance: the linear core against each benchmark (RMS cents, paired by test day)", "",
           f"Sign threshold for {n_folds} folds: {C.sign_threshold(n_folds)} wins; tiers: clearly t ≥ {C.T_CLEAR:.1f}, marginal t ≥ {C.T_MARGINAL}; jump-day hold-out = mean gain on the jump-day folds ≥ −SE.", ""]
    d14 = R["d14_model"].select("bench", "block", "h", "n", "wins", "mean", "sd", "t", "tier", "jump_days_n", "jump_days_mean", "jump_days_ok")
    md += [_md(d14.filter(pl.col("h").is_in(list(C.QUOTE_HORIZONS_S) + [5.0, 60.0]))), ""]
    md += ["Kalman against zero and theo:", "", _md(R["d14_kalman"].filter((pl.col("block") == "all") & pl.col("h").is_in(list(C.QUOTE_HORIZONS_S))).select("bench", "h", "n", "wins", "mean", "sd", "t", "tier")), ""]
    md += [f"![errors]({rel}/{name}_errors.png)", "", f"![folds]({rel}/{name}_folds.png)", ""]

    md += ["## 4. D13 loss-weighting check", "", "β at the quote horizons under the three weightings; pass = |Δ vs W2| ≤ fold sd of W2.", "", _md(R["d13"]), "",
           f"Out-of-sample RMS cent error, {C.SCORED_WEIGHTING[:2]} (the scored weighting, D-062) against W1 and W3 (positive = {C.SCORED_WEIGHTING[:2]} better):", "",
           _md(R["d13_errors"].filter(pl.col("h").is_in(list(C.QUOTE_HORIZONS_S))).select("bench", "block", "h", "n", "wins", "mean", "sd", "t", "tier")), ""]

    md += ["## 5. Fraction of the move captured (jump rows) and tick crossings", ""]
    cap = summ.filter(pl.col("metric") == "capture_slope").pivot(on="cand", index="h", values="mean")
    md += ["Slope of the realised move on the forecast (1 = right size, > 1 = the forecast is too small):", "", _md(cap), ""]
    cc = summ.filter(pl.col("metric") == "capture_corr").pivot(on="cand", index="h", values="mean")
    md += ["Correlation:", "", _md(cc), ""]
    tk = summ.filter(pl.col("metric").str.starts_with("tick_") & (pl.col("block") == "all")).pivot(on="cand", index=["h", "metric"], values="mean").sort("h", "metric")
    md += ["Tick layer (E15), all rows: a forecast that crosses half a tick says 'the mid moves'.", "", _md(tk), ""]

    md += ["## 6. Breakdowns and the last minute", "", f"![breakdown]({rel}/{name}_breakdown.png)", ""]
    last = summ.filter((pl.col("metric") == "cent_rmse") & (pl.col("block") == "last") & pl.col("h").is_in(list(C.QUOTE_HORIZONS_S) + [5.0])).pivot(on="cand", index="h", values="mean")
    md += ["Last minute of each contract (never in the fit), RMS cents:", "", _md(last), ""]

    if leak is not None and leak.height:
        md += ["## 7. E17 leakage tests (last fold, RMS cents at the quote horizons)", "", _md(leak.pivot(on="cand", index=["test", "h"], values="cent_rmse").sort("test", "h")), "",
               "Read: `shuffled_targets` must sit at the zero forecast's error; `feature_delayed_1s` must be worse than `live`; `feature_future_1s` must be far better (the leak the test can see). The delayed feature is refitted on the training days (a feature at another alignment needs its own curve). The future probe is the contract's own move over the next second, refitted: a future gap does not work as a probe because its BTC part is mostly noise that never transmits (judge.py, leakage_tests).", ""]

    md += ["## 8. Days", "", _md(pl.DataFrame([{"day": d, **{k: s[k] for k in ("book_ok", "spot_ok", "score_ok", "fit_ok", "jump_rows", "moves_ge5bp_1s", "rv_1s_bp", "s_med", "g_sd")}} for d, s in R["summaries"].items()]), "{:.3f}"), ""]
    md += ["Kalman parameters per fold (κ per 100 ms, gain, pass-through):", "", _md(folds.select("fold", "test_day", "kalman_kappa", "kalman_gain", "kalman_pass"), "{:.3f}"), ""]
    research_md.parent.mkdir(parents=True, exist_ok=True)
    research_md.write_text("\n".join(md))
    return research_md
