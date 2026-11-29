# polymm — does market making on Polymarket have an edge after adverse selection?

Research code and results for a passive quoting strategy on Polymarket's CLOB, measured on 1.16 M maker fills and ~20 days of self-recorded order-book data before any money is risked.
Answer so far: the simple quoting ladder does **not** beat zero on BTC 15-minute markets (lockbox −0.07 ± 0.39 USD per 15-min window); the loss is adverse selection concentrated in ~100 taker wallets that react 0.5–5 s after Binance, and a cross-venue fair-value forecast reduces it by small, consistent amounts.

Recording since 2026-11-06. Python 3.12, ~38 k lines in `src/polymm`, 218 tests. Every decision with its numbers: [docs/DECISIONS.md](docs/DECISIONS.md) (D-001 … D-074). Data design: [docs/DATA_PLAN.md](docs/DATA_PLAN.md). Per-stage reports: `research/*.md`.

---

## 1. Results

All P&L is per filled share in cents unless stated, scored with a 60 s markout against a fair value, with standard errors clustered by 15-minute window (naive SEs were 5–10× too small). "±" is one SE.

| Question | Measurement | Where |
|---|---|---|
| Does the average resting maker earn the spread? | 1,163,711 BTC 15m fills: half-spread captured $h$ = 0.83 ¢, markout at 60 s −0.25 ± 0.26 ¢, i.e. edge ≈ 0 before the 0.26 ¢ rebate | [adverse_selection.md](research/adverse_selection.md) |
| Who takes it? | top 10 / 20 / 50 / 100 taker wallets take 40 / 52 / 78 / 100 % of term ② with 12 / 18 / 28 / 35 % of volume; Spearman persistence across halves 0.67; 50 wallets trade the previous 0.5–5 s Binance move; none sub-second | [takers.md](research/takers.md) |
| Do incumbent makers do better? | 3,360 maker wallets net +0.035 ¢/share + rebate; the stale touch is repriced 253 ms (p25 112, p75 569) after a ≥ 3 bp Binance jump; takers win 25 % of races = 2 % of term ② | [competitors.md](research/competitors.md) |
| Does queue position matter? | adverse selection at 1 s rises 0.59 → 2.41 ¢ from "alone at the touch" to 1k–5k shares ahead; joining the back of the touch is worth −0.29 ± 0.03 ¢ (stale-cancel) / −1.16 ¢ (passive) at 60 s | [queue_fill.md](research/queue_fill.md) |
| Does a quoting strategy clear the bar? | event-driven simulator, 78 settings, walk-forward: best rung ①+②+④ = −0.22 ± 0.14 USD/window on 1,219 test windows; lockbox day −0.07 ± 0.39 on 96 windows; deflated Sharpe 0.00; **Gate B: FAIL** | [simulator.md](research/simulator.md), [strategy_diagnosis.md](research/strategy_diagnosis.md) |
| Where does the loss come from? | 79–87 % of the adverse move happens within 1 s of the fill; "swept through" fills are 80 % of the loss; a fair value known 1 s earlier would be worth +8.0 ± 1.1 USD/window; zero latency alone −2.4 | [strategy_diagnosis.md](research/strategy_diagnosis.md) |
| Which venue leads BTC? | Binance / OKX / Bybit perps co-lead within ±20 ms; Binance spot +25 ms, Coinbase +80 ms, Hyperliquid 230–570 ms; Polymarket mid reaches 50 % of its response 400 ms after a perp move, 80 % at 700–900 ms, plateau 1.75 ¢ per bp | [s1_discovery.md](research/s1_discovery.md) |
| Can the mid be forecast? | ridge on age-banded BTC moves, 8 horizons: RMS cent error at 0.25 s / 1 s 0.509 / 1.430 vs 0.576 / 1.559 for "no move" and 0.523 / 1.465 for a Kalman benchmark, 9 of 9 days, $t$ = 3.6 / 8.5 over the Kalman | [fv_composite.md](research/fv_composite.md), [fv_judge.md](research/fv_judge.md) |
| Is it the market or the venue? | 401 markets / 37 families from public tape: volume-weighted maker markout −0.17 ¢/share; 34 of 84 ranked markets above zero; finer ticks halve what the maker keeps | [screen.md](research/screen.md) |

