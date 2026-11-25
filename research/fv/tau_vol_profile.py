"""How volatility varies over the life of a 15-minute window: sd of the 1 s mid move (cents and log-odds), the slope s_t
(log-odds per unit BTC log return), BTC's own 1 s realised vol, and the share of quarter-seconds where the mid does not move.
Three days (11-10, 11-17, 11-21), 30 s buckets of time to expiry. Writes research/fv/tau_vol_profile.{csv,png}."""
import numpy as np, polars as pl
from pathlib import Path
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from polymm.fv import data as D, config as C
DAYS = ["2026-11-10", "2026-11-17", "2026-11-21"]
tokens, strikes = D.load_tokens(Path("data_vps")), D.load_strikes(Path("reports/fair/reference/markets_ref.parquet"))
j1, j025 = list(C.HORIZONS_S).index(1.0), list(C.HORIZONS_S).index(0.25)
cols = {k: [] for k in ("tau", "y1", "y025", "p", "s", "b1", "book_ok")}
step = int(round(1.0 / C.STEP_S))
for d in DAYS:
    t = D.build_day(Path("data_vps"), d, tokens, strikes)
    ok = t["book_ok"] & (t["tau"] >= 0) & (t["tau"] < 900)
    lnB = t["lnB"]; b1 = np.full(len(lnB), np.nan); b1[step:] = lnB[step:] - lnB[:-step]  # BTC 1 s log return
    same = np.zeros(len(lnB), bool); same[step:] = t["win"][step:] == t["win"][:-step]; b1[~same] = np.nan
    for k, v in (("tau", t["tau"]), ("y1", t["y"][j1]), ("y025", t["y"][j025]), ("p", t["p"]), ("s", t["s"]), ("b1", b1), ("book_ok", t["book_ok"])):
        cols[k].append(v[ok])
A = {k: np.concatenate(v) for k, v in cols.items()}
tau = A["tau"]; edges = np.arange(0, 901, 30); rows = []
for a, b in zip(edges[:-1], edges[1:]):
    m = (tau >= a) & (tau < b)
    p = A["p"][m]; y1 = A["y1"][m]; y025 = A["y025"][m]; s = A["s"][m]; bb = A["b1"][m]
    cents1 = y1 * p * (1 - p) * 100  # log-odds → cents at the row's own p (first order)
    cents025 = y025 * p * (1 - p) * 100
    rows.append({"tau_lo": a, "tau_hi": b, "n": int(m.sum()),
                 "sd_mid_1s_cents": np.nanstd(cents1), "sd_mid_025_cents": np.nanstd(cents025), "sd_mid_1s_logodds": np.nanstd(y1),
                 "share_no_move_025": float(np.nanmean(y025 == 0)), "slope_med": float(np.nanmedian(s)), "slope_p90": float(np.nanquantile(s, 0.9)),
                 "btc_rv_1s_bp": float(np.nanstd(bb) * 1e4), "p_mean_abs_dev": float(np.nanmean(np.abs(p - 0.5)))})
T = pl.DataFrame(rows); T.write_csv("research/fv/tau_vol_profile.csv")
pl.Config.set_tbl_rows(40); print(T.with_columns(pl.all().exclude("tau_lo", "tau_hi", "n").round(4)))
x = (T["tau_lo"] + T["tau_hi"]) / 2 / 60  # minutes to expiry
fig, ax = plt.subplots(1, 3, figsize=(17, 4.8))
ax[0].plot(x, T["sd_mid_1s_cents"], "o-", color="#2b6cb0", lw=2, label="mid move over 1 s (¢)")
ax[0].plot(x, T["sd_mid_025_cents"], "o-", color="#1f8a4c", lw=2, label="mid move over 0.25 s (¢)")
ax[0].set_xlabel("minutes to expiry"); ax[0].set_ylabel("sd, cents"); ax[0].set_title("the target's volatility in cents"); ax[0].invert_xaxis(); ax[0].legend(fontsize=8); ax[0].grid(alpha=0.25)
ax[1].plot(x, T["slope_med"], "o-", color="#e08a1e", lw=2, label="slope s_t, median (log-odds per unit BTC log return)")
ax[1].plot(x, T["slope_p90"], "--", color="#e08a1e", lw=1.2, label="slope, 90th percentile")
ax[1].set_yscale("log"); ax[1].set_xlabel("minutes to expiry"); ax[1].set_title("the BTC → log-odds conversion"); ax[1].invert_xaxis(); ax[1].legend(fontsize=8); ax[1].grid(alpha=0.25, which="both")
ax[2].plot(x, T["btc_rv_1s_bp"], "o-", color="#888", lw=2, label="BTC realised vol, 1 s (bp)")
ax2 = ax[2].twinx(); ax2.plot(x, 100 * T["share_no_move_025"], "s-", color="#c0392b", lw=2, label="share of 0.25 s with no mid move (%)")
ax[2].set_xlabel("minutes to expiry"); ax[2].set_ylabel("bp"); ax2.set_ylabel("%"); ax[2].set_title("BTC's own vol (flat) and the tick floor"); ax[2].invert_xaxis()
h1, l1 = ax[2].get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels(); ax[2].legend(h1 + h2, l1 + l2, fontsize=8, loc="center left"); ax[2].grid(alpha=0.25)
fig.tight_layout(); fig.savefig("research/fv/tau_vol_profile.png", dpi=130); print("saved")
