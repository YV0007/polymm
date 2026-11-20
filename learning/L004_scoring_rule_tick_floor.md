# L004 · Which error to score when the target sits on a tick floor

> Thread: the judge (D12). Status: new. Quick test: `learning/L004_scoring_rule_tick_floor.py` (output in `.out`).

## 1. Where it sits

The first run of the harness (2026-11-20) scored the gap model worse than the zero forecast under the mean absolute cent
error at every horizon up to 5 s, although the model's forecasts correlated with the realised move at 0.18 and the
root-mean-square error improved. Nothing was wrong with the model. The metric was asking for the wrong object. Without
this card, a feature that moves the fair value in the right direction would have been rejected by the judge.

## 2. Intuition

Picture 100 rows at the 1 s horizon. In 64 of them the mid does not move at all. In the rest it moves by one tick or
more, with a direction the gap can partly guess. Now compare two forecasts on those 100 rows:

- **zero**: say "no move" every time. Right on the 64 quiet rows, wrong by a full tick or more on the 36 others.
- **gap**: say "up by 0.2 ¢" when the gap is positive. Wrong by 0.2 ¢ on the quiet rows, but closer on the moving rows.

Which is better depends on how you charge for a miss. If a miss of 0.2 ¢ costs 0.2 and a miss of 1 ¢ costs 1 (absolute
error), the 64 small misses cost 12.8 and the gap forecast only saves a fraction of the 36 big ones: zero wins. If a miss
of 0.2 ¢ costs 0.04 and a miss of 1 ¢ costs 1 (squared error), the 64 small misses cost 2.6 and the savings on the big
ones dominate: gap wins.

The absolute error rewards whoever guesses the **most common** outcome, which on a tick floor is "nothing happens". The
squared error rewards whoever guesses the **average** outcome, which is a small move in the gap's direction. A market
maker needs the average: a resting quote is hit by the whole distribution of moves, not by the typical one.

## 3. Maths

**Which constant minimises each error.** For a random target $Y$ and a constant forecast $c$:

$$
\frac{d}{dc}\,\mathbb E\lvert Y - c\rvert = P(Y < c) - P(Y > c) = 0 \;\Rightarrow\; c = \operatorname{median}(Y)
$$

$$
\frac{d}{dc}\,\mathbb E (Y - c)^2 = -2\,\mathbb E[Y - c] = 0 \;\Rightarrow\; c = \mathbb E[Y]
$$

The same holds conditionally on the features: the absolute error is minimised by the conditional median, the squared
error by the conditional mean. When more than half the mass of $Y \mid z$ sits at exactly zero, the conditional median is
zero whatever $z$ says, so under the absolute error the best forecast ignores every feature. On our data 64 % of the
1 s targets are exactly zero.

**Why the mean is the quantity a quote needs.** Term ② of the P&L decomposition is $\sum_i s_i (m_i^\tau - m_i)$: the
expected loss on a fill is linear in the expected move of the mid, not in its median. A forecast $\hat m$ that is the
conditional mean makes $\mathbb E[m^\tau - \hat m \mid \mathcal F_t] = 0$; that is exactly the forecast whose markout has
no predictable component left. A scoring rule whose minimiser is the mean is called **consistent** for the mean; the
squared error is the simplest one.

**Where the scale check comes from.** Write the forecast as $c\,\hat y$ with the fitted $\hat y$. Under the squared error,
the best $c$ is the regression slope $\sum y \hat y / \sum \hat y^2$, which is 1 if the fit is calibrated. Under the
absolute error the best $c$ slides toward 0 as the share of zero targets grows. The sweep in the quick test shows both.

## 4. Code

`src/polymm/fv/judge.py`, inside `score_day`:

```python
ce = M.cent_errors(x, y, yh, j)        # per row |logit⁻¹(x + ŷ) − p_{t+h}| in cents
sq = ce * ce
rows.append({... "metric": "cent_rmse", "value": float(np.sqrt(sq[m].mean())) ...})
rows.append({... "metric": "cent_mae",  "value": float(ce[m].mean()) ...})
```

