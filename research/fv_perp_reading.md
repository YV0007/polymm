# The harness on the Binance perp: perp vs spot on the same eleven days (D-066)

> Runs: `polymm-fv --btc-source perp judge --days 2026-11-14..2026-11-24 --feats m0,m1,m2,m3,m4,u0,u1,b0 --name perp_bands_bend --leak`
> (hash `f3ac9ff9dd79`) and the same with `--btc-source spot --name spot_bands_bend_1114` (hash `7698048c702f`), W2 scored (D-062),
> on the burst server 2026-11-25 (22 day tables in 32 s, the two judges in 127 / 119 s side by side, the 8-horizon stream in 16 s;
> the 13 GB fetch took 57 min because the top-of-book layer is ~1 900 small files a day; 1 h 02 min of server, €0.76 billed).
> Generated reports: `research/fv_perp.md` (perp), `research/fv_spot_bands_bend_1114.md` (spot). Tables: `research/fv/perp_compare.py` →
> `research/fv/perp_{summary,d14,curves,folds,days,blocks}.csv`, figure `research/fv/perp_vs_spot.png`. Laptop smoke test of 11-20:
> `reports/fv/smoke/perp_vs_spot_1120.json`. Stream: `reports/fv/stream_perp/` (9 days, `meta.json`).

## 1. Why this run

Every BTC feature of the harness so far, and the stream behind the D-064 simulator A/B, was built from the Binance **spot**
`bookTicker` (`spot/spot_quotes`), because it was the only BTC series in the local store back to 11-07. The architecture (D-054)
names the **perp** as the primary source: S1 (D-048) measured that the Binance perp, OKX and Bybit co-lead price discovery and the
spot follows by ~25 ms with information share 0.10 against 0.25–0.32 per perp. This was never a decision entry. The question here
is not a new feature but the reference series itself: same eight features, same judge, same days, two sources.

**Prediction written before the run:** the perp should beat the spot on every day at both quote horizons on all rows, by a few
percent of RMS, most on the fresh band and on jump rows; the Kalman benchmark should also improve on the perp; the fresh-band
plateau, the band ordering and the sign of $b_0$ should not change.

## 2. The two series (11-20, laptop smoke test)

| | perp | spot |
|---|---|---|
| grid rows with a valid quote (≤ 2 s old) | 99.95 % | 99.99 % |
| 100 ms bins with an update | 843 709 | 803 110 |
| 1 s log-return sd | 1.22 bp | 1.15 bp |
| level: perp − spot, median (p5, p95) | −4.8 bp (−6.4, −3.4) | |
| correlation of the two series' returns at 100 / 200 / 500 ms / 1 s | 0.42 / 0.53 / 0.68 / 0.77 | |
| correlation of the fresh band $m_0$ between the two sources (fit rows) | 0.59 | |
| jump rows (|1 s move| ≥ 1 bp, scored) | 191 k | 159 k |

Two facts to carry: (1) at the 100 ms grid the two venues agree on less than half of a fresh increment, so the *fresh band* is a
different feature on the perp than on the spot; (2) the perp sits ≈ 5 bp below the spot (USDT perp vs the USD-level strike,
D-050), so the digital slope is evaluated 5 bp off the strike's moneyness; the median slope on fit rows is 3–13 % lower on the perp.
The fit absorbs a scale, not a moneyness shift; see §7.

## 3. Cent error by block, mean over the 9 common test days (RMS ¢)

Each source has its own Kalman benchmark (fitted on its own series). The jump and move blocks are defined on each source's own
1 s BTC move, so their rows differ slightly between the columns; the "all" block is the same rows up to 0.05 %.

