# L005 · Reading a fitted forecaster: where the weight goes, in which units, and how much it explains

Subjects: **statistics** (standardised coefficients, variance decomposition, $R^2$ by horizon), **ML** (what a coefficient
means when features have different scales), **coding** (every number from the per-day sufficient statistics, no raw rows).
Quick test: `learning/L005_reading_a_fit.py` (5 s, reads `reports/fv/cache/*.pkl` and `reports/fv/{gap,bands}/curves.csv`).
Date: 2026-11-23. Harness item: the judge's output tables for a feature batch; `research/fv/analyse_fit.py`.

## 1. Where this sits in the project

The judge answers one question: does the candidate lower the out-of-sample cent error against the benchmarks (D14)? Once it
says yes, the next question is the researcher's: **what did the fit learn**, and what does that say about the next feature. A table
of coefficients does not answer it, because the features have different scales and the targets have different scales at
different horizons. This card is the three numbers that make a coefficient readable, computed from the statistics the fitter
already stores.

## 2. Intuition

A coefficient is "how much the forecast moves per unit of the feature". That is useless on its own: the unit of the 2–5 s band
is five times larger than the unit of the 0–0.2 s band (a longer stretch of BTC moves more), so a smaller coefficient on the
long band can still be a larger effect. And the target at 60 s is 25 times larger than at 0.25 s, so the same coefficient
means much less at 60 s. Two normalisations fix this: measure one typical unit of the feature in units of one typical target
move (**weight in effect**), and ask what share of the forecast's own variance each feature owns (**variance share**). A third
number, $R^2$ by horizon, says how much of the target the whole forecast explains at all, which tells you how much is left
for the next feature to find.

## 3. The maths

Per day the fitter stores, per horizon $h$, with sampling weights $\omega_t$:

$$
S_h = \sum_t \omega_t z_t z_t^\top, \qquad s_h = \sum_t \omega_t z_t y_t(h), \qquad yy_h = \sum_t \omega_t y_t(h)^2, \qquad n_h = \sum_t \omega_t
$$

Summing over days pools them. Everything below is a function of these four objects and the fitted curve $b_h$ (the vector of
$\beta_j(h)$ over features).

**3.1 Scales.** The feature standard deviation is $\mathrm{sd}(z_j) = \sqrt{(S_0)_{jj}/n_0}$ and the target's is
$\sigma_h = \sqrt{yy_h/n_h}$ (the zero-forecast RMSE: the same $\sigma_h$ that weights the loss in W2).

**3.2 Weight in effect.** $\mathrm{size}_j(h) = \beta_j(h)\,\mathrm{sd}(z_j)/\sigma_h$. One typical unit of feature $j$ moves
the forecast by this many standard deviations of the target. Comparable across features and across horizons.

**3.3 Variance share.** The forecast is $\hat y = \sum_j \beta_j z_j$, so its variance is $b^\top S b / n$. Expand it as
$\sum_j \beta_j \,(S b)_j / n = \sum_j \beta_j\,\mathrm{Cov}(z_j, \hat y)$: feature $j$'s share is

$$
\mathrm{share}_j = \frac{\beta_j (S_h b_h)_j}{b_h^\top S_h b_h}
$$

The shares sum to one by construction. When features are correlated, part of a feature's share is the covariance with its
neighbours, so a share can be negative (the feature pulls against the forecast where it overlaps with another).

**3.4 Explained variance.** The sum of squared residuals at horizon $h$ is $\sum_t \omega_t (y_t - b^\top z_t)^2 = yy_h - 2
b^\top s_h + b^\top S_h b$, so

$$
R^2_h = 1 - \frac{yy_h - 2 b_h^\top s_h + b_h^\top S_h b_h}{yy_h}
$$

With $b_h$ the mean of the out-of-fold curves applied to the pooled statistics this is an in-sample reading aid, not the judge's
number; it is close to the judge's MSE gain when the folds agree.

## 4. Our code

`research/fv/analyse_fit.py`, the loop over horizons:

```python
b = B[:, j_h]                                  # the scored curve at this horizon, one entry per feature
sse = yy[j_h] - 2 * b @ s[j_h] + b @ S[j_h] @ b   # Σ ω (y − bᵀz)²  without touching a row
r2 = 1 - sse / yy[j_h]
Sb = S[j_h] @ b                                # (S b)_j = n · Cov(z_j, ŷ)
share = b * Sb / (b @ Sb)                      # β_j Cov(z_j, ŷ) / Var(ŷ), sums to 1
size = b * sd_z / sigma_h[j_h]                 # weight in effect
```

Why no rows: the fitter already reduced each day to $S, s, yy, n$ (L003); any quadratic question about the fit is answerable
from them in microseconds, which is what makes a 15-day analysis a 5 s script.

## 5. Quick test, and how to read the output

`learning/L005_reading_a_fit.py` runs the three numbers on the gap run (one feature) and on the band run (seven). Predict first:
on the band run at 0.25 s, which feature owns the largest variance share, and roughly what $R^2$ does the forecast reach?

How a desk reads it: a feature with a large coefficient but a small weight in effect is a scale artefact; a feature with a
large share and a tiny $R^2$ dominates a forecast that explains little; $R^2$ falling with $h$ while the plateau rises says the
feature's information is all realised early and the long horizons are noise the feature cannot see. The common mistake is to rank
features by raw coefficient.

## 6. Drills

1. **Predict.** The 2–5 s band has sd 0.20 log-odds, the 0–0.2 s band 0.04. Their coefficients at 1 s are 0.003 and 0.46. Which
   has the larger weight in effect, and by what factor?
   <details><summary>answer</summary>$0.003 \times 0.20 = 0.0006$ against $0.46 \times 0.04 = 0.018$: the fresh band, by a factor
   of about 30, although its raw coefficient is "only" 150 times larger: the scale ratio of 5 eats part of it.</details>
2. **Derive.** Show that the shares sum to one.
   <details><summary>answer</summary>$\sum_j \beta_j (Sb)_j = b^\top S b$, the denominator.</details>
3. **Code.** Compute $R^2_h$ for the zero forecast from the same statistics and check it is 0.
   <details><summary>answer</summary>$b = 0$ gives $sse = yy_h$, so $R^2 = 0$: the zero forecast explains nothing by
   definition, which is why every gain is measured against it.</details>

## 7. Takeaway and next card

Read a fit in target units, not coefficient units; the sufficient statistics hold every answer. Next: L006, the ridge loss as a
paraboloid and gradient descent along its eigen-directions (the note in `learning/notes/ridge_gradient_descent_eigen.md`).
