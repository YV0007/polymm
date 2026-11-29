# The research refresh: what it fetches, why, and how fast (2026-11-27)

Companion to `ops/refresh.sh` (D-063). Decisions: D-072 (the fetch), D-073 (the allowlist), D-074 (the
composite in the refresh). Numbers below are measured on the laptop (8 GB MacBook, home uplink) on
2026-11-27 unless a line says otherwise; the server numbers are from the killed run of the same morning.

## 1. Why the fetch was slow

`polymm-feeds fetch` (`src/polymm/feeds/upload.py:run_fetch`) listed each prefix with the S3 paginator
(one LIST per 1 000 keys: fine) and then downloaded **one object at a time** with boto3's
`download_file`, which itself does a HEAD before the GET. So every object cost two HTTPS round trips,
and nothing overlapped. The parsed layers are written by the recorder as **~2 500 objects of 6-9 KB
per table per day** (one Parquet file every ~35 s plus a manifest per hour):

| prefix (bucket, 2026-11-27)     | objects | MB      | KB / object | days |
|---------------------------------|--------:|--------:|------------:|-----:|
| events/book_events              |  59 073 | 23 526  |       398   |  23  |
| events/health                   |  59 077 |    527  |         8.9 |  23  |
| events/tob                      |  57 631 |    451  |         7.8 |  23  |
| events/trades                   |  58 708 |    338  |         5.8 |  23  |
| events/resolutions              |   2 417 |      5  |         2.2 |  22  |
| events/tick_changes             |   2 413 |      6  |         2.5 |  22  |
| spot/spot_quotes                |  57 441 |  5 031  |        88   |  21  |
| spot/spot_trades                |  57 441 |  1 048  |        18   |  21  |
| reference/markets               |   4 908 |     35  |         7.2 |  23  |
| reference/rewards + rewards_books |    54 |     55  |     1 000   |   9  |
| backfill/spot_trades_hist       |      19 |    477  |    25 000   |   –  |
| backfill/binance_raw            |      38 |    567  |    15 000   |   –  |
| backfill/wallet_trades          |   2 552 |    150  |        59   |   –  |
| reports/ (all)                  |   3 713 |  3 077  |       830   |   –  |

The old command (`events/ spot/ reference/ backfill/`) therefore asked for **≈ 362 000 objects, 32 GB**.
At the server's measured 4.8 objects/s that is 21 h; it had done 59 k objects (book_events) in 3 h 48 m
and was crawling through health. The time is set by the object count, not by bytes: book_events at
400 KB/object moved 1.7 MB/s, health at 9 KB/object 0.04 MB/s, both at ~5 objects/s. Diagnosis
confirmed by reading the code; the listing is not the problem (the whole bucket lists in 146 s,
~1 s per 1 000 keys).

Not changed here, noted for later: the real structural fix is **compaction** of the parsed layers (one
file per hour instead of ~100), which would cut the object count 100× (D-066 follow-up).

## 2. What changed in the fetch (D-072)

`run_fetch` now
- lists every prefix up front (nested prefixes deduplicated: `events/` and `events/tob/` list once),
- skips an object whose local file exists at the listed size (one `stat`, no hashing: the partitions
  are written once and uploaded after the hour closed, D-042; `reports/` is pushed by size too),
- downloads the rest with a **thread pool** (`--workers`, default 32; botocore's connection pool is
  sized to match), each object as **one GET** streamed in 1 MB chunks into `<file>.part`,
- **verifies** the body: byte count against the listing, and for single-part objects the MD5
  against the ETag (every small file in the bucket is single-part; multipart ETags carry a `-` and
  are checked by size only), then `os.replace` onto the final name: a reader never sees a partial file,
