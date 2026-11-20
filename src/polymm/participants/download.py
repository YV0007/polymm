"""Download every BTC 15m trade with the wallets on BOTH sides, from Polymarket's Data API.

    GET /v2/trades?condition=<id>&taker_only=false   -> every row of every match (taker + makers)
    GET /v2/trades?condition=<id>&taker_only=true    -> the taker row of each match only

    -> data/backfill/wallet_trades/mode=all/condition_id=<id>.parquet
    -> data/backfill/wallet_trades/mode=taker/condition_id=<id>.parquet

Why the API and not our own `poly_activity` feed: the feed started on 2026-11-13 21:07 and
misses 1–3 % of trades per hour; the API serves the whole history of a market and was more
complete than the feed on the market we compared (994 vs 979 rows on 263 shared matches).
Why both modes: the `all` rows carry no maker/taker flag; the `taker` rows are that flag.
A maker row is an `all` row that is not the taker row of its transaction.
Why one file per (mode, market), written once: a market is closed after 15 minutes, so its
trades never change; re-running skips finished files and only fetches what is missing.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path

import httpx
import polars as pl

log = logging.getLogger(__name__)

API = "https://data-api.polymarket.com/v2/trades"
COLS = ["timestamp", "condition_id", "token_id", "outcome", "outcome_index", "side", "price", "size",
        "proxy_wallet", "transaction_hash"]
SCHEMA = {"timestamp": pl.Int64, "condition_id": pl.Utf8, "token_id": pl.Utf8, "outcome": pl.Utf8, "outcome_index": pl.Int32,
          "side": pl.Utf8, "price": pl.Float64, "size": pl.Float64, "proxy_wallet": pl.Utf8, "transaction_hash": pl.Utf8}
# Why 4 at a time with a pause: the Data API has no published limit for this endpoint; 4 parallel
# requests stays polite and still finishes ~1,800 markets in well under an hour. 429s back off.
CONCURRENCY = 4
PAUSE_S = 0.15


async def _fetch_market(http: httpx.AsyncClient, cond: str, taker_only: bool) -> pl.DataFrame:
    rows: list[dict] = []
    cursor = None
    seen: set[str] = set()
    while True:
        params = {"condition": cond, "taker_only": "true" if taker_only else "false", "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        for attempt in range(8):
            r = await http.get(API, params=params)
            if r.status_code in (429, 500, 502, 503, 504):
                await asyncio.sleep(min(30, 1.5 * 2 ** attempt))
                continue
            r.raise_for_status()
            break
        else:
            raise RuntimeError(f"{cond}: gave up after retries")
        body = r.json()
        page = body.get("data") or []
        rows.extend({k: t.get(k) for k in COLS} for t in page)
        cursor = (body.get("pagination") or {}).get("next_cursor")
        # Why the seen-set: a cursor that repeats would loop forever; stop instead of hanging
        if not page or not cursor or cursor in seen:
            break
        seen.add(cursor)
        await asyncio.sleep(PAUSE_S)
    return pl.DataFrame(rows, schema=SCHEMA) if rows else pl.DataFrame(schema=SCHEMA)


def _write(df: pl.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.write_parquet(tmp, compression="zstd")
    os.replace(tmp, path)  # Why: a killed run leaves no half-written file that looks finished


async def download(conds: list[str], out: Path) -> dict:
    sem = asyncio.Semaphore(CONCURRENCY)
    stats = {"markets": len(conds), "fetched": 0, "skipped": 0, "rows_all": 0, "rows_taker": 0}
    t0 = time.time()

    async def one(http: httpx.AsyncClient, cond: str) -> None:
        for mode, taker_only in (("all", False), ("taker", True)):
            path = out / f"mode={mode}" / f"condition_id={cond}.parquet"
            if path.exists():
                stats["skipped"] += 1
                continue
            async with sem:
                df = await _fetch_market(http, cond, taker_only)
            _write(df, path)
            stats["fetched"] += 1
            stats[f"rows_{mode}"] += df.height
        done = stats["fetched"] + stats["skipped"]
        if done % 100 < 2:
            log.info("%d / %d files, %.0f s", done, 2 * len(conds), time.time() - t0)

    # Why a generic user agent: no personal details go to outside services
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "polymm-research/0.1"}) as http:
        await asyncio.gather(*(one(http, c) for c in conds))
    stats["seconds"] = round(time.time() - t0, 1)
    return stats
