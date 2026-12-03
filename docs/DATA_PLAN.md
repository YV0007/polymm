# Data & Collection Plan — Polymarket MM Research

Status: APPROVED 2026-11-05 (decisions in §4). Date: 2026-11-05. Covers the next 1–2 months (Phases 1–4, groundwork for 5).

Three blocks: **1. What data** (map, contents, purpose, source) · **2. How we collect it** (modes, architecture, build plan) · **3. How we store it** (layout, schemas, formats, scaling).

Every API detail below was checked against docs.polymarket.com on 2026-11-04. Items marked `VERIFY` are documented ambiguously and must be confirmed against live data in the first hour of recording.

---

## 1. Data map

### 1.1 Vocabulary (so the table reads cleanly)

| Term | Meaning on Polymarket |
|---|---|
| **market** | One binary question. Identified by `conditionId` (on-chain) and Gamma `id`. Has two outcome tokens. |
| **token / asset_id** | YES or NO outcome token id (a big integer string). **All CLOB and WS endpoints use token ids, not market ids.** |
| **event** | Group of markets (e.g. "Who wins the election" = one market per candidate). Mutually exclusive groups use `negRisk=true`, so Σ p ≈ 1 across the group. |
| **L2 book** | Aggregated size per price level: `[{price, size}, …]` per side. You see *how much* rests at 0.52, not *whose* orders or their queue order. Polymarket exposes only L2; L3 (per-order) does not exist publicly. |
| **snapshot** | The full L2 book at an instant. |
| **delta** | One level's new total size after a change. `size=0` means the level is gone. A delta is *not* "+10 shares"; it is "this level now holds 40". |
| **trade** | One taker order matched against resting orders. A sweep across several levels = several trade messages sharing the same `transaction_hash`. |
| **hash** | Fingerprint of book state. Same book ⇒ same hash. Used for resync detection since **there are no sequence numbers**. |
| **ts_exch / ts_recv** | Exchange timestamp inside the message (ms) vs our local receive time (ns). Both always stored. Their difference is feed+network latency; never mix them. |
| **tick size** | Min price increment. 0.01 normally; 0.001 on some markets near 0/1. Changes are announced on the WS. |

### 1.2 The datasets

Mode: **S** = stream (must be captured live, cannot be backfilled) · **P** = periodic REST poll · **B** = backfill once, re-runnable · **O** = ours (derived from the recorder itself).

| ID | Dataset | What is inside (fields) | Why we need it (phase) | Source | Mode |
|---|---|---|---|---|---|
| **D1** | **Market metadata** | `id, slug, question, conditionId, clobTokenIds[2], outcomes[2], eventId, negRisk, orderPriceMinTickSize, orderMinSize, endDate, closed, acceptingOrders, feesEnabled, feeSchedule{rate, exponent, takerOnly, rebateRate}, rewardsMinSize, rewardsMaxSpread, volume24hr, liquidity, tags/category` | Universe selection; token-id lookup; tick size & min size for the simulator (P5); fees → F and rebates in ④ (P4); reward params → ④ (P4); `endDate` → capital lock and resolution horizon (P4–5) | Gamma `GET https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=…&offset=…` (also `/markets/keyset`, `/events`) | P, daily + at recorder start |
| **D2** | **Rewards config** | per market: `rewards_min_size, rewards_max_spread, rewards_config[{rate_per_day, start_date, end_date, total_rewards}]` | `rate_per_day` = size of the daily pool → the only way to value a quote in $ (P4) | CLOB `GET https://clob.polymarket.com/rewards/markets/multi` (`VERIFY` exact path; SDK `list_reward_markets()`) | P, daily |
| **D3** | **Book snapshot** | `market (conditionId), asset_id, bids[{price,size}], asks[{price,size}], hash, timestamp(ms)`; REST adds `tick_size, neg_risk, min_order_size, last_trade_price`. REST: best levels are the **last** elements of each array. | Starting state for book reconstruction; depth/spread (P2); resync anchor after any gap (P1) | WS `book` event (on subscribe + occasionally) and REST `GET https://clob.polymarket.com/book?token_id=` / `POST /books` (≤500) | S + P (REST every 60 s and on every reconnect) |
| **D4** | **Book deltas** | `market, timestamp(ms), price_changes[{asset_id, price, size, side(BUY/SELL), hash, best_bid, best_ask}]`. `size` = new total at that level (`VERIFY`). | **The core dataset.** Queue position & depth over time (P2); microprice/mid at every instant for markouts (P3); reward-sampling of the book (P4); event-level replay for honest fills (P5). Cannot be backfilled anywhere. | WS `price_change` | S |
| **D5** | **Trades (live)** | `market, asset_id, price, size, side, fee_rate_bps, timestamp(ms), transaction_hash`. `side` = taker side (`VERIFY`: BUY means taker bought YES-token). | Markouts: fill price vs fair value τ later (P3); flow rate λ and size distribution (P2); which deltas were fills vs cancels (P5); `fee_rate_bps` → F and rebate (P4) | WS `last_trade_price` | S |
| **D6** | **Trades (historical)** | `timestamp(s), price, size, usdc_size, side, proxy_wallet, transaction_hash, outcome, outcome_index, token_id, condition_id`. `taker_only=true` ⇒ one row per fill. **3 years back** per condition. | Long-horizon flow stats before our recording is long enough (P2); sweep detection via shared `transaction_hash`; wallet-level toxicity: which wallets' fills have bad markouts → future "z" signal (P3+) | Data API `GET https://data-api.polymarket.com/v2/trades?condition=<id>&taker_only=true&limit=1000&cursor=…` (cursor pagination, no offset) | B |
| **D7** | **Tick size changes** | `market, asset_id, old_tick_size, new_tick_size, timestamp` | Simulator must know legal prices at every time (P5) | WS `tick_size_change` | S |
| **D8** | **Price history (coarse)** | `[{timestamp, price, resolution_seconds}]`; 1-min kept ≥7 d, 5-min ≥60 d, 30-min ≥90 d, 3h/12h permanent; explicit range ≤15 days per call | Jump frequency/size over months (P2); sanity check of our own mid series. **Not** for markouts (too coarse). | Data API `GET /v2/prices-history?token_id=&start=&end=&bucket_seconds=` | B |
| **D9** | **Resolutions** | winning outcome, resolution time, status | V_T for term ③; label every recorded market with its final value (P4–5) | Data API `GET /v2/resolutions?condition=` + WS `market_resolved` (needs `custom_feature_enabled: true`) | B + S |
| **D10** | **Events** | `id, slug, title, negRisk, markets[]`, end dates | Neg-risk groups → Σp = 1 constraint for fair value (P3); grouping for portfolio view (P5) | Gamma `GET /events?id=` | P, daily |
| **D11** | **Open interest** | per condition: OI in $ | Capital in market, crude proxy for "importance"; optional | Data API `GET /v2/oi?condition=` | P, daily |
| **D12** | **Recorder health** | `ts, conn_id, msgs_total, msgs_by_type, reconnects, gaps_detected, hash_mismatches, queue_depth, write_latency_ms, bytes_written` | Data you cannot audit is data you cannot trust. Every analysis later starts with "was the feed healthy here?" | ours | O, every 10 s |
| **D13** | **Raw WS frames** | verbatim JSON text + `ts_recv_ns` + `conn_id` | Insurance. Any parser bug or schema misunderstanding is recoverable by replaying raw. zstd-19, hourly files, ~50–120 MB/day. | ours | O, continuous |