| block | h | zero | Kalman spot | Kalman perp | model spot | model perp | perp vs spot | days perp better | t |
|---|---|---|---|---|---|---|---|---|---|
| all | 0.25 s | 0.576 | 0.542 | 0.523 | 0.535 | **0.518** | −3.1 % | 9 / 9 | 9.0 |
| all | 1 s | 1.559 | 1.491 | 1.465 | 1.477 | **1.453** | −1.6 % | 9 / 9 | 9.5 |
| jump | 0.25 s | 0.94–0.96 | 0.842 | 0.804 | 0.832 | **0.793** | −4.8 % | 9 / 9 | 4.7 |
| jump | 1 s | 2.09–2.15 | 1.859 | 1.773 | 1.812 | **1.727** | −4.7 % | 9 / 9 | 6.3 |
| 1–2 bp | 0.25 s | 0.81 | 0.730 | 0.706 | 0.714 | 0.693 | −3.0 % | 9 / 9 | 6.5 |
| 2–5 bp | 1 s | 2.43–2.49 | 2.081 | 1.962 | 2.026 | 1.901 | −6.2 % | 9 / 9 | 3.6 |
| ≥ 5 bp | 0.25 s | 2.13 | 1.775 | 1.791 | 1.814 | 1.798 | −0.9 % | 4 / 9 | 0.5 |
| ≥ 5 bp | 1 s | 4.97–5.09 | 3.512 | 3.652 | 3.665 | **3.498** | −4.5 % | 7 / 9 | 1.7 |
| last minute | 0.25 s | 2.516 | 2.493 | 2.473 | 2.498 | 2.488 | −0.4 % | 5 / 9 | 0.5 |

Gains against the benchmarks (D14, paired by test day, RMS ¢):

| vs | block | h | spot: gain, wins, t, tier | perp: gain, wins, t, tier |
|---|---|---|---|---|
| no-move | all | 0.25 s | +0.041, 9/9, 22.6, clearly | **+0.058**, 9/9, 16.5, clearly |
| no-move | all | 1 s | +0.082, 9/9, 27.4, clearly | **+0.105**, 9/9, 27.3, clearly |
| no-move | jump | 0.25 s | +0.125, 9/9, 12.4 | **+0.148**, 9/9, 11.0 |
| no-move | jump | 1 s | +0.336, 9/9, 11.6 | **+0.367**, 9/9, 11.3 |
| Kalman | all | 0.25 s | +0.0068, 9/9, 7.8, clearly | +0.0050, 8/9, 2.8, marginal |
| Kalman | all | 1 s | +0.0144, 9/9, 7.7, clearly | +0.0113, 9/9, 6.4, clearly |
| Kalman | jump | 0.25 s | +0.0102, 9/9, 5.1, clearly | +0.0110, 8/9, 2.8, marginal |
| Kalman | jump | 1 s | +0.0468, 9/9, 7.0, clearly | +0.0459, 9/9, 6.8, clearly |

Reading, in order:

1. **The source is worth more than the last feature.** Moving the same eight features from the spot to the perp cuts the all-rows
   RMS by 3.1 % at 0.25 s and 1.6 % at 1 s, on 9 of 9 days (t ≈ 9); on jump rows 4.7–4.8 %. The size term $b_0$ (D-065) was
   worth 0.6 % / 0.25 %. The gain over the no-move forecast grows by 40 % at 0.25 s and 29 % at 1 s.
2. **The Kalman benchmark gains too, and relatively more at 0.25 s.** Its grid point moves from κ = 0.16 ($t_{50}$ ≈ 0.40 s) on the
   spot to κ = 0.25 ($t_{50}$ ≈ 0.24 s) on the perp: the book absorbs the perp's move faster because the perp is closer to where the
   move is born. So the model's margin over the Kalman at 0.25 s narrows from +0.0068 (clearly) to +0.0050 ¢ (8 of 9, marginal);
   at 1 s it stays clear (9 of 9, t 6.4). Both candidates improved; the structural one took a larger share of the new information
   at the shortest horizon. This is a benchmark statement, not a loss: the model's absolute error fell on every day.
