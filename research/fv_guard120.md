# Guard test: does minute 13 (τ 60–120 s) pull the shared weights of the body?

*2026-11-26 · composite BTC source (D-070, equal weights, hash `d13e839382d7`) · 11 days 2026-11-14 … 11-24, 9 test days 11-16 … 11-24 · feats m0,m1,m2,m3,m4,u0,u1,b0 · W2 scored fit (D-062).*

## 1. Question

The harness fits one linear model on every row with $30 \le s_{in}$ and $\tau \ge 60$ s (`EDGE_S = (30, 60)`), and scores the last 60 s apart.
Yehor has decided not to quote the last minute and to park last-two-minute research. Before parking: minute 13 (τ 60–120 s) is **inside** the fit.
Earlier today we found that pass-through falls with moneyness, that the last two minutes are 2–5× more sensitive (theta), and that minutes
13–14 carry 48 % of the simulator's rung-1 loss. If minute 13 behaves differently from the body, its rows pull the shared coefficients and the body
forecast pays for it. The guard: refit with `EDGE_S = (30, 120)` (run `guard_e120`, hash `e7578873408e`) and compare with the current fit (`comp_eq`).

Why the comparison is scored by hand (`research/fv/guard120_compare.py`): `score_ok` and `last_ok` both follow `EDGE_S` (`data.py:399–403`), so
under edge 120 the judge's `tau:60-120s` block is empty and its `last` block covers 0–120 s. The script rebuilds the nine test-day tables once,
takes each fold's W2 β at 0.25 s and 1 s from `curves.csv` (the forecast at one horizon is $\hat y = z^\top \beta(h)$, so the two numbers suffice),
and scores both fits on rows defined identically: body = τ ≥ 120 s, block = 60 ≤ τ < 120 s.

## 2. Predictions (written before the run)

Leverage of the block. At 0.25 s the 60–120 s rows are 245 174 of 5 897 288 scored rows (4.2 %). Their variance is larger: zero-forecast RMSE
1.24 cents vs 0.58 on all rows, a variance ratio of about 4.6; the features scale with the slope $s \propto 1/(\sigma\sqrt{\tau_{eff}})$, so with
$\tau \approx 90$ s against a body median near 450 s the feature variance is roughly 5× the body's. The block therefore holds roughly
$0.042 \times 5 \approx 20\,\%$ of $\sum z z^\top$: enough leverage to move a coefficient if its response differs.

Does its response differ? `research/fv_basis.md` §pass-through: β at 60–75 s is 0.27 at 0.25 s, the same as the body's 0.23–0.28; the decline to
0.09 happens below 30 s. So the block's pass-through is near the body's, and dropping it should move the weights little.

| quantity | prediction |
|---|---|
| m0 β at 0.25 s (now 0.493) | rises by 0.005–0.015 (1–3 %), i.e. 1–3 i.i.d. SE but under 1 fold sd (0.014) |
| m0 β at 1 s (now 0.994) | rises by 0.01–0.03 (1–3 %) |
| b0 β at 0.25 s (now −0.808) | the most sensitive: moves 5–10 % toward zero (less negative), since minute-13 moves are the largest in log-odds units and drive the size term; likely over 1 SE on either yardstick |
| u0 β (now −0.051 / −0.174) | within 1 SE: own-move mean reversion is a book property, not a τ property |
| body cent RMSE (τ ≥ 120 s), 0.25 s | unchanged within noise: change under 0.002 cents (0.4 %), paired t under 2 |
| body cent RMSE, 1 s | unchanged within noise: change under 0.005 cents |
| 60–120 s block RMSE, 0.25 s: e60 (in-fit) 1.1175 → e120 (out-of-fit) | worse by 0.5–1 %: about 1.125 |
| 60–120 s block RMSE, 1 s: e60 3.1707 → e120 | worse by 0.5–1.5 %: about 3.20 |
| heterogeneity Q (8 df, i.i.d. SE) | formally huge (hundreds), because 245 k rows a day make every SE tiny and the i.i.d. SE ignores the overlap of 100 ms rows; the economic statistic is the block β against the body β: predicted within 10 % for m0, farther for b0 |