**Later, not now:** external reference prices (Binance BTC/ETH spot via WS) for the crypto-threshold markets' fair value model (P3+). Same recorder design, different `Source` class — this is one reason the collector is built pluggable.

### 1.3 What each dataset is *for*, in one picture

```
D1/D2/D10 (metadata)  ──►  which markets, what tick, what fees, what rewards pool
D3 + D4   (book)      ──►  book state at every instant  ──►  mid, microprice, depth, queue
D5 / D6   (trades)    ──►  fills: when, price, size, taker side
D9        (resolution)──►  V_T

markout(τ) for fill i  =  s_i · ( m(t_i + τ) − P_i )      needs D4 (m) + D5 (P_i, s_i)
reward value of quote  =  f(book samples, rewardsMaxSpread, rate_per_day)   needs D4 + D1 + D2
simulator fill         =  queue(D4) ∧ trade(D5) at my level                  needs D4 + D5 + D7
```

### 1.4 Historical vs live availability (the asymmetry)

| | Backfillable? | From where |
|---|---|---|
| Trades | Yes, 3 years | Data API D6 |
| Coarse prices | Yes, months | Data API D8 |
| Resolutions, metadata | Yes | D1, D9, D10 |
| **Book snapshots / deltas** | **No** (official). Third-party: Tardis from 2026-05-25 (free: 1st of each month), Telonex from 2025-10-11 (paid) | **our recorder** |

Decision: record our own, use Tardis' free 2026-12-01 day only as a validator for our recorder.

---

## 2. Collection

### 2.1 Three collection modes, three programs

| Mode | Program | Runs | What it handles |
|---|---|---|---|
| Stream | `recorder` | 24/7 as a service | D3(WS), D4, D5, D7, D9(WS), D12, D13 |
| Poll | inside `recorder` as tasks | 60 s / daily | D3(REST), D1, D2, D10, D11 |
| Backfill | `backfill` CLI | on demand, idempotent | D6, D8, D9(REST) |
| Universe | `UniverseWatcher` inside `recorder` | every 60 s | turns the *rules* in `config.yaml` (market families) into the live token set; subscribes/unsubscribes on the open connection |

### 2.2 Recorder architecture

Five stations in a line, plus one side loop.

| # | Station | Does | Must be |
|---|---|---|---|
| ① | `WsSource` (listener) | Keeps the WebSocket open. On each message: stamp `ts_recv_ns`, put raw text on the queue. On disconnect: reconnect with backoff, enqueue a `RECONNECT` marker. | Never blocked. Does no parsing or disk I/O. |
| ② | `asyncio.Queue(maxsize=50k)` | Buffer between fast arrivals and slower processing. | Bounded, so a stuck downstream is visible in health, not a memory leak. |
| ③ | Interpreter (`Dispatcher` → `RawSink`, `Parser`, `BookState`) | Pull one message: write raw text to `jsonl.gz`; parse JSON → typed record; if delta, apply to in-memory book for that token and remember the hash; append record to its table buffer. | Raw written before parsing (insurance). |
| ④ | `ParquetSink` (writer) | Every 5 s or 10k rows: write a buffer as one Parquet file. Runs in a thread. Writes `.tmp`, then renames. | Slow is fine; never on the event loop; never leaves a half file. |
| ⑤ | Side loop: `RestPoller` + `Health` | Every 60 s: `POST /books` for all tokens, compare each hash with `BookState`. Match → nothing. Mismatch → log gap, reset that book from REST, emit a `snapshot_rest` row. Every 10 s: write counters (msgs/s, reconnects, gaps, queue depth, write latency). | Independent of the stream it audits. |

```
 Polymarket WS
      │  raw text
      ▼
 ① WsSource          stamp ts_recv, enqueue
      │
      ▼
 ② Queue (50k)       buffer for bursts
      │
      ▼
 ③ Interpreter
    ├─► RawSink       raw text → jsonl.gz
    ├─► Parser        json → typed record
    ├─► BookState     apply delta, keep hash
    └─► Buffers       one per table
      │
      ▼
 ④ ParquetSink       flush every 5 s / 10k rows
                     (thread, atomic rename)

 ⑤ Side loop
    RestPoller 60 s ─► GET /books ─► hash == BookState.hash ?
         yes → nothing
         no  → log gap, reset book, emit snapshot_rest → Buffers
    Health 10 s   ─► counters → health table + log
```

