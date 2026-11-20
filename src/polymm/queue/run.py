"""`polymm queue`: Q0–Q4 end to end. Per day: level streams + checks (Q0), probes (Q1), markouts of
probe fills, built one token batch at a time; the day's additive table sums; then the pooled
tables (Q2–Q4) from all days' sums, `queue_params.json` for the simulator, `summary.md`.

Memory (D-037): the build holds one token batch of one day; the pooling holds the days' small
sums plus the fill model's training rows, never all probes at once.

Outputs (reports/queue/, never in git):
    <date>/probes.parquet    one row per probe, lean columns, all four cancel models
    <date>/checks.json       Q0 checks (+ inputs_sha1, sums_version: what --reuse compares)
    <date>/sums/*.parquet    the day's cluster sums / counts / fill-model rows (pool.py)
    table_*.parquet          every table in the summary
    queue_params.json        what the simulator (stage 7) reads
    summary.md               machine-written tables; the write-up is research/queue_fill.md
"""
from __future__ import annotations

import gc
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

from ..markouts.fills import data_root, fee_table, market_index
from . import analysis as A
from .engine import MODELS, make_probes, simulate
from .events import checks_from_parts, load_day, token_batches, token_sizes
from .pool import SUMS_VERSION, as_read, day_sums, merge, pool

log = logging.getLogger(__name__)

LEAN_MODEL = ["t_first", "t_pre", "through", "filled5", "filled50", "filled200"]
LEAN_MK = ["h_fair", "M1_fair", "M5_fair", "M10_fair", "M30_fair", "M60_fair", "M_res"]
KEEP = ["pid", "date", "family", "condition_id", "yes", "t_start_s", "t_end_s", "design", "type", "s", "pk", "P", "lat_ms",
        "t_dec", "t_arr", "t_hi", "t_stop", "stop", "t_alone", "t_stale", "pos_arr", "x0", "spread_c", "imb_adv", "q_touch", "h_dec",
        "x0b", "qtb", "qpos", "spread_b", "imb_b", "minute",
        "rebate_c", *[f"{c}_{m}" for m in MODELS for c in LEAN_MODEL + LEAN_MK]]
# Why ~10 M rows per batch (level updates + top-of-book rows): a day has ~40–45 M of each; one
# batch then peaks around 1–2 GB instead of the whole day's ~10 GB (measured in D-037).
BATCH_ROWS = 10_000_000
TOUCH_N = 20_000
# old pid order (make_probes): design, side, type, latency blocks; inside a grid block BTC 15m first
DESIGN_RANK = {"grid": 0, "sweep": 1, "opening": 2}
TYPE_RANK = {"touch": 0, "behind": 1, "improve": 2}
LAT_RANK = {"grid": (128,), "sweep": (0, 50, 300, 1000), "opening": (128, 0, 50, 300, 1000)}
SUMS_FILE = "sums"


@dataclass
class QueueConfig:
    dates: list[str]
    fair_root: Path = Path("reports/fair")
    markouts_root: Path = Path("reports/markouts")
    out: Path = Path("reports/queue")
    data_dirs: list[Path] = field(default_factory=lambda: [Path("data_vps"), Path("data")])
    plot_dir: Path = Path("research/queue_fill")
    plots: bool = True
    reuse: bool = False
    batch_rows: int = BATCH_ROWS


def _lean(R: pl.DataFrame) -> pl.DataFrame:
    """The columns probes.parquet keeps, Float64 → Float32. Why the missing markout columns are
    added as nulls: a token batch can have no fill under some cancel model, and the day's file
    must have one schema (the whole-day build had the column, null for unfilled probes)."""
    R = R.with_columns([pl.lit(None, pl.Float32).alias(f"{c}_{m}") for m in MODELS for c in LEAN_MK if f"{c}_{m}" not in R.columns])
    R = R.select([c for c in KEEP if c in R.columns]).with_columns(pl.col(pl.Float64).cast(pl.Float32), pl.col("stop").cast(pl.Categorical))
    # Why keep the timestamps Int64: Float32 would round nanoseconds to ~minutes
    return R