3. **The ≥ 5 bp block at 1 s, the one the Kalman had kept on the spot (D-065: 12 of 13 days), goes to the model on the perp:
   3.498 vs the perp Kalman's 3.652, 7 of 9 days; on the spot the Kalman still wins it 7 of 9.** The follow-up D-065 named (a size
   term on the 1 s sum) was mostly a source effect: a 5 bp spot move spread over a second is partly the spot catching up with
   the perp, which the bands then double count. On the perp the same block is served by the existing columns.
4. **The last minute and the ≥ 5 bp block at 0.25 s do not move.** The last minute is the settlement regime (D-049), not a
   BTC-lag regime; the largest moves at the shortest horizon are limited by the book's requoting speed, not by the source.

## 4. The curves: what moved and what did not

β at the quote horizons and the plateau, W2, mean ± fold sd over 9 folds:

| feature | β(0.25 s) spot → perp | β(1 s) spot → perp | plateau spot → perp |
|---|---|---|---|
| $m_0$ (0–0.2 s) | 0.437 → 0.451 | 0.882 → 0.885 | 1.22 ± 0.11 → 1.15 ± 0.11 ($t_{50}$ 0.44 → 0.38 s) |
| $m_1$ (0.2–0.5 s) | 0.099 → 0.129 | 0.236 → 0.296 | 0.40 → 0.48 |
| $m_2$ (0.5–1 s) | 0.031 → 0.049 | 0.108 → 0.148 | 0.22 → 0.27 |
| $m_3$ (1–2 s) | 0.018 → 0.028 | 0.059 → 0.088 | 0.11 → 0.15 |
| $m_4$ (2–5 s) | 0.00 → 0.00 | 0.00 → 0.00 | 0.06 → 0.06 |
| $u_0$ (own, 0–0.5 s) | −0.001 → −0.036 | −0.058 → −0.133 | −0.04 → −0.12 |
| $u_1$ (own, 0.5–2 s) | −0.023 → −0.030 | −0.066 → −0.086 | −0.03 → −0.05 |
| $b_0$ (size term) | −0.86 ± 0.02 → −0.70 ± 0.03 | −1.53 → −1.20 | negative on 9 of 9 folds, both |

- **Did not move:** the fresh band's β at the quote horizons (0.44 / 0.88 within a fold sd), the band ordering (monotone in age at
  every horizon), $m_4$ ≈ 0 (the 2–5 s control), λ = 0 on every fold on both sources, the sign and the 9-of-9 count of $b_0$,
  the Kalman gain (0.05) and pass-through (0.6), the leakage tests (shuffled targets 0.6126 at the zero forecast's 0.6128,
  features delayed 1 s no skill, future features 0.537 / 0.168: pass on both).
- **Moved:** the older bands carry 20–40 % more on the perp ($m_1$ 0.40 → 0.48, $m_2$ 0.22 → 0.27, $m_3$ 0.11 → 0.15). On the spot, a
  0.5 s old increment is partly the spot's own catching-up, which the book had already priced from the perp; on the perp the same
  increment is information the book is still absorbing. The own-move bands are three times more negative ($u_0$ plateau −0.04 →
  −0.12): with a better BTC reference, more of the book's unexplained own move is noise that reverts. The size term is a quarter
  smaller: the effective pass-through at 0.25 s is 0.42 / 0.29 / 0.24 at 1 / 5 / 25 bp on the perp against 0.39 / 0.24 / 0.18 on
  the spot; big perp moves transmit more faithfully because fewer of them are the spot's own noise.
- **Fresh-band drift across folds** (plateau of $m_0$ by test day, 2 → 10 training days): perp 0.92, 1.04, 1.13, 1.20, 1.24, 1.25,
  1.20, 1.18, 1.16; spot 1.00, 1.08, 1.18, 1.26, 1.31, 1.33, 1.28, 1.26, 1.24. Same shape, the perp 5–8 % lower throughout;
  the rise over the first folds is the fit settling with more days, the dip after 11-21 (the jump day) is real on both.
- **W3 (Huber) shrinks $m_0$ and $b_0$ by a fifth to a third on both sources** (D13 fails for W3 as in D-065); W1 agrees with W2 on
  the perp and not quite on the spot. The D-062 call stands.

