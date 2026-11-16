# S0 — the joint clock: what we recorded, what we built, what the data says

Date: 2026-11-15. Decision D-044. Code: `src/polymm/feeds/grid.py` (tables), `src/polymm/feeds/s0_report.py`
(this note's numbers and charts, `polymm-feeds s0`), `src/polymm/feeds/parse.py` (streaming parse).
Tables (bucket and `data_vps/feeds/tables/`): `grid_100ms`, `feeds_clean_windows`, `feeds_staleness`.
Every number here is in `research/s0/tables.md` (and `*.csv`); the charts are `research/s0/*.png`.

**Data:** 41 hours of all 12 external feeds plus the Polymarket recorder: 2026-11-13 21:07 → 11-15 14:00 UTC
(11-13: 3 h, 11-14: 24 h, 11-15: 14 h). That is three partial weekdays; no weekend, no macro release, no
large liquidation cascade. Everything below is **provisional** and will be rerun as days accumulate.

**Rerun 2026-11-16** with 11-15 complete (51 hours) and Binance spot venue times reconstructed from the depth
stream's update IDs (D-047): §4's staleness table and §8's lead–lag are updated to that run; the other sections
quote the first 41-hour run. `tables.md` and the CSVs always hold the latest numbers.

## 0. In one paragraph

Every venue now sits on one 100 ms receive clock with both stamps kept, so "what did we know at $t$" is a
row lookup. The venues are clean 98.6 % of the day together (11-14: 23.7 of 24 hours, 29 stretches ≥ 15 min,
longest 2 h). Transit from the Asian perp venues is a tight 130 ms (OKX p50 130, p99 144), Coinbase 58 ms, and
the Chainlink feed that Polymarket settles on carries its value 1.2 s after the oracle's own timestamp, and on
the venue clock its value trails Binance by about 0.9 s (§8; 1.9 s on our receive clock, which adds that delivery delay). Two things need fixing on our side, not the venues': the Binance
best-bid/ask stream is stamped late in bursts (p99 4–17 s in the three busiest hours of 11-14) because the
recorder's single event loop saturates at ~3 000 frames/s, and RTDS still drops its subscription every
10–40 min (the watchdog recovers it; 1 % of Chainlink seconds lost). The surprise in the data: on the busiest
10 s of 11-15, the Polymarket 15m book moved in the **same 100 ms bin** as Binance's jump reached us, i.e.
the makers there see Binance at least ~130 ms before our VPS does.

## 1. What S0 built

**`grid_100ms`** — per hour 36 000 rows; row $t$ holds for each source the last update whose receive stamp
is $\le t$. Kept per source: `ts_recv` (so age $= t - $ `ts_recv`), `ts_venue` (so staleness $=$ `ts_recv` $-$
`ts_venue`), bid, ask, sizes, microprice; for the reference prices (Chainlink, its 60 s TWAP, Pyth, RTDS
Chainlink) the value and the oracle's own `ts_price`; Coinbase USDT-USD; the Polymarket BTC 15m "Up" top of
book of the window containing $t$ (never carried into the next window). Sources: `bn_perp`, `bn_spot`, `okx`,
`bybit`, `cb`, `hl`, `chainlink`, `pyth`, `twap60`, `rtds_chainlink`, `usdt`, `pm`. ~100 MB per day.
Nothing is interpolated: a source that has not spoken shows its last quote and a growing age.

Why 100 ms: the leads the plan is after are 50–300 ms (plan §3.3); a 1 s grid averages them away (Epps
effect); 10 ms would be 8.6 M rows/day of mostly repeats. Why the receive clock: it is the only clock the
live engine will have. A model trained on venue stamps would learn leads that we cannot act on.

**`feeds_clean_windows`** — per source, intervals $[t_0, t_1)$ marked clean or closed with a reason:
`reconnect` (marker until 2 s after the first new frame), `silence` (a gap longer than the source's normal
cadence allows: 5 s for the venues, 10 s for the once-a-second references; the hour's edges included),
`seq` (a sequence number going backwards or skipping closes the interval between the two frames), `stale`
(a 1 s bucket whose median staleness is above the source's band: 700 ms for the perps, 500 ms Coinbase,
1.5 s Hyperliquid/Pyth, 4 s Chainlink), `no_data`, `short` (< 10 s). Every test from S1 on runs on the
**intersection** of the clean windows of the sources it uses, declared here once, so no analysis picks
its own sample.

**`feeds_staleness`** — per source × hour: $n$, mean, min, max, share negative, quantiles 1/5/25/50/75/95/99
of staleness. These are the priors of the lag $\ell_i$ in the filter and the input of its time-of-day shape.

**The parse now streams.** Found on the way: the VPS had OOM-killed the 11-14 parse at 00:20 (2 GB peak
holding an hour of Binance quotes as Python tuples; the box has 4 GB and two recorders). Rows now go to a
Parquet writer every 300 000 rows (by rows, not lines: a depth line is ~100 level rows, and the first fix
by lines reached 3.5 GB on the depth feed before I killed it). Peak now ~230 MB on the same hour. Hours
still open are skipped, never half-parsed.

## 2. One second, three ways: raw → parsed → grid

The busiest 10 s of 11-15 start at 09:02:50 UTC. The first raw Binance frame after that instant, as the VPS
stored it (`<ts_recv_ns>\t<conn_id>\t<frame>`):

```
1794733370006368210  8  {"stream":"btcusdt@bookTicker","data":{"e":"bookTicker","u":12121406783070,
                         "s":"BTCUSDT","b":"65437.20","B":"7.686","a":"65437.30","A":"0.055",
                         "T":1794733369885,"E":1794733369885}}
```

Read it as a practitioner: `E` (ms) is when Binance emitted it, our stamp is ns, so staleness
$= 1794733370006.4 - 1794733369885 = 121$ ms, this frame's share of the 130 ms Tokyo → Falkenstein path.
`u` is the update id (our sequence check), `B`/`A` the sizes at the touch (microprice input). The parsed row
is the same information typed: `ts_recv 1794733370006368210, ts_venue 1794733369885000000, update_id
12121406783070, bid 65437.2, bid_qty 7.686, ask 65437.3, ask_qty 0.055`. OKX's frame of the same instant
carries `ts 1794733369870, seqId 354074746340, bid 65435.2 × 772.84 (54 orders), ask 65435.3 × 168.69`,
and PolyBolt's `{"channel":"price.crypto","ts":1794733369000,"payload":{"source":"chainlink","value":
65425.65,"timestamp":1794733369000}}`: a value stamped on the oracle's whole second, 1.43 s before we got it.

The grid rows for the first second (ages in ms; the full 2 s are in `tables.md`):

| sec | perp bid | perp ask | perp micro | perp age | OKX micro | OKX age | Coinbase micro | Chainlink | CL age | PM bid | PM ask |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.0 | 65437.2 | 65437.3 | 65437.30 | 0 | 65435.28 | 8 | 65427.56 | 65428.39 | 1120 | 0.92 | 0.93 |
| 0.1 | 65443.6 | 65443.7 | 65443.65 | 1 | 65435.30 | 8 | 65427.56 | 65428.39 | 1220 | 0.92 | 0.93 |
| 0.5 | 65443.6 | 65443.7 | 65443.62 | 1 | 65435.29 | 8 | 65430.82 | 65425.65 | 71 | 0.92 | 0.93 |
| 1.0 | 65443.6 | 65443.7 | 65443.69 | 23 | 65441.29 | 9 | 65431.66 | 65425.65 | 571 | 0.92 | 0.93 |

What to see: at 0.1 s Binance's perp jumped 6.4 USD (10 bp); OKX shows the same jump only at 1.0 s on our
clock (its quote at 0.1–0.9 s is fresh, age 8 ms, and simply has not moved: OKX **lagged** here, it was
not stale); Coinbase crept up in steps (its ticker emits on trades, so between trades its age grows);
Chainlink's value is 1.1–1.5 s old and belongs to a price from before the move. The microprice differs from
the mid by the size imbalance: at 0.0 s the ask had 0.055 BTC against 7.686 on the bid, so the micro sits
at the ask (65437.299). Polymarket's Up market did not move in this second (0.92 / 0.93).

## 3. Coverage: how much of the day is usable

![coverage](s0/coverage.png)

| day | recorded h | all six venues clean | clean stretches | ≥ 15 min | longest |
|---|---|---|---|---|---|
| 11-13 | 3.0 | 2.85 h (95.1 %) | 5 | 3 | 60 min |
| 11-14 | 24.0 | 23.66 h (98.6 %) | 76 | 29 | 119 min |
| 11-15 | 14.0 | 12.91 h (92.2 %) | 30 | 16 | 60 min |

"Six venues" = the proposed first set `bn_perp + bn_spot + okx + bybit + cb + chainlink` (§10). Per source on
11-14: Binance perp 98.8 % clean (23 silences = 422 s, 39 stale buckets = 568 s), Binance spot 99.7 %, OKX
99.5 %, Bybit 99.5 %, Coinbase 99.5 %, Hyperliquid 99.0 % (9 reconnects: venue-side 502s), PolyBolt
Chainlink/TWAP/Pyth 99.5–99.6 %, RTDS Chainlink **79.0 %** (8 198 s of silence; the 20 s zombies plus the
dead hours before the watchdog was deployed on the morning of 11-14).

How to read the Gantt: the orange bars line up across sources at 03:00, 09:20, 18:00 — those are not
venue outages, they are **our hour rotations and VPS deploys** (every source goes quiet for a few seconds at
once). A cut that appears in one source only is that venue's. The grey RTDS blocks are the hours it was
dead. The 11-15 chart ends at 14:00 because hours are parsed only once closed.

note (skill 1, data quality): a desk never trusts a coverage number alone; it asks what the *closed*
time looks like. Here the silence cuts are 5–20 s each, spread through the day, never clustered at the
busy hours, so they do not bias a lead–lag estimate. The one thing that does cluster is the stale cut on
Binance perp (next section).

## 4. Staleness: the lag priors

![staleness by hour](s0/staleness_hourly.png)
![staleness quantiles](s0/staleness_quantiles.png)

Pooled over 51 hours (11-13 21:00 → 11-15 24:00; ms):

| source | n | p50 | p95 | worst-hour p99 | p01 | negative |
|---|---|---|---|---|---|---|
| Coinbase BTC-USD | 8.7 M | **57** | 114 | 535 | 48 | 0 |
| Bybit perp | 1.6 M | **126** | 130 | 141 | 114 | 0 |
| Binance spot *(reconstructed stamp)* | 35.7 M | **128** | 176 | 716 | 72 | 0 |
| OKX perp | 6.8 M | **131** | 137 | 144 | 119 | 0 |
| Binance perp | 122.9 M | **133** | 642 | 17 020 | 118 | 0 |
| Pyth (PolyBolt) | 183 k | 154 | 161 | 188 | 143 | 0 |
| Chainlink (RTDS) | 148 k | 308 | 445 | 521 | 146 | 0 |
| Hyperliquid | 1.6 M | 361 | 504 | 1 398 | 281 | 0 |
| Chainlink (PolyBolt) | 183 k | 1 162 | 1 744 | 2 081 | 724 | 0 |
| TWAP60 (PolyBolt) | 183 k | 1 265 | 1 812 | 2 202 | 792 | 0 |

**Binance spot's stamp is reconstructed** (D-047): its `bookTicker` carries an update ID but no time, so the
grid places each update inside the spot depth@100ms message whose ID range holds it, by its position in that
range. Validated on the perp, where true times exist: median error +0.8 ms, 90 % within −26…+19 ms. Read its row
accordingly: the median (128 ms, next to the perp's 133 ms from the same exchange) is a delivery delay; the
**width is mostly reconstruction error**, not our pipe: about 8 % of spot updates show less than 100 ms, which is
physically impossible (the perp's floor from the same exchange is 117 ms).

**What the numbers say.**
- The three Asian perp venues are the same path: p50 127–133 ms, and OKX/Bybit are *tight* (p99 only
  10 ms above p50). That is the physical Tokyo → Falkenstein transit. There is no time-of-day shape worth
  modelling for them (the thick lines in the top panel are flat): $\ell_i$ for OKX and Bybit is a constant.
- Coinbase is 58 ms (US East → Germany), p99 at the US open hours (14–17 UTC) 300–350 ms: a mild hour
  shape, and its ticker is trade-driven so its *age* is what varies, not its transit.
- Hyperliquid's 364 ms is its block time; expected, constant.
- **Binance perp is not tight.** p50 133 ms but p95 714 ms, and three hours of 11-14 (14, 20, 21 UTC) have
  p99 of 3.9 s, 17 s and 4.6 s. These are the hours with 160–183 k frames a minute on this one stream. At
  those minutes the recorder's queue peaked at 1 400–1 800 frames (`feeds_health`), OKX on the same event
  loop stayed at a p99 of 144 ms, and the `stale` rule closed 568 s of the day. So the delay is **after**
  Binance emitted the frame and **specific to this socket**: the asyncio loop cannot drain 3 000 frames/s
  of one connection plus everything else, and frames wait in the socket buffer before they are stamped.
  This is our `L_feed`, not Binance's. It is the first concrete S0 result for the engine: the fastest stream
  needs its own process (or a reader thread that stamps before the loop), and the stale cuts must stay in
  the clean windows until then. Not fixed in this step; it is listed in §10.
- The reference prices: PolyBolt's `ts` is the oracle's observation second, and the value reaches us a
  median 1.16 s later (p01 0.72 s): that is the Chainlink aggregation + PolyBolt path, the number every
  settlement forecast has to carry. Pyth through the same PolyBolt path is 154 ms: the two oracles differ by
  a second in how fresh they are, which is why Pyth is in the venue set as a leading indicator of Chainlink.
  RTDS Chainlink carries the identical values (0 of 457 005 same-second pairs differ beyond 1e-6) and
  arrives 221 ms *after* PolyBolt at the median: PolyBolt is the feed to use; RTDS stays as the check.
- No negative staleness anywhere: no venue clock runs ahead of ours. The clock-offset caveat from the plan
  does not bite on these venues.

note (skill 5, data staleness): a desk reads this table as three numbers per source: p50 = the lag to put in
the model, p99 = how often the quote is unusable, the gap between them = whether the source needs a "stale,
ignore" rule in the live engine. Here Binance perp needs that rule today; the others do not.

## 5. Quote age and cross-venue gaps

**Age at a random clean grid point** (11-14, ms): Binance perp p50 10 / p99 191; OKX 18 / 283; Binance spot
27 / 558; Coinbase 61 / 791 (trade-driven ticker); Hyperliquid 71 / 759; Bybit 94 / 314 (its ticker is
throttled to ~100 ms); Chainlink and TWAP 504 / 1 495 (once a second, so a uniform 0–1 s age: 14 % of grid
points are > 1 s old); Pyth 514 / 955; **Polymarket 15m Up 874 / 67 800**: 47 % of grid points are more than
1 s old, 13 % more than 5 s. The Polymarket book is a slow object compared with every BTC source; that is
the asymmetry the whole nowcast rests on.

![gaps](s0/gaps_day.png)

Gap of each source to Binance perp's microprice, bp, on clean points of both (11-14; mean ± std; p01 / p99):

| source | mean | std | p01 | p99 | reading |
|---|---|---|---|---|---|
| Binance spot | +4.42 | 0.64 | +2.9 | +5.9 | perp below spot: the perp–spot basis, funding negative that day |
| OKX perp | −0.33 | 0.83 | −2.3 | +1.4 | same instrument, same basis |
| Bybit perp | −0.17 | 0.87 | −2.5 | +1.7 | ″ |
| Hyperliquid | −0.14 | 1.33 | −3.7 | +3.6 | wider: thinner book, 364 ms block time |
| Coinbase BTC-USD | −4.32 | 1.31 | −6.8 | −1.4 | in USD; USDT/USD was 0.9991 → **+4.75 bp after the basis**, i.e. equal to Binance spot |
| Chainlink | −4.42 | 2.11 | −9.2 | +1.8 | a USD spot index: equals Coinbase |
| Pyth | −3.95 | 1.47 | −6.7 | +0.2 | ″, tighter (fresher) |
| TWAP60 | −4.29 | 6.35 | −22 | +14 | a 60 s average: lags every move by ~30 s by construction |

Two structural facts fall out, both needed for the filter's offsets $\mu_i$: (1) there are two price
levels in the data, a USDT perp level and a USD spot level, 4–5 bp apart on 11-14, 6–7 bp on 11-13, 1–2 bp
on 11-15 (the basis moves: it is a state variable, not a constant); (2) Coinbase, Chainlink and Pyth agree
once the USDT/USD rate is applied, so the settlement source lives on the **USD spot** level, and the perp's
lead must be read net of a basis that changes through the day (bottom panel: the USD sources drifted from
−7 bp to 0 over 11-15's morning). The −6 bp Coinbase/Chainlink spike at 01:50 on 11-15 and Hyperliquid's +6
bp spike at 08:40 on 11-14 are real one-minute dislocations, not data errors (all sources clean there).

note (skill 5, basis and settlement currency): the market settles on a USD index while the fastest signal
is a USDT perp. A nowcast that ignores the USDT/USD rate carries a bias of the size of today's basis, 4 bp,
which at the ATM sensitivity of the plan (≈ 2.7 ¢ per bp at 5 min) is 10 ¢ of Polymarket price. The
basis has to be a state of the filter, estimated live from Coinbase's USDT-USD book.

## 6. A 10 s window, every source

![example](s0/example_10s.png)

The busiest 10 s of 11-15 (09:02:50 UTC, +50 bp in 8 s). What to look at, in order:
1. At 2.0 s Binance **spot** (orange) moves first, the three perps 100–200 ms later, Coinbase and
   Hyperliquid ~300 ms after that, Pyth 500 ms, Chainlink 1.5 s. At the big step at 7.7 s Bybit prints
   first (its ticker reached us a bin earlier), then Binance perp and OKX together, Coinbase 100 ms later,
   spot 300 ms later. The order is not fixed; it is what S2 measures properly.
2. Chainlink (black) reaches only +13 bp of a +45 bp move after 2 s; its update rule (deviation threshold
   and heartbeat) plus the 1.2 s path make it a smoothed, late picture. The 60 s TWAP (grey) sits at −14 bp
   the whole time: with 50 s of the window's average still to come, that is where settlement risk lives.
3. The Polymarket Up market (bottom): 0.92/0.93 → 0.93/0.94 at 2.3 s (0.3 s after the first BTC move
   reached us) → 0.94/0.95 at 6.3 s → 0.95/0.96 at **7.7 s, the same bin as Binance's jump on our clock**.
   Whoever moved that book saw the jump no later than we did, and we see Binance 130 ms late. The makers'
   reaction time is at most our transit. That is the diagnosis of 11-11 ("takers ~1 s ahead") seen at 100 ms
   resolution: part of it is simply that the VPS is in Germany.

## 7. Anomalies, and what was dropped or clipped

Counted on clean grid points (full table in `tables.md`):
- Crossed or locked books: **0** on every venue, every day. Non-positive sizes: 0.
- 100 ms moves > 30 bp on a fresh update: 0–5 per source per day, all during the same two bursts; > 100 bp:
  one, on RTDS Chainlink (the first value after a dead hour; the window was closed anyway).
- Prices outside ±2 % of Binance perp inside clean windows: 0.
- Polymarket: 0 crossed; 91 401 of 860 133 grid points (11 %) have a one-sided book (bid 0 or ask 1.00),
  all in the last minutes of windows where one side is certain: legal, kept, flagged by the `one_sided`
  count. 96 of 96 windows on 11-14 have quotes.
- The two Chainlink feeds agree exactly; `ts_price` went backwards 4 times on RTDS (replayed values after
  reconnects, inside closed windows).
- Reconnects on 11-14: RTDS 71 (the zombie subscription, every 10–40 min, exactly 20 s of silence each,
  recovered by the watchdog; the snapshot after reconnect refills 59 s of prices, so 1 % of Chainlink
  seconds are lost, but 20 s of activity trades per event are gone), Hyperliquid 17 (venue 502s), Coinbase 5,
  Bybit 4, Deribit 4, PolyBolt 3 + 3, OKX 2.

**Dropped, by rule, with the count visible:** PolyBolt/RTDS snapshot replays on (re)connect (they are
values true a minute ago delivered now; keeping them would read as a 60 s staleness burst); rows with a
null bid or ask (Bybit ticker deltas before the first full quote of an hour); the main recorder's reconnect
marker rows in `spot_quotes`. **Forward-filled:** Bybit ticker deltas carry only changed fields, so bid/ask
/sizes are filled from the last full value (a delta with a new bid and no ask means "ask unchanged").
**Not clipped:** no price, size or staleness value was winsorised or capped anywhere; the clean windows close
bad intervals instead, and every closed second carries its reason. **Carried:** each hour's first rows take
the previous hour's last state; a source with no update for a whole hour (OKX on 11-15 13:00, not yet
closed) is carried with its age growing, and its clean window says `no_data`.

Known gaps in the tables themselves: `checks.md` pools only the hours parsed in that run, so 11-14 shows
Binance perp bbo as 0/24 because its hours were parsed by the earlier (killed) run; the Polymarket row of the
grid has no sizes (the `best_bid_ask` event carries none; the replayed book does, D-035) and so no
microprice yet.

## 7b. How BTC prices move: fat tails, signature plot, time of day

Chart: `research/s0/returns.png`; numbers: `returns.csv`, `vol_by_hour.csv` (log returns of each source's
microprice, inside that source's own clean windows, pooled over the three days).

- **Fat tails, shrinking with horizon.** Excess kurtosis of Binance perp returns is 133 at 100 ms, 28 at 1 s,
  7 at 10 s and about 5 at 1–5 min (a Gaussian has 0). Moves beyond $4\sigma$ happen 0.7 % of the time at
  1 min, about 100 times the Gaussian rate. Every venue shows the same curve.
- **Most of the 1-minute tail is the day changing pace.** Dividing each 1-minute return by its own hour's
  $\sigma$ cuts the kurtosis from 6.2 to 1.6 (that $\sigma$ uses the same hour, so it is an upper bound on
  what a volatility model can do). A trailing 10-minute $\sigma$, which is what a live model has, does not
  help at all (6.3): volatility steps up abruptly, faster than a 10-minute window notices. At 1 s the tail
  stays fat (21) whatever we divide by: those are single sweeps, not regimes.
- **Signature plot below 1.** Variance per second measured from 100 ms returns is 64 % of the 5-minute value
  on Binance, 60 % on Coinbase, 55 % on Hyperliquid; it reaches the plateau around 10–30 s. Short-horizon
  returns are positively autocorrelated: a move arrives in several steps over seconds, the opposite of
  bid–ask bounce. OKX is closest to a random walk (89 %). Chainlink's 1 s variance is 61 % of its 5-min value:
  the oracle smooths.
- **Time of day.** $\sigma$ of 1 s returns ranges 0.6–1.9 bp by UTC hour (mean of 2.5 days): quiet 05–07 and
  10–12, busy 14–17 (US open at 14:30 UTC in winter) and around 02 and 22. Two of the three peaks are single
  events on single days, so the shape is not reliable until a few weeks are in.

**For the model:** (1) estimate $\sigma$ from returns of 10 s or longer, or correct for the
autocorrelation; $\sigma$ from 1 s returns scaled by $\sqrt{T}$ is about 7 % too low for Binance and 22 %
too low for Chainlink, and the binary price $\Phi(d_2)$ is directly sensitive to it. (2) The filter's
process variance $q$ must move within minutes, not hours; a trailing window is too slow. (3) Errors and
innovations will be heavy-tailed at sub-second scale, so the filter needs either a robust update (Student-t
or a gate on outliers) or a jump term, or a single sweep drags the estimate.

## 8. First hints for the model (a teaser, not a result)

Correlation of 100 ms log returns of each source with Binance perp's, at lags −5 … +5 s, each source
inside its own clean windows, on **two clocks** (`leadlag_clocks.csv`; S2 does this properly with
Hayashi–Yoshida on event times):

- **venue**: every source re-binned on its own timestamp (oracles on the second their value is for). This
  is who moved first at the source, the same for every participant wherever they sit. It is the clock for
  lead–lag and for the filter's $\ell_i$ (D-046).
- **receive**: our 100 ms receive grid. It adds our delivery delay to every source, so it answers "what did
  we know when", not "who led".

| source | best lag, venue | best lag, receive | our extra delivery delay vs Binance perp (p50) | corr at best, venue | Σ corr source later / earlier, venue |
|---|---|---|---|---|---|
| OKX perp | 0 | 0 | −3 ms | 0.72 | 0.40 / **0.54** |
| Bybit perp | 0 | 0–100 ms | −6 ms | 0.69 | 0.45 / **0.58** |
| Coinbase | **+100 ms** | 0 | −75 ms | 0.51 | **1.12** / 0.42 |
| Hyperliquid | +500 ms | +700–800 ms | +230 ms | 0.24 | 1.66 / 0.26 |
| Pyth | +500–800 ms | +600–800 ms | +20 ms | 0.12 | 1.56 / 0.23 |
| Chainlink (PolyBolt) | **+800–1 000 ms** | +1 900–2 200 ms | +1 030 ms | 0.12 | 1.67 / 0.18 |
| Chainlink (RTDS) | +800–900 ms | +2 100–2 500 ms | +175 ms (on top of the oracle's own) | 0.12 | 1.62 / 0.15 |

Ranges are over the three days. Binance spot, rerun with its reconstructed stamp (D-047): best lag 0 on both
clocks, corr at best 0.56–0.63 on the venue clock, Σ corr source later / earlier **1.30 / 0.69, 0.79 / 0.45,
0.65 / 0.31** (11-13, 11-14, 11-15): spot follows the perp inside the 100 ms bin on every day.

Readings, each to be tested, none to be believed yet:
- **The receive clock was biased by about our delivery delay, as expected.** Receive lag − venue lag ≈ the
  extra delivery delay: Chainlink 1.9–2.2 s → 0.8–1.0 s (delay +1.03 s), Hyperliquid 0.75 → 0.5 s (+0.23 s).
  The two Chainlink copies, which carry the same oracle values, disagreed on the receive clock (1.9 vs 2.3 s)
  and agree on the venue clock (0.8–0.9 s): the cleanest check that the venue clock removes our pipe.
- **The bias can hide a lag, not only add one.** Coinbase reaches us 75 ms before Binance perp, so on our
  clock it looked in sync; at the source it moves 100 ms *after* Binance perp, every day.
- **OKX and Bybit returns slightly precede Binance perp's on the venue clock**, on all three days
  (Σ earlier > Σ later). This is the first real lead–lag hint, and also the most fragile: at this
  resolution a few ms of clock offset between venues, or a difference in what each venue's stamp means
  (match time vs push time), would produce it. S2 tests it on event times with the clock caveat explicit.
- **Binance perp leads Binance spot.** This is the one comparison with no clock caveat between venues: both
  are stamped by Binance's clock, so only the reconstruction error (±10–25 ms, symmetric) is in it, and
  symmetric noise lowers correlations but cannot create a direction. The asymmetry is twice as strong on the
  venue clock as on ours, on all three days. It fits the usual picture of BTC price discovery in perps.
- **Correlation at lag 0 rises on the venue clock** (OKX 0.64 → 0.72, Bybit 0.49 → 0.69): our delivery jitter
  was blurring a synchronous relationship. Part of the "noise" between venues was our pipe.
- **For the filter:** first priors on the venue clock are $\ell_{\text{okx}} \approx \ell_{\text{bybit}} \approx 0$,
  $\ell_{\text{cb}} \approx 0.1$ s, $\ell_{\text{hl}} \approx \ell_{\text{pyth}} \approx 0.5$ s,
  $\ell_{\text{chainlink}} \approx 0.9$ s. The receive delays from §4 are added back only at the engine stage,
  as a known constant per source.

## 9. What to look at, as a learner (the checklist I used)

For every feed, in this order, before any modelling:
1. **Two stamps or one?** If the venue sends no timestamp (Binance spot `bookTicker`), you can never
   separate "the venue was late" from "the market was quiet". Prefer streams with a stamp; failing that, look
   for a sequence number that links the stream to one that has a stamp (D-047), and validate the link where
   the truth is known.
2. **Staleness p50 vs p99.** p50 is physics (distance), p99 is plumbing (queues). A source whose p99 is far
   above its p50 (Binance perp here) will give you phantom "leads" from the other venues in busy minutes.
3. **Negative staleness** = a clock problem. None here, but check it on every new venue.
4. **Age distribution on the grid.** It tells you the cadence: Chainlink uniform 0–1 s (clocked), Coinbase
   trade-driven, Polymarket seconds to minutes. A model must weight a quote by its age, not by its venue name.
5. **Cuts that line up across sources** are yours (rotations, deploys); cuts in one source are the venue's.
6. **Gaps between sources**: a constant offset is a unit or basis (USD vs USDT, perp vs spot); a slowly
   drifting one is a state variable; spikes with all sources clean are real dislocations and are the most
   informative minutes of the day.
7. **A single busy window on the grid, by eye.** Who moves first, who stair-steps, who smooths. The 10 s
   chart above is worth more than the correlation table for forming the hypotheses S2 will test.
8. **Count what you dropped** and make sure the count is in the output. "Clean" without a count is a claim.

## 10. Checkpoint for Yehor, and next steps

**Proposed first venue set for S1 (the filter):** `bn_perp`, `bn_spot`, `okx`, `bybit`, `cb` (with
`usdt` for the basis), `chainlink`, `pyth`. Reasons: the four fast venues are the information; Coinbase
and Pyth give the USD level and a 1 s-fresher view of the settlement source; Chainlink is the target's own
input. Left out of the first set: Hyperliquid (364 ms block time, wider gaps, 17 reconnects; add later as a
test of "does a slower venue still carry information"), TWAP60 (a derived series we can compute ourselves
from Chainlink and must forecast, not observe), RTDS Chainlink (identical values, later).

**Decide:** (a) the set above, or a change to it; (b) whether the Binance perp stale cuts (568 s on 11-14)
are acceptable as excluded time until the recorder fix, or whether the fix comes before S1.

**Next:**
1. Recorder: move `binance_perp_bbo` to its own process (or stamp in a reader thread) and add the event-loop
   lag to `feeds_health` as the main recorder has; re-measure the p99 (target: tight like OKX). RTDS: lower
   `idle_s` to 10 s so a zombie costs 10 s, not 20.
2. S1 (11-17 → 19): fit $r_i^2$, $\ell_i$, $\mu_i$ on the clean intersection, with the basis as a state;
   first innovation diagnostics by hour and by vol tercile.
3. Add the 15m book's sizes (microprice) to the grid from the replayed book once D-037's per-day artifacts
   land in the refresh.
4. Rerun this note daily (`polymm-feeds s0 --days …`); the hour-of-day shapes need a week before they mean
   anything, and a weekend and a macro release before the stale bands are final.