def _pid_order(X: pl.DataFrame) -> pl.DataFrame:
    """One pid per probe of the day, in make_probes' block order (design, side, type, latency;
    BTC 15m first inside the grid), then decision time and token. Why: sim subsamples probes by
    pid % 7, so pids must not depend on how the tokens were batched; this order is also stable
    run to run (the old one left ties between tokens at the same instant to the sort)."""
    lat_rank = pl.concat([pl.DataFrame({"design": d, "lat_ms": list(l), "_lr": list(range(len(l)))}, schema_overrides={"lat_ms": X.schema["lat_ms"]})
                          for d, l in LAT_RANK.items()])
    return (X.join(lat_rank, on=["design", "lat_ms"], how="left")
            .with_columns(pl.col("design").replace_strict(DESIGN_RANK, default=9).alias("_dr"),
                          pl.col("type").replace_strict(TYPE_RANK, default=9).alias("_tr"),
                          (pl.col("s") != 1).alias("_sr"),
                          ((pl.col("design") == "grid") & (pl.col("family") != "btc_15m")).alias("_fr"))
            .sort("_dr", "_sr", "_tr", "_lr", "_fr", "t_dec", "yes", maintain_order=True)
            .drop("_dr", "_sr", "_tr", "_lr", "_fr", "pid").with_row_index("pid")
            .with_columns(pl.col("pid").cast(pl.UInt32)).select(X.columns))


def build_day(date: str, cfg: QueueConfig, idx: pl.DataFrame, fees: pl.DataFrame) -> tuple[pl.DataFrame, dict, dict]:
    """One day's probes, one token batch at a time. Returns (lean probes, Q0 checks, table sums)."""
    t0 = time.perf_counter()
    dd = cfg.fair_root / date
    root = data_root(dd, cfg.data_dirs, date)
    yes = sorted(idx.filter(pl.col("oi") == 0)["yes"].unique().to_list())
    sizes = token_sizes(dd, yes)
    batches = token_batches(sizes, cfg.batch_rows)
    n_touch = max(int(sizes["n_touch"].sum()), 1)
    fp = cfg.markouts_root / date / "fair_oos.parquet"
    if not fp.exists():
        log.warning("%s: no walk-forward fair series at %s (run polymm markouts first)", date, fp)
    leans, parts = [], []
    for bi, b in enumerate(batches):
        # Why a proportional share of the 20k touch-check instants: the batches together sample the
        # day like one 20k draw would (stratified by token instead of one draw; same estimand)
        nb = round(TOUCH_N * int(sizes.filter(pl.col("yes").is_in(b))["n_touch"].sum()) / n_touch)
        D = load_day(date, dd, root, idx, yes=b, touch_n=nb)
        P = make_probes(D["tob"], D["windows"], idx.filter(pl.col("yes").is_in(b)))
        fair = pl.scan_parquet(fp).filter(pl.col("asset_id").is_in(b)).collect() if fp.exists() else None
        R = simulate(P, D["levels"], D["trades"], D["tob"], fair)
        del P
        parts.append(D["check_parts"])
        R = A.add_features(R.with_columns(pl.lit(date).alias("date")), fair)
        R = A.probe_markouts(R, D["tob"], fair, fees)
        del D, fair
        L = _lean(R)
        del R
        if L.height:
            leans.append(L)
        gc.collect()
        log.info("queue %s: batch %d/%d, %d tokens, %d probes", date, bi + 1, len(batches), len(b), L.height)
    X = _pid_order(pl.concat(leans, how="diagonal_relaxed")) if leans else pl.DataFrame()
    chk = checks_from_parts(parts) | {"data_root": str(root), "probes": X.height, "batches": len(batches)}
    S = sums_in_chunks(X)
    chk["seconds"] = round(time.perf_counter() - t0, 1)
    return X, chk, S


# Why ~400k rows per chunk: one chunk as Float64 with the policy copies peaks well under 2 GB, and
# a day needs only 1–3 chunks (each chunk runs ~3.5k small queries, ~15 s of fixed overhead).
SUMS_CHUNK = 400_000


