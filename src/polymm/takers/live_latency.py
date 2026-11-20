"""API-only latency probe (partial, 2026-11-19): how long after a BTC 15m trade does the Data API show it with the wallet?
Polls /v2/trades for the live window every 1.5 s for DURATION_S seconds; first-seen time vs the trade's own timestamp (s precision).
Why API-only: the WebSocket leg was cut by the time budget; this gives the upper bound of the wallet's visibility delay."""
from __future__ import annotations
import json, sys, time
from pathlib import Path
import httpx, polars as pl

API = "https://data-api.polymarket.com/v2/trades"
GAMMA = "https://gamma-api.polymarket.com/events"
H = {"User-Agent": "polymm-research/0.1"}
DURATION_S = int(sys.argv[1]) if len(sys.argv) > 1 else 150


def live_condition(http: httpx.Client) -> str:
    start = int(time.time()) // 900 * 900
    r = http.get(GAMMA, params={"slug": f"btc-updown-15m-{start}"}, headers=H, timeout=10).json()
    return r[0]["markets"][0]["conditionId"]


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    seen: dict[str, dict] = {}
    t0 = time.time()
    with httpx.Client() as http:
        cond = live_condition(http)
        while time.time() - t0 < DURATION_S:
            if int(time.time()) % 900 < 2:          # rollover: new window
                cond = live_condition(http)
            r = http.get(API, params={"condition": cond, "taker_only": "true", "limit": 50}, headers=H, timeout=10)
            now = time.time()
            for t in (r.json().get("data") or []):
                h = t.get("transaction_hash")
                if h and h not in seen:
                    seen[h] = {"first_seen": now, "ts_trade": t.get("timestamp"), "wallet_present": bool(t.get("proxy_wallet")),
                               "price": t.get("price"), "size": t.get("size")}
            time.sleep(1.5)
    df = pl.DataFrame(list(seen.values())) if seen else pl.DataFrame()
    if df.height and df.filter(pl.col("first_seen") > t0 + 2).height:
        # Why drop the first poll: rows already present at the first request have unknown age
        df = df.with_columns((pl.col("first_seen") - pl.col("ts_trade")).alias("delay_s")).filter(pl.col("first_seen") > t0 + 2)
        df.write_parquet(out / "api_latency.parquet")
        q = {"n": df.height, "seconds": round(time.time() - t0), "wallet_present_share": float(df["wallet_present"].mean()),
             **{f"delay_p{p}": round(float(df["delay_s"].quantile(p / 100)), 2) for p in (10, 50, 90)}, "delay_mean": round(float(df["delay_s"].mean()), 2)}
    else:
        q = {"n": 0, "seconds": round(time.time() - t0)}
    (out / "api_latency.json").write_text(json.dumps(q, indent=1)); print(json.dumps(q))


if __name__ == "__main__":
    main(Path("reports/takers/live"))
