"""Score rung 3's quoting fair value (stage 3 walk-forward, D-038) on the harness judge's rows and metric.

Two streams of the same fair value:
  s3_sec  the 1 s grid value held inside its second (what reports/fair stores; the old `fair_mode="sec"` sim stream)
  s3_ev   the per-event reconstruction D-038 uses in the simulator: x(t) = x_book(t) + w_k [x_anch_k − x_book(t)],
          with x_book(t) = logit(mid_t) + adj_k, the Stoikov adjustment of the grid second carried inside the second
Forecast in harness terms: ŷ(h) = x_fair − x_t at every horizon (a level, not a term structure).
Metric: the judge's cent error, RMS over score_ok rows (all) and score_ok & jump rows, per day, then the mean over days.
"""
import sys, time, json
import numpy as np, polars as pl
from pathlib import Path
from polymm.fv import data as D, config as C, metrics as M

ROOT, REF = Path("data_vps"), Path("reports/fair/reference/markets_ref.parquet")
DAYS = [f"2026-11-{d:02d}" for d in range(9, 21)]
HJ = {h: j for j, h in enumerate(C.HORIZONS_S)}
HS = (0.1, 0.25, 0.5, 1.0, 2.0, 5.0)
OUT = Path(sys.argv[1])
tokens, strikes = D.load_tokens(ROOT), D.load_strikes(REF)
lg = lambda c: (pl.col(c) / (1 - pl.col(c))).log()
rows = []
for day in DAYS:
    t0 = time.time()
    t = D.build_day(ROOT, day, tokens, strikes)
    f = (pl.read_parquet(f"reports/fair/{day}/fair.parquet").filter(pl.col("family") == "btc_15m")
         .join(tokens, on="asset_id", how="inner")
         .with_columns(lg("p_fair").alias("x_fair"), lg("p_anch").alias("x_anch"), (lg("p_book") - lg("mid")).alias("adj"))
         .select("win", "sec", "x_fair", "x_anch", "adj", "w").sort("win", "sec"))
    sec = (t["t"] // 1_000_000_000).astype(np.int64)
    key_g = t["win"].astype(np.int64) * 100_000 + (sec - t["win"].astype(np.int64))  # (win, sec-in-window) → one int
    key_f = f["win"].to_numpy() * 100_000 + (f["sec"].to_numpy() - f["win"].to_numpy())
    pos = np.searchsorted(key_f, key_g)
    pos = np.clip(pos, 0, len(key_f) - 1)
    hit = key_f[pos] == key_g
    def col(c):
        v = np.full(len(key_g), np.nan); v[hit] = f[c].to_numpy()[pos[hit]]; return v
    x_fair, x_anch, adj, w = col("x_fair"), col("x_anch"), col("adj"), col("w")
    x = t["x"].astype(np.float64)
    y = t["y"].astype(np.float64)
    xb = x + adj
    cands = {"zero": np.zeros_like(x), "s3_sec": x_fair - x, "s3_ev": xb + w * (x_anch - xb) - x}
    blocks = {"all": t["score_ok"], "jump": t["score_ok"] & t["jump"]}
    cover = float(np.isfinite(x_fair[t["score_ok"]]).mean())
    for name, yh in cands.items():
        for h in HS:
            j = HJ[h]
            yhj = np.stack([yh] * len(C.HORIZONS_S))
            e = M.cent_errors(x, y, yhj, j)
            for b, m in blocks.items():
                mm = m & t["yok"][j] & np.isfinite(yh)
                rows.append({"day": day, "cand": name, "h": h, "block": b, "cent_rmse": float(np.sqrt(np.mean(e[mm] ** 2))),
                             "cent_mae": float(np.mean(e[mm])), "n": int(mm.sum()), "cover": cover})
    pl.DataFrame(rows).write_csv(OUT)
    print(day, f"{time.time()-t0:.0f}s cover={cover:.3f} w_mean={np.nanmean(w[t['score_ok']]):.3f}", flush=True)
print("done")