Expected verdict: **outcome A** on the body (the shared weights are not pulled in any way the body error can see), with the caveat that b0 may
shift by more than its SE. A b0 shift alone is not a reason to change `EDGE_S`: the size term is a correction for the largest moves and the
last-two-minute moves are where those live.

## 3. Results

Runs: `reports/fv/comp_eq` (edge 60, hash `d13e839382d7`, the current fit) and `reports/fv/guard_e120` (edge 120, hash `e7578873408e`, 64 s).
Comparison: `research/fv/guard120_compare.py` → `research/fv/guard120_{betas,errors,hetero_days,hetero_pooled}.csv`, log `reports/fv/logs/guard120_compare.log`.
Sanity: the script's e60 in-fit block RMSE (1.1175 at 0.25 s, 3.1707 at 1 s) reproduces the judge's own `tau:60-120s` rows exactly.

### (a) Coefficient shifts of the scored W2 fit, mean over the nine folds

Two yardsticks. $SE_{iid}$ is the OLS standard error of the per-horizon fit from the cached sufficient statistics of the 10-day fold; it treats
100 ms rows as independent, so it understates the true SE and shift divided by it is an upper bound. The fold sd is the spread of β across the nine
nested folds, the yardstick `perp_tests_compare.py` uses; 9/9 means the shift has the same sign in every fold.

| h | feat | β e60 | β e120 | shift | shift in % | shift over SE iid | shift over fold sd | same sign |
|---|---|---|---|---|---|---|---|---|
| 0.25 s | m0 | 0.4929 | 0.4933 | +0.0004 | +0.1 | 0.6 | 0.03 | 6/9 |
| 0.25 s | m1 | 0.1426 | 0.1506 | +0.0080 | +5.6 | 29 | 1.2 | 9/9 |
| 0.25 s | m2 | 0.0550 | 0.0623 | +0.0073 | +13 | 35 | 1.9 | 9/9 |
| 0.25 s | m3 | 0.0312 | 0.0358 | +0.0046 | +15 | 28 | 1.5 | 9/9 |
| 0.25 s | m4 | 0.0012 | 0.0021 | +0.0009 | +70 | 14 | 2.2 | 9/9 |
| 0.25 s | u0 | −0.0510 | −0.0601 | −0.0091 | +18 | 33 | 1.3 | 9/9 |
| 0.25 s | u1 | −0.0327 | −0.0384 | −0.0057 | +17 | 34 | 2.4 | 9/9 |
| 0.25 s | b0 | −0.8076 | −0.8793 | −0.0717 | +8.9 | 22 | 1.6 | 9/9 |
| 1 s | m0 | 0.9935 | 0.9883 | −0.0052 | −0.5 | 2.5 | 0.4 | 7/9 |
| 1 s | m1 | 0.3305 | 0.3545 | +0.0239 | +7.2 | 32 | 1.6 | 9/9 |
| 1 s | m2 | 0.1679 | 0.1869 | +0.0190 | +11 | 34 | 1.6 | 9/9 |
| 1 s | m3 | 0.0973 | 0.1136 | +0.0163 | +17 | 36 | 1.8 | 9/9 |
| 1 s | m4 | 0.0040 | 0.0080 | +0.0041 | +103 | 23 | 4.0 | 9/9 |
| 1 s | u0 | −0.1741 | −0.2040 | −0.0299 | +17 | 40 | 2.1 | 9/9 |
| 1 s | u1 | −0.0956 | −0.1145 | −0.0190 | +20 | 41 | 2.2 | 9/9 |
| 1 s | b0 | −1.4419 | −1.4673 | −0.0254 | +1.8 | 2.9 | 0.7 | 5/9 |

