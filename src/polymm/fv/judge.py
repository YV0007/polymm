"""D10–D14 and E17: walk-forward by day, the three benchmarks, the metrics, the loss-weighting check, the
acceptance rule, and the leakage tests. One function per contract item; `run_judge` strings them together.

Walk-forward: fold i trains on days[:i] and tests on days[i], i ≥ MIN_TRAIN_DAYS. The 60 s embargo is built
into the table: a target never crosses a 15-minute window and the UTC day boundary is a window boundary, so
no training target looks into the test day. Jump days are the JUMP_DAYS_N days with the most ≥ 5 bp 1 s BTC
moves; their folds are the jump-day hold-out block. The last minute of every contract is never in the fit
and is scored as its own block.
"""
from __future__ import annotations

import logging
import math
import pickle
from pathlib import Path

import numpy as np
import polars as pl

from . import config as C
from . import data as D
from . import fit as F
from . import kalman as KF
from . import metrics as M
from . import stats as S

log = logging.getLogger(__name__)
H = len(C.HORIZONS_S)
QH = [C.HORIZONS_S.index(h) for h in C.QUOTE_HORIZONS_S]
CAP_H = [C.HORIZONS_S.index(h) for h in C.CAPTURE_HORIZONS_S]
BENCHMARKS = ("zero", "theo", "kalman")


# ---- caching of the per-day pieces -----------------------------------------------------------------------


class DayStore:
    """Builds day tables on demand and caches the small per-day products (stats, Kalman SSE, summary)."""

    def __init__(self, root: Path, ref: Path, cache: Path, feats: list[str]):
        self.root, self.cache, self.feats = root, cache, feats
        self.tokens = D.load_tokens(root)
        self.strikes = D.load_strikes(ref)
        self.cache.mkdir(parents=True, exist_ok=True)
        self._tables: dict[str, dict] = {}

    def table(self, day: str) -> dict:
        if day not in self._tables:
            if len(self._tables) > 2:  # Why: one table is ~100 MB; the laptop has 8 GB
                self._tables.pop(next(iter(self._tables)))
            self._tables[day] = D.build_day(self.root, day, self.tokens, self.strikes)
        return self._tables[day]

    def pieces(self, day: str) -> dict:
        key = self.cache / f"{day}_{'+'.join(self.feats)}_{C.config_hash()}.pkl"
        if key.exists():
            with open(key, "rb") as f:
                return pickle.load(f)
        t = self.table(day)
        out = {"stats": S.day_stats(t, self.feats), "kalman": KF.day_sse(t), "summary": D.day_summary(t), "day": day}
        with open(key, "wb") as f:
            pickle.dump(out, f)
        return out


# ---- one fold ---------------------------------------------------------------------------------------------


def jump_days(summaries: dict[str, dict]) -> set[str]:
    ranked = sorted(summaries, key=lambda d: (-summaries[d]["moves_ge5bp_1s"], d))
    return set(ranked[:C.JUMP_DAYS_N])


def forecasts(t: dict, feats: list[str], fits: dict, kparams: tuple) -> dict[str, np.ndarray]:
    Z = S.design(t, feats)
    Zf = np.where(np.isfinite(Z), Z, 0.0)
    out = {"zero": np.zeros((H, len(t["x"]))), "theo": KF.theo_forecast(t), "kalman": KF.forecast(t, kparams)}
    for name, r in fits.items():
        out[name] = F.predict(r["A"], Zf)
    out["theo"] = np.where(np.isfinite(out["theo"]), out["theo"], 0.0)
    out["kalman"] = np.where(np.isfinite(out["kalman"]), out["kalman"], 0.0)
    return out


def _blocks(t: dict) -> dict[str, np.ndarray]:
    b = {"all": t["score_ok"], "jump": t["score_ok"] & t["jump"], "last": t["last_ok"]}
    for i, (name, _, _) in enumerate(C.SESSIONS_UTC):
        b[f"sess:{name}"] = t["score_ok"] & (t["session"] == i)
    for i, (a, c) in enumerate(C.TAU_BUCKETS_S):
        b[f"tau:{a}-{c}s"] = t["score_ok"] & (t["tau_bucket"] == i)
    for i in range(len(C.MOVE_BUCKETS_BP) - 1):
        hi = C.MOVE_BUCKETS_BP[i + 1]
        b[f"move:{C.MOVE_BUCKETS_BP[i]}-{'inf' if math.isinf(hi) else hi}bp"] = t["score_ok"] & (t["move_bucket"] == i)
    return b