def sums_in_chunks(X: pl.DataFrame | Path, chunk: int = SUMS_CHUNK) -> dict:
    """A day's sums from its lean probes (in memory, or probes.parquet read slice by slice).
    Why chunks are exact: every sum is additive over any split of the rows; clusters are merged
    by key afterwards."""
    src = pl.scan_parquet(X) if isinstance(X, Path) else X.lazy()
    n = src.select(pl.len()).collect().item()
    sums: dict[str, list] = {}
    for off in range(0, n, chunk):
        for k, t in day_sums(as_read(src.slice(off, chunk).collect())).items():
            sums.setdefault(k, []).append(t)
        gc.collect()
    return {k: merge(k, pl.concat(v, how="diagonal_relaxed")) for k, v in sums.items()}


def write_sums(S: dict, d: Path) -> None:
    import shutil
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    for k, t in S.items():
        if t is not None and t.height:
            t.write_parquet(d / f"{k}.parquet")


def read_sums(d: Path) -> dict:
    return {f.stem: pl.read_parquet(f) for f in sorted(d.glob("*.parquet"))}


def _inputs_sha1(date: str, cfg: QueueConfig) -> str:
    """Fingerprint of a day's inputs. Why content, not mtime: the morning refresh rewrites every
    day's fair_oos.parquet even when nothing changed, and a day first run on partial data is redone
    in full later; --reuse must rebuild exactly the days whose inputs differ."""
    import hashlib
    h = hashlib.sha1()
    for f in (cfg.fair_root / date / "clean_windows_strict.parquet", cfg.fair_root / date / "quality.md",
              cfg.markouts_root / date / "fair_oos.parquet"):
        h.update(f.read_bytes() if f.exists() else b"missing")
    return h.hexdigest()


def run_queue(cfg: QueueConfig) -> dict:
    t0 = time.perf_counter()
    cfg.out.mkdir(parents=True, exist_ok=True)
    idx = market_index(pl.read_parquet(cfg.fair_root / "reference" / "markets_ref.parquet"))
    fees = fee_table(cfg.data_dirs)
    R: dict = {"dates": cfg.dates, "checks": {}}
    days: dict[str, dict] = {}
    for d in cfg.dates:
        pp, cp, sd = cfg.out / d / "probes.parquet", cfg.out / d / "checks.json", cfg.out / d / SUMS_FILE
        sha = _inputs_sha1(d, cfg)
        old = json.loads(cp.read_text()) if cp.exists() else {}
        same_inputs = cfg.reuse and pp.exists() and old.get("inputs_sha1") == sha
        if same_inputs and old.get("sums_version") == SUMS_VERSION and sd.exists():
            chk = old
        elif same_inputs:
            # probes are current but their sums are missing or from an older version: recompute
            # the sums only (seconds), not the probes (minutes)
            chk = old | {"sums_version": SUMS_VERSION}
            write_sums(sums_in_chunks(pp), sd)
            cp.write_text(json.dumps(chk, indent=1, default=str))
        else:
            X, chk, S = build_day(d, cfg, idx, fees)
            chk |= {"inputs_sha1": sha, "sums_version": SUMS_VERSION}
            (cfg.out / d).mkdir(parents=True, exist_ok=True)
            X.write_parquet(pp)
            write_sums(S, sd)
            # Why checks.json last: it is the commit point --reuse trusts
            cp.write_text(json.dumps(chk, indent=1, default=str))
            del X, S
            gc.collect()
        R["checks"][d] = chk
        log.info("queue %s: %s", d, chk)
        days[d] = read_sums(sd)
    T, Rp = pool(days, cfg.dates)
    R |= Rp
    del days
    # ---- calibration against stage 4: our touch fills vs the average maker fill -------------------
    sig = cfg.markouts_root / "table_signature.parquet"
    if sig.exists():
        s4 = pl.read_parquet(sig).filter((pl.col("family") == "btc_15m") & (pl.col("ref") == "fair") & (pl.col("sample") == "balanced") & pl.col("tau").is_in([0, 1, 60]))
        R["stage4_avg_maker"] = {int(r["tau"]): round(r["mean"], 3) for r in s4.iter_rows(named=True)}
    for name, t in T.items():
        if t is not None and t.height:
            t.write_parquet(cfg.out / f"table_{name}.parquet")
    R["probes"] = sum(int(c.get("probes", 0)) for c in R["checks"].values())
    R["seconds"] = round(time.perf_counter() - t0, 1)
    R["params_path"] = str(cfg.out / "queue_params.json")
    (cfg.out / "queue_params.json").write_text(json.dumps(params(T, R), indent=1, default=str))
    (cfg.out / "gate_ours.json").write_text(json.dumps(R, indent=1, default=str))
    if cfg.plots:
        from .plots import make_plots
        try:
            make_plots(T, R, cfg.plot_dir)
        except Exception:
            log.exception("plots failed")
    write_summary(R, T, cfg)
    return R


