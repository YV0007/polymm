# Bent size feature $b_0 = m_0 \min(|m_0|, c)$: judge result against the age-band run

> Run: `polymm-fv judge --days 2026-11-07..2026-11-21 --feats m0,m1,m2,m3,m4,u0,u1,b0 --name bands_bend --leak`,
> config hash `57f128bf3ad9` (unchanged: $c$ is a feature constant in `data.py`, like the band edges), W2 scored (D-062),
> 249 s, 2026-11-24. Reference: `reports/fv/bands/` (the same seven features without $b_0$). Scripts:
> `research/fv/bend_compare.py` (tables), `research/fv/bend_binned_plot.py` (figure). Raw judge report: `research/fv_bands_bend.md`.

## 1. Why this feature

§2.3 of `research/fv_bands_analysis.md`: the conditional mean $\mathbb{E}[y \mid m_0]$ is concave in $|m_0|$. At 0.25 s the
pass-through is 0.40 for a 1 bp move and 0.12 for a 25 bp move; one β fits their size-weighted average, 0.23, so the linear
core under-predicts the frequent small moves and over-predicts the rare large ones. The Kalman benchmark, which is too small
everywhere (capture slope 0.6 to 0.74), won the ≥ 5 bp block on every day for that reason. The fix keeps the model linear in
its coefficients:

$$
\hat y = \beta_1 m_0 + \beta_2\, m_0 \min(|m_0|, c) = \big(\beta_1 + \beta_2 \min(|m_0|, c)\big)\, m_0, \qquad c = 0.3
$$

$c$ was chosen from the binned curve of 11-10 / 11-17 / 11-21 and written down before the run.

## 2. Prediction, filed before the run, against the outcome

| prediction | outcome |
|---|---|
| D14 tier for $\beta_2$ at 0.25 s clearly negative, 10 of 13 days | negative on **13 of 13** folds, t = −38 (0.25 s), −53 (1 s): clearly |
| jump-row RMS improves 1 to 3 % | **0.76 %** at 0.25 s (13 of 13 days), **0.24 %** at 1 s (9 of 13): below the prediction |
| all-rows RMS improves under 1 % | 0.59 % at 0.25 s, 0.25 % at 1 s, 13 of 13 days each: as predicted |
| binned residual straightens up to 0.5 log-odds, stays bent at 25 bp | straight to the cap 0.3; flat past it, so the 25 bp bin is still over-predicted (0.18 vs 0.12 at 0.25 s) |
| gain on jump days vs Kalman turns positive | **yes at 0.25 s** (jump-day mean +0.0004, hold-out ok); at 1 s the jump-day mean is still −0.004 but inside the hold-out tolerance |

## 3. The coefficient and the effective pass-through

$\beta_2$ per horizon (fold mean ± fold sd, W2): −0.96 ± 0.09 at 0.25 s, −1.57 ± 0.11 at 1 s, −1.90 ± 0.16 at 5 s. The rate the
model applies to a move, $\beta_1 + \beta_2 \min(|m_0|, c)$, against the binned data:

| horizon | one β (bands) | 1 bp, bend | dots | 5 bp, bend | dots | 25 bp, bend | dots |
|---|---|---|---|---|---|---|---|
| 0.25 s | 0.23 | 0.42 | 0.40 | 0.25 | 0.23 | 0.18 | 0.12 |
| 1 s | 0.46 | 0.78 | 0.85 | 0.50 | 0.49 | 0.39 | 0.38 |
| 5 s | 0.55 | 0.93 | 1.10 | 0.59 | 0.60 | 0.46 | 0.47 |

Small and mid sizes are now right at every horizon. The largest moves are right at 1 s and 5 s and still too high at 0.25 s:
the cap stops the fall at 0.3 log-odds, and at the shortest horizon the true rate keeps falling past it.

![binned conditional mean with the one-β fit (dotted) and the bent fit (solid); right, the pass-through by size](fv/bend_binned.png)

## 4. Cent error by block, mean over the 13 test days (RMS ¢)