Both are kept on purpose. `cent_rmse` is what `paired_gains` and the D14 tiers read; `cent_mae` stays in the tables so
the tick floor is visible. The paired gain is formed per test day, `bench − cand`, so a day's RMSE enters once and the
sign convention is "positive = candidate better" for every metric where lower is better.

Why the error is computed in cents and not in log-odds: a quote is placed in cents. One log-odds unit is 2.5 ¢ at
$p = 0.5$ and 0.25 ¢ at $p = 0.03$; scoring in log-odds would let the extremes, where nobody trades, dominate the judge.

## 5. Quick test

One day (2026-11-12), 599 640 rows at $h = 1$ s, in-sample slope of the target on the gap 0.128:

| forecast scale $c$ | MAE (cents) | RMSE (cents) |
|---|---|---|
| 0 (zero forecast) | **0.6972** | 1.5595 |
| 0.5 | 0.7212 | 1.5377 |
| 1 (fitted gap) | 0.7471 | **1.5288** |
| 2 | 0.8076 | 1.5497 |

MAE is minimised by not forecasting at all; RMSE by the fitted forecast. On jump rows (52 208 rows) RMSE keeps falling
up to $c = 2$: 2.49 → 2.22 → 2.09, which says the fitted forecast is about half the right size there, a Huber effect
the judge reports as "fraction captured" > 1.

## 6. How a desk reads it

A desk never scores a fair value by the absolute error of the mid: it scores it by the markout of the fills, which is a
mean. When only a summary number is possible, RMSE or the explained variance $1 - \text{MSE}/\text{Var}$ is used, and the
"fraction captured" slope is read next to it to check the size. The common mistake is to pick MAE because it is "robust"
and conclude that nothing predicts the book, when the finding is only that most of the time the book does not move.

## 7. Drills

1. **Predict.** On the same day, 40 % of jump rows have no mid move within 1 s. Is the absolute error still minimised at
   $c = 0$ on jump rows only? Guess, then look at the last three lines of the quick test.
2. **Derive.** Show that for $Y$ taking value 0 with probability $q > 1/2$ and $\pm 1$ otherwise, every forecast
   $c \ne 0$ has a larger expected absolute error than $c = 0$, whatever the probabilities of $+1$ and $-1$.
3. **Code.** Add a third metric to `score_day`: the explained variance $1 - \text{MSE}_{\text{cand}} / \text{MSE}_{\text{zero}}$
   per horizon, and print it for the model at 0.25 s and 1 s on one fold.

<details><summary>Answers</summary>

1. No: on jump rows the share of zero targets is 0.40 < 0.5, the conditional median moves, and MAE falls from 1.330 at
   $c = 0$ to 1.272 at $c = 2$. The tick floor only wins where the quiet rows are the majority.
2. $\mathbb E\lvert Y - c\rvert = q\lvert c\rvert + p_+\lvert 1 - c\rvert + p_-\lvert 1 + c\rvert$. For $0 < c \le 1$ this
   is $qc + p_+(1-c) + p_-(1+c) = (p_+ + p_-) + c\,(q - p_+ + p_-) \ge (p_+ + p_-) + c\,(q - p_+)$ and $q > 1/2 > p_+$, so
   it exceeds the value at $c = 0$; the case $c < 0$ is symmetric and $\lvert c\rvert > 1$ is worse still.
3. In `score_day`, keep `se_zero[j]` and append `{"metric": "explained_var", "value": 1 - sq[m].mean() / se_zero[j][m].mean()}`
   inside the `bname == "all"` branch; the model's value on the first full run is in `reports/fv/gap/summary.csv`.

</details>

## 8. Takeaway

When the target is mostly exactly zero, score the conditional mean (squared error), not the median (absolute error),
and always read the size slope next to it. Next card in the thread: reading an impulse-response curve and its fold
spread (the C9 curve report).
