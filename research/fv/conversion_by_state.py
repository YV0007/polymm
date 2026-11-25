"""How well the conversion s_t carries the state: the local pass-through β_b = Σ m y / Σ m² per bucket of the contract's state,
per day, against the raw slope in cents per bp (what the conversion is supposed to absorb) and the bucket R².
State axes: time to expiry (30 s buckets, 0 … 900 s), moneyness |p − 0.5| (first 13 min), and the last 2 min split
at-the-money (|p − 0.5| < 0.2) vs decided. Feature m = m0 (BTC move over the last 0.2 s, converted); raw r = the same move in bp.
Rows: book ok, finite m and y, ≥ 30 s into the window. Writes research/fv/conversion_by_state_sums.csv (per day, per bucket sums)."""
import sys, numpy as np, polars as pl
from pathlib import Path
from polymm.fv import data as D, config as C
DAYS = [f"2026-11-{d:02d}" for d in range(9, 22)]
tokens, strikes = D.load_tokens(Path("data_vps")), D.load_strikes(Path("reports/fair/reference/markets_ref.parquet"))
HS = (0.25, 1.0); HJ = {h: list(C.HORIZONS_S).index(h) for h in HS}
STEP2 = int(round(0.2 / C.STEP_S))
def sig(x): return 1 / (1 + np.exp(-x))
rows = []
def add(day, axis, key, mask, m, r, y, dp):
    for h in HS:
        mm = mask & np.isfinite(y[h]) & np.isfinite(m) & np.isfinite(r)
        if mm.sum() < 50: continue
        a, b, yy, rr, dpp = m[mm], r[mm], y[h][mm], r[mm], dp[h][mm]
        rows.append({"day": day, "axis": axis, "bucket": key, "h": h, "n": int(mm.sum()), "n_moving": int((a != 0).sum()),
                     "smy": float((a * yy).sum()), "smm": float((a * a).sum()), "syy": float((yy * yy).sum()),
                     "srdp": float((rr * dpp).sum()), "srr": float((rr * rr).sum()), "sdpdp": float((dpp * dpp).sum())})
for day in DAYS:
    t = D.build_day(Path("data_vps"), day, tokens, strikes)
    lnB, win, spot_ok = t["lnB"], t["win"], t["spot_ok"]
    n = len(lnB); r = np.full(n, np.nan)
    same = np.zeros(n, bool); same[STEP2:] = win[STEP2:] == win[:-STEP2]
    good = same.copy(); good[STEP2:] &= spot_ok[STEP2:] & spot_ok[:-STEP2]
    r[STEP2:] = np.where(good[STEP2:], (lnB[STEP2:] - lnB[:-STEP2]) * 1e4, np.nan)  # raw BTC move over 0.2 s, bp
    m = t["m0"]; x = t["x"]; p = t["p"]; tau = t["tau"]
    # Why secs_in from the window: the first 30 s are warm-up (EDGE_S[0]); recompute from tau (windows are 900 s)
    secs_in = 900 - tau
    base = t["book_ok"] & (secs_in >= C.EDGE_S[0]) & (tau >= 0) & (tau < 900)
    y = {h: t["y"][HJ[h]] for h in HS}
    dp = {h: (sig(x + y[h]) - p) * 100 for h in HS}  # realised mid change in cents, exact through the logit
    for a in range(0, 900, 30):
        add(day, "tau", f"{a:03d}", base & (tau >= a) & (tau < a + 30), m, r, y, dp)
    body = base & (tau >= 120)
    for lo, hi in ((0, 0.05), (0.05, 0.1), (0.1, 0.2), (0.2, 0.3), (0.3, 0.4), (0.4, 0.45), (0.45, 0.5)):
        add(day, "p", f"{lo:.2f}-{hi:.2f}", body & (np.abs(p - 0.5) >= lo) & (np.abs(p - 0.5) < hi), m, r, y, dp)
    atm = np.abs(p - 0.5) < 0.2
    for a in range(0, 120, 15):
        add(day, "tau_atm", f"{a:03d}", base & atm & (tau >= a) & (tau < a + 15), m, r, y, dp)
        add(day, "tau_dec", f"{a:03d}", base & ~atm & (tau >= a) & (tau < a + 15), m, r, y, dp)
    print(day, "done", flush=True)
pl.DataFrame(rows).write_csv("research/fv/conversion_by_state_sums.csv"); print("saved")
