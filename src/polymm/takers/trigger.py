"""The followers' trigger: what state of the world makes the 50 follower wallets (D-055) fire.

Reads reports/takers/{fills,wallets}.parquet, writes reports/takers/trigger/*.csv|json and research/takers/trigger_*.png.
Control = fills of every other classified wallet (>= 100 fills). Why fills and not clock time as the exposure: we have no
state series at 1 s here; "other wallets' fills" is the venue's own sampling of states, biased toward active moments, so the
intensity ratios are relative to the crowd, not to calendar time (stated in the note).

Approximations: the BTC-implied fair at the fill, theo_t ≈ fair0 + 1.45 ¢/bp · 1e4·ln(S_t/S0) (S1's small-move pass-through,
D-048); fair0/S0 sit on the 1 s grid at the last second before the fill. gap_c = d·(theo_t − P)·100 = the taker's edge in ¢
against that fair.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
import numpy as np
import polars as pl

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .build import PRE_MS  # noqa: E402

SLOPE_C_PER_BP = 1.45
TRAIN_DAYS = ("2026-11-06", "2026-11-07", "2026-11-08", "2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12")
FEATS = ["r_pre_500", "r_pre_1000", "r_pre_5000", "log_tte", "spread_c", "log_depth", "abs_x", "minute", "gap_c"]
plt.rcParams.update({"figure.facecolor": "#15161a", "axes.facecolor": "#15161a", "axes.edgecolor": "#444", "axes.labelcolor": "#ddd",
                     "xtick.color": "#bbb", "ytick.color": "#bbb", "text.color": "#ddd", "grid.color": "#333", "font.size": 9,
                     "legend.facecolor": "#1d1e24", "legend.edgecolor": "#444"})


def load(out: Path) -> pl.DataFrame:
    w = pl.read_parquet(out / "wallets.parquet").select("wallet", "cls", "fills")
    f = pl.read_parquet(out / "fills.parquet").join(w, on="wallet", how="inner").filter(pl.col("fills") >= 100)
    ms = [m for m in PRE_MS if m <= 2000]
    pre = np.column_stack([f[f"r_pre_{m}"].to_numpy() for m in ms])
    hit = pre >= 0.8 * f["r_pre_2000"].to_numpy()[:, None]
    age = np.where(f["r_pre_2000"].to_numpy() >= 3, np.array(ms)[np.argmax(hit, axis=1)], np.nan)
    d = pl.col("taker_dir")
    return f.with_columns(
        pl.Series("age_ms", age),
        (pl.col("cls") == "follower").alias("y"),
        ((pl.col("fair0") + SLOPE_C_PER_BP / 100 * 1e4 * (pl.col("S_t") / pl.col("S0")).log()).alias("theo_t")),
    ).with_columns(
        (d * 100 * (pl.col("theo_t") - pl.col("P"))).alias("gap_c"),
        pl.when(d == 1).then(pl.col("ask_sz")).otherwise(pl.col("bid_sz")).alias("depth_hit"),
        (pl.col("tte_s").clip(1, None)).log().alias("log_tte"),
        (pl.col("mid") / (1 - pl.col("mid"))).log().abs().alias("abs_x"),
    ).with_columns((pl.col("depth_hit").clip(1, None)).log().alias("log_depth"),
                   (pl.col("order_size") / pl.col("depth_hit").clip(1, None)).alias("size_vs_depth"))


def table_dist(f: pl.DataFrame) -> pl.DataFrame:
    cols = ["r_pre_500", "r_pre_1000", "r_pre_2000", "r_pre_5000", "age_ms", "gap_c", "gap0_c", "tte_s", "depth_hit", "spread_c",
            "size_vs_depth", "order_size", "minute"]
    rows = []
    for c in cols:
        for lab, g in (("follower", f.filter(pl.col("y"))), ("others", f.filter(~pl.col("y")))):
            s = g[c].drop_nulls().drop_nans()
            rows.append((c, lab, s.len(), float(s.quantile(0.25)), float(s.median()), float(s.quantile(0.75)), float(s.mean())))
    return pl.DataFrame(rows, schema=["feature", "group", "n", "q25", "median", "q75", "mean"], orient="row")


def likelihood_ratio(f: pl.DataFrame, col: str, edges: list[float]) -> pl.DataFrame:
    """density(follower) / density(others) per bin = how much more likely a fill in that state comes from a follower."""
    x = f[col].to_numpy(); y = f["y"].to_numpy()
    ok = np.isfinite(x); x, y = x[ok], y[ok]
    b = np.digitize(x, edges)
    rows = []
    nf, no = y.sum(), (~y).sum()
    for i in range(len(edges) + 1):
        m = b == i
        lo = -np.inf if i == 0 else edges[i - 1]; hi = np.inf if i == len(edges) else edges[i]
        pf, po = (y & m).sum() / nf, (~y & m).sum() / no
        rows.append((col, lo, hi, int((y & m).sum()), int((~y & m).sum()), float(pf / po) if po > 0 else None))
    return pl.DataFrame(rows, schema=["feature", "lo", "hi", "n_follower", "n_other", "lr"], orient="row")


def logit_fit(X: np.ndarray, y: np.ndarray, l2: float = 1e-3, it: int = 30) -> tuple[np.ndarray, np.ndarray]:
    """Newton / IRLS with a tiny ridge; returns coefficients and standard errors (last column = intercept)."""
    n, p = X.shape
    b = np.zeros(p)
    for _ in range(it):
        z = X @ b; pr = 1 / (1 + np.exp(-z)); w = pr * (1 - pr)
        H = (X * w[:, None]).T @ X + l2 * np.eye(p)
        g = X.T @ (y - pr) - l2 * b
        step = np.linalg.solve(H, g)
        b += step
        if np.abs(step).max() < 1e-8:
            break
    z = X @ b; pr = 1 / (1 + np.exp(-z)); w = pr * (1 - pr)
    se = np.sqrt(np.diag(np.linalg.inv((X * w[:, None]).T @ X + l2 * np.eye(p))))
    return b, se


def auc(score: np.ndarray, y: np.ndarray) -> float:
    r = np.argsort(np.argsort(score)) + 1
    npos = y.sum(); nneg = len(y) - npos
    return float((r[y].sum() - npos * (npos + 1) / 2) / (npos * nneg))


def fit_model(f: pl.DataFrame) -> dict:
    g = f.select(*FEATS, "y", "date").drop_nulls().filter(pl.all_horizontal(pl.col(FEATS).is_finite()))
    tr = g.filter(pl.col("date").is_in(TRAIN_DAYS)); te = g.filter(~pl.col("date").is_in(TRAIN_DAYS))
    Xtr = tr.select(FEATS).to_numpy().astype(float); Xte = te.select(FEATS).to_numpy().astype(float)
    mu, sd = Xtr.mean(0), Xtr.std(0) + 1e-9
    Z = lambda X: np.hstack([(X - mu) / sd, np.ones((len(X), 1))])
    ytr, yte = tr["y"].to_numpy(), te["y"].to_numpy()
    b, se = logit_fit(Z(Xtr), ytr.astype(float))
    out = {"n_train": int(len(ytr)), "n_test": int(len(yte)), "base_rate_test": float(yte.mean()),
           "auc_train": auc(Z(Xtr) @ b, ytr), "auc_test": auc(Z(Xte) @ b, yte),
           "coef_std": {k: [round(float(c), 3), round(float(s), 3)] for k, c, s in zip(FEATS + ["intercept"], b, se)}}
    # single-feature AUCs and a drop-one check, test set
    out["auc_single"] = {k: round(auc(Xte[:, i], yte), 3) for i, k in enumerate(FEATS)}
    drop = {}
    for i, k in enumerate(FEATS):
        keep = [j for j in range(len(FEATS)) if j != i]
        bb, _ = logit_fit(Z(Xtr)[:, keep + [len(FEATS)]], ytr.astype(float))
        drop[k] = round(auc(Z(Xte)[:, keep + [len(FEATS)]] @ bb, yte), 3)
    out["auc_drop_one"] = drop
    # the small model: the two or three carriers
    small = ["r_pre_1000", "gap_c", "log_tte"]
    idx = [FEATS.index(k) for k in small]
    bs, ses = logit_fit(Z(Xtr)[:, idx + [len(FEATS)]], ytr.astype(float))
    out["small_model"] = {"feats": small, "auc_test": auc(Z(Xte)[:, idx + [len(FEATS)]] @ bs, yte),
                          "coef_std": {k: [round(float(c), 3), round(float(s), 3)] for k, c, s in zip(small + ["intercept"], bs, ses)},
                          "mu": {k: round(float(mu[i]), 4) for k, i in zip(small, idx)}, "sd": {k: round(float(sd[i]), 4) for k, i in zip(small, idx)}}
    return out


def intensity(f: pl.DataFrame, a: str, ea: list[float], b: str, eb: list[float]) -> pl.DataFrame:
    """follower share of fills per (a-bin × b-bin) relative to the overall follower share = λ relative to base."""
    base = float(f["y"].mean())
    g = f.filter(pl.col(a).is_finite() & pl.col(b).is_finite()).with_columns(
        pl.col(a).cut(ea).alias("ba"), pl.col(b).cut(eb).alias("bb"))
    return (g.group_by("ba", "bb").agg(pl.len().alias("n"), pl.col("y").sum().alias("nf"))
            .with_columns((pl.col("nf") / pl.col("n") / base).alias("lambda_rel")).sort("ba", "bb"))


def per_wallet(f: pl.DataFrame) -> tuple[pl.DataFrame, dict]:
    w = (f.filter(pl.col("y")).group_by("wallet").agg(
        pl.len().alias("fills"), pl.col("r_pre_1000").median().alias("r_pre_1000_med"), pl.col("r_pre_1000").mean().alias("r_pre_1000_mean"),
        (pl.col("r_pre_1000") >= 1).mean().alias("share_after_1bp"), pl.col("gap_c").median().alias("gap_med"),
        pl.col("order_size").median().alias("size_med"), pl.col("tte_s").median().alias("tte_med"),
        pl.col("age_ms").median().alias("age_med"), pl.col("minute").mean().alias("minute_mean")))
    X = w.select("r_pre_1000_mean", "share_after_1bp", "gap_med", "size_med", "tte_med").with_columns(pl.col("size_med").log1p()).to_numpy()
    Z = (X - X.mean(0)) / (X.std(0) + 1e-9)
    rng = np.random.default_rng(7); best = (np.inf, None)
    for k in (2, 3, 4):
        for _ in range(20):
            C = Z[rng.choice(len(Z), k, replace=False)]
            for _ in range(100):
                lab = np.argmin(((Z[:, None] - C[None]) ** 2).sum(-1), 1)
                Cn = np.vstack([Z[lab == j].mean(0) if (lab == j).any() else C[j] for j in range(k)])
                if np.allclose(Cn, C):
                    break
                C = Cn
            inertia = ((Z - C[lab]) ** 2).sum()
            if k == 3 and inertia < best[0]:
                best = (inertia, lab.copy())
    w = w.with_columns(pl.Series("cluster", best[1]))
    cent = w.group_by("cluster").agg(pl.len().alias("wallets"), pl.col("fills").sum(), pl.col("r_pre_1000_mean").mean(), pl.col("share_after_1bp").mean(),
                                     pl.col("gap_med").mean(), pl.col("size_med").median(), pl.col("tte_med").median(), pl.col("age_med").median()).sort("cluster")
    return w, {"k3_centroids": cent.to_dicts()}


def figs(lr_pre: pl.DataFrame, lr_gap: pl.DataFrame, surf: pl.DataFrame, fig: Path) -> None:
    f, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4))
    for ax, t, col in ((a1, lr_pre, "#f47c8c"), (a2, lr_gap, "#5ab0f0")):
        t = t.filter(pl.col("lr").is_not_null())
        x = [(r["lo"] if np.isfinite(r["lo"]) else r["hi"] - 1) for r in t.iter_rows(named=True)]
        ax.step(x, t["lr"], where="post", color=col); ax.axhline(1, color="#777", lw=.8); ax.axhline(3, color="#f5c451", lw=.8, ls="--")
        ax.set_yscale("log"); ax.grid(True, alpha=.4); ax.set_ylabel("follower / others density ratio")
    a1.set_xlabel("BTC move in the taker's direction over the last 1 s, bps"); a1.set_title("Likelihood ratio: the 1 s pre-move")
    a2.set_xlabel("gap: BTC-implied fair − price paid, ¢ in the taker's favour"); a2.set_title("Likelihood ratio: the gap to fair")
    f.tight_layout(); f.savefig(fig / "trigger_lr.png", dpi=150); plt.close(f)
    p = surf.with_columns(pl.col("ba").cast(pl.String), pl.col("bb").cast(pl.String)).pivot(index="ba", on="bb", values="lambda_rel")
    M = p.drop("ba").to_numpy().astype(float)
    f, ax = plt.subplots(figsize=(7, 4.5))
    im = ax.imshow(M, aspect="auto", cmap="magma", vmin=0, vmax=max(3, np.nanmax(M)))
    ax.set_yticks(range(p.height)); ax.set_yticklabels(p["ba"].to_list(), fontsize=7); ax.set_xticks(range(len(p.columns) - 1)); ax.set_xticklabels(p.columns[1:], fontsize=7, rotation=45)
    ax.set_ylabel("1 s pre-move, bps"); ax.set_xlabel("age of the move (ms until 80 % of the 2 s move), NaN = no 3 bp move")
    ax.set_title("Follower fill intensity relative to base (share of fills ÷ overall share)"); f.colorbar(im, ax=ax, label="λ / base")
    f.tight_layout(); f.savefig(fig / "trigger_surface.png", dpi=150); plt.close(f)


def run(out: Path, fig: Path) -> dict:
    o = out / "trigger"; o.mkdir(parents=True, exist_ok=True); fig.mkdir(parents=True, exist_ok=True)
    f = load(out)
    table_dist(f).write_csv(o / "dist.csv")
    pre_edges = [-5, -2, -1, -0.5, 0, 0.5, 1, 2, 3, 5, 8, 12]
    gap_edges = [-3, -2, -1, -0.5, 0, 0.5, 1, 1.5, 2, 3, 5]
    lr_pre = likelihood_ratio(f, "r_pre_1000", pre_edges); lr_gap = likelihood_ratio(f, "gap_c", gap_edges)
    pl.concat([lr_pre, lr_gap]).write_csv(o / "likelihood_ratio.csv")
    model = fit_model(f)
    surf = intensity(f, "r_pre_1000", [0, 0.5, 1, 2, 3, 5, 8], "age_ms", [200, 400, 600, 800, 1200, 1600])
    surf.write_csv(o / "surface_pre_age.csv")
    surf2 = intensity(f, "gap_c", gap_edges, "tte_s", [60, 120, 300, 600])
    surf2.write_csv(o / "surface_gap_tte.csv")
    wl, clus = per_wallet(f)
    wl.write_csv(o / "per_wallet.csv")
    # threshold: smallest 1 s pre-move bin whose likelihood ratio >= 3
    thr = next((r["lo"] for r in lr_pre.iter_rows(named=True) if r["lr"] is not None and r["lr"] >= 3 and np.isfinite(r["lo"]) and r["lo"] > 0), None)
    thr_gap = next((r["lo"] for r in lr_gap.iter_rows(named=True) if r["lr"] is not None and r["lr"] >= 3 and np.isfinite(r["lo"]) and r["lo"] > 0), None)
    res = {"n_fills": f.height, "n_follower": int(f["y"].sum()), "base_rate": float(f["y"].mean()), "model": model, "clusters": clus,
           "threshold_r_pre_1000_bps_lr3": thr, "threshold_gap_c_lr3": thr_gap,
           "share_follower_vol_above_thr": float(f.filter(pl.col("y") & (pl.col("r_pre_1000") >= (thr or 1e9)))["size"].sum() / f.filter(pl.col("y"))["size"].sum()) if thr else None,
           "share_other_vol_above_thr": float(f.filter(~pl.col("y") & (pl.col("r_pre_1000") >= (thr or 1e9)))["size"].sum() / f.filter(~pl.col("y"))["size"].sum()) if thr else None}
    (o / "results.json").write_text(json.dumps(res, indent=1, default=str))
    figs(lr_pre, lr_gap, surf, fig)
    for k, t in (("lr", pl.concat([lr_pre, lr_gap])), ("surface", surf)):
        t.write_csv(fig / f"trigger_{k}.csv")
    return res
