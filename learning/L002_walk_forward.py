"""Lesson L002 quick test: why the judge splits by day, embargoes 60 s, holds out jump days and scores the last minute apart.

Run:  .venv/bin/python learning/L002_walk_forward.py            (about 10 s on the laptop)
Data: reports/takers/fills.parquet (D-055), the stand-in for the harness table which does not exist yet.
Problem: predict y = tM60, the 60 s mid change after a fill in cents (signed by the taker's direction),
from what BTC did in the last second (r_pre_1000, bps) and the time to expiry. The two properties that matter here are
the same as in the harness: targets that overlap in time (60 s windows share future) and days that differ in regime.
"""
from __future__ import annotations

import numpy as np
import polars as pl

COLS = ["date", "condition_id", "t_exch_ms", "tte_s", "r_pre_1000", "tM5", "tM60"]
raw = pl.read_parquet("reports/takers/fills.parquet", columns=COLS).sort("condition_id", "t_exch_ms")
f = raw.drop_nulls(["tM60", "r_pre_1000"])            # the 60 s target exists only when 60 s of market remain
days = sorted(f["date"].unique().to_list())


def r2(y: np.ndarray, yhat: np.ndarray) -> float:
    """Fraction of the target's variance the forecast explains; 0 = as good as the mean, < 0 = worse than the mean."""
    return 1 - ((y - yhat) ** 2).sum() / ((y - y.mean()) ** 2).sum()


# ---------------------------------------------------------------- 1. how long does the target stay correlated with itself?
# Two fills 1 s apart in the same market have 60 s targets that share 59 s of the same future: they are almost one observation.
g = f.with_columns(pl.col("tM60").shift(-1).over("condition_id").alias("y_next"),
                   ((pl.col("t_exch_ms").shift(-1).over("condition_id") - pl.col("t_exch_ms")) / 1000).alias("gap_s")).drop_nulls("y_next")
edges = [0, 1, 5, 15, 30, 60, 120, 300]
print("1. correlation of a fill's 60 s target with the NEXT fill's target in the same market, by time gap")
for lo, hi in zip(edges[:-1], edges[1:]):
    s = g.filter((pl.col("gap_s") >= lo) & (pl.col("gap_s") < hi))
    print(f"   gap {lo:4d}-{hi:4d} s: corr = {np.corrcoef(s['tM60'], s['y_next'])[0, 1]:+.3f}   (n = {s.height:,})")

