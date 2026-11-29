"""Analyse the target's fills: is this trader worth copy-trading?

Inputs (from fetch_fills.py / fetch_tape.py):
  data/raw/fills.jsonl, data/raw/pnl.json, data/raw/markets/*.json, data/raw/tape/*.jsonl
Outputs:
  reports/report.md and reports/*.csv

Conventions (verified in Step 1, see README):
  - target leg: taker.signer or makers[].signer == TARGET (lower-case compare)
  - prices/amounts are wei strings; price is per the order's OWN outcome
  - quoteType Bid = buy, Ask = sell
  - Yes axis = the outcome with indexSet 1. yes_price = p if indexSet 1 else 1 - p
  - d = +1 for buy Yes / sell No, -1 for sell Yes / buy No
  - PnL of a leg held to resolution = d * (yes_final - yes_price) * shares - fee_usdt
    (payout-neutral conversions/merges/redeems do not change this)
"""
from __future__ import annotations

import json
import math
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from common import RAW, REPORTS, config, match_key, read_jsonl, wei

HORIZONS = [("1m", 60), ("5m", 300), ("15m", 900), ("1h", 3600), ("6h", 21600)]
# Why: the first review covered fills to 2026-11-08; the refresh reports both periods side by side so a decaying
# edge shows up as a change, not as a blended average.
PERIOD_SPLIT = os.environ.get("PERIOD_SPLIT", "2026-11-08T21:00:00Z")
AGGR_WINDOW_S = 10   # how long after t+L the copier may wait for a same-direction taker print
DELAYS = [("0s", 0), ("1s", 1), ("2s", 2), ("3s", 3), ("5s", 5), ("10s", 10), ("30s", 30), ("1m", 60), ("5m", 300)]


# ---------------------------------------------------------------- helpers
def ts_ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


def md_table(df: pd.DataFrame, floatfmt: str = "{:,.2f}", index: bool = False, max_rows: int = 40) -> str:
    if df is None or len(df) == 0:
        return "_(none)_\n"
    d = df.reset_index() if index else df
    d = d.head(max_rows)
    cols = [str(c) for c in d.columns]
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in d.iterrows():
        cells = []
        for v in r.values:
            if isinstance(v, (float, np.floating)):
                cells.append("" if math.isnan(v) else floatfmt.format(v))
            elif isinstance(v, (int, np.integer)):
                cells.append(f"{v:,}")
            else:
                cells.append(str(v).replace("|", "/"))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def yes_px(p: float, idx: int) -> float:
    return p if idx == 1 else 1.0 - p


def fee_rate_usdt(bps: float, p: float, shares: float) -> float:
    """Taker fee in USDT, as observed: bps * min(p, 1-p) * shares."""
    return bps / 1e4 * min(p, 1 - p) * shares


def tstat(x: pd.Series) -> float:
    x = x.dropna()
    if len(x) < 3 or x.std(ddof=1) == 0:
        return float("nan")
    return x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))