def params(T: dict, R: dict) -> dict:
    """What stage 7 reads: fill probabilities by type and queue bucket, A and k, a(x), x*, latency."""
    def rows(t, flt):
        return t.filter(flt).to_dicts() if t is not None and t.height else []
    return {
        "dates": R["dates"],
        "models": list(MODELS),
        "fill_prob_btc15m_by_type": rows(T.get("fill_type"), pl.col("family") == "btc_15m"),
        "fill_prob_btc15m_touch_by_touch_size": rows(T.get("fill_x"), pl.lit(True)),
        "intensity_fit": R.get("intensity_fit"),
        "toxicity_btc15m_by_queue_position": rows(T.get("tox_x"), pl.lit(True)),
        "fill_model_coefs": R.get("fill_model_coefs"),
        "x_star": R.get("x_star"),
        "gate_ours": R.get("gate_ours"),
    }


def _fmt(t: pl.DataFrame | None, cols: list[str], nd: int = 2) -> str:
    if t is None or not t.height:
        return "_(empty)_"
    cols = [c for c in cols if c in t.columns]
    def f(v):
        if v is None:
            return "–"
        if isinstance(v, float):
            return f"{v:,.{nd}f}"
        if isinstance(v, int):
            return f"{v:,}"
        return str(v)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(f(r[c]) for c in cols) + " |" for r in t.select(cols).iter_rows(named=True)]
    return "\n".join(lines)


