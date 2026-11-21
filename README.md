# polymm

**Market-making research on Polymarket: does quoting both sides of a prediction market make money after adverse selection, and how would we know before risking any?**

Polymarket is a central limit order book for binary outcomes. Each contract pays \$1 if an event happens and \$0 if not, so its price is a probability. A market maker rests a bid and an ask, earns the spread when flow is balanced, and loses whenever the person on the other side knows more. This repository is the research stack that measures that trade-off from raw data: it records every order-book update, rebuilds the book offline, builds a fair value, measures how toxic each fill is, models queue position, and replays a quoting strategy inside the recorded market as if it had been live.

The main test bed is Polymarket's 15-minute "BTC up or down" contracts. They settle on a Chainlink BTC price, so their fair value can be tied to the BTC market on other venues, and a new one opens every 15 minutes, so there are ~96 independent samples a day.

Results change daily and live in [`docs/DECISIONS.md`](docs/DECISIONS.md) (append-only, one entry per decision with what was measured and rejected) and the `research/` reports. This README describes the idea, the methods and the system.

---

## The question, in one equation

Every fill $i$ has a side $s_i$ ($+1$ bought, $-1$ sold), a price $P_i$, the fair value $m_i$ at the fill, the fair value $m_i^{\tau}$ a horizon $\tau$ later, and the settlement value $V_T \in \lbrace 0, 1 \rbrace$. The P&L splits exactly into four parts:

```math
\text{P\&L}
= \underbrace{\sum_i s_i\,(m_i - P_i)}_{\text{spread captured}}
+ \underbrace{\sum_i s_i\,(m_i^{\tau} - m_i)}_{\text{adverse selection}}
+ \underbrace{\sum_i s_i\,(V_T - m_i^{\tau})}_{\text{inventory}}
+ \underbrace{R}_{\text{rebates, rewards}}
- F
```

- **Spread** is what we charge for immediacy.
- **Adverse selection** is how far the price moves against us right after a fill. It is where informed takers take their money, and where most of the difference between good and bad market makers sits.
- **Inventory** is the bet left over until settlement. It is shown but never counted as edge: a strategy is called profitable only on spread + adverse selection + rebates, under the most pessimistic fill model.
- **Rebates and rewards** are Polymarket's maker rebates (funded by taker fees) and liquidity rewards.

Everything in the pipeline exists to estimate one of these terms honestly.

---

## Architecture

```text
 ┌─────────────────────────── VPS, 24/7 ────────────────────────────┐
 │                                                                  │
 │  polymm record                      polymm-feeds record          │
 │  ├─ Polymarket CLOB WebSocket       ├─ Binance spot + perp       │
 │  │  one connection per family       ├─ Coinbase, OKX, Bybit      │
 │  ├─ REST book snapshots (anchors)   ├─ Hyperliquid, Deribit      │
 │  ├─ universe watcher                └─ Chainlink, Pyth (oracles) │
 │  └─ Binance spot                                                 │
 │            │                                   │                 │
 │            ▼                                   ▼                 │
 │   raw frames (jsonl.zst) + Parquet     raw frames → daily parse  │
 │                                        → 28 typed tables + checks│
 └────────────────────────────┬─────────────────────────────────────┘
                              │ hourly upload, size + sha256 verified
                              ▼
                ┌───────────────────────────┐
                │  object storage (bucket)  │  the permanent store
                └─────────────┬─────────────┘
              ┌───────────────┴────────────────┐
              ▼                                ▼
   laptop: slices, nightly pull       burst server, rented by the hour
   interactive research               full-book and multi-day jobs
              │                                │
              └───────────────┬────────────────┘
                              ▼
   replay → quality → fair value → markouts → queue → rewards → simulator
```

### 1. Recording: the only copy of the past

Polymarket has no historical order-book API. If an update was not recorded, it is gone. The recorder is built around that fact.

- **Raw first.** Every WebSocket frame is written as it arrived, stamped with our receive time in nanoseconds, before any parsing. A parser bug then costs a re-parse, not data. Typed Parquet tables are derived from the raw layer.
- **One connection per market family.** Polymarket's server drops slow consumers per connection ("send buffer full"). Splitting markets across connections keeps a drop inside one family, and reconnect markers are scoped to the markets of the dropped connection, so other books stay valid.
- **Gap detection without sequence numbers.** Polymarket's feed carries no sequence numbers, so a missed message is invisible in the stream. A REST poller fetches each book every 60 s and compares its hash with the book we rebuilt. A mismatch is re-checked 2 s later before it is declared a gap and the book is reset from the snapshot.
- **Watchdogs.** An idle-socket watchdog reconnects silent connections, and a health line reports message rates, queue depth and the worst event-loop freeze every 10 s.
- **Universe watcher.** New 15-minute contracts appear all day. The watcher polls Gamma for markets matching the configured rules and subscribes to them as they open.

### 2. External feeds: the information the book reacts to

