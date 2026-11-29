"""The Polymarket mid's response to a BTC jump, with the jump read on the composite vs on single venues.

    python research/fv/response_composite.py --days 2026-11-14:2026-11-24            # the run, ~1 min a day on the laptop
    python research/fv/response_composite.py --days 2026-11-14 --smoke               # shapes only, no curves printed

Why reuse S1's event study and not the harness regression: the question is the SHAPE of the response in time (how much
by when), which the regression compresses into eight horizon slopes; the event study shows the whole path and the share
of events where the book moved at all. Same definitions as research/s1 so the numbers are comparable.

Why the receive clock: the composite is built on our receive bins (composite.py, D-070), and so is the harness; a venue
clock does not exist for a composite (three venues, three stamps). The perp is put on the same clock from the same
cache, so perp vs composite is like-for-like; the offset to S1's venue-clock numbers is our feed latency difference.

Why row-matched: the composite note (research/fv_composite.md) left open whether the composite flags the same jump rows
as the perp. Here every perp ≥ thr bin is labelled by whether the composite also moved ≥ thr in that bin; the unmatched
perp events are the venue-noise jumps, and the book's response to them is the direct test of "noise the book ignored".
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from polymm.fv import composite as CP  # noqa: E402
from polymm.fv import config as C  # noqa: E402
from polymm.fv import data as D  # noqa: E402
from polymm.feeds.s1_discovery import PM_EDGE_S, POST, PRE, aggregate_curves, baseline_moved, half_time_ms, response_hour  # noqa: E402

log = logging.getLogger("response_composite")
NS, STEP_NS, BP = D.NS, D.STEP_NS, D.BP
VENUES = ("binance_perp_bbo", "okx_bbo", "bybit_book")
SHORT = {"binance_perp_bbo": "perp", "okx_bbo": "okx", "bybit_book": "bybit", "composite": "composite"}
OUT = Path("research/fv")
H_MS = np.arange(-PRE, POST + 1) * 100


def pm_series(root: Path, tokens: pl.DataFrame, grid_t: np.ndarray) -> np.ndarray:
    """The Polymarket Up mid in cents on the grid, NaN where the harness's book_ok fails or inside the window edges.
    Same carry-forward as data.build_day (last update per bin, only inside its own window, ≤ BOOK_MAX_AGE_S old)."""
    n = len(grid_t)
    win = (grid_t // NS) // C.WINDOW_S * C.WINDOW_S
    pm = D.pm_bins(root, tokens, int(grid_t[0]), int(grid_t[-1]) + STEP_NS)
    pos = D.place(grid_t, pm["t"].to_numpy())
    present = np.zeros(n, dtype=bool); present[pos] = True
    bid_u, ask_u, ts_u, win_u = np.full(n, np.nan), np.full(n, np.nan), np.full(n, -1, dtype=np.int64), np.full(n, -1, dtype=np.int64)
    bid_u[pos], ask_u[pos], ts_u[pos], win_u[pos] = pm["bid"].to_numpy(), pm["ask"].to_numpy(), pm["ts"].to_numpy(), pm["win"].to_numpy()
    last = D.ffill_idx(present)
    has = last >= 0
    li = np.where(has, last, 0)
    bid, ask, ts, pwin = bid_u[li], ask_u[li], ts_u[li], win_u[li]
    age = (grid_t - ts) / NS
    warm = D.warmup_mask(grid_t, pos, pm["conn"].to_numpy(), C.RECONNECT_WARMUP_S)
    ok = has & (pwin == win) & (bid > 0) & (ask < 1) & (bid < ask) & (age <= C.BOOK_MAX_AGE_S) & ~warm
    secs_in = (grid_t - win * NS) / NS
    # Why mask the edges: the first 30 s of a window is the roll (the token changes), the last 60 s is the TWAP/expiry
    # regime that S1 and the harness both keep out of the body (PM_EDGE_S, EDGE_S)
    edge = (secs_in < PM_EDGE_S[0]) | (C.WINDOW_S - secs_in < PM_EDGE_S[1])
    return np.where(ok & ~edge, (bid + ask) / 2 * 100, np.nan)


def day_series(root: Path, day: str, tokens: pl.DataFrame) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Receive-clock 100 ms series for one day: each venue and the composite as log price × 1e4 (bp), the PM mid in ¢."""
    t0, t1 = CP.day_range(day)
    grid_t = np.arange(t0, t1, STEP_NS, dtype=np.int64)
    frames = {v: CP.venue_bins_cached(root, v, day) for v in VENUES}
    missing = [v for v in VENUES if frames[v].height == 0]
    if missing:
        raise RuntimeError(f"{day}: no bins for {missing} (cache absent and partitions evicted)")
    cfg = C.composite()
    comp, cov = CP.compose(frames, {v: 1.0 / len(VENUES) for v in VENUES}, t0, t1, anchor=VENUES[0], stale_s=cfg["stale_s"])
    S = {}
    for v in VENUES:
        S[SHORT[v]] = BP * D.series_on_grid(frames[v], grid_t)[0]
    S["composite"] = BP * D.series_on_grid(comp, grid_t)[0]
    S["pm"] = pm_series(root, tokens, grid_t)
    log.info("%s: composite defined %.4f, pm valid %.3f, perp valid %.3f", day, cov["defined"] / cov["bins"],
             np.isfinite(S["pm"]).mean(), np.isfinite(S["perp"]).mean())
    return grid_t, S


