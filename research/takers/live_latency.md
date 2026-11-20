# Can we see the wallet in time? — PARTIAL (2026-11-19, cut by the time budget)

Question: a live "toxic-flow" feature needs each fill's wallet within seconds. Planned: Data API polling vs the CLOB WebSocket trade tape, the
per-user activity endpoint, our own RTDS `activity` feed (it carries `proxy_wallet` and `ts_trade` per trade, `src/polymm/feeds/parsers.py`
`poly_activity`), and the historical ceiling of the feature at lags 0/2/5/10 s from `reports/takers/fills.parquet`.

Done: an API-only probe (`src/polymm/takers/live_latency.py`, `reports/takers/live/api_latency.json`): poll `/v2/trades?taker_only=true`
for the live BTC 15m window every 1.5 s; first-seen time vs the trade's own timestamp (1 s precision). Runs of 120 s and 40 s around
11:52–11:56 UTC+1 saw no trade that was new after the first poll, so **no latency number yet**; the rows present carried `proxy_wallet`.

Not done: WebSocket leg, per-user endpoint, RTDS activity latency (the likely fast path: our feed already records wallets per trade, so
`ts_recv − ts_trade` on one recorded hour would answer it offline), and the feature ceiling. Rerun the probe for ≥ 10 min at a busy hour.