What this does not show: a profitable strategy. Term ③ (inventory P&L to resolution) is reported but never counted; rewards on BTC 15m are zero; all numbers are on 13–20 days of one venue regime.

---

## 2. Data

No historical order-book data exists for Polymarket, so everything is recorded from WebSocket feeds.

```
 Polymarket CLOB WS ──┐                            ┌─ raw/      jsonl.zst, every frame, ns receive stamp
 Gamma REST (universe)│   VPS (Hetzner, 2 vCPU)    │
 CLOB REST (/book)    ├─► recorder ───────────────►├─ events/   book_events, tob, trades, health  (Parquet, Hive dt=/hour=)
 Binance spot/perp WS │   stamp → write → nothing  │
 OKX, Bybit, Coinbase,│   else on the hot path     ├─ feeds/    one table per venue feed
 Hyperliquid, Deribit,│                            │
 Chainlink, Pyth, RTDS┘   nightly parse + checks   └─ spot/, reference/, backfill/
                                 │
                        hourly upload, size + sha256 verified
                                 ▼
                     Hetzner Object Storage (the only store, ≈ 365 GB/month)
                                 │  fetch → compute → evict
                                 ▼
                     burst server by the hour (CCX43, €0.38/h) · laptop for small layers
```

**Polymarket.** One WS connection per market family (BTC 15m, BTC daily ladder, Fed, …), ~1,000 messages/s, ~480 deltas/s per side on the BTC 15m book. Every frame is written raw first; parsing is a separate nightly step so a parser bug never loses data. Gap detection: REST `/book` hash compared against the rebuilt book every few seconds, a mismatch re-checked after 2 s before it counts. The NO book is the mirror of the YES book (bid at $p$ ≡ ask at $1-p$), verified on 6,201,126 / 6,201,126 levels, so one token per market is recorded (A1 rule).

**External feeds** (since 2026-11-13): 12 connections, ~55 k messages/min: Binance USDT-M perp `bookTicker` + depth, Binance spot, OKX, Bybit (ticker, 20 ms level-50 book, 10 ms level-1), Coinbase, Hyperliquid, Deribit, Chainlink BTC/USD (the settlement oracle) via PolyBolt, Pyth, Polymarket RTDS. Table per feed with message rates and GB/month in [DATA_PLAN.md §6](docs/DATA_PLAN.md).