| block | h | zero | Kalman | bands | bend | bend vs bands | days bend < bands | days bend < Kalman | days bands < Kalman |
|---|---|---|---|---|---|---|---|---|---|
| all | 0.25 s | 0.556 | 0.523 | 0.519 | 0.516 | −0.59 % | 13 | 13 | 12 |
| all | 1 s | 1.498 | 1.431 | 1.422 | 1.419 | −0.25 % | 13 | 13 | 11 |
| jump | 0.25 s | 0.972 | 0.858 | 0.854 | 0.848 | −0.76 % | 13 | 12 | 7 |
| jump | 1 s | 2.116 | 1.814 | 1.787 | 1.782 | −0.24 % | 9 | 10 | 10 |
| 1 to 2 bp | 0.25 s | 0.838 | 0.752 | 0.736 | 0.734 | −0.24 % | 9 | 13 | 12 |
| 1 to 2 bp | 1 s | 1.810 | 1.656 | 1.602 | 1.596 | −0.37 % | 12 | 13 | 13 |
| 2 to 5 bp | 0.25 s | 1.147 | 0.992 | 0.997 | 0.988 | −0.95 % | 13 | 8 | 4 |
| 2 to 5 bp | 1 s | 2.463 | 2.028 | 2.006 | 2.004 | −0.10 % | 9 | 10 | 9 |
| 5 bp and up | 0.25 s | 2.083 | 1.800 | 1.892 | 1.842 | −2.62 % | 13 | 2 | 1 |
| 5 bp and up | 1 s | 4.906 | 3.345 | 3.661 | 3.666 | +0.15 % | 7 | 1 | 0 |

Reading, in order:

1. **The feature does what it was built for at 0.25 s.** The ≥ 5 bp block improves 2.6 % on 13 of 13 days, the 2 to 5 bp
   block 1 %, and the small-move block is not given back (still better than bands on 9 of 13 days, better than the Kalman
   on 13 of 13). The jump-row gain versus the Kalman goes from 7 wins, t = 1.0 (barely) to 12 wins, t = 3.0 (marginal), and
   on all rows from marginal to clearly at both horizons, 13 of 13 days.
2. **At 1 s the ≥ 5 bp block does not move** (+0.15 %, 7 of 13), and the Kalman keeps it on 12 of 13 days by 0.05 to
   0.86 ¢. The bent term fixes the size response of the freshest 200 ms only. The ≥ 5 bp block is defined on the 1 s BTC
   move, which spans $m_0$ to $m_2$; a 5 bp move spread over a second is three moderate band values whose sum is large,
   and no term bends on the sum. The Kalman carries one state with exponential memory, so its single pass-through $\pi$
   acts on the accumulated gap. Hypothesis for the next step: bend on the 1 s sum ($m_0 + m_1 + m_2$) or a size term per
   band, and raise the cap or replace it with a concave transform such as $m_0 / (1 + |m_0|/c)$ so the fall does not stop
   at 0.3. Not built; prediction to be written first.
3. **RMS moves little because the rows that changed are few.** 88 % of rows have $m_0 = 0$ and the feature is zero there;
   on the moving rows the fit was already right in the middle sizes. The value is the bias removed at the two ends: a
   1 bp tick is now followed at 0.42 instead of 0.23, which is the most frequent event a resting quote sees.

## 5. Checks

- **Stability:** $\beta_2 < 0$ on every fold at every horizon; fold sd 10 % of the mean; λ 0.001 to 0 (the eighth column
  is not collinear with the seven: $b_0$ and $m_0$ share the sign but not the shape).
- **Weighting:** W1 agrees with W2 (−1.01 vs −0.96 at 0.25 s). W3 (Huber) shrinks $\beta_2$ by a third (−0.61): the Huber
  step down-weights exactly the big-move rows the feature acts on, so the D13 pass flag is false for W3. Informative, not a
  defect: the side column is expected to disagree on a feature whose whole content is in the tails.
- **Leakage (E17):** shuffled targets 0.5917 vs zero 0.5917; features delayed 1 s 0.5913 (no skill, as required); future
  features 0.519 / 0.160 (the test sees the leak). Pass.
- **Jump-day hold-out:** ok at both horizons against the Kalman and against zero.

## 6. What a desk takes from it

The size term is real, stable and in the direction the market mechanism predicts (a finite requoting speed). It costs one
coefficient and no change to the harness. Its money value is on the fresh-tick rows, not in the RMS, which is why the
simulator (D-064) rather than the judge will say what it is worth; that rerun waits for a quotable fair value (D-064).
The common mistake would be to read the 0.6 % and call the feature worthless; the right read is the 13-of-13 sign, the
straightened curve to the cap, and the jump-row verdict against the Kalman moving two tiers.
