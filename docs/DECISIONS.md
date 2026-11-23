# Decisions log

The single record of *what we decided and why*. Plans and daily status live in Notion
(see CLAUDE.md §0); data lives in `data/` and on the VPS. Nothing here is duplicated there.

**Rules**
- **Append-only.** New entries go at the bottom with the next number. Never rewrite an old entry.
- **Changing a decision** = a new entry that says `Supersedes D-xxx`; the old entry's status line
  is the only thing you may edit (`superseded by D-yyy`).
- **One decision per entry**, short. Link the commit / doc section that implements it.
- Any chat (Claude session) that makes a decision adds it here in the same commit as the code.
- On a separate worktree/branch, read the main copy: `/Users/macbook/Desktop/POLY MM/docs/DECISIONS.md`.

Template:

```
### D-NNN · YYYY-MM-DD · Title
- **Decision:** …
- **Why:** …
- **Rejected:** … (only if alternatives were actually considered)
- **Ref:** commit / file § / Notion page
- **Status:** active | superseded by D-NNN
```

---

### D-001 · 2026-11-05 · First market batch
- **Decision:** BTC 15m up/down (rolling) + BTC daily strike ladder (today + 2 days) + Fed December 2026 decision event. No politics.
- **Why:** BTC 15m gives many windows quickly (~96/day) for markout statistics; the ladder adds strike structure; Fed adds a rewarded, neg-risk, large-ticket market.
- **Rejected:** 4-category mix (politics/macro, sports, short crypto, rewarded).
- **Ref:** DATA_PLAN §2.6, §4 #1; `config.yaml` families
- **Status:** active

### D-002 · 2026-11-05 · Storage format
- **Decision:** Parquet + Hive partitions, layers raw → events → derived, int64 epoch timestamps, queried with DuckDB/polars.
- **Ref:** DATA_PLAN §3, §4 #2
- **Status:** active

### D-003 · 2026-11-05 · Where the recorder runs
- **Decision:** Laptop first under `launchd`, then a Hetzner EU VPS after 2–3 clean days.
- **Ref:** DATA_PLAN §4 #3
- **Status:** superseded by D-012 (VPS cut-over done)

### D-004 · 2026-11-05 · Keep raw WebSocket frames
- **Decision:** Store every raw frame verbatim (zstd, hourly files) before parsing.
- **Why:** Parser bugs or schema misunderstandings become a re-run, not lost data.
- **Ref:** DATA_PLAN §2.4 #4, §4 #4
- **Status:** active (compression level changed by D-009)

### D-005 · 2026-11-05 · Build mode
- **Decision:** Claude builds the code end to end, with `# Why:` comments and an explanation of key decisions; checks and audit run together with each step; Yehor runs and reviews, does not edit code.
- **Rejected:** Yehor writes plan + skeleton, Claude reviews (the original CLAUDE.md style).
- **Ref:** DATA_PLAN §4 #5; reconfirmed by Yehor in chat 2026-11-07
- **Status:** active

### D-006 · 2026-11-05 · Tooling
- **Decision:** Python 3.12, `uv`, package `polymm`; deps websockets, httpx, pyarrow, polars, duckdb, pydantic, pyyaml, zstandard. Rust only after an edge is proven.
- **Ref:** DATA_PLAN §4 #6; `pyproject.toml`
- **Status:** active

### D-007 · 2026-11-05 · Record our own books; third-party data only as validator
- **Decision:** The order book comes from our recorder. Tardis' free day (2026-12-01) is used only to validate the recorder.
- **Why:** The official API has no historical book snapshots; paid vendors don't remove the need for our own receive timestamps.
- **Ref:** DATA_PLAN §1.4
- **Status:** active

### D-008 · 2026-11-05 · Gap detection by hash comparison; reconstructed book is truth
- **Decision:** No sequence numbers exist, so every 60 s the REST `/books` hash is compared with the last WS hash per token. The locally reconstructed book is treated as truth; server `best_bid/best_ask` fields are stored for reference only.
- **Why:** Polymarket's hash algorithm is undocumented, so comparing their two hashes needs nothing; server best fields disagree with the (exact) reconstructed book in ~0.4% of frames.
- **Ref:** DATA_PLAN §2.4 #6, §5
- **Status:** active (refined by D-011)

### D-009 · 2026-11-05 · Raw compression zstd level 12 live
- **Decision:** zstd level 12 when recording; optional nightly recompress later.
- **Why:** Measured 9.4× at ~50 MB/s at level 12 vs 11.8× at ~2 MB/s at level 19: too slow for live.
- **Ref:** `config.yaml` `raw_zstd_level`
- **Status:** active (partly supersedes D-004's level 19)

### D-010 · 2026-11-06 · No large CPU step on the event loop
- **Decision:** Row → Arrow conversion runs in 15k-row slices with awaits between them; compression and file I/O run in a worker thread.
- **Why:** Converting 100k+ rows in one call froze the loop for 0.4–12 s and caused "slow consumer" disconnects.
- **Ref:** commit fb87f4d
- **Status:** active

### D-011 · 2026-11-07 · Confirm a gap before resetting a book
- **Decision:** A REST/WS hash mismatch is re-checked after 2 s against a fresh REST read before the book is reset; races are counted separately from gaps. `custom_feature_enabled` is sent on every subscribe op.
- **Why:** Most mismatches were queue/wire races, not real gaps. Without the flag, the server turns off `best_bid_ask` for the connection at every 15m roll.
- **Ref:** commit e1fcc4b
- **Status:** active

### D-012 · 2026-11-07 · Recorder on Hetzner VPS
- **Decision:** Recorder runs 24/7 on a Hetzner CAX11 (Arm, Falkenstein, 100 GB volume, ~€14.65/mo) since 09:35 UTC; laptop overlaps for one day, then is switched off.
- **Supersedes:** D-003
- **Ref:** commits e1fcc4b, 3719c6c; `ops/`; Notion project page (ops row)
- **Status:** active

### D-013 · 2026-11-07 · Store one token per market (A1)
- **Decision:** Outcome 0 (Yes/Up) stored in full; outcome-1 rows stored only where they are not an exact mirror of outcome 0. Research rebuilds outcome 1 by the rule in DATA_PLAN §5.
- **Why:** −49.9% `book_events` rows; rebuilt books matched full books in 6,201,126 / 6,201,126 checks.
- **Rejected:** storing both tokens in full.
- **Ref:** commit 52074de; DATA_PLAN §5
- **Status:** active

### D-014 · 2026-11-07 · Schema evolution rule
- **Decision:** Columns are only ever added at the end of a table; readers use `union_by_name`.
- **Why:** Old and new Parquet files stay readable together without migrations.
- **Ref:** commit 52074de; `records.py`
- **Status:** active

### D-015 · 2026-11-07 · Binance BTC/USDT spot feed
- **Decision:** Record Binance BTC/USDT bookTicker + trades with our own receive timestamps (own queue and raw sink); backfill daily history from data.binance.vision with checksum verification.
- **Why:** The BTC fair-value model needs spot, and lead–lag analysis needs our receive timestamps, which can't be recovered later.
- **Ref:** commit 4179aa9; Notion Global plan "Gap to close now"
- **Status:** active

### D-016 · 2026-11-07 · Nightly pull and verified prune
- **Decision:** Every night at 00:00 Vienna, rsync data from the VPS to the laptop; delete server day partitions older than 7 days only when the local copy matches file-for-file and size-for-size; never prune today/yesterday. Dead-man warning if yesterday has no `book_events`.
- **Ref:** commit 0fab07c; `ops/nightly_pull.sh`
- **Status:** active

### D-017 · 2026-11-07 · Research plan with two gates
- **Decision:** Work follows the 8-stage Global plan (infrastructure → replay & data quality → shape → fair value → adverse selection → Gate A → queue model → rewards → simulator → Gate B → live pilot).
- **Why:** Each stage builds the tool the next needs; gates stop us spending effort or money without evidence of edge.
- **Ref:** Notion "Global plan"
- **Status:** active

### D-018 · 2026-11-07 · Where project knowledge lives
- **Decision:** Decisions → this file (repo). Plans, daily steps, status, ops/cost → Notion. Data → `data/` and the VPS, never in either. Each fact lives in exactly one place; the other links to it.
- **Why:** Every chat reads the repo instantly and git ties each decision to its code; Notion is the human dashboard (phone-friendly, same across branches). One place per fact prevents drift.
- **Rejected:** everything in Notion (slower for Claude, drifts from code); everything in repo (plans change daily and are awkward to read on the phone).
- **Ref:** CLAUDE.md §0
- **Status:** active

### D-019 · 2026-11-07 · REST anchor every 5 min
- **Decision:** `rest_anchor_interval_s` 600 → 300.
- **Why:** replay trusts a window only up to its last verified snapshot; with 10-min anchors a healthy day lost ~7 % of time (loose 99.9 % → strict 92.8 %, `reports/2026-11-06/quality.md`). Anchors are a few hundred extra Parquet rows per hour.
- **Ref:** `config.yaml`; quality report §4 item 9
- **Status:** active

### D-020 · 2026-11-07 · Fill labels: trade → delta, one-to-one, size-aware
- **Decision:** In `events_labeled` each trade picks at most one size decrease per token (own token, and the mirrored level on the sibling): the nearest in time within ±1 s at its price on the side it consumed whose decrease is at least the trade size, else the nearest. Several trades may pick the same delta; `n_trades` and `trade_size_sum` (appended columns) say how many and how much. `label = fill` only on picked deltas.
- **Why:** The previous delta → nearest-trade rule gave every decrease near a trade the trade's label: 11.4 fill rows per trade on btc_15m, and one taker order hitting several makers at one level (several trade messages, ONE delta) left 12 % of trades looking unmatched.
- **Rejected:** keeping delta → trade and deduplicating afterwards (loses the multi-maker case).
- **Ref:** `replay.py` `_label_events`; `research/quality_report.md` §4 #2; `research/replay_report.md` §5
- **Status:** active

### D-021 · 2026-11-07 · Clean windows end at the token's last event; idle tokens get no reconnect rows
- **Decision:** A token's last window ends at its last non-reconnect event, not at the end of the replayed range. At a reconnect, a token with no event for more than `grid_max_idle_s` (15 min) is treated as unsubscribed: no `reconnect` row in `tob`, window closed at its last event with `end_reason = idle`.
- **Why:** BTC 15-minute tokens are unsubscribed ~10 min after their window ends; the old rule gave them windows until midnight and a `reconnect` row at every later reconnect, so time-weighted statistics counted hours of a book nobody recorded. A subscribed token gets a REST anchor at least every 5–10 min, so 15 min of silence means unsubscribed.
- **Rejected:** an explicit unsubscribe marker from the recorder (would work too, but only for new data).
- **Ref:** `replay.py` `_reconnect`, `Replayer.run`; `research/quality_report.md` §4 #1
- **Status:** active

### D-022 · 2026-11-08 · One WS connection per family, scoped reconnect markers, loop-lag in health, no auto-restart on upgrades
- **Decision:** (1) The recorder opens one Polymarket market-channel connection per family (`recorder.ws_shard_by_family`), conn_ids unique across them. (2) A break writes one `reconnect` row per market of that connection (`condition_id` set); `condition_id ""` keeps meaning "every book". Replay applies each row only to its market; quality/audit count distinct instants. (3) `health.loop_lag_max_ms` = worst event-loop freeze per 10 s. (4) needrestart never restarts `polymm.service` after library upgrades; restarts happen through `ops/deploy.sh`.
- **Why:** 11-07/08: 9 of 12 disconnects were Polymarket closing us with 1013 "slow consumer: send buffer full". It was not our side: in the 60 s before each cut Binance stamps on the same loop never paused > 1 s, Polymarket frames never > 1.6 s, our socket Recv-Q was ~0 and the 20 s before a cut carried only 1–2.5× the normal byte rate. The buffer that fills is theirs, per connection (via CloudFront). Less flow per connection fills it less often and a cut stays inside one family. Scoped markers keep the other families' clean windows open (a global marker would leave them stale until the next REST anchor, up to 5 min). The 06:30 UTC restart on 11-08 was unattended-upgrades → needrestart after libc/openssl updates.
- **Rejected:** a bigger client buffer (ours is not the one filling); duplicate redundant connections with arbitration (doubles storage, more complex; revisit for live trading); turning off custom features (`new_market` is ≤ 11 % of bytes and `market_resolved` is needed).
- **Ref:** `recorder.py`, `sources.py`, `parsers.py` `reconnect`, `replay.py` `Reconnects`, `ops/vps_setup.sh`
- **Status:** active

### D-023 · 2026-11-08 · Fair value v1: book level + anchored BTC model, weight fitted walk-forward
- **Decision:** `polymm.fair` defines the fair value of every YES token as $x^{\text{fair}} = x^{\text{book}} + w\,(x^{\text{anch}} - x^{\text{book}})$ in log-odds. Book = Stoikov's empirical microprice (mid + mean next-5 s mid move per imbalance × spread bucket). Model = BTC digital $\Phi(d)$ with the strike from Gamma `priceToBeat`, the Binance–Chainlink gap measured at window start, $\tau_{\text{eff}}$ for the 60 s settlement average and the step-5 $\sigma$. Anchor = model + EWMA of (book − model), half-life chosen on training days. $w = \sigma(\beta \cdot f)$ in minute/time-to-expiry and $|d|$, fitted at τ = 30 s on earlier days only. Ladder made monotone in strike; Fed = microprices rescaled to sum to 1. Scoring: skill vs the future mid at 1/5/30/60 s, slope, hit rate, Brier, SEs clustered by window. Also: step-5 implied σ now uses $\tau_{\text{eff}}$.
- **Why:** held-out 11-07/08: the raw model's level is a median 0.35 log-odds off the market (Brier 0.161 vs mid 0.1525), but its changes lead the mid (72 % same-direction when both move). Anchored and blended it beats mid and Stoikov at 30–60 s in both BTC families (btc_15m +0.016 vs +0.009; minutes 10–12 +0.033) with the best Brier (0.1521). Oracles rank future work: σ forecast > earlier BTC signal > Chainlink gap > our 128 ms latency (worth nothing).
- **Rejected:** blending the model's level directly (the plan's first form; worse than the mid everywhere); "book + model move since the book last changed" (model micro-moves are noise the 1-cent book never follows; skill fell at every horizon); the raw microprice as the book (its level offset inside the spread costs it at ≤ 30 s).
- **Ref:** `src/polymm/fair/`, `research/fair_value.md`, `reports/fair/summary.md`, `reports/fair/fair_params.json`
- **Status:** active (provisional: two held-out days)

### D-024 · 2026-11-08 · Adverse selection v1: public trades as maker fills, YES-equivalent, exact-time references, Gate A by select-then-confirm at τ* and 60 s
- **Decision:** `polymm.markouts` turns every public trade into the maker's fill on the YES token ($s = +1$ maker bought YES; a NO-token print at $q$ is YES at $1-q$), reads the book just before the taker order's earliest consumed book decrease (fallback 50 ms before the trade), and measures $h$, $M(	au)$, $a(	au)$ for τ = 1 s … 1 h and to resolution against the exact mid and the exact mid plus the **walk-forward** D-023 fair premium; horizons stop at the clean-window end or the market close, whichever is first. SEs clustered per 15m window / market-hour. τ* = first horizon whose remaining decay to 60 s is not significant, fixed on the training day. $\hat M(\tau \mid z)$ = ridge on ex-ante features only (taker size excluded), walk-forward. Gate A: a slice counts only if selected on training days and positive at 95 % on every held-out day at τ* AND at 60 s; a family whose τ* is a fallback is INCONCLUSIVE.
- **Why:** 11-06…08, 233k fills: btc_15m makers capture 0.83 ¢ and give it all back within 1 s (τ* = 1 s; size-weighted −0.29 ± 0.14 ¢ at 1 s); the 0.26 ¢ rebate is what keeps the average maker at zero. Ex-ante features separate the flow out of sample (drop the worst half → +1.22 ¢ at 1 s, +1.55 ¢ at 60 s). Gate A **GO (provisional) for btc_15m on spread > 5 ¢** (+2.12/+3.41 ¢ at 1 s, +2.70/+3.60 ¢ at 60 s on 11-07/08); queue imbalance and the model-kept set pass at 1 s but not at 60 s on 11-07; ladder and Fed inconclusive. The final-fit `fair.parquet` would have overstated the 60 s gap scorer (+2.13 vs +0.82 ¢ after dropping half).
- **Rejected:** the raw token's `side` (94 % BUY); the book at the trade's receive time (post-trade in 21 % of cases); per-message pre-trade time (2nd sweep level saw a half-swept book); the 1 s fair grid value at the fill (up to 1 s stale, +0.2 ¢ spurious h); "80 % of decay to 300 s" and "last significant step" for τ*; one confirming day, or a 60 s point estimate, for a slice; `fee_rate_bps` from trades (always 0). Items 3–6 came from an independent code audit before commit (no sign error or lookahead found).
- **Ref:** `src/polymm/markouts/`, `research/adverse_selection.md`, `reports/markouts/summary.md`, `reports/markouts/as_params.json`, `tests/test_markouts.py`
- **Status:** active (provisional: two held-out days; average maker, not our queue position — stage 5)

