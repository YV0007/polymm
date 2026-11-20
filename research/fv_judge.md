# The judge: how to read its numbers

> Reading map for the fair-value harness (Notion "Harness walkthrough", items D10–D14). Written before any number exists so that the
> interpretation is fixed in advance. Architecture: `research/fv_architecture.md`; fitter: `research/fv_fitting_machine.md`;
> cards: `learning/L002` (walk-forward), `learning/L003` (ridge). Dated 2026-11-20.

## 1. The ladder of comparisons

Every comparison is one rung apart, so a difference between two rungs is attributable to exactly one thing.

| rung | forecast $\hat y_t(h)$ | free parameters | the one question it answers |
|---|---|---|---|
| (a) zero | $0$ | none | is there anything to model |
| (b) theo alone | $\pi\, g_t$, $g_t = \tilde x_t - x_t$, $\pi$ hand-set from S1/S2 | none fitted | is fitting worth doing |
| (c) Kalman | $\big(1-(1-\theta)^{h/\delta}\big)\,\hat g_t$, gap filtered | 3 | do extra features add to the one effect we know |
| linear core | $\sum_j b_j \kappa_j(h) z_{j,t}$, ridge, walk-forward | ~30 | the candidate |
| core + booster on the residual | monotone gradient booster at 0.25 s and 1 s | many | ceiling: is there structure the linear form misses |

(a)–(c) are floors the candidate must clear. The booster is a probe, never the product: if it wins on tick crossings out of sample on
most days, find what it used (an interaction, a threshold), hand-build it as a feature of the linear core, rerun. If it does not win,
stop looking for non-linearity.

## 2. What beating each floor means

Paired daily gain $d_k$ (sign fixed so that $d_k > 0$ = candidate better, per metric), mean $\bar d$, sd across days $\hat\tau_d$,
$t = \bar d \sqrt{13} / \hat\tau_d$. Three tiers (D14, 2026-11-20, kept flexible on purpose):

- "Clearly" = at least 10 of 13 days and $t \ge 3.6$ (mean gain larger than the day-to-day sd). Ships.
- "Marginal" = at least 10 of 13 days and $2 \le t < 3.6$. Ships only if the candidate costs nothing extra (no new feature, no new
  parameter); otherwise keep the rung below and re-test when more days are in. Treat as "barely" in the table.
- "Barely" = $t < 2$ or fewer than 10 of 13 days. A tie is not a win.

Jump-day hold-out applies to every tier: $\bar d_{\text{jump}} \ge -\mathrm{SE}_{\text{jump}}$, or the candidate does not ship.

| benchmark | beat it clearly | beat it barely | do not beat it |
|---|---|---|---|
| (a) zero | the row carries information; continue | the data barely predicts the book; check the feature pipeline before anything else | nothing in our data predicts the book. Fair-value stage is dead; quote around the mid, work on queue and rewards |
| (b) theo | fitting beats hand-setting; the data knows the catch-up curve better than one number | the S2 number is about right; fitting adds little | quote off $\pi g_t$, skip the fitting machine |
| (c) Kalman | the extra features and free curves carry information beyond "the book lags BTC"; ship the full model | tie: ship the Kalman, 3 parameters that cannot break beat 30 that might | overfitting or the features are copies of the gap; ship the Kalman, go back to the feature ladder |

## 3. The feature ladder inside the core (stacked, never stripped)

Features enter one at a time on top of what is already in, in order of prior strength: gap → BTC momentum (1 s, 5 s) → flow and book
imbalance → spread, tte, session interactions. Each run is scored against the Kalman (fixed anchor) and the previous run (marginal gain).
A feature survives on the error columns; the weight columns explain why.

| what you see across folds | read as | action |
|---|---|---|
| new weight stable, earlier weights unchanged, test error improves | new information | keep |
| new weight stable, test error unchanged | real but useless at these horizons | drop |
| new weight swings, an earlier weight swings the other way, their sum holds, error unchanged | near-duplicate (L003) | drop the new one |
| new weight swings, test error worse | overfitting | drop; check $\lambda$ |

Report per feature: mean $b$, sd across folds, $\Delta$ cent error at 0.25 s and 1 s vs previous run, days improved. Weight stability is
necessary, not sufficient. Finish with one leave-one-out pass on the full set.


## 4. Metrics (D12)