# ---------------------------------------------------------------- load
def load_fills(target: str) -> tuple[pd.DataFrame, dict]:
    tl = target.lower()
    seen, legs, markets = set(), [], {}
    for m in read_jsonl(RAW / "fills.jsonl"):
        k = match_key(m)
        if k in seen:
            continue
        seen.add(k)
        mk = m["market"]
        mid = int(mk["id"])
        markets.setdefault(mid, mk)
        t = m["taker"]
        t_idx = t["outcome"]["indexSet"]
        base = dict(
            time=m["executedAt"], ts=ts_ms(m["executedAt"]), tx=m["transactionHash"], match=k,
            market_id=mid, title=mk.get("title"), question=mk.get("question"),
            category=mk.get("categorySlug"), marketType=mk.get("marketType") or "NONE",
            marketVariant=mk.get("marketVariant"), series=mk.get("seriesSlug"),
            isNegRisk=mk.get("isNegRisk"), feeRateBps=mk.get("feeRateBps"),
        )
        legs_here = []
        if t["signer"].lower() == tl:
            # effective taker price: VWAP of the makers' prices on the taker's own axis
            num = den = 0.0
            for x in m["makers"]:
                a, p = wei(x["amount"]), wei(x["price"])
                num += a * (p if x["outcome"]["indexSet"] == t_idx else 1 - p)
                den += a
            p_rep = wei(t["price"])
            p_eff = num / den if den > 0 else p_rep
            legs_here.append(("taker", t, p_eff, p_rep))
        for x in m["makers"]:
            if x["signer"].lower() == tl:
                p = wei(x["price"])
                legs_here.append(("maker", x, p, p))
        for role, leg, p, p_rep in legs_here:
            idx = leg["outcome"]["indexSet"]
            side = "BUY" if leg["quoteType"] == "Bid" else "SELL"
            sh = wei(leg["amount"])
            fee_amt = wei(leg["fee"]["amount"])
            fee_usdt = fee_amt * p if leg["fee"]["type"] == "SHARES" else fee_amt
            d = 1 if (side == "BUY") == (idx == 1) else -1
            legs.append(dict(base, role=role, side=side, outcome=leg["outcome"]["name"], outcome_idx=idx,
                             price=p, price_reported=p_rep, shares=sh, notional=p * sh,
                             fee_type=leg["fee"]["type"], fee_raw=fee_amt, fee_usdt=fee_usdt,
                             yes_price=yes_px(p, idx), d=d, order_hash=leg["hash"]))
    df = pd.DataFrame(legs)
    if len(df):
        df = df.sort_values("ts").reset_index(drop=True)
        df["time"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    return df, markets


def load_market_meta(mid: int, embedded: dict) -> dict:
    p = RAW / "markets" / f"{mid}.json"
    if p.exists():
        j = json.loads(p.read_text())
        mk = j.get("market") or embedded
        return {"market": mk, "lastSale": j.get("lastSale"), "fetchedAt": j.get("fetchedAt")}
    return {"market": embedded, "lastSale": None, "fetchedAt": None}


def load_tape(mid: int) -> tuple[np.ndarray, np.ndarray, dict]:
    """Per-fill prints on the Yes axis: (ts_ms sorted, yes_price, {d: (ts, yes_vwap)}).

    The third item splits prints by the TAKER's Yes-axis direction d (+1 buy Yes / sell No, -1 the reverse).
    Why: a taker buying Yes pays the ask. The price another taker paid in the same direction is the closest
    thing to "the ask a copier would have hit" that a trade tape can give (there is no book history).
    """
    rows = []
    drows = []
    seen = set()
    for m in read_jsonl(RAW / "tape" / f"{mid}.jsonl"):
        k = match_key(m)
        if k in seen:
            continue
        seen.add(k)
        t = ts_ms(m["executedAt"])
        tk = m["taker"]
        dt = 1 if (tk["quoteType"] == "Bid") == (tk["outcome"]["indexSet"] == 1) else -1
        for x in m["makers"]:
            yp, a = yes_px(wei(x["price"]), x["outcome"]["indexSet"]), wei(x["amount"])
            rows.append((t, yp, a))
            drows.append((t, dt, yp, a))
    if not rows:
        return np.array([], dtype=np.int64), np.array([]), {}
    # timestamps are 1-second resolution and order within a second is unknown:
    # collapse each second to its size-weighted Yes price
    a = pd.DataFrame(rows, columns=["t", "p", "a"])
    a["pa"] = a.p * a.a
    g = a.groupby("t").agg(pa=("pa", "sum"), a=("a", "sum"), p=("p", "mean"))
    px = np.where(g.a > 0, g.pa / g.a.where(g.a > 0, 1), g.p)
    b = pd.DataFrame(drows, columns=["t", "d", "p", "a"])
    b["pa"] = b.p * b.a
    by_d = {}
    for dv, gd in b.groupby("d"):
        h = gd.groupby("t").agg(pa=("pa", "sum"), a=("a", "sum"), p=("p", "mean"))
        by_d[int(dv)] = (h.index.values.astype(np.int64),
                         np.where(h.a > 0, h.pa / h.a.where(h.a > 0, 1), h.p).astype(float))
    return g.index.values.astype(np.int64), px.astype(float), by_d


def price_at(ts_arr, px_arr, t) -> float:
    """Last print at or before t (nan if none)."""
    i = np.searchsorted(ts_arr, t, side="right") - 1
    return float(px_arr[i]) if i >= 0 else float("nan")


# ---------------------------------------------------------------- main
def main() -> None:
    _, _, target = config()
    REPORTS.mkdir(parents=True, exist_ok=True)
    df, emb = load_fills(target)
    if df.empty:
        raise SystemExit("no target legs in data/raw/fills.jsonl - run fetch_fills.py first")
    bad_ts = df.ts < 1577836800000  # API returned a 1970 epoch for a few fills
    n_bad_ts = int(bad_ts.sum())
    df = df[~bad_ts].reset_index(drop=True)
    # recurring rounds each get their own category; group them by series instead
    df["series"] = df.series.fillna("non-series:" + df.marketVariant.fillna("?"))
    m = df.category.str.extract(r"-(\d+)m-(\d{10})$")
    df["round_end"] = pd.to_numeric(m[1]) + pd.to_numeric(m[0]) * 60
    df["secs_to_close"] = df.round_end - df.ts / 1000
    R: list[str] = []
    w = R.append
    now = datetime.now(timezone.utc)

    # -------------------------------------------------- market final values
    finals = {}
    for mid, mk0 in emb.items():
        meta = load_market_meta(mid, mk0)
        mk = meta["market"] or mk0
        status = mk.get("status")
        yes_final, how = float("nan"), "unknown"
        won = [o for o in mk.get("outcomes", []) if o.get("status") == "WON"]
        res = mk.get("resolution")
        if res and res.get("indexSet") in (1, 2):
            yes_final, how = (1.0 if res["indexSet"] == 1 else 0.0), "resolved"
        elif won:
            yes_final, how = (1.0 if won[0]["indexSet"] == 1 else 0.0), "resolved"
        elif status == "RESOLVED":
            how = "resolved?"
        if math.isnan(yes_final):
            ls = meta.get("lastSale")
            if ls and ls.get("priceInCurrency"):
                p = wei(ls["priceInCurrency"])
                yes_final, how = (p if ls.get("outcome") == "Yes" else 1 - p), "mark:lastSale"
        finals[mid] = dict(market_id=mid, status=status, tradingStatus=mk.get("tradingStatus"),
                           yes_final=yes_final, final_source=how)
    # fallback mark: last tape print, else target's last fill
    tapes = {mid: load_tape(mid) for mid in emb}
    tape_mkts = {m for m, v in tapes.items() if len(v[0])}
    for mid, f in finals.items():
        if math.isnan(f["yes_final"]):
            ts_a, px_a, _ = tapes[mid]
            if len(ts_a):
                f["yes_final"], f["final_source"] = float(px_a[-1]), "mark:tape"
            else:
                f["yes_final"] = float(df[df.market_id == mid].yes_price.iloc[-1])
                f["final_source"] = "mark:own_last_fill"
    fin = pd.DataFrame(finals.values())
    df = df.merge(fin[["market_id", "yes_final", "final_source", "status"]], on="market_id", how="left")
    df["resolved"] = df.final_source == "resolved"
    df["pnl_gross"] = df.d * (df.yes_final - df.yes_price) * df.shares
    df["pnl"] = df.pnl_gross - df.fee_usdt

    # -------------------------------------------------- markouts
    has_tape = any(len(v[0]) for v in tapes.values())
    for name, h in HORIZONS:
        df[f"yes_{name}"] = np.nan
    for c_name, L in DELAYS:
        df[f"copy_px_{c_name}"] = np.nan
        df[f"aggr_px_{c_name}"] = np.nan
    if has_tape:
        for mid, g in df.groupby("market_id"):
            ts_a, px_a, by_d = tapes[mid]
            if not len(ts_a):
                continue
            t = g.ts.values
            dd_ = g.d.values
            for name, h in HORIZONS:
                j = np.searchsorted(ts_a, t + h * 1000, side="right") - 1
                df.loc[g.index, f"yes_{name}"] = np.where(j >= 0, px_a[np.clip(j, 0, None)], np.nan)
            for c_name, L in DELAYS:
                j = np.searchsorted(ts_a, t + L * 1000, side="right") - 1
                # a copier can only trade while the market is still printing
                alive = (t + L * 1000) <= ts_a[-1]
                df.loc[g.index, f"copy_px_{c_name}"] = np.where((j >= 0) & alive, px_a[np.clip(j, 0, None)], np.nan)
                # first same-direction taker print at or after t+L, within AGGR_WINDOW_S
                out = np.full(len(t), np.nan)
                for dv in (1, -1):
                    if dv not in by_d:
                        continue
                    tsd, pxd = by_d[dv]
                    sel = dd_ == dv
                    k = np.searchsorted(tsd, t[sel] + L * 1000, side="left")
                    kk = np.clip(k, 0, len(tsd) - 1)
                    ok_ = (k < len(tsd)) & (tsd[kk] <= t[sel] + (L + AGGR_WINDOW_S) * 1000)
                    out[sel] = np.where(ok_, pxd[kk], np.nan)
                df.loc[g.index, f"aggr_px_{c_name}"] = out
    for name, _ in HORIZONS:
        df[f"mo_{name}"] = df.d * (df[f"yes_{name}"] - df.yes_price) * df.shares
        df[f"mo_{name}_c"] = df.d * (df[f"yes_{name}"] - df.yes_price) * 100  # cents per share

    # -------------------------------------------------- a) flattened legs
    leg_cols = ["time", "market_id", "title", "category", "marketType", "marketVariant", "series", "isNegRisk",
                "role", "side", "outcome", "outcome_idx", "price", "price_reported", "shares", "notional",
                "fee_type", "fee_raw", "fee_usdt", "feeRateBps", "yes_price", "d", "yes_final", "final_source",
                "pnl", "tx", "order_hash"] + [f"mo_{n}" for n, _ in HORIZONS]
    df[leg_cols].to_csv(REPORTS / "legs.csv", index=False)

    # -------------------------------------------------- b) overview
    n_legs, n_matches, n_mkts = len(df), df.match.nunique(), df.market_id.nunique()
    t0, t1 = df.time.min(), df.time.max()
    days = max((t1 - t0).total_seconds() / 86400, 1e-9)
    vol, fees = df.notional.sum(), df.fee_usdt.sum()
    w(f"# Copy-trade review: `{target}`\n")
    w(f"Generated {now:%Y-%m-%d %H:%M} UTC from {n_matches:,} match events ({n_legs:,} target legs).\n")
    if n_bad_ts:
        w(f"\n_{n_bad_ts} fill(s) with a 1970 timestamp from the API were dropped._\n")
    w("## 1. Overview\n")
    w(md_table(pd.DataFrame([
        ["Target legs (fills)", f"{n_legs:,}"], ["Match events", f"{n_matches:,}"], ["Markets", f"{n_mkts:,}"],
        ["Categories", f"{df.category.nunique():,}"],
        ["First fill", f"{t0:%Y-%m-%d %H:%M}"], ["Last fill", f"{t1:%Y-%m-%d %H:%M}"],
        ["Span (days)", f"{days:,.1f}"], ["Active days", f"{df.time.dt.date.nunique():,}"],
        ["Volume (USDT notional)", f"{vol:,.0f}"], ["Avg / median fill (USDT)", f"{df.notional.mean():,.1f} / {df.notional.median():,.1f}"],
        ["Fees paid (USDT)", f"{fees:,.2f}"], ["Fills per active day", f"{n_legs / df.time.dt.date.nunique():,.1f}"],
    ], columns=["metric", "value"])))
    ro = df.groupby("role").agg(fills=("shares", "size"), notional=("notional", "sum"), fees=("fee_usdt", "sum"))
    ro["fill_share_%"] = ro.fills / ro.fills.sum() * 100
    ro["notional_share_%"] = ro.notional / ro.notional.sum() * 100
    w("\n### Maker vs taker\n")
    w(md_table(ro, index=True))
    sd = df.groupby(["role", "side"]).agg(fills=("shares", "size"), notional=("notional", "sum"))
    w("\n" + md_table(sd, index=True))

    def breakdown(col):
        g = df.assign(is_maker=(df.role == "maker") * 100.0).groupby(col).agg(
                                fills=("shares", "size"), markets=("market_id", "nunique"),
                                notional=("notional", "sum"), maker_fills=("is_maker", "mean"),
                                fees=("fee_usdt", "sum"), pnl=("pnl", "sum"))
        g["notional_%"] = g.notional / g.notional.sum() * 100
        g["pnl_per_100_notional"] = g.pnl / g.notional * 100
        g = g.rename(columns={"maker_fills": "maker_%"}).sort_values("notional", ascending=False)
        g.to_csv(REPORTS / f"by_{col}.csv")
        return g

    breakdown("category")  # CSV only: every up/down round is its own category
    for col, lab in [("series", "series (category for non-recurring markets)"), ("marketType", "marketType"),
                     ("marketVariant", "marketVariant")]:
        w(f"\n### By {lab} (top 25 by notional)\n")
        w(md_table(breakdown(col).head(25), index=True))

    # -------------------------------------------------- c) PnL
    w("\n## 2. PnL (each leg held to resolution / current mark)\n")
    res_share = df[df.resolved].notional.sum() / vol * 100
    tot = df.pnl.sum()
    w(f"- Total PnL: **{tot:,.2f} USDT** on {vol:,.0f} notional "
      f"(**{tot / vol * 100:.2f}%** of notional), gross {df.pnl_gross.sum():,.2f}, fees {fees:,.2f}.\n")
    w(f"- Resolved markets: {df[df.resolved].market_id.nunique():,} of {n_mkts:,} "
      f"({res_share:.1f}% of notional). Resolved-only PnL: {df[df.resolved].pnl.sum():,.2f}; "
      f"marked (open) PnL: {df[~df.resolved].pnl.sum():,.2f}.\n")
    pnl_api = None
    pp = RAW / "pnl.json"
    if pp.exists():
        pts = (json.loads(pp.read_text()).get("data") or {}).get("points") or []
        if pts:
            pnl_api = pts[-1]["y"]
            w(f"- Cross-check, API PnL history (`/account/{{addr}}/pnl`): **{pnl_api:,.2f} USD** latest point "
              f"(includes rewards/redemptions/conversions the fill-based number can't see; "
              f"a large gap means the fill-based model is missing something).\n")
    byrole = df.groupby("role").agg(notional=("notional", "sum"), pnl=("pnl", "sum"), fees=("fee_usdt", "sum"))
    byrole["pnl_per_100"] = byrole.pnl / byrole.notional * 100
    w("\n" + md_table(byrole, index=True))

    df["dsh"] = df.d * df.shares
    mk = df.groupby(["market_id", "title", "category"]).agg(
        fills=("shares", "size"), notional=("notional", "sum"), pnl=("pnl", "sum"),
        first=("time", "min"), last=("time", "max"),
        net_yes_shares=("dsh", "sum"),
        final=("final_source", "first")).reset_index().sort_values("pnl")
    mk["hold_h"] = (mk["last"] - mk["first"]).dt.total_seconds() / 3600
    mk.to_csv(REPORTS / "by_market.csv", index=False)
    wins = (mk.pnl > 0).mean() * 100
    srt = mk.pnl.sort_values(ascending=False).values
    top1 = srt[:1].sum(); top5 = srt[:5].sum()
    w(f"\n- Markets traded: {len(mk):,}; profitable: {wins:.1f}%. "
      f"Median market PnL {mk.pnl.median():,.2f}, mean {mk.pnl.mean():,.2f}, t-stat over markets {tstat(mk.pnl):.2f}.\n")
    w(f"- Concentration: best market {top1:,.2f}, best 5 {top5:,.2f} of total {tot:,.2f}. "
      f"PnL without best 5 markets: **{tot - top5:,.2f}**.\n")
    w("\n**Best 10 markets**\n\n" + md_table(mk.sort_values("pnl", ascending=False).head(10)[
        ["market_id", "title", "category", "fills", "notional", "pnl", "hold_h", "final"]]))
    w("\n**Worst 10 markets**\n\n" + md_table(mk.head(10)[
        ["market_id", "title", "category", "fills", "notional", "pnl", "hold_h", "final"]]))

    df["month"] = df.time.dt.strftime("%Y-%m")
    mo = df.groupby("month").agg(fills=("shares", "size"), markets=("market_id", "nunique"),
                                 notional=("notional", "sum"), pnl=("pnl", "sum"))
    mo["pnl_per_100"] = mo.pnl / mo.notional * 100
    mo.to_csv(REPORTS / "by_month.csv")
    w("\n### By month (leg PnL attributed to the month of the fill)\n\n" + md_table(mo, index=True))
    dpnl = df.set_index("time").pnl.resample("D").sum()
    dpnl = dpnl[df.set_index("time").notional.resample("D").sum() > 0]
    cum = dpnl.cumsum()
    cum.rename("cum_pnl").to_csv(REPORTS / "cum_pnl_daily.csv")
    dd = (cum - cum.cummax()).min()
    w(f"\n### Daily PnL ({len(dpnl)} active days)\n\n"
      f"- Mean {dpnl.mean():,.2f}, median {dpnl.median():,.2f}, stdev {dpnl.std():,.2f} USDT/day; "
      f"positive days {(dpnl > 0).mean() * 100:.0f}%; **t-stat over days {tstat(dpnl):.2f}**; "
      f"annualised Sharpe (365d) {dpnl.mean() / dpnl.std() * math.sqrt(365):.2f}.\n"
      f"- Max drawdown {dd:,.2f} USDT; best day {dpnl.max():,.2f}, worst day {dpnl.min():,.2f}.\n")
    wk = df.set_index("time").pnl.resample("W").sum()
    w(f"- Weekly: {(wk > 0).sum()} of {len(wk)} weeks positive.\n")

    tc = df[df.secs_to_close.notna()].copy()
    if len(tc):
        tc["to_close"] = pd.cut(tc.secs_to_close, [-1e9, 0, 15, 30, 60, 120, 300, 600, 1e9],
                                labels=["after close", "0-15s", "15-30s", "30-60s", "1-2m", "2-5m", "5-10m", ">10m"])
        tcs = tc.groupby("to_close", observed=True).agg(fills=("shares", "size"), notional=("notional", "sum"),
                                                        avg_price=("price", "mean"), pnl=("pnl", "sum"))
        tcs["notional_%"] = tcs.notional / tcs.notional.sum() * 100
        tcs["pnl_per_100"] = tcs.pnl / tcs.notional * 100
        tcs.to_csv(REPORTS / "by_time_to_close.csv")
        w("\n### Up/down rounds: when do they trade? (seconds before the round closes)\n\n"
          + md_table(tcs, index=True)
          + f"\nMedian {tc.secs_to_close.median():.0f}s before close.\n")

    # entry-price buckets (own-outcome price, buys only)
    b = df[df.side == "BUY"].copy()
    b["bucket"] = pd.cut(b.price, [0, .1, .25, .5, .75, .9, 1.0001], labels=["<10c", "10-25c", "25-50c", "50-75c", "75-90c", ">90c"])
    bk = b.groupby("bucket", observed=True).agg(fills=("shares", "size"), notional=("notional", "sum"),
                                                avg_price=("price", "mean"), pnl=("pnl", "sum"))
    bk["pnl_per_100"] = bk.pnl / bk.notional * 100
    w("\n### Buys by entry price (own outcome)\n\n" + md_table(bk, index=True))

    # -------------------------------------------------- c2) before vs after the first review
    split_ms = ts_ms(PERIOD_SPLIT)
    w(f"\n### Before vs after {PERIOD_SPLIT[:10]} (the first review's cut-off)\n\n")
    prow = []
    for lab, s in [("before", df[df.ts < split_ms]), ("after", df[df.ts >= split_ms])]:
        if s.empty:
            continue
        dp = s.set_index("time").pnl.resample("D").sum()
        dp = dp[s.set_index("time").notional.resample("D").sum() > 0]
        tcs_ = s[s.secs_to_close.notna()]
        prow.append(dict(period=lab, first=f"{s.time.min():%Y-%m-%d}", last=f"{s.time.max():%Y-%m-%d}",
                         active_days=len(dp), fills=len(s), fills_per_day=len(s) / max(len(dp), 1),
                         notional=s.notional.sum(), pnl=s.pnl.sum(), fees=s.fee_usdt.sum(),
                         pnl_per_100=s.pnl.sum() / s.notional.sum() * 100,
                         daily_mean=dp.mean(), daily_t=tstat(dp), pos_days_pct=(dp > 0).mean() * 100,
                         med_secs_to_close=tcs_.secs_to_close.median(), avg_price=s.price.mean(),
                         btc_share_pct=s[s.series.fillna("").str.startswith("btc")].notional.sum() / s.notional.sum() * 100))
    per = pd.DataFrame(prow)
    per.to_csv(REPORTS / "by_period.csv", index=False)
    w(md_table(per))
    if len(tc):
        tc["period"] = np.where(tc.ts < split_ms, "before", "after")
        tp = tc.groupby(["period", "to_close"], observed=True).agg(notional=("notional", "sum"), pnl=("pnl", "sum"))
        tp["pnl_per_100"] = tp.pnl / tp.notional * 100
        tp.to_csv(REPORTS / "by_period_time_to_close.csv")
        w("\n" + md_table(tp, index=True))
    ser = df.assign(period=np.where(df.ts < split_ms, "before", "after")).groupby(["period", "series"]).agg(
        notional=("notional", "sum"), pnl=("pnl", "sum"))
    ser["pnl_per_100"] = ser.pnl / ser.notional * 100
    ser = ser[ser.notional > 5000]
    ser.to_csv(REPORTS / "by_period_series.csv")
    w("\n" + md_table(ser, index=True))

    # -------------------------------------------------- d) markouts
    w("\n## 3. Markouts: does the price move their way after they trade?\n")
    if not has_tape:
        w("_No tape downloaded yet: run `python src/fetch_tape.py`._\n")
    else:
        w("Markout = d x (Yes price at t+h - their Yes-axis fill price), from the last market print at or before t+h "
          "(prints collapsed to a size-weighted price per second, since timestamps are 1 s resolution). "
          "Cents/share are averaged per leg; USDT sums are size-weighted. t-stat is over per-market sums (fills in a market are correlated).\n\n")
        rows = []
        for role in ["all", "taker", "maker"]:
            s = df if role == "all" else df[df.role == role]
            if s.empty:
                continue
            for name, _ in HORIZONS:
                col = f"mo_{name}"
                v = s[col].dropna()
                per_mkt = s.groupby("market_id")[col].sum(min_count=1)
                rows.append(dict(role=role, horizon=name, legs=len(v),
                                 avg_cents=s[f"{col}_c"].mean(), usdt=v.sum(),
                                 bps_of_notional=v.sum() / s.loc[v.index, "notional"].sum() * 1e4 if len(v) else np.nan,
                                 pct_positive=(v > 0).mean() * 100 if len(v) else np.nan,
                                 tstat_markets=tstat(per_mkt)))
            v = s.pnl_gross
            rows.append(dict(role=role, horizon="final", legs=len(v), avg_cents=(s.d * (s.yes_final - s.yes_price) * 100).mean(),
                             usdt=v.sum(), bps_of_notional=v.sum() / s.notional.sum() * 1e4,
                             pct_positive=(v > 0).mean() * 100, tstat_markets=tstat(s.groupby("market_id").pnl_gross.sum())))
        mot = pd.DataFrame(rows)
        mot.to_csv(REPORTS / "markouts.csv", index=False)
        w(md_table(mot))

        # -------------------------------------------------- e) copy-trade simulation
        w("\n## 4. Copy-trade simulation\n")
        w("Copy every target leg in the same Yes-axis direction and size, as a **taker**, after a delay L. "
          "Entry = the worse (for the copier) of the target's price and the last print at t+L (legs where t+L is after the market's last print are dropped: too late to copy); "
          "taker fee = feeRateBps x min(p, 1-p) x shares at the copier's price; held to resolution / mark. "
          "`net_neutral` instead enters at the last print at t+L (no worst-of). Neither models the spread or depth "
          "a copier would cross, so both flatter the copier. "
          f"`net_aggr` enters at the first print at or after t+L (up to {AGGR_WINDOW_S} s later) whose taker traded in the "
          "copier's direction, i.e. the price a real taker paid on the copier's side of the book; it is the most realistic column. "
          "`aggr_legs` counts legs with such a print.\n\n")
        rows = []
        split_ms = ts_ms(PERIOD_SPLIT)
        for subset, s in [("all legs", df), ("their taker legs", df[df.role == "taker"]),
                          ("their maker legs", df[df.role == "maker"]),
                          (f"before {PERIOD_SPLIT[:10]}", df[df.ts < split_ms]),
                          (f"after {PERIOD_SPLIT[:10]}", df[df.ts >= split_ms])]:
            if s.empty:
                continue
            for c_name, _ in DELAYS:
                px = s[f"copy_px_{c_name}"]
                ok = px.notna()
                ss = s[ok]
                entry = np.where(ss.d > 0, np.maximum(ss.yes_price, px[ok]), np.minimum(ss.yes_price, px[ok]))
                own_p = np.where(ss.d > 0, entry, 1 - entry)  # price of what the copier actually buys/sells
                # copier fee: price on the traded outcome's axis; min(p,1-p) is symmetric so yes-axis works
                fee = ss.feeRateBps.fillna(0).values / 1e4 * np.minimum(entry, 1 - entry) * ss.shares.values
                gross = ss.d.values * (ss.yes_final.values - entry) * ss.shares.values
                net = gross - fee
                # neutral variant: copier simply gets the last print at t+L
                pxn = px[ok].values
                net_n = (ss.d.values * (ss.yes_final.values - pxn) * ss.shares.values
                         - ss.feeRateBps.fillna(0).values / 1e4 * np.minimum(pxn, 1 - pxn) * ss.shares.values)
                notional = (np.where(ss.side == "BUY", ss.price, ss.price) * ss.shares).sum()
                per_mkt = pd.Series(net, index=ss.index).groupby(ss.market_id).sum()
                # aggressive entry: the price the next same-direction taker actually paid
                pa = s[f"aggr_px_{c_name}"]
                oka = pa.notna()
                sa = s[oka]
                pav = pa[oka].values
                net_a = (sa.d.values * (sa.yes_final.values - pav) * sa.shares.values
                         - sa.feeRateBps.fillna(0).values / 1e4 * np.minimum(pav, 1 - pav) * sa.shares.values)
                not_a = (sa.price * sa.shares).sum()
                per_mkt_a = pd.Series(net_a, index=sa.index).groupby(sa.market_id).sum()
                rows.append(dict(subset=subset, delay=c_name, legs=int(ok.sum()), coverage_pct=ok.mean() * 100,
                                 gross=gross.sum(), fees=fee.sum(), net=net.sum(), net_neutral=net_n.sum(),
                                 net_per_100_notional=net.sum() / notional * 100 if notional else np.nan,
                                 target_net_same_legs=ss.pnl.sum(),
                                 slippage_vs_target=(ss.d.values * (entry - ss.yes_price.values) * ss.shares.values).sum(),
                                 tstat_markets=tstat(per_mkt),
                                 aggr_legs=int(oka.sum()), net_aggr=net_a.sum(),
                                 aggr_per_100=net_a.sum() / not_a * 100 if not_a else np.nan,
                                 target_net_aggr_legs=sa.pnl.sum(), tstat_aggr=tstat(per_mkt_a)))
        cp = pd.DataFrame(rows)
        cp.to_csv(REPORTS / "copy_sim.csv", index=False)
        w(md_table(cp))
        w(f"\nTarget's own result for comparison: {tot:,.2f} USDT net ({tot / vol * 100:.2f} per 100 notional).\n")

    # -------------------------------------------------- f) behaviour
    w("\n## 5. Behaviour\n")
    two = df.assign(sgn=df.d * df.notional).groupby("market_id").agg(
        signed=("sgn", "sum"), gross=("notional", "sum"))
    two["one_sidedness"] = (two.signed.abs() / two.gross)
    w(f"- One-sidedness per market (|net Yes-axis notional| / gross notional; 1 = only one direction, "
      f"~0 = flips both ways like a market maker): median {two.one_sidedness.median():.2f}, "
      f"notional-weighted {(two.one_sidedness * two.gross).sum() / two.gross.sum():.2f}.\n")
    w(f"- Holding span per market (first to last fill): median {mk.hold_h.median():,.2f} h, "
      f"75th pct {mk.hold_h.quantile(.75):,.2f} h.\n")
    hrs = df.groupby(df.time.dt.hour).notional.sum()
    w(f"- Busiest UTC hours by notional: {', '.join(f'{h:02d}h' for h in hrs.sort_values(ascending=False).head(5).index)}.\n")
    q = df.notional.quantile([.5, .9, .99]).values
    w(f"- Fill size USDT: median {q[0]:,.1f}, p90 {q[1]:,.1f}, p99 {q[2]:,.1f}, max {df.notional.max():,.1f}.\n")
    gap = (df.price - df.price_reported).abs()
    w(f"- Data check: taker legs where reported taker price != maker-VWAP price: "
      f"{int(((gap > 1e-9) & (df.role == 'taker')).sum()):,} of {int((df.role == 'taker').sum()):,} "
      f"(analysis uses the maker VWAP).\n")
    w(f"- Final values: " + ", ".join(f"{k} {v:,}" for k, v in fin.final_source.value_counts().items()) + " markets.\n")
    trunc = 0
    sp = RAW / "tape_state.json"
    if sp.exists():
        st = json.loads(sp.read_text())
        trunc = sum(len(v.get("truncated", [])) for v in st.values())
        missing = sum(1 for m in emb if str(m) not in st)
        w(f"- Tape: {sum(len(v[0]) for v in tapes.values()):,} prints over {sum(1 for v in tapes.values() if len(v[0])):,} markets; "
          f"{trunc} windows truncated, {missing} markets without tape.\n")

    # -------------------------------------------------- verdict (mechanical)
    w("\n## 6. Verdict inputs\n")
    lines = []
    lines.append(f"Net PnL {tot:,.2f} USDT = {tot / vol * 100:.2f}% of notional; "
                 f"t-stat over markets {tstat(mk.pnl):.2f}; without top-5 markets {tot - top5:,.2f}.")
    maker_share = (df.role == "maker").mean() * 100
    lines.append(f"Maker share of fills {maker_share:.0f}%: "
                 + ("mostly passive - a copier crossing the spread will not get their prices." if maker_share > 60
                    else "mostly aggressive - their entries are reproducible in principle."))
    if has_tape:
        def cp_net(sub, dl):
            r = cp[(cp.subset == sub) & (cp.delay == dl)]
            return float(r.net.iloc[0]) if len(r) else float("nan")
        lines.append(f"Copy sim (all legs) net: 10s {cp_net('all legs', '10s'):,.2f}, 1m {cp_net('all legs', '1m'):,.2f}, "
                     f"5m {cp_net('all legs', '5m'):,.2f} USDT.")
        m5 = mot[(mot.role == "all") & (mot.horizon == "5m")]
        if len(m5):
            lines.append(f"5-minute markout {float(m5.avg_cents.iloc[0]):.2f} c/share "
                         f"({float(m5.pct_positive.iloc[0]):.0f}% of legs positive).")
    if pnl_api is not None:
        lines.append(f"API-reported PnL {pnl_api:,.2f} vs fill-based {tot:,.2f}.")
    for l in lines:
        w(f"- {l}\n")
    w("\nRules of thumb used for the conclusion: copyable edge needs (1) positive copy-sim net at a delay you "
      "can actually achieve, (2) t-stat over markets above ~2, (3) PnL not carried by a handful of markets, "
      "(4) taker-style entries or markouts that stay positive after minutes, not seconds.\n")

    (REPORTS / "report.md").write_text("".join(R))
    fin.to_csv(REPORTS / "market_finals.csv", index=False)
    print(f"wrote {REPORTS / 'report.md'} and CSVs ({n_legs} legs, {n_mkts} markets)")


if __name__ == "__main__":
    main()