- removes `*.part` and boto3's `*.part.XXXXXXXX` leftovers of a killed run under the fetched prefixes,
- retries a broken body up to three times, logs progress every 30 s, and raises at the end if any
  object failed (so `ops/refresh.sh`'s `|| fail` fires) instead of dying on the first one.

Memory: workers × 1 MB chunk, so ~32 MB at 32 workers whatever the object sizes.

## 3. Benchmark (laptop, same objects, fresh target folders)

Count-bound case: **one day of `events/tob`** (`events/tob/dt=2026-11-26/`: 2 858 objects, 13.9 MB,
4.9 KB per object). Wall clock includes the listing (~2 s) and the local stats.

| code | workers | wall (s) | objects/s | MB/s | verified |
|---|---:|---:|---:|---:|---|
| old (`download_file`, serial) | 1 | 1 406.6 | **2.0** | 0.01 | size only |
| new | 8 | 144.3 | 19.8 | 0.10 | MD5 2 858/2 858 |
| new | 16 | 53.5 | 53.4 | 0.26 | MD5 2 858/2 858 |
| new | 32 | 34.4 | 83.0 | 0.40 | MD5 2 858/2 858 |
| new | **64** | **22.8** | **125.1** | 0.61 | MD5 2 858/2 858 |
| new | 128 | 35.6 | 80.2 | 0.39 | MD5 2 858/2 858 |

**62× faster at 64 workers** (1 406.6 s → 22.8 s), and the knee is there: 128 workers is slower (the home
router or the bucket's per-client limit; 128 connections × TLS handshakes). The laptop's serial rate
(2.0/s) is below the server's (4.8/s) because the round trip to fsn1 is longer from Vienna than from
inside the datacenter; the parallel speed-up is what carries over, the absolute rates on the server
will be higher.

Bytes-bound case: **one day of `feeds/tables/okx_bbo`** (48 objects, 67.2 MB, 1.4 MB each):

| code | workers | wall (s) | objects/s | MB/s |
|---|---:|---:|---:|---:|
| old | 1 | 26.9 | 1.8 | 2.5 |
| new | 64 | 7.4 | 6.5 | 9.1 |

and the three other feeds tables of 2026-11-26 together (118 objects, 878 MB, up to 13 MB each): 34.1 s,
**26.5 MB/s**, which is the home downlink; peak RSS 216 MB at 64 workers (113 of the 118 MD5-checked,
the five multipart perp hours by size). So a GB-heavy prefix is now bound by the link, as it should be.

**Identical bytes, how it was checked.** The serial copy and the 32- and 64-worker copies of the tob
day: `diff -rq` clean on 2 858 files, the sorted `sha256` list of every file identical (`cmp`), no
`.part*` file in any target, `ops/check_parquet.py` 0 damaged files. The old and new `okx_bbo` copies
`diff -rq` clean. On top of that every single-part object's MD5 matched its ETag during the download
(2 858 + 48 + 113 objects, 0 mismatches), which is a stronger check than the old size-only one.

What this means for the weekly refresh on the server: the current allowlist is ≈ 293 000 objects, 31 GB
(book_events 59 k / 23.5 GB, tob 58 k, trades 59 k, spot_quotes 57 k / 5 GB, spot_trades 57 k / 1 GB,
reference 5 k, backfill 19, reports 2 k / 3 GB). At the server's ~4.8 serial objects/s that was ≈ 17 h;
at 60× it is ≈ 17 min for the small files plus the bytes of book_events and spot_quotes at the
datacenter's link speed (D-063 measured "minutes" for 40 GB). Expect the fetch step to be **20-40 min**
instead of a day; measure it on the first run and write the number into D-072.

## 4. Producer → consumer table (D-073)

Method: for every fetched prefix, grep `src/` and `ops/` for every reader (`glob`, `scan_parquet`,
`read_parquet`, DuckDB `read_parquet`), then check whether the reader runs inside `ops/refresh.sh`
(quality, vol, fair, markouts, queue, rewards, sim, dashboard) and whether it is an input or a check.
"Check" means the result changes a report row, not a number downstream.

| prefix | written by | read by (in the refresh) | role | in the allowlist |
|---|---|---|---|---|
| events/book_events | recorder | `replay.py` (quality's replay; everything downstream reads the replay), `quality.py` (per-hour counts, latency, mirror), dashboard `collection` | **input** | yes |
| events/trades | recorder | `markouts/fills.py` (fill table), `queue/events.py`, `quality.py`, dashboard | **input** | yes |
| events/tob | recorder | `fv/data.py:pm_bins` (the harness), dashboard; quality reads the replay's own tob | **input** (harness) | yes |
| events/health | recorder heartbeat (1 row / 10 s) | `quality.py:a1_start` → `check_mirror` (without it the pre-A1 mirror check runs over the whole day, where the rebuilt NO book is a mirror by construction = a tautological PASS, and the A1-era `mirror_kept` classification is skipped; strict clean windows are unaffected), `dashboard.py:recorder_health` (recorder section + its pass/fail rows), `audit.py` | check | **WITH_CHECKS=1** |
| events/resolutions | recorder (WS resolutions) | `fair/reference.py` (compares Gamma `outcome` with the recorded resolution; the dashboard row "Gamma outcome = our recorded resolution"); the outcome itself comes from Gamma | check | **WITH_CHECKS=1** |
| events/tick_changes | recorder | nobody (`grep -rn tick_changes src ops`: recorder, parsers, records only) | none | **no** |
| spot/spot_quotes | recorder (Binance spot bookTicker) | `quality.py` (spot checks, Binance-vs-Polymarket xcorr), `vol.py` (1 s mid series, implied σ), `fair/inputs.py` (legacy fair's $S$), `sim/inputs.py:_spot_ticks`, `fv/data.py:spot_bins` (only `--btc-source spot`) | **input** (legacy chain) | yes |
| spot/spot_trades | recorder | `vol.py` (live trades stitched onto the history bars), `quality.py` (trade-id gaps), `fair/inputs.py:measure_latency_ms` | **input** (legacy chain) | yes |
| reference/markets | universe watcher (Gamma snapshots) | `markouts/fills.py:fee_table`, `fv/data.py:load_tokens`, `backfill.py`, `quality.py:load_assets` | **input** | yes |
| reference/rewards, rewards_books | `polymm rewards` (REST snapshots) | `rewards/screen.py`, `sim/rewards_sim.py` | **input** | yes |
| backfill/spot_trades_hist | `polymm backfill-spot` | `vol.py` (history bars), `fair/inputs.py:_hist_trades` | **input** (legacy chain) | yes |
| backfill/binance_raw | `polymm backfill-spot` (the zips) | `takers/build.py` only (a research command) | none in the refresh | **no** |
| backfill/wallet_trades | `participants/download.py` | `participants`, `competitors`, `takers` `__main__` (research commands) | none in the refresh | **no** |
| reports/fair, markouts, queue, rewards, sim*, dashboard, fv | the previous refresh | the steps' `--reuse` caches, `.complete` markers, replays; `polymm dashboard` (fv card reads `reports/fv/<run>/`) | **input** | yes |
| reports/competitors, participants, takers, screen, s5, 2026-11-06/07, feeds | research commands | nobody in the refresh | none | **no** |
| raw/, feeds/ | recorders | nobody in the refresh (re-parse backup; own commands) | none | no (as before) |

Under the **composite** fair value (§5) `spot/spot_quotes`, `spot/spot_trades` and
`backfill/spot_trades_hist` are read only by `quality` and `vol`; the BTC inputs of the fair value
come from `feeds/tables/{binance_perp_bbo,okx_bbo,bybit_book}` (and `bybit_bbo` once it is a venue).
They stay in the allowlist until the legacy chain is retired (D-074 plan, step 4).

What the allowlist removes from the weekly fetch: health 59 077 + tick_changes 2 413 + resolutions 2 417
+ binance_raw 38 + wallet_trades 2 552 + the unused report subtrees ≈ 2 000 objects → **≈ 68 500
objects (19 % of the count) and ≈ 1.3 GB**, without changing a single number any step produces.
`WITH_CHECKS=1` restores the two checks tables exactly.

## 5. The refresh on the composite fair value (D-074)


### 5.1 What is in the refresh today, and what the composite harness gives

Today's chain (`ops/refresh.sh`): `polymm fair` fits the Stoikov book blend on the Binance **spot**
(`fair/run.py` → `reports/fair/<d>/fair.parquet`, `fair_params.json`, `stoikov_table.parquet`; three
families). Downstream:

| step | how it gets the fair value | columns it uses | touches the legacy model structurally? |
|---|---|---|---|
| `polymm markouts` | `markouts/fair_oos.py` re-runs `fair/walk.walk_forward` per day → `reports/markouts/<d>/fair_oos.parquet` with `date, family, condition_id, asset_id, sec, mid, p_book, p_fair, S, sigma_s` (1 s grid) | `engine.py`: `asset_id, sec, p_fair, mid` (premium $x_{fair}-x_{mid}$ at $\lfloor t\rfloor$); `fills.py`: `p_fair, p_book, S, sigma_s` (fair0, book0, S0, btc5_adv) | no: any table with these columns works |
| `polymm queue` | reads markouts' `fair_oos.parquet` (`queue/run.py:101`) | same file, via `simulate`, `add_features`, `probe_markouts` | no |
| `polymm rewards` | reads `reports/queue/<d>/probes.parquet` (`M60_fair_*` columns) | queue's output only | no (inherits) |
| `polymm sim` | `sim/inputs.py:fair_seconds` runs `fair/walk.walk_forward` itself and keeps `x_stoikov, x_model, x_anch, w_x_fair, K, basis0, tau, A_known`; `fair_ticks` recomputes the value **between seconds** from the Stoikov table, the model and the spot ticks (D-038) | the whole legacy model | **yes** |
| `polymm dashboard` | reads the outputs of the four steps | tags/numbers | no |

The composite harness (`polymm-fv`, `src/polymm/fv/`, hash `d13e839382d7`) has a stream writer,
`python -m polymm.fv.stream --days A..B` (D-064, D-066): per day one Parquet on the **100 ms grid** with
`t, win, x, p, yhat_0.1 … yhat_60, score_ok, last_ok`, for the **btc_15m Up tokens only**, out of sample
by construction (fit on the days before). Its `--btc-source` now accepts `composite` (it listed perp and
spot only; fixed here, one line). So: **yes, the harness can emit a day-range fair-value stream**, and the
simulator already knows how to quote off it (`sim/fv_ab.py`, variants "W2 1s" / "W2 0.25s").

### 5.2 The schema gap, exactly

| markouts needs (`fair_oos` schema) | the stream has | gap |
|---|---|---|
| `asset_id` | `win` (window start, s) | map through `fv/data.load_tokens` (win → Up token) and `markets_ref` (condition_id) |
| `sec` (whole seconds) | `t` on the 100 ms grid | take the rows with `t % 10^9 = 0` (or the last grid row ≤ each second) |
| `mid` | `p` | same quantity |
| `p_fair` (a price now) | `yhat_h` = forecast of $x_{t+h}-x_t$ | $p_{fair} = \sigma(x + \hat y_h)$ for one chosen $h$; the judge's quote horizons are 0.25 s and 1 s, markouts' $\tau^*$ for btc_15m is 1 s; D-064 found 0.25 s better in the simulator. **A decision for Yehor**; default proposal 1 s |
| `p_book` (Stoikov book) | nothing | null, or `= mid`; `fills.py` only carries it as `book0` (not used by the model features) |
| `S` (BTC price), `sigma_s` | the day table has `lnB` and `sigma` per grid row (`fv/data.build_day`), the stream drops them | write them into the adapter output from the day table: $S = e^{\ln B}$, `sigma_s` = the trailing 1 s σ |
| families `btc_daily_ladder`, `fed_dec_2026` | nothing (the harness is btc_15m) | the fair reference for those two families is **null**; their mid-reference markouts stay; `analysis.gate/verdict` must treat a family with no fair rows as "no fair reference", not as a failing gate |

### 5.3 Staged plan (what each step changes, and what it invalidates)

1. **Adapter** (~40 lines in `fv/stream.py`): beside `<d>.parquet`, write `<d>_fair_sec.parquet` in the
   `fair_oos` schema from the day table and the fit (S, sigma_s from the table; p_fair at `--fair-h`,
   default 1 s; `p_book = null`; btc_15m only). Meta records the hash, the horizon and the training days.
   Invalidates nothing. Check: at whole seconds `p` equals the tob mid to 1e-3 ¢ (as D-064's check).
2. **Fetch and build the composite inputs in the refresh**: add `feeds/tables/{binance_perp_bbo,okx_bbo,
   bybit_book,bybit_bbo}/` to `DATA_PREFIXES` (≈ 0.9 GB and ~170 objects a day: bytes-bound, not
   count-bound) and a step `polymm-fv build --days FIRST..YDAY` (3 s a day for the table; the Bybit
   level-50 replay ≈ 1 min a day, cached under `reports/fv/cache/composite/venue_bins/`, which the push
   then keeps in the bucket so it is built once). Days before 2026-11-13 21:07 have no perp data: the
   composite is undefined there and the step must skip them (the legacy chain starts 11-06). Invalidates
   nothing yet.
3. **markouts `--fair-source composite`** (`MarkoutConfig.fair_source`): read the adapter file into
   `reports/markouts/<d>/fair_oos.parquet` instead of `build_fair_oos`, and tag `checks.json` with the
   source and hash. Make `analysis.gate`/`verdict` skip the fair reference for families without rows.
   **Invalidates** `reports/markouts/*` (every markouts table, `as_params.json`, Gate A), and therefore
   everything after it. Quality, vol, the replays and the `.complete` markers stay valid.
4. **queue, rewards** follow automatically through the file (`--reuse` must be dropped for the first run:
   the probes' features include the fair gap). **Invalidates** `reports/queue/*`, `reports/rewards/*`.
5. **sim**: a `fair_mode="stream"` that builds the fair ticks the way `fv_ab.w2_stream` does (forecast
   stamped $g$ used on $[g, g+100\,\mathrm{ms}]$, mid elsewhere) instead of `fair_ticks` from the Stoikov
   table; `load_sim_day` reads the stream file. The engine and the attribution (D-039) are unchanged.
   **Invalidates** `reports/sim*` and Gate B. This is the one step with real design in it (D-064's
   result: the bare forecast is a better forecast and a worse quote than the Stoikov adjustment; the
   variant `base + ŷ` is the natural production candidate and has not been run).
6. **Retire `polymm fair` and `vol` from the refresh** once 3–5 are in: with them go `spot/spot_quotes`,
   `spot/spot_trades` and `backfill/spot_trades_hist` from the allowlist (115 k objects, 6.5 GB), except
   what `quality`'s spot checks read (quotes only; make them `WITH_CHECKS`). The dashboard's fair-value
   and vol cards need a replacement source first.
7. **Dashboard**: the stage cards read the source tag; the superseded spot/perp cards stay marked.

Order matters because every step after 3 inherits the reference price: a half-done chain (markouts on
the composite, sim on the spot blend) would compare numbers built on two different fair values, which
D-039/D-052 forbid. Steps 1–2 can land first and run beside the legacy chain without changing a number.

### 5.4 Bybit's 10 ms level-1 top (`bybit_bbo`, D-069) in the composite

- **Parsed and uploaded**: `feeds/tables/bybit_bbo/dt=2026-11-26/` is in the bucket (11 hours from
  13:00 UTC, 22 objects, 27 MB); the recorder started at 13:02:05 UTC. Earlier days have no table and
  never will (`PARSER_VERSION` 1, D-069).
- **Reaches the builder as it is**: the table has `ts_recv, conn_id, bid, ask`, so
  `fv/data.venue_bins(root, t0, t1, "bybit_bbo")` and `composite.venue_bins_cached` read it with no
  code; `polymm-fv --composite-venues binance_perp_bbo,okx_bbo,bybit_bbo` (or four venues) is a
  different contract (the venues enter the hash under COMPOSITE) and must be judged against `comp_eq`
  before it replaces anything (D-071's "revisit the weighting" list).
- **Days without the venue** (everything before 11-26): `venue_bins` returns an empty frame,
  `compose` sees no valid bin for it, "drop, never zero" renormalises the weights over the venues that
  are there. Checked on 2026-11-24 from the cache: the four-venue composite with `bybit_bbo` absent
  equals the three-venue one bin for bin (875 978 defined bins, max $|\Delta \ln px|$ = 1.8e-15, 0
  bridges). Two things were **not** clean and are fixed here: (a) `venue_bins_cached` wrote the empty
  frame into the cache, so a day whose partition was merely not fetched yet would have been frozen as
  "venue absent" under the same hash for every later run; it no longer caches an empty day and warns
  instead; (b) nothing recorded which venues were missing: the per-day run record
  (`reports/fv/cache/composite/runs/<hash>/<day>.json`) now carries `absent_venues`, the log line says
  `ABSENT […]`, and a composite left with fewer than two venues raises instead of silently becoming
  one venue's series.
- Precision weights with an absent venue fall back to equal weights for that day (flagged
  `fallback: true`), as before.
- **Measured on 2026-11-26** (the first day with the table; the four feeds tables fetched, 118 objects,
  878 MB, built in 19 s at 0.95 GB peak RSS, then evicted): first `bybit_bbo` frame 13:02:16.2 UTC;
  before it the four-venue composite equals the three-venue one exactly (469 240 bins, max
  $|\Delta \ln c| = 0$). From then on: level-1 vs level-50 top, same level (mean difference 0.00 bp,
  p5/p95 0.00/0.00), 100 ms increments correlate **0.988** with equal sd (0.185 bp), both correlate 0.63
  with Binance and 0.70 with OKX; swapping the Bybit leg changes the composite's 100 ms increments by
  0.02 bp sd (against 0.19 bp). On the 100 ms grid the 10 ms top therefore adds nothing; its value is on
  finer clocks (lead-lag). **Validity 98.3 % against 99.98 % for the level-50 book**: Bybit re-sends an
  unchanged level-1 snapshot only every 3 s, so the 0.7 s staleness rule reads a quiet top as stale in
  1.7 % of bins. Before `bybit_bbo` can be a composite venue it needs a venue-specific "unchanged, not
  stale" reading (the `u` field repeats on a re-send) or its own `stale_s`.

## 6. What is left

- Run the refresh once on a burst server (when Yehor asks) and write the server's fetch time into D-072;
  check the knee (64 workers) there.
- Yehor's decisions for §5: the forecast horizon of the fair value (0.25 s or 1 s), the simulator's fair
  stream (bare forecast or `base + ŷ`), what the ladder and Fed families use. Then steps 1–7 in order.
- Compaction of the parsed layers (one file per hour) is the structural fix for the object count.
- `bybit_bbo` staleness rule before it can be a venue (§5.4).