**Two clocks.** Every row carries `ts_recv` (our receive stamp, ns) and `ts_venue` (the venue's own stamp). Lead–lag between venues is measured on venue clocks, because our transit delays differ per venue (Polymarket p50 11 ms, Binance ~130 ms Tokyo→Falkenstein, OKX ~130 ms) and would otherwise be read as lead. Execution questions use the receive clock, since that is what a strategy sees. Binance spot venue time is reconstructed from depth update IDs. Chainlink reaches us 1.2 s after its stamp.

**Latency budget** (measured, not assumed): VPS→CLOB RTT p50 46–52 ms; the simulator's order path is 75 ms base. Code is µs; feed and network are ms, so nothing was optimised below that.

**Settlement.** BTC 15m contracts settle on a Chainlink 60 s TWAP ending 2–3 s before the window end; rebuilt from the recorded Chainlink stream: 202 / 202 windows match `finalPrice` exactly, median error 0.001 bp.

---

## 3. Replay and data quality

The L2 book is rebuilt event by event from deltas (`replay.py`, `book.py`) and validated against independent witnesses:

| Check | Result |
|---|---|
| Rebuilt book vs REST `/book` snapshot | 4,947 / 4,947 matched (3,946 exact, rest within one update of the stamp) |
| vs WS snapshot frames | all matched; A1 era 938 / 938 |
| NO = mirror of YES | 6,201,126 / 6,201,126 levels |
| Fill labelling (trade → book delta) | 1.001 rows per trade after fixing a 10.9× join inflation |
| Throughput | 185 k rows/s, ~3 µs per event, 1.6 GB peak RSS per day |

"Clean windows" are strict $[t_{\text{start}}, t_{\text{last verified}}]$ intervals (~92 % of recorded time); every analysis runs inside them only.

---

## 4. Methods

### 4.1 P&L decomposition and markouts

For fill $i$ with side $s_i \in \{+1,-1\}$ (maker buys / sells), price $P_i$, fair value $m_i$ at the fill, $m_i^{\tau}$ after $\tau$, final value $V_T$:

```math
\text{P\&L} = \underbrace{\sum_i s_i (m_i - P_i)}_{\text{① spread}} + \underbrace{\sum_i s_i (m_i^{\tau} - m_i)}_{\text{② adverse selection}} + \underbrace{\sum_i s_i (V_T - m_i^{\tau})}_{\text{③ inventory}} + \underbrace{R}_{\text{④ rebates, rewards}} - F
```

Markout $M_i(\tau) = s_i (m_i^{\tau} - P_i) = h_i - a_i(\tau)$ with half-spread captured $h_i = s_i(m_i - P_i)$ and adverse selection $a_i(\tau)$. A strategy is called profitable only on ① + ② + ④; ③ is shown and never counted (it is a directional bet on resolution).

![signature plot](research/adverse_selection/signature.png)

*Signature plot: maker markout against horizon, three families. The fair-value and mid references agree; the BTC 15m curve crosses the rebate line by 2 s. $\tau^*$ is the horizon after which the curve is flat, 1 s for BTC 15m, 60 s for the others.*

Statistics: SEs from clusters of 15-minute windows; day-level paired differences for model comparisons; a leakage check (an in-sample fair value inflated the selection edge from +0.82 to +2.13 ¢); walk-forward only, with one held-out lockbox day opened once.

### 4.2 Shape of the market (BTC 15m)

97–99 % of live seconds at a 1-tick spread; ~10,000 adds and 9,000 cancels per market-minute; 80 % of added size is cancelled within 1 s; 500 shares added per share traded. In minutes 12–14 one side of the book is empty 20 / 38 / 83 % of the time, and the 2-tick jump rate rises from 600/h to 1,900/h. Consequence: on a tick floor the maker competes on queue position and timing, not price. [shape.md](research/shape.md)

### 4.3 Queue position, fill probability, cancel models

Virtual probes (11.5 M) join the back of the queue at each touch state and are tracked through the recorded deltas. Fill probability and toxicity by position $x$:

```math
V(x) = P_{\text{fill}}(x)\,\big(h - \mathbb{E}[a \mid \text{fill}, x]\big) + \text{rewards}
```

Four cancel models bracket the unknown L3: pessimistic (every cancel ahead of us is behind us), proportional, matched pseudo-L3 (cancels matched to trade sizes; reproduces 92–95 % of observed cancels), optimistic. Fill intensity vs depth $\lambda(\delta) = A e^{-k\delta}$ fitted at $A$ = 3.8 fills/min, $k$ = 0.20 per ¢.

![queue value](research/queue_fill/value_by_queue.png)

*Value of joining the touch by its size, matched cancel model. Passive quoting is worth −1.2 ¢ per placement; cancelling when the fair value moves (128 ms reaction) recovers most of it but stays below zero.*

Related figures: [fill_curves](research/queue_fill/fill_curves.png), [toxicity_by_queue](research/queue_fill/toxicity_by_queue.png), [latency](research/queue_fill/latency.png) (value at 0 / 50 / 128 / 300 / 1000 ms reaction: −0.15 / −0.23 / −0.29 / −0.35 / −0.49 ¢).

### 4.4 Event-driven simulator

`src/polymm/sim/`, numba kernel. Events are the recorded book deltas and trades on the receive clock; the strategy makes one decision per event instant.

- **Latency.** Each order and cancel arrives after $L = 75\,\text{ms}\cdot e^{0.126 Z} + \text{burst}$, $Z \sim N(0,1)$, calibrated on measured VPS→CLOB round trips. A post-only order that would cross at arrival is rejected (as the venue does). A cancel in flight does not protect against a fill that lands first.
- **Fills.** Queue position from the probe model of §4.3 under a chosen cancel model (pessimistic for the headline, matched as the second column). Fills are labelled by how they happened: cancel in flight, stale and not pulled, swept through, hit at our level.
- **Fair value.** Event-driven: the microprice in log-odds with a Stoikov adjustment and an anchor, recomputed on every event (a 1 s-grid version was 0.45 USD/window worse: ~70 % of "takers 1 s ahead" was the strategy's own lateness).
- **Strategy ladder.** Rung 0 symmetric 2 s timer → 1 event-driven with stale cancel → 2 + inventory skew → 3 + jump guard → 4 selective by the $\hat V$ table.
- **Selection discipline.** 78 settings; the best setting per day is chosen on prior days only (walk-forward); the lockbox day is scored once; deflated Sharpe ratio for the number of trials; a plateau test on neighbouring settings; Gate B = lockbox ① + ② + ④ > 0 at 2 SE.
- **Checks.** Probes reproduced 100 %; attribution identity error $1.8 \times 10^{-15}$; latency sweep monotone after the event-driven fix (0 ms +1.20 … 1 s −1.84 USD/window).

![latency sweep](research/simulator/latency.png)

*P&L per window against order-path latency. Rungs 1–2 are worse at 0 ms than at 75 ms: with zero latency the post-only rejection stops filtering orders that chase a moving touch.*

**Diagnosis** ([strategy_diagnosis.md](research/strategy_diagnosis.md), 355 windows): counterfactual oracles isolate what each capability is worth. Fair value 1 s earlier +8.00 ± 1.08 (rung 1) / +2.24 ± 0.65 (rung 3) USD/window; zero latency −2.40; first in queue −0.68; colocated −1.26; instant cancels +0.81. Minutes 13–14 carry 48 % of the loss.

![mechanism](research/strategy_diagnosis/mechanism.png)

### 4.5 Counterparties

**Takers** ([takers.md](research/takers.md)): every print's taker wallet from the Data API joined to the fill table and to Binance trades on Binance's clock. Per fill the taker markout and the signed BTC move before the fill on a 50 ms … 60 s grid; per wallet size-weighted money, timing curves, Poisson-bootstrap intervals, k-means as a label-free second look. Logistic trigger model for the "follower" class: AUC 0.747; likelihood ratio > 3 at a 2 bp move in the previous second against a thin touch. A plain cancel rule, "BTC moved ≥ 1 bp against the quote in the last 2 s", avoids 30 % of term ② for 17 % of volume and is the benchmark any fair-value model has to beat.

![concentration](research/takers/concentration.png)

**Makers** ([competitors.md](research/competitors.md)): the resting side of each print; quoting profile per wallet (touch / behind / improving, spread state, minute); the jump race on 16,974 Binance 1 s moves ≥ 3 bp. Winners and losers among two-sided makers quote the same spread (0.97 vs 1.02 ¢) and differ in adverse selection (0.37 vs 2.12 ¢). 3+-tick books +1.23 ¢, 1-tick books −0.05 ¢.

![race](research/competitors/race_ecdf.png)

### 4.6 Cross-venue price discovery

On a 100 ms venue-time grid ([s0_grid.md](research/s0_grid.md), 864 k rows/day, venues clean 98.6 %):

- **Lead–lag:** Hayashi–Yoshida cross-correlation of asynchronous increments, peak lag per pair per hour.
- **Information share:** VECM with 10 lags on log mids; Hasbrouck bounds over all 720 orderings of the Cholesky factor; Gonzalo–Granger component shares. Averages at 100 ms: Bybit 0.32, OKX 0.26, Binance perp 0.25, spot 0.10, Coinbase 0.06.
- **Response curves:** event study of the Polymarket mid after a perp move ≥ 1 / 2 / 5 bp, SE across hours, first 30 s and last 60 s of each contract excluded.

![information shares](research/s1/information_shares.png)
![response](research/s1/pm_response.png)

*Left: the book reaches $t_{50}$ = 400 ms, $t_{80}$ = 700–900 ms after a perp move; plateau 1.45 → 1.75 ¢ per bp across 7 days (71,163 events). Middle: probability the mid has moved, excess over a random moment. Right: the perp does not move after a Polymarket mid move.*

The same event study on an equal-weight perp composite (Binance + OKX + Bybit, [fv_response_composite.md](research/fv_response_composite.md)): $t_{50}$ 281 ms on the receive clock, 90 % of the response at 1 s, plateau 1.98 ¢/bp with 18 % fewer spurious events than a single venue. 100 ms after seeing a jump, 1.6 ¢/bp is still to come.

### 4.7 Settlement price and effective time to expiry

The contract pays on a 60 s TWAP, so the variance of the settlement seen $m$ seconds before the end is not $\sigma^2 m$. With $n_f = \min(m, 60)$ seconds of the averaging window still ahead:

```math
\tau_{\text{eff}}(m) = \frac{n_f (n_f+1)(2n_f+1)}{6 \cdot 3600} + \max(m - 63, 0)
```

![tau_eff](research/s2/tau_eff.png)

*The point-price law overstates the remaining variance 3× at 60 s and 100× at 10 s; the TWAP law holds (variance ratio ≈ 1 outside the last 5 s). The digital-option delta at the money is 21 ¢ per bp at 30 s under the TWAP law vs 5.7 under the point law.* [s2_settlement.md](research/s2_settlement.md)

Chainlink's own series is the venue composite lagged 0.57 s with pass-through 0.93; the next Chainlink second is forecast from the venues with out-of-sample $R^2$ 0.45.

### 4.8 Settlement currency and basis

USDT venues trade 6–11 bp below USD venues; the USDT/USD rate moves with β of 1–2 % of BTC's return; the perp premium is −4.8 to −5.1 bp and is not funding. Converting venues to the strike's currency cuts the settlement rebuild error from 7.8 bp to 1.02 bp worst case. [s3_currency.md](research/s3_currency.md), figures [currency_gaps](research/s3/currency_gaps.png), [currency_horizons](research/s3/currency_horizons.png).

### 4.9 Fair-value forecast harness

`src/polymm/fv/` (`polymm-fv build | judge`). Target: the YES mid in log-odds $x_t$ on a 100 ms receive grid,

```math
\hat x_t(h) - x_t = \sum_j \beta_j(h)\, z_{j,t}, \qquad h \in \{0.1, 0.25, 0.5, 1, 2, 5, 30, 60\}\ \text{s},
```

one ridge fit per horizon from **per-day sufficient statistics** ($Z^\top W Z$, $Z^\top W y$ per day), so leave-one-day-out is a subtraction and every fold is exact. Loss weighted by $1/\sigma_h^2$ (a Huber variant is carried as a side model; it down-weighted the jump rows that identify the response, D-062).

Features: the BTC move in age bands (0–0.2, 0.2–0.5, 0.5–1, 1–2, 2–5 s) scaled by the digital-option slope
```math
s_t = \frac{\varphi(d)}{\sigma \sqrt{\tau_{\text{eff}}}\; p(1-p)}, \qquad d = \frac{\ln(B_t / K)}{\sigma \sqrt{\tau_{\text{eff}}}},
```
the book's own moves in two bands, and a concave size term $b_0 = m_0 \min(|m_0|, 0.3)$ (pass-through is 0.40 at 1 bp and 0.12 at 25 bp; one slope fitted their average).

Benchmarks frozen before any feature work: no move; theo with the S1 pass-through; a Kalman filter on the BTC gap ($\kappa$ = 0.25 per 100 ms, pass-through 0.6). Judge: RMS cent error of the predicted change (MAE shown but not decisive: 64 % of 1 s targets are exactly zero on a tick floor, so the median is "no move"); jump rows (|1 s move| ≥ 1 bp) and the last minute scored separately; paired day differences, tiers "clearly" if ≥ 10 of 13 days and $t$ ≥ 3.6; a future-leak probe refit on the next second's own move.

![impulse responses](research/fv/perp_bands_bend_curves.png)

*Fitted $\beta_j(h)$ per feature (9 folds, band = fold SD) against a free per-horizon fit. Fresh moves (m0) pass through 0.45 at 0.25 s, 0.89 at 1 s, plateau ≈ 1.1–1.3; older bands carry less; own-move bands mean-revert (negative); the size term is negative on every fold.*

BTC source: an equal-weight composite of three perps' 100 ms log-increments (stale venues dropped, never a zero increment); precision weights from a three-cornered-hat noise estimate lost by a hair and move day to day. RMS cent error vs the single perp −1.76 % at 0.25 s, −1.63 % at 1 s, 9 of 9 days; the three venues' noise shares are 0.2–0.5 each, which is why averaging helps.

What the forecast is worth in the simulator (D-064): replacing rung 3's fair value by the bare forecast did not improve P&L; the Stoikov imbalance adjustment is worth ≈ 0.84 USD/window on fill-conditional P&L even though it forecasts the mid worse. Unconditional cent error and fill-conditional markout are different objectives; only the second is P&L.

### 4.10 Market selection, rewards and fees

Taker fee $c\,f\,p(1-p)$ per share, maker rebate $r f p(1-p)$ (0.26 ¢ at $p$ = 0.5 on BTC 15m). Liquidity rewards score $S = ((v - s)/v)^2 \cdot \text{size}$ at distance $s$ from the mid; 113 k USD/day across 11,360 markets, none on BTC 15m. A public-tape screen of 401 markets (one book snapshot, 24 h of trades with wallets) scores each market as $(M^* + \text{rebate}) \cdot \text{fills} + \text{reward share}$ per 1,000 USD quoted, ranked by the lower bootstrap bound over hour blocks. Spread vs 5-min jump rate Spearman 0.51 (makers price jumps); half-spread vs top-10 taker share −0.01 (nobody prices counterparty concentration, which is where the money goes). [screen.md](research/screen.md), [rewards.md](research/rewards.md).

---

## 5. Limitations

- One venue regime, 13–20 days; no sample contains a large BTC move.
- Pseudo-L3: Polymarket publishes no order IDs, so queue position is bracketed by four cancel models, not observed.
- The simulator does not model our own market impact or the reaction of other makers to our quotes.
- Fills are attributed with a mid or fair-value reference; both are shown where they differ.
- Rebates are computed from the fee formula, rewards from Gamma snapshots; neither is observed on our own account.
- Clocks across venues are aligned by stamps, not by a measured offset; ms-level lead–lag within ±20 ms is not resolved.
- Term ③ and capital locked until resolution are reported, not priced.

---

## 6. Repository

```
src/polymm/
  recorder.py sources.py poller.py universe.py sinks.py   Polymarket WS/REST recorder, gap confirmation, Parquet/raw sinks
  feeds/            12 external venue feeds: spec, parsers, nightly parse + checks, 100 ms grid, bucket upload/fetch/evict
  replay.py book.py quality.py                            L2 rebuild, REST/WS validation, clean windows
  shape.py vol.py                                         book statistics, volatility estimators
  fair/             event-driven fair value v1 (microprice, log-odds, Stoikov adjustment)
  fv/               forecast harness: data, basis, composite, stats, fit, kalman, metrics, judge, report, stream
  markouts/         fill table, signature plots, clustered SEs, Gate A
  takers/ participants/ competitors/                      wallet-level forensics, jump race, trigger model
  queue/            virtual probes, fill curves, cancel models, V(x)
  rewards/ screen/  rewards economics, venue screen
  sim/              numba event-driven simulator, strategy ladder, oracles, walk-forward, Gate B
  cards.py dashboard.py dashboard_log.py                  result cards and the review dashboard
tests/              218 tests (pytest)
research/           reports (*.md), figures and tables per stage
learning/           lesson cards with runnable checks on project data
docs/               DECISIONS.md (append-only), DATA_PLAN.md, DASHBOARD.md
ops/                systemd units, burst server, weekly refresh
```

Stack: Python 3.12, uv, websockets, httpx, pyarrow, zstandard, polars, duckdb, numpy, numba, pydantic, boto3, pytest; systemd on the VPS.

```bash
uv sync
uv run polymm record                       # Polymarket recorder
uv run polymm-feeds record                 # external venue feeds
uv run polymm replay --date 2026-11-20 --validate-only
uv run polymm quality|fair|markouts|queue|rewards|sim|diagnose --date 2026-11-20
uv run polymm-fv build --date 2026-11-20 && uv run polymm-fv judge
uv run pytest
```

Data is not in the repository (≈ 6 GB/day raw). The recorder reproduces it from the public feeds; read-only API access needs no key.
