"""Q2–Q4 tables pooled from per-day sums (D-037): the pooled step never holds more than one
day's probes, however many days there are.

    day_sums(P)      one day's (or one token batch's) probes → dict of small additive tables:
                     cluster sums (n, W = Σw, S = Σwx per group × cluster) for every mean table,
                     counts for stop_mix, fills / resting ns for intensity, sums for capacity, and
                     the fill model's training rows. The calls are the same as the old all-at-once
                     analysis, with agg=cluster_sums.
    merge(name, t)   add up sums of the same key (token batches of one day, or all days)
    pool(days, ...)  stacked day sums → the same tables (and R pieces) the old code computed
                     from all probes at once: pooled_mean, then the same post-processing
                     (wide, back-of-queue penalty, x*, Gate verdict, λ fit, walk-forward fill model).

Why exact, not approximate: mean and clustered SE need only (n, W, S) per cluster, and a
cluster that spans two days (a Fed market) is merged by adding its two days' sums before the
SE is formed. Numbers equal the all-at-once ones up to summation order (≤ 1e-12 relative).
"""
from __future__ import annotations

import polars as pl

from ..markouts.stats import cluster_sums, merge_sums, pooled_mean, wide
from . import analysis as A

# Bump when what a day's sums contain changes: --reuse then recomputes them from probes.parquet.
SUMS_VERSION = 1

MEAN_TABLES = ("fill_type", "fill_day", "fill_x", "fill_spread", "fill_imb", "fill_minute", "tox_type", "tox_x", "tox_through",
               "value_type", "value_type_norebate", "value_x", "value_spread", "value_imb", "value_day", "latency", "gate_ours",
               "cancel_latency")
TOX_BY = {"tox_type": ["family", "model", "type"], "tox_x": ["model", "qpos"], "tox_through": ["model", "type", "via"]}
SUM_COLS = {"intensity": ("fills", "ns", "n"), "capacity": ("placements", "fills", "shares", "usd"), "stop_mix": ("len",)}
ROWS = ("fill_rows",)  # kept as rows, not summed


def as_read(P: pl.DataFrame) -> pl.DataFrame:
    """Probes as the analysis reads them from probes.parquet (stop as text, Float32 → Float64).
    Why apply it to in-memory batches too: sums then equal those computed from the written file."""
    return P.with_columns(pl.col("stop").cast(pl.String), pl.col(pl.Float32).cast(pl.Float64))


def day_sums(P: pl.DataFrame) -> dict[str, pl.DataFrame]:
    """The old run_queue analysis loop, one row set at a time. P: probes as read (as_read)."""
    S: dict[str, list] = {}
    cs = cluster_sums

    def add(name, t, pol):
        if t is not None and t.height:
            S.setdefault(name, []).append(t.with_columns(pl.lit(pol).alias("policy")))

    S["stop_mix"] = [A.stop_mix_counts(P)]
    S["fill_rows"] = [A.fill_rows(P)]
    for pol in A.POLICIES:
        Pp = A.apply_policy(P, pol)
        grid = Pp.filter(pl.col("design") == "grid")
        btc = grid.filter(pl.col("family") == "btc_15m")
        # ---- Q2 fill probability ----------------------------------------------------------------
        add("fill_type", A.fill_prob(grid, ["family", "type"], agg=cs), pol)
        add("fill_day", A.fill_prob(grid, ["family", "type", "date"], models=("pess", "matched"), Ts=(10, 60), agg=cs), pol)
        add("fill_x", A.fill_prob(btc.filter(pl.col("type") == "touch"), ["qtb"], Ts=(1, 10, 60), agg=cs), pol)
        add("fill_spread", A.fill_prob(btc, ["type", "spread_b"], models=("pess", "matched"), Ts=(10, 60), agg=cs), pol)
        if pol == "passive":
            add("fill_imb", A.fill_prob(btc, ["type", "imb_b"], models=("matched",), Ts=(10, 60), agg=cs), pol)
            add("fill_minute", A.fill_prob(btc.filter(pl.col("type") == "touch"), ["minute"], models=("matched",), Ts=(10, 60), agg=cs), pol)
            for m in ("pess", "matched"):
                add("intensity", A.intensity_cells(grid, m), pol)
        # ---- Q3 toxicity of our fills -------------------------------------------------------------
        F = A.fills_long(grid)
        if F.height:
            add("tox_type", A.toxicity(F, ["family", "model", "type"], agg=cs), pol)
            add("tox_x", A.toxicity(F.filter((pl.col("family") == "btc_15m") & pl.col("qpos").is_not_null()), ["model", "qpos"], agg=cs), pol)
            add("tox_through", A.toxicity(F.filter(pl.col("family") == "btc_15m").with_columns(
                pl.when(pl.col("through")).then(pl.lit("through")).otherwise(pl.lit("at our level")).alias("via")), ["model", "type", "via"], agg=cs), pol)
        del F
        # ---- Q4 value of a placement --------------------------------------------------------------
        add("value_type", A.value(grid, ["family", "type"], agg=cs), pol)
        add("value_type_norebate", A.value(grid, ["family", "type"], rebate=False, agg=cs), pol)
        add("value_x", A.value(btc.filter(pl.col("type") == "touch"), ["family", "qtb"], agg=cs), pol)
        add("value_spread", A.value(btc, ["type", "spread_b"], models=("pess", "matched"), agg=cs), pol)
        add("value_imb", A.value(btc, ["type", "imb_b"], models=("matched",), agg=cs), pol)
        add("value_day", A.value(grid, ["family", "type", "date"], models=("pess", "matched"), agg=cs), pol)
        add("latency", A.latency(Pp.filter(pl.col("family") == "btc_15m"), agg=cs), pol)
        add("gate_ours", A.gate_table(Pp, agg=cs), pol)
        if pol == "passive":  # the fill amount is the passive path's (audit finding 4)
            add("capacity", A.capacity_cells(Pp), pol)
        del Pp, grid, btc
    # cancel latency: what each millisecond of cancel delay costs (stale policy, BTC 15m grid)
    for lc in A.CANCEL_LAT_MS:
        Pc = A.apply_policy(P.filter((pl.col("family") == "btc_15m") & (pl.col("design") == "grid")), "stale", lc)
        add("cancel_latency", A.value(Pc, ["type"], models=("pess", "matched"), agg=cs).with_columns(pl.lit(lc).alias("lc_ms")), "stale")
    return {k: merge(k, pl.concat(v, how="diagonal_relaxed")) for k, v in S.items() if v}