Why a pipeline rather than one function: each station has a different speed and failure mode. The listener must never block (or timestamps lie). The writer may be slow. The auditor must be independent of the stream it audits. Separating them lets each be tested, replaced (S3 for disk, Binance for Polymarket) and scaled (writer into its own process) on its own.

### 2.3 Components (pluggable, OOP) and the reason each exists

| Class | Responsibility | Why it is its own class |
|---|---|---|
| `Source` (ABC) → `PolymarketWsSource`, later `BinanceWsSource` | Connect, subscribe, heartbeat (`PING` every 10 s), yield `(ts_recv_ns, raw_text)`. Reconnect with exponential backoff; on reconnect emit a `RECONNECT` marker. | New venue = new subclass, nothing else changes. Keeps I/O separate from meaning. |
| `Parser` → `PolymarketMarketParser` | raw JSON → typed `Record` dataclasses (`BookSnapshot`, `BookDelta`, `Trade`, `TickChange`, `Resolved`). Unknown `event_type` → logged, kept in raw, dropped from tables. | One place that knows the message format. When Polymarket changes a field, one file changes. |
| `BookState` | Local L2 book per token: apply snapshot, apply delta, compute hash-independent sanity (crossed book? negative size?), store last hash. | Needed for gap detection (no seq numbers) and gives best bid/ask/microprice for health. Reused as-is by the simulator in P5. |
| `Sink` (ABC) → `ParquetSink`, `RawJsonlSink`, later `S3Sink` | Accept records, buffer, flush atomically (write `.tmp`, rename). | Swap local disk for S3 without touching the recorder. Atomic rename = a crash never leaves a half-written Parquet file. |
| `UniverseWatcher` | Every 60 s: for each family rule in config, compute the slugs that should be live now (15m: current + next 2 windows; daily ladder: today + next 2 days; fixed: as listed), resolve slug → `clobTokenIds` via Gamma, `subscribe` new tokens, `unsubscribe` tokens whose market ended >10 min ago, write every change to the `markets` table. | Rolling markets (BTC 15m) get new token ids every 15 minutes; a static token list cannot record them. Subscribing before the window opens captures book formation. |
| `RestPoller` | Every 60 s `POST /books` for all tokens; compare hash with `BookState`; on mismatch → emit `snapshot_rest`, reset book, count a gap. | Silent drops on the WS are otherwise invisible. 60 s bounds how long a wrong book can live. |
| `Health` | Counters → `health` table + log line. | Audit trail. |
| `Recorder` | Owns the event loop, wires the above, handles SIGTERM (flush everything, then exit). | Composition root. Only file that knows about all others. |
| `Config` (pydantic) | `config.yaml` → typed settings: token list, paths, flush params, poll intervals. | Validated at start; typos fail loudly, not at 3 am. |

### 2.4 Key design decisions and why

1. **Reader does one thing: stamp and enqueue.** `ts_recv_ns = time.time_ns()` is taken *before* any parsing. Parsing, hashing, writing happen downstream. Otherwise your "latency" measurement includes your own code.
2. **Bounded queue, not unbounded.** If the writer stalls, `queue.put` blocks and health shows `queue_depth` at max → you see the problem. Unbounded = silent memory growth = OOM at 4 am.
3. **Writer flushes in a thread (`asyncio.to_thread`).** Parquet encoding + gzip + fsync can take tens of ms; on the event loop that delays stamping the next message.
4. **Raw first.** Raw frames hit disk before any interpretation. Tables are a *view* on raw. A bug in `Parser` costs a re-run, not data.
5. **Reconnect ⇒ resubscribe ⇒ REST snapshot ⇒ mark gap.** A reconnect without a fresh snapshot means every delta afterwards is applied to a stale book, and nothing tells you.
6. **Hash check every 60 s, not continuously.** Continuous local-hash recomputation would need Polymarket's exact hash algorithm (undocumented). Comparing their REST hash with their last WS hash needs nothing.
7. **Config holds rules, not tokens.** For rolling markets a token list is stale in 15 minutes. Config names *families* (`btc-updown-15m`, `bitcoin-above-on-{date}`, fixed slugs); `UniverseWatcher` resolves them to tokens continuously and logs every subscribe/unsubscribe to the `markets` table, so a run is still reproducible from the data.
8. **Dataclasses for records, not dicts.** Typos in field names fail at construction. Schema lives in code, Parquet schema is derived from it — one source of truth.
9. **asyncio, single process.** 20–40 tokens at <1k msgs/s is far below one core. Multiprocessing now = complexity without benefit. The queue boundary is where a second process would go later.
10. **Idempotent backfill.** `backfill` writes `dt=`-partitioned files keyed by `(condition_id, cursor_page)`; re-running overwrites identical files. Safe to retry after any failure.

### 2.5 Scaling path (what changes when it must)

| Trigger | Change | Untouched |
|---|---|---|
| >500 tokens | Several `WsSource` instances, one connection each, same queue | Parser, Sink, schemas |
| Writer can't keep up | Replace in-process queue with Redis/Kafka; `Recorder` splits into reader process + writer process | Source, Parser, schemas |
| Laptop can't stay up | Same code on a VPS under `systemd`; nightly `rsync` of `data/` | everything |
| Disk full | `S3Sink` instead of local `ParquetSink`; analysis reads `s3://` with the same DuckDB/polars code | everything |
| Add Binance for fair value | `BinanceWsSource` + `BinanceParser`, new table | Recorder, sinks |

### 2.6 Market batch (approved 2026-11-05)

