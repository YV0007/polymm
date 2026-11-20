"""The universe: every open market on Gamma, with the fields a market-selection screen needs, grouped into families.

    GET https://gamma-api.polymarket.com/markets?active=true&closed=false&order=volume24hr&ascending=false
        &include_tag=true&limit=100&offset=0 … 2900          (offset > 3000 is refused: "use /markets/keyset")
    GET …/markets?slug=<coin>-updown-<window>-<t0 - k·w>&closed=any   the last 8 closed windows of each Up/Down series

Why 3 000 markets by 24 h volume and not all ~12 000: the screen ranks by expected maker edge per capital, and a
market with no taker volume has no maker income to measure; the 3 000th market by volume already trades ≈ 0/day.
Why Gamma and not the rewards snapshot: the snapshot (data_vps/reference/rewards) covers only paying markets; the
screen must also see the families that pay nothing (BTC 15m pays nothing and is the busiest market on the venue).
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

import httpx
import polars as pl

log = logging.getLogger(__name__)

GAMMA = "https://gamma-api.polymarket.com"
UA = {"User-Agent": "polymm-research/0.1"}
PAGE, PAGES = 100, 30   # Why 100: with include_tag=true Gamma caps a page at 100; offsets above 3 000 are refused

# Why explicit rules and not Gamma's tags alone: the tags are a flat bag ("Recurring", "Trump", "Rewards 200, 4.5, 50"),
# the slug carries the structure (btc-updown-15m-…), and one market belongs to exactly one family here.
UPDOWN = re.compile(r"^(?P<coin>[a-z]+)-updown-(?P<win>15m|1h|4h|1d|daily|weekly|\d+m)\b")
LEAGUES = ["NBA", "NFL", "NHL", "MLB", "EPL", "La Liga", "Serie A", "Bundesliga", "Ligue 1", "Champions League", "UCL",
           "Soccer", "UFC", "MMA", "Tennis", "Golf", "F1", "Cricket", "NCAA", "College Football", "College Basketball",
           "Esports", "Boxing", "Rugby", "WNBA", "MLS"]
CRYPTO_COINS = ["Bitcoin", "Ethereum", "Solana", "XRP", "Dogecoin", "BTC", "ETH", "SOL", "Crypto"]


def family(slug: str, question: str, tags: list[str], sector: str | None) -> str:
    s, q, t = slug.lower(), question.lower(), set(tags)
    m = UPDOWN.match(s)
    if m:
        return f"crypto_updown_{m['coin']}_{m['win']}"
    if "Sports" in t or any(l in t for l in LEAGUES) or sector == "Sports":
        for l in LEAGUES:
            if l in t:
                return f"sports_{l.lower().replace(' ', '_')}"
        return "sports_other"
    if "Weather" in t or "Climate" in t or sector == "Weather" or "temperature" in q:
        return "weather"
    if any(k in t for k in ("Fed", "Fed Rates", "fomc", "Economy", "Macro Indicators", "Inflation", "Economic Policy", "Jobs")) or sector == "Economics":
        return "economics"
    if any(k in t for k in ("Crypto", "Bitcoin", "Ethereum", "Solana", "Altcoins", "Memecoins")) or any(c.lower() in q for c in CRYPTO_COINS[:5]):
        return "crypto_levels"
    if "Geopolitics" in t or "World" in t or sector == "Geopolitics":
        return "geopolitics"
    if any(k in t for k in ("Politics", "Elections", "Trump", "U.S. Politics", "Congress", "Global Elections")) or sector == "Politics":
        return "politics"
    if any(k in t for k in ("Pop Culture", "Culture", "Movies", "Music", "Celebrities", "TV", "Mentions", "Awards", "Entertainment")) or sector in ("Culture", "Mentions"):
        return "culture"
    if any(k in t for k in ("Tech", "AI", "Business", "Finance", "Stocks", "IPO", "IPOs", "Earnings", "Big Tech", "Science")) or sector in ("Tech", "Finance"):
        return "tech_finance"
    return "other"


def _row(m: dict, sector: dict[str, str]) -> dict:
    toks = json.loads(m.get("clobTokenIds") or "[]")
    outs = json.loads(m.get("outcomes") or "[]")
    prices = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
    tags = [t.get("label") for t in (m.get("tags") or []) if t.get("label")]
    ev = (m.get("events") or [{}])[0]
    fs = m.get("feeSchedule") or {}
    rw = m.get("clobRewards") or []
    cond = m.get("conditionId")
    return {
        "condition_id": cond, "market_id": str(m.get("id")), "question": m.get("question"), "slug": m.get("slug"),
        "event_slug": ev.get("slug"), "event_title": ev.get("title"), "series": ev.get("seriesSlug"),
        "yes_token": toks[0] if toks else None, "no_token": toks[1] if len(toks) > 1 else None,
        "outcome0": outs[0] if outs else None, "p_yes": prices[0] if prices else None,
        "end_date": m.get("endDate"), "start_date": m.get("startDate"),
        "volume24h": float(m.get("volume24hr") or 0), "volume1wk": float(m.get("volume1wk") or 0), "volume_all": float(m.get("volumeNum") or 0),
        "liquidity": float(m.get("liquidityNum") or 0), "spread_gamma": float(m.get("spread") or 0) if m.get("spread") is not None else None,
        "best_bid": m.get("bestBid"), "best_ask": m.get("bestAsk"), "last_price": m.get("lastTradePrice"),
        "tick": float(m.get("orderPriceMinTickSize") or 0.01), "min_size": float(m.get("orderMinSize") or 0),
        "neg_risk": bool(m.get("negRisk")), "fees_enabled": bool(m.get("feesEnabled")),
        "fee_rate": float(fs.get("rate") or 0), "rebate_rate": float(fs.get("rebateRate") or 0), "fee_exponent": fs.get("exponent"),
        "rewards_min_size": float(m.get("rewardsMinSize") or 0), "rewards_max_spread_c": float(m.get("rewardsMaxSpread") or 0),
        "reward_usd_day": float(sum(float(r.get("rewardsDailyRate") or 0) for r in rw)),
        "accepting_orders": bool(m.get("acceptingOrders")), "tags": tags,
        "family": family(m.get("slug") or "", m.get("question") or "", tags, sector.get(cond)),
    }


WINDOW_S = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400, "daily": 86400}


def updown_history(http: httpx.Client, df: pl.DataFrame, sector: dict[str, str], k_windows: int = 8) -> list[dict]:
    """The last k closed windows of every Up/Down series seen in the open universe.
    Why: a 15-minute market is minutes old when it is "open", so its 24 h volume says nothing; the tape of the
    previous windows is the family's tape. Closed markets are still served by Gamma (by slug) and the Data API."""
    rows = []
    now = time.time()
    # Why a fixed list as well: a 15-minute market is seconds old when "open" and its 24 h volume is ≈ 0, so the
    # busiest series on the venue (BTC 15m, D-045) never reaches the top 2 000 by volume24hr; name the series instead
    series = {(c, w) for c in ("btc", "eth", "sol", "xrp") for w in ("15m", "1h", "4h", "1d")}
    for slug in df.filter(pl.col("family").str.starts_with("crypto_updown"))["slug"].to_list():
        m = UPDOWN.match(slug)
        if m and m["win"] in WINDOW_S:
            series.add((m["coin"], m["win"]))
    for coin, win in sorted(series):
        m = {"coin": coin, "win": win}
        w = WINDOW_S[win]
        t0 = int(now // w) * w
        # Why 64 windows for BTC 15m: it is the calibration family (D-045 truth), 8 windows is one price path too few
        for k in range(1, (64 if (coin, win) == ("btc", "15m") else k_windows) + 1):
            r = http.get(f"{GAMMA}/markets", params={"slug": f"{m['coin']}-updown-{m['win']}-{t0 - k * w}", "closed": "any", "include_tag": "true"})
            if r.status_code != 200 or not r.json():
                continue
            rows.append(_row(r.json()[0], sector) | {"closed_window": True})
            time.sleep(0.1)
    return rows


def fetch_universe(out: Path, rewards_snapshot: Path | None) -> pl.DataFrame:
    sector: dict[str, str] = {}
    if rewards_snapshot and rewards_snapshot.exists():
        r = pl.read_parquet(rewards_snapshot, columns=["condition_id", "sector"])
        sector = dict(zip(r["condition_id"], r["sector"]))
    rows = []
    with httpx.Client(timeout=60, headers=UA) as http:
        for page in range(PAGES):
            params = {"active": "true", "closed": "false", "order": "volume24hr", "ascending": "false", "include_tag": "true",
                      "limit": PAGE, "offset": page * PAGE}
            for attempt in range(6):
                r = http.get(f"{GAMMA}/markets", params=params)
                if r.status_code == 429:
                    time.sleep(float(r.headers.get("retry-after", 3)) * (attempt + 1))
                    continue
                if r.status_code == 422:   # Why: Gamma refuses offsets past ~2 000 on this route; the tail trades ≈ 0 anyway
                    ms = []
                    break
                r.raise_for_status()
                ms = r.json()
                break
            rows.extend(_row(m, sector) for m in ms if m.get("conditionId") and m.get("enableOrderBook", True))
            log.info("gamma page %d: %d markets (%d so far)", page, len(ms), len(rows))
            if len(ms) < PAGE:
                break
            time.sleep(0.2)
        df = pl.DataFrame(rows).with_columns(pl.lit(False).alias("closed_window"))
        hist = updown_history(http, df, sector)
        log.info("up/down history: %d closed windows", len(hist))
        if hist:
            df = pl.concat([df, pl.DataFrame(hist).select(df.columns)], how="vertical_relaxed")
    df = df.unique(subset=["condition_id"])
    out.mkdir(parents=True, exist_ok=True)
    df.write_parquet(out / "universe.parquet")
    return df
