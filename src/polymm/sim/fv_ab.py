"""A/B of rung 3 on four fair-value streams: its own, the bare mid, and the mid plus the core linear W2 forecast
(research/fv_sim_rung3.md). Modelled on `nowcast.run` (D-052): the SAME prepared day, only the fair stream swapped.

    base        rung 3's own stream: x_book + w (x_anch − x_book), x_book = logit(mid) + Stoikov adj, on every touch
                change and Binance tick (D-038)
    mid         p = mid at every touch change, nothing else: removes the Stoikov adjustment and the model anchor and
                adds no forecast, so base − mid is the cost of those two pieces alone
    W2 1s       p = logistic(logit(mid_t) + ŷ_t(1 s)), ŷ the latest W2 forecast stamped at a grid point ≤ t
                (reports/fv/stream, out of sample per day), at the union of touch-change and grid instants
    W2 0.25s    the same with the 0.25 s forecast

A forecast stamped g is used for instants in [g, g + 100 ms]: the next grid stamp either carries a fresh forecast or
none (features not finite, first 30 s of a window, a stale feed), and then the quote falls back to the mid. Why not
forward-fill further: a missing row means the inputs were not trusted at that instant, and a 1 s forecast made from a
state the model no longer sees is not a forecast.

Attribution (①②③④, D-039) is ALWAYS against the base stream S["fair"], one yardstick for every variant, so ② measures
the same thing in every row; the windows are the same, so the paired difference per window is the test.
"""
from __future__ import annotations

import json
import logging
import resource
import time
from pathlib import Path

import numpy as np
import polars as pl

from ..markouts.fills import fee_table, market_index
from . import attrib as A
from . import day as Dy
from . import experiments as X
from .inputs import NS, book_events, load_sim_day, rebate_k
from .nowcast import MODELS, TERMS, summary, swap_fair
from ..fv.stream import read_stream

log = logging.getLogger(__name__)

STEP_NS = 100_000_000  # the harness grid (fv.config.STEP_S)
P_CLIP = 0.001
VARIANTS = ("base", "mid", "W2 1s", "W2 0.25s")
STREAM_COL = {"W2 1s": "yhat_1", "W2 0.25s": "yhat_0.25"}  # fv.stream column names (yhat_<h in s>, D-066); old yhat_025 files are renamed on read


def _logit(p: np.ndarray) -> np.ndarray:
    pc = np.clip(p, P_CLIP, 1 - P_CLIP)
    return np.log(pc / (1 - pc))


