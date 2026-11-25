# Age-band gap through the harness: reading of the run (2026-11-22)

> Re-scored 2026-11-23 under D-062: the judge now scores W2 as "model" and reports W3 as the side column. The RMS numbers below are unchanged (W2's column of the first run); the D14 verdicts and the curves now refer to W2. Weight analysis: `research/fv/bands_weights.png`, `research/fv/analyse_fit.py`.

> Run: `polymm-fv judge --days 2026-11-07..2026-11-21 --feats m0,m1,m2,m3,m4,u0,u1 --name bands --leak`, config hash
> `0918d5270bf5` (the frozen contract of 2026-11-20, unchanged), 15 days, 13 walk-forward folds, jump days 11-14, 11-15,
> 11-21. Generated tables: `research/fv_bands.md`, CSVs under `reports/fv/bands/`. Predictions written before the run:
> `research/fv_gap_synthesis.md` §7. Feature definition and reasoning: §5–6 there. Code: `src/polymm/fv/data.py`
> (`age_bands`), test `tests/test_fv.py::test_age_bands_sum_to_the_moves_on_a_synthetic_day`.

The feature set is design A: five BTC increments by age, each scaled by the digital-option slope at the row,

$$m_{k,t} = s_t\,(\ln B_{t-a_k} - \ln B_{t-a_{k+1}}),\qquad a = (0,\ 0.2,\ 0.5,\ 1,\ 2,\ 5)\ \mathrm{s}$$

plus two own-move columns $u_0 = x_t - x_{t-0.5}$ and $u_1 = x_{t-0.5} - x_{t-2}$ (offsets in seconds). Same fit, weights,
benchmarks and judge as the 2 s-gap run.

## 1. Verdict in one paragraph

The kernel is real and readable: every band coefficient is positive, they fall monotonically with age at every horizon,
the fresh band's plateau is 0.62 (pre-registered range 0.45–0.8), and the forecast is now the right size on jump rows
(capture slope 0.94 at 1 s; the 2 s gap gave 12.6). The bands beat the no-move forecast clearly at every horizon
(13 of 13 days) and beat the old gap on every common day. Against the Kalman benchmark the result is positive but not
at the "clearly" tier: 11 of 13 days at 1 s (marginal), 9 of 13 at 0.25 s (below the sign threshold of 10). The days
lost are the jump days, by thousandths of a cent, and the D13 check names the cause: the Huber weighting (W3) shrinks
the 0.2–0.5 s band at 0.25 s by a third; the same model with horizon weights only (W2) wins 12 of 13 and 11 of 13.
So the pre-registered reading applies: the kernel is right, and what is missing is in the weights, not the feature.

## 2. Structural bar (the curve)

Coefficients of the frozen weighting W3, mean over 13 folds with the fold sd, against the exponential yardstick
(π = 0.55, t50 = 0.4 s):

| band (age) | β(0.25 s) | yardstick | β(1 s) | yardstick | plateau β(60 s) | yardstick |
|---|---|---|---|---|---|---|
| m0, 0–0.2 s | 0.205 ± 0.025 | 0.16 | 0.468 ± 0.050 | 0.38 | 0.617 ± 0.057 | 0.47 |
| m1, 0.2–0.5 s | 0.053 ± 0.008 | 0.11 | 0.154 ± 0.024 | 0.25 | 0.269 ± 0.033 | 0.30 |
| m2, 0.5–1 s | 0.011 ± 0.003 | 0.05 | 0.055 ± 0.013 | 0.13 | 0.116 ± 0.021 | 0.15 |
| m3, 1–2 s | 0.005 ± 0.002 | 0.02 | 0.025 ± 0.008 | 0.04 | 0.048 ± 0.011 | 0.05 |
| m4, 2–5 s | −0.001 ± 0.000 | 0.00 | −0.001 ± 0.001 | 0.00 | 0.031 ± 0.008 | 0.00 |
| u0, own 0–0.5 s | 0.017 ± 0.003 | small + | 0.007 ± 0.021 | ~0 | 0.060 ± 0.041 | 0 |
| u1, own 0.5–2 s | −0.005 ± 0.004 | ~0 | −0.016 ± 0.015 | ~0 | 0.042 ± 0.022 | 0 |

The free per-horizon fit (eight separate coefficients, no speed basis) sits on the same curves within the error bars
(`reports/fv/bands/curves.png`), so the speed dictionary is not shaping the answer. λ was chosen 0 on 11 of 13 folds:
the seven columns are close to orthogonal, as intended, and the data pins all 35 coefficients without a ridge.

Reading band by band:

1. **Fresh band above the yardstick** at every horizon (0.62 vs 0.47 at the plateau). This was the first expected
   departure: the W = 0.2 s window had already come out at 0.71 against 0.47. The size fits momentum: the S1 pass-through
   0.55 times the perp's continuation 1.26 is 0.69, and the first 200 ms are only slightly absorbed. A desk reads 0.62 as
   the pass-through of a fresh move including BTC's own continuation, not as the instantaneous one.
2. **Horizon shape of the fresh band matches the exponential.** β(0.25)/plateau = 0.33 and β(1)/plateau = 0.76, against
   0.34 and 0.81 predicted. The slow shape of the 2 s gap (0.56 at 1 s) is gone once the own move is a separate column.
   Lesson 2 of the synthesis is confirmed: the slowness was the subtracted own-move term, not age mixing.
3. **Older bands decay faster than one exponential early, slower late.** Plateau ratios to the fresh band: 0.44, 0.19,
   0.08, 0.05 for m1 … m4, where a single exponential with t50 = 0.4 s gives 0.65, 0.36, 0.13, 0.01. The implied
   half-life rises with age: about 0.2 s between the first two bands, 0.3 s between the next, 0.6 s after that. The
   remaining response of an old increment is also slower in horizon (m2 reaches 0.47 of its plateau by 1 s, m0 0.76).
   Both say the same thing: the kernel is a fast component plus a slow tail, not one rate. That is exactly what a
   one-state Kalman cannot represent, and why the bands beat it at 5 s on 13 of 13 days.
4. **The 2–5 s band is zero through 5 s and 0.03 at the plateau.** Zero at the quote horizons is the prediction; the
   plateau bump appears only at 30–60 s and is shared by u0 and u1 (+0.04 to +0.06 there, ~0 before). Anything that moved
   in the last 5 s, BTC or book, predicts a further drift in the same direction over a minute. That is a long-horizon
   momentum term, not absorption; it does not touch the quote horizons.
5. **Own move:** u0 is small positive at 0.1–0.25 s (0.013–0.017) and zero by 1–5 s, as predicted (latency information:
   the book's own 500 ms move partly leads our BTC feed). u1 is small negative at 0.5–5 s (−0.01 to −0.03): a move 0.5–2 s
   old reverts slightly, the tick-bounce sign. Neither is zero throughout, so the columns stay.
6. **The fresh plateau rises across folds**: 0.47 on fold 2 (λ = 10⁻³), 0.57 on fold 3, then 0.58 → 0.69 steadily to
   fold 14 with λ = 0. Part is the ridge releasing, most is a drift in the data: later days carry a higher fresh
   pass-through. Time invariance holds for the shape, not for the level; a regime column is the known follow-up.

## 3. Economic bar (D14 at the quote horizons, RMS cents, paired by test day)

| candidate | h | zero | Kalman | bands W3 | bands W2 |
|---|---|---|---|---|---|
| all rows | 0.25 s | 0.556 | 0.523 | 0.520 | 0.519 |
| all rows | 1 s | 1.497 | 1.431 | 1.423 | 1.422 |
| jump rows | 0.25 s | 0.972 | 0.858 | 0.859 | 0.854 |
| jump rows | 1 s | 2.116 | 1.814 | 1.792 | 1.787 |

| bands W3 against | h | wins | mean gain | t | tier | jump-day hold-out |
|---|---|---|---|---|---|---|
| zero | 0.25 s | 13/13 | +0.036 | 26.7 | clearly | ok |
| zero | 1 s | 13/13 | +0.074 | 19.5 | clearly | ok |
| Kalman | 0.25 s | 9/13 | +0.003 | 2.4 | barely (threshold 10) | fails |
| Kalman | 1 s | 11/13 | +0.008 | 2.4 | marginal | fails |
| Kalman | 5 s | 13/13 | +0.011 | 1.7 | barely | ok |
| old 2 s gap, common days | 0.25 s | 11/11 | +0.031 | 33 | | |
| old 2 s gap, common days | 1 s | 11/11 | +0.055 | 27 | | |

The Kalman chose κ = 0.16, gain 0.05, π = 0.6 on every fold: a stable, strong one-state benchmark. The days the bands
lose to it at 0.25 s are 11-14, 11-15, 11-17, 11-21 (three of them jump days) by 0.0001–0.0011 ¢. W2 loses only 11-21.
The same comparison on the old gap run is not a controlled ablation (the training sets differ by the two extra days),
but 11 of 11 by 0.03–0.05 ¢ is not a training-set effect.

**D13 (loss weighting).** W3 against W2 fails on m1 at 0.25 s: 0.053 against 0.080 with a fold sd of 0.007. The Huber
step downweights rows with large residuals, which are the jump rows, which are the rows where a 0.2–0.5 s old increment
carries information. Out of sample W2 is better than W3 at both quote horizons on 12 of 13 days. This is the standing
rule from the synthesis ("never Huber the jump rows away") showing up in the numbers. The contract is frozen (W3 is the
weighting the judge scores); changing it is a decision, not a tuning.

Mean absolute error, shown not scored: bands 0.170 / 0.674 ¢, zero 0.158 / 0.677, Kalman 0.185 / 0.701. The tick layer:
when the bands predict a half-tick move they are right 55 % (0.25 s) and 61 % (1 s) of the time against the Kalman's
46 % and 49 %, with fewer predictions (recall 0.09 / 0.11 against 0.10 / 0.16). Fewer, better calls.

## 4. E17 leakage (last fold, test day 11-21)

| test | 0.25 s | 1 s | must |
|---|---|---|---|
| zero | 0.592 | 1.585 | |
| live bands | 0.562 | 1.507 | |
| shuffled targets | 0.592 | 1.585 | equal zero: yes |
| all seven columns delayed 1 s, refitted | 0.591 | 1.583 | worse than live: yes |
| future own move, refitted | 0.516 | 0.150 | far better: yes |

Nothing leaks; the harness can see a leak when one is planted.

## 5. Against the acceptance rule written in §7 of the synthesis

| bar | rule | outcome |
|---|---|---|
| beats zero | clearly at 0.25 s and 1 s | yes, 13/13, t 27 and 20 |
| capture slope on jump rows | 0.8–1.2 | 0.94 at 1 s, 0.92 at 5 and 30 s |
| fresh-band plateau | 0.45–0.8 | 0.62 ± 0.06 |
| bands monotone in age | every horizon | yes, at 0.25, 1, 5, 60 s |
| readable curve | coefficients measure F | yes; free fit agrees; λ = 0 |
| beats the Kalman | both quote horizons | marginal at 1 s, below the sign threshold at 0.25 s; W2 would pass both |

Design A passes the structural bar in full and the economic bar marginally. The feature is the right representation;
the frozen weighting costs the clear tier.

## 6. What this changes, and what is next (for review, not decided here)

- The age-band columns replace the 2 s gap as the representation of BTC information in the table. The engine form
  (decaying states with the fitted rates) can now be derived from a measured kernel instead of an assumed one.
- The Huber question is a contract question: either the judge's frozen weighting moves to W2 (a D-entry, re-scored
  against the earlier runs), or the Huber cut is applied to rows that are not jump rows. Both are cheap to run; which
  is right is a decision for the review.
- The slow tail (band ratios 0.44 / 0.19 / 0.08 / 0.05) is the next modelling fact: two rates, not one, in whatever
  recursive form the engine uses.
- The level drift of the fresh plateau across days is the first time-invariance failure on record; a session or
  volatility regime column is the natural next feature batch, after the weighting question.

## 7. Against rung 3's quoting fair value (added 2026-11-23)

Rung 3 quoted off stage 3's walk-forward fair value (D-038): $x = x_{book} + w\,(x_{anch} - x_{book})$ with $x_{book} = \mathrm{logit}(mid) + adj$, where $adj$ is the day's Stoikov spread-and-imbalance table and $w \approx 0.05$ the weight on the model anchor. Scored on the judge's own rows and metric (`research/fv/rung3_fair_vs_w2.py`), on the 12 test days that have a stage-3 file (11-09 … 11-20; 11-21 has none). Two streams: the 1 s grid value held inside its second (the old `sec` stream) and the per-event reconstruction the simulator uses.

RMS cent error, mean over the 12 days:

| rows | h | zero (mid) | rung 3 grid | rung 3 per event | Kalman | bands W2 |
|---|---|---|---|---|---|---|
| all | 0.25 s | 0.553 | 1.187 | 0.848 | 0.520 | 0.515 |
| all | 1 s | 1.490 | 1.802 | 1.559 | 1.425 | 1.415 |
| jump | 0.25 s | 0.982 | 2.112 | 1.141 | 0.864 | 0.860 |
| jump | 1 s | 2.121 | 2.873 | 2.111 | 1.813 | 1.784 |

W2 against rung 3's per-event fair: 39 % lower RMS at 0.25 s and 9 % at 1 s on all rows, 25 % and 15 % on jump rows; W2 wins on every one of the 12 days at every horizon. Against the grid stream: 57 % / 21 % and 59 % / 38 %.

Where rung 3's error comes from (`research/fv/rung3_fair_parts.csv`): the Stoikov adjustment alone, $\hat x = x + adj$, has RMS 0.864 / 1.567 (all rows), i.e. the whole excess over the mid; it shifts the fair by 0.57 ¢ on average and that shift is not where the mid goes next. The model anchor alone, $\hat x = x + w(x_{anch} - x)$, costs 0.025 ¢ at 0.25 s and nothing at 1 s. Rung 3's fair value was therefore a worse forecast of the next mid than the mid itself; the simulator's rung-3 numbers (D-038, D-039) stand on that fair value.

Reading: the harness has not yet had a book feature; whether spread and imbalance predict the mid at all, and at what size, is the batch-2 question. The Stoikov table answered a different question (where to centre quotes given inventory and imbalance), and at 0.57 ¢ its shift is several times larger than anything the mid does in a second.