def merge(name: str, t: pl.DataFrame) -> pl.DataFrame:
    """Add up rows with the same key (and, for mean tables, the same cluster)."""
    if t is None or not t.height or name in ROWS:
        return t
    if name in SUM_COLS:
        keys = [k for k in t.columns if k not in SUM_COLS[name]]
        return t.group_by(keys).agg(*[pl.col(c).sum() for c in SUM_COLS[name]]).select(t.columns)
    return merge_sums(t)


def _policy_last(t: pl.DataFrame) -> pl.DataFrame:
    return t.select([c for c in t.columns if c != "policy"] + ["policy"]) if "policy" in t.columns else t


def pool(days: dict[str, dict[str, pl.DataFrame]], dates: list[str]) -> tuple[dict[str, pl.DataFrame], dict]:
    """days: date → that day's sums (day_sums, merged). Returns the tables T and the R pieces
    (fill_model_coefs, intensity_fit, x_star, gate_ours) run_queue used to compute from P."""
    def stacked(name):
        parts = [s[name] for s in days.values() if name in s and s[name] is not None and s[name].height]
        return pl.concat(parts, how="diagonal_relaxed") if parts else None

    T: dict[str, pl.DataFrame] = {}
    R: dict = {"x_star": {}, "gate_ours": {}, "intensity_fit": {}}
    for name in MEAN_TABLES:
        s = stacked(name)
        if s is None:
            continue
        t = pooled_mean(s)
        if name in TOX_BY:
            # Why policy in the pivot index: the old code pivoted each policy's table separately
            t = wide(t, TOX_BY[name] + ["policy"])
            if name == "tox_x":
                t = A.back_of_queue_penalty(t, ["model", "policy"])
        T[name] = _policy_last(t)
    for pol in A.POLICIES:
        vx = T.get("value_x")
        vx = vx.filter(pl.col("policy") == pol).drop("policy") if vx is not None else None
        R["x_star"][pol] = A.x_star(vx) if vx is not None and vx.height else {}
        g = T.get("gate_ours")
        R["gate_ours"][pol] = A.gate_verdict(g.filter(pl.col("policy") == pol) if g is not None else None, dates[1:])
    if T.get("gate_ours") is not None:
        T["gate_ours"] = T["gate_ours"].sort("policy", "rebate", "model", "tau", "date")
    s = stacked("intensity")
    if s is not None:
        T["intensity"] = _policy_last(A.intensity_table(s))
        for m in ("pess", "matched"):
            R["intensity_fit"][m] = A.intensity_fit(T["intensity"].filter((pl.col("model") == m) & (pl.col("policy") == "passive")))
    s = stacked("capacity")
    if s is not None:
        T["capacity"] = _policy_last(A.capacity_table(s))
    s = stacked("stop_mix")
    if s is not None:
        T["stop_mix"] = A.stop_mix_table(s)
    rows = stacked("fill_rows")
    T["fill_model"], R["fill_model_coefs"] = A.fill_model_rows(rows, dates) if rows is not None else (pl.DataFrame(), {})
    return T, R