A BTC contract's fair value is driven by BTC, which trades first on other venues. A second process records them on the same receive clock: Binance spot and perpetual (best bid/ask on its own connection, full depth, trades, funding, liquidations), Coinbase, OKX, Bybit, Hyperliquid, Deribit options (implied vols, the inputs for gamma exposure), and the Chainlink and Pyth oracle streams that the contracts settle on.

Each venue is a small spec (URL, subscribe message, parser) on one shared WebSocket loop. Venues that publish sequence numbers have their chains checked (Binance `pu`/`U`, Bybit `u`, OKX `seqId`). A daily job parses the previous day's raw frames hour by hour into 28 typed tables, each with both `ts_recv` and the venue's own `ts_venue`, and writes a checks report: rows, parse errors, reconnects, sequence gaps and staleness per table.

### 3. Two clocks

Every event carries two timestamps, and they answer different questions.

| Clock | Question it answers | Used for |
|---|---|---|
| **Receive time** (ours) | What could we have known at time $t$? | Replay, backtests, the simulator. Our feed delay is already inside it, so the simulator adds only the order path. |
| **Venue time** (theirs) | Who moved first? | Lead–lag and price-discovery studies, free of our network jitter. |

Mixing them is the classic backtest bug: a signal measured on venue time looks faster than anything you could trade on.

### 4. Storage and data flow

- **Bucket as the one store.** Every closed hour of every layer is uploaded to object storage, verified by size after each put, and logged with its checksum so a file is never sent twice. The VPS keeps only a rolling buffer of a few days.
- **Partitioned Parquet.** `layer/<table>/dt=YYYY-MM-DD/hour=HH/part-*.parquet`, so a query reads one day or one hour without scanning the rest. The parser version is stored in the file metadata, and a day is re-parsed when the parser changes.
- **Pulls that cannot leave broken files.** The nightly pull writes to a partial directory and renames only complete files. Before research runs, every Parquet file is checked for its magic bytes at both ends.

### 5. Compute

Interactive work runs on the laptop on slices: one day, one feed, a few columns. Anything across many days or on the full book runs on a cloud server created on demand by `ops/burst.sh` (16 vCPU, 64 GB): it ships `git archive HEAD`, fetches data from the bucket in the same region, runs the job, pulls the results back and deletes itself. Every server carries a self-destruct timer so a forgotten one cannot run up a bill.

### 6. Latency budget

$L_{\text{total}} = L_{\text{feed}} + L_{\text{compute}} + L_{\text{network}} + L_{\text{venue}}$. Each leg is measured from timestamps rather than assumed (`ops/feed_lag.py`). On this venue the feed and the network legs are milliseconds and the code is microseconds, so the research stays in Python. A Rust engine comes later, and only if the research finds an edge.

---

## Techniques

### Book replay and data quality

The L2 book is rebuilt event by event from the recorded deltas and checked against every REST snapshot. The quality stage marks **clean windows**: stretches where the book is known to be correct (no unconfirmed gap, no reconnect, the snapshot hashes agree). Every later stage uses only clean windows.

### Fair value

Every estimate is in log-odds, $x = \ln\frac{p}{1-p}$, so a 1 ¢ move near 2 ¢ weighs as much as a large move near 50 ¢, and estimates from different sources can be added.

**Book estimate.** The mid, corrected by how the price moved on average after the same spread and the same imbalance in the past (imbalance = bid size / (bid size + ask size) at the touch):

```math
x^{\text{book}}_t = \mathrm{logit}(\text{mid}_t) + \text{adj}\left[\text{spread}_t,\ \text{imbalance}_t\right]
```

**Option estimate.** The contract pays if the BTC settlement price $A$ ends above the strike $K$, which is a digital option:

```math
x^{\text{btc}}_t = \mathrm{logit}\,\Phi\!\left(\frac{\ln\left(\mathbb{E}_t[A]/K\right)}{\sigma_t\sqrt{\tau_{\text{eff}}}}\right)
```

```math
\tau_{\text{eff}} =
\begin{cases}
\tau - 40\ \text{s}, & \tau > 60\ \text{s} \\
\tau^{3} / (3 \cdot 60^{2}), & \tau \le 60\ \text{s}
\end{cases}
```

$\Phi$ is the standard normal CDF and $\tau$ the time to expiry. The settlement price $A$ is a 60 s average of the Chainlink BTC price, so $\mathbb{E}_t[A]$ fills in the part of the average already observed, and $\tau_{\text{eff}}$ is the time-equivalent of the uncertainty left: averaging over the last minute removes part of it. $\sigma_t$ is an exponentially weighted BTC volatility with the time-of-day pattern removed.

**Blend.** The book, pulled part of the way toward the option model, recomputed on every book update and every BTC tick:

```math
x_t = x^{\text{book}}_t + w\left(x^{\text{btc}}_t + o_t - x^{\text{book}}_t\right)
```

$w$ is fitted on past days only, and $o_t$ is a slow average of the gap between the two estimates, so the option model's level error is removed and only its moves count.

