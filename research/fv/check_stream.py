"""Stamp check of the W2 forecast stream (research/fv_sim_rung3.md): a forecast stamped t may use only data received
at or before t. The grid bin is a CEIL bin (fv.data._bin_of), so the stream's own `p` at stamp t must equal the mid of
the LAST Polymarket top-of-book update with ts_recv ≤ t, and must NOT equal the first update after t when that differs.
Also: the fit's training days are all strictly before the stream day (meta.json)."""
import json, sys
from pathlib import Path
import numpy as np, polars as pl
from polymm.fv import data as D

ROOT = Path("data_vps")
day = sys.argv[1] if len(sys.argv) > 1 else "2026-11-10"
STREAM = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("reports/fv/stream_perp")  # D-066: the perp stream is the default
tokens = D.load_tokens(ROOT)
s = pl.read_parquet(STREAM / f"{day}.parquet")
d0, d1 = D.day_bounds(day)
files = D._files(ROOT / "events" / "tob", [day])
tob = (pl.scan_parquet(files).join(tokens.lazy(), on="asset_id", how="inner")
       .filter(pl.col("best_bid").is_not_null() & pl.col("best_ask").is_not_null())
       .select(pl.col("ts_recv_ns").alias("ts"), ((pl.col("best_bid") + pl.col("best_ask")) / 2).alias("mid"), "win").collect().sort("ts"))
# as-of: last update with ts ≤ t (what a ceil bin must give) and the first update with ts > t
j = (s.select("t", "win", "p").sort("t")
     .join_asof(tob.rename({"ts": "t"}).select("t", pl.col("mid").alias("mid_le")), on="t", strategy="backward")
     .join_asof(tob.rename({"ts": "t"}).select("t", pl.col("mid").alias("mid_gt")), on="t", strategy="forward", allow_exact_matches=False))
eq_le = np.isclose(j["p"].to_numpy(), j["mid_le"].to_numpy(), atol=1e-9)
diff_next = ~np.isclose(j["mid_le"].to_numpy(), j["mid_gt"].fill_null(float("nan")).to_numpy(), atol=1e-9)
leak = (~eq_le) & np.isclose(j["p"].to_numpy(), j["mid_gt"].fill_null(float("nan")).to_numpy(), atol=1e-9)
meta = json.load(open(STREAM / "meta.json"))["days"][day]
out = {"day": day, "rows": s.height, "p_equals_last_update_le_t": float(eq_le.mean()), "rows_where_next_update_differs": int(diff_next.sum()),
       "p_equals_FIRST_update_after_t_but_not_last_le_t (leak)": int(leak.sum()),
       "train_days_all_before_day": all(x < day for x in meta["train_days"]), "train_days": meta["train_days"],
       "stamps_on_100ms_grid": bool((s["t"] % 100_000_000 == 0).all()), "stamps_inside_day": bool(((s["t"] >= d0 * D.NS) & (s["t"] < d1 * D.NS)).all())}
print(json.dumps(out, indent=1))
