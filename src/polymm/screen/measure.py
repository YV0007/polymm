"""Per-market measures from public tape only, then the family league table and a score per unit of capital.

Per market (YES terms, taker view flipped to the maker like stage 4):
    P        trade price on the YES token (1 − price if the print was on NO)
    d        +1 taker bought YES, −1 taker sold YES
    m_pre    the 1-minute price-history point at or before the trade   (the mid proxy; see "approximation")
    m_τ      the point at or before t + τ, τ = 1, 5, 30 min
    h        = 100 d (P − m_pre)       effective half-spread the maker earned      (term ①, proxy)
    a_τ      = 100 d (m_τ − m_pre)     price impact / adverse selection after τ    (term ②, proxy)
    M_τ      = h − a_τ = −100 d (m_τ − P)   the maker's markout                 (① + ②)
    reb      = 100 · rebate_rate · fee_rate · P (1 − P)   maker rebate per share (term ④, part)

Approximation, stated once: the CLOB price history is sampled once a minute, so m_pre can already contain the
trade's own impact (h biased low) and the mid is up to 60 s stale (h biased high after moves). The BTC 15m row
is the calibration: the same proxy on the family whose true book-based numbers are known (D-045: h 0.84, a60 0.79).

Score (D-017's π_j ≈ λ_j (h̄_j − ā_j) + R_j, per 1 000 USD of two-sided quotes at the touch):
    φ_fill   = 1000 / (1000 + depth_touch_usd)          our share of the touch (optimistic: FIFO puts us last)
    shares   = min(taker shares/day · φ_fill, TURNS · 1000 / max(P̄, 1−P̄))   1 000 USD cannot turn over more than TURNS × a day
    pnl/day  = shares · (M_τ* + reb) / 100,            τ* = 30 min, or the longest horizon the market allows
    markouts are only taken for trades whose horizon ends before the market's end date (no resolution jump inside a_τ)
    R/day    = reward_usd_day · 1000 / (1000 + depth_reward_usd)
    score    = (pnl + R) / 1000 · 100   % of capital per day, with the bootstrap interval of M_τ* carried through
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl

log = logging.getLogger(__name__)

TAUS = {"1": 60, "5": 300, "30": 1800}
B, SEED = 500, 7
CAPITAL = 1000.0
TURNS = 10.0   # Why: fills are capped at 10 × the quote per day (in shares of the expensive side); beyond that the number measures the market's capacity, not ours
MIN_FILLS, MIN_BLOCKS = 50, 4   # Why: a score needs ≥ 50 marked trades spread over ≥ 4 hour blocks, else the bootstrap interval is one block wide


def _book(path: Path) -> dict:
    b = json.loads(path.read_text()) if path.exists() else {}
    bids = sorted(((float(x["price"]), float(x["size"])) for x in b.get("bids") or []), reverse=True)
    asks = sorted(((float(x["price"]), float(x["size"])) for x in b.get("asks") or []))
    if not bids or not asks:
        return {"best_bid": None, "best_ask": None, "spread_c": None, "depth_touch_usd": None, "depth_1c_usd": None, "depth_2c_usd": None,
                "depth_5c_usd": None, "depth_reward_usd": None, "tick": float(b.get("tick_size") or 0.01)}
    bb, ba = bids[0][0], asks[0][0]
    mid = (bb + ba) / 2
    usd = lambda side, within: sum(p * s for p, s in side if abs(p - mid) <= within + 1e-9)
    return {"best_bid": bb, "best_ask": ba, "spread_c": 100 * (ba - bb), "depth_touch_usd": bids[0][0] * bids[0][1] + asks[0][0] * asks[0][1],
            "depth_1c_usd": usd(bids, .01) + usd(asks, .01), "depth_2c_usd": usd(bids, .02) + usd(asks, .02),
            "depth_5c_usd": usd(bids, .05) + usd(asks, .05), "_bids": bids, "_asks": asks, "mid_book": mid,
            "tick": float(b.get("tick_size") or 0.01)}


def _asof(series: pl.DataFrame, t: np.ndarray) -> np.ndarray:
    """Price-history point at or before each t (seconds). NaN before the first point."""
    st, sp = series["t"].to_numpy(), series["p"].to_numpy()
    idx = np.searchsorted(st, t, side="right") - 1
    out = np.where(idx >= 0, sp[np.clip(idx, 0, len(sp) - 1)], np.nan)
    return out


def _tape_mid(ts_b: np.ndarray, p_b: np.ndarray, ts_s: np.ndarray, p_s: np.ndarray, q: np.ndarray, strict: bool, tick: float,
              max_age: float = 600.0) -> np.ndarray:
    """Mid from the tape alone: the last buy-initiated print (it hit the ask) and the last sell-initiated print (it
    hit the bid) before q, averaged. NaN when either side is older than max_age or the two cross by more than a tick.
    Why: in an active market this is finer than the 1-minute history and not stale; in a quiet one it is NaN and
    the history takes over. strict = exclude prints at exactly q (the trade's own second) for the pre-trade mid."""
    side = "left" if strict else "right"
    ib = np.searchsorted(ts_b, q, side=side) - 1
    i_s = np.searchsorted(ts_s, q, side=side) - 1
    okb, oks = ib >= 0, i_s >= 0
    pb = np.where(okb, p_b[np.clip(ib, 0, max(len(p_b) - 1, 0))], np.nan) if len(p_b) else np.full(len(q), np.nan)
    ps = np.where(oks, p_s[np.clip(i_s, 0, max(len(p_s) - 1, 0))], np.nan) if len(p_s) else np.full(len(q), np.nan)
    tb = np.where(okb, ts_b[np.clip(ib, 0, max(len(ts_b) - 1, 0))], -np.inf) if len(ts_b) else np.full(len(q), -np.inf)
    t_s = np.where(oks, ts_s[np.clip(i_s, 0, max(len(ts_s) - 1, 0))], -np.inf) if len(ts_s) else np.full(len(q), -np.inf)
    mid = (pb + ps) / 2
    bad = (q - tb > max_age) | (q - t_s > max_age) | (ps - pb > tick + 1e-9)
    return np.where(bad, np.nan, mid)


def _boot(num: np.ndarray, den: np.ndarray, blocks: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    """95 % interval of Σnum/Σden with hour-blocks resampled (Poisson weights per block)."""
    ub, inv = np.unique(blocks, return_inverse=True)
    n_b = np.bincount(inv, weights=num, minlength=len(ub))
    d_b = np.bincount(inv, weights=den, minlength=len(ub))
    w = rng.poisson(1.0, size=(B, len(ub)))
    d = w @ d_b
    r = np.where(d > 0, (w @ n_b) / np.where(d > 0, d, 1), np.nan)
    return float(np.nanpercentile(r, 2.5)), float(np.nanpercentile(r, 97.5))


def measure_market(row: dict, d: Path, oi: float | None, rng: np.random.Generator) -> dict:
    out = {k: row[k] for k in ("condition_id", "family", "slug", "question", "volume24h", "liquidity", "tick", "fees_enabled", "fee_rate",
                               "rebate_rate", "reward_usd_day", "rewards_max_spread_c", "neg_risk", "end_date", "closed_window", "p_yes")}
    out["oi_usd"] = oi
    bk = _book(d / "book.json")
    out.update({k: v for k, v in bk.items() if not k.startswith("_")})
    out["spread_ticks"] = (bk["spread_c"] / 100 / bk["tick"]) if bk["spread_c"] is not None else None
    if bk.get("_bids"):
        v = row["rewards_max_spread_c"] / 100 if row["rewards_max_spread_c"] else 0.03
        mid = bk["mid_book"]
        out["depth_reward_usd"] = sum(p * s for p, s in bk["_bids"] if mid - p <= v) + sum(p * s for p, s in bk["_asks"] if p - mid <= v)
    # time to resolution
    try:
        end = datetime.fromisoformat(row["end_date"].replace("Z", "+00:00"))
        out["days_to_end"] = max(0.0, (end - datetime.now(timezone.utc)).total_seconds() / 86400)
        end_ts = end.timestamp()
    except Exception:
        out["days_to_end"] = None
        end_ts = np.inf
    # price history: jumps and 5-minute volatility over the week
    p5 = pl.read_parquet(d / "prices_5m.parquet") if (d / "prices_5m.parquet").exists() else pl.DataFrame(schema={"t": pl.Int64, "p": pl.Float64})
    p1 = pl.read_parquet(d / "prices_1m.parquet") if (d / "prices_1m.parquet").exists() else pl.DataFrame(schema={"t": pl.Int64, "p": pl.Float64})
    if p5.height > 2:
        dp = np.abs(np.diff(p5["p"].to_numpy()))
        hours = (p5["t"][-1] - p5["t"][0]) / 3600
        out["jumps_per_h"] = float((dp >= bk["tick"] - 1e-12).sum() / max(hours, 1e-9))
        out["vol_5m_c"] = float(100 * dp.std())
        out["hist_hours"] = float(hours)
    else:
        out["jumps_per_h"] = out["vol_5m_c"] = out["hist_hours"] = None
    # trades
    t = pl.read_parquet(d / "trades.parquet") if (d / "trades.parquet").exists() else pl.DataFrame()
    out["n_trades_pulled"] = t.height
    if t.height < 20 or p1.height < 5:
        return out
    t = t.with_columns(
        pl.when(pl.col("outcome_index") == 0).then(pl.col("price")).otherwise(1 - pl.col("price")).alias("P"),
        pl.when(((pl.col("outcome_index") == 0) & (pl.col("side") == "BUY")) | ((pl.col("outcome_index") != 0) & (pl.col("side") == "SELL")))
          .then(1).otherwise(-1).alias("d"),
        (pl.col("size") * pl.col("price")).alias("usd"),
    ).sort("timestamp")
    # Why restrict to the span of the 1-minute history: no mid proxy, no markout; the tape before it still counts for rates
    span_h = max((t["timestamp"][-1] - t["timestamp"][0]) / 3600, 0.25)
    out.update({"trades_per_h": t.height / span_h, "usd_per_h": float(t["usd"].sum()) / span_h, "shares_per_h": float(t["size"].sum()) / span_h,
                "tape_hours": span_h, "trade_size_p50": float(t["size"].median()), "trade_usd_p50": float(t["usd"].median()),
                "taker_wallets": t["proxy_wallet"].n_unique()})
    wv = t.group_by("proxy_wallet").agg(pl.col("usd").sum()).sort("usd", descending=True)["usd"].to_numpy()
    out["top10_taker_share"] = float(wv[:10].sum() / wv.sum())
    out["taker_hhi"] = float(((wv / wv.sum()) ** 2).sum())
    tt = t.filter(pl.col("timestamp") >= p1["t"][0])
    if tt.height < 20:
        return out
    ts, P, dd, sz = tt["timestamp"].to_numpy(), tt["P"].to_numpy(), tt["d"].to_numpy().astype(float), tt["size"].to_numpy()
    m_pre = _asof(p1, ts)
    h = 100 * dd * (P - m_pre)
    ok = ~np.isnan(m_pre)
    blocks = ts // 3600
    out["n_trades_marked"] = int(ok.sum())
    out["h_c"] = float((h[ok] * sz[ok]).sum() / sz[ok].sum())
    reb = 100 * row["rebate_rate"] * row["fee_rate"] * P * (1 - P) if row["fees_enabled"] else np.zeros_like(P)
    out["rebate_c"] = float((reb[ok] * sz[ok]).sum() / sz[ok].sum())
    last_hist = p1["t"][-1]
    for name, tau in TAUS.items():
        m_tau = _asof(p1, ts + tau)
        # Why end_ts: a horizon that crosses resolution would put the 0/1 jump into a_τ; D-045 measures within the window
        valid = ok & ~np.isnan(m_tau) & (ts + tau <= min(last_hist, end_ts))
        if valid.sum() < 20:
            out[f"a{name}_c"] = out[f"M{name}_c"] = out[f"M{name}_lo"] = out[f"M{name}_hi"] = None
            continue
        out[f"blocks_M{name}"] = int(np.unique(blocks[valid]).size)
        a = 100 * dd * (m_tau - m_pre)
        M = h - a
        out[f"a{name}_c"] = float((a[valid] * sz[valid]).sum() / sz[valid].sum())
        out[f"M{name}_c"] = float((M[valid] * sz[valid]).sum() / sz[valid].sum())
        out[f"M{name}_lo"], out[f"M{name}_hi"] = _boot(M[valid] * sz[valid], sz[valid], blocks[valid], rng)
        out[f"n_M{name}"] = int(valid.sum())
    # the same markouts against the tape mid (last ask-side and bid-side prints), the fast-market estimator
    tb, ts_s = tt.filter(pl.col("d") == 1), tt.filter(pl.col("d") == -1)
    args = (tb["timestamp"].to_numpy(), tb["P"].to_numpy(), ts_s["timestamp"].to_numpy(), ts_s["P"].to_numpy())
    mt_pre = _tape_mid(*args, ts, True, row["tick"])
    okt = ~np.isnan(mt_pre)
    out["n_trades_tape_mid"] = int(okt.sum())
    if okt.sum() >= 20:
        ht = 100 * dd * (P - mt_pre)
        out["ht_c"] = float((ht[okt] * sz[okt]).sum() / sz[okt].sum())
        last_t = ts[-1]
        for name, tau in TAUS.items():
            mt_tau = _tape_mid(*args, ts + tau, False, row["tick"])
            valid = okt & ~np.isnan(mt_tau) & (ts + tau <= min(last_t, end_ts))
            if valid.sum() < 20:
                out[f"at{name}_c"] = out[f"Mt{name}_c"] = out[f"Mt{name}_lo"] = out[f"Mt{name}_hi"] = None
                continue
            out[f"blocks_Mt{name}"] = int(np.unique(blocks[valid]).size)
            a = 100 * dd * (mt_tau - mt_pre)
            M = ht - a
            out[f"at{name}_c"] = float((a[valid] * sz[valid]).sum() / sz[valid].sum())
            out[f"Mt{name}_c"] = float((M[valid] * sz[valid]).sum() / sz[valid].sum())
            out[f"Mt{name}_lo"], out[f"Mt{name}_hi"] = _boot(M[valid] * sz[valid], sz[valid], blocks[valid], rng)
            out[f"n_Mt{name}"] = int(valid.sum())
    # score: the tape-mid markout when it exists at the horizon (fast markets), else the history-mid one
    pick = next(((p, k) for k in ("30", "5", "1") for p in ("Mt", "M") if out.get(f"{p}{k}_c") is not None), None)
    out["tau_star_min"] = int(pick[1]) if pick else None
    out["mid_used"] = {"Mt": "tape", "M": "history"}[pick[0]] if pick else None
    if pick:
        p, k = pick
        out["M_star_c"], out["M_star_lo"], out["M_star_hi"] = out[f"{p}{k}_c"], out[f"{p}{k}_lo"], out[f"{p}{k}_hi"]
        out["n_M_star"], out["blocks_M_star"] = out[f"n_{p}{k}"], out[f"blocks_{p}{k}"]
        out["ranked"] = bool(out["n_M_star"] >= MIN_FILLS and out["blocks_M_star"] >= MIN_BLOCKS and out.get("depth_touch_usd") is not None)
    else:
        out["ranked"] = False
    if out["ranked"]:
        phi = CAPITAL / (CAPITAL + out["depth_touch_usd"])
        p_avg = min(max(out["usd_per_h"] / out["shares_per_h"], 0.01), 0.99)
        shares_day = min(out["shares_per_h"] * 24 * phi, TURNS * CAPITAL / max(p_avg, 1 - p_avg))
        fill_usd_day = shares_day * p_avg
        R = (row["reward_usd_day"] or 0) * CAPITAL / (CAPITAL + (out.get("depth_reward_usd") or 0))
        for suf, key in (("", f"{p}{k}_c"), ("_lo", f"{p}{k}_lo"), ("_hi", f"{p}{k}_hi")):
            pnl = shares_day * (out[key] + out["rebate_c"]) / 100
            out[f"score{suf}"] = 100 * (pnl + R) / CAPITAL
        out["fill_share"] = phi
        out["fill_usd_day"] = fill_usd_day
        out["pnl_usd_day"] = shares_day * (out[f"{p}{k}_c"] + out["rebate_c"]) / 100
        out["reward_share_usd_day"] = R
        out["score_pnl"] = 100 * out["pnl_usd_day"] / CAPITAL
        out["score_reward"] = 100 * R / CAPITAL
    return out


def families(m: pl.DataFrame) -> pl.DataFrame:
    w = lambda c: (pl.col(c) * pl.col("usd_per_h")).sum() / pl.col("usd_per_h").filter(pl.col(c).is_not_null()).sum()
    return m.group_by("family").agg(
        pl.len().alias("markets"), pl.col("M_star_c").is_not_null().sum().alias("marked"), pl.col("ranked").sum().alias("ranked"), pl.col("usd_per_h").sum().alias("usd_per_h"),
        pl.col("volume24h").sum().alias("volume24h"), pl.col("oi_usd").sum().alias("oi_usd"), pl.col("reward_usd_day").sum().alias("reward_usd_day"),
        pl.col("fees_enabled").mean().alias("fees_share"), pl.col("tick").median().alias("tick"),
        w("spread_ticks").alias("spread_ticks"), w("spread_c").alias("spread_c"), pl.col("depth_touch_usd").median().alias("depth_touch_usd"),
        w("h_c").alias("h_c"), w("a1_c").alias("a1_c"), w("a5_c").alias("a5_c"), w("a30_c").alias("a30_c"),
        w("M1_c").alias("M1_c"), w("M5_c").alias("M5_c"), w("M30_c").alias("M30_c"), w("rebate_c").alias("rebate_c"),
        w("ht_c").alias("ht_c"), w("at1_c").alias("at1_c"), w("at30_c").alias("at30_c"), w("Mt1_c").alias("Mt1_c"), w("Mt30_c").alias("Mt30_c"),
        w("M_star_c").alias("M_star_c"), (pl.col("M_star_lo") > 0).sum().alias("M_star_ci_above_0"), (pl.col("M_star_hi") < 0).sum().alias("M_star_ci_below_0"),
        pl.col("M30_c").median().alias("M30_median"), (pl.col("M30_lo") > 0).sum().alias("M30_ci_above_0"), (pl.col("M30_hi") < 0).sum().alias("M30_ci_below_0"),
        w("top10_taker_share").alias("top10_taker_share"), w("jumps_per_h").alias("jumps_per_h"), pl.col("trade_usd_p50").median().alias("trade_usd_p50"),
        pl.col("days_to_end").median().alias("days_to_end"), pl.col("score").median().alias("score_median"), pl.col("score").max().alias("score_max"),
        (pl.col("score_lo") > 0).sum().alias("score_ci_above_0"), pl.col("pnl_usd_day").sum().alias("pnl_usd_day_1k_each"),
        pl.col("score_pnl").median().alias("score_pnl_median"), pl.col("score_reward").median().alias("score_reward_median"),
        pl.col("fill_usd_day").median().alias("fill_usd_day_median"),
    ).sort("usd_per_h", descending=True)


def run(out: Path) -> dict:
    s = pl.read_parquet(out / "sample.parquet")
    oi = json.loads((out / "oi.json").read_text()) if (out / "oi.json").exists() else {}
    rng = np.random.default_rng(SEED)
    rows = [measure_market(r, out / "markets" / r["condition_id"], oi.get(r["condition_id"]), rng) for r in s.iter_rows(named=True)]
    m = pl.DataFrame(rows, infer_schema_length=None)
    m.write_parquet(out / "markets.parquet")
    f = families(m)
    f.write_parquet(out / "families.parquet")
    btc = m.filter(pl.col("family") == "crypto_updown_btc_15m")
    wmean = lambda c: float((btc[c] * btc["usd_per_h"]).sum() / btc["usd_per_h"].filter(btc[c].is_not_null()).sum()) if btc.height and c in btc.columns and btc[c].is_not_null().any() else None
    cal = {"markets": btc.height, "history_mid": {"h_c": wmean("h_c"), "a1_c": wmean("a1_c"), "M1_c": wmean("M1_c")},
           "tape_mid": {"h_c": wmean("ht_c"), "a1_c": wmean("at1_c"), "M1_c": wmean("Mt1_c"), "a5_c": wmean("at5_c"), "M5_c": wmean("Mt5_c")},
           "truth_D045": {"h_c": 0.84, "a60_c": 0.79, "M60_c": 0.05}}
    checks = {"markets": m.height, "with_book": int(m["best_bid"].is_not_null().sum()), "with_tape": int(m["h_c"].is_not_null().sum()),
              "with_M30": int(m["M30_c"].is_not_null().sum()), "families": f.height, "calibration_btc_15m": cal}
    (out / "checks.json").write_text(json.dumps(checks, indent=1, default=str))
    return checks