## 5. Days and coverage

Perp quote valid on 100.0 % of grid rows on all 11 days (the spot too). 11-23 has `score_ok` 0.354 on both sources: a Polymarket
book outage, not a BTC one (the stream has 307 k rows that day against ≈ 700 k). The perp has 20–35 % more jump rows per day and
a 1 s realised vol 3–12 % higher; both are the leading venue showing more of the price formation, not noise (the gains above are
measured on the same Polymarket target).

## 6. The stream

`reports/fv/stream_perp/`: 9 days 11-16 → 11-24, each fitted on 11-14 … d−1 (λ = 0 everywhere), forecasts at the eight horizons
(`yhat_0.1` … `yhat_60`, log-odds change, `p_hat = σ(x + yhat_h)`), 694–720 k rows a day (307 k on 11-23), ŷ sd 0.25–0.29 ¢ at
0.25 s and 0.54–0.63 ¢ at 1 s. The old two-horizon spot stream stays in `reports/fv/stream/` as the record behind D-064; the
simulator A/B on the perp stream is the follow-up (≈ 1 h per day, D-064).

## 7. Limits and what is not done

- **Eleven days, nine folds.** The perp series starts 11-13 21:07 UTC. The spot runs of D-060 … D-065 had 13–15 days; the
  common-day comparison above is the fair one and the only one made.
- **The basis is not handled.** The perp sits ≈ 5 bp below the strike's price level. A basis-adjusted series (perp level plus a
  slow perp−spot or perp−Chainlink basis state, D-050) would put the slope at the right moneyness; near expiry 5 bp is half a
  standard deviation of $\sigma\sqrt{\tau}$. Not built; it is a slope question, not a source question, and it is listed under the
  slope improvements that D-060 parked.
- **One venue.** OKX and Bybit co-lead the perp (D-048); a precision-weighted composite is the architecture's layer-1 plan, not
  this step.
- **The simulator** (D-064) has not been rerun on the perp stream.

## 8. What a desk takes from it

The venue you measure the move on is a modelling choice with a price tag, here 3 % of RMS at the quote horizon, more than the
last feature. The common mistake is to pick the venue by volume, by convenience of the data, or by the settlement reference,
and then tune features to a lagging copy of the signal. The right order is: measure price discovery first (information shares
and lead–lag on tick data, S1), build the reference from the leaders, treat the settlement venue as a level anchor only, and only
then do feature research. The second mistake, avoided here by the frozen hash, is to compare a run on one series with a run on
another and read the difference as a feature's value.

**note (skill 5, venue choice):** a practitioner keeps *two* BTC references: a fast one for the dynamics (the perp, or a
composite of the leaders) and a settlement-consistent one for the level (the Chainlink-like composite the strike is quoted in).
The fast reference gives the increments the book has not yet priced; the slow one gives where the contract will settle. Mixing
them in one series, as the spot did by accident (close to the settlement level, late on the move), costs on both counts. What
changes the workflow: every lead–lag result from S1 now has a consumer, and a venue's information share, not its volume, decides
whether it enters the composite.

## 9. Does the earlier spot work stand?

- **D-060** (the 2 s gap carries a tenth of what was predicted and loses to the Kalman): a result on the spot series; its
  mechanism (age mixing, own-move term, pass-through) was re-derived on the bands and does not depend on the venue. Stands as history.
- **D-062** (W2 scored, W3 carried): the D13 pattern repeats on the perp. Stands.
- **D-065** ($b_0$ negative on every fold, the response concave in size): stands on the perp, 9 of 9 folds, with a quarter less
  curvature. Its open item (the 1 s ≥ 5 bp block) is largely closed by the source change (§3.3); the "sum term" is no longer the
  first candidate.
- **D-064** (the simulator A/B): its stream was the spot's two-horizon forecast; the information is superseded, the
  conclusion (a fill-conditional yardstick is needed) is about the simulator, not the source, and stands until the rerun.
