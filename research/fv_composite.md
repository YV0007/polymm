# Fair value: the perp composite as the BTC source, judged against the Binance perp (2026-11-26)

Days 2026-11-14 → 2026-11-24, 9 walk-forward folds, the eight core features `m0,m1,m2,m3,m4,u0,u1,b0`, W2, same code, same
machine (laptop, 5.6 min for the four judges after a 5 min cache build). Baseline rerun as `reports/fv/perp_base9/` (hash
`f3ac9ff9dd79`) now that the 11-23/11-24 events are local: **9 paired test days** (D-066's server run had 9; the 11-26 evening
tests had 8). Composite runs: `comp_eq` (equal weights, hash `d13e839382d7`), `comp_prec` (precision weights, `46672ceff07f`),
`comp_bnokx` (Binance + OKX only, precision, `c9934dda7316`). Comparison script `research/fv/composite_compare.py` →
`research/fv/composite_{paired,betas,weights,implied_realised}.csv`. Code: `src/polymm/fv/composite.py`, `config.py`
(`BTC_SOURCE = "composite"`, `_COMPOSITE`), `data.py` (`btc_bins` dispatch), `__main__.py` (`--composite-weights`,
`--composite-venues`); tests `tests/test_fv_composite.py` (6). Nothing promoted, nothing committed (promotion is a separate decision).

## What was built

- **Three venues on the 100 ms clock.** Binance perp `bookTicker` (per event, `venue_bins`), OKX `bbo-tbt` (`okx_bbo`, 10 ms
  pushes, `venue_bins`), Bybit's **top of the 50-level book** rebuilt from `bybit_book` snapshot + delta rows
  (`replay_bybit_top`: one dict per side, reset on a snapshot or a new connection, best = max(bids) / min(asks) after every
  frame; the venue deletes every level that leaves the window, so both dicts hold exactly 50 keys and no top was ever
  crossed on the hour checked). Not the 100 ms ticker the grid uses. 24–54 s a day at 0.9 GB peak.
- **Increments, not levels.** $\Delta c_t = \sum_i w_{i,t}\,\Delta\ln v_{i,t}$ over the venues valid at $t$ and $t-1$
  (quote at most 0.7 s old, outside the 2 s reconnect warm-up), weights renormalised per bin; a stale venue is dropped, never
  a zero increment. $\ln c$ starts at Binance's first valid bin and cumulates; a bin where no venue has a 1-bin increment is
  bridged by the heaviest venue valid at both ends. Downstream (σ, slope, bands, Kalman, `spot_ok`) unchanged.
- **Precision weights, walk-forward.** Three-cornered hat on the previous day's increments where all venues are valid
  ($\mathrm{Var}(\Delta B)$ = mean pairwise covariance, $\mathrm{Var}(\Delta e_i) = \mathrm{Var}(\Delta v_i) - \mathrm{Var}(\Delta B)$,
  floored at 2 % of $\mathrm{Var}(\Delta v_i)$, $w_i \propto 1/\mathrm{Var}(\Delta e_i)$); equal weights on the first day.
- **Per-venue bin frames cached** (`reports/fv/cache/composite/venue_bins/<table>/<day>.parquet`, ~10 MB each) so the three runs
  and the previous-day fits read the same frames and the 4 GB of OKX/Bybit partitions could be evicted after one pass (D-063).

## Prediction vs outcome