| Slot | Family rule | Live tokens | Why |
|---|---|---|---|
| BTC 15m | `btc-updown-15m-{ts}`, `ts` = window start (unix, multiple of 900); keep current + next 2 windows | 2 per window, ~6 | Most toxic regime; external fair value (spot BTC). Tick 0.01, min 5, taker fee 7%·p(1−p), rebate 20%, rewards 50 sh / 4.5¢. Resolves on Chainlink TWAP vs open. |
| BTC daily ladder | `bitcoin-above-on-{month}-{day}-{year}` event; keep today + next 2 days | 11 strikes × 2 × 3 ≈ 66 | A strike ladder: monotonic constraint, `Φ(d₂)` fair value, 0.001 tick (no tick floor), volume ramps from calm to toxic over 7 days. Resolves on Binance BTC/USDT 1-min close at 12:00 ET. |
| Fed Dec 25 bp hike | fixed slug `will-the-fed-increase-interest-rates-by-25-bps-after-the-december-2026-meeting-20260729232808636` (+ sibling outcomes of the neg-risk event) | 2 (8 with siblings) | Calm, rewards-heavy ($500/day), neg-risk group (Σp = 1), one scheduled jump 2026-12-09. The Phase 4 baseline. |

≈ 75 tokens, one WS connection. Rejected for batch 1: politics, midterm markets (resolve within days), Le Pen 2027 (0.001 tick, thin), sports (later batch).

### 2.7 Build plan

Build mode (decision 5): steps 1–7 are built end to end with the reasoning in comments; checks and the audit are run together; `VERIFY` findings are confirmed before they are baked into schemas.

| Step | Deliverable | You verify by |
|---|---|---|
| 0 | Decisions below answered | — |
| 1 | Repo skeleton: `pyproject.toml` (uv, py3.12; deps `websockets httpx pyarrow polars duckdb pydantic pyyaml`), `src/polymm/{config,records,sources,parsers,book,sinks,recorder,health}.py`, `scripts/`, `data/` git-ignored | `uv run python -c "import polymm"` |
| 2 | `UniverseWatcher` + Gamma client; `config.yaml` with the three family rules | `uv run polymm universe` prints the tokens that would be subscribed right now, with questions |
| 3 | `WsSource` + `RawSink` only (dump frames, zstd) | Run 10 min; decompress; count `event_type`s; confirm `VERIFY` items (delta semantics, trade side) |
| 4 | `Parser`, `BookState`, `ParquetSink`, `Recorder` wiring | Run 10 min; `duckdb` → `SELECT event_type, count(*) FROM 'data/events/book_events/**/*.parquet' GROUP BY 1`; plot best bid/ask for one token |
| 5 | `RestPoller`, reconnect, `Health` | Turn Wi-Fi off 30 s; see `reconnects=1, gaps≥1, snapshot_rest` rows; book matches REST after |
| 6 | `launchd` plist (laptop) with `caffeinate`; `scripts/audit.py` (msgs/hour, gaps, mismatches per token) | Run overnight; audit in the morning |
| 7 | `scripts/backfill.py` for D6, D8, D9 | Row counts vs Data API totals; re-run → no duplicates |
| 8 | VPS (Hetzner CX22, EU) + `systemd` + nightly `rsync` back | Compare one day laptop vs VPS: same msg counts ± reconnect gaps |
| 9 | 2026-12-01: diff one token's day vs Tardis free dataset | Same trades, same snapshot counts within tolerance |

Steps 1–5 in one go, then 6–7. Step 8 when 6 has run clean for 2–3 days.

---

## 3. Storage

### 3.1 Principles

- **Raw → events → derived.** Three layers. Raw is never modified. Events are append-only parsed tables. Derived (top-of-book series, markout tables, book reconstructions) is built later by research code and can always be rebuilt from events.
- **Parquet + Hive partitions, local now, same layout on S3 later.** Column store, ~10× compression on repetitive columns, predicate pushdown on partitions, zero-copy into polars/DuckDB/pandas. SQLite/Postgres would force row-at-a-time inserts and give nothing we need.
- **Query with DuckDB (SQL) or polars (Python).** Both read a partitioned directory as one table: `SELECT * FROM 'data/events/trades/**/*.parquet' WHERE dt='2026-11-06'`.
- **Timestamps are `int64` epoch UTC.** Nanoseconds for `ts_recv`, milliseconds for `ts_exch`. Never tz-naive datetimes, never strings.
- **Prices `float64`, sizes `float64`, ids `string`.** Token ids exceed int64; they stay strings.

### 3.2 Layout

```
POLY MM/
├── config.yaml
├── data/                                  # git-ignored
│   ├── raw/
│   │   └── ws_market/dt=2026-11-06/hour=14/frames-140001-003.jsonl.zst
│   ├── events/
│   │   ├── book_events/dt=2026-11-06/hour=14/part-141503-00012.parquet
│   │   ├── trades/     dt=2026-11-06/hour=14/part-….parquet
│   │   ├── tob/        dt=…/hour=…/part-….parquet      # server-side best bid/ask events
│   │   ├── tick_changes/, resolutions/
│   │   └── health/     dt=2026-11-06/hour=14/part-….parquet
│   ├── reference/
│   │   ├── markets/    dt=2026-11-06/hour=14/part-….parquet  # D1 (+D2) rows on subscribe/unsubscribe/refresh
│   │   ├── events/     dt=2026-11-06/events.parquet         # D10
│   │   ├── oi/         dt=2026-11-06/oi.parquet             # D11
│   │   └── resolutions/resolutions.parquet                  # D9, overwritten
│   ├── backfill/
│   │   ├── trades_hist/condition_id=…/part-0001.parquet     # D6
│   │   └── prices_hist/token_id=…/bucket=60/part-….parquet  # D8
│   └── derived/                                             # research output, later
└── src/polymm/…
```

Partitioning is `dt=/hour=`; `asset_id` is a column (≈80 tokens × 30 s flushes would otherwise mean thousands of tiny files per hour). Implemented schemas: `src/polymm/records.py`.

### 3.3 Schemas (events layer)