def write_summary(R: dict, T: dict, cfg: QueueConfig) -> None:
    btc = pl.col("family") == "btc_15m"
    def t(name, flt=None, sort=None):
        x = T.get(name)
        if x is None or not x.height:
            return None
        x = x.filter(flt) if flt is not None else x
        return x.sort(sort) if sort else x
    S = [f"# Queue and fill model v1 (stage 5) — {', '.join(cfg.dates)}",
         "",
         f"Probes {R['probes']:,} · run {R['seconds']} s · units: cents per share, maker's view · one probe = one 5-share placement. "
         "Cancel models: pess (no cancel ahead of us), prop (uniform), matched (pseudo-L3 + prop), opt (all ahead). "
         "Policies: passive (no cancel rule), alone (cancel when our side moved through our price), stale (alone or fair value crossed our price); cancel latency 128 ms.",
         "", "## Q0 checks", ""]
    for d, c in R["checks"].items():
        S.append(f"- {d}: `{json.dumps(c, default=str)}`")
    S += ["", "## Gate A slice for our orders (step into a > 5¢ spread, 128 ms)", "",
          f"Verdict per policy `{R['gate_ours']}`", "",
          _fmt(t("gate_ours", sort=["policy", "rebate", "model", "tau", "date"]), ["policy", "rebate", "model", "tau", "date", "n", "n_clusters", "mean", "se"]),
          "", "## Q2 fill probability (grid probes, BTC 15m)", "",
          _fmt(t("fill_type", btc & pl.col("T").is_in([10, 60]), ["policy", "type", "T", "model"]), ["policy", "type", "T", "model", "n", "mean", "se"], 3),
          "", "### Ladder and Fed (descriptive, passive)", "",
          _fmt(t("fill_type", ~btc & (pl.col("policy") == "passive") & pl.col("T").is_in([60]) & pl.col("model").is_in(["pess", "matched"]), ["family", "type", "model"]),
               ["family", "type", "T", "model", "n", "mean", "se"], 3),
          "", "### BTC 15m touch, by touch size at the decision (q_touch, shares)", "",
          _fmt(t("fill_x", pl.col("model").is_in(["pess", "matched", "opt"]), ["policy", "T", "qtb", "model"]), ["policy", "T", "qtb", "model", "n", "mean", "se"], 3),
          "", "### Stop reasons", "", _fmt(T["stop_mix"], ["family", "design", "type", "stop", "len", "share"], 3),
          "", "### Fill intensity λ(δ) (fills per resting minute, passive) and the A–S fit", "", f"`{R['intensity_fit']}`", "",
          _fmt(t("intensity", btc), ["model", "delta", "fills", "minutes", "lam_per_min"], 3),
          "", "### Walk-forward fill model, P(fill ≤ 10 s), BTC 15m (passive, matched)", "",
          _fmt(T.get("fill_model"), ["test_day", "n", "rate", "auc", "brier", "brier_base"], 4),
          "", "## Q3 toxicity of our fills (fair reference)", "",
          _fmt(t("tox_type", btc, ["policy", "type", "model"]), ["policy", "type", "model", "n", "h", "M1", "M60", "a1", "a60", "through", "wait_s"]),
          "", "### BTC 15m by queue position taken (0 = improving order alone at a new best; else touch x0 on arrival); D = a(x) − a(0)", "",
          _fmt(t("tox_x", pl.col("model").is_in(["pess", "matched"]), ["policy", "model", "qpos"]), ["policy", "model", "qpos", "n", "h", "M1", "M60", "a1", "a60", "D1", "D60"]),
          "", "### BTC 15m: fills at our level vs the price trading through us", "",
          _fmt(t("tox_through", pl.col("model") == "matched", ["policy", "type", "via"]), ["policy", "type", "via", "n", "h", "M1", "M60", "a1", "a60"]),
          "", f"Stage-4 average maker fill (fair, balanced): `{R.get('stage4_avg_maker')}` (τ 0 = h)",
          "", "## Q4 value of a placement V (incl. rebate)", "",
          _fmt(t("value_type", btc, ["policy", "type", "tau", "model"]), ["policy", "type", "tau", "model", "n", "mean", "se"], 3),
          "", "### Without the rebate", "",
          _fmt(t("value_type_norebate", btc & pl.col("model").is_in(["pess", "matched"]), ["policy", "type", "tau", "model"]), ["policy", "type", "tau", "model", "n", "mean", "se"], 3),
          "", "### Ladder and Fed (descriptive)", "",
          _fmt(t("value_type", ~btc & (pl.col("model") == "matched"), ["family", "policy", "type", "tau"]), ["family", "policy", "type", "tau", "n", "mean", "se"], 3),
          "", "### BTC 15m touch by touch size at the decision", "", f"x* (first bucket with V < 0): `{R['x_star']}`", "",
          _fmt(t("value_x", pl.col("model").is_in(["pess", "matched"]), ["policy", "tau", "qtb", "model"]), ["policy", "tau", "qtb", "model", "n", "mean", "se"], 3),
          "", "### BTC 15m by spread", "", _fmt(t("value_spread", None, ["policy", "type", "spread_b", "tau", "model"]), ["policy", "type", "spread_b", "tau", "model", "n", "mean", "se"], 3),
          "", "### BTC 15m by adverse imbalance (matched)", "", _fmt(t("value_imb", None, ["policy", "type", "imb_b", "tau"]), ["policy", "type", "imb_b", "tau", "n", "mean", "se"], 3),
          "", "### Per day", "", _fmt(t("value_day", btc, ["policy", "type", "tau", "model", "date"]), ["policy", "type", "tau", "model", "date", "n", "mean", "se"], 3),
          "", "## Cancel latency (stale policy, BTC 15m grid): value per placement incl. rebate", "",
          _fmt(t("cancel_latency", None, ["type", "tau", "model", "lc_ms"]), ["type", "tau", "model", "lc_ms", "n", "mean", "se"], 3),
          "", "## Order latency: stepping into a spread opening (BTC 15m)", "",
          _fmt(t("latency", None, ["policy", "col", "lat_ms", "model", "T", "tau"]), ["policy", "col", "model", "T", "tau", "lat_ms", "n", "mean", "se"], 3),
          "", "## Capacity: a 50-share order stepping into every opening (matched, 60 s markout incl. rebate)", "",
          _fmt(t("capacity", None, ["policy", "family", "date", "spread_b"]), ["policy", "family", "date", "spread_b", "placements", "fills", "shares", "usd"], 2),
          "", "### Pseudo-L3 and x0 caveat", "",
          "x0 is read on arrival (after the latency), so it is descriptive only; decisions use the touch size at the decision (qtb)."]
    (cfg.out / "summary.md").write_text("\n".join(S) + "\n")