| quantity | prediction (before) | perp (`perp_base9`) | composite, equal | composite, precision | Binance + OKX | verdict |
|---|---|---|---|---|---|---|
| cent RMSE, all rows, 0.25 s | −1 to −3 % | 0.5181 | 0.5090 (**−1.76 %**, 9/9, t −6.2) | 0.5095 (−1.67 %, 8/9, t −5.8) | 0.5139 (−0.82 %, 8/9, t −3.4) | **confirmed** |
| cent RMSE, all rows, 1 s | −0.5 to −2 % | 1.4533 | 1.4296 (**−1.63 %**, 9/9, t −10.7) | 1.4322 (−1.45 %, 9/9, t −8.7) | 1.4419 (−0.78 %, 8/9, t −4.2) | **confirmed** |
| cent RMSE, jump rows, 0.25 s / 1 s, per-source rows | (not written) | 0.7925 / 1.7265 | +0.78 % (4/9) / −1.55 % (8/9) | +0.98 % (3/9) / −1.17 % (7/9) | +1.38 % (2/9) / −0.21 % (6/9) | not comparable: different rows (caveat 1) |
| cent RMSE, jump rows, 0.25 s / 1 s, **row-matched** (jump rows defined on the composite for both, `perp_base9_jc`) | (not written) | 0.8086 / 1.7469 | 0.7987 (**−1.23 %**, 7/9, t −3.5) / 1.6997 (**−2.70 %**, 8/9, t −6.8) | — | — | **better on jumps once the rows match** |
| cent RMSE, last minute, 0.25 s / 1 s | (not written) | 2.488 / 6.372 | −0.78 % (6/9) / −0.87 % (7/9), t −1.3 / −1.6 | −0.71 / −0.71 % | −0.35 / −0.39 % | no change (R² there is 1–5 %) |
| β(m0, 0.25 s) | +5 to +10 % | 0.451 ± 0.011 | **0.493 (+9.3 %)** | 0.495 (+9.8 %) | 0.476 (+5.5 %) | **confirmed** |
| β(m0, 1 s) · plateau | — | 0.885 · 1.146 | 0.994 (+12 %) · 1.329 | 0.992 · 1.323 | 0.942 · 1.254 | less attenuation at every horizon |
| β(b0, 0.25 s) | — | −0.702 | −0.808 | −0.805 | −0.764 | the size term grows with the cleaner move |
| margin over the Kalman, 0.25 s / 1 s (¢) | — | +0.0050 (8/9, t 2.8) / +0.0113 (9/9, t 6.4) | **+0.0082 (8/9, t 3.6) / +0.0197 (9/9, t 8.5)** | +0.0081 (t 3.4) / +0.0189 (t 7.6) | +0.0065 / +0.0147 | the Kalman gains too (0.5231 → 0.5172); the model's margin widens |
| sd(implied 2 s) / sd(realised 2 s), fit rows | 1.3 → toward 1.2 | 1.220 | 1.226 | (same series) | — | **not moved; the premise was wrong**, see reading 3 |
| precision vs equal weights | small margin or none → equal | — | −1.76 / −1.63 % | −1.67 / −1.45 % | — | **equal weights win by a hair → equal is the recommendation** |
| Bybit's weight vs OKX's | comparable | — | — | Bybit 0.20–0.33 (mean 0.27), OKX 0.21–0.36 (0.26), Binance 0.39–0.60 (0.47) | OKX 0.30–0.48 | **confirmed** |

Series facts (D-066 style): 1 s realised sd on 11-24 1.063 → 1.059 (equal) / 1.053 bp (precision); on 11-23 1.204 → 1.130 / 1.112;
1 s moves ≥ 5 bp on 11-23 721 → 550 / 526 (so the jump-day set moves: 11-23 leaves it, 11-15 enters). Composite valid on 100 %
of grid rows every day (the 1.4 % undefined on 11-14 is the pre-day warm-up, no venue recorded before 11-14 00:00); all three
venues valid together 99.8–100 %; 0–1 bridges a day. 100 ms increment correlations between venues 0.34–0.72 (Binance–OKX
0.34–0.63, Binance–Bybit 0.44–0.64, OKX–Bybit 0.61–0.72; the two Asian venues co-move more with each other than with Binance).

### Weights and noise shares (`comp_prec`, fitted on the previous day; `research/fv/composite_weights.csv`)

| day | fit day | n bins | w Binance | w OKX | w Bybit | noise share Binance | OKX | Bybit | mean &#124;ln c − ln B&#124; bp |
|---|---|---|---|---|---|---|---|---|---|
| 11-14 | — (equal) | — | 0.333 | 0.333 | 0.333 | — | — | — | 1.81 |
| 11-15 | 11-14 | 863 044 | 0.485 | 0.213 | 0.302 | 0.30 | 0.49 | 0.41 | 0.40 |
| 11-16 | 11-15 | 875 269 | 0.508 | 0.223 | 0.270 | 0.23 | 0.41 | 0.36 | 0.68 |
| 11-17 | 11-16 | 875 459 | 0.491 | 0.239 | 0.269 | 0.26 | 0.42 | 0.40 | 0.42 |
| 11-18 | 11-17 | 874 507 | 0.558 | 0.216 | 0.227 | 0.23 | 0.44 | 0.42 | 0.29 |
| 11-19 | 11-18 | 875 478 | 0.596 | 0.208 | 0.196 | 0.21 | 0.44 | 0.45 | 0.88 |
| 11-20 | 11-19 | 875 247 | 0.406 | 0.360 | 0.234 | 0.33 | 0.36 | 0.46 | 3.94 |
| 11-21 | 11-20 | 875 237 | 0.441 | 0.298 | 0.262 | 0.42 | 0.52 | 0.55 | 6.80 |
| 11-22 | 11-21 | 874 745 | 0.385 | 0.289 | 0.325 | 0.37 | 0.44 | 0.41 | 0.57 |
| 11-23 | 11-22 | 874 764 | 0.455 | 0.273 | 0.272 | 0.36 | 0.48 | 0.48 | 0.60 |
| 11-24 | 11-23 | 875 759 | 0.411 | 0.280 | 0.310 | 0.47 | 0.56 | 0.54 | 0.98 |

