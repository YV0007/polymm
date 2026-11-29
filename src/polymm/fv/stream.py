"""The core linear W2 forecast as a stream the simulator can quote off (research/fv_sim_rung3.md, D-064), at all eight
horizons of the contract (D-066).

For each day d, the dictionary model is fitted on the cached statistics of the days BEFORE d (`DayStore.pieces`, the
same W2 fit the judge scores, D-062), d's own table is built, and the forecast ŷ_t(h) = Σ_j β_j(h) z_{j,t} is written at
every 100 ms grid stamp where all features are finite:

    reports/fv/stream_<source>/<day>.parquet
        t          grid stamp, ns since the epoch (UTC), on the 100 ms grid
        win        start of the 15-minute contract the row belongs to, s since the epoch
        x, p       the Polymarket mid at t in log-odds and in price
        yhat_<h>   forecast of x_{t+h} − x_t in log-odds, one column per horizon h in seconds:
                   yhat_0.1, yhat_0.25, yhat_0.5, yhat_1, yhat_2, yhat_5, yhat_30, yhat_60
        score_ok   the row is inside the judge's scored region (first 30 s and last 60 s of a contract excluded)
        last_ok    the row is in the last minute of a contract (never fitted; carried for the simulator)

    p_hat(h) = σ(x + yhat_<h>) is the forecast price. The BTC features come from C.BTC_SOURCE (perp by default, D-066);
    meta.json records the source, the config hash, the features and, per day, the training days and the fitted β.

Out of sample by construction: the fit never sees day d or any later day. A grid stamp t holds the updates in
(t − 100 ms, t] (`data._bin_of` is a ceil bin), so a forecast stamped t is known at t and may be used from t on.

Why the last minute is kept: the judge never fits or scores the last 60 s of a contract (EDGE_S), but the
simulator quotes there until `end_s` pulls the orders, so the forecast is carried where its inputs are finite
and flagged `last_ok` so a reader can split the two regimes.

Why every horizon and not the two quote horizons (D-064 wrote yhat_025 and yhat_1 only): the stream is also the
hand-over format of the fair value, and a consumer choosing its own resting horizon must not need the harness.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import polars as pl

from . import config as C
from . import fit as F
from . import stats as S
from .judge import DayStore

log = logging.getLogger(__name__)

FEATS = ["m0", "m1", "m2", "m3", "m4", "u0", "u1", "b0"]  # the core set: age bands (D-062) + the size term (D-065)


def _h_label(h: float) -> str:
    """0.25 → '0.25', 1.0 → '1', 60.0 → '60': the horizon in seconds, no trailing zeros."""
    return f"{h:g}"


YHAT_COLS = {f"yhat_{_h_label(h)}": h for h in C.HORIZONS_S}  # column → horizon (s)
LEGACY_COLS = {"yhat_025": "yhat_0.25"}  # D-064 streams; `read_stream` renames them so old files still load


def yhat_col(h: float) -> str:
    """Column name of the forecast at horizon h (s); raises if h is not a contract horizon."""
    if h not in C.HORIZONS_S:
        raise KeyError(f"{h} s is not one of the contract horizons {C.HORIZONS_S}")
    return f"yhat_{_h_label(h)}"


def read_stream(path: Path) -> pl.DataFrame:
    """A day's stream with current column names (renames the two-horizon columns of the D-064 files)."""
    s = pl.read_parquet(path)
    return s.rename({k: v for k, v in LEGACY_COLS.items() if k in s.columns and v not in s.columns})


def fit_before(store: DayStore, day: str, train_days: list[str]) -> dict:
    """W2 dictionary fit on the days strictly before `day` (never on `day` or later)."""
    tr = [d for d in train_days if d < day]
    if len(tr) < C.MIN_TRAIN_DAYS:
        raise ValueError(f"{day}: only {len(tr)} training days before it; the judge needs {C.MIN_TRAIN_DAYS}")
    stats = [store.pieces(d)["stats"] for d in tr]
    fit = F.fit_dictionary(stats, C.SCORED_WEIGHTING)
    fit["train_days"] = tr
    return fit