def matched_response(S: dict[str, np.ndarray], base: str, other: str, thr: float) -> dict:
    """S1's response_hour for the PM mid after a ≥ thr move of `base`, split by whether `other` moved ≥ thr in the same
    bin. Returns {"matched": {...}, "unmatched": {...}} with resp_raw in ¢ (signed by the base move) / scale."""
    rb, ro = np.diff(S[base]), np.diff(S[other])
    ev = np.where(np.abs(rb) >= thr)[0] + 1
    ev = ev[(ev > PRE) & (ev < len(rb) - POST - 1)]
    out = {}
    for name, keep in (("matched", np.abs(ro[ev - 1]) >= thr), ("unmatched", ~(np.abs(ro[ev - 1]) >= thr))):
        e = ev[keep]
        if len(e) < 20:
            out[name] = {"n": int(len(e))}
            continue
        sgn, scale = np.sign(rb[e - 1]), np.abs(rb[e - 1]).mean()
        H = np.arange(-PRE, POST + 1)
        W = S["pm"][e[:, None] + H[None, :]] - S["pm"][e - 1][:, None]
        ok = np.isfinite(W).all(1)
        if ok.sum() < 20:
            out[name] = {"n": int(ok.sum())}
            continue
        out[name] = {"n": int(ok.sum()), "scale": float(scale), "resp_cents_per_bp": (sgn[ok, None] * W[ok]).mean(0) / scale}
    out["n_events"] = int(len(ev))
    return out


def run_hours(day: str, grid_t: np.ndarray, S: dict[str, np.ndarray], thrs=(1.0, 2.0, 5.0)) -> tuple[list[dict], list[dict]]:
    rows, mrows = [], []
    n_h = len(grid_t) // 36000
    for h in range(n_h):
        sl = slice(h * 36000, (h + 1) * 36000)
        Sh = {k: v[sl] for k, v in S.items()}
        base_pm = baseline_moved(Sh["pm"])
        for base in ("perp", "composite", "okx", "bybit"):
            for thr in thrs:
                out = response_hour(Sh, base, ["pm", base], thr)
                o = out.get("pm")
                if not o or base not in out:
                    continue
                rows += [{"day": day, "hour": h, "base": base, "thr_bp": thr, "h_ms": int(k), "resp_cents_per_bp": float(a), "moved": float(mv),
                          "moved_excess": float(mv - b0), "base_own": float(bo), "n": o["n"], "scale_bp": float(out["scale"])}
                         for k, a, mv, b0, bo in zip(H_MS, o["resp_raw"] / out["scale"], o["moved"], base_pm, out[base]["resp"])]
        for base, other in (("perp", "composite"), ("composite", "perp")):
            m = matched_response(Sh, base, other, 1.0)
            for part in ("matched", "unmatched"):
                o = m[part]
                if "resp_cents_per_bp" not in o:
                    continue
                mrows += [{"day": day, "hour": h, "base": base, "other": other, "part": part, "h_ms": int(k), "resp_cents_per_bp": float(a),
                           "n": o["n"], "n_events": m["n_events"], "scale_bp": o["scale"]} for k, a in zip(H_MS, o["resp_cents_per_bp"])]
    return rows, mrows