**`book_events`** — one row per level change or per level of a snapshot

| column | type | note |
|---|---|---|
| `ts_recv_ns` | int64 | local, before parse |
| `ts_exch_ms` | int64 | from message |
| `asset_id` | string | partition key |
| `condition_id` | string | |
| `event_type` | string | `delta` · `snapshot_ws` · `snapshot_rest` · `reconnect` |
| `snapshot_id` | int64 | groups rows of one snapshot; null for deltas |
| `side` | string | `BUY` (bid) / `SELL` (ask) |
| `price` | float64 | |
| `size` | float64 | new total at level |
| `hash` | string | |
| `best_bid` | float64 | from delta msg; null in snapshots |
| `best_ask` | float64 | |
| `conn_id` | int32 | which connection produced it |

**`trades`**

| column | type |
|---|---|
| `ts_recv_ns, ts_exch_ms` | int64 |
| `asset_id, condition_id` | string |
| `price, size` | float64 |
| `side` | string (taker side) |
| `fee_rate_bps` | int32 |
| `tx_hash` | string |
| `conn_id` | int32 |

**`tick_changes`**: `ts_recv_ns, ts_exch_ms, asset_id, old_tick, new_tick`.

**`health`**: `ts_ns, conn_id, msgs_total, msgs_book, msgs_delta, msgs_trade, reconnects, gaps, hash_mismatches, queue_depth, write_latency_ms, bytes_written`.

**`markets`** (reference): the D1 fields as columns, plus `rate_per_day` from D2, plus `fetched_at_ns`. One file per day; history of parameter changes falls out for free.

**`trades_hist`** (backfill): D6 fields as-is plus `fetched_at_ns`.

### 3.4 Sizes and retention (measured 2026-11-05, 82 tokens, BTC 15m dominating)

| | measured rate | per day | 30 days |
|---|---|---|---|
| WS messages | ~1,000 msgs/s, ~1,700 delta rows/s | ~90 M msgs | — |
| raw jsonl.zst (level 12, 9.4×) | 630 KB/s uncompressed | ~6 GB | ~180 GB |
| book_events + tob parquet (zstd) | ~55 KB/s | ~5 GB | ~150 GB |
| trades, health, reference | — | < 50 MB | — |

The BTC 15m market alone is ~480 deltas/s per side; it is bot-requoted continuously. The laptop has ~108 GB free, so this is **~10 days of headroom**, not months. Levers, in order: (1) every delta is mirrored exactly on the sibling token in the same frame (verified) — store one side per market and derive the other → halves `book_events` (**done 2026-11-07, see §5 A1**); (2) nightly offline recompress of raw at zstd-19 (`polymm compact`) and drop raw for validated days; (3) VPS with a bigger disk / object storage.

### 3.5 Tooling

| Need | Tool | Why |
|---|---|---|
| Write Parquet | `pyarrow` | Native, schema from dataclass, zstd |
| Raw compression | `zstandard` | Level 19: ~15–25× on repetitive JSON, fast decompress |
| Read / research | `polars` + `duckdb` | Lazy scans over partitions; SQL when it's clearer |
| Config | `pydantic` + yaml | Validated settings |
| Env / deps | `uv` | Fast, lockfile, reproducible |
| WS / HTTP | `websockets`, `httpx` | asyncio-native |
| Service | `launchd` (mac) → `systemd` (VPS) | Restart on crash, start on boot |

---

## 4. Decisions (approved 2026-11-05)

| # | Decision | Choice |
|---|---|---|
| 1 | Market batch | BTC 15m (rolling) + BTC daily strike ladder (today + 2 days) + Fed December 25 bp hike. No politics. See §2.6. |
| 2 | Storage | Parquet + Hive partitions, raw → events → derived, int64 epoch timestamps, DuckDB/polars. As §3. |
| 3 | Where it runs | Laptop first under `launchd`; VPS (Hetzner, EU) after 2–3 clean days. |
| 4 | Raw frames | Keep, zstd level 19, hourly files. |
| 5 | Build mode | Built end to end; checks and audit run together. |
| 6 | Tooling | Python 3.12, `uv`, package `polymm`, deps `websockets httpx pyarrow polars duckdb pydantic pyyaml zstandard`. |

---

## 5. Verified on live data (2026-11-05) and known quirks

- **Delta `size` = new total at the level; 0 = level removed.** Replaying snapshot → deltas → next snapshot matched exactly in 242/242 clean windows.
- **Every delta is mirrored on the sibling token in the same frame** (YES bid p ≡ NO ask 1−p), 317,748/317,748 rows. Storing one side per market is lossless.
- **Frames can be JSON lists** of several messages; the parser handles both.
- **`book` snapshots arrive spontaneously** (~4/s across 82 tokens), not only on subscribe. Plenty of replay anchors even without the REST poller.
- **Subscribe/unsubscribe ops on an open connection work**; `price_change` for a market carries both of its tokens even if only one was subscribed.
- **Server-side `best_bid/best_ask` on deltas disagree with the reconstructed book in ~0.4% of frames**, while the reconstructed book is exact against snapshots. Treat the reconstructed book as truth; the fields are stored for reference.
- **"Slow consumer" disconnects** happen if the WS reader is starved for ~1 s. Fixed by yielding in the consumer every 20 messages and `max_queue=4096` on the websockets client.
- **Volume** is far above the first estimate (see §3.4); storage decisions needed within ~10 days.
- **A1, one token per market in `book_events` (live from 2026-11-07).** Outcome 0 (`outcome_index` in `markets`; Yes / Up) is stored in full. Outcome 1 rows are stored only where they are not redundant:
  - a `price_change` message's outcome-1 deltas are dropped iff they are exactly the mirror (side flipped, price `1 − p`, same size) of its outcome-0 deltas;
  - an outcome-1 snapshot is dropped iff it equals both the token's current book and mirror(outcome 0), i.e. it changes nothing. (Matching the mirror alone is not enough: the server's NO book briefly differs from mirror(YES) at ~0.03% of checks, and a snapshot that resyncs it is a real change.)
  - **Rebuild rule for research:** outcome 1 = replay of its own stored snapshots + per delta message its own stored rows if any, else mirror(outcome-0 rows of that message). Use `book.flip_price` / `book.mirror` (floats: `1 − 0.57 ≠ 0.43` without rounding).
  - Verified on 1 h of raw frames (2026-11-06 15:00, 3.58 M frames): 49.9% fewer rows (deltas −50.0%, ws snapshots −48.9%); books rebuilt from stored rows matched the full books in 6,201,126 / 6,201,126 checks. Health columns `mirror_dropped` / `mirror_kept` watch it live; the audit prints them.
  - Schema rule that came with it: columns are only ever added at the end; readers use `union_by_name` (see `records.py`).