def day_stream(t: dict, fit: dict) -> pl.DataFrame:
    """The forecast rows of one day table: grid rows with all features finite and (score_ok or last_ok)."""
    Z = S.design(t, fit["feats"])
    finite = np.all(np.isfinite(Z), axis=1)
    keep = finite & (t["score_ok"] | t["last_ok"])
    # Why no NaN → 0 here: the judge's `forecasts` zero-fills so every scored row has a number; the stream
    # instead leaves such rows out, and the simulator falls back to the mid (no forecast → mid)
    yh = F.predict(fit["A"], Z[keep])  # H × N
    cols = {"t": t["t"][keep], "win": t["win"][keep].astype(np.int64), "x": t["x"][keep].astype(np.float64), "p": t["p"][keep].astype(np.float64)}
    for name, h in YHAT_COLS.items():
        cols[name] = yh[C.HORIZONS_S.index(h)]
    cols["score_ok"] = t["score_ok"][keep]
    cols["last_ok"] = t["last_ok"][keep]
    return pl.DataFrame(cols).sort("t")


def write_streams(store: DayStore, days: list[str], train_days: list[str], out: Path) -> dict[str, dict]:
    """One parquet per day in `days`, each from a fit on the days of `train_days` before it. Returns per-day meta."""
    out.mkdir(parents=True, exist_ok=True)
    meta = {}
    for d in days:
        fit = fit_before(store, d, train_days)
        t = store.table(d)
        s = day_stream(t, fit)
        s.write_parquet(out / f"{d}.parquet")
        pq = s["p"].to_numpy() * (1 - s["p"].to_numpy())
        # Why the sd in cents: ŷ is in log-odds; × p(1−p) × 100 is the cent move it implies, the unit the judge scores
        sd_c = {name: float(100 * np.std(s[name].to_numpy() * pq)) for name in YHAT_COLS}
        meta[d] = {"train_days": fit["train_days"], "lam": fit["lam"], "rows": s.height, "rows_score_ok": int(s["score_ok"].sum()),
                   "rows_last_ok": int(s["last_ok"].sum()), "grid_rows": int(len(t["t"])), "yhat_sd_c": sd_c,
                   "beta": {name: {f: float(fit["B"][j, C.HORIZONS_S.index(h)]) for j, f in enumerate(fit["feats"])} for name, h in YHAT_COLS.items()}}
        log.info("%s: fit on %d days (λ=%g), %d forecast rows of %d grid rows, ŷ sd %.3f ¢ (0.25 s) %.3f ¢ (1 s)", d, len(fit["train_days"]),
                 fit["lam"], s.height, len(t["t"]), sd_c[yhat_col(0.25)], sd_c[yhat_col(1.0)])
        store._tables.pop(d, None)  # Why: one table is ~100 MB and nothing reuses it; keep the laptop's memory flat
    return meta


def main(argv: list[str] | None = None) -> None:
    import argparse
    import json

    from .__main__ import parse_days

    ap = argparse.ArgumentParser(prog="polymm.fv.stream")
    ap.add_argument("--days", default="2026-11-16..2026-11-24")
    ap.add_argument("--train-days", default="2026-11-14..2026-11-24", help="the pool the fit draws from; only days before each stream day are used")
    ap.add_argument("--feats", default=",".join(FEATS))
    ap.add_argument("--btc-source", default=C.BTC_SOURCE, choices=C._BTC_SOURCES,
                    help="the BTC reference series (D-066, D-071: the composite by default); the hash and cache keys follow it")
    ap.add_argument("--root", default="data_vps")
    ap.add_argument("--ref", default="reports/fair/reference/markets_ref.parquet")
    ap.add_argument("--cache", default="reports/fv/cache")
    ap.add_argument("--out", default=None, help="default reports/fv/stream_<btc-source>")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    C.set_btc_source(a.btc_source)
    feats = a.feats.split(",")
    out = Path(a.out) if a.out else Path("reports/fv") / f"stream_{C.BTC_SOURCE}"
    log.info("btc source %s, config hash %s, feats %s → %s", C.BTC_SOURCE, C.config_hash(), feats, out)
    store = DayStore(Path(a.root), Path(a.ref), Path(a.cache), feats)
    meta = write_streams(store, parse_days(a.days), parse_days(a.train_days), out)
    (out / "meta.json").write_text(json.dumps({"config_hash": C.config_hash(), "btc_source": C.BTC_SOURCE, "feats": feats, "weighting": C.SCORED_WEIGHTING,
                                               "horizons_s": list(C.HORIZONS_S), "columns": {k: f"forecast of x(t+{_h_label(h)} s) − x(t), log-odds" for k, h in YHAT_COLS.items()},
                                               "days": meta}, indent=1))


if __name__ == "__main__":
    main()