def summarise(agg: pl.DataFrame, keys: list[str]) -> pl.DataFrame:
    """One line per key: events, hours, plateau at 5 s (¢/bp), the share done at 100/300/500/1000 ms, t50, t80, pre-trend."""
    out = []
    for key, g in agg.group_by(keys, maintain_order=True):
        g = g.sort("h_ms")
        h, m = g["h_ms"].to_numpy(), g["mean"].to_numpy()
        end = m[-1]
        at = lambda ms: float(m[h == ms][0]) if (h == ms).any() else float("nan")  # noqa: E731
        d = dict(zip(keys, key))
        d.update({"events": int(g["events"][0]), "hours": int(g["hours"][0]), "plateau_5s_cents_per_bp": round(float(end), 3),
                  "plateau_se": round(float(g["se"].to_numpy()[-1]), 3), "pre_500ms": round(at(-500) / end, 3) if end else float("nan"),
                  "frac_100ms": round(at(100) / end, 3), "frac_300ms": round(at(300) / end, 3), "frac_500ms": round(at(500) / end, 3),
                  "frac_1s": round(at(1000) / end, 3), "t50_ms": half_time_ms(h, m, 0.5), "t80_ms": half_time_ms(h, m, 0.8)})
        out.append(d)
    return pl.DataFrame(out)


