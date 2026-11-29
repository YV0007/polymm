# Learning track

Two goals run through the project (D-059). The **outcome** is a profitable market maker. The **process** is Yehor learning the
mathematics, statistics, machine learning, coding, data handling and market-making science well enough to make these decisions alone.

Every important step of the project produces a **lesson card** in this folder, built on the code and data we just used. One concept per card. Cards follow the step of the plan we are on.

## Lesson card format

1. **Where it sits:** the project step that needs it, and what goes wrong without it.
2. **Intuition:** first, from a concrete example, slightly fuller than in L001 but short; the card stays technical.
3. **Maths:** definitions, the derivation step by step, the assumptions and when they break.
4. **Code:** the 5–20 lines in our repo that do it, explained line by line: the idiom, why it is written that way, the pitfall avoided.
5. **Quick test:** a runnable script on our data (`learning/LNNN_*.py`), with the numbers.
6. **How to read it:** how a desk reads the number, and the common mistake.
7. **Drills:** three short exercises: predict a number before running, derive a step, write a few lines of code. Answers folded at the bottom.
8. **Takeaway:** the reusable rule ("when you see X, do Y") and what the next card in the thread will be.

Production code stays Claude's (D-005). Drills are Yehor's: answers in the chat, code in `learning/drills/`. Claude checks them.

## Status levels

- **seen:** Yehor says he went through the card properly (reading it is not enough).
- **drilled:** the drills were answered correctly.
- **solo:** Yehor solved a fresh problem on project data alone, start to finish, and Claude only reviewed.

## Syllabus and log

| subject | topic | where in the project | card | status |
|---|---|---|---|---|
| statistics | standard errors with dependent data, clustering, bootstrap, $t$-stat | wallet edges (D-045, D-055) | [L001](L001_significance.md) | skimmed, not counted |
| statistics | multiple testing, winner's curse, persistence as the real test | ranking 1 230 wallets (D-055) | | |
| statistics | overlapping horizons, HAC / Newey–West errors | 8-horizon targets (D-054) | | |
| statistics | rank correlation (Spearman), effect size vs significance | persistence, screen (D-055, D-057) | | |
| ML | least squares and the normal equations, covariance over variance | fitting machine (D-054) | [L003](L003_ridge_collinearity.md) | chat seen 2026-11-18, card new |
| ML | ridge, directions and eigenvalues, why near-duplicate features explode, the flat tax | fitting machine (D-054), judge D11/D13 | [L003](L003_ridge_collinearity.md) | chat seen 2026-11-18, card new |
| ML | Huber loss, IRLS | fitting machine (D-054) | chat 2026-11-18 | seen |
| ML | walk-forward splits, embargo, leakage, the shuffled-target check | the judge, D10 | [L002](L002_walk_forward.md) | new |
| statistics | scoring rules: median vs mean on a tick floor, MAE vs RMSE, the size slope | the judge, D12 (first harness run 2026-11-20) | [L004](L004_scoring_rule_tick_floor.md) | new |
| statistics | reading a fit: weight in effect, variance share, $R^2$ by horizon, all from the sufficient statistics | judge output of a feature batch (bands, 2026-11-23) | [L005](L005_reading_a_fit.md) | new |
| statistics | reading a pass-through surface: cell ratio $G_c(h)$, block jackknife SE, dispersion test $Q$, collapse, attribution by fingerprint | conversion structure plan, steps 0–3 (2026-11-29) | [L006](L006_surface_method.md) | new |
| ML | logistic regression by Newton / IRLS, AUC | followers' trigger (D-058) | | |
| ML | k-means, standardisation | taker classes (D-055) | | |
| maths | log-odds, the logistic function, why we work in $x$ not $p$ | target (D-054) | | |
| maths | digital option $p = \Phi(d_2)$, slope of $p$ in BTC | fair value (D-048, S2) | | |
| maths | Glosten–Milgrom, break-even spread | adverse selection (stage 4) | | |
| maths | exponential response curves, the dictionary of speeds | fitting machine (D-054) | chat 2026-11-18 | seen |
| coding | numpy vectorisation: `bincount`, matrix bootstrap, broadcasting | L001, wallets.py | [L001](L001_significance.md) | skimmed, not counted |
| coding | window sums with `cumsum` + `searchsorted`, polars time splits | L002 | [L002](L002_walk_forward.md) | new |
| coding | per-day sufficient statistics $G, g$, leave-one-day-out by subtraction, `np.linalg.solve` | L003, fitting machine | [L003](L003_ridge_collinearity.md) | new |
| coding | polars: lazy scans, `join_asof`, `over`, memory-bounded pipelines | build.py files | | |
| coding | tests on synthetic data, sign-convention tests | tests/test_takers.py | | |
| data | venue clocks vs receive clocks, as-of joins without look-ahead | D-046, takers/build.py | | |
| data | YES-equivalent sign conventions, maker vs taker view | D-024, D-045 | | |
| MM science | markout decomposition ①–④, adverse selection | stage 4, D-039 | | |
| MM science | flow segmentation, toxicity by counterparty | D-055 | | |
| MM science | cancel race, reaction time, queue priority | D-056, stage 5 | | |