Reading: m0 does not move (prediction right). Everything else moves in one direction on every fold: without minute 13 the older bands m1–m4
carry **more** of the body's response (5–17 % more, m4 doubles from a tiny base), the own-move reversal u0, u1 is **stronger** (17–20 %), and the
size term b0 is more concave at 0.25 s (9 %). Prediction wrong in direction for b0 (it moved away from zero, not toward it) and wrong in size for
the small coefficients: they shift by 1–4 fold sd, not under one.

### (b) Body rows, τ ≥ 120 s, the rows both fits share

| h | zero | e60 | e120 | e120 − e60 | in % | days e120 better | paired t |
|---|---|---|---|---|---|---|---|
| 0.25 s | 0.5278 | 0.4643 | 0.4639 | −0.0004 | −0.09 | 6/9 | −2.2 |
| 1 s | 1.4311 | 1.3027 | 1.3018 | −0.0009 | −0.07 | 8/9 | −3.0 |

Per day, 5.65 M rows at 0.25 s. The sign rule of the judge (`sign_threshold(9)` = 8 of 9) passes at 1 s and fails at 0.25 s. The gain is
real in direction and negligible in size: a tenth of a percent of the error, 0.0004–0.0009 cents. Prediction right (unchanged within what a desk
would act on), the t statistics were predicted under 2 and came out 2.2 and 3.0.

### (c) The 60–120 s block, 245 k rows in all

| h | zero | e60 in-fit | e120 out-of-fit | e120 − e60 | in % | days e120 worse | paired t |
|---|---|---|---|---|---|---|---|
| 0.25 s | 1.2396 | 1.1175 | 1.1222 | +0.0047 | +0.42 | 9/9 | 6.1 |
| 1 s | 3.3536 | 3.1707 | 3.1796 | +0.0089 | +0.28 | 8/9 | 3.0 |

The body weights still beat zero on minute 13 by 9.5 % at 0.25 s and 5.2 % at 1 s; having the block in the fit buys it 0.3–0.4 %. Prediction right
(0.5–1 % predicted, 0.3–0.4 % found).

### (d) Heterogeneity: minute 13's own fit against the body fit

Per day, the same eight features fitted by OLS on the 60–120 s fit rows alone (τ in [60, 120), mid in the fit band), against the pooled e120
body fit (11 days, τ ≥ 120 s):

$$
Q = \sum_{j=1}^{8} \frac{(\hat\beta_{j}^{\,block} - \hat\beta_{j}^{\,body})^{2}}{SE_{j,block}^{2} + SE_{j,body}^{2}}
$$

which is $\chi^2(8)$ under homogeneity (5 % point 15.5), with the same i.i.d. SE caveat (overlap inflates Q). Per day Q runs 88–3105 at 1 s and
209–1932 at 0.25 s; pooled over the nine test days Q = 4900 at 0.25 s and 6373 at 1 s, from 145 k block rows. Formally rejected on every day, as
predicted. The economic statistic is the ratio of the block's β to the body's:

| h | m0 | m1 | m2 | m3 | m4 | u0 | u1 | b0 |
|---|---|---|---|---|---|---|---|---|
| 0.25 s | 1.70 | 0.68 | 0.39 | 0.21 | −0.87 | 0.11 | 0.21 | 2.02 |
| 1 s | 1.41 | 0.55 | 0.36 | 0.18 | −1.09 | 0.12 | 0.09 | 1.90 |
| per-day range of m0 | 1.3–2.2 | | | | | | | |
| per-day range of b0 | 1.5–3.3 | | | | | | | |