def score_day(t: dict, fc: dict[str, np.ndarray], fold: int, day: str) -> list[dict]:
    """Metric rows for one test day: cent error on every block (all horizons for all/jump/last, the quote
    horizons for the breakdowns), capture on jump rows, tick crossing, and the HAC SE of each gain vs zero."""
    x = t["x"].astype(np.float64)
    y = t["y"].astype(np.float64)
    rows: list[dict] = []
    blocks = _blocks(t)
    block_rows = int(round(C.HAC_BLOCK_S / C.STEP_S))
    se_zero = {}
    for name, yh in fc.items():
        for j in range(H):
            ce = M.cent_errors(x, y, yh, j)
            sq = ce * ce
            if name == "zero":
                se_zero[j] = sq
            for bname, bm in blocks.items():
                if bname not in ("all", "jump", "last") and j not in QH:
                    continue
                m = bm & t["yok"][j] & np.isfinite(ce)
                if m.sum() < 50:
                    continue
                # Why two cent errors: the mid moves in ticks, so most targets are exactly zero and the mean ABSOLUTE
                # error is minimised by the median forecast, "no move"; the quoting engine needs the conditional MEAN,
                # whose consistent score is the squared error. RMSE is the acceptance metric, MAE is shown (fv_judge.md §4).
                rows.append({"fold": fold, "day": day, "cand": name, "h": C.HORIZONS_S[j], "block": bname, "metric": "cent_rmse",
                             "value": float(np.sqrt(sq[m].mean())), "n": int(m.sum())})
                rows.append({"fold": fold, "day": day, "cand": name, "h": C.HORIZONS_S[j], "block": bname, "metric": "cent_mae",
                             "value": float(ce[m].mean()), "n": int(m.sum())})
                if bname == "all" and name != "zero" and j in QH:
                    se, nb = M.batch_se(se_zero[j] - sq, m, block_rows)
                    rows.append({"fold": fold, "day": day, "cand": name, "h": C.HORIZONS_S[j], "block": bname, "metric": "mse_gain_vs_zero",
                                 "value": float((se_zero[j][m] - sq[m]).mean()), "n": int(m.sum())})
                    rows.append({"fold": fold, "day": day, "cand": name, "h": C.HORIZONS_S[j], "block": bname, "metric": "mse_gain_vs_zero_hac_se",
                                 "value": se, "n": nb})
            if j in CAP_H:
                m = blocks["jump"] & t["yok"][j] & np.isfinite(yh[j])
                sl, cr = M.capture(y[j][m], yh[j][m])
                rows.append({"fold": fold, "day": day, "cand": name, "h": C.HORIZONS_S[j], "block": "jump", "metric": "capture_slope", "value": sl, "n": int(m.sum())})
                rows.append({"fold": fold, "day": day, "cand": name, "h": C.HORIZONS_S[j], "block": "jump", "metric": "capture_corr", "value": cr, "n": int(m.sum())})
            if j in QH:
                for bname in ("all", "jump"):
                    m = blocks[bname] & t["yok"][j] & np.isfinite(yh[j])
                    tc = M.tick_crossing(x, y, yh, j, m)
                    for k in ("precision", "false_alarm", "recall", "n_pred"):
                        rows.append({"fold": fold, "day": day, "cand": name, "h": C.HORIZONS_S[j], "block": bname, "metric": f"tick_{k}", "value": float(tc[k]), "n": tc["n_rows"]})
    return rows