**Forecast harness (in progress).** The next version treats fair value as a forecast of where the book mid will be at several horizons $h$ from 0.1 s to 60 s, with one linear model whose weight on each feature changes smoothly with $h$. A shared harness (`polymm-fv`) builds the event table, fits candidates leave-one-day-out and judges them against a Kalman-filter benchmark, so each new feature is accepted or rejected by the same rule.

### Markouts and adverse selection

After each fill, watch where the fair value goes:

```math
M_i(\tau) = s_i\left(m_{t_i+\tau} - P_i\right)
```

Plotted against $\tau$ from 0.1 s to resolution, this is the **signature plot**: the spread earned at $\tau = 0$ and how fast it decays as informed flow shows its hand. Every public trade is treated as a fill for the resting maker it hit, so markouts are measured on the whole market, not only on our own trades. The reference $m$ is read just before the trade, because the book has often already moved by the time we receive the trade.

Wallet-level studies attribute the toxic flow: which takers move the price after they trade, how far ahead of our fair value they are, and how the incumbent makers' cancel speed compares.

### Queue position

With a 1 ¢ tick, most makers quote the same price, so the place in line decides who gets filled. The back of the queue fills only when a large trade sweeps the whole level, which is when the price is about to move. A virtual order joins the back of its level in the replayed book; the shares ahead shrink as trades and cancels arrive, with four assumptions about where cancels sit in the line. Each queue position $x$ gets a value:

```math
V(x) = P(\text{fill} \mid x)\left(h - \mathbb{E}\left[a \mid \text{fill}, x\right]\right)
```

where $h$ is the half-spread earned and $a$ the adverse move after the fill. Beyond some $x$ the value turns negative and the order is not worth keeping.

### Rewards and fees

Taker fees of the form $c \cdot p(1-p)$ per share fund maker rebates; liquidity rewards score resting orders near the mid. The rewards stage applies the published rules to the recorded book, brackets our share of each pool, prices the cost of resting at those distances, and screens every paying market.

### Event-driven simulator

The strategy runs inside the recorded book as if it had been live:

- **Event-driven.** Fair value and quotes move on every book event and every BTC tick. Events sharing a timestamp are applied together before the strategy decides once, so it never acts on a half-updated book.
- **Execution.** Each order takes a randomly drawn order-path latency, longer in bursts. Post-only orders that would cross are rejected, cancels can arrive too late and still fill, and fees and rebates follow the venue's formula.
- **Fills.** Queue position is tracked per update, and results are reported under the most pessimistic of four fill models.
- **Attribution.** Every run is broken into the four P&L terms above, so a change is judged by which term it moved.

### Validation discipline

- **Walk-forward only.** Every parameter is chosen on days strictly before the day it is tested on.
- **Lockbox.** The most recent day is held back and opened once.
- **Multiple testing.** The Sharpe ratio is deflated for the number of settings tried.
- **Paired comparisons.** Two strategy variants run on the same windows, and the gain is reported as a paired difference with its interval.
- **Decision log.** Each choice is recorded with what was measured and what was rejected, so a result can be traced to the exact rule that produced it.

---

## Repository

```text
src/polymm/
  recorder.py, sources.py, poller.py,   Polymarket recording: WebSocket, REST anchors,
  universe.py, sinks.py, spot.py        market discovery, raw and Parquet sinks
  feeds/                                external venues: specs, recorder, daily parse, upload
  replay.py, book.py, quality.py        L2 book rebuild, REST validation, clean windows
  shape.py, vol.py                      stylised facts, volatility
  fair/                                 fair value v1: inputs, blend, walk-forward
  fv/                                   fair-value forecast harness (build, fit, judge)
  markouts/                             fills, markouts, signature plots
  takers/, participants/, competitors/  wallet-level flow and maker studies
  queue/                                virtual orders, fill probability, toxicity by position
  rewards/                              liquidity rewards and fees
  screen/                               market screen across families
  sim/                                  event-driven simulator, attribution, diagnosis
tests/                                  pytest suite
research/                               one report per stage, with plots
learning/                               lesson cards with runnable quick tests
docs/DECISIONS.md                       decision log
docs/DATA_PLAN.md                       datasets, schemas, verified API quirks
ops/                                    deploy, systemd units, upload, nightly pull, burst compute
```

**Stack:** Python 3.12, asyncio + websockets for capture, PyArrow and zstd for storage, polars and DuckDB for columnar analysis, NumPy and Numba for the replay and simulator loops, uv for environments, systemd on the server.

## Running it

```bash
uv sync
```

```bash
uv run polymm record          # Polymarket recorder
```

```bash
uv run polymm-feeds record    # external venues
```

```bash
uv run polymm replay --date 2026-11-10 --validate-only    # rebuild books, check against REST
```

The research stages follow the pipeline order, each with `--help`: `polymm quality`, `fair`, `markouts`, `queue`, `rewards`, `sim`, `diagnose`, and `polymm-fv build | judge` for the forecast harness. `uv run pytest` runs the tests.