Noise share = $\mathrm{Var}(\Delta e_i)/\mathrm{Var}(\Delta v_i)$: a third to a half of every venue's 100 ms increment variance is
its own noise, Binance the least. The shares rise on the volatile days (11-21, 11-24), when queues churn faster.

## Reading

1. **The gain is real, consistent and of the size predicted; it comes from attenuation, not from a new signal.** All-row
   RMSE falls 1.7 % at both quote horizons on 9 of 9 days (t 6–11), the fitted pass-through of the fresh band rises 9 % at
   0.25 s and 12 % at 1 s, and the plateau rises from 1.15 to 1.33. That is the errors-in-variables picture: a cleaner
   regressor gets a larger coefficient and the forecast carries less untransmitted noise. The margin over the Kalman widens
   from +0.005 to +0.008 ¢ at 0.25 s (t 2.8 → 3.6, at the "clearly" threshold) and from +0.011 to +0.020 ¢ at 1 s.
   **Caveat 1 (jump rows), resolved the same day:** the jump block was defined per source (|1 s move of its own series| ≥ 1 bp),
   so the composite's jump rows were a smaller, cleaner set of true jumps (2–6 % fewer rows a day: less venue noise crosses
   1 bp; 11-23: 721 → 526 moves ≥ 5 bp) and the two blocks were not the same rows. A row selected because its *own* series
   moved is a different row set per candidate, and the cleaner set holds larger true moves, whose residuals are larger in
   cents even for a better model (the residual scales with the move: $\operatorname{Var}(y-\hat y\mid\Delta)=\sigma_0^2+\kappa^2\Delta^2$).
   The fix is a jump reference fixed for every source: `--jump-ref composite` (`config.py` `_JUMP_REF`, enters the hash as
   `JUMP_REF`; `data.py` `ref_bins`, `series_on_grid`, `jump_flags`; only the row selection and the jump days move, lnB and
   every feature stay on the source). The perp rerun on the composite's jump rows (`perp_base9_jc`, hash `35499e4bac04`; jump
   rows identical on 6 of 9 days and within 0.1 % on the other three, where `score_ok` differs between the sources; the
   jump-day set becomes 11-14/15/21 for both) gives the row-matched answer: **jump rows 0.8086 → 0.7987 ¢ at 0.25 s (−1.23 %,
   7/9, t −3.5) and 1.7469 → 1.6997 at 1 s (−2.70 %, 8/9, t −6.8)**. The apparent +0.8 % at 0.25 s was the selection artefact,
   not an onset smear: on the same rows the composite is better on jumps than on the average row at 1 s. The two days it
   loses at 0.25 s (11-21 +0.8 %, 11-22 +0.04 %) are within a fold's noise. Table: `research/fv/composite_jump_matched.csv`.
