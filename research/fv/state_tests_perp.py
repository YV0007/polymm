"""Runs 4 and 5 of research/fv_perp_tests.md on the perp day tables (2026-11-26).

Run 4 · units: the local pass-through β_b = Σ m y / Σ m² per moneyness bucket, in log-odds (m = m0, y = Δx) and in cents
        (m_c = m0 · p(1−p) · 100, y_c = the realised mid change in cents through the logit). If the 1 s decline with
        moneyness is the log-odds unit at the tick floor, β in cents is flat where β in log-odds falls.
Run 2 · side check: the same β_b in 15 s buckets of the last 2 min for m0 (current slope) and w0 (TWAP-weighted slope).
Run 5 · composition: Σ y² at 0.25 s by moneyness bucket for the body (τ ≥ 120 s), minute 13–14 (60 ≤ τ < 120) and the
        last minute, with the share of it that is exactly one tick (|Δp| within 0.5 … 1.5 ¢), the bucket R² and n.
Writes research/fv/state_tests_perp_sums.csv (per day, per cell sums; every statistic is a ratio of sums, so days add)."""
import os, numpy as np, polars as pl
from pathlib import Path
from polymm.fv import data as D, config as C
DAYS = os.environ.get("DAYS", "2026-11-14..2026-11-24")
from polymm.fv.__main__ import parse_days
days = parse_days(DAYS)
tokens, strikes = D.load_tokens(Path("data_vps")), D.load_strikes(Path("reports/fair/reference/markets_ref.parquet"))
HS = (0.25, 1.0); HJ = {h: list(C.HORIZONS_S).index(h) for h in HS}
PB = ((0, 0.05), (0.05, 0.1), (0.1, 0.2), (0.2, 0.3), (0.3, 0.4), (0.4, 0.45), (0.45, 0.5))
def sig(x): return 1 / (1 + np.exp(-x))
rows = []
def cell(day, axis, key, mask, m, mc, y, yc):
    for h in HS:
        mm = mask & np.isfinite(y[h]) & np.isfinite(m)
        if mm.sum() < 50: continue
        a, ac, yy, yyc = m[mm], mc[mm], y[h][mm], yc[h][mm]
        tick1 = (np.abs(yyc) > 0.5) & (np.abs(yyc) < 1.5)
        rows.append({"day": day, "axis": axis, "bucket": key, "h": h, "n": int(mm.sum()), "n_move": int((yy != 0).sum()),
                     "smy": float((a * yy).sum()), "smm": float((a * a).sum()), "syy": float((yy * yy).sum()),
                     "scy": float((ac * yyc).sum()), "scc": float((ac * ac).sum()), "sycyc": float((yyc * yyc).sum()),
                     "syy_tick1": float((yy[tick1] ** 2).sum()), "n_tick1": int(tick1.sum())})
for day in days:
    t = D.build_day(Path("data_vps"), day, tokens, strikes)
    x, p, tau, m0, w0 = t["x"], t["p"], t["tau"], t["m0"], t["w0"]
    secs_in = C.WINDOW_S - tau
    base = t["book_ok"] & (secs_in >= C.EDGE_S[0]) & (tau >= 0) & (tau < C.WINDOW_S)
    y = {h: t["y"][HJ[h]].astype(np.float64) for h in HS}
    yc = {h: (sig(x + y[h]) - p) * 100 for h in HS}  # realised mid change in cents, exact through the logit
    pq = p * (1 - p) * 100  # d(cents)/d(log-odds) at the mid
    m0c, w0c = m0 * pq, w0 * pq
    dist = np.abs(p - 0.5)
    for lo, hi in PB:  # run 4, body
        cell(day, "p_body", f"{lo:.2f}-{hi:.2f}", base & (tau >= 120) & (dist >= lo) & (dist < hi), m0, m0c, y, yc)
    for name, lo, hi in (("body", 120, 900), ("min13", 60, 120), ("last", 0, 60)):  # run 5 composition by moneyness
        for plo, phi in PB:
            cell(day, f"comp_{name}", f"{plo:.2f}-{phi:.2f}", base & (tau >= lo) & (tau < hi) & (dist >= plo) & (dist < phi), m0, m0c, y, yc)
    for a in range(0, 120, 15):  # run 2 side check, last 2 min, both slopes
        mk = base & (tau >= a) & (tau < a + 15)
        cell(day, "tau_m0", f"{a:03d}", mk, m0, m0c, y, yc)
        cell(day, "tau_w0", f"{a:03d}", mk, w0, w0c, y, yc)
    for a in range(120, 900, 60):  # sanity: w0 ≡ m0 in the body
        mk = base & (tau >= a) & (tau < a + 60)
        cell(day, "tau_m0", f"{a:03d}", mk, m0, m0c, y, yc)
        cell(day, "tau_w0", f"{a:03d}", mk, w0, w0c, y, yc)
    print(day, "done", flush=True)
pl.DataFrame(rows).write_csv("research/fv/state_tests_perp_sums.csv"); print("saved", len(rows), "rows")
