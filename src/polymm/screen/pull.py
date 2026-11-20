"""Pull, per sampled market: the YES book, the price history (24 h at 1 min, 7 d at 5 min), the last ≤ 3 000 taker
trades, and open interest. One folder per market under reports/screen/markets/<condition_id>/; finished files skipped.

    CLOB  GET /book?token_id=             bids/asks (price, size) for the YES token, tick, neg_risk
    CLOB  GET /prices-history?market=<token>&interval=1d&fidelity=1   (1-minute points, 24 h; '1w' allows 5 min at best)
    CLOB  GET /prices-history?market=<token>&interval=1w&fidelity=5
    DATA  GET /v2/trades?condition=&taker_only=true&limit=1000[&cursor=]   taker rows, newest first
    DATA  GET /v2/oi?condition=a,b,…      open interest in USD, 20 per call

Why sample by family with a cap: ranking needs every family represented, and the busiest families (sports, BTC 15m)
would otherwise take every slot. Why ≤ 4 concurrent + a pause: the Data API has no published limit for these routes;
D-045 downloaded 1 800 markets this way without a 429.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path

import httpx
import polars as pl

log = logging.getLogger(__name__)

CLOB = "https://clob.polymarket.com"
DATA = "https://data-api.polymarket.com"
UA = {"User-Agent": "polymm-research/0.1"}
CONCURRENCY, PAUSE = 4, 0.15
TRADE_PAGES = 3
TRADE_COLS = ["timestamp", "price", "size", "side", "outcome_index", "token_id", "proxy_wallet", "transaction_hash"]
TRADE_SCHEMA = {"timestamp": pl.Int64, "price": pl.Float64, "size": pl.Float64, "side": pl.Utf8, "outcome_index": pl.Int32,
                "token_id": pl.Utf8, "proxy_wallet": pl.Utf8, "transaction_hash": pl.Utf8}


def sample(u: pl.DataFrame, target: int = 360, cap: int = 40, floor: int = 6) -> pl.DataFrame:
    """Top markets per family by 24 h volume, cap per family lowered until the total fits the target.
    Why a floor: a family with 3 markets keeps all 3; the cap only trims the big families."""
    # Why keep closed Up/Down windows: they ARE the family's tape (universe.updown_history); they bypass the cap
    keep = u.filter(pl.col("closed_window") & pl.col("yes_token").is_not_null())
    u = u.filter(~pl.col("closed_window") & pl.col("accepting_orders") & pl.col("yes_token").is_not_null() & (pl.col("volume24h") > 0))
    while True:
        s = (u.sort("volume24h", descending=True).with_columns(pl.int_range(pl.len()).over("family").alias("_r"))
             .filter(pl.col("_r") < cap).drop("_r"))
        if s.height + keep.height <= target or cap <= floor:
            return pl.concat([s, keep])
        cap -= 2


async def _get(http: httpx.AsyncClient, url: str, params: dict) -> dict | list | None:
    for attempt in range(7):
        try:
            r = await http.get(url, params=params)
        except httpx.HTTPError as e:
            await asyncio.sleep(1.5 * 2 ** attempt)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            await asyncio.sleep(min(30, float(r.headers.get("retry-after", 1.5 * 2 ** attempt))))
            continue
        if r.status_code != 200:
            return None
        return r.json()
    return None


def _write(df: pl.DataFrame, path: Path) -> None:
    tmp = path.with_suffix(".tmp")
    df.write_parquet(tmp, compression="zstd")
    os.replace(tmp, path)


async def _market(http: httpx.AsyncClient, sem: asyncio.Semaphore, row: dict, d: Path, stats: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    tok, cond = row["yes_token"], row["condition_id"]
    async with sem:
        if not (d / "book.json").exists():
            b = await _get(http, f"{CLOB}/book", {"token_id": tok})
            (d / "book.json").write_text(json.dumps(b or {}))
            await asyncio.sleep(PAUSE)
        for name, params in (("prices_1m", {"market": tok, "interval": "1d", "fidelity": 1}),
                             ("prices_5m", {"market": tok, "interval": "1w", "fidelity": 5})):
            if (d / f"{name}.parquet").exists():
                continue
            h = await _get(http, f"{CLOB}/prices-history", params)
            pts = (h or {}).get("history") or []
            _write(pl.DataFrame({"t": [int(p["t"]) for p in pts], "p": [float(p["p"]) for p in pts]},
                                schema={"t": pl.Int64, "p": pl.Float64}), d / f"{name}.parquet")
            await asyncio.sleep(PAUSE)
        if not (d / "trades.parquet").exists():
            rows, cursor = [], None
            for _ in range(TRADE_PAGES):
                params = {"condition": cond, "taker_only": "true", "limit": 1000}
                if cursor:
                    params["cursor"] = cursor
                body = await _get(http, f"{DATA}/v2/trades", params)
                page = (body or {}).get("data") or []
                rows.extend({k: t.get(k) for k in TRADE_COLS} for t in page)
                cursor = ((body or {}).get("pagination") or {}).get("next_cursor")
                await asyncio.sleep(PAUSE)
                if not page or not cursor:
                    break
            _write(pl.DataFrame(rows, schema=TRADE_SCHEMA) if rows else pl.DataFrame(schema=TRADE_SCHEMA), d / "trades.parquet")
            stats["trades"] += len(rows)
    stats["done"] += 1
    if stats["done"] % 50 == 0:
        log.info("%d / %d markets, %.0f s", stats["done"], stats["n"], time.time() - stats["t0"])


async def _oi(http: httpx.AsyncClient, conds: list[str]) -> dict[str, float]:
    out = {}
    for i in range(0, len(conds), 20):
        body = await _get(http, f"{DATA}/v2/oi", {"condition": ",".join(conds[i:i + 20])})
        for r in (body or {}).get("data") or []:
            out[r["condition_id"]] = float(r.get("value") or 0)
        await asyncio.sleep(PAUSE)
    return out


async def pull(s: pl.DataFrame, out: Path) -> dict:
    sem = asyncio.Semaphore(CONCURRENCY)
    stats = {"n": s.height, "done": 0, "trades": 0, "t0": time.time()}
    async with httpx.AsyncClient(timeout=40, headers=UA) as http:
        await asyncio.gather(*(_market(http, sem, r, out / "markets" / r["condition_id"], stats) for r in s.iter_rows(named=True)))
        oi = await _oi(http, s["condition_id"].to_list())
    (out / "oi.json").write_text(json.dumps(oi))
    stats["seconds"] = round(time.time() - stats["t0"], 1)
    stats["oi_markets"] = len(oi)
    return stats