def _with_v2(s: pl.DataFrame, fair_sec: pl.DataFrame) -> pl.DataFrame:
    """v2 (the base stream's fair-price variance per second, read by the inventory lean) carried per second."""
    v2 = fair_sec.filter(pl.col("family") == "btc_15m").select(pl.col("asset_id").alias("yes"), "sec", "v2").unique(["yes", "sec"])
    s = s.with_columns((pl.col("t") // NS).alias("sec")).join(v2, on=["yes", "sec"], how="left")
    return s.select("yes", "t", "p", pl.col("v2").fill_null(0.0)).sort("yes", "t")


def touch_mids(tob: pl.DataFrame, assets: list[str]) -> pl.DataFrame:
    """(yes, t, mid) at every touch change of the YES tokens (`book_events`: price or size on either side)."""
    tb = book_events(tob, assets)
    return tb.select("yes", "t", ((pl.col("bid") + pl.col("ask")) / 2).alias("mid")).filter(pl.col("mid").is_finite())


def mid_stream(tob: pl.DataFrame, assets: list[str], fair_sec: pl.DataFrame) -> pl.DataFrame:
    """(yes, t, p, v2): the mid at every instant it changed. Why drop unchanged rows: the fair value is piecewise
    constant between rows, so a row with the same value only costs the engine a decision (as `fair_ticks` does)."""
    s = touch_mids(tob, assets).sort("yes", "t").with_columns(pl.col("mid").clip(P_CLIP, 1 - P_CLIP).alias("p"))
    s = s.filter((pl.col("p") != pl.col("p").shift(1).over("yes")).fill_null(True))
    return _with_v2(s.select("yes", "t", "p"), fair_sec)


def w2_stream(tob: pl.DataFrame, assets: list[str], fair_sec: pl.DataFrame, fc: pl.DataFrame, col: str, tok: pl.DataFrame,
              max_age_ns: int = STEP_NS) -> pl.DataFrame:
    """(yes, t, p, v2): logistic(logit(mid_t) + ŷ_latest) at the union of touch-change and grid instants.
    `fc` is the day's forecast stream (t, win, <col>), `tok` maps win → yes."""
    tm = touch_mids(tob, assets)
    g = (fc.select("t", "win", pl.col(col).alias("yh")).join(tok, on="win", how="inner").filter(pl.col("yes").is_in(assets))
         .select("yes", "t", "yh", pl.col("t").alias("t_g")).sort("yes", "t"))
    u = (pl.concat([tm.select("yes", "t"), g.select("yes", "t")]).unique(["yes", "t"]).sort("yes", "t")
         .join_asof(tm.sort("t"), on="t", by="yes", strategy="backward")   # the latest touch ≤ t
         .join_asof(g.sort("t"), on="t", by="yes", strategy="backward")    # the latest forecast stamp ≤ t
         .drop_nulls("mid"))
    # Why `≤ max_age`: a forecast stamped g is the state in (g − 100 ms, g]; past the next stamp it is stale, see module doc
    fresh = (pl.col("t") - pl.col("t_g")) <= max_age_ns
    yh = pl.when(fresh & pl.col("yh").is_finite()).then(pl.col("yh")).otherwise(0.0)
    x = pl.Series(_logit(u["mid"].to_numpy())) + u.select(yh.alias("yh"))["yh"]
    p = 1.0 / (1.0 + np.exp(-x.to_numpy()))
    u = u.with_columns(pl.Series("p", np.clip(p, P_CLIP, 1 - P_CLIP)))
    u = u.filter((pl.col("p") != pl.col("p").shift(1).over("yes")).fill_null(True))
    return _with_v2(u.select("yes", "t", "p"), fair_sec)


def _stream_stats(name: str, s: pl.DataFrame, base: pl.DataFrame) -> dict:
    """Ticks and, at the base stream's whole seconds, the mean and RMS of logit(p_variant) − logit(p_base) in cents
    (× p(1−p)): for `mid` this is the Stoikov adjustment plus the anchor, the two pieces the variant removes."""
    b = base.filter(pl.col("t") % NS == 0).select("yes", "t", pl.col("p").alias("pb")).sort("yes", "t")
    j = b.join_asof(s.select("yes", "t", pl.col("p").alias("pv")).sort("t"), on="t", by="yes", strategy="backward").drop_nulls("pv")
    d_c = 100 * (j["pv"] - j["pb"]).to_numpy()
    return {"ticks": int(s.height), "ticks_between_seconds": int(s.filter(pl.col("t") % NS != 0).height), "sec_rows_compared": int(j.height),
            "diff_vs_base_mean_c": float(np.mean(d_c)) if len(d_c) else None, "diff_vs_base_rms_c": float(np.sqrt(np.mean(d_c ** 2))) if len(d_c) else None,
            "diff_vs_base_mean_abs_c": float(np.mean(np.abs(d_c))) if len(d_c) else None}


def _rss_gb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e9  # macOS reports bytes


def run_day(d: str, sel: pl.DataFrame, cf: dict, res: dict, idx: pl.DataFrame, rk: float, stream_root: Path, sim_root: Path, fair_root: Path,
            data_dirs: list[Path], spot_root: Path, lat_ms: float, models: tuple[str, ...]) -> tuple[pl.DataFrame, dict]:
    row = sel.filter(pl.col("date") == d)
    c = cf[row["cfg"][0]]
    seed = res["dates"].index(d) if d in res["dates"] else 0
    t0 = time.time()
    S = load_sim_day(d, fair_root, data_dirs, spot_root, sim_root / d / "fair_sec.parquet", idx, fair_mode=res.get("fair_mode", "event"))
    P = Dy.prepare(S, d)
    assets = S["segments"].filter(pl.col("family") == "btc_15m")["yes"].unique().to_list()
    tok = idx.filter((pl.col("family") == "btc_15m") & (pl.col("oi") == 0)).select(pl.col("t_start_s").alias("win"), "yes").unique("win")
    fc = read_stream(stream_root / f"{d}.parquet")
    streams = {"mid": mid_stream(S["tob"], assets, S["fair_sec"])}
    for name, col in STREAM_COL.items():
        streams[name] = w2_stream(S["tob"], assets, S["fair_sec"], fc, col, tok)
    variants = {"base": P, **{k: swap_fair(P, v) for k, v in streams.items()}}
    meta = {"cfg": c, "seed": seed, "fold": row["fold"][0], "load_s": round(time.time() - t0, 1), "forecast_rows": fc.height,
            "streams": {"base": _stream_stats("base", S["fair"], S["fair"]), **{k: _stream_stats(k, v, S["fair"]) for k, v in streams.items()}}}
    Ws = []
    for name, Pv in variants.items():
        for model in models:
            R = Dy.run_day(Pv, 3, X.prm_of(c), model=model, lat_ms=lat_ms, seed=seed)
            a = A.attribute(R["fills"], S["fair"], R["segments"], rk)  # Why the base stream: one yardstick for every variant
            w = A.per_window(a, R["segments"], X.SIZE)
            Ws.append(w.with_columns(pl.lit(d).alias("date"), pl.lit(name).alias("variant"), pl.lit(model).alias("model"), pl.lit(row["fold"][0]).alias("fold")))
            log.info("%s %-8s %-7s: %d windows, pnl %8.2f, mm %8.2f, fills %4d, c2/share %.2f ¢", d, name, model, w.height, w["pnl"].sum(),
                     (w["c1_spread"] + w["c2_adverse"] + w["c4_rebate"]).sum(), w["fills"].sum(), 100 * w["c2_adverse"].sum() / max(w["shares"].sum(), 1e-9))
    meta["peak_rss_gb"] = round(_rss_gb(), 2)
    meta["day_s"] = round(time.time() - t0, 1)
    return pl.concat(Ws, how="diagonal_relaxed"), meta


def aggregate(W: pl.DataFrame, days: list[str], label: str) -> pl.DataFrame:
    """Per (variant, model) over `days`: windows, fills, shares, ①②③④ (USD), the edge ①+②+④ per window with its SE,
    the paired difference to base per window with its SE (window = unit of independence), days the variant beats
    base (per-day mean paired difference > 0), ② per filled share in ¢, worst window."""
    g = W.filter(pl.col("date").is_in(days)).with_columns((pl.col("c1_spread") + pl.col("c2_adverse") + pl.col("c4_rebate")).alias("mm"))
    b = g.filter(pl.col("variant") == "base").select("date", "model", "yes", pl.col("mm").alias("mm_b"))
    g = g.join(b, on=["date", "model", "yes"], how="left").with_columns((pl.col("mm") - pl.col("mm_b")).alias("dmm"))
    rows = []
    for (v, mdl), x in g.group_by("variant", "model", maintain_order=True):
        n = x.height
        d = x["dmm"].drop_nulls().to_numpy()
        by_day = x.group_by("date").agg(pl.col("dmm").mean()).sort("date")
        rows.append({"block": label, "variant": v, "model": mdl, "days": int(x["date"].n_unique()), "windows": n, "fills": int(x["fills"].sum()),
                     "shares": float(x["shares"].sum()), **{t: float(x[t].sum()) for t in TERMS}, "mm_edge": float(x["mm"].sum()),
                     "mm_per_window": float(x["mm"].mean()), "mm_se": float(x["mm"].std(ddof=1) / np.sqrt(n)) if n > 1 else None,
                     "diff_per_window": float(d.mean()) if len(d) else None, "diff_se": float(d.std(ddof=1) / np.sqrt(len(d))) if len(d) > 1 else None,
                     "days_won": int((by_day["dmm"] > 0).sum()), "c2_per_share_c": float(100 * x["c2_adverse"].sum() / max(x["shares"].sum(), 1e-9)),
                     "worst_window": float(x["pnl"].min()), "pnl_per_window": float(x["pnl"].mean())})
    order = {v: i for i, v in enumerate(VARIANTS)}
    return pl.DataFrame(rows).sort(pl.col("model"), pl.col("variant").replace_strict(order, return_dtype=pl.Int64))


def run(days: list[str], stream_root: Path = Path("reports/fv/stream_perp"), out: Path = Path("reports/sim_fv"), sim_root: Path = Path("reports/sim"),
        fair_root: Path = Path("reports/fair"), data_dirs: list[Path] | None = None, spot_root: Path = Path("data_vps"), lat_ms: float = X.LAT_BASE,
        models: tuple[str, ...] = MODELS, max_rss_gb: float = 5.0) -> Path:
    data_dirs = data_dirs or [Path("data_vps"), Path("data")]
    out.mkdir(parents=True, exist_ok=True)
    (out / "days").mkdir(exist_ok=True)
    res = json.loads((sim_root / "sim.json").read_text())
    sel = pl.DataFrame(json.loads((sim_root / "sim_params.json").read_text())["selected"]).filter(pl.col("rung") == 3)
    cf = {c["cfg"]: c for c in X.all_configs()}
    idx = market_index(pl.read_parquet(fair_root / "reference" / "markets_ref.parquet"))
    rk = rebate_k(fee_table(data_dirs))["btc_15m"]
    meta_path = out / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {"days": {}, "skipped": {}}
    for d in days:
        if (out / "days" / f"{d}.parquet").exists():
            log.info("%s: done before, kept", d)
            continue
        if not sel.filter(pl.col("date") == d).height:
            meta["skipped"][d] = "no selected rung-3 setting"; log.warning("%s: %s; skipped", d, meta["skipped"][d]); continue
        if not (stream_root / f"{d}.parquet").exists():
            meta["skipped"][d] = "no W2 forecast stream"; log.warning("%s: %s; skipped", d, meta["skipped"][d]); continue
        W, m = run_day(d, sel, cf, res, idx, rk, stream_root, sim_root, fair_root, data_dirs, spot_root, lat_ms, models)
        W.write_parquet(out / "days" / f"{d}.parquet")
        meta["days"][d] = m
        meta |= {"lat_ms": lat_ms, "models": list(models), "variants": list(VARIANTS), "stream_root": str(stream_root), "fair_mode": res.get("fair_mode")}
        meta_path.write_text(json.dumps(meta, indent=1, default=str))
        log.info("%s done in %.0f s, peak RSS %.2f GB", d, m["day_s"], m["peak_rss_gb"])
        if m["peak_rss_gb"] > max_rss_gb:
            log.error("peak RSS %.2f GB above the %.1f GB limit; stopping (memory: no heavy runs on the laptop)", m["peak_rss_gb"], max_rss_gb)
            break
    files = sorted((out / "days").glob("*.parquet"))
    if not files:
        return out
    W = pl.concat([pl.read_parquet(f) for f in files], how="diagonal_relaxed")
    W.write_parquet(out / "windows.parquet")
    summary(W).write_csv(out / "summary.csv")
    test = [d for d in sorted(W["date"].unique()) if d != res.get("lockbox")]
    T = pl.concat([aggregate(W, test, "test"), aggregate(W, [res["lockbox"]], "lockbox")] if res.get("lockbox") in W["date"].to_list() else [aggregate(W, test, "test")])
    T.write_csv(out / "table.csv")
    return out


def main(argv: list[str] | None = None) -> None:
    import argparse

    from ..fv.__main__ import parse_days

    ap = argparse.ArgumentParser(prog="polymm.sim.fv_ab")
    ap.add_argument("--days", default="2026-11-09..2026-11-20")
    ap.add_argument("--out", default="reports/sim_fv")
    ap.add_argument("--stream-root", default="reports/fv/stream_perp")
    ap.add_argument("--max-rss-gb", type=float, default=5.0)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    run(parse_days(a.days), stream_root=Path(a.stream_root), out=Path(a.out), max_rss_gb=a.max_rss_gb)


if __name__ == "__main__":
    main()