- Still open: Austria geo-restriction (Phase 6); whether `fee_rate_bps` on trades is per-order or per-market.

---

## 6. Feeds for the fair-value research (recording since 2026-11-13 21:07 UTC, D-042)

> Status: **recording** on the VPS, 12 WebSocket connections + 3 REST polls, raw only; parsed
> into tables once a day; uploaded to the bucket every hour. Code: `src/polymm/feeds/`, entry point `polymm-feeds`.

**How the sizes were measured.** Every candidate feed was sampled live for 600 s from 2026-11-13
18:37 UTC (`ops/feed_sample.py`, results `reports/feeds/sample_2026-11-13T1837Z_600s.json`), then
turned into GB/month with `ops/feed_sizes.py`, calibrated on what we really store for Binance spot:
- On 2026-11-12 we stored 16.64 M spot messages as 162 MB raw + 242 MB Parquet = 404 MB/day.
- Activity factor 1.29: that day's average message rate ÷ the sample's rate.
- Storage factor 5.0: stored bytes ÷ zstd-12 bytes of the bare JSON, for raw + Parquet together.

"GB/month" below is raw archive + parsed Parquet on an average day; a volatile month is 2–3× more.
The raw archive alone is roughly 40 % of it.

### 6.1 What is recorded

All feeds are **free**. Only PolyBolt needs a key (CLOB API credentials of a data-only wallet, D-042).

| Feed (`raw/<feed>`) | Venue → streams | Data points | Tables (`feeds/tables/<table>`) | For (node) | msg/s | GB/month |
|---|---|---|---|---|---|---|
| `binance_perp_bbo` | Binance USDⓈ-M perp `bookTicker`, own connection | best bid/ask + sizes on every change | `binance_perp_bbo` | A1, C1: the perp usually leads | ~630 | 75 |
| `binance_perp_book` | perp **`depth@0ms`** since 2026-12-03 (D-077; `depth@100ms` from 2026-11-13 until then) + REST depth snapshot (1000 levels) every 10 min and on reconnect | every level change as soon as the book changes (a message every ~26 ms when busy, adjusted by Binance; ≈ 30 % more level changes than the 100 ms batches, whose A→B→A churn collapsed), with `pu`/`U`/`u` for gap checks and a `stream` label per row | `binance_depth` (`stream` = `depth@0ms`), `binance_depth_snapshot` | C1 deep-book OFI, imbalance; queue and cancel studies | ~38 | 35 ¹ |
| `binance_perp_market` | perp `aggTrade`, `markPrice@1s`, `forceOrder` | trades with aggressor side; mark, index, funding rate, next funding; liquidations (≤ 1/s) | `binance_perp_trades`, `binance_perp_mark`, `binance_perp_liq` | C1 aggressor flow, liquidations; funding as regime | 11 | 2.5 |
| `binance_spot_depth` | spot `depth@100ms` (`data-stream.binance.vision`; the public spot feed has nothing faster) + REST depth 5000 | ″ for spot, in 100 ms batches | `binance_depth` (`stream` = `depth@100ms`), `binance_depth_snapshot` (venue column) | C1, spot vs perp book | 10 | 16 |
| *(main recorder)* | Binance spot `bookTicker` + `trade` | best bid/ask, every trade (bookTicker has no timestamp: its venue time is reconstructed from `binance_spot_depth` update IDs, D-047) | `spot/…` (D-030 layout) | A1 discovery venue | 150 | 12 |
| `coinbase` | Coinbase Exchange `ticker` BTC-USD + USDT-USD, `level2_batch` BTC-USD, `heartbeat` | top of book + last trade on each trade; level changes in 50 ms batches; sequence + last trade id 1/s; USDT/USD rate | `coinbase_ticker`, `coinbase_l2`, `coinbase_heartbeat` | A1 USD venue (no USDT), US-hours discovery; USDT basis | 40 | 41 |
| `okx` | OKX `bbo-tbt`, `trades` BTC-USDT-SWAP; `liquidation-orders` (all swaps); `funding-rate` | best bid/ask every 10 ms on change (`seqId`), trades, liquidations, funding | `okx_bbo`, `okx_trades`, `okx_liq`, `okx_funding` | A1 venue fusion, C1 | 48 | 9.4 |
| `bybit` | Bybit linear `orderbook.50`, `publicTrade`, `allLiquidation`, `tickers` BTCUSDT | 50 levels (snapshot + deltas with `u`), trades, **all** liquidations, OI + funding + mark | `bybit_book`, `bybit_trades`, `bybit_liq`, `bybit_ticker` | A1, C1 liquidations, OI | 60 | 24 |
| `hyperliquid` | Hyperliquid `bbo`, `trades`, `l2Book`, `activeAssetCtx` BTC | best bid/ask, trades, book, OI/funding/premium/oracle px | `hl_bbo`, `hl_trades`, `hl_book`, `hl_ctx` | A1 on-chain perp venue, C1 | 12 | 3.5 |
| `deribit` | Deribit `deribit_volatility_index.btc_usd`, `markprice.options.btc_usd`, `trades.option.BTC.100ms`; REST `get_book_summary_by_currency` every 60 s | DVOL; every option's mark price + IV on change; option trades (IV, direction, size); per-option OI, IV, volume, bid/ask (the GEX inputs) | `deribit_dvol`, `deribit_option_marks`, `deribit_option_trades`, `deribit_option_summary` | A1 σ: implied vol level, term structure, skew; dealer gamma | 5 | 11 |
| `polybolt` | Polymarket PolyBolt `price.crypto` btcusd (Chainlink), `price.crypto.twap` 60 s | Chainlink BTC/USD ~1/s; the 60 s TWAP Polymarket settles on | `poly_reference_price` (`source` chainlink, twap60) | A1 settlement source: gap $b$ and the TWAP | 2 | 0.6 |
| `polybolt_pyth` | PolyBolt `price.crypto` provider pyth | Pyth BTC/USD | `poly_reference_price` (`source` pyth) | A1 second oracle | 1 | 0.3 |
| `rtds` | legacy RTDS `crypto_prices_chainlink` btc/usd; `activity` trades, kept for `btc-updown-15m` events only | Chainlink 1/s (parallel check of PolyBolt); every BTC 15m trade **with `proxyWallet`**, price, size, side, outcome | `poly_reference_price` (`source` rtds_chainlink), `poly_activity` | A2.4 wallets / who is toxic | 1 + ~0.4 kept | 1 |
| *(any feed)* | reconnects, health | `conn_id`, reason, backoff; per-minute messages, queue, rows per feed | `feeds_reconnects`, `feeds_health` | ops | – | < 0.1 |
| `polymm/feeds/macro_calendar.csv` | BLS, BEA, Fed schedules (read 2026-11-13) + rules | CPI, NFP, PCE, GDP, FOMC through 2027; weekly claims; Deribit expiries | `load_calendar()` | A1 scheduled jumps, regime flags | – | – |

