"""The S1 'BTC vs the book' figure (research/s1/pm_vs_btc.png) redrawn on the composite, from the
hour rows of research/fv/response_composite.py. Run: .venv/bin/python research/fv/response_composite_vs_btc.py

Why a separate script: the hour rows already hold both curves (the base's own move `base_own` and the
book's `resp_cents_per_bp`), so the figure is a 1-second read of a CSV, not a re-run of the 12 s event study.
Why the clock markers differ from S1: S1 was on venue stamps, so 'we see the jump' sat at our perp
staleness (134 ms). Here h = 0 is the end of the 100 ms bin in which WE received the jump, so 'we see it'
is 0 and only the one-way order path (D-031, ~25 ms) separates seeing from landing.
"""
from pathlib import Path

import matplotlib
import numpy as np
import polars as pl

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OUT = Path("research/fv")
ORDER_MS = 25.0  # one-way order path on the receive clock (D-031)
C_BTC, C_PM, C_WIN = "#d62728", "#e377c2", "#2ca02c"


def curves(hours: pl.DataFrame, base: str, thr: float = 1.0) -> dict[str, np.ndarray]:
    h = hours.filter((pl.col("base") == base) & (pl.col("thr_bp") == thr))
    g = (h.group_by("h_ms").agg(pl.col("resp_cents_per_bp").mean().alias("pm"), (pl.col("resp_cents_per_bp").std() / pl.len().sqrt()).alias("pm_se"),
                                pl.col("base_own").mean().alias("btc"), (pl.col("base_own").std() / pl.len().sqrt()).alias("btc_se"),
                                pl.col("n").sum().alias("n"), pl.len().alias("hours")).sort("h_ms"))
    return {c: g[c].to_numpy() for c in ("h_ms", "pm", "pm_se", "btc", "btc_se", "n", "hours")}


def draw(c: dict[str, np.ndarray], label: str, out: Path) -> dict[str, float]:
    x, pm, pse, btc, bse = c["h_ms"], c["pm"], c["pm_se"], c["btc"], c["btc_se"]
    PM5, B5 = pm[-1], btc[-1]
    SEE, ORDER = 0.0, ORDER_MS
    t50 = float(np.interp(0.5, pm[x >= 0] / PM5, x[x >= 0]))
    fpm = lambda t: float(np.interp(t, x, pm))  # noqa: E731
    fig, (a, b) = plt.subplots(2, 1, figsize=(11, 8.2), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    for ax in (a, b):
        ax.axvspan(ORDER, t50, color=C_WIN, alpha=0.10, lw=0)
        ax.axvline(SEE, color="k", lw=1.1, ls="--")
        ax.axvline(ORDER, color=C_WIN, lw=1.1, ls="--")
        ax.axvline(t50, color=C_PM, lw=1.1, ls=":")
    a.plot(x, btc / B5, color=C_BTC, lw=2.2, label=f"{label}: its own move")
    a.fill_between(x, (btc - 2 * bse) / B5, (btc + 2 * bse) / B5, color=C_BTC, alpha=0.15, lw=0)
    a.plot(x, pm / PM5, color=C_PM, lw=2.2, label="Polymarket 15m Up mid")
    a.fill_between(x, (pm - 2 * pse) / PM5, (pm + 2 * pse) / PM5, color=C_PM, alpha=0.18, lw=0)
    a.axhline(0, color="grey", lw=0.5)
    a.axhline(1, color="grey", lw=0.5, ls=":")
    yb, yp = float(np.interp(ORDER, x, btc)) / B5, fpm(ORDER) / PM5
    a.annotate("", xy=(ORDER + 15, yb), xytext=(ORDER + 15, yp), arrowprops=dict(arrowstyle="<->", color=C_WIN, lw=1.6))
    a.text(ORDER + 45, (yb + yp) / 2, f"gap when our order lands:\nBTC {100 * yb:.0f} % done, book {100 * yp:.0f} % done", fontsize=9, color=C_WIN, va="center")
    a.text(SEE - 10, 1.08, "we receive\nthe jump (0 ms)", ha="right", fontsize=8.5)
    a.text(ORDER + 10, 1.08, f"our order can\nland (~{ORDER:.0f} ms)", ha="left", fontsize=8.5, color=C_WIN)
    a.text(t50 + 15, 0.30, f"book half-way\n(~{t50:.0f} ms)", fontsize=8.5, color=C_PM)
    a.set_ylim(-0.25, 1.2)
    a.set_ylabel("share of the 5-second move done\n(each line on its own scale: 1 = where it ends at 5 s)")
    a.set_title(f"After a ≥ 1 bp {label} jump: BTC moves at once, the Polymarket book follows over ~1 s\n"
                f"({int(c['n'][0]):,} jumps, {int(c['hours'][0])} h, our receive clock on both sides; bands ± 2 SE across hours)", fontsize=10.5)
    a.legend(loc="lower right", fontsize=9)
    xf = np.linspace(x[0], 3000, 4001)
    missf = PM5 - np.interp(xf, x, pm)
    b.plot(xf, missf, color=C_PM, lw=2.2)
    sel = (xf >= ORDER) & (xf <= t50)
    b.fill_between(xf[sel], 0, missf[sel], color=C_WIN, alpha=0.22, lw=0, label="window we could act in")
    b.axhline(0, color="grey", lw=0.5)
    for t, col, ha, dx in ((SEE, "k", "right", -20), (ORDER, C_WIN, "left", 25), (t50, C_PM, "left", 25)):
        b.plot([t], [PM5 - fpm(t)], "o", color=col, ms=6)
        b.text(t + dx, PM5 - fpm(t) + 0.05, f"{PM5 - fpm(t):.2f} ¢", fontsize=8.5, color=col, ha=ha)
    b.set_ylabel("¢ per bp of BTC move\nstill missing from the book")
    b.set_xlabel("ms after we received the jump (receive clock, 100 ms bins)")
    b.set_xlim(x[0], 3000)
    b.legend(loc="upper right", fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=140)
    plt.close(fig)
    return {"plateau": float(PM5), "t50": t50, "miss_see": PM5 - fpm(SEE), "miss_order": PM5 - fpm(ORDER), "miss_t50": PM5 - fpm(t50),
            "btc_at_order": yb, "pm_at_order": yp, "btc_at_see": float(np.interp(SEE, x, btc)) / B5}


if __name__ == "__main__":
    hours = pl.read_csv(OUT / "response_composite_hours.csv")
    for base, label, name in (("composite", "composite (equal-weight perp)", "pm_vs_btc_composite.png"), ("perp", "Binance perp", "pm_vs_btc_perp_recv.png")):
        r = draw(curves(hours, base), label, OUT / name)
        print(name, {k: round(v, 3) for k, v in r.items()})