def run_fold(store: DayStore, days: list[str], i: int, feats: list[str], weightings: tuple[str, ...] = C.D13_WEIGHTINGS) -> dict:
    train, test = days[:i], days[i]
    pieces = [store.pieces(d) for d in train]
    stats = [p["stats"] for p in pieces]
    fits = {w: F.fit_dictionary(stats, w) for w in weightings}
    free = F.fit_free(stats)
    kparams, ksse = KF.choose([p["kalman"] for p in pieces])
    t = store.table(test)
    fc = forecasts(t, feats, {"model": fits[C.SCORED_WEIGHTING], "W1": fits["W1_none"], "W3": fits[C.SIDE_WEIGHTING]}, kparams)
    rows = score_day(t, fc, i, test)
    gw = {}
    for alt in C.GAP_WINDOW_SENSITIVITY_S:  # W sensitivity: the same fit on g1/g2/g5, scored at the quote horizons
        f_alt = f"g{int(alt)}"
        if f_alt in t and feats == ["g"]:
            gw[alt] = f_alt
    return {"fold": i, "test_day": test, "train_days": train, "fits": fits, "free": free, "kalman": kparams, "kalman_sse": ksse, "rows": rows, "n_train": len(train)}


# ---- aggregation: D13, D14 ---------------------------------------------------------------------------------


def curve_table(folds: list[dict]) -> pl.DataFrame:
    """β at every horizon per fold, weighting and feature, plus the free fit (Huber statistics)."""
    out = []
    for f in folds:
        for w, r in f["fits"].items():
            for j, feat in enumerate(r["feats"]):
                for h_i, h in enumerate(C.HORIZONS_S):
                    out.append({"fold": f["fold"], "day": f["test_day"], "weighting": w, "feat": feat, "h": h, "beta": float(r["B"][j, h_i]),
                                "plateau": float(r["plateau"][j]), "half_time": float(r["half_time"][j]), "lam": r["lam"]})
                for h_i, h in enumerate(C.HORIZONS_S):
                    out.append({"fold": f["fold"], "day": f["test_day"], "weighting": "free", "feat": feat, "h": h, "beta": float(f["free"][j, h_i]),
                                "plateau": float("nan"), "half_time": float("nan"), "lam": C.FREE_FIT_LAMBDA})
    return pl.DataFrame(out)


def d13_check(curves: pl.DataFrame) -> pl.DataFrame:
    """At the quote horizons: mean β per weighting, the fold sd of W2's curve, Δ of each weighting against W2.
    Pass: |Δ| ≤ fold sd of the curve (research/fv_judge.md §4)."""
    q = curves.filter(pl.col("h").is_in(list(C.QUOTE_HORIZONS_S)) & (pl.col("weighting") != "free"))
    wide = q.pivot(on="weighting", index=["fold", "feat", "h"], values="beta")
    out = []
    for (feat, h), g in wide.group_by(["feat", "h"], maintain_order=True):
        ref = g["W2_horizon"].to_numpy()
        tau = float(ref.std(ddof=1)) if len(ref) > 1 else float("nan")
        for w in C.D13_WEIGHTINGS:
            d = g[w].to_numpy() - ref
            out.append({"feat": feat, "h": h, "weighting": w, "beta_mean": float(g[w].mean()), "delta_vs_W2": float(d.mean()),
                        "fold_sd_W2": tau, "pass": bool(abs(d.mean()) <= tau) if np.isfinite(tau) else None})
    return pl.DataFrame(out).sort("feat", "h", "weighting")


def paired_gains(rows: pl.DataFrame, cand: str, bench: str, block: str, metric: str = "cent_rmse") -> pl.DataFrame:
    """Per-fold paired gain d_k = bench − cand (positive = candidate better) per horizon, lower-is-better metrics."""
    r = rows.filter((pl.col("metric") == metric) & (pl.col("block") == block) & pl.col("cand").is_in([cand, bench]))
    w = r.pivot(on="cand", index=["fold", "day", "h"], values="value").drop_nulls()
    return w.with_columns((pl.col(bench) - pl.col(cand)).alias("gain")).select("fold", "day", "h", "gain")