# ---------------------------------------------------------------- 2. two models
# (i)  cell model: mean target in a (BTC pre-move bin x minute-to-expiry) cell. Low capacity, a sensible first model.
# (ii) neighbour model: if a TRAINING fill in the same market lies within `tol` seconds of the test fill, predict its target;
#      otherwise fall back to the cell model. High capacity: it can memorise. Memorising is what a leaky split rewards.
r_edges = np.quantile(f["r_pre_1000"].to_numpy(), np.linspace(0, 1, 41))[1:-1]
f = f.with_columns(pl.Series("rb", np.searchsorted(r_edges, f["r_pre_1000"].to_numpy())),   # Why: searchsorted = quantile bin id
                   (pl.col("tte_s") // 60).cast(pl.Int32).alias("tb"))


def predict_cells(train: pl.DataFrame, test: pl.DataFrame) -> np.ndarray:
    cell = train.group_by("rb", "tb").agg(pl.col("tM60").mean().alias("mu"))
    return test.join(cell, on=["rb", "tb"], how="left")["mu"].fill_null(train["tM60"].mean()).to_numpy()


def window_mean(key: np.ndarray, y: np.ndarray, w: np.ndarray, lo_ms: int, hi_ms: int) -> tuple[np.ndarray, np.ndarray]:
    """For every row, the mean of y over rows with key in [key + lo, key + hi] and w = 1, excluding the row itself.

    Why cumsum + searchsorted: window sums over a sorted axis in O(n log n) with no Python loop. `key` is the time in ms
    plus a huge per-market offset, so windows never cross markets.
    """
    cs_y, cs_w = np.concatenate([[0.0], np.cumsum(y * w)]), np.concatenate([[0.0], np.cumsum(w)])
    i0, i1 = np.searchsorted(key, key + lo_ms, "left"), np.searchsorted(key, key + hi_ms, "right")
    sum_y, cnt = cs_y[i1] - cs_y[i0] - y * w, cs_w[i1] - cs_w[i0] - w        # subtract self
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(cnt > 0, sum_y / cnt, np.nan), cnt


def predict_neighbour(train: pl.DataFrame, test: pl.DataFrame, lo_ms: int, hi_ms: int) -> tuple[np.ndarray, float]:
    """Neighbour model: beta x (mean 60 s target of TRAINING fills within [lo, hi] ms in the same market), else the cell model.

    beta is fitted on the training set alone (each training fill against its own training neighbours), so nothing from the
    test set enters the fit. The leak, when there is one, comes from the split: a training fill's target is a piece of the
    test fill's future.
    """
    both = pl.concat([train.with_columns(pl.lit(1.0).alias("w")), test.with_columns(pl.lit(0.0).alias("w"))]).sort("condition_id", "t_exch_ms")
    mkt = both["condition_id"].rle_id().to_numpy().astype(np.int64)
    key = mkt * 10**12 + both["t_exch_ms"].to_numpy()
    nb, cnt = window_mean(key, both["tM60"].to_numpy().astype(float), both["w"].to_numpy(), lo_ms, hi_ms)
    is_tr = both["w"].to_numpy() == 1.0
    ok = is_tr & (cnt > 0)
    beta = (nb[ok] * both["tM60"].to_numpy()[ok]).sum() / (nb[ok] ** 2).sum()  # OLS through the origin, training rows only
    te = both.filter(~pl.Series(is_tr))
    nb_te, cnt_te = nb[~is_tr], cnt[~is_tr]
    yhat = predict_cells(train, te).copy()
    has = cnt_te > 0
    yhat[has] = beta * nb_te[has]
    return yhat, te["tM60"].to_numpy(), has.mean()


def score(train, test, lo_ms=-1000, hi_ms=1000):
    y_nb, y, share = predict_neighbour(train, test, lo_ms, hi_ms)
    return r2(test["tM60"].to_numpy(), predict_cells(train, test)), r2(y, y_nb), share


rng = np.random.default_rng(7)
m = rng.random(f.height) < 0.7                                      # (a) random 70/30 split of ROWS: the leaky way
tr, te = f.filter(pl.Series(m)), f.filter(pl.Series(~m))
a_cell, a_nb, a_share = score(tr, te)
f_sh = f.with_columns(pl.Series("tM60", rng.permutation(f["tM60"].to_numpy())))   # same split, target shuffled: no signal left
tr, te = f_sh.filter(pl.Series(m)), f_sh.filter(pl.Series(~m))
s_cell, s_nb, _ = score(tr, te)

rows = []                                                           # (b) walk-forward by DAY: train on every earlier day
for d in days[3:]:
    tr, te = f.filter(pl.col("date") < d), f.filter(pl.col("date") == d)
    c, n, share = score(tr, te)
    big = te.filter(pl.col("r_pre_1000").abs() >= 5)
    jump = big.height / te.height * 100
    sq_share = (big["tM60"] ** 2).sum() / (te["tM60"] ** 2).sum() * 100   # Why: squared error is what R² counts; who owns it?
    rows.append((d, c, n, share, te.height, jump, sq_share))
wf = pl.DataFrame(rows, schema=["day", "r2_cell", "r2_nb", "nb_share", "n", "pct_fills_after_5bp", "pct_sq_after_5bp"], orient="row")

print("\n2. R² on the 60 s target.  cell = low-capacity model, nb = neighbour model (memorises)")
print(f"   random row split            cell {a_cell:+.4f}   nb {a_nb:+.4f}   ({a_share:.0%} of test fills have a training fill within 1 s)")
print(f"   same split, shuffled target cell {s_cell:+.4f}   nb {s_nb:+.4f}   <- the shuffle kills the nb score, so its {a_nb:+.2f} was not a pattern in BTC: it was the shared future")
print(f"   walk-forward by day (mean)  cell {wf['r2_cell'].mean():+.4f}   nb {wf['r2_nb'].mean():+.4f}   ({wf['nb_share'].mean():.0%} have a neighbour: no earlier-day fill is within 1 s of today)")
print("   per day (walk-forward, cell model):")
for r in wf.iter_rows(named=True):
    print(f"     {r['day']}  R² = {r['r2_cell']:+.4f}   n = {r['n']:6,}   fills after a ≥5 bp 1 s move: {r['pct_fills_after_5bp']:.2f} %"
          f"   share of Σy² they carry: {r['pct_sq_after_5bp']:4.1f} %")

# ---------------------------------------------------------------- 3. the embargo: a split in time inside every market
# Cut each market at the 70 % point of its life. Train = fills before the cut, test = fills in the first H seconds after it.
# Without an embargo the last training fills' targets reach into the test fills' futures. The embargo drops the last H s of
# training. Neighbour model over the past H s, fallback = training mean (so the comparison is leak vs no leak, nothing else).
def embargo_demo(h_ms: int) -> None:
    cut = f.group_by("condition_id").agg(pl.col("t_exch_ms").quantile(0.7).alias("cut"))
    ff = f.join(cut, on="condition_id")
    te = ff.filter((pl.col("t_exch_ms") >= pl.col("cut")) & (pl.col("t_exch_ms") < pl.col("cut") + h_ms)).drop("cut")
    tr0 = ff.filter(pl.col("t_exch_ms") < pl.col("cut")).drop("cut")              # no embargo
    tr1 = ff.filter(pl.col("t_exch_ms") < pl.col("cut") - h_ms).drop("cut")       # embargo of one horizon
    global predict_cells
    keep = predict_cells
    predict_cells = lambda train, test: np.full(test.height, train["tM60"].mean())  # Why: isolate the leak from the cell model
    yhat0, y, share = predict_neighbour(tr0, te, -h_ms, 0)
    yhat1, _, _ = predict_neighbour(tr1, te, -h_ms, 0)
    predict_cells = keep
    print(f"   H = {h_ms // 1000:2d} s: {te.height:5,} test fills, {share:.0%} with a training fill in the past H s."
          f"   R² no embargo = {r2(y, yhat0):+.4f}   with embargo = {r2(y, yhat1):+.4f}")

print("\n3. split in time inside each market (1170 cuts), scored on the first H s after the cut")
for h in (1_000, 5_000, 60_000):
    embargo_demo(h)
print("   the leak is strongest at short gaps (see 1.); at 60 s most of it is gone, the embargo is cheap insurance for the tail")

# ---------------------------------------------------------------- 4. the last minute: the 5 s target is a different animal there
print("\n4. sd of the 5 s target by time to expiry (the 60 s target does not even exist in the last minute)")
for lo, hi in [(0, 60), (60, 120), (120, 300), (300, 900)]:
    s = raw.filter((pl.col("tte_s") >= lo) & (pl.col("tte_s") < hi))["tM5"].drop_nulls()
    if s.len() > 1:
        print(f"   tte {lo:3d}-{hi:3d} s: sd(tM5) = {s.std():5.2f} ¢   n = {s.len():,}")