¹ On the measured basis, not the calibrated one of the other rows: at 100 ms the perp book stored 0.43 GB raw + 0.42 GB
Parquet a day (2026-11-30 → 12-02 on the VPS: 847 k messages and 115–132 M level rows a day, 3.3–10.9 M rows an hour),
≈ 25 GB/month; at 0 ms 1.32× the level changes (both streams side by side for 90 s on 2026-12-03: 4 248 vs 3 215 a
second, 38.1 vs 9.8 messages/s) at 3.99 compressed bytes per level change against 3.59 (+11 %, the envelopes), so
≈ 1.45× the bytes: ≈ 1.2 GB/day ≈ 35 GB/month (D-077). The 3-day retention on the VPS grows by ≈ 1 GB.

**Cadence regimes of `binance_depth` (D-077).** The table holds two regimes and will hold a third: perp
`depth@100ms` (2026-11-13 → 2026-12-03, parser v1, no `stream` column), perp `depth@0ms` (since the switch, labelled),
spot `depth@100ms` (always, labelled since parser v2), and the planned 100 ms history back-fill (CryptoHFTData,
2025-07 → 2025-11), which takes the same `depth@100ms` label and needs no schema change. The label is read off the
frame's own `stream` field, never off a date; files from parser v1 split their perp rows by event time against
`polymm.feeds.regimes.PERP_DEPTH_SWITCH_NS` (the first `E` of the first `depth@0ms` message). Every row keeps Binance's
`E`, `U`, `u`, `pu`, so the regimes mix as long as a reader never assumes 100 ms between messages or a batch per
message: only the spot time reconstruction (`grid.spot_venue_times`, D-047) assumes a cadence, the spot one,
`SPOT_DEPTH_CADENCE_NS`. Audited 2026-12-03: `grid.py`, `parse.py` (the `pu`/`U` gap chains are spacing-free),
`fv/composite.py` (reads `bybit_book`, not this table); nothing else reads `binance_depth`.