def tier(gains: np.ndarray) -> dict:
    n = len(gains)
    if n < 2:
        return {"n": n, "wins": int((gains > 0).sum()), "mean": float(gains.mean()) if n else float("nan"), "sd": float("nan"), "se": float("nan"), "t": float("nan"), "tier": "n/a"}
    mean, sd = float(gains.mean()), float(gains.std(ddof=1))
    se = sd / math.sqrt(n)
    t = mean / se if se > 0 else float("inf")
    wins = int((gains > 0).sum())
    k = C.sign_threshold(n)
    if wins >= k and t >= C.T_CLEAR:
        tr = "clearly"
    elif wins >= k and t >= C.T_MARGINAL:
        tr = "marginal"
    else:
        tr = "barely"
    return {"n": n, "wins": wins, "sign_threshold": k, "mean": mean, "sd": sd, "se": se, "t": t, "tier": tr}


def d14_table(rows: pl.DataFrame, cand: str, jump_set: set[str], benches: tuple[str, ...] = BENCHMARKS) -> pl.DataFrame:
    """The acceptance table: candidate against each benchmark at every horizon, all rows and jump rows, plus
    the jump-day hold-out (mean gain on the jump-day folds against its SE)."""
    out = []
    for bench in benches:
        if bench == cand:
            continue
        for block in ("all", "jump"):
            g = paired_gains(rows, cand, bench, block)
            for h, gh in g.group_by("h", maintain_order=True):
                tr = tier(gh["gain"].to_numpy())
                jd = gh.filter(pl.col("day").is_in(list(jump_set)))["gain"].to_numpy()
                jump_ok = None
                if len(jd):
                    jse = jd.std(ddof=1) / math.sqrt(len(jd)) if len(jd) > 1 else float("nan")
                    jump_ok = bool(jd.mean() >= -jse) if np.isfinite(jse) else bool(jd.mean() >= 0)
                out.append({"cand": cand, "bench": bench, "block": block, "h": h[0] if isinstance(h, tuple) else h, **tr,
                            "jump_days_n": int(len(jd)), "jump_days_mean": float(jd.mean()) if len(jd) else float("nan"), "jump_days_ok": jump_ok})
    return pl.DataFrame(out)


def summarise(rows: pl.DataFrame) -> pl.DataFrame:
    """Mean of every (cand, h, block, metric) over folds, with the fold sd and count."""
    return (rows.group_by(["cand", "h", "block", "metric"]).agg(pl.col("value").mean().alias("mean"), pl.col("value").std().alias("fold_sd"),
                                                                 pl.len().alias("folds"), pl.col("n").sum().alias("rows"))
            .sort("metric", "block", "h", "cand"))


# ---- E17 leakage tests --------------------------------------------------------------------------------------


def _shift_feature(t: dict, feat: str, k: int) -> np.ndarray:
    """The feature column moved by k grid steps (k > 0 = delayed, k < 0 = taken from the future), NaN where the
    shifted row sits in another 15-min window (no information crosses a contract boundary)."""
    z = t[feat].astype(np.float64)
    out = np.full_like(z, np.nan)
    win = t["win"]
    if k > 0:
        out[k:] = z[:-k]; same = np.zeros_like(win, dtype=bool); same[k:] = win[k:] == win[:-k]
    else:
        out[:k] = z[-k:]; same = np.zeros_like(win, dtype=bool); same[:k] = win[:k] == win[-k:]
    out[~same] = np.nan
    return out