Minute 13 is a different regime, and a consistent one across days: the pass-through of the **latest** 100 ms is 1.4–1.7× the body's (0.79 vs 0.47
at 0.25 s), the older bands carry a fifth to two thirds of their body weight, the own-move reversal is almost absent (a tenth), and the size
concavity is twice as strong. Prediction wrong: m0 was expected within 10 % of the body (the 60–75 s slope of `fv_basis.md` was read as the
body's), b0 was expected to be the one that differs; both differ, and m0 by more.

Why the body coefficients moved the way they did now reads cleanly: minute 13 has a large, fast m0 response and no u0 reversal, so with it in the
pool the shared fit puts more on m0's **direction** through b0 and less on the slow bands and the reversal; take it out and the body's slower,
reverting structure reappears (m1–m4 up, u0 and u1 up in size). m0 itself is pinned by the body's 97 % of the rows.

## 4. Verdict: outcome B, economically marginal

By the test's own rule this is **outcome B**: the shifts are larger than 1 SE on both yardsticks (1.2–4 fold sd, same sign on 9/9 folds, for seven
of the eight coefficients) and the body error improves on 8 of 9 days at 1 s (paired t −3.0, the sign rule passes). Minute 13 does pull the shared
weights, and it does so because its response is a different regime (section d), not because of noise.

The size of the pull on the body forecast is a tenth of a percent of the cent error, far below anything the simulator could see; the pull is
on the small coefficients (older bands, own-move, size term), while m0, which carries most of the forecast, does not move. Nothing in D-060 … D-070
changes.

**Recommendation.**
1. `EDGE_S = (30, 120)`: the fit then models exactly the rows the engine will quote, the body gains a little on 8 of 9 days, and the regime that
   the shared linear model fits badly leaves the pool. This is a contract change: the hash moves, and every run from then on is on the new hash
   (E18), so the ladder's current runs are not comparable with runs after the change and the headline baseline must be re-recorded once
   (`comp_eq` on the new contract: 64 s). It also matches the quoting decision already taken.
2. Simulator reduce-only from τ = 120 s, not 60 s: minute 13 has 1.7× the body's instantaneous pass-through and twice the concavity, i.e. it is
   the first minute of the regime where a resting quote is picked off by the latest 100 ms of BTC; minutes 13–14 carry 48 % of rung-1's loss.
3. Not recommended now: a separate minute-13 model. Section (d) says one would fit far better than the shared weights, but the rows are not to be
   quoted, so the research is parked with the rest of the last-two-minutes work. The per-day block β in `guard120_hetero_days.csv` are the
   starting point if it is ever reopened.

**How a desk reads it.** Pooling regimes into one linear fit is the standard way to lose a little everywhere: the coefficients that differ most
(here u0, the own-move reversal) get averaged toward the big block, and the diagnostic is exactly this, refit without the suspect block and watch
the small coefficients move in one direction on every fold while the headline error barely changes. The decision is made on the regime evidence
(section d), not on the 0.1 %; the 0.1 % only says the body was not being hurt. The number that matters for money is the 48 % of rung-1 loss in
minutes 13–14, and that is a quoting rule (reduce-only), not a fair-value rule.

**Limits.** Nine test days, one BTC source (composite, equal weights). $SE_{iid}$ ignores the overlap of 100 ms rows, so shift/SE and Q are inflated;
the fold-sd yardstick uses nested folds, so its nine values are not independent either. The comparison uses the W2 β at two horizons only
(the forecast at one horizon is the one vector, so this is exact for the scores, but the full curves were not compared). The block's own fit
(section d) was not scored out of sample. The 0.25 s body gain fails the sign rule (6/9).

**Uncommitted (nothing committed, per the task).** `src/polymm/fv/__main__.py` (`--edge-end`, default unchanged; the file also carries other
sessions' uncommitted edits), this note, `research/fv/guard120_compare.py` and its four csv outputs, `reports/fv/guard_e120/`, `research/fv_guard_e120.md`
and `research/fv/guard_e120_*.png` (written by the judge's report), `reports/fv/logs/guard_e120.log`, `reports/fv/logs/guard120_compare.log`,
and eleven cache pickles `reports/fv/cache/*_e7578873408e.pkl`. The default contract (`EDGE_S = (30, 60)`, hash `d13e839382d7`) is untouched.