**Measured, not kept** (duplicates or low value now): Binance `depth20@100ms` (inside the full
book), Coinbase `matches` (inside `ticker`), Polymarket RTDS `crypto_prices` btcusdt (Polymarket's
copy of Binance), OKX spot and `books5`, Bybit spot and `orderbook.1`, Deribit `ticker.BTC-PERPETUAL`.
**Deferred:** ETH/SOL perps (test lead–lag on Binance's free daily files first); Binance
`data.binance.vision` futures history for backfill; paid tick history (Tardis.dev).

**Totals.** New feeds ≈ 105 GB/month raw, ≈ 265 GB/month with tables; with the Polymarket layers
≈ 365 GB/month stored, about 12 GB/day, ~4.4 TB/year. First VPS health line: 12 connections,
~55 k messages/minute, queue peak 218, load average 0.4 on 2 vCPU.

### 6.2 How it runs

```
VPS (Hetzner, fsn1)                                   Hetzner Object Storage  polymm-data-7k3q (fsn1)
 polymm.service        Polymarket WS + Binance spot     ┌──────────────────────────────────────────┐
   → raw/ events/ spot/ reference/ backfill/            │ raw/<feed|ws_market>/dt=/hour=/*.jsonl.zst│
 polymm-feeds.service  12 external WS + 3 REST polls    │ events/ spot/ reference/ backfill/        │
   → feeds/raw/<feed>/dt=/hour=/frames-*.jsonl.zst      │ feeds/raw/<feed>/dt=/hour=/               │
   → feeds/tables/feeds_health/                         │ feeds/tables/<table>/dt=/hour=/part-*.parquet│
                                                        │ feeds/tables/grid_100ms|feeds_clean_windows|… │
 polymm-feeds-parse.timer   00:20 UTC, yesterday        │ feeds/checks/dt=/checks.{json,md}         │
   → feeds/tables/<28 tables>/dt=/hour=/part-<feed>.parquet   each partition + .uploaded.json      │
   → feeds/checks/dt=/checks.{json,md}                  └──────────────────────────────────────────┘
 polymm-feeds-upload.timer  hourly at :06                                 ▲            │
   closed hours of every layer → bucket, size-verified,                   │ upload     │ fetch / scan
   manifest per partition; raw/ events/ spot/ feeds/ ──────────────────────┘            ▼
   pruned after 3 days (D-063)                          laptop  data_vps/: the small parsed layers
                                                        only; anything else on demand:
                                                        `polymm-feeds fetch --prefix …`, then
                                                        `polymm-feeds evict --prefix …` (D-063)
                                                        burst   weekly refresh (ops/refresh.sh)
```

- **Raw first.** The recorder only stamps (`ts_recv_ns`) and stores frames; nothing is interpreted
  live. A parser bug costs a re-parse, not data. Same line format as the main recorder. A feed
  that sends no frame for `idle_s` (60 s; RTDS 20 s) is reconnected: RTDS kept sockets open
  but silent for 60–90 min at a time on the first night.
- **S0 tables (D-044)**, built by the daily parse after the hour tables: `feeds/tables/grid_100ms/dt=/hour=/`
  (36 000 rows an hour: every top-of-book source's last update at or before each 100 ms grid point on our
  receive clock, both stamps kept, bid/ask/sizes/microprice; the four reference prices; Coinbase USDT-USD;
  the Polymarket BTC 15m Up top of book of the window containing $t$), `feeds/tables/feeds_clean_windows/dt=/`
  (per source, $[t_0, t_1)$ clean or closed with a reason: reconnect, silence, seq, stale, no_data, short) and
  `feeds/tables/feeds_staleness/dt=/` (per source × hour quantiles of `ts_recv − ts_venue`). Every nowcast test
  runs on the intersection of the clean windows of its sources. `polymm-feeds grid --date D` rebuilds a day,
  `polymm-feeds s0 --days …` writes the S0 report tables and charts (`research/s0_grid.md`).
- **Daily parse** runs hour by hour and streams rows to the Parquet writer every 300 000 rows (peak ~230 MB on
  a 5 M-line hour; the first version held an hour as tuples and was OOM-killed on 11-15), skips hours still
  open, writes
  `parser_version` into every file's metadata and re-parses a day when the version changes
  (`--force` for everything). `checks.md` per day: lines, rows, parse errors, reconnects, sequence
  gaps (Binance `pu`/`U` chains, Bybit `u`, OKX `seqId`, Coinbase heartbeat), staleness
  `ts_recv − ts_venue` p50/p99 per table. Every table has both stamps in ns.
- **Hourly upload**: a partition is closed 5 min after its hour ends and when no `.tmp` file is in
  it; each file is put, `head_object` size-verified and listed in `.uploaded.json` (size, sha256,
  etag); one bucket LIST per partition means a second machine (the laptop's copy) sends nothing
  twice. Partitions of raw/, events/, spot/ and feeds/ older than 3 days are deleted on the VPS once
  fully manifested (D-063: the laptop stopped pulling on 2026-11-23; reference/ and backfill/ stay).
- **Analysis**: `pl.scan_parquet("s3://polymm-data-7k3q/feeds/tables/<table>/dt=2026-11-20/**")`
  or fetch the days to the laptop first; the same paths on both sides. `polymm-feeds fetch` runs 64
  downloads at a time, verifies each body (byte count, MD5 against the ETag for single-part objects)
  and renames it into place atomically (D-072); it skips files already present at the listed size, so
  a killed fetch is simply rerun. The parsed layers are ~2 500 objects of 6-9 KB per table per day,
  so a fetch is bound by object count; the weekly refresh fetches an explicit allowlist of the tables
  its steps read (D-073, `research/refresh_fetch.md`). Jobs beyond the laptop
  (8 GB: anything across days, or on the full book) go to a burst server rented by the hour
  (`ops/burst.sh`, D-043: CCX43 64 GB, €0.38/h, created in ~70 s, deletes itself after 8 h).
- **Deploy**: `ops/deploy.sh polymm [restart|sync]` ships `git archive HEAD` (never the working
  tree); `ops/install_feeds_units.sh` installs the service and timers. Secrets live only in
  `~/.config/polymm/{s3,polybolt}.env` on the VPS and `s3.env` on the laptop (mode 600, copied over ssh, so the laptop can upload its history and fetch tables); the PolyBolt key
  belongs to a throwaway wallet whose private key is in the laptop's Keychain
  (`ops/polybolt_creds.py`).

**Clock and location.** The nowcast is about what *we* can know at time $t$, so every row keeps
our receive stamp next to the venue's own timestamp; the two give each feed's staleness.
Lead–lag measured on our receive clock includes each venue's network path to the recorder:
- Binance, OKX and Bybit run in Tokyo; Hyperliquid's API in Tokyo too.
- Coinbase runs in the US East. Deribit runs in London. Polymarket's services in the US East.

Those numbers are only valid for the machine that will trade, so the recorder belongs where the
engine will run (measure as in D-031). Polymarket geoblocks the VPS (DE) for trading (public data
and PolyBolt still stream); the laptop (AT) is not blocked (memory note, 2026-11-13).

**Capacity on the VPS** (2 vCPU Arm, 4 GB; data and logs on a 100 GB volume
`/mnt/HC_Volume_107394881`, 67 GB free on 2026-11-13, 71 GB free on 2026-12-03 with 7.4 GB feeds raw + 6.0 GB tables):
- CPU and memory are fine: both recorders together ~0.4 load, < 1 GB.
- Disk: everything at 3-day retention ≈ 12 GB feeds + ~11 GB Polymarket layers (D-063). The 100 GB
  volume can now be dropped (volumes can't shrink; the root disk's 33 GB free hold 3 days of
  everything); not done yet.
- The two services share the clock (chrony); a fault in one cannot stop the other.