### D-025 · 2026-11-09 · One research dashboard, refreshed every morning
- **Decision:** All review numbers live on one claude.ai Dashboard artifact (https://claude.ai/artifact/Lp6FVttHUNMFGWziGZ5uBk): data collected, quality, fair value (D-023), markouts and the expectation model (D-024), Gate A, every automated check and the test suite, plus a history row per day. `polymm dashboard` gathers them into one JSON file (`reports/dashboard/dashboard_data.json`); each section of the page is a dataset that reads its key from that file. `ops/daily_refresh.sh` pulls the server data, reruns quality + vol for each day without a `.complete` marker, then fair, markouts and the dashboard file; the scheduled task `polymm-dashboard-refresh` (07:30 Vienna) runs it, uploads the file and repoints the datasets.
- **Why:** reading tables across `reports/`, `research/` and Notion was too slow for review. One file per refresh keeps the update a single upload; the marker lets a day first run on partial data (11-08 at 15:40) be redone in full the next morning. Plots stay off in the daily run so tracked PNGs in `research/` are only rewritten on purpose.
- **Also:** Φ in `fair.models` now runs as a numpy loop, not a polars UDF: parallel UDFs raced on polars' lazy numpy import and killed a markouts run (2026-11-09).
- **Ref:** `src/polymm/dashboard.py`, `ops/daily_refresh.sh`, `~/.claude/scheduled-tasks/polymm-dashboard-refresh/`
- **Status:** active

### D-026 · 2026-11-09 · Queue and fill model: virtual orders on the replayed book
- **Decision:** `polymm.queue` drops virtual 5-share orders ("probes") into the replayed L2 book and tracks the shares ahead of each one per level update: a taker's consumption (the D-020-linked trade volume, applied at the book decrease) eats the queue from the front, adds join behind, cancels move us by one of four cancel models (pessimistic 0 / proportional x/L / matched = pseudo-L3 exact-size LIFO match of a cancel to an earlier add, else proportional / optimistic), x ≤ L after every update, and a trade at a worse price on our side fills us. Trades are timed at their taker order's start (earliest linked decrease, stage 4's rule). BTC 15m: probes every 2 s per side in the live window (touch, one tick behind, price-improving), a 0/50/300/1000 ms latency sweep every 10 s, and every spread opening; ladder and Fed every 10 s, descriptive. Stops: 60 s, window/market end, left behind (2 ticks), post-only rejection. Three policies: passive, `alone` (cancel when our side moved through our price) and `stale` (alone, or the fair value crossed our price), cancel latency 128 ms (swept 0–1000 ms), applied exactly after the fact. Probe fills are scored with the stage-4 markout engine; value of a placement V = 1{filled}·(M(τ) + rebate).
- **Why:** stage 4 measured the average resting maker; a newcomer at the back of the queue, 128 ms late, gets different fills. 11-06…08, 1.9 M probes: on BTC 15m every placement loses (touch, 60 s, incl. rebate: passive −1.16 ¢, stale −0.29 ± 0.03 ¢, instant cancel −0.15 ¢); our fills' a(1 s) is 1.3–2.0 ¢ against the average maker's 0.8 ¢ and rises with queue depth from 0.6 ¢ (alone at a new best) to 2.4 ¢ (1k+ ahead). The stage-4 Gate A slice (> 5 ¢ spread) fails for our own orders under every policy and cancel model. Conclusions hold across the four cancel models. Q0: continuity breaks < 0.02 %, 98–99 % of traded volume linked, level size = top of book 99.9 %, pseudo-L3 matches 92–95 % of cancels.
- **Rejected:** probes before the BTC 15m window (70 % of the first grid; flat, no fair value; diluted every number); trade-message timing (phantom fills from sweeps already under way, cancels beating the sweep's own fill); x0 (queue on arrival) as a decision feature or as "front of the queue" (128 ms lookahead; x0 = 0 at the touch meant swept in flight); one "realistic" cancel model instead of the bracket. The stale/alone policies were added after the first (passive) run, which showed 58 % of fills came from the price trading through the order: stated in the report, not pre-registered. Items 1–3 came from an independent code audit before commit.
- **Ref:** `src/polymm/queue/`, `research/queue_fill.md`, `reports/queue/summary.md`, `reports/queue/queue_params.json`, `tests/test_queue.py`; dashboard section `queue_*` (D-025); `ops/daily_refresh.sh` runs `polymm queue --reuse` (content fingerprint per day).
- **Status:** active. Implication: spread capture on BTC 15m needs a faster stale signal and cancel (Binance-driven, sub-second) and price-improving placement only, plus rewards (stage 6) — test the sub-second cancel trigger in this engine before the simulator.

### D-027 · 2026-11-10 · Pipeline first: v1 of every stage to a P&L number, then deepen by attribution
- **Decision:** Build stages 6 (rewards & fees) and 7 (simulator) as crude v1s next, so the whole chain fair value → adverse selection → queue/fills → rewards → simulator produces an expected P&L with the ①–④ decomposition. Only then deepen the parts the attribution says matter (likely candidates: tick-level Binance fair value and lead–lag, measured end-to-end latency, the cancel/reposition trigger, the selection model, more data days). Gates A/B are read as **provisional on v1 models**: a v1 FAIL means "a naive quoter loses", not "the market has no edge". The Binance repositioning test moves from "next" into the deepening phase.
- **Why:** every component is a one-day v1 (1 s fair-value grid, no measured latency, grid placements, no selection, 3 days of data); stage 5's "every placement loses" is a floor for a blind 128 ms quoter, not a verdict. Optimising one part before the chain exists risks polishing the wrong part; the simulator's attribution tells us which term (② adverse selection, fills, ④ rewards) moves P&L most.
- **Rejected:** deepening BTC 15m spread capture now (Binance cancel trigger, selective quoter) before rewards and the simulator exist; declaring BTC 15m unprofitable from v1 results.
- **Ref:** D-017 (Global plan), D-024 (Gate A), D-026 (stage 5 floor), `research/queue_fill.md`
- **Status:** active

### D-028 · 2026-11-10 · Simulator and pilot validation: walk-forward, stability, paper trading, sim-vs-live comparison
- **Decision:** Stage 7 and the stage 8 pilot follow the desk validation loop: sim → paper → tiny live → compare predicted with actual fills → recalibrate. (1) **Stage 7:** the ①–④ decomposition is computed for every rung of the strategy ladder (symmetric → A–S/GLFT skew → pull-on-BTC-move → reward-optimised), starting with symmetric as the baseline, so each rung's change shows up as a change in specific terms. Parameters are fitted walk-forward (fit on days 1…k, test on day k+1, roll). Every headline number is reported with its pessimistic…optimistic fill band and a parameter-stability check (P&L as γ, k, latency and cancel thresholds vary); the number of variants tried is logged so the best Sharpe can be deflated (Bailey–López de Prado). (2) **Gate B** also requires out-of-sample (walk-forward) P&L > 0 under pessimistic fills, and a smooth parameter surface, not a single peak. (3) **Stage 8** starts with **paper trading**: the simulator runs forward on the live feed on the VPS with virtual orders, with no account or money involved. Tiny live size follows, and its first output is the **sim-vs-live comparison**: predicted vs actual fill rate, queue position at fill and markout per fill, plus the live/sim P&L ratio, used to discount the simulator and recalibrate the queue model (D-026).
- **Why:** a replay simulator is a hypothesis about fills; only our own live fills test it. We have no L3 (queue position is inferred, D-026), so the gap between simulated and live fills is likely larger than on an exchange that publishes L3. Tuning a strategy inside the simulator otherwise optimises the fill model's error. Paper trading cannot look ahead, so it catches lookahead bugs (exchange vs receive timestamps) that a replay can hide. Diagnostics: a simulated MM Sharpe of 10+ points to a fill or lookahead bug, not an edge.
- **Rejected:** treating a single simulated P&L number as the Gate B input; going from the simulator straight to live size without paper trading.
- **Ref:** D-017 (Global plan), D-026 (queue model), D-027 (v1 results are floors); Notion Global plan, stages 7, B, 8
- **Status:** active

### D-030 · 2026-11-10 · One data store, a pull that cannot leave broken files, honest gap counter; no 15-minute connection split
- **Decision:** (1) `data_vps/` is the single store of record: the laptop recording is kept only before the server's first instant, 2026-11-07 09:35:45.919 UTC, merged in by `ops/merge_laptop_store.py` with one global `reconnect` row at the cut; `data` is a symlink to it; the laptop's later copy (4.6 GB) went to the Trash; the laptop recorder is stopped and disabled in launchd. (2) `ops/nightly_pull.sh` uses `--partial-dir` (an interrupted file never appears under its real name), `--timeout=120`, ssh keepalives and 3 attempts; it prunes a server day when every server file is present locally with the same size (the local store may hold more). (3) `ops/daily_refresh.sh` stops on a failed pull, on any damaged Parquet file (`ops/check_parquet.py`, PAR1 magic at both ends) or on a failed day, before fair/markouts/queue. (4) The recorder's `gaps` counts only confirmed gaps where the book was reset; REST answers older than our book go to a new health column `rest_stale`. (5) The server was rebooted onto the pending kernel (37 s without data, 11:18:35–11:19:12 UTC).
- **Why:** 11-10 08:05 UTC the server stopped answering mid-pull; `--partial` left a 64 KB stub of a Parquet file under its real name and the whole morning refresh failed on it (the scheduled task correctly refused to upload). Laptop vs server over the overlap (11-07 09:35 → 11-10 11:08): the server holds 2–6× more book changes and trades (11-09: 43.8 M vs 16.3 M changes, 63 k vs 26 k trades); laptop-only rows are 0.02–0.06 % of the server's per day after 11-07 and sit in the server's 1 s connection cuts; on 11-07, 87 % of the laptop-only rows are 09:00–09:35 (before the server) and outcome-1 rows the newer code drops by design (A1). Matched trades reach the server a median 3 ms earlier. Of 28 "gaps" on 11-08, 24 were REST lagging by ~4 ms.
- **Rejected:** splitting the btc_15m connection further. It drops about once an hour on weekdays (40 of 50 cuts were Polymarket's "slow consumer"; our loop never froze > 116 ms before one), but 97 % of its bytes are the live window's own market (233 kB/s average, 788 kB peak second), and subscribing to one token still delivers both tokens' changes (5.27 MB vs 5.31 MB in 25 s), so no split on our side lightens it. Each cut costs about 1 s of that market and replay marks it. The real remedy, a duplicate connection with de-duplication (A/B feed arbitration), waits for live trading. Also rejected: patching the server's 1 s cuts with laptop rows (two recorders' books spliced mid-stream).
- **Ref:** `ops/nightly_pull.sh`, `ops/daily_refresh.sh`, `ops/check_parquet.py`, `ops/merge_laptop_store.py`, `src/polymm/poller.py`, `records.py` (`rest_stale`)
- **Status:** active

### D-029 · 2026-11-10 · Rewards and fees v1: the published rules, our share bracketed, cost from the probes, a screen over every paying market
- **Decision:** `polymm.rewards` implements the liquidity-reward rules as published (docs read 2026-11-10: S = ((v − s)/v)², Q_one/Q_two on the YES book with NO orders mirrored, Q_min two-sided rule with c = 3 inside 0.10–0.90, per-minute random sampling, daily normalisation) and the fee/rebate rules (taker fee C·f·p(1−p), rebate exactly r·f·p(1−p) per filled share). Configuration from `/rewards/markets/current` + `/sampling-markets` (snapshot per day under data/reference/rewards/); fees on/off from each market's `taker_base_fee`, the rate from its sector (tags mapped onto the fee categories). On our recorded pools: one random second per minute in strict windows, the book rebuilt from the level stream and kept only when it matches the recorded top of book; competing Σ Q_min **bracketed** from the side totals (low max(T/4, x/3), high m + (x − m)/3, central the midpoint); our candidate quote inserted into the book and scored exactly; reward/day = pool × mean share. Cost of resting = stage-5 probes on the same market (filled 200-share amount × 60 s markout incl. rebate, × 1440, market × hour clusters), shown beside the reward with its 95 % bound, never netted on its point estimate for ranking. Screen: REST books of every paying market every 10 min; a standard two-sided quote; gross yield at a fixed 1k / 10k USD of capital; capacity at a 25 % share; markets ≥ 1 day from resolution; drop-outs counted. Results per day, headlined on the latest.
- **Why:** 11-06…09, 9 snapshots of 10,069 markets: 113k USD/day of pools, almost none in our families (BTC 15m and the ladder: none; Fed December: 700/day). Fed "+25 bp" on 11-09: 0.19¢ per share and side per day at the best price vs a fill P&L of −0.08 ± 0.55¢; "no change" 0.06¢ vs −0.56 ± 0.33¢ — the reward is below the fill-P&L uncertainty, no quote positive at 95 %. Universe: median gross yield at 1k from 1.1 %/day (weather) to 0.1 % (sports, finance), ~10× lower at 10k (thin pools). The top of the ranking is uncontested wide-spread and niche markets, where adverse selection is the open question.
- **Rejected:** `/rewards/markets/multi` (every market ever, 10+ min to page); yield at the minimum size (tiny pools show hundreds of % a day); ranking on reward + fill-P&L point estimate (picks noise); fees from tags alone; competing score ranges T/4…T/2 with central m + (x − m)/3 (the audit showed that central was the upper bound); pooling 11-06 (5× thinner book) with later days. Items 1–6 of the report's §4 came from an independent audit before commit.
- **Ref:** `src/polymm/rewards/`, `research/rewards.md`, `reports/rewards/summary.md`, `reports/rewards/rewards_params.json`, `tests/test_rewards.py`; dashboard section `rewards_*`; `ops/daily_refresh.sh` runs `polymm rewards … --sample 3` (step added by the D-030 session). Also in this commit: `dashboard.collection()` / `recorder_health()` scan the one store once and label the source by date (data/ → data_vps since D-030); `polymm dashboard --laptop-data` removed.
- **Status:** active (v1, D-027): gross yields outside our recorded markets; one day of pools and books. Next for rewards: record the books of the top screened markets and measure their fill P&L before calling any of them income.

### D-031 · 2026-11-10 · Latency budget measured: the 128 ms is Binance's leg; the simulator adds only the order path
- **Decision:** (1) Stage 5's 128 ms (`queue.engine.BASE_LAT_MS`) was labelled "median WS receive lag measured on the VPS". It is the **Binance** feed's lag (Tokyo → VPS). The report and the code comment are corrected; the number stays as a pessimistic stand-in for the order path, so no stage-5 result is rerun. (2) The replay runs on our receive clock, which already contains our feed lag, so the simulator (stage 7) adds **only the order path**: compute + VPS → CLOB send + venue processing, drawn per order from a distribution, base case centred at 75 ms (≈ 25 ms one way + 50 ms assumed venue time), bracketed by 30 ms and 128 ms, swept 0 / 30 / 75 / 128 / 300 / 1000 ms, and longer when the message rate is high (bursts are when the feed tail and jumps coincide). (3) `ops/feed_lag.py` measures the budget: feed lag per feed and day from the store, and the API round trip on one warm connection (run on the VPS). (4) The venue term is measured only with live orders (send → ack, send → our order seen in the WS book, cancel → size gone): first item of the stage-8 sim-vs-live comparison (D-028).
- **Why:** measured 2026-11-10 (VPS clock NTP-disciplined to ~0.3 ms), ms, p5 / p50 / p95 / p99:

  | Leg | 11-08 | 11-09 |
  |---|---|---|
  | Polymarket book changes → VPS | 10 / 12 / 61 / 3896 | 10 / 12 / 59 / 779 |
  | Polymarket top of book → VPS | 10 / 11 / 26 / 163 | 9 / 11 / 28 / 122 |
  | Polymarket trades → VPS | 10 / 12 / 33 / 198 | 10 / 11 / 43 / 176 |
  | Binance BTC trades → VPS | 121 / 128 / 155 / 338 | 120 / 127 / 136 / 159 |

  VPS → `clob.polymarket.com` (Cloudflare, Frankfurt edge) warm round trip: p50 46–52 ms, p95 64–65 ms; a new connection costs ~70 ms. TCP connect to Binance's stream host: 250 ms (one Tokyo round trip). So the book reaches us about as fast as it reaches anyone nearby; our slow leg is the BTC signal (~127 ms) and the burst tail of the book feed. Stage 5's latency sweep already shows the conclusions hold at 50 ms and 0 ms.
- **Levers, ranked for later (not decided):** a closer leading BTC price (Deribit / Coinbase / Bitstamp / Chainlink stream vs Binance, by lead–lag measured at our location); predicting risky moments instead of racing them; the burst tail (A/B feed arbitration, D-030); server region (time the API from a few cloud regions); warm connections and pre-signed orders; a faster language last.
- **Rejected:** keeping "128 ms = our WebSocket lag" (wrong leg); adding the feed lag on top of a receive-clock replay (counts it twice); a constant latency (hides the tail that coincides with jumps).
- **Ref:** `ops/feed_lag.py`, `src/polymm/queue/engine.py` (`BASE_LAT_MS`), `research/queue_fill.md` §1 correction, `research/quality_report.md` (Binance recv − event p50 128 ms), D-022, D-026, D-028, D-030
- **Status:** active

### D-032 · 2026-11-10 · Simulator v1: stage 5's queue engine run as a strategy, tick-level fair value, walk-forward ladder, Gate B FAIL on BTC 15m
- **Decision:** `polymm.sim` replays each market segment (strict clean window ∩ live window) event by event on our receive clock with our orders inserted:
  - **Queue model and clock:** stage 5's queue model in a compiled engine. Ties go market-before-ours, orders are post-only, cancels land after latency and never before their order, inventory carries across data gaps.
  - **Latency:** order-path only (D-031), 75 ms base × lognormal jitter (σ 0.126) plus the previous second's Polymarket feed lag above 12 ms.
  - **Fair value:** stage 3's walk-forward value at each second, moved between seconds by every Binance mid change through the BTC model, other inputs held.
  - **Strategy ladder:**
    - 0 symmetric on a 2 s timer;
    - 1 event-driven (stale cancel);
    - 2 reservation price $r = m - q\gamma\sigma_p^2(T-t)$, lean capped at 5 ¢, reduce-only at the end;
    - 3 jump guard;
    - 4 selective by stage 5's value table of earlier days;
    - 5 rewards on reward markets (Fed), scored after the run with stage 6's rules.
  - **Attribution per fill:** ① spread, ② adverse selection to 60 s, ③ to settlement, ④ rebate (+ rewards); ①+②+③ = $s(V-P)q$ exactly.
  - **Experiments:**
    - 78 settings on every day; walk-forward selection (day $k$ chooses on days $< k$), the last day a lockbox;
    - the selected settings rerun under four cancel models and six latencies (0–1000 ms);
    - deflated Sharpe over all trials, plateau test, windows needed.
  - **Gate B** = pessimistic out-of-sample lower 95 % > 0, lockbox mean > 0, DSR ≥ 0.95 and a plateau. The sanity checks (delay, random signal, do-nothing) veto it.
  - **Operations:** daily refresh step `polymm sim … --reuse`, which runs only the new day; earlier days' selections never change.
- **Why:**
  - **Data:** 11-06…09 (test 11-07/08, 163 windows; lockbox 11-09, 96).
  - **Gate B FAIL on every rung.** ② exceeds ① by 1.6–2.5 ¢ per filled share at 60 s on every rung, and the rebate is 0.29 ¢. USD per window (10 shares, matched, 75 ms):
    - rung 0: −3.41 ± 1.65;
    - rung 1: −5.30 ± 2.03;
    - rung 2: −5.04 ± 1.61;
    - rung 3 (jump guard): −0.52 ± 1.54, about 90 % of the loss removed;
    - rung 4: sits out (stage-5 table negative).
  - **Lockbox:** −2.27 / −1.85 / −1.20 / −1.18 / −0.44.
  - **Robustness:** the same under all four cancel models and on gap-free windows; DSR 0.00 with 78 trials.
  - **Latency:** rungs 1–2 lose more at 0 ms than at 75 ms. At 75 ms, post-only rejections filter out the price-improving orders that chase a fair-value tick; at 0 ms these land and are filled through, at −7 ¢. Within 2 SE.
  - **Fed rewards rung:** 0.24–0.51 USD/day rewards vs −14…+1.4 USD/day fill P&L.
  - **Checks:**
    - stage-5 probes replayed exactly (fill quantity and rejections 100 %, three cancel models);
    - identity error 1.8e-15;
    - fair at seconds = fair_oos exactly; tick formula self-check 4e-12;
    - do-nothing 0 fills; noise fair never better (4/4); 0 delay violations; 0 truncation;
    - 11 unit tests.
  - **Audit:** an independent audit before commit found the γ grid ~1000× too large (rerun), rung 5 joining a best bid above fair, rewards over covered minutes only (1.6× on 11-07), checks not vetoing the gate, a vacuous fair check, and silent truncation; all fixed.
- **Rejected:**
  - one simulated P&L number (D-028);
  - a constant latency;
  - re-implementing the queue model (the engine shares stage 5's rules and is checked against it);
  - selecting on all days;
  - an uncapped inventory lean;
  - averaging rewards over covered minutes only.
- **Ref:** `src/polymm/sim/`, `tests/test_sim.py`, `research/simulator.md`, `reports/sim/summary.md`, `reports/sim/sim.json`; dashboard keys `sim_*`; `ops/daily_refresh.sh` (sim step); D-024, D-026, D-027, D-028, D-029, D-031
- **Status:** active (v1, D-027): a floor for simple rules, not a verdict on BTC 15m. Next by the attribution: ② dominates, so a better jump/σ signal first, then the grid edge (wider h, more sensitive jump trigger), then more days.

### D-033 · 2026-11-11 · Diagnose the strategy before choosing where to dig: BTC 15m deepening vs a market screen, decided on evidence
- **Decision:**
  - **Where we are:** the first pass of the pipeline is complete end to end (data collection → replay → fair value → adverse selection → queue → rewards → simulator, D-017/D-027). Its results are raw v1 floors, not verdicts.
  - **Next phase: a strategy diagnosis, before any new model is built.** The aim is to see, under the loop, exactly where the simulated strategy loses and earns money on BTC 15m:
    - which fills, moments, placements and market states carry the loss (② adverse selection) and which carry the gains (① spread, ③, ④);
    - where the bottlenecks are: signal timing, queue position, fill selection, inventory, or the market's own structure;
    - which levers could change the sign, each with a rough size.
  - **Then reason about the BTC 15m market itself**: who trades it, how its price discovery and jumps work, what a maker is up against. State the assumptions explicitly, and run small tests and research to check them.
  - **Then lay out the options with evidence**, and only after that choose:
    - (a) stay on BTC 15m and dig, through stronger external BTC modelling (signal timing, σ, cross-venue lead) and/or a conditional-expectation model for fill selection (ML on E[a | state]);
    - (b) screen other markets first;
    - (c) a hybrid: keep working BTC 15m while screening others.
  - **Format:** the breakdown is delivered in the format Yehor specifies when he asks for it. Nothing is built for this phase until then.
- **Why:** the v1 decomposition only says "② > ①". That names the loss but not its mechanism, so it can't yet rank levers or tell a fixable problem (a slow or noisy signal, a bad placement) from a structural one (the market's flow is informed faster than any maker can react). Choosing where to dig, or leaving the market, before that is known would be a guess. Diagnosis first is D-027's "attribution decides what to deepen", applied at the strategy level.
- **Rejected:**
  - building a fancier model straight away (ML selection or better BTC modelling) without knowing which loss it would remove;
  - abandoning BTC 15m on v1 numbers;
  - screening other markets blind, without knowing what made BTC 15m fail.
- **Ref:** D-017 (Global plan), D-027 (pipeline first, v1 floors), D-032 (simulator v1 results), `research/simulator.md`
- **Status:** active, waiting for the breakdown request and its format

### D-034 · 2026-11-11 · Strategy diagnosis: the loss is informed takers ~0.5–1 s ahead of our fair value; rank the levers by oracle
- **Decision:**
  - **What:** `polymm diagnose` diagnoses the walk-forward-selected rung 1 and rung 3 settings on every out-of-sample day (11-07…11-10, 355 windows). It uses five tools:
    - **fill anatomy:** each fill labelled A cancel in flight / B stale not pulled / C swept through / D at our level, sliced by order age, minute, spread, recent fair move and placement;
    - **the markout curve** of our fills against the average maker's;
    - **oracle counterfactuals**, each the same setting with one handicap removed (fair value 127 ms / 1 s / 5 s / 60 s earlier, zero order latency, instant cancels, first in queue, colocated, all); the gain is an upper bound on that lever;
    - **the race:** after each fair jump, takers trading in its direction before and after we see it, with an opposite-direction control;
    - **a walk-forward predictability test** of the next 1 s fair move, plus a walk-forward selection model on order send-time state and an exploratory end-of-window rule.
  - **Engine changes:** each fill now records cancel-in-flight, order arrival and send times. `run_day` gained the switches `fair_lead_ms`, `queue_front` and `cx_lat_ms` (defaults keep every earlier result; 12 unit tests).
  - **Lever priority** for the next phase (D-033's crossroads):
    1. short-horizon (0.25–1 s) fair-value prediction from new inputs, as research first;
    2. cheap exposure rules into the ladder now (reduce-only near expiry; don't chase with fresh or price-improving orders);
    3. faster cancels;
    4. a selection model and volatility modelling only after the new inputs exist;
    5. not raw order speed or queue priority.
  - **In parallel**, screen other markets on the market factors in the report: baseline maker net, takers ahead of an external driver, jump rate per tick, rewards.
- **Why:**
  - **Where the loss is:** fills swept through our price while our fair value said we were in the money carry 80 % of rung 1's loss; fills that beat our in-flight cancel carry 27 %; ordinary fills at our level make money (+0.48 / +3.96 ¢ per share).
  - **When:** 79–87 % of the adverse move happens within 1 s of the fill.
  - **Oracles (rung 1, USD per window vs −4.54):**
    - fair value 1 s earlier +8.00 ± 1.08 (to +3.45), 5 s +20.2;
    - no Binance feed lag −0.23;
    - instant cancels +0.81;
    - zero order latency −2.40, first in queue −0.68, colocated −1.26.
    - Rung 3: fair 1 s +2.24, instant cancels +0.55 (to −0.02).
  - **The race:** takers trade in a jump's direction in the 500 ms before our feed shows it for 29–60 % of 34.5 k jumps, against 13–23 % in the control, rising with jump size.
  - **Predictability:** what we already record predicts the next 1 s fair move with R² 1–1.5 % out of sample (corr 0.10–0.13; best inputs Polymarket taker flow and BTC 1 s return).
  - **Selection:** on order state, AUC 0.46–0.54.
  - **End of window:** minutes 13–14 carry 48 % of rung 1's loss; reduce-only in the last 3 min takes rung 1 to −2.34 (exploratory).
  - **Market vs algo:** the average resting maker nets +0.04 ¢ per share after the rebate (stage 4); rung 1 nets −2.40 ¢. The market offers no free edge, and the loss is our gap to the average maker.
- **Rejected:**
  - reading "② > ①" as a volatility or fair-level problem: the loss lands too fast;
  - investing in raw speed or queue priority: the oracles are zero or negative;
  - building an ML selection model on today's inputs: AUC ≈ 0.5;
  - calling BTC 15m unfixable before testing faster BTC sources.
- **Ref:** `src/polymm/sim/diagnose.py`, `research/strategy_diagnosis.md`, `reports/sim_diag/`, D-024, D-026, D-031, D-032, D-033; dashboard keys `diag_*`
- **Status:** active. Next, decided by Yehor: the prediction study (record faster BTC sources, measure next-second R², plug into the simulator), cheap rules into the ladder, and the market-factor screen.

### D-035 · 2026-11-11 · Fair value one day in memory at a time: `polymm fair`, markouts `fair_oos` (and sim, via the same helper)
- **Decision:**
  - **Walk-forward one day at a time** (`polymm.fair.walk.walk_forward`). Build one day's grid, apply the parameters fitted on the days before it, hand the result to the caller, then keep only what later fits need and drop the day.
    - **Kept per day:** the Stoikov bucket sums and counts (`stoikov_sums`), plus the BTC fit rows (15m + active ladder, finite model) in 13 columns with the token id as a category. That is ~25–100 MB a day.
    - `fit_params(..., stoikov=)` takes the pooled table; `apply_params(..., warmup=)` takes the previous hour.
    - Signatures are otherwise unchanged.
  - **`polymm fair` runs two passes.**
    1. Walk-forward. Each held-out day is reduced to per-cluster sufficient statistics: `score_cells` / `score_pooled` with centred moments merged by Chan's formula, and calibration sums. The day's grid is cached in a temp folder.
    2. Final fit from the store. Each cached day gets the final series (`fair.parquet`) and is reduced to ŵ and shrink sums: `w_cells`, `abs_gaps` (float32), and per-day QR factors (`shrink_part` / `shrink_pooled`).
  - **The EWMA anchor carries across midnight** in the final series through a 1-hour warm-up from the previous day.
  - **Markouts `build_fair_oos` uses `walk_forward`.** For sim `fair_seconds`, the strategy session gets a ~10-line switch (side-session note); `src/polymm/sim/` is not edited here.
  - **Per-day memory hot spots removed:**
    - `book_grid` reduces the replayed top of book to the last update per (token, ⌈ts⌉ second), one hour folder at a time. It used to load all 40–65 M updates of a day.
    - `apply_stoikov` and `ladder_monotone` join only their key columns instead of copying the whole day.
    - Build-only columns are dropped after `candidates`.
    - `fair.parquet` is written with `sink_parquet`.
- **Why:** `polymm fair` was killed (out of memory) in the 11-11 refresh. It held every day's full grid and copied it 3–4 times: peak footprint 26.6 GB at 4 days, 30.0 GB at 5. Markouts (15.1 GB) and sim (14.1 GB) were growing ~3 GB a day toward the same wall around 11-15/16.
- **Measured after (5 days, 11-06…11-10, peak footprint `/usr/bin/time -l`):**

  | job | before | after | time after |
  |---|---|---|---|
  | `polymm fair` | 30.0 GB (killed) | 6.9 GB | 158 s |
  | markouts `fair_oos` | 15.1 GB | 5.1 GB | 113 s |
  | sim `fair_seconds` (switch) | 14.1 GB | 5.2 GB | 88 s |

  - **Memory no longer grows with the number of days.** The peak is set by the largest day (2.6 M rows); only the fit store grows, by ~25–100 MB a day.
  - **The biggest day alone** (11-10) peaked at 4.5 GB end to end, against 5.2 GB inside `book_grid` alone before the top-of-book reduction (11-06, a smaller day). `polymm fair` sits higher (6.9 GB) because pass 2 rereads and re-applies the biggest days; the next levers are category ids for the long text ids or building the grid per family.
- **Same results:**
  - Markouts `fair_oos` and sim `fair_sec` are equal to this morning's old-code outputs on all 5 days: same rows, same nulls, values within 1e-15 (sums instead of means in the Stoikov table).
  - The pooled score, ŵ, shrink and Stoikov pieces equal the all-at-once functions in new unit tests.
  - On real data, the old formulas applied to the stacked rows match the new tables. Scores at most 3e-13 relative, calibration 1e-16, ŵ 4e-16 (median gap 5e-8 from float32), shrink check ~1e-12; the written `fair.parquet` equals a recomputation.
  - The 1-hour EWMA warm-up differs from 6 hours of history by 0.0 on every ladder row of the first 2 hours of 11-07…11-10.
  - Per-day Fed Σp = 1 uses each day's market count. The old code used the count over all days; it was 5 on every day here, so there is no difference.
- **Rejected:**
  - Capping the training window now. It is not needed yet: the fit store is ~0.3 GB at 5 days. It is the next knob when the store reaches GBs, around 1–2 months of data.
  - Histogram medians: approximate.
  - Running the fair chain on the laptop at all, long term: see `docs/ARCHITECTURE.md` (research server by 12-05).
- **Ref:** `src/polymm/fair/walk.py`, `fair/run.py` (`run_fair`, `score_cells_day`, `calibration_cells`), `fair/score.py` (`score_cells`, `score_pooled`), `fair/blend.py` (`w_cells`, `abs_gaps`, `w_table_pooled`, `shrink_part`, `shrink_pooled`), `fair/models.py` (`stoikov_sums`, `stoikov_from_sums`, `fed_sums`, key-only joins), `fair/inputs.py` (`_tob_last_per_second`), `markouts/fair_oos.py`, `tests/test_fair.py` (3 new tests), `docs/ARCHITECTURE.md` §2; D-023 (fair value v1, walk-forward), D-024 (markouts fair_oos), D-032 (sim inputs)
- **Status:** active. Sim `fair_seconds` switch by the strategy session, due 11-14.

### D-036 · 2026-11-12 · Stay on BTC 15m and improve rung 3, starting with the quoting fair value; more markets wait for cloud storage
- **Decision:**
  - **Focus:** BTC 15m, with rung 3 as the base. It is the closest to break-even (−0.57 ± 0.79 USD per window on the test days) and needs only ~25 % of the fair-value-1 s-earlier oracle (+2.24) to turn positive; rung 1 needs 57 % of its +8.0.
  - **First step, the quoting fair value (lever 1a):**
    - update the book part on every book event instead of the 1 s grid;
    - fit a separate weight on BTC **changes** for the 0.25–1 s horizon, against the next book move (today's w is fitted on levels at 30 s);
    - rerun the oracles and the race; add oracle leads of 250 / 500 ms and a noisy oracle, to get P&L as a function of next-second R² and the break-even R²;
    - includes the sim `fair_seconds` switch to `walk_forward` (D-035).
  - **Then:** cheap rung-3 rules (no price-improving orders, stand aside when the book is 2 ¢ or wider, cancels before new orders), the cancel-latency sweep (`cx_lat_ms` 0 / 25 / 50 / 75 ms), then faster BTC sources (lever 1b: Binance perpetual futures, Coinbase, Chainlink; lead–lag study).
  - **More markets wait** until cloud storage and the research server exist (`docs/ARCHITECTURE.md`; set-up planned for the evening of 11-12): recording them is too much volume for the laptop and the VPS. When it starts:
    - per-market-type tests: lead–lag against the driver where one exists (crypto), markouts around events (sports goals, weather model runs, news);
    - the common screen: baseline maker net, markout signature, takers ahead of the driver, jumps per tick, rewards per capital, plus **participant mix** from trade wallets (maker concentration, taker toxicity by wallet; Data API wallet field to verify);
    - ETH / SOL 15m only as a transfer test of the BTC model.
  - **Other venues parked:** access from Austria is checked first; cross-venue prices may later serve as a fair-value source.
  - **Checkpoint and kill rule:** proposed, to be fixed by Yehor before the 1b results: continue BTC 15m only if rung 3 is positive on the lockbox days with a sane Sharpe after 1a and 1b; otherwise move to the market screen.
- **Why:**
  - D-034 puts 80 % of rung 1's loss (165 % of rung 3's net loss) on fills swept through while our fair value said the quote was fine.
  - Found 11-12: the simulator's fair value is the Polymarket book sampled once a second plus ~8 % of each BTC move (w median 0.078, 5–95 % 0.04–0.27; fitted on levels at 30 s, pulled toward 0 by the model's persistent level error). The mid moves 0.71 ¢ in the same second and 0.98 ¢ by the next per 1 ¢ model move. Part of "takers ~1 s ahead" may be our own lateness, so 1a is the cheapest test that can reorder every lever.
  - No crypto Up/Down market (any coin, any window) has a liquidity reward pool in the 11-12 snapshot (11,384 paying markets; crypto coin markets pay ~5 USD/day each, long-dated price levels), so other coins add no rewards.
  - Learning goal (D-005): build one market end to end before breadth.
- **Rejected:**
  - screening many markets now: data volume, and judging them before the tools are understood;
  - ETH / SOL 15m for rewards: none exist;
  - other venues now: access and per-venue infrastructure;
  - spending on latency or colocation before 1a: the speed oracles are zero or negative.
- **Ref:** `research/strategy_diagnosis.md`, Notion "Strategy breakdown — where we lose (BTC 15m, rung 1 & rung 3)", `docs/ARCHITECTURE.md`; D-005, D-023, D-029, D-032, D-034, D-035
- **Status:** active. Next: lever 1a.

### D-037 · 2026-11-12 · Queue step one token batch and one day at a time: per-day table sums, pooled by adding them
- **Decision:**
  - **Build each day in token batches.** Every probe reads only its own token's levels, trades, book and fair value, so `build_day` packs a day's YES tokens into batches of ≤ 10 M rows (level updates + top-of-book rows, counted first by a streaming pass) and runs load → probes → engine → markouts per batch. It no longer loads the whole day's ~40 M level updates and ~40 M book rows at once. Scans filter by token (trades, `linked_deltas`; same rows as before).
  - **Store each day's table sums once.** `reports/queue/<day>/sums/*.parquet`: per (group, cluster) n, W = Σw, S = Σwx for every mean table (`cluster_sums`), counts for stop mix, fills and resting ns for λ(δ), sums for capacity, plus the fill model's training rows (~110 k rows/day, 8 columns). They are computed from the lean probes in ≤ 400 k-row chunks.
  - **Pool by adding sums.** `pooled_mean` merges clusters across days (a Fed market spanning days stays one cluster), then mean = ΣS/ΣW and SE² = G/(G−1)·Σ_c(S_c − W_c·mean)²/W², the same CR0 formula as `grouped_mean`. The same post-processing runs after it (wide, back-of-queue penalty, x*, Gate verdict, λ fit, walk-forward fill model).
  - **`--reuse`** now also checks `sums_version` in `checks.json`; current probes with missing or old sums get only their sums recomputed.
  - **`pid`** is assigned after the batches in `make_probes`' block order, then decision time and token, so it no longer depends on sort ties. `sim` subsamples by `pid % 7`.
  - The table functions keep their signatures (sim and rewards import them); `agg=` selects all-at-once or sums.
- **Why:** this morning's refresh was killed at ~10 GB footprint on the 8 GB laptop while building one day (11-11). The whole Mac swapped for ~30 min (load 94). The build loaded a whole day of book data (string token ids, 3–4 sorted copies). Separately, the pooled step held every day's probes (3.8 M rows × 85 columns at 5 days, +~0.9 M/day) and took ~23 of yesterday's 37 min.
- **Measured (peak footprint, `/usr/bin/time -l`, 5 GB watchdog):**

  | run | before | after |
  |---|---|---|
  | build 11-06 (20.7 M level updates) | part of the 10 GB runs | 3.2 GB, 69 s, 5 batches |
  | build 11-10 (40.9 M level updates) | ~10 GB class, 386 s | 3.4 GB, 176 s, 9 batches |
  | pool 3 days (1.93 M probes) | 3.8 GB, 126 s | 1.7 GB, 100 s (incl. computing the sums) |
  | real refresh step, 6 days (5 days' sums + build 11-11) | killed at ~10 GB | 3.7 GB, 374 s |
  | rerun with every day cached (pooling only) | 37 min yesterday at 5 days | 1.0 GB, 2.7 s |

  The build peak is set by the batch budget, not by the day or the number of days. Sums are 2–4 MB per day.
- **Same results:**
  - New probes equal this morning's old-code probes (same inputs) on 11-06 (468,984) and 11-10 (921,812): every column bit-identical, no row missing on either side.
  - Q0 checks are identical except the touch-size match (±0.0001). It is now a proportional per-batch sample of the same 20 k instants.
  - Pooled tables (3 days) equal the old all-at-once code on all 22 tables within 9e-14 relative. x*, Gate A verdicts, λ fit and probe count are identical; fill-model coefficients differ by 0.0.
  - New unit tests: pooled = all-at-once on synthetic probes split into days and batches with clusters spanning days; Q0 parts add up over token batches.
  - `pid` matches the old one for 82 % of probes; the rest differ only in tie order.
- **Rejected:**
  - Categorical token ids alone: about halves the build, still grows with market count.
  - Histogram / t-digest quantiles for the matched lifetimes: exact concat is ~140 MB.
  - Running the queue step only on the research server now: planned (`docs/ARCHITECTURE.md`), but the laptop must survive until then.
- **Ref:** `src/polymm/queue/pool.py`, `queue/run.py` (`build_day`, `sums_in_chunks`, `_pid_order`), `queue/events.py` (`token_sizes`, `token_batches`, `check_parts`, `checks_from_parts`, `touch_parts`, `load_day(yes=)`), `queue/analysis.py` (`agg=`, `*_cells` / `*_table`, `gate_table` / `gate_verdict`, `fill_rows` / `fill_model_rows`), `markouts/stats.py` (`cluster_sums`, `merge_sums`, `pooled_mean`), `markouts/fills.py` (`linked_deltas` scan filter), `tests/test_queue.py` (2 new tests), `ops/daily_refresh.sh`; D-026, D-035
- **Status:** active. Next knob when the fill-model rows grow large (~months): cap the training window.

### D-038 · 2026-11-12 · The simulator's fair value moves on every book event; one decision per instant
- **Decision:**
  - **Fair value per event (lever 1a, first half).** The simulator's fair stream is stage 3's walk-forward value recomputed at every change of the YES touch (price or size on either side) and at every Binance mid change, instead of the 1 s grid plus Binance ticks only. Inside second k the fitted pieces are held — the weight w_k, the anchor offset off_k = EWMA(x_book − x_model), σ, τ, the known part of the settlement average — and the two observed inputs move the value as they arrive:
    `x(t) = x_book(t) + w_k · [x_model(S_t; k) + off_k − x_book(t)]`, `x_book(t) = logit(mid_t) + adj[spread bucket, imbalance bucket]` (the day's walk-forward Stoikov table).
    At t = k·1 s it is stage 3's number exactly (checked every day: max |Δp| 1e-13 on 11-10, 86,189 seconds). Ticks that leave the price unchanged are dropped. 11-10: 4.86 M touch changes + 271 k Binance ticks → 1.04 M fair ticks between the grid seconds (was 271 k); p99 tick move 1.67 ¢ (was 0.18 ¢: the book's own jumps now arrive as fair-value ticks). `fair_mode="sec"` keeps the old stream for A/B runs.
  - **One decision per instant (engine v2).** Market events sharing a receive timestamp (a book update and the fair tick it causes; the level updates of one message) are all applied before the strategy runs once on the final state. Before, a decision after the book update alone sent an order on a half-updated state and the 20 ms rate limiter then blocked the correction. `ENGINE_VERSION` is stored with every day's results; `--reuse` only takes stored days from the same engine and fair mode.
  - **Attribution** marks a fill at the fair value just before the taker order's start (t_pre − 1 ns): with a fair value that moves on every book update, the update caused by the taker's own first trade shares the order's stamp.
  - **`fair_seconds` on the walk-forward helper** (D-035, the sim's missing switch): 6 days in 113 s, ~1 GB, values equal to the stacked fit within 2e-16. It also writes each day's Stoikov table (`<day>/stoikov.parquet`) and the anchor / book columns the event stream needs.
  - **New oracle `btc_lead`** (127 / 250 / 500 / 1000 ms): only the BTC input is known earlier, the book stays at its true time — the ceiling for a faster or better BTC signal alone. `fair_lead` shifts the whole stream, book ticks included, so it also "knows" the next second of order flow.
  - The sim's book stream drops mid / micro after loading (nothing reads them; ~1.3 GB a day).
- **Results (rungs 1 and 3, 44 settings, walk-forward selection, matched cancels, 75 ms; 11-07…11-10 test = 355 windows, 11-11 lockbox = 96; USD per window):**

  | run | rung 3 test | rung 3 lockbox | rung 1 test | rung 1 lockbox |
  |---|---|---|---|---|
  | old (1 s grid + Binance ticks, engine v1; `reports/sim`) | −0.62 ± 0.78 | −3.39 ± 1.36 | −4.47 ± 1.14 | −5.02 ± 2.24 |
  | same stream, engine v2 (`reports/sim_sec`) | −0.45 ± 0.85 | −3.28 ± 1.35 | −5.18 ± 1.18 | −5.05 ± 2.26 |
  | **event stream, engine v2** (`reports/sim_ev`) | **+0.78 ± 0.48** | **+0.84 ± 1.04** | −2.07 ± 0.90 | −2.55 ± 1.46 |
  | paired gain, event − same engine | +1.23 ± 0.92 | +4.12 ± 1.45 | +3.11 ± 0.86 | +2.50 ± 2.01 |

  - Rung 3 per filled share (test): ① 2.61 → 0.96 ¢, ② −4.13 → −1.51 ¢, ③ +0.82 → +2.24 ¢; fills 4,966 → 1,701, shares 37.8 k → 14.3 k. The strategy stands aside more (the book's own jumps now trigger the jump guard) and the fills it keeps are less toxic. Every one of the 44 settings gains on the pass-1 days (+0.3 … +5.5); 23 of 36 rung-3 settings are positive in sample (0 before).
  - By day, rung 3 (event / same engine): 11-07 +1.68 / −0.97 · 11-08 +1.27 / −0.18 · 11-09 −0.30 / −0.53 · 11-10 +0.74 / −0.27 · 11-11 +0.84 / −3.28.
  - Fill-model band, rung 3 on the event stream: all four cancel models positive on test (+0.53 … +0.78) and lockbox (+0.36 … +0.93).
  - Latency now matters, monotonically (rung 3, test): 0 ms +1.20, 30 ms +1.17, 75 ms +0.78, 128 ms +0.24, 300 ms −0.65, 1 s −1.84 (on the old stream the curve was flat −0.4 … −0.8 up to 128 ms).
  - Checks: whole-second reproduction ≤ 4e-12 on every day; identity ≤ 4e-15; stage-5 probe reproduction exact under all three models; do-nothing 0 fills; a noisy fair value is worse (rung 3 +0.78 → −0.21 / −0.23); no delay violation.
  - **Gate B still FAIL** for rung 3, now narrowly: pessimistic 95 % lower bound −0.18 per window (criterion > 0), lockbox pessimistic mean positive ✓, plateau ✓ (4 of 6 neighbours within 1 SE), deflated Sharpe 0.005 (per-window Sharpe 0.087 against 0.22 expected from the best of 44 trials). Windows needed to tell the mean from zero: 526 (we have 355).
  - **Oracles on the event stream** (`reports/sim_diag_ev`, rung 3, all 5 days = 451 windows, base +0.79 per window; gain vs base ± paired SE):
    - BTC known earlier, book at its true time (`btc_lead`): 127 ms +0.04 ± 0.10 · 250 ms +0.04 ± 0.16 · 500 ms +0.21 ± 0.17 · 1 s −0.10 ± 0.22. **A faster or better BTC input alone is worth ≈ 0–0.2 per window now**; this bounds the second half of lever 1a (fast BTC weight).
    - Whole stream earlier (`fair_lead`, = knowing the next order flow): 127 ms −0.04 ± 0.35; 1 s +0.65 ± 0.48 (was +2.24 ± 0.65 on the old stream → ~70 % of "takers 1 s ahead" was our own lateness); 5 s +5.84 ± 0.81; 60 s +32.9 ± 1.2.
    - Execution levers: zero latency +0.31 ± 0.41 · colocated +0.53 ± 0.54 · front of queue +0.14 ± 0.71 · instant cancels −0.34 ± 0.33 (was +0.55 ± 0.27). None distinguishable from zero at 451 windows.
    - `all` (0 ms + fair 1 s ahead + front of queue) +4.83 ± 1.01 (was +6.21 ± 0.88): the event stream took ≈ 1.4 of the old 6.2 ceiling; what remains needs order-flow prediction ≥ 1 s ahead combined with execution, not a better BTC model.
    - Fill anatomy, rung 3: swept-through fills 1,837 → 464 (46 % → 22 % of shares), cancel-in-flight fills now 56 % of shares and net +1.84 ¢ (was −3.98 ¢), fills at our level net +5.68 ¢. Markout curve of our fills 0.96 ¢ at 0 → −1.06 at 1 s → −1.37 at 5 s → −0.69 at 60 s (was 2.86 → −1.05 → −1.92 → −1.65): less spread shown, far less given back.
    - Race after fair jumps: 34.5 k → 56.8 k jumps (book jumps now count), takers within 75 ms 6.8 % → 15.1 %, pre-empted 34.9 % → 28.6 % (control 14.5 % → 11.4 %).
- **Why:**
  - D-036's hypothesis held: a large part of "takers ~1 s ahead" was the simulator's own fair value being up to a second behind the book it quotes into. Removing that lateness costs nothing live (the live engine sees every book update anyway), so it was the first lever to pull.
  - The same engine must run both streams, or the A/B is confounded: the one-decision-per-instant change alone moved rung 3 by +0.17 (test) and rung 1 by −0.70, within noise but not zero.
  - The lockbox gain (+4.1 ± 1.45) is larger than the test gain (+1.2 ± 0.9): 11-11 was the day the old stream lost most; one day is one day.
  - Attribution at t_pre − 1 ns: otherwise the taker's own first trade would be counted as "information we had".
  - The oracles move the priority list: cancel speed and latency are no longer where rung 3's money is (instant cancels ≤ 0, zero latency +0.3 ± 0.4), and a fast BTC-change weight is capped near +0.2 by `btc_lead_500ms`, so the second half of 1a drops behind a model of the book's own next few seconds (order-flow / next-move signal); rung 1 is still a speed game (stream 127 ms ahead +2.0, instant cancels +2.4, colocation +4.1), which is why it stays parked.
- **Rejected / deferred:**
  - a separate fast weight on BTC changes (the second half of 1a): deprioritised by the `btc_lead` ceiling (≤ +0.2); the next-second R² / noisy-oracle test comes first, on the book's next move;
  - CLI flags for `fair_mode` / `rungs`: `cli.py` is being edited by the queue session (D-037, uncommitted); the sim's default is now the event stream, so `polymm sim` and the daily refresh pick it up without a flag (the refresh rebuilds every day once, since stored days carry the old tags);
  - rung 2 / 4 / 0 reruns: unchanged code, rerun by the next refresh.
- **Ref:** `src/polymm/sim/inputs.py` (`fair_seconds`, `fair_ticks`, `book_events`, `refair`), `sim/engine.py` (`ENGINE_VERSION`, one decision per instant), `sim/attrib.py`, `sim/run.py` (`fair_mode`, `rungs`, reuse tags), `sim/diagnose.py` (`btc_lead_*`), `tests/test_sim.py` (3 new tests); `reports/sim_sec/`, `reports/sim_ev/`, `reports/sim_diag_ev/`; D-032, D-034, D-035, D-036
- **Status:** active.

### D-039 · 2026-11-13 · Market-making edge is counted without inventory: the benchmark to beat is ①+②+④ under the pessimistic fill model
- **Decision:** a strategy's market-making edge is ① spread + ② adverse selection at 60 s + ④ rebate/rewards, per window, under the **pessimistic** fill model; ③ inventory is reported beside it but does not count as edge. The headline everywhere (Notion, dashboard, decisions) states this number first; totals with ③ are labelled as such.
- **Benchmark to beat (rung 3, per-event fair value D-038, walk-forward settings, 10-share quotes, 75 ms; USD per 15-minute window):**
  - test 2026-11-07 → 11-10, 355 windows: **−0.18 ± 0.21** (95 % −0.60 … +0.24); per filled share ① +0.93 ¢, ② −1.68 ¢, ④ +0.25 ¢, net −0.49 ¢. Other fill models −0.10 (optimistic) … −0.21 (proportional).
  - lockbox 2026-11-11, 96 windows: **−0.47 ± 0.74**; net −1.15 ¢ per share.
  - beaten when the pessimistic test-day 95 % lower bound is above zero and the pessimistic lockbox mean is positive.
- **Why:** D-038's positive rung-3 totals (+0.68 pessimistic, +0.78 matched) come entirely from ③ (+0.90 ± 0.41 per window, matched: drift after the 60 s mark +0.57 ± 0.35, the leftover position at resolution +0.33 ± 0.17; ③a + ③b = ③ within 1e-14). Inventory P&L does not scale with volume (it scales with risk held), has fat tails (83 % of windows go into a 0/1 resolution holding about 19 shares; the leftover was on the winning side 53 % of the time against 52 % implied by the fair value one minute before the end, i.e. no skill shown), and is not a strategy we can trade now. ① + ② + ④ is the part a market maker controls through quoting and the part that grows with volume.
- **Rejected / deferred:** counting ③a (drift after 60 s) as edge: only if the markout curve past 60 s (120 s / 300 s / window end, by fill type and day) shows a repeatable recovery out of sample; adding ①+②+④ as a fifth Gate B criterion in `sim/run.py`: next time the gate code is touched (the gate today runs on totals, which this decision overrides for reporting).
- **Ref:** `src/polymm/dashboard.py` (`mm_benchmark`, kpis `mm_*`), dashboard card "Benchmark to beat" in section "Fair value A/B", Notion project page "Benchmark to beat"; `reports/sim_ev/<day>/band_windows.parquet`, `reports/sim_diag_ev/fills.parquet`; D-024 (τ = 60 s), D-032, D-038
- **Status:** active.

### D-040 · 2026-11-13 · Fair-value target: the expected reference price at a term structure of horizons, in log-odds
- **Decision:** the fair value we research and model is a forecast curve, not a single number:
  $$\hat{x}_t(h) = \mathbb{E}\left[x^{\text{ref}}_{t+h} \mid \mathcal{F}_t\right], \qquad h \in \{0.1, 0.25, 0.5, 1, 2, 5, 30, 60\}\ \text{s}$$
  - in log-odds, on our receive clock, updated on every event;
  - $x^{\text{ref}}$ (mid, microprice or event-time mid) is chosen empirically: whichever best explains our fills' markouts;
  - the **quoting** fair value is $\hat{x}_t(h_{\text{rest}})$, $h_{\text{rest}} \approx$ order latency + expected resting time (expected 0.5–2 s on BTC 15m), chosen by walk-forward simulator P&L; it may be a weighted mix of horizons and depend on the state;
  - the short end (≤ 0.25 s) sets urgency (cancel/replace); orders move only when ≥ 1 tick off or crossed by the fair value; cancels before new orders;
  - the long end is checked against resolution (Brier, favourite–longshot bias);
  - work order: nowcast (where the market will converge given what is already known: BTC venues, book state) first, then forecast (new information in $(t, t+h]$).
- **Why:** the expected markout of a fill at price $P$ is $s(\hat{x}_t(\tau) - P)$, so this is exactly what quoting needs; the conditional mean minimises squared error and serves every later use (quoting, cancels, markouts, simulator, live engine) without a new target for each; Stoikov's microprice and Hasbrouck's efficient price are special cases. A true fair value $\mathbb{E}[V_T \mid \mathcal{F}_t]$ is a martingale and cannot be predicted; what we can predict is the market's convergence to it.
- **Rejected / deferred:** a pick-off / crossing-probability target (too specialised before the fair value is good; parked); a single-horizon fair value (D-023 fitted at 30 s, the simulator needs ~1 s).
- **Ref:** Notion "📁 Fair value — research" (definition page, mind-map breakdown); D-023, D-036, D-038, D-039
- **Status:** active. Next: research plan (one hypothesis per mind-map node).

### D-041 · 2026-11-13 · Pause recording of the BTC daily ladder and the Fed December markets
- **Decision:** `config.yaml` families get `enabled:` (default true); `btc_daily_ladder` and `fed_dec_2026` are set to `enabled: false` from 2026-11-13. A paused family gets no Gamma lookups, no WebSocket connection and no rows; its rule stays and switching it back on needs only the flag. Their history (2026-11-05 … 11-13) stays in the store, so every earlier result can be rebuilt; the pipeline steps already skip families with no rows on a day, and sim's Fed rung 5 now returns nothing on a day without Fed books.
- **Why:** the research is on BTC 15m only (D-036, D-040). Measured on 2026-11-12 10–14 UTC, the two families were 28 % of `book_events` rows (ladder 26 %, Fed 2 %) and 75 % of top-of-book rows; the ladder is also ~80 % of `polymm fair`'s grid memory (ARCHITECTURE §1). Pausing them saves disk, memory and one WebSocket connection without losing the code.
- **Rejected / deferred:** rewriting the past files to move ladder/Fed rows into a separate archive: the rows are interleaved with BTC 15m in the same hourly files, the files are already compressed (Parquet zstd; raw zstd-12 at 9.4×, zstd-19 would gain only ~25 %), and rewritten files would collide with the nightly rsync; they go to the cold tier of the bucket with everything else (ARCHITECTURE step 2).
- **Ref:** `config.yaml`, `src/polymm/config.py` (`Family.enabled`, `Config.active_families`), `universe.py`, `recorder.py`, `sim/run.py` (`fed_rung`), `tests/test_recorder.py`; D-022, D-036
- **Status:** active.

### D-042 · 2026-11-13 · External feeds pipeline: record raw on the VPS, parse once a day, upload every hour to the bucket
- **Decision:**
  - **Bucket.** Hetzner Object Storage `polymm-data-7k3q` (fsn1, private, same datacenter as the VPS) is the one permanent store; the VPS keeps a buffer (7 days of the Polymarket layers until the laptop pull moves to the bucket, 3 days of the feeds layer); the laptop keeps copies of what it works on. No research server for now (budget): heavy jobs rent a Hetzner Cloud server by the hour and delete it (CCX43 64 GB €0.38/h), after Claude flags the job's expected peak and cost (memory rule).
  - **Feeds** (`src/polymm/feeds`, `polymm-feeds record`, systemd `polymm-feeds`): one process beside the Polymarket recorder, 12 WebSocket connections, raw frames only (`data/feeds/raw/<feed>/dt=/hour=/*.jsonl.zst`, the main recorder's line format, our receive stamp first), plus REST polls in the same stream (Binance depth snapshots every 10 min and on every reconnect, Deribit's all-options summary every 60 s). What is recorded, by venue: Binance perp best bid/ask (its own connection), full diff book, aggregated trades, mark/index/funding, liquidations; Binance spot full diff book; Coinbase BTC-USD ticker + 50 ms book changes + heartbeat, USDT-USD ticker; OKX perp best bid/ask (10 ms), trades, liquidations (all swaps), funding; Bybit perp 50-level book, trades, all liquidations, ticker (OI, funding); Hyperliquid BTC best bid/ask, trades, book, asset context; Deribit DVOL, every option's mark IV, option trades, all-options summary (OI, IV, volume: the GEX inputs); PolyBolt Chainlink BTC/USD, its 60 s TWAP (the settlement series) and Pyth; legacy RTDS Chainlink (parallel check) and Polymarket activity trades with `proxyWallet`, kept only for `btc-updown-15m` events. Everything else that the venues offer was measured and left out as a duplicate (top-N snapshots inside a full book, `matches` inside Coinbase's ticker, Polymarket's copy of Binance) or as low value now (Deribit perp, OKX spot).
  - **Daily parse** (`polymm-feeds parse`, 00:20 UTC): yesterday's raw → 28 typed Parquet tables (`data/feeds/tables/<table>/dt=/hour=/part-<feed>.parquet`), hour by hour (flat memory), every table with `ts_recv` and the venue's own `ts_venue` in ns, `parser_version` in the file metadata (a day is re-parsed when the parser changes), and `data/feeds/checks/dt=/checks.{json,md}`: lines, rows, parse errors, reconnects, sequence gaps (Binance `pu`/`U` chains, Bybit `u`, OKX `seqId`, Coinbase heartbeat), staleness `ts_recv − ts_venue` p50/p99 per table.
  - **Hourly upload** (`polymm-feeds upload`, :06): every closed hour of every layer (`raw/ events/ spot/ reference/ backfill/ feeds/`) to the bucket at the same path, verified by size after each put, recorded in a per-partition `.uploaded.json` (size, sha256, etag); the bucket is listed once per partition so a second machine (the laptop's copy) never sends a file twice; uploaded feeds partitions older than 3 days are deleted on the VPS. `polymm-feeds fetch --prefix …` brings tables back to a laptop; `ops/nightly_pull.sh` excludes `feeds/`.
  - **Macro calendar** (`polymm/feeds/macro_calendar.csv`, `load_calendar()`): CPI, NFP, PCE, GDP, FOMC through 2027 from the BLS, BEA and Fed schedules (read 2026-11-13), in local time with the tz, converted in code; weekly claims and Deribit expiries by rule.
  - **Deploy:** `ops/deploy.sh` ships `git archive HEAD` (never the working tree, which other chats keep edited); `sync` mode updates the environment without restarting the Polymarket recorder; `ops/install_feeds_units.sh` installs the feeds service and the two timers. Secrets (`~/.config/polymm/s3.env`, `polybolt.env`) are written by Yehor over ssh, never through a chat or the repo. The PolyBolt credentials belong to a throwaway wallet that never holds funds (`ops/polybolt_creds.py`, key in the laptop's Keychain).
- **Why:** the fair-value research (D-040) needs the BTC price discovery venues, the settlement source and the option market on our own clock, and none of it can be bought later (DATA_PLAN §6). Raw-first because a parser bug then costs a re-parse, not data; once a day because the checks need whole hours and because tables built once are read many times. The bucket because the VPS volume (67 GB free) holds a week at most and the laptop (57 GB free) less; object storage at ~€6.5/TB-month is the cheap part, compute is rented when needed.
- **Measured (2026-11-13):** 600 s sample of every candidate stream, calibrated on stored Binance spot: the chosen set is ~105 GB/month raw (Binance perp bbo 30, perp book 28, Coinbase 17, Bybit 10, spot book 6.5, OKX 4, Deribit 4.5, Hyperliquid 1.5, Polymarket feeds ~2), ~365 GB/month stored with the daily tables and the Polymarket layers. First VPS health line: 12 connections, ~55 k messages/minute, queue peak 218. On the laptop a shared Binance connection delayed the best bid/ask by 630 ms at the median; split onto its own connection it is 290 ms on the laptop's Wi-Fi, the VPS number is in `checks.md`. Polymarket geoblocks the VPS (DE) for trading but PolyBolt streams to it; the laptop (AT) is not blocked.
- **Rejected / deferred:** a permanent research server (AX41 €59/month) until a job needs it; recording ETH/SOL perps (test lead–lag on Binance's free history first); parsing in the recorder; rsync/rclone for the upload (one client, in the repo, also fetches); Polymarket's email-account wallet for the API key (keys that could one day move money stay off servers).
- **Ref:** `src/polymm/feeds/{spec,recorder,parsers,parse,upload,calendar,__main__}.py`, `macro_calendar.csv`, `ops/polymm-feeds*.{service,timer}`, `ops/install_feeds_units.sh`, `ops/deploy.sh`, `ops/polybolt_creds.py`, `ops/feed_sample.py`, `tests/test_feeds.py`, `docs/DATA_PLAN.md` §6; D-030, D-035, D-040, D-041
- **Status:** active. Recording since 2026-11-13 21:07 UTC.

### D-043 · 2026-11-14 · Compute by the hour: `ops/burst.sh`, no research server
- **Decision:** heavy jobs run on a Hetzner Cloud server created from the laptop and deleted after use (`ops/burst.sh up | fetch | run | bg | pull | down | job`), in its own Hetzner project `polymm-burst` with its own API token (`~/.config/polymm/hcloud.env`, mode 600). Default type CCX43 (16 dedicated vCPU, 64 GB, 360 GB NVMe, fsn1 = the bucket's region, €0.38/h); code is `git archive HEAD` (same rule as D-042), data is fetched from the bucket, results are rsynced back into `reports/`. Every server carries a cloud-init timer that deletes it through the API after `--ttl` hours (default 8) so a forgotten box cannot run up a bill; `down` and `status` print hours × price. The laptop keeps interactive work on slices (one day, one feed, a few columns); the daily refresh and anything across days or on the full book go to the burst server. A permanent research server is rented only when burst hours exceed ~60 h/month, where €0.38/h meets a 16 GB machine at ~€25/month.
- **Why:** the 8 GB laptop swaps on the morning refresh (steps of 4–7 GB) and cannot hold one day of the new feeds (a day of Binance perp best bid/ask is ~3 GB in memory, the full book ~6 GB; D-042 §6). Budget is tight and the research is uncertain, so compute is bought per question: a nightly refresh is ~20 min ≈ €0.15, a research run an hour or two ≈ €0.40–0.80, nothing when idle. The separate project keeps the token's blast radius to burst servers; the VPS and the bucket live in the other project.
- **Measured (dry run 2026-11-14):** create + cloud-init + code + `uv sync` in 68 s; fetch 21 MB from the bucket; parse a day of PolyBolt 0.1 s; a perp-bbo hour (1.8 M rows) reads into 117 MB; TTL timer armed; delete in 10 s; cost of the test €0.38 (one started hour).
- **Rejected:** a permanent AX41 (€59/month idle 23 h/day); running the refresh on the VPS (4 GB, and the recorder must never share memory with a research job); self-delete by `shutdown` (a powered-off server is still billed).
- **Ref:** `ops/burst.sh`, `docs/DATA_PLAN.md` §6.2; D-035, D-037, D-042
- **Status:** active.

### D-044 · 2026-11-15 · S0 of the nowcast: one 100 ms receive clock, clean windows and staleness per source; the parse streams
- **Decision:**
  - **`grid_100ms`** (`polymm-feeds grid`, also run by the daily parse): per hour, 36 000 rows at 100 ms on our receive clock; row $t$ holds for every top-of-book source the last update whose receive stamp is $\le t$, with that stamp (age $= t - $ `ts_recv`) and the venue's stamp (staleness $=$ `ts_recv` $-$ `ts_venue`) kept, plus bid/ask/sizes/microprice. Sources: Binance perp and spot best bid/ask, OKX, Bybit (ticker deltas forward-filled), Coinbase BTC-USD, Hyperliquid, the four reference prices (PolyBolt Chainlink, its 60 s TWAP, Pyth, RTDS Chainlink; connection snapshots dropped), Coinbase USDT-USD, and the Polymarket BTC 15m "Up" top of book of the window that contains $t$ (never carried into the next window; sizes are not in that event). An hour's first rows take their state from the previous hour's last grid row. Nothing is interpolated: a quiet source shows its last quote and a growing age.
  - **`feeds_clean_windows`** (per day): per source, $[t_0, t_1)$ intervals marked clean or closed with a reason: `reconnect` (marker until 2 s after the first new frame), `silence` (a gap longer than the source's normal rate allows, 5 s for the venues, 10 s for the once-a-second references, including the hour's edges), `seq` (a sequence number going backwards or skipping closes the interval between the two frames), `stale` (a 1 s bucket whose median staleness is above the source's band), `no_data`, `short` (< 10 s). Every test of the nowcast plan runs on the intersection of the clean windows of the sources it uses.
  - **`feeds_staleness`** (per day): per source × hour, $n$, mean, min, max, share negative and the quantiles 1/5/25/50/75/95/99 of `ts_recv − ts_venue`: the priors of the lag $\ell_i$ and the input of its time-of-day shape.
  - **Parse streams in chunks** (`parse.py`): rows go to a `ParquetWriter` every 200 000 lines, staleness is kept as a float32 per row, sequence checks keep their state across chunks; an hour that is still open (end + 5 min > now) is skipped, never half-parsed.
- **Why:** the lead–lag the plan is after is 50–300 ms, so the joint clock has to be finer than a second (Epps effect) but not so fine that the quiet sources are all repeats (100 ms: 864 000 rows a day, ~100 MB). Receive-clock rows with the stamps kept are the only honest input to "what did we know at $t$": a model that reads the grid sees exactly the staleness and the silences the live engine will see. Clean windows are declared once, by rule, in the data layer, so no analysis chooses its own sample. The parse change is forced: the VPS (4 GB, two recorders beside it) OOM-killed the 2026-11-14 parse at a 2 GB peak on the third hour of Binance best bid/ask (1.2 M lines held as tuples, then copied into a table); a writer per chunk keeps the peak flat whatever the hour.
- **Ref:** `src/polymm/feeds/{grid,parse,__main__}.py`, `tests/test_feeds.py`, `research/s0_grid.md` (the S0 report); plan: Notion "Nowcast A1.1 — research plan" S0; D-035 (the 1 s Polymarket grid this generalises), D-042, D-043
- **Status:** active.

### D-045 · 2026-11-15 · Participant study: BTC 15m makers by wallet; the edge exists, it is in term ②, and it persists
- **Decision:** wallet-level fills come from the Data API (`/v2/trades`, `taker_only=false` for every row of a match, `taker_only=true` for the taker row; maker = all rows minus the taker row), stored per market in `data/backfill/wallet_trades/` (892 markets, 2.5 M rows, 106 MB, ~4 min). Each maker's own row is priced against the stage 4 book (pre-trade mid, mid 1 / 5 / 60 s later), so no simulator or fill model is involved. Ranked: wallets with ≥ 200 maker fills; style from one-sidedness $|\sum s\,q| / \sum q$ per 15-min window (two-sided < 0.3, one-sided ≥ 0.7). Our own `poly_activity` feed is not the source: it starts 2026-11-13 21:07 and misses 1–3 % of trades.
- **Why:** the average maker nets ~0 (stage 4), which cannot tell "nobody has an edge" from "a few win and the rest pay". The fills of other wallets are public and need no model, so this is the cheapest test of whether BTC 15m is winnable before building more of our own quoting.
- **Measured (2026-11-06 → 11-14, 685 100 prints, 1.27 M maker fills, 2 824 maker wallets, 398 ranked = 70 % of maker volume; ¢ per share before rebates):**
  - all makers: spread earned 0.84, adverse selection at 60 s 0.79, net +0.05 (1 s: −0.06); estimated rebate +0.22. Winners +64.4 k USD, losers −65.8 k USD at 60 s over 9 days.
  - by style: two-sided (92 wallets, 49 % of maker volume) +0.16 at 1 s and 60 s, +17.3 k USD + ~24.4 k rebate; one-sided (157, 17 %) −0.50, −18.7 k USD; mixed (91, 28 %) 0.00.
  - top two-sided makers earn 0.2–1.0 ¢ per share with adverse selection of −0.3 to 0.5 ¢ against the market's 0.79, at similar spread (0.6–1.1 ¢); the largest (`0x7e53…a456`, 3.4 % of volume, fixed 128-share clips) +0.44 ¢ [0.25, 0.62], up on 9 of 9 days, +3.3 k USD + ~1.8 k rebate.
  - winners vs losers among two-sided makers (95 % interval above / below 0): same spread at the fill (1.22 vs 1.33 ¢, 87 % vs 84 % of volume at a 1 ¢ book), less spread captured (0.76 vs 0.98 ¢), but adverse selection 0.45 vs 2.07 ¢ already at 1 s and 0.28 vs 2.72 ¢ at 60 s; winners stay positive in every phase of the window including the last 2 minutes (+0.45 ¢, where losers lose 4.97 ¢) and trade more there (12 % vs 7 % of volume).
  - persistence (rank on 11-06…10, check on 11-11…14): all wallets Spearman 0.31, the bottom 10 revert (7 of 10 positive later: one-sided luck); two-sided only Spearman 0.42, the top 10 stay positive 10 of 10 (7.5 k → 6.3 k USD).
  - check: summed over makers, every day reproduces the stage 4 average within 0.01 ¢; maker sizes add up to the print in 100 % of matches; 99.95 % of prints found in the API.
- **Consequence:** BTC 15m is winnable for makers, and the winners differ from the average in **adverse selection, not spread**: the next work on our side is term ② (fair value, cancels, when to quote), measured against these wallets' fills as a benchmark.
- **Limits:** 9 days; mid as the reference; intervals resample 15-min markets, not days; rebates estimated from the fee schedule; liquidity rewards and hedges elsewhere invisible; one firm may run several wallets.
- **Ref:** `src/polymm/participants/{download,makers,report,__main__}.py`, `tests/test_participants.py`, `reports/participants/{summary.md,wallets.parquet,maker_fills.parquet,checks.json}`; D-024 (stage 4 markouts), D-039
- **Status:** active.

### D-046 · 2026-11-16 · Lead–lag and the filter's lags on venue timestamps; our receive clock only for "what we knew" and pipe health
- **Decision:** every lead–lag estimate (S2) and the filter's per-source lag $\ell_i$ (S1) are measured on each source's own timestamp (`ts_venue`; for oracles `ts_price`, the second the value is for). The 100 ms receive grid (`grid_100ms`, D-044) stays the tool for backtests of what we knew at $t$, and staleness = receive − venue stays a diagnostic of our pipe. Our delivery delay per source (p50 from `feeds_staleness`) is added back as a known constant only at the engine stage. A source without a venue timestamp (Binance spot `bookTicker`) gets no venue-clock lead–lag; use the perp or its trade stream. Server placement (Tokyo listener, engine next to Polymarket) is parked until S2 says how large the exploitable lead is.
- **Why:** lead–lag is a property of the venues, the same for every participant wherever they sit; on our clock it is shifted by our delivery delay and can be faked or hidden by it. Measured (`research/s0/leadlag_clocks.csv`, 11-13 → 11-15): Chainlink trails Binance perp 0.8–1.0 s on the venue clock but 1.9–2.2 s on ours (its feed reaches us 1.03 s later than Binance's); the two Chainlink copies disagree on our clock (1.9 vs 2.3 s) and agree on the venue clock; Coinbase looked in sync on our clock and is 100 ms behind at the source; lag-0 correlation of OKX and Bybit rises from 0.64/0.49 to 0.72/0.69 once our delivery jitter is removed.
- **Caveat carried into S2:** venue clocks are only as good as their sync (minimum staleness 113–119 ms for the Asian venues fits the distance, so roughly ±10 ms); a lead of a few ms between Binance, OKX and Bybit (OKX/Bybit slightly earlier on all three days) is inside that and must be reported with it. Venue stamps also differ in meaning (match vs push time).
- **Ref:** `src/polymm/feeds/s0_report.py` (`leadlag_clocks`, `_venue_series`), `research/s0_grid.md` §8, `src/polymm/dashboard.py` (`s0_leadlag` = venue rows); D-044
- **Status:** active.

### D-047 · 2026-11-16 · Binance spot best bid/ask gets a reconstructed venue time from the depth stream's update IDs
- **Decision:** the spot `bookTicker` stream has an update ID but no timestamp. In `grid_100ms` its `bn_spot_ts_venue` is now reconstructed from the spot `depth@100ms` messages we already record (`binance_depth`, market `spot`): find the message whose ID range $[U_i, u_i]$ holds the quote's ID $q$, and place it by its position in that range, $t(q) = E_{i-1} + \frac{q - U_i + 1}{u_i - U_i + 1}(E_i - E_{i-1})$. When the previous message is missing (a gap in the IDs or the first of the hour without the previous hour), $E_{i-1} = E_i - 100$ ms; an ID outside every message gets no venue time. With a stamp, spot also gets the perps' stale rule (700 ms) and a staleness row.
- **Why:** venue-time lead–lag (D-046) needs a venue time for every source, and Binance spot is a main price-discovery venue. Trades were the other route but cover only part of the book changes (415 k trades vs 934 k quote updates in 11-15 09:00) and carry no book ID, so linking them is guesswork. Tested on the perp, where every quote has a true time (11-15 09:00, 2.6 M quotes): median error +0.8 ms, mean |error| 9 ms, 90 % within −26…+19 ms; the message's own E is +52 ms biased; receive time minus a typical delay is as good on a calm hour but inherits every backlog of our recorder, the ID method uses only Binance's numbers. On spot 98.6 % of quotes get a time; implied delivery delay p50 129 ms, p99 210 ms, never negative (perp p50 133 ms, same exchange).
- **Limits:** ±10–25 ms, on top of the ±10 ms between venues' clocks (D-046); spot vs perp share Binance's clock, so there only the reconstruction error counts. Binance's SBE `bestBidAsk` stream carries the event time natively (needs an API key, culls stale events under load): the clean fix if spot leads turn out to matter at that resolution.
- **Ref:** `src/polymm/feeds/grid.py` (`spot_venue_times`, `_spot_depth_msgs`, `RULES["bn_spot"]`), `tests/test_feeds.py::test_spot_venue_times_from_depth_ids`; D-044, D-046
- **Status:** active.

### D-048 · 2026-11-16 · S1 price discovery: three instruments on venue time; no single leader; the Polymarket book's half-response is 400 ms
- **Decision:** S1 of the nowcast plan is measured with three instruments, all on each venue's own timestamp (D-046), by one command, `polymm-feeds s1 --days …` (`src/polymm/feeds/s1_discovery.py`, ~3 min on the laptop for 51 hours):
  - **Hayashi–Yoshida** lead–lag on raw mid changes, ±1.5 s at 10 ms (±5 s for the Polymarket mid), on 8 selected hours (two days × Asian active, quiet, US open, late); $\rho$ normalised by the 1 s realized variances, because tick RV understates variance when 100 ms returns are positively autocorrelated (S0) and gave $\rho$ > 1; lead–lag ratio on a symmetric window; the Polymarket series is cut at every 15-minute roll (first 30 s and last 60 s of each window left out).
  - **VECM** with known cointegrating vectors (log-mid gaps to the perp) on the 100 ms venue grid, 10 lags, per hour from sufficient statistics that add into days and regimes (session, σ tercile); Hasbrouck information share as bounds over all 720 orderings plus their average (which sums to 1), Gonzalo–Granger component share; the same on a 20 ms tick clock (25 lags) on the 8 HY hours. Putniņš's ILS is computed but not used: it needs IS pinned down and the bounds are 0.03–0.86 wide.
  - **Response curves:** mean signed path of every venue and of the Polymarket 15m Up mid from −1 s to +5 s after a ≥ 1 bp move in one 100 ms bin, SE across hours (hours, not events, are the independent units).
- **Result (11-13 21:00 → 11-15, weekend only):** Binance perp, OKX perp and Bybit perp are co-leaders, simultaneous within ±20 ms (the clocks' precision); OKX/Bybit move a quarter of a perp jump in the second before it. Spot follows by ~25 ms, Coinbase by 80 ms in every hour (70–90), Hyperliquid by 230–570 ms. IS averaged over orderings at 100 ms: Bybit 0.32, OKX 0.26, perp 0.25, spot 0.10, Coinbase 0.06, Hyperliquid 0.002; at 20 ms Bybit falls to 0.04 (its ticker is a 100 ms snapshot) and Coinbase to 0.02. Coinbase's share rises outside Asian hours (0.03 → 0.09–0.12), its lag does not. Same leading group and follower order on all three days. **The Polymarket book shows half its response to a ≥ 1 bp perp move after 400 ms (each day; per hour IQR 300–500 ms), 80 % after 900 ms, 1.45 ¢ per bp at 5 s;** our perp feed arrives at 133 ms with ~15 % of the response in, so the speed window is ~270 ms before the order path. No sign that the book leads the perp.
- **Hypotheses (plan S1):** perp leads by 50–300 ms with > 50 % share: rejected (co-leader, never > 0.5); Coinbase rises in US hours: share yes, speed no; OKX/Bybit follow: rejected for OKX, Bybit follows only through its 100 ms feed; Hyperliquid lags: confirmed; order stable: confirmed.
- **Proposed venue set for S4 (Yehor's checkpoint, open):** Binance perp + OKX perp as leaders; Coinbase as a lagged USD witness ($\ell \approx 80$ ms); Binance spot tested in S4's walk-forward; Bybit and Hyperliquid out of the composite (kept recording).
- **Why:** each instrument has a blind spot (HY: timing only; VECM: unordered inside a bin, bounds widen with residual correlation; event study: large moves only), and the claims are the ones on which they agree. Spot's 20 ms share (0.32) is not trusted: its reconstructed stamp (±10–25 ms, D-047) is one grid step, and HY, the 100 ms component share and the response curves all say spot follows.
- **Limits:** weekend sample (rerun on 11-16 → 11-19 before S4); ±10 ms between venue clocks, ±50 ms for Bybit; the book's cents per bp falls with move size (0.98 at ≥ 2 bp, 0.37 at ≥ 5 bp) and mixes deltas, so S4 measures it in units of the structural delta.
- **Ref:** `src/polymm/feeds/s1_discovery.py`, `tests/test_s1.py`, `research/s1_discovery.md`, `research/s1/`, dashboard section "Nowcast S1" (`nowcast_s1_section`); `grid.py` (`btc15m_up_tokens` ignores columns added to `reference/markets` later); `s0_report.py` (`series_on_venue_clock` split out); D-044, D-046, D-047
- **Status:** active (method and results); the venue set is proposed until Yehor decides.

### D-049 · 2026-11-16 · S2 settlement price: finalPrice is the recorded TWAP stream; the TWAP is a 60 s equal-weight Chainlink mean ending ~2.6 s early; the τ_eff law holds
- **Decision:** the settlement of the BTC 15m markets is taken from our recorded Chainlink TWAP60 stream (`poly_reference_price`, source `twap60`) at the window's end second; the rebuild used for forecasting is the equal-weight mean of 60 Chainlink seconds $[T-62,\,T-3]$ (a 60/40 mix with $[T-61,\,T-2]$ where a point estimate is needed). The settlement-forecast variance at $m$ seconds before the end is $\sigma^2\tau_{\mathrm{eff}}(m)$ with $n_f = \mathrm{clip}(m-3, 0, 60)$, $\tau_{\mathrm{eff}} = n_f(n_f+1)(2n_f+1)/(6\cdot 3600) + \max(m-63, 0)$, σ per second from 1-minute Chainlink changes over the trailing hour. Measured by `polymm-feeds s2 --days …` (`src/polymm/feeds/s2_settlement.py`, ~40 s).
- **Result (11-13 21:07 → 11-16 00:00, weekend; 202 resolved windows):** `finalPrice` = recorded TWAP at $T$ with 0 bp error on every window, `priceToBeat` likewise at the start, chain 202/202. Exact-match search: the TWAP labelled $s$ averages Chainlink $[s-d-59, s-d]$ with $d = 3$ (57 %) or $d = 2$ (31 %), switching independently each second (sub-second edge at ~2.6 s), 11 % straddle the edge; the TWAP repeats its value in 25 % of seconds, as that predicts. Rebuild from our 1 s Chainlink: median 0.001–0.035 bp, max 0.49 bp (mix); from the venue composite alone (perp/OKX/Bybit mean, lag 0.57 s, trailing 15-min basis): median 0.19 bp, max 1.28 bp; Chainlink spot at $T$ instead of the TWAP: median 2.5 bp, max 54 bp. Chainlink = venue composite 0.57 s earlier, pass-through 0.93, smoothed over ~1.5 s, venue mix perp 0.22 / spot 0.23 / Coinbase 0.22 / Bybit 0.18 / OKX 0.15 / Hyperliquid 0 (stable across days, ±0.05 from collinearity); Pyth 0.26 s behind the composite (0.3 s ahead of Chainlink; reaches us 1.0 s earlier); RTDS = identical Chainlink values 0.23 s later. Variance ratio vs $\tau_{\mathrm{eff}}$ 0.9–1.5 (within ~2 SE) from 7 s to 5 min; the point-price law $\sigma\sqrt m$ overstates the variance 3× at 60 s and 100× at 10 s; at-the-money sensitivity 30 s before the end 21 ¢/bp true vs 5.7 ¢/bp under the point-price law. Chainlink's next-second change: out-of-sample R² 0.45 from the composite's change and gap, 0.28–0.40 from Pyth, 0.05 from its own change.
- **Why:** the plan's checkpoint 1 (rebuild within a few bp of `finalPrice`, else stop) passes with two orders of magnitude to spare, so the settlement model is right in kind; the exact-match search pins the window instead of assuming it, and the 0.1 bp floor at $m \le 5$ s is that sub-second edge, not a model error. σ from 1-minute changes because Chainlink is smoothed (1 s changes understate variance, S0 signature). The composite rebuild shows the nowcast can track the paying number without the oracle feed.
- **Limits:** weekend sample; variance ratio 1.4–1.6 ± 0.4–0.6 at 10–15 min reflects σ moving within the window (A1.3, parked); the USDT/USD level gap (composite − Chainlink +6.3 → +0.9 bp over two days) is left to S3; the at-the-money cents assume a token near 50 ¢.
- **Process:** S3 does not start until Yehor and Claude have reviewed S2's points together (`research/s2_settlement.md` §7).
- **Ref:** `src/polymm/feeds/s2_settlement.py`, `tests/test_s2.py`, `research/s2_settlement.md`, `research/s2/`, dashboard section "Nowcast S2" (`nowcast_s2_section`); D-044, D-046, D-048; memory `btc15m-settlement-rule`
- **Status:** active; open review points in the note §7.

### D-050 · 2026-11-16 · S3 settlement currency: USDT/USD is a slow level; convert with a 60 s-median live β plus a slow premium
- **Decision:** the nowcast moves the USDT venue composite to Chainlink's USD level as $\hat s^{\text{USD}}_t = c_t + \tilde\beta_t - \operatorname{median}_{15\,\text{min}}(c + \tilde\beta - \mathrm{CL})$, with $c_t$ the leaders' composite lagged 0.57 s (D-049), $\beta_t = 10^4\ln(\text{USDT/USD})$ from Coinbase's USDT-USD book and $\tilde\beta_t$ its trailing 60 s median. Fallback when Chainlink is missing: anchor the level on Coinbase BTC-USD (trailing 15-min median of composite − Coinbase, plus the 1 h median of Coinbase − Chainlink). The perp discount is a separate slow premium and is never corrected with β. An engine sanity alarm on |β| > 30 bp (de-peg). Measured by `polymm-feeds s3 --days …` (`src/polymm/feeds/s3_currency.py`, ~7 s).
- **Result (11-13 21:07 → 11-16, weekend; 193 resolved windows):** USDT traded at 0.99887 → 0.99940 USD (β −11.4 → −6.0 bp), so USDT venues read 6–11 bp above USD. β's moves are 1–2 % of BTC's at every horizon from 1 s to 1 h (60 s: 0.10 vs 9.6 bp); inside a 15-min window it moves a median 0.15 bp (max 2 bp) against a settlement SD of ~28 bp. Gaps to Coinbase follow −β one for one in levels (slope −0.97 … −1.03, R² 0.86–0.90); after the currency, Binance spot's premium is −0.25 bp (none) and the perps' −4.8 to −5.1 bp; Coinbase − Chainlink −0.02 bp. Rebuilding finalPrice from the venues: no conversion median 2.3 bp / max 7.8; S2's slow level 0.19 / 1.28; live β 0.18 / 1.12; **60 s-median β 0.18 / 1.02**; Coinbase anchor 0.21 / 1.47. Two thin-book blips in β on 11-15 (+2.5 bp for 4 s, +5.8 bp for 2 s) are why β is smoothed.
- **Why:** the plan's rule (correct live only if β's 1–60 s moves are comparable to BTC's) says slow level; carrying the level with a smoothed live β costs nothing, is recorded, and trims the rebuild's tail by 20 %, and keeps a de-peg visible within a minute instead of 15. Separating the perp premium from the currency avoids a 5 bp error that folding them would cause.
- **Limits:** weekend only; funding (every 8 h on Binance) drives the perp premium and weekday flows may move β faster; errors under ~0.2 bp are at the resolution of 1 s Chainlink prints.
- **Ref:** `src/polymm/feeds/s3_currency.py`, `tests/test_s3.py`, `research/s3_currency.md`, `research/s3/`, dashboard Nowcast → S3 (`nowcast_s3_section`); D-046, D-049
- **Status:** active.

### D-051 · 2026-11-17 · S4 step 1: the static composite is a constrained least-squares fit to Chainlink, spot-heavy and smoothed; it cuts the error vs the Chainlink print by 71 % against the Binance perp
- **Decision:** the nowcast's price is $\hat s_t = \sum_i w_i\,z_{i,t}$ over Binance perp, OKX, Bybit, Binance spot and Coinbase. Each $z_i$ is the venue's microprice on venue time, smoothed by a trailing mean, shifted by its lag and converted to Chainlink's USD level with S3's rule (D-050). The weights come from least squares against the Chainlink print, with $\sum w = 1$ and $w \ge 0$, solved exactly over all venue subsets (`simplex_ls`). Lags, smoothing windows and weights are refitted per day on the days before (walk-forward). Built as `polymm-feeds s4`.
- **Result (lockbox 11-16, 85,262 s; same seconds for every candidate):** RMSE vs the Chainlink print:
  - Binance perp mid 0.73 bp;
  - perp microprice, lagged 0.56 bp;
  - equal weights 0.42 bp;
  - least squares 0.35 bp;
  - **least squares, smoothed 0.30 bp: skill +0.71 [0.69, 0.73] vs the lagged perp microprice.**

  Test days 11-14 and 11-15: 0.37 bp vs 0.63–0.64 bp (skill 0.66–0.67). At the money that's 3.0 ¢ against 5.6 ¢ of error with 30 s to go. The settlement rebuild's worst window is 0.43–0.51 bp (perp alone 0.94–1.59; S3's three-perp composite 1.02). Weights are stable across folds: Coinbase 0.50–0.55, Binance spot 0.31–0.35, perps 0.15. Lags are 0.4–0.7 s; smoothing windows mostly 1.2–1.6 s. The composite is ready ~1 s before the Chainlink print reaches us (print arrives a median 1.16 s after its second).
- **Why:**
  - The strike and the settlement are Chainlink, so the target is Chainlink, not an abstract efficient price.
  - The planned noise-based weights failed for measurable reasons. Every signature-plot intercept is negative (−0.18 to −0.33 bp²): squared changes grow faster than linearly up to ~3 s, so BTC quotes catch up rather than bounce, and the ~0.01 bp tick leaves no bounce to measure; the weights fell to equal. Pairwise noise (three-cornered hat) rates the perps most precise because three perps share their premium drift (correlated noise), and scored worse than equal weights.
  - The regression on the paying target makes no independence assumption and won on every day.
  - Spot-heavy weights reconcile with S2's equal change-based mix: venues move together within a second, but the perps' premium wanders over minutes (up to 1.4 bp in 15 min), so the level fit down-weights them.
- **Also recorded:** on 11-16 OKX funding was +0.13 bp per 8 h (median), so funding does not drive the −5 bp perp discount; D-050's "funding drives the perp premium" is withdrawn. The discount is a level that sits inside the funding formula's dead band and the arbitrage cost (`research/s3_currency.md` §4, Monday rerun §7).
- **Rejected:**
  - signature-plot $1/r^2$ weights (negative noise estimates on this data);
  - pairwise-noise weights (correlated perp noise);
  - a perp-only nowcast (0.56 vs 0.30 bp);
  - the Kalman filter for now: per the breadth-first plan it waits until Step 3 shows the book does not already price this composite.
- **Limits:** 3 scored days, one weekday; the ¢ figures are a sensitivity, not P&L; a lower error vs Chainlink is worth money only if the book moves toward it (Step 3, $\beta_h$).
- **Ref:** `src/polymm/feeds/s4_composite.py`, `tests/test_s4.py`, `research/s4_composite.md`, `research/s4/`, dashboard Nowcast → S4 (`nowcast_s4_section`); D-046, D-049, D-050
- **Status:** active. Next: Step 2 (map $\hat s$ to the Up probability through the TWAP and $\tau_{\text{eff}}$), Step 3 (the edge test against the book).

### D-052 · 2026-11-17 · S5 steps 2–4: the book prices BTC within seconds; the nowcast's gap to the book is disagreement, not lateness; no harvestable edge shown on ①+②+④, one hypothesis left (κ at the holding horizon)
- **Decision:** the nowcast is carried into contract units on our receive clock, $p^*_t = \Phi\big((\mathbb E[\ln \mathrm{TWAP}_T] - \ln K)/(\lambda\sigma_t\sqrt{\tau_{\text{eff}}(m)})\big)$, with the printed Chainlink seconds already received and the rest expected at the fresh three-perp price at the composite's level (version b); $\lambda$ is the only fitted number (0.95–0.97). Its value to a quoter is measured three ways: $\kappa(h)$ (share of the gap to the book closed in $h$), the contemporaneous and one-second-lead regressions of book moves on model moves, and a rerun of rung 3 in the simulator with the fair-value stream swapped and nothing else changed, attributed against the base stream (D-039). Built as `polymm-feeds s5 [--sim-days]`.
- **Result:**
  - Outcome: the model's Brier equals the book's (−0.0019 [−0.0042, +0.0005] on the lockbox 11-16); reliability on the diagonal. Not a better forecaster than the book.
  - Gap: RMS 2.8–4.0 ¢ with > 5 min to go, beyond half the spread 83–87 % of the time, mean within ±1 ¢; autocorrelation 0.96 at 1 s, 0.71 at 60 s, half the variance a per-window constant. **A persistent disagreement, not lateness.**
  - The book makes the model's moves: 0.67–0.73 of a 1 s move within the second, 0.9 within 5 s, 0.97–0.99 within a minute. Lead: the model's last-second move predicts 0.27–0.35 of itself in the book's next second.
  - $\kappa(1\,\text{s})$ = 0.039 / 0.041 / **0.072 [0.057, 0.090]** (11-14 / 11-15 / 11-16); $\kappa(5\,\text{s})$ ≈ 0.05–0.10; OOS R² of the book's next second 1.2–2.1 % vs 0.7 % from its own past. Kill rule not fired, but small.
  - Simulator (rung 3, pessimistic fills, ①+②+④ per window; base reproduces `reports/sim` to the cent): base +0.01 / −0.15 (11-14 / 11-15); pure nowcast quoting is a directional bet (7–8× fills, ③ +$140–320, mm sign flips); mix with the fitted $\kappa(1\,\text{s})$ = 0.04: **+0.01 ± 0.11 pooled**; lead $c$ = 0.35 (fitted on 11-14, run on 11-15): ② per share −1.47 → −0.86 ¢, **+0.12 ± 0.22**; mix with $\kappa$ = 0.25 (a sensitivity value, not fitted): ② positive both days, **+0.72 ± 0.34 pooled (2.1σ, 192 windows)**, with doubled fills, a worse worst window and ③ +$96 on 11-15.
  - Queue after a BTC move (`research/s5/queue_after_move.csv`, note §4b): the touch that moves *into* the spread is empty, its first order arrives a median 0.45 s after our feed, and at a 300 ms reaction we are first in the queue 64–74 % of the time; the level the stale side retreats to is already populated (median 440 shares, 84–88 % resting before); the stale touch is emptied within 130–300 ms of our feed. The offensive quote's problem is the direction of flow after the move, not queue position.
- **Why:**
  - Steps 2–3 are on the receive clock because that is what an engine trades on; S1–S4's venue-clock results carry over as the signal, not the timing.
  - One $\lambda$ rather than a fitted $\sigma$ model: it tests S2's $\tau_{\text{eff}}$ law in one number (0.95–0.97 says the law holds), and avoids a vol model the data cannot yet support (memory: volatility modelling deferred).
  - The lateness/disagreement split comes before any quoting decision: lateness decays in seconds and is harvested by moving the quote; disagreement lives minutes and is a directional bet. A 4 ¢ RMS gap on a 0.3 bp price would otherwise read as free money.
  - The simulator rerun swaps only the fair-value stream so that every difference is the fair value's; attribution against one yardstick keeps ② comparable across rows.
- **Rejected:**
  - quoting at $p^*$ (the D-040 "model is right" case): directional, not market making;
  - the D-040 form $x + \kappa(x^* - x)$ with $\kappa$ at 1 s: moves the quote 0.16 ¢ and earns nothing;
  - the late composite (c) as a quoting input: $\kappa(1\,\text{s})$ = 0.006–0.016, lagged and smoothed, says nothing about the book's next move.
- **Open hypothesis (next test, not a result):** $\kappa$ for quoting should match the horizon the fill is judged on (60 s markout), not 1 s; the gap autocorrelation 0.71 at 60 s says about a quarter closes within the minute, which is where 0.25 comes from. Fit $\kappa(60\,\text{s})$ on the training day, run it walk-forward, three or more days, before any belief.
- **Limits:** three feed days (one weekday) for steps 2–3, two simulator days, one seed; $\sigma$ is the trailing hour of Chainlink; the lead variant has one test day; $\kappa$ = 0.25 is one of two values tried.
- **Ref:** `src/polymm/feeds/s5_nowcast.py`, `src/polymm/sim/nowcast.py`, `tests/test_s5.py`, `research/s5_nowcast.md`, `research/s5/`, dashboard Nowcast → S5 (`nowcast_s5_section`); D-039, D-040, D-049, D-051
- **Status:** active. The nowcast programme's answer so far: the book already prices BTC; the measured edge on ①+②+④ is zero within error; what remains is the holding-horizon $\kappa$ test and the lead as a defensive input.

### D-053 · 2026-11-17 · Nowcast programme reset: the fitted S4/S5 model is parked as data; the work resumes from the S0–S3 measurements with the goal redefined by Yehor
- **Decision:** the S4 composite and everything fitted on top of it (S5's $p^*$, $\lambda$, $\kappa$, the simulator variants of D-052) are **not used** from here on. They stay in the repo, the note and the dashboard as a record, nothing is deleted, and nothing is built on them. The research returns to the state after S3: the measurements of S0–S3 and the two direct book measurements of S5 (catch-up / lead of the book to BTC moves; who is at the new touch after a move, `research/s5/queue_after_move.csv`) are the trusted facts. The goal of the next modelling section is defined by Yehor from those facts, with the modelling kept at a level he controls and checks himself; Claude builds what is defined.
- **Why:** the fitted stack (composite → probability → κ → simulator variants) grew to the point where the hypothesis behind it was no longer clear to the person who has to own the decisions (CLAUDE.md §1, memory "stage review gate"). Measurements that are understood are worth more than a model that is not. The measured facts that survive are mechanical and do not depend on the fit: the Binance perp leads the Polymarket book by ~170 ms at the median; the book makes 70 % of a BTC move within a second and all of it within a minute; the stale touch is emptied within 130–300 ms of our feed seeing the move; the level the book moves into is empty and we would be first there two times out of three at a 300 ms reaction.
- **Not withdrawn:** D-044 (joint clock), D-048 (price discovery), D-049 (settlement price, $\tau_{\text{eff}}$), D-050 (currency). D-051 and D-052 stay as records with status *parked*.
- **Ref:** D-040, D-051, D-052; `research/s5_nowcast.md` §2 (catch-up, lead) and §4b
- **Status:** active. Next: Yehor states the goal and the model form for the section; the first candidate he named is a quote-pulling rule driven by the perp lead (lower adverse selection), which is a defensive use of the measured lead and needs no composite.

### D-054 · 2026-11-18 · Fair-value forecast: target, horizons, the dictionary-of-speeds linear core, and the harness-first workflow
- **Decision:** the fair value is the forecast vector $\hat x_t(h) = \mathbb{E}[x_{t+h} \mid \mathcal F_t]$ of the **YES-book mid in log-odds** on our receive clock, at $h \in \{0.1, 0.25, 0.5, 1, 2, 5, 30, 60\}$ s, produced by **one model** per event. The forecast core is linear in the features with a **horizon-dependent weight per feature**, $\hat x_t(h) - x_t = \sum_j \beta_j(h) z_{j,t}$, where each curve is a mix of five fixed relaxation blocks, $\beta_j(h) = \sum_k a_{jk}\,\phi_k(h)$, $\phi_k(h) = 1 - e^{-h/\theta_k}$, $\theta_k \in \{0.1, 0.3, 1, 5, 30\}$ s. The $a_{jk}$ are fitted **jointly over all horizons** by ridge on the stacked design $\phi_k(h)\,z_{j,t}$, with **per-horizon scaling** of the loss by $\sigma_h$ (the pre-model standard deviation of $x_{t+h} - x_t$), Huber loss ($c = 1.345$), the penalty chosen by a fixed leave-one-day-out rule, from per-day sufficient statistics. A free per-horizon fit is always run beside it as the diagnostic. Benchmarks: current mid (zero forecast), theo alone with the S1 pass-through, Kalman lagged adjustment. A gated residual booster (LightGBM, 0.25 s and 1 s only) is a later layer, kept only if it passes the judge. **Workflow:** phase 1 builds the whole pipeline with the gap as the only input and freezes the judge (target, horizons, sampling, loss weighting, splits, metrics, benchmarks, acceptance rule) before any feature research; phases 2–3 research features descriptively and add them in batches by source under the frozen judge; phase 4 the booster; phase 5 the decision layer.
- **Why:** the mid is the object ② and the markouts are scored on (D-024, D-034); a microprice target would leak imbalance mean-reversion into the target. One model with shared weights gives the whole vector consistently and in microseconds; eight independent fits are noisy at the long end and unrelated across horizons. The relaxation blocks encode the measured S1 response (dead time, $t_{50}$ ≈ 0.4 s, 85 % at 1 s, plateau) with $\beta(0)=0$ and a plateau built in, keep the fit linear (closed form, sufficient statistics, honest errors), and still draw humps for transient features; the free fit catches a dictionary that is too coarse. Scaling by $\sigma_h$ stops the loud long horizons from steering the shared weights that set the 0.25 s and 1 s values. Freezing the judge before feature research is what makes a feature's acceptance a result rather than a tuning. The parked S4/S5 stack (D-053) is not reused.
- **Open before the freeze:** sampling and weights of events (A4), the gap definition (B5), the horizon weighting (D13: equal vs $1/\sigma_h^2$ vs favouring 0.25 s and 1 s; pass = the curve at 0.25 s and 1 s does not move), and whether 60 s stays (kept unless D13 says it pulls the short end).
- **Ref:** `research/fv_architecture.md`, `research/fv_fitting_machine.md`; Notion → Plan → "Fair value forecast — architecture and plan" and its sub-page "Phase 1 plan — the harness"; D-024, D-034, D-048, D-053
- **Status:** active. Phase 1 build started 2026-11-18.

### D-055 · 2026-11-19 · Taker forensics: term ② on BTC 15m is half a 0.5–5 s Binance-lag flow from ~50 wallets, half diffuse; no sub-second snipers; a Binance cancel rule is the benchmark
- **Decision:** the counterparty side of D-045, built as `src/polymm/takers/` (`build | wallets | report`): every print's taker wallet from the Data API taker rows (the D-045 download, extended to 1 170 markets), joined to the stage 4 fill table and to Binance spot trades on Binance's own clock, with the fill at Polymarket's match time (`t_exch_ms`, 11 ms before our receive stamp). Per fill: taker markouts $tM_\tau = 100\,d\,(m_\tau - P)$, the makers' adverse selection $a_\tau = tM_\tau + h$ attributed to the taker, and the signed BTC move before and after the fill, $r^{pre}_\Delta = d\cdot 10^4 \ln(S_t/S_{t-\Delta})$ on a 50 ms … 60 s grid. Per wallet: size-weighted money, fill-weighted timing curves, Poisson-bootstrap intervals by market, a rule taxonomy on the **60 s** interval (own impact has reverted by then; the fair-value markout confirms), k-means as a label-free second look, concentration, persistence across halves, and the measured cancel rule "BTC moved ≥ x bps against the quote over $(t-\Delta, t-150\,\text{ms}]$".
- **Measured (2026-11-06 → 11-18, 987 k fills, 7 974 wallets):** term ② summed over fills 238.6 k USD at 60 s (18.4 k/day; 297 k at 1 s; taker fees paid 359 k). **Concentration:** top 10 / 20 / 50 / 100 wallets take 40 / 52 / 78 / 100 % with 12 / 18 / 28 / 35 % of volume; without the top 100 the average maker nets +0.69 ¢/share at 60 s instead of +0.04. **Persistent:** Spearman 0.67 across halves, the first half's top 20 still positive 19/20 and taking 41 % of the second half. **Who:** 50 "followers" (14 % of volume, 91 k USD = 38 %, 2.15 ¢/share) trade with the BTC move of the previous 0.5–5 s (0.83 bps at 1 s vs 0.13 for the crowd), every day, round the clock; **none is sub-second** (80 % of the move was done 1–1.5 s before their fills, like everyone's). 6 744 small wallets (15 % of volume) take 64 k at 1.41 ¢ with no BTC signature (three whales 35 k of it); 1 093 flat wallets (60 % of volume) 90 k at 0.48 ¢; nobody anticipates BTC (post-move ≈ 0 for all classes); 71 noise wallets pay 20 k. **Cancel rule:** ≥ 1 bp against the quote in the last 2 s avoids 30 % of term ② for 17 % of volume, maker net on the rest 0.04 → 0.15 ¢; last 1 s: 26 % for 11 %; last 5 s: 33 % for 25 %; it catches the followers and none of the diffuse block.
- **Why it matters:** it answers the question the harness could not: the Binance-lag half of term ② is what the fair-value forecast (D-054 gap feature) and a cancel rule address, and **the plain rule's 30 % / 17 % is now the benchmark the harness must beat**; the diffuse half is the Glosten–Milgrom floor that only the spread, the last-minute rules and market selection can handle. Latency engineering stays parked (memory, 2026-11-16): the takers that matter are seconds behind Binance.
- **Limits:** 13 days; mid reference; venue clocks without a measured offset (ms-level); one firm may run several wallets (concentration is a lower bound); the rule is measured on realised fills, not simulated with queue position; rewards invisible.
- **Ref:** `research/takers.md`, `research/takers/summary.md` + figures and CSVs, `src/polymm/takers/{build,wallets,report,__main__}.py`, `tests/test_takers.py`, `reports/takers/{fills.parquet,wallets.parquet,tables/}`; D-045, D-033, D-054. Dashboard section pending (`dashboard.py` is being edited by another chat).
- **Status:** active.

### D-056 · 2026-11-19 · Incumbent makers on BTC 15m: a few dozen touch bots that clear ≈ 0 before rebates, reprice jumps in 250 ms, and do not read Binance; the money left is the 0.5–5 s drift state, depth / wide books, and the minute profile
- **Decision:** the resting side of D-055, built as `src/polymm/competitors/` (`build | makers | race | report`): every print's maker wallets (Data API `all` minus `taker` rows, 1 170 markets) joined to the stage 4 fill table and to Binance on its venue clock, per fill the maker's own $s$, $P$, level (touch / behind / improving), spread state, markouts and the signed BTC move before the fill; per wallet (≥ 200 fills) the quoting profile and the **pick-off state** "BTC ≥ 1 bp against the quote in the last 2 s, seen 150 ms before"; and the **jump race**: for every Binance 1 s move crossing 3 bps (16 974 in 13 days), time in venue clocks to the first stale-side touch change and to the first stale-side taker trade (`events/tob`, `events/trades`).
- **Measured (2026-11-06 → 11-18, 2.0 M maker fills, 3 360 wallets):** all makers spread 288 k USD, term ② 239 k, **net +11.8 k (+0.035 ¢/share)**, estimated rebates 72 k — the population earns the rebate and nothing else. 103 two-sided makers (51 % of volume) net +21.6 k + 38.9 k rebate; 11 significantly positive (12 % of volume, +0.49 ¢/share); the largest `0x7e53…a456` +0.49 [0.30, 0.60] + 0.22 rebate ≈ 675 USD/day. Winners vs losers among the two-sided: same spread (0.97 vs 1.02 ¢), term ② 0.37 vs 2.12 ¢, same touch / behind shares, winners over-weight in the last 2 min (21 vs 11 %). **Race:** the stale touch is repriced 253 ms after a 3 bp jump (p25 112, p75 569; every day p50 206–315 ms), the first pick-off trade lands at 609 ms, takers win 25 % of races, the lost races cost 4.4 k USD = **2 % of term ②**. **Binance-blind:** 16.6 % of all maker volume fills in the pick-off state (winners 14 %, flat 12.5 %, losers 25 %), those fills net −0.51 ¢/share = 28.6 k USD / 13 days = 30 % of term ② on 17 % of volume. By level: behind the touch +0.55 ¢ (13 % of volume), touch −0.02, improving −0.38; by spread: 3+ ticks +1.23 ¢ (6 %), 2 ticks +0.34, 1 tick −0.05 (87 %); by minute: 8–11 lose (−0.3 … −0.5 ¢, −31 k USD), 12–13 earn +0.35 / +0.51, minute 0 +0.29.
- **Why it matters:** the competition is fast on jumps (250 ms, reachable from the VPS per D-031: no latency project needed to match it) and blind on the slow drift, so the Binance-conditioned cancel / the D-054 gap feature has a market-wide price tag of ≈ +0.10 ¢ on every share a Binance-aware quoter trades (≈ 2.2–2.5 k USD/day market-wide, ≈ 75 USD/day at a 3 % share), beside depth / wide-book quoting and the minute profile; the 0.22 ¢ rebate stays the largest single term for any maker here.
- **Limits:** "what a cancel keeps" assumes the cancelled quote is simply not filled (no queue simulation, no re-entry); jump time is the first threshold crossing, so reaction times include the rest of the move; venue clocks without a measured offset; 11-06 is a partial recording day (its race row is off); rebates estimated; rewards and hedges elsewhere invisible.
- **Ref:** `research/competitors.md`, `research/competitors/summary.md` + figures and CSVs, `src/polymm/competitors/{build,makers,race,report,__main__}.py`, `tests/test_competitors.py`, `reports/competitors/`; D-045, D-055, D-031, D-054. Dashboard section pending.
- **Status:** active.

### D-057 · 2026-11-19 · Venue screen from public tape: no family pays the average resting maker; the credible positives are thin-touch event ladders and tick-floor sports, and every score is a pro-rata ceiling
- **Decision:** a market-selection scan across the venue, `src/polymm/screen/` (`universe | pull | measure | report`), read-only public APIs: the top 2 100 open markets by 24 h volume from Gamma (31.0 M USD/day, 38 k USD/day of liquidity rewards), a sample of 401 markets in 37 families (cap 18 per family, plus the last 65 closed BTC 15m windows as the calibration row): one `/book` snapshot, 24 h of 1-min and 7 d of 5-min price history, the last ≤ 3 000 taker trades with wallets (300 k trades), open interest. Per market the maker's markout from the tape alone, $M_\tau = h - a_\tau$ against a tape mid (adjacent buy/sell prints within 10 min; else the 1-min history mid), $\tau^* = 30$ min or the longest horizon inside the market's life; score per 1 000 USD quoted $= (M^* + \text{rebate}) \cdot \text{fills} + \text{reward share}$, fills = taker shares/day × 1000/(1000 + depth at the touch), capped at 10 turns/day; ranking by the lower 95 % bootstrap bound over hour blocks with ≥ 50 marked trades over ≥ 4 blocks.
- **Measured (pulled 2026-11-19 09:30–11:30 UTC):** calibration on BTC 15m: $h$ 0.88 vs 0.84 ¢ (D-045 truth), $a$ 0.33 at 1 min / 0.80 at 5 min vs 0.79 at 60 s, $M$ +0.74 / +0.13 vs +0.05 — the proxy is optimistic by 0.1–0.7 ¢ on a fast market. The 84 ranked markets (113 k USD/h): volume-weighted $M^*$ **−0.17 ¢/share** ($h$ 0.61, rebate +0.12): the average resting maker loses venue-wide, as on BTC 15m; 34 of 84 with the markout interval above 0, 1 below; median score +1.2 % of 1 000 USD/day, median lower bound −0.3 %. Credible positives: tech_finance 9/12 (Anthropic market-cap ladder, NVIDIA-CEO markets: 1–150 USD at the touch, 0.1 ¢ ticks, $M$ ≈ 0.08 ¢ but near-full fill share, 1.5–25 %/day at 10 turns; the family's largest market, 17 k USD/h, loses 1.45 ¢ with the interval below 0), esports 3/5, NBA 2/4, EPL 2/4 (tick-floor sports, $M$ 0.4–1.1 ¢, fill share 5–30 %), economics 3/9 (300 k USD at the Fed touch: a farming queue is there). Negatives: BTC/ETH 1 h and 1 d Up/Down −0.7 … −3.9 ¢, NHL −1.0, crypto price levels 2/11. Structure: quoted spread vs 5-min jump rate Spearman 0.51 (n 220; makers already widen for jumps), half-spread vs top-10 taker share −0.01 (nobody prices counterparty concentration, the thing D-055 found to carry the money); finer ticks halve what the maker keeps (median $M^*$ 0.05 ¢ at 0.1 ¢ ticks vs 0.26 at 1 ¢). Rewards: 64/401 sampled markets pay, median 0.36 %/day for 1 000 USD inside the max spread where present; in the ranked sample 476 USD/day of rewards vs 762 USD/day of modelled markout income.
- **Why it matters:** BTC 15m's "average maker ≈ 0, money in a concentrated toxic flow" is the venue's pattern, not the market's; the harness and the cancel logic built for BTC 15m transfer, and the next markets to record are the thin-touch ladders and the 1 ¢-tick in-play sports, where the spread term is positive before any model. Nothing here replaces recording the book (D-017's screen needs term ② against a real book).
- **Limits:** one book snapshot and one afternoon of tape per market; fill share pro rata where matching is FIFO, so every score is a ceiling; the tape mid is calibrated only on BTC 15m and missing on most sports (history mid, stale); rebate from the fee formula, reward rates from today's Gamma snapshot; family labels by slug / tag rules; Gamma's volume sort stops at offset ~2 000, the long tail (≈ 0 volume) is excluded; term ③, hedging across a ladder, resolution risk and capital lock are reported, not priced.
- **Ref:** `research/screen.md`, `research/screen/summary.md` + figures and CSVs, `src/polymm/screen/{universe,pull,measure,report,__main__}.py`, `tests/test_screen.py`, `reports/screen/`; D-017, D-029 (rewards screen), D-045, D-055, D-056. Dashboard section pending.
- **Status:** active.

### D-058 · 2026-11-19 · Three short follow-ups (15-minute budget, stopped at 11:56): the followers' trigger is the 1 s Binance move against a thin touch; the cancel rule's ceiling on rung-3 fills; the live wallet feed is unmeasured
- **Decision / measured:** (1) **Followers' trigger** (`src/polymm/takers/trigger.py`, test days 11-13 → 11-18): $\text{logit}\,P(\text{follower}) = -1.68 + 0.52\,\tilde r_{1s} - 0.04\,\tilde g + 0.29\,\widetilde{\ln\tau}$ (standardised), AUC 0.747 with nine features, 0.681 with these three; the 1 s BTC pre-move carries it (single-feature AUC 0.687) together with the hit-side depth (coefficient −0.52); the gap to the BTC-implied fair adds nothing once the 1 s move is in. Likelihood ratio follower / crowd crosses 3× at a 1 s pre-move of **2 bps**; they hit thin touches (median 46 shares vs 134, their order 53 % of the touch vs 10 %); two behaviours among the 50 wallets (13 sharp small-clip followers, 1.76 bps mean pre-move; 29 softer larger ones). (2) **Cancel rule ceiling on rung-3-like fills** (touch, 1-tick book, 1.54 M fills; `research/competitors/sim_rule.md`, **not a simulation**): all −0.06 ¢/share; + cancel 1 bp / 2 s +0.04 ¢ keeping 83 % of volume; + stand aside minutes 8–11 +0.10 ¢ keeping 68 %; both +0.19 ¢ keeping 56 %; 3 bp thresholds catch too little. No simulator run, no Gate B number. (3) **Live wallet feed** (`src/polymm/takers/live_latency.py`): Data API rows carry the wallet; latency unmeasured (two short polls saw no new fill). Pointer: our own `polymm-feeds` RTDS `activity/trades` raw stream already records BTC 15m trades with `proxy_wallet` and `ts_trade`; its receive − trade latency on one recorded hour is the offline answer.
- **Why:** (1) hands the harness its B5 gap feature and the cancel threshold in the enemy's own units: a fresh 1 s move of ≥ 2 bps against a thin quote, not a large gap; (2) and (3) are left as ceilings and pointers, to be finished when there is time: a Binance-move guard beside the fair-value jump guard as a rung built in `competitors/`, run with `polymm sim` on 11-07 → 11-11, matched / 75 ms; and the RTDS activity latency.
- **Ref:** `research/takers.md` §"The followers' trigger", §"Can we see the wallet in time? (partial)", `research/takers/trigger_*`, `research/takers/live_latency.md`, `research/competitors.md` §"Cancel rule in the simulator (partial)", `research/competitors/sim_rule.*`; D-054, D-055, D-056.
- **Status:** active; (2) and (3) partial.

### D-059 · 2026-11-19 · Learning protocol: two hard-coded goals, lesson cards with maths, our code, a quick test and drills; amends D-005
- **Decision:** the project has two standing goals. The **outcome** is a profitable market maker; the **process** is Yehor learning mathematics, statistics, machine learning, coding, data handling and market-making science well enough to make these decisions alone. At every important step Claude writes a **lesson card** in `learning/LNNN_<topic>.md` with a runnable quick test `learning/LNNN_<topic>.py` on our own data, in a fixed order: where it sits in the project → intuition → maths step by step → our code line by line → quick test → how a desk reads it and the common mistake → three drills (predict a number, derive a step, write a few lines of code; answers folded) → the takeaway rule and the next card in the thread. The syllabus in `learning/README.md` tracks each topic as seen → drilled → solo. Before a quick test whose answer is not obvious, Yehor states a prediction first. **Amends D-005:** production code stays Claude's and Yehor does not edit it; drills are his (`learning/drills/`), checked by Claude.
- **Why:** understanding an idea is not the same as being able to reproduce the reasoning and the code; the job he is preparing for needs the second. Cards are built on the project's own decisions and data, so the learning costs no separate exercises and every card also documents a choice.
- **First card:** L001, standard errors with dependent data. On the whole BTC 15m tape the taker markout is $t = 15$ naive and $t = 2.9$ clustered by market (design effect 27); the top follower's edge survives every clustering ($t = 11$ with 13 day-clusters).
- **Ref:** `learning/README.md`, `learning/L001_significance.{md,py}`, CLAUDE.md §7 "Learning protocol", memory `learning-protocol`; D-005.
- **Status:** active.

### D-060 · 2026-11-20 · Fair-value harness phase 1 built and run on the gap feature: the harness works, the 2 s gap with pass-through 1 carries one tenth of what was predicted and loses to the Kalman benchmark
- **Decision:** the fair-value harness is built in `src/polymm/fv/` (`config`, `data`, `basis`, `stats`, `fit`, `kalman`, `metrics`, `judge`, `report`, CLI `polymm-fv build|judge|config`) as walked through on 11-19 → 11-20 (Notion "Harness walkthrough", `research/fv_architecture.md`, `fv_fitting_machine.md`, `fv_judge.md`). Settled while building: (A4) the event table is a regular 100 ms receive-clock grid (864 000 rows per day) with every row weighted 1, targets are index shifts inside the same 15-min window, the first 30 s and last 60 s of each contract are out of the fit (the last minute is scored apart), fit band $p \in [0.05, 0.95]$; (judge) the cent error is scored as **RMSE** with MAE shown, because MAE is minimised by the conditional median, which is "no move" on a tick floor (64 % of 1 s targets are exactly zero), while the quote needs the conditional mean (lesson card L004); (E17) the future-leak probe is the next second's own move, refitted, not a future gap. Frozen weighting stays W3 (1/σ_h² + one-step Huber) for comparability; D13 showed W3 ≠ W2 at 0.25 s on this feature.
- **Result (13 days 11-07 → 11-19, 11 folds, `research/fv_gap.md`):** the gap $g_t = s_t\,\Delta_{2s}\ln B - \Delta_{2s}x$ beats the zero forecast clearly (11 of 11 folds at every horizon, $t \approx 6$–7, jump days hold) but the fitted curve is β(0.25 s) = 0.018 ± 0.008, β(1 s) = 0.059 ± 0.032, plateau 0.106 ± 0.058, half-time 0.9 s, against predicted 0.30–0.40 / 0.75–0.85 / 0.85–1.0 / 0.4 s (`research/fv_gap_feature.md` §5). It loses to the Kalman benchmark on 11 of 11 folds (−0.028 ¢ at 0.25 s, −0.047 ¢ at 1 s); the Kalman (κ 0.16 per 100 ms, gain 0.05, pass-through 0.6) beats zero by 0.034 ¢ at 0.25 s. The theo forecast (π = 1, h50 0.4 s) is worse than zero everywhere.
- **Why:** the BTC-implied 2 s move has 1.3× the sd of the realised Polymarket move with correlation 0.67 and slope 0.52: half of what the digital-option slope says should move never moves, so a gap with π = 1 is mostly non-transmitted BTC noise plus the book's own moves. The split preview (`research/fv_gap_split.md`, features $g_u$ = BTC part, $g_v$ = own move) gives plateau 0.165 for the BTC part and ≈ 0 for the own move, beats the single gap, and still loses to the Kalman, which carries π and averages the gap over ~2 s.
- **Next:** ladder row 1 becomes the gap with a fitted pass-through (the two-column split), Kalman as the benchmark to beat; the slope improvements (implied moneyness, TWAP delta scaling, book-bucketed slope) and the vol model stay parked (D-053 note on the nowcast stack unchanged). Huber weighting to be revisited once the pass-through is fitted. Dashboard section pending (`dashboard.py` in another chat).
- **Ref:** `src/polymm/fv/`, `tests/test_fv.py` (9 tests), `research/fv_gap.md`, `research/fv_gap_split.md`, `research/fv_gap_feature.md` §5, `research/fv_judge.md` §4 correction, `learning/L004_scoring_rule_tick_floor.{md,py}`; D-048, D-049, D-053, D-059.
- **Status:** active.

### D-061 · 2026-11-21 · Dashboard shows current results only, fed by one result card per stage; every build is kept in git
- **Decision:** (1) **Result cards.** Every research stage puts itself on the dashboard with one file in its own package, `src/polymm/<pkg>/card.py`, `build(repo) -> list[dict]`, reading only that stage's report files. The schema (id, tab, order, title, status current/partial/parked/superseded, decision, as_of, period, verdict, source, kpis, charts, tables, next, limits) and helpers are in `src/polymm/cards.py`; `polymm dashboard` discovers every `polymm.*.card`, validates each card (a malformed one fails a check) and puts them under `cards`; a builder that breaks keeps its previous card and fails a check. The page draws any card with one generic renderer on a **Results** tab grouped by `tab`; a new card needs no change to `dashboard.py` or the page. First cards: fair-value harness (ladder + one card per judged run, D-060), takers (D-055), competitors (D-056/58), venue screen (D-057). (2) **Replace, keep in git.** The page shows only the current build; a rerun replaces the numbers. Every build is written to the tracked folder `dashboard_log/` (`dashboard_data.json` one value per line, `history.json`, `changes.jsonl`, `CHANGELOG.md`), and `ops/daily_refresh.sh` commits that folder alone (pathspec commit, never pushed). `ops/dashboard_at.sh [<rev>]` lists the builds or pulls one back. (3) **What changed.** Each build is compared with the previous one: new or removed results, moved card figures, moved headline figures, new decisions and status changes, checks that flipped; the list goes to the log and to a new first tab **Latest** (current results newest first, the change list, every decision from `docs/DECISIONS.md` with its status). (4) **Header** made compact: title and stamp on one row, the newest current card's verdict as the one-line headline (no fixed sentence), six small tiles (days, book events, current results, last decision, checks failing, tests). The fixed lede about the stage-3 fair value beating the microprice and the Gate A / fills tiles left the header (still on their tabs); "Fair value" is now "Fair value v1"; S4/S5 are labelled parked by D-053.
- **Why:** four results (D-055 … D-060) sat for days as "dashboard section pending" because every section meant editing `dashboard.py` and the page, which another chat was always changing; the header still headlined the stage-3 fair value after the harness had replaced it. A card per stage removes the shared file, fills every sentence from the data so words can't go stale, and the git log means replacing a number never loses it.
- **Limits:** the hand-built sections (Data … Checks) stay hand-built; charts in cards are line or bar only; research PNGs are not in cards (they stay under the hand-built tabs). The change list compares raw kpi keys for the hand-built sections (named by key, not by label). Rows reach the page flattened, so card bodies travel as a JSON string (`docs/DASHBOARD.md`).
- **Ref:** `src/polymm/cards.py`, `src/polymm/dashboard_log.py`, `src/polymm/{fv,takers,competitors,screen}/card.py`, `src/polymm/dashboard.py` (`build`), `ops/daily_refresh.sh`, `ops/dashboard_at.sh`, `tests/test_cards.py`, `docs/DASHBOARD.md`, `dashboard_log/`; scheduled task `polymm-dashboard-refresh` (repoint in batches of ≤ 50, commit rule); D-025 (amended: how sections are added), D-018.
- **Status:** active.

### D-063 · 2026-11-23 · The bucket is the only store; the laptop stops pulling and keeps the small parsed layers; the refresh runs weekly on a burst server; the VPS prunes itself
- **Decision:**
  - **No automatic retrieval to the laptop.** The midnight launchd pull (`com.polymm.nightly-pull`, `ops/nightly_pull.sh`) is removed with `ops/pull_data.sh` and `ops/daily_refresh.sh`. The laptop keeps the small parsed layers fair-value research reads: `data_vps/events/` except `book_events` (`tob`, `trades`, `health`, `resolutions`, `tick_changes`), `spot/`, `reference/` (≈ 6 GB through 11-23). They are no longer topped up; new days come by hand: `polymm-feeds fetch --root data_vps --prefix events/tob/dt=… --prefix spot/spot_quotes/dt=…`.
  - **Fetch, use, delete.** Anything else (`raw/`, `events/book_events/`, `feeds/`, `backfill/`, the replays) is fetched when a question needs it and removed afterwards with the new `polymm-feeds evict --root … --prefix …`, which deletes a local file only when the bucket holds it at the same size (`--dry` to look first, `--include` to filter, e.g. `/replay/`).
  - **The VPS prunes itself.** `polymm-feeds upload --prune-days 3 --prune-layers raw,events,spot,feeds` (unit `polymm-feeds-upload.service`): an hour older than 3 days goes once every file is in its `.uploaded.json`, which is written only after the bucket confirmed the size (D-042). `reference/` and `backfill/` stay.
  - **Refresh weekly on a burst server.** `ops/weekly_refresh.sh` (laptop) runs `ops/burst.sh up`, starts `ops/refresh.sh` there detached, polls `logs/refresh.status` once a minute, pulls `reports/` without the replays plus `dashboard_log/`, commits `dashboard_log/` (pathspec, D-061) and deletes the server (trap, plus the server's own 8 h TTL). `ops/refresh.sh` fetches `events/ spot/ reference/ backfill/` and the previous `reports/` from the bucket, runs the old pipeline (quality + vol per new day, fair, markouts, queue, rewards, sim, dashboard) and pushes `reports/` (replays and `.complete` markers included) and the rewards snapshots back with the new `polymm-feeds push`, so the next run only computes new days. Scheduled task `polymm-dashboard-refresh`: Sundays 10:00 Vienna, or "Run now" on demand; the night-only guard of the morning is dropped, because the laptop only waits.
  - The dashboard reads the commit from `DEPLOYED_COMMIT` where there is no `.git` (the burst server).
- **Why:** the laptop disk was at 98 % (9 GB free of 460 GB), with `data_vps/` 65 GB of it (`raw/` 38 GB, which nothing in the research reads, `book_events` 18 GB) and the replays in `reports/fair/*/replay` 16 GB; the 8 GB laptop swapped 7 GB during the refresh. The bucket already held every layer (D-042); D-043 had already put "the daily refresh and anything across days" on the burst server; neither had been switched over. Yehor's call (2026-11-23): weekly plus on demand is enough while the work is fair-value research, which reads `tob` and `spot_quotes` only.
- **Found on the way:** the nightly pull's prune had silently stopped on 2026-11-13. GNU sort on the VPS and BSD sort on the laptop ordered the new `.uploaded.json` files differently, `comm` reported every hour missing, every partition was kept, and the VPS volume reached 79 % (raw back to 11-07). The script is gone; the server-side prune compares by name, not by sorted listings.
- **Measured (2026-11-23):** before deleting, every local file was compared with a bucket listing: 68.3 GB present at equal size; absent were `backfill/` (1.2 GB, laptop-only downloads), the laptop's rewards snapshots (11-14 … 11-21, 33 MB) and the hour still being written. The first two were pushed (1.22 GB in 450 s: the home uplink is ≈ 2.7 MB/s, so the 16 GB of replays are recomputed on the first burst run instead of uploaded, ≈ 17 days of quality + vol), then `evict` deleted 50 833 files, 63.8 GB; free disk 11 → 70 GB. `reports/` without replays and `.complete` markers seeded the bucket (`logs/seed_reports_push.log`). Independent check before any of it: `raw/ws_market` 11-07 18/18 files and 11-15 24/24 in the bucket at equal size.
- **Limits:** the dashboard's GB-per-day now counts the parsed layers only (the server does not fetch `raw/`); the rewards config snapshot exists for one day a week; the refresh runs the last commit (uncommitted edits do not reach the server).
- **Rejected:** keeping a laptop copy of everything (the disk); uploading the replays from home (≈ 1.7 h vs ≈ €1 of compute); a permanent research server (D-043 still holds); keeping the pull as a prune-only job on the laptop (the VPS should not depend on the laptop being awake).
- **Ref:** `ops/weekly_refresh.sh`, `ops/refresh.sh`, `ops/burst.sh` (`q`, `pull` without replays), `ops/polymm-feeds-upload.service`, `src/polymm/feeds/upload.py` (`run_push`, `run_evict`, `prune`), `src/polymm/feeds/__main__.py` (`push`, `evict`, `--prune-layers`), `src/polymm/dashboard.py` (`build`: commit), `tests/test_feeds.py`, `docs/DATA_PLAN.md` §6, `docs/DASHBOARD.md`; scheduled task `polymm-dashboard-refresh`; D-030 (pull and prune: superseded), D-042, D-043, D-061.
- **Status:** active.
