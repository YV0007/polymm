"""Step 4 of the nowcast plan: rung 3 rerun with the nowcast as its fair value (D-052).

    polymm-feeds s5 --days ... --sim-days 2026-11-14,2026-11-15

For each day the simulator has run on (reports/sim/<day>: the walk-forward fair stream, the selected rung-3
setting), rung 3 is replayed on the same book with four fair-value streams:

    base        the simulator's own stream (stage 3/4 fair value on every book and Binance event, D-038)
    nowcast a   p*_t from the fresh perps at the S3 level, one tick per 100 ms receive bin where it changed
    nowcast b   p*_t from the fresh perps at the composite's level
    mix b       base + κ · (nowcast b − base) at every instant either stream moves, κ = Step 3's κ(1 s) fitted
                on the days before (D-040: the fair value is the expected book one second ahead)
    lead b      base + c · (nowcast b now − nowcast b one second ago): the book's catch-up on the model's LAST
                move, c fitted on the days before (Step 2's delta check). Why this and not the gap: the gap
                to the book is mostly a persistent disagreement (level, σ) that the book never closes; what it
                does follow, within seconds, is the model's change

Every run is attributed against the SAME yardstick, the base stream (①②③④ as in D-039), so the terms
compare like with like; the windows are the same, so the paired difference per window is the test. The
nowcast ticks sit on the 100 ms receive grid: the engine sees a BTC move up to 100 ms later than it reached
the VPS, a handicap the live engine would not have.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import polars as pl

from ..markouts.fills import fee_table, market_index
from . import attrib as A
from . import day as Dy
from . import experiments as X
from .inputs import NS, load_sim_day, rebate_k

log = logging.getLogger(__name__)

MODELS = ("pess", "matched")
TERMS = ["c1_spread", "c2_adverse", "c3_inventory", "c4_rebate", "pnl"]


def nowcast_stream(nc: pl.DataFrame, col: str, idx: pl.DataFrame, fair_sec: pl.DataFrame) -> pl.DataFrame:
    """(yes, t, p, v2): the nowcast column as fair ticks, one per receive bin where it changed, for the YES
    token of each window; v2 (the base stream's fair-price variance, read by the inventory lean) carried
    from the day's fair_sec per second."""
    tok = idx.filter((pl.col("family") == "btc_15m") & (pl.col("oi") == 0)).select(pl.col("t_start_s").alias("win"), "yes").unique("win")
    s = (nc.select("t", "win", pl.col(col).alias("p")).drop_nulls("p").join(tok, on="win", how="inner").sort("yes", "t"))
    s = s.filter((pl.col("p") != pl.col("p").shift(1).over("yes")).fill_null(True))
    v2 = fair_sec.filter(pl.col("family") == "btc_15m").select(pl.col("asset_id").alias("yes"), "sec", "v2").unique(["yes", "sec"])
    s = s.with_columns((pl.col("t") // NS).alias("sec")).join(v2, on=["yes", "sec"], how="left")
    return s.select("yes", "t", "p", pl.col("v2").fill_null(0.0)).sort("yes", "t")


def mix_stream(base: pl.DataFrame, nc: pl.DataFrame, kappa: float) -> pl.DataFrame:
    """base + κ (nowcast − base) at the union of both streams' instants, each forward-filled per token."""
    b = base.select("yes", "t", pl.col("p").alias("pb"), "v2")
    n = nc.select("yes", "t", pl.col("p").alias("pn"))
    u = (pl.concat([b.select("yes", "t"), n.select("yes", "t")]).unique(["yes", "t"]).sort("yes", "t")
         .join_asof(b.sort("t"), on="t", by="yes", strategy="backward")
         .join_asof(n.sort("t"), on="t", by="yes", strategy="backward")
         .drop_nulls(["pb", "pn"]))
    u = u.with_columns((pl.col("pb") + kappa * (pl.col("pn") - pl.col("pb"))).clip(0.001, 0.999).alias("p"))
    return u.select("yes", "t", "p", pl.col("v2").fill_null(0.0)).sort("yes", "t")


def swap_fair(P: Dy.Prepared, stream: pl.DataFrame) -> Dy.Prepared:
    """The prepared day with another fair stream; the book, trades and levels are shared, not copied."""
    fr = stream.with_columns(pl.col("v2").fill_null(0.0)).sort("yes", "t", maintain_order=True)
    parts = Dy._split(fr.select("yes", "t", "p", "v2"), {"t": np.int64, "p": np.float64, "v2": np.float64})
    empty = {"t": np.zeros(0, np.int64), "p": np.zeros(0), "v2": np.zeros(0)}
    tok = {y: {**a, "fr": parts.get(y, empty)} for y, a in P.tok.items()}
    return Dy.Prepared(P.date, tok, P.seg, P.lag_sec0, P.lag_extra)


def lead_coef(streams: Path, train_days: list[str], h: int = 10) -> float | None:
    """c in  book_{t+1 s} − book_t = a + c · 100 (p_b,t − p_b,t−1 s), pooled over the training days' streams,
    outside the last minute (τ_eff makes the model swing there) and with the book inside 5–95 ¢."""
    num = den = 0.0
    for d in train_days:
        f = streams / f"nowcast_{d}.parquet"
        if not f.exists():
            continue
        s = pl.read_parquet(f, columns=["win", "m_s", "book_c", "p_b"])
        b, p, w, m = s["book_c"].to_numpy(), 100 * s["p_b"].to_numpy(), s["win"].to_numpy(), s["m_s"].to_numpy()
        n = len(b)
        y, x = np.full(n, np.nan), np.full(n, np.nan)
        y[:-h] = b[h:] - b[:-h]
        x[h:] = p[h:] - p[:-h]
        same = np.zeros(n, bool)
        same[h:-h] = (w[h:-h] == w[2 * h:]) & (w[h:-h] == w[: -2 * h])
        ok = same & np.isfinite(y) & np.isfinite(x) & (b > 5) & (b < 95) & (m > 63 + h / 10)
        xc, yc = x[ok] - x[ok].mean(), y[ok] - y[ok].mean()
        num += float(xc @ yc)
        den += float(xc @ xc)
    return float(np.clip(num / den, 0.0, 1.0)) if den > 0 else None


def lead_stream(base: pl.DataFrame, nc: pl.DataFrame, c: float, h_ns: int = NS) -> pl.DataFrame:
    """base + c · (nowcast now − nowcast h ago) at the union of both streams' instants."""
    b = base.select("yes", "t", pl.col("p").alias("pb"), "v2")
    n = nc.select("yes", "t", pl.col("p").alias("pn"))
    n_lag = n.with_columns(pl.col("t") + h_ns).rename({"pn": "pn_lag"})
    u = (pl.concat([b.select("yes", "t"), n.select("yes", "t")]).unique(["yes", "t"]).sort("yes", "t")
         .join_asof(b.sort("t"), on="t", by="yes", strategy="backward")
         .join_asof(n.sort("t"), on="t", by="yes", strategy="backward")
         .join_asof(n_lag.sort("t"), on="t", by="yes", strategy="backward")
         .drop_nulls(["pb", "pn", "pn_lag"]))
    u = u.with_columns((pl.col("pb") + c * (pl.col("pn") - pl.col("pn_lag"))).clip(0.001, 0.999).alias("p"))
    return u.select("yes", "t", "p", pl.col("v2").fill_null(0.0)).sort("yes", "t")


def kappa_for(s5_root: Path, day: str, version: str = "b", horizon: str = "1 s") -> float | None:
    f = s5_root / "kappa.csv"
    if not f.exists():
        return None
    k = pl.read_csv(f).filter((pl.col("day") == day) & (pl.col("version") == version) & (pl.col("horizon") == horizon))
    if not k.height or k["kappa_train"][0] is None:
        return None
    return float(np.clip(k["kappa_train"][0], 0.0, 1.0))


def run(days: list[str], streams: Path = Path("reports/s5"), s5_root: Path = Path("research/s5"), sim_root: Path = Path("reports/sim"),
        fair_root: Path = Path("reports/fair"), data_dirs: list[Path] | None = None, spot_root: Path = Path("data_vps"), lat_ms: float = X.LAT_BASE) -> Path:
    data_dirs = data_dirs or [Path("data_vps"), Path("data")]
    res = json.loads((sim_root / "sim.json").read_text())
    sel = pl.DataFrame(json.loads((sim_root / "sim_params.json").read_text())["selected"]).filter(pl.col("rung") == 3)
    cf = {c["cfg"]: c for c in X.all_configs()}
    idx = market_index(pl.read_parquet(fair_root / "reference" / "markets_ref.parquet"))
    rk = rebate_k(fee_table(data_dirs))["btc_15m"]
    Ws, meta = [], {}
    for d in days:
        row = sel.filter(pl.col("date") == d)
        if not row.height or not (streams / f"nowcast_{d}.parquet").exists():
            log.warning("%s: no selected rung-3 setting or no nowcast stream; skipped", d)
            continue
        c = cf[row["cfg"][0]]
        seed = res["dates"].index(d) if d in res["dates"] else 0
        S = load_sim_day(d, fair_root, data_dirs, spot_root, sim_root / d / "fair_sec.parquet", idx, fair_mode=res.get("fair_mode", "event"))
        P = Dy.prepare(S, d)
        nc = pl.read_parquet(streams / f"nowcast_{d}.parquet")
        kap = kappa_for(s5_root, d)
        variants = {"base": P,
                    "nowcast a": swap_fair(P, nowcast_stream(nc, "p_a", idx, S["fair_sec"])),
                    "nowcast b": swap_fair(P, nowcast_stream(nc, "p_b", idx, S["fair_sec"]))}
        ncb = nowcast_stream(nc, "p_b", idx, S["fair_sec"])
        if kap is not None:
            variants[f"mix b (κ={kap:.2f})"] = swap_fair(P, mix_stream(S["fair"], ncb, kap))
        # Why a fixed 0.25 too: Step 3's κ(1 s) in the last minute is 0.2–0.3; this is the sensitivity if the book
        # closed that share everywhere (not walk-forward, a bound, not a result)
        variants["mix b (κ=0.25, sensitivity)"] = swap_fair(P, mix_stream(S["fair"], ncb, 0.25))
        train_days = [x for x in res["dates"] if x < d and (streams / f"nowcast_{x}.parquet").exists()]
        lc = lead_coef(streams, train_days)
        if lc is not None:
            variants[f"lead b (c={lc:.2f})"] = swap_fair(P, lead_stream(S["fair"], ncb, lc))
        meta[d] = {"lead_c_train": lc, "lead_train_days": train_days}
        meta[d] |= {"cfg": c, "seed": seed, "kappa_1s_train": kap, "fold": row["fold"][0],
                   "nowcast_ticks": {k: int(len(v.tok[y]["fr"]["t"]) if (y := next(iter(v.tok), None)) else 0) for k, v in variants.items()}}
        for name, Pv in variants.items():
            for model in MODELS:
                R = Dy.run_day(Pv, 3, X.prm_of(c), model=model, lat_ms=lat_ms, seed=seed)
                a = A.attribute(R["fills"], S["fair"], R["segments"], rk)  # Why the base stream: one yardstick for every variant
                w = A.per_window(a, R["segments"], X.SIZE)
                Ws.append(w.with_columns(pl.lit(d).alias("date"), pl.lit(name).alias("variant"), pl.lit(model).alias("model"), pl.lit(row["fold"][0]).alias("fold")))
                log.info("%s %s %s: %d windows, pnl %.2f, fills %d", d, name, model, w.height, w["pnl"].sum(), w["fills"].sum())
        del S, P, variants
    if not Ws:
        return s5_root / "sim_rung3.csv"
    W = pl.concat(Ws, how="diagonal_relaxed")
    W.write_parquet(streams / "sim_windows.parquet")
    T = summary(W)
    T.write_csv(s5_root / "sim_rung3.csv")
    (s5_root / "sim_meta.json").write_text(json.dumps(meta, indent=1, default=str))
    return s5_root / "sim_rung3.csv"


def summary(W: pl.DataFrame) -> pl.DataFrame:
    """Per (date, variant, model): the four terms, the market-making edge ①+②+④ (D-039), fills, and the
    paired difference to the base run on the same windows with its standard error."""
    rows = []
    for (d, v, mdl), g in W.group_by("date", "variant", "model", maintain_order=True):
        b = W.filter((pl.col("date") == d) & (pl.col("variant") == "base") & (pl.col("model") == mdl)).select("yes", pl.col("pnl").alias("pnl_b"),
                                                                                                           (pl.col("c1_spread") + pl.col("c2_adverse") + pl.col("c4_rebate")).alias("mm_b"))
        g = g.with_columns((pl.col("c1_spread") + pl.col("c2_adverse") + pl.col("c4_rebate")).alias("mm")).join(b, on="yes", how="left")
        n = g.height
        dmm = (g["mm"] - g["mm_b"]).to_numpy()
        rows.append({"date": d, "fold": g["fold"][0], "variant": v, "model": mdl, "windows": n, "fills": int(g["fills"].sum()), "shares": float(g["shares"].sum()),
                     **{t: float(g[t].sum()) for t in TERMS}, "mm_edge": float(g["mm"].sum()), "mm_per_window": float(g["mm"].mean()),
                     "mm_se": float(g["mm"].std() / np.sqrt(n)) if n > 1 else None, "pnl_per_window": float(g["pnl"].mean()),
                     "worst_window": float(g["pnl"].min()), "mm_minus_base_per_window": float(np.nanmean(dmm)),
                     "mm_minus_base_se": float(np.nanstd(dmm, ddof=1) / np.sqrt(np.isfinite(dmm).sum())) if n > 1 else None,
                     "c2_per_share_c": float(100 * g["c2_adverse"].sum() / max(g["shares"].sum(), 1e-9))})
    return pl.DataFrame(rows).sort("date", "model", "variant")