2. **Equal weights beat precision weights by a hair (−1.76 vs −1.67 % at 0.25 s), as pre-registered.** The hat's weights move
   day to day (Binance 0.39–0.60) because the noise shares move with volatility, and a weight fitted on yesterday is a worse
   guess of today than a constant when the venues' noise levels are this close (shares 0.2–0.5 for all three). **Recommendation:
   equal weights**; the hat stays as a diagnostic (it is the honest measurement of each venue's noise share).
3. **The implied/realised ratio did not move (1.220 → 1.226) and could not have.** Implied = $s\,\Delta\ln B$ with
   $s \propto 1/(\sigma\sqrt{\tau})$ and σ the trailing sd of the same series: a cleaner series has a smaller σ and a larger slope,
   so $s\,\Delta\ln B$ is scale-free to first order. The 1.22 is a calibration of the digital's slope to the book's response
   (the moneyness pass-through of `fv_perp_tests.md` §1), not a noise fact. The prediction was written on the wrong premise;
   recorded so it is not repeated. (D-060's 1.3 was on the spot, with the spot's σ.)
4. **Two venues are half the gain** (−0.82 / −0.78 %): the third venue adds as much again, as the precision count says it should
   (three noises of similar size average to a third, two to a half).
5. **The level drifts from Binance on volatile days.** Mean |ln c − ln B| is 0.3–1.2 bp on nine days but 3.9 bp on 11-20 and
   6.8 bp on 11-21: the venues' bases to Binance wander intraday and the composite, anchored once, follows the weighted basis.
   For the increments (every feature) this is irrelevant; for the slope's moneyness it is a 4–7 bp level error on top of the
   perp's own uncorrected 5 bp basis to the strike (D-066). A slow re-anchor (mean-revert ln c toward ln B with a 5-minute
   half-life: ≤ 0.001 bp per 100 ms step, two orders below a 1 s move) removes it without a jump; to build before promotion.

**note (skill 5, cross-venue fair value):** a desk reads this as the classic clock-comparison problem (the three-cornered hat
of Gray & Allan): with three noisy readings of one truth and independent noises, three covariances identify the truth's
variance and each reader's noise. The numbers that matter are the noise *shares* (0.2–0.5 here: no venue is clean), the
venue correlations (0.3–0.7: far from 1, so averaging pays), and the weights' stability (they move with volatility, so a
fitted weight needs a longer window than one day or none). The common mistake is to average *levels*, which jumps whenever a
venue drops out and mixes the venues' bases into the price; and to expect a noise fix to change a slope-calibration ratio.

## What a desk takes from it

- A single-venue BTC feature is 1.7 % worse in cent error than it needs to be, and 10 % attenuated; the fix is cheap (two
  more public feeds, one dict replay) and already recorded. For the live engine it means three WebSocket feeds instead of
  one, with the Binance perp alone as the fallback when a venue drops.
- The gain is the same size as the effects the H-batch is testing (0–0.5 %), so the source should change **before or after**
  that batch, not inside it (E18: a run on another series never compares itself with an earlier one). Switching means
  rerunning the batch baseline once (90 s with the caches).
- Bybit's 20 ms book top is as good a source as OKX's 10 ms pushes; the 10 ms level-1 stream recorded from today (D-069)
  is its live form and should be tried once a week of it exists.

## Should the composite replace the perp as the harness source?

**Promoted 2026-11-26 evening (D-071; the re-anchor stays an open follow-up).** The verdict as written before the call: yes, with equal weights, after one small step: the slow re-anchor of reading 5 (the row-matched jump check of caveat 1
is done: the composite is better on jumps too, −1.2 % at 0.25 s, −2.7 % at 1 s). With the switch, fix `--jump-ref composite`
for every later run, so the jump block is the same rows whatever the source. The gain is consistent (9/9 days at both quote horizons), of the predicted size, and widens the margin over the
benchmark that decides acceptance; what it costs is a third contract hash and the two extra feeds in the pipeline. Timing is
Decision: a clean point between batches.

## Limits

- 11 days, 9 folds; one Bybit hour checked by hand for the 50-level invariant (the daily `bybit_book` gap check shows 0 gaps
  on the checked hour; a gap would leave a stale level in the dict until the next snapshot).
- The last-minute block is unchanged within noise (t −1.3 / −1.6).
- The composite's level is anchored once a day (reading 5); the perp's basis to the strike is still uncorrected (D-066).
- The precision weights use one previous day; a longer window was not tried (equal weights won, so it was not needed here).
- Bybit here is the 20 ms level-50 top; the 10 ms level-1 (`bybit_bbo`) starts 2026-11-26 13:02 UTC and is not in this run.
- Not rerun: the stream (`stream.py` would need the three venues on the burst server), the simulator A/B.

## Ops and footprint

Venue partitions fetched 2026-11-26 (`okx_bbo` 1.0 GB, `bybit_book` 2.8 GB, 11 days) and evicted after the cache build; the
caches (`reports/fv/cache/composite/`, 33 frames, 215 MB) stay. Cache build 11 days 5 min (0.9 GB peak); judges 83 s (perp, pieces
cached) to 4 min (composite); the whole run `ops/fv_composite_run.sh` 5.6 min on the laptop. The Binance perp days stay on the
laptop until Sunday's evict.
