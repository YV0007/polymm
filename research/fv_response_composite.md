# The book's own delay after a BTC jump, measured on the composite (2026-11-27)

**Question.** The S1 response curves (`research/s1/pm_vs_btc.png`, `pm_response.png`) were built on the
Binance perp alone. Part of "the book follows over ~1 s" could be perp noise the book was right to ignore. On the
equal-weight composite (D-070/071), how much delay is left? That number is the room on the lead–lag.

**Method.** The S1 event study unchanged (`polymm.feeds.s1_discovery.response_hour`): a jump is a ≥ thr bp move of the
base series in one 100 ms bin; the response is the mean signed Polymarket mid move from the bin before the jump,
h = −1 s … +5 s, divided by the mean |jump|; hours are the independent units (mean ± SE across hours). Bases: the
Binance perp, the composite, OKX, Bybit, all from the composite's per-venue bin cache (`reports/fv/cache/composite`,
days 2026-11-14 → 11-24). The Polymarket mid from `events/tob` with the harness's own binning and `book_ok`, the first
30 s and last 60 s of every window masked (S1's `PM_EDGE_S`).

**Clock.** Everything here is on **our receive clock** (`ts_recv`, both sides), which is the harness's clock and the
engine's. S1 was on venue stamps (Binance stamp → Polymarket server stamp). The perp curve is recomputed on the receive
clock so that perp and composite are like-for-like; the receive-clock lag differs from S1's venue-clock lag by the
difference between our perp and our Polymarket feed latencies (perp p50 134 ms, S0).

**Row-matched split (the step-0 check the composite note left open).** Every perp ≥ 1 bp bin is labelled by whether
the composite also moved ≥ 1 bp in that bin (and vice versa). The response is reported for the matched and the
unmatched events separately: unmatched perp events are the venue-noise jumps.

## Predictions, written before the run (D-059)

Headline prediction, receive clock, ≥ 1 bp, days 11-14 → 11-24 (S1 perp, venue clock, 11-13 → 11-20: plateau 1.75 ¢/bp, t50 400 ms,
71,163 events in 147 h):

| quantity | perp (receive clock) | composite |
|---|---|---|
| events ≥ 1 bp per hour | ≈ 480 (as S1) | 35–50 % fewer: ≈ 250–310 |
| plateau at 5 s, ¢ per bp | 1.7–1.9 | **2.2–2.6** (the jump is more real, less attenuation) |
| share done at 100 ms | 0.12–0.18 | 0.12–0.18 (same) |
| t50 | 300–380 ms (shorter than S1's 400 by our feed-latency difference) | **within ± 50 ms of the perp's** |
| t80 | ≈ 700 ms | ≈ 700 ms |
| perp events also ≥ 1 bp on the composite | 55–65 % | — |
| plateau, perp events NOT matched by the composite | ≤ 1.0 ¢/bp | — |
| plateau, perp events matched | ≈ 2.4 ¢/bp | — |

The headline prediction: **the delay is the book's, not the perp's.** Stripping venue noise raises the amplitude (more
of the move is real) and leaves the timing where it is. If instead t50 shortens by more than 100 ms on the composite,
part of the apparent delay was the book waiting to see whether a perp move was real.

Second guess (2026-11-27, before the run): **faster on the composite** — the half-way time shortens.

## Results (run 2026-11-27 17:28 UTC, 11 days, 251 hours, 12 s on the laptop)

Files: `research/fv/response_composite_{table,agg,hours}.csv`, `…_matched_{table,agg,hours}.csv`, `response_composite.png`,
script `research/fv/response_composite.py`.

### ≥ 1 bp jumps, receive clock

| base | events | plateau 5 s, ¢/bp (± SE) | done at 100 ms | 300 ms | 500 ms | 1 s | t50 (interp.) | t80 |
|---|---|---|---|---|---|---|---|---|
| Binance perp | 126,154 | 1.79 (0.06) | 0.235 | 0.55 | 0.73 | 0.90 | 264 ms | 700 ms |
| **composite** | 103,530 | **1.98 (0.06)** | 0.207 | 0.53 | 0.71 | 0.90 | **281 ms** | 700 ms |
| OKX | 162,693 | 1.48 (0.04) | 0.241 | 0.56 | 0.73 | 0.90 | ≈ 300 ms | 700 ms |
| Bybit | 155,599 | 1.59 (0.05) | 0.231 | 0.55 | 0.72 | 0.89 | ≈ 300 ms | 700 ms |

### By jump size, composite

| threshold | events | plateau ¢/bp | done at 100 ms | t50 | t80 |
|---|---|---|---|---|---|
| ≥ 1 bp | 103,530 | 1.98 | 0.21 | 300 ms | 700 ms |
| ≥ 2 bp | 11,682 | 1.30 | 0.11 | 400 ms | 900 ms |
| ≥ 5 bp | 179 | 0.53 | 0.09 | 700 ms | 1,500 ms |

### Row-matched (≥ 1 bp)

| events | n | plateau ¢/bp | done at 100 ms | t50 |
|---|---|---|---|---|
| perp jump, composite also ≥ 1 bp | 67,504 (53.5 %) | 1.95 | 0.19 | 300 ms |
| perp jump, composite < 1 bp | 58,630 (46.5 %) | **1.57** | 0.31 | 300 ms |
| composite jump, perp < 1 bp | 35,959 | 2.01 | 0.24 | 300 ms |

### Verdict

1. **The delay is the book's own.** Stripping venue noise does not move the timing: half-way 264 ms (perp) vs 281 ms
   (composite), 90 % at 1 s on both, t80 700 ms on both, and the same on OKX and Bybit. Nothing in the ~300 ms was the
   book waiting to see whether a single-venue move was real. The second guess (faster on the composite) and the headline
   prediction (same timing within ± 50 ms): the prediction held; the guess did not.
2. **The composite raises the amplitude by 10 %**, 1.79 → 1.98 ¢/bp, with 18 % fewer events: fewer, more real jumps.
   Same size as D-071's β(m0) +9–12 %. Less than predicted (2.2–2.6): the single-venue attenuation is a tenth, not a
   third.
3. **"Unmatched" perp jumps are not noise the book ignores.** Prediction ≤ 1.0 ¢/bp; measured 1.57, i.e. 80 % of the
   matched response, and faster at 100 ms (0.31 vs 0.19). The three venues disagree on the *bin*, not on the move: a
   perp move of ≥ 1 bp whose composite is < 1 bp in the same 100 ms is mostly a move the other venues print in the next
   bin. Noise the book rightly ignores exists but is the minority. The composite-only jumps (perp < 1 bp) get the full
   2.01 ¢/bp: the composite flags real moves the perp under-sized.
4. **Clock.** On the receive clock the perp's t50 is 264 ms against S1's 338 ms on venue clocks; the 74 ms is our perp
   feed latency (p50 134 ms) net of the Polymarket feed's, as expected. The engine lives on the receive clock, so these
   are the operative numbers.
5. **Size (a preview of step 4).** Per-bp plateau falls with size (1.98 → 1.30 → 0.53) *and* the half-way time
   lengthens (300 → 400 → 700 ms): big moves are priced both partially and more slowly. Both amplitude and speed carry
   the size effect; the step-4 question is whether BTC's own reversal after large moves explains the partial part.

### Room on the lead–lag (how a desk reads it)

After a ≥ 1 bp composite jump the book will move 1.98 ¢ per bp in the end; at 100 ms after we see it (an order can land
about then on the receive clock) 21 % has arrived, so **≈ 1.6 ¢ per bp is still to come**, 0.93 ¢/bp at 300 ms. For a
≥ 2 bp jump: 1.30 ¢/bp × ≥ 2 bp, 11 % done at 100 ms → **≈ 2.3 ¢ per event still to come**. That is the gross markout
available before fees, queue and the book's own reversal; the harness regression is what turns it into a net number.
The common mistake: reading the 1.6 ¢ as "being right" when it is "being first" — it dies the day the book gets faster,
not the day the model gets worse.

Figure: `research/fv/pm_vs_btc_composite.png` (script `research/fv/response_composite_vs_btc.py`; the perp on the same clock in
`pm_vs_btc_perp_recv.png`), the S1 `pm_vs_btc.png` redrawn. On the receive clock "we see the jump" is h = 0 (the end of the bin we
received it in) and the order lands ≈ 25 ms later (D-031 one-way path), so the window is 25 → 281 ms. At landing the composite is 77 %
through its own 5 s move and the book 10 %: 1.77 ¢/bp still missing, 0.99 ¢/bp at the book's half-way point. The composite's own
curve keeps drifting after the jump bin (0.75 → 0.85 at 100 ms → 0.95 at 500 ms): that is the venues reaching the new level at
different times, averaged, and the book follows the composite, not the first venue.

### Prediction vs outcome (the lesson)

| quantity | predicted | measured | verdict |
|---|---|---|---|
| composite events vs perp | 35–50 % fewer | 18 % fewer | over-predicted the noise share |
| composite plateau | 2.2–2.6 ¢/bp | 1.98 | over-predicted; attenuation is ~10 % |
| t50 composite vs perp | within ± 50 ms | +17 ms | right |
| perp events matched by composite | 55–65 % | 53.5 % | about right |
| unmatched-perp plateau | ≤ 1.0 ¢/bp | 1.57 | wrong: bin disagreement, not noise |

The transferable lesson: on a 100 ms grid, "the venues disagree" is mostly *when within the bin*, not *whether*; a
noise argument needs the increments' correlation (0.42–0.59 at 100 ms, `fv_composite.md`), not the jump flags.