def leakage_tests(store: DayStore, days: list[str], feats: list[str]) -> pl.DataFrame:
    """On the last fold: (1) targets permuted inside each training day → the model must score like zero;
    (2) every feature column delayed by 1 s → must score worse than the live features; (3) a pure future
    quantity as the only feature → must score far better (shows the test can see a leak).
    # Why: tests (2) and (3) refit the curve on the shifted feature. With the live coefficients a future gap
    # scores WORSE than live (run of 2026-11-20): g_{t+1s} contains −(x_{t+1s} − x_t), the 1 s target with a
    # minus sign, so β_live · g_{t+1s} points the wrong way. A leak is only visible to a fit that can use it.
    # Why all columns are shifted together (2026-11-22, the age-band set): delaying one band of seven would
    # just hand its information to the neighbouring band; the test is about the row's information set."""
    i = len(days) - 1
    train, test = days[:i], days[i]
    k = int(round(1.0 / C.STEP_S))
    rows = []
    t_test = store.table(test)

    def score(fit_: dict, Z: np.ndarray, label: str) -> None:
        Zf = np.where(np.isfinite(Z), Z, 0.0)
        fc = {"zero": np.zeros((H, len(Z))), label: F.predict(fit_["A"], Zf)}
        for r in score_day(t_test, fc, i, test):
            if r["block"] == "all" and r["metric"] == "cent_rmse" and r["h"] in C.QUOTE_HORIZONS_S:
                rows.append({"test": label, "cand": r["cand"], "h": r["h"], "cent_rmse": r["value"]})

    def refit_shifted(shift: int) -> dict:
        # Why: statistics on the shifted columns; the training tables are re-read from the cache,
        # three at a time at most (DayStore keeps ≤ 3 in memory), so this costs ~1 s per training day.
        st = []
        for d in train:
            t = dict(store.table(d))
            for f in feats:
                t[f] = _shift_feature(t, f, shift)
            st.append(S.day_stats(t, feats))
        return F.fit_dictionary(st)

    base_fit = F.fit_dictionary([store.pieces(d)["stats"] for d in train])
    score(base_fit, S.design(t_test, feats), "live")
    # (1) shuffled targets: rebuild the training statistics with y permuted within each day
    sh_stats = []
    rng = np.random.default_rng(0)
    for d in train:
        t = dict(store.table(d))
        perm = rng.permutation(len(t["x"]))
        t["y"], t["yok"] = t["y"][:, perm], t["yok"][:, perm]
        sh_stats.append(S.day_stats(t, feats))
    score(F.fit_dictionary(sh_stats), S.design(t_test, feats), "shuffled_targets")
    # (2) delayed features: what we knew 1 s ago, with their own curves
    t_del = dict(t_test)
    for f in feats:
        t_del[f] = _shift_feature(t_test, f, k)
    score(refit_shifted(k), S.design(t_del, feats), "feature_delayed_1s")
    # (3) future feature: the leak the test must catch, with its own curve. The leak is the contract's own move
    # over the next second, x_{t+1s} − x_t.
    # Why: the gap taken 1 s ahead does NOT work as a leak probe even when refitted (run of 2026-11-20: 0.5795
    # vs zero 0.5796): its BTC part has 1.3× the sd of the realised Polymarket move and only 0.67 correlation
    # with it, so the future target inside it is buried under BTC noise that never transmits. A probe must be a
    # pure future quantity; if the harness cannot see THIS, the scoring is broken.
    def future_move(t: dict) -> np.ndarray:
        z = np.full(len(t["x"]), np.nan)
        z[:-k] = t["x"][k:] - t["x"][:-k]
        same = np.zeros(len(z), dtype=bool); same[:-k] = t["win"][:-k] == t["win"][k:]
        z[~same] = np.nan
        return z
    fut_stats = []
    for d in train:
        t = dict(store.table(d)); t["_future"] = future_move(t); fut_stats.append(S.day_stats(t, ["_future"]))
    score(F.fit_dictionary(fut_stats), future_move(t_test)[:, None], "feature_future_1s")
    return pl.DataFrame(rows)


# ---- the whole judge --------------------------------------------------------------------------------------------


def run_judge(store: DayStore, days: list[str], feats: list[str]) -> dict:
    summaries = {d: store.pieces(d)["summary"] for d in days}
    jset = jump_days(summaries)
    folds = []
    for i in range(C.MIN_TRAIN_DAYS, len(days)):
        log.info("fold %d: train %d days, test %s", i, i, days[i])
        folds.append(run_fold(store, days, i, feats))
    rows = pl.DataFrame([r for f in folds for r in f["rows"]])
    curves = curve_table(folds)
    out = {"days": days, "feats": feats, "jump_days": sorted(jset), "summaries": summaries, "folds": folds, "rows": rows, "curves": curves,
           "d13": d13_check(curves), "d14_model": d14_table(rows, "model", jset), "d14_kalman": d14_table(rows, "kalman", jset, ("zero", "theo")),
           "d14_theo": d14_table(rows, "theo", jset, ("zero",)), "summary": summarise(rows), "config_hash": C.config_hash(),
           "d13_errors": d14_table(rows, "model", jset, ("W1", "W3"))}
    return out