def plot(agg: pl.DataFrame, magg: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    col = {"perp": "#d62728", "composite": "#1f77b4", "okx": "#7f7f7f", "bybit": "#bcbd22"}
    fig, ax = plt.subplots(1, 3, figsize=(16, 4.8))
    # left: ¢ per bp after a ≥ 1 bp jump of each base
    for base in ("perp", "composite", "okx", "bybit"):
        g = agg.filter((pl.col("base") == base) & (pl.col("thr_bp") == 1.0)).sort("h_ms")
        if not g.height:
            continue
        x, m, se = g["h_ms"].to_numpy(), g["mean"].to_numpy(), g["se"].to_numpy()
        ax[0].plot(x, m, color=col[base], lw=2 if base in ("perp", "composite") else 1.2, label=f"{base} ≥ 1 bp ({int(g['events'][0]):,} events)")
        ax[0].fill_between(x, m - 2 * se, m + 2 * se, color=col[base], alpha=0.15, lw=0)
    ax[0].axvline(0, color="grey", lw=0.6); ax[0].axhline(0, color="grey", lw=0.5)
    ax[0].set_xlabel("ms after the jump (receive clock)"); ax[0].set_ylabel("Polymarket mid, ¢ per bp of the jump")
    ax[0].set_title("Response to a ≥ 1 bp jump: amplitude", fontsize=10); ax[0].legend(fontsize=8, loc="lower right")
    # middle: the same as a share of the 5 s move (timing)
    for base in ("perp", "composite"):
        g = agg.filter((pl.col("base") == base) & (pl.col("thr_bp") == 1.0)).sort("h_ms")
        if not g.height:
            continue
        x, m = g["h_ms"].to_numpy(), g["mean"].to_numpy()
        t50 = float(np.interp(0.5, m[x >= 0] / m[-1], x[x >= 0]))
        ax[1].plot(x, m / m[-1], color=col[base], lw=2, label=f"{base}: half-way {t50:.0f} ms")
        ax[1].axvline(t50, color=col[base], lw=0.9, ls=":")
    ax[1].axhline(1, color="grey", lw=0.5, ls=":"); ax[1].axhline(0.5, color="grey", lw=0.5, ls=":"); ax[1].axvline(0, color="grey", lw=0.6)
    ax[1].set_xlim(-500, 3000); ax[1].set_xlabel("ms after the jump (receive clock)"); ax[1].set_ylabel("share of the 5 s move done")
    ax[1].set_title("Timing: is the delay the book's or the perp's?", fontsize=10); ax[1].legend(fontsize=8, loc="lower right")
    # right: perp jumps split by whether the composite also jumped
    for part, ls in (("matched", "-"), ("unmatched", "--")):
        g = magg.filter((pl.col("base") == "perp") & (pl.col("part") == part)).sort("h_ms")
        if not g.height:
            continue
        x, m, se = g["h_ms"].to_numpy(), g["mean"].to_numpy(), g["se"].to_numpy()
        ax[2].plot(x, m, color=col["perp"], lw=2, ls=ls, label=f"perp jump, composite {'also' if part == 'matched' else 'did not'} jump ({int(g['events'][0]):,})")
        ax[2].fill_between(x, m - 2 * se, m + 2 * se, color=col["perp"], alpha=0.12, lw=0)
    ax[2].axvline(0, color="grey", lw=0.6); ax[2].axhline(0, color="grey", lw=0.5)
    ax[2].set_xlabel("ms after the perp jump"); ax[2].set_ylabel("¢ per bp of the perp jump")
    ax[2].set_title("Row-matched: venue-noise jumps vs real jumps", fontsize=10); ax[2].legend(fontsize=8, loc="lower right")
    fig.suptitle("The Polymarket 15m mid after a BTC jump, jump read on the composite vs single venues (receive clock, mean ± 2 SE across hours)", fontsize=10.5)
    fig.tight_layout()
    fig.savefig(out / "response_composite.png", dpi=140)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="data_vps")
    ap.add_argument("--days", required=True, help="YYYY-MM-DD or a:b range")
    ap.add_argument("--smoke", action="store_true", help="one day, shapes and coverage only")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    root = Path(a.root)
    if ":" in a.days:
        d0, d1 = a.days.split(":")
        days = [str(d) for d in pl.date_range(pl.lit(d0).str.to_date(), pl.lit(d1).str.to_date(), "1d", eager=True)]
    else:
        days = [a.days]
    tokens = D.load_tokens(root)
    rows, mrows = [], []
    t_all = time.perf_counter()
    for day in days:
        tt = time.perf_counter()
        grid_t, S = day_series(root, day, tokens)
        if a.smoke:
            for k, v in S.items():
                print(f"  {k:10s} n={len(v):,} finite={np.isfinite(v).mean():.4f}")
            print(f"  smoke ok in {time.perf_counter() - tt:.0f} s")
            return
        r, m = run_hours(day, grid_t, S)
        rows += r; mrows += m
        log.info("%s done in %.0f s (%d hour-rows)", day, time.perf_counter() - tt, len(r))
    OUT.mkdir(parents=True, exist_ok=True)
    hours, mh = pl.DataFrame(rows), pl.DataFrame(mrows)
    hours.write_csv(OUT / "response_composite_hours.csv")
    mh.write_csv(OUT / "response_composite_matched_hours.csv")
    agg = aggregate_curves(hours, ["base", "thr_bp"], "resp_cents_per_bp")
    magg = aggregate_curves(mh, ["base", "other", "part"], "resp_cents_per_bp")
    agg.write_csv(OUT / "response_composite_agg.csv")
    magg.write_csv(OUT / "response_composite_matched_agg.csv")
    tab = summarise(agg, ["base", "thr_bp"]).sort("thr_bp", "base")
    mtab = summarise(magg, ["base", "other", "part"]).sort("base", "part")
    tab.write_csv(OUT / "response_composite_table.csv")
    mtab.write_csv(OUT / "response_composite_matched_table.csv")
    # the share of perp events the composite also flags, per hour → pooled
    share = (mh.filter((pl.col("base") == "perp") & (pl.col("h_ms") == 0)).group_by("day", "hour", "part").agg(pl.col("n").first())
             .pivot(on="part", index=["day", "hour"], values="n").fill_null(0))
    share = share.with_columns((pl.col("matched") / (pl.col("matched") + pl.col("unmatched"))).alias("share_matched"))
    s_pool = float(share["matched"].sum() / (share["matched"].sum() + share["unmatched"].sum()))
    plot(agg, magg, OUT)
    with pl.Config(tbl_cols=20, tbl_width_chars=200, tbl_rows=40):
        print(tab); print(mtab)
    print(f"perp ≥ 1 bp events also ≥ 1 bp on the composite: {100 * s_pool:.1f} % pooled; "
          f"hour median {100 * float(share['share_matched'].median()):.1f} %")
    json.dump({"days": days, "share_perp_matched_by_composite": s_pool, "hours": int(share.height), "seconds": round(time.perf_counter() - t_all)},
              open(OUT / "response_composite_run.json", "w"), indent=1)
    log.info("all done in %.0f s", time.perf_counter() - t_all)


if __name__ == "__main__":
    main()