**Correction 2026-11-20 (first run of the harness, before the freeze).** The cent error is scored two ways and the
**root-mean-square** one decides. Reason: the mid moves in 1 ¢ ticks, so at short horizons most targets are exactly zero
and the mean absolute error is minimised by the conditional *median*, which is "no move"; under it the zero forecast is
nearly unbeatable however informative a model is. A quote needs the conditional *mean* of the mid (expected markout is
linear in the mean error), and the squared error is the scoring rule whose minimiser is the mean. Both are reported;
RMSE in cents is the acceptance metric, MAE is shown so the tick floor stays visible.

The fitter minimises a Huber loss on scaled log-odds residuals; the judge scores on three business metrics plus, in the simulator, the
markout of the fills that actually happen. The loss is the fitter's tool; the metrics are what the quoter pays for.

Notation: forecast log-odds $\hat x_{t+h} = x_t + \hat y_t(h)$, forecast price $\hat p_{t+h} = \operatorname{logit}^{-1}(\hat x_{t+h})$ with
$\operatorname{logit}^{-1}(x) = 1/(1+e^{-x})$ (the logistic function, not a standard deviation), realised mid $p_{t+h}$. All in cents.

| metric | definition | what it measures | money link (P&L decomposition) |
|---|---|---|---|
| **cent error at $h$** | $e_t(h) = \lvert \hat p_{t+h} - p_{t+h} \rvert$; report mean and the ratio to the zero forecast's $\lvert p_t - p_{t+h} \rvert$ | how far the quote centre is from where the mid will be when a taker hits it | term ②: a fill against a fair value off by $e$ cents loses about $e$ cents per share. Mean $e$ at the reaction horizon is the expected adverse-selection cost per fill of quoting off this forecast |
| **fraction of the move captured** | on rows with a move event (BTC jump $\ge$ threshold at $t$): slope of realised on forecast, $\beta = \text{Cov}(y_t(h_r), \hat y_t(h_r)) / \text{Var}(\hat y_t(h_r))$, and $\text{mean}(\hat y)/\text{mean}(y)$ by sign, at $h_r \in \{1, 5, 30\}$ s | on the rows that cost market makers money, how much of the eventual move the forecast sees now | the jump loss $\mathbb E[(\lvert J \rvert - h)^+]$ of the cancel rule: the share captured is the share of that loss we avoid by repricing before the sweep |
| **tick-crossing accuracy** | classify each row: mid at $t+h$ is $\ge 1$ ¢ above, $\ge 1$ ¢ below, or within 1 ¢ of $p_t$; forecast the same from $\hat p_{t+h}$; report hit rate on the up/down rows and false-alarm rate on the stay rows | whether the forecast is on the right side of the tick, which is the only thing a 1 ¢ quote decision can use | the decision stay / step up / step down at the touch; a forecast right by 0.3 ¢ on the wrong side of the tick earns nothing |
| **markout of fills** (simulator) | $s_i(m_{i}^{\tau} - P_i)$ over the fills the simulated quoter gets | the metric that is the money | ① + ② directly (D-039) |

Why these and not $R^2$ or the loss: the loss is a smooth convex proxy that makes the fit a closed form across eight horizons (L003);
the metrics are non-smooth (absolute value, event conditioning, a tick indicator), in the unit the business uses (cents, not log-odds),
and weighted toward the rows that matter (events, crossings). Optimising them directly would be non-convex, slow, and fit noise in the
thresholds. Train on the surrogate, select on the business metrics; keep the fitter unable to see the judge.

Error bars: every metric is a per-day number; report the mean and sd across the test days, and the count of days improved vs the
benchmark. The per-row formula standard error is not used (rows are dependent, L001/L002). Overlapping horizons: HAC within a day if a
single-day number is quoted.

Measured 2026-11-20 on the mean 60 s markout of 870k fills: naive pooled SE 0.019 ¢; batch-means SE within a day (120 s blocks)
1.4 to 2.3 times the naive one (effective rows about half); SE across the 13 daily means 0.086 ¢, 4.5 times naive, because daily means
range from −0.07 to +0.95 ¢ (regime). Two layers of dependence, overlap within a day and regime between days; the across-days SE carries
both, so it is the default. The "at least 10 of 13 days" criterion is a sign test and needs no variance estimate at all.

Scored apart: jump days, the last minute before expiry.
