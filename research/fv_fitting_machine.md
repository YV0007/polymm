# The fitting machine (Layer 2 of the fair-value forecast)

> Walkthrough written 2026-11-18 for the phase 1 build. Companion to `research/fv_architecture.md`
> and the Notion page "Phase 1 plan — the harness". Math, intuition and design reasons; the code
> lives in `src/polymm/fv/` once built.

## 1. The object we fit

**Objective.** For every event $t$ we want the whole vector of forecasts
$\hat x_t(h) - x_t$ for $h \in \{0.1, 0.25, 0.5, 1, 2, 5, 30, 60\}$ s, where $x$ is the mid in log-odds.
A linear forecast says: each feature $z_{j,t}$ pushes the future mid by an amount that depends on the horizon,

$$
\hat x_t(h) - x_t \;=\; \sum_j \beta_j(h)\, z_{j,t} .
$$

So the thing to estimate is not a number per feature but a **curve per feature**, $\beta_j(h)$: the
impulse response of the Polymarket mid to one unit of feature $j$. Eight horizons times $J$ features
is $8J$ numbers.

**Obstacle.** Fitting the eight horizons as eight separate regressions (the "direct" method) has three
problems. The noise $\sigma_h$ of $y_h = x_{t+h}-x_t$ grows with $h$ while the signal plateaus, so the
30 s and 60 s coefficients are very noisy. Nothing forces the eight numbers to lie on a smooth curve, so
the long end wiggles and the wiggles are noise. Nothing is shared: what we learn about the gap at 1 s
does not help the estimate at 2 s, although physically the 2 s response is the 1 s response plus a bit more.

**What S1 tells us the curve looks like.** After a perp move the PM mid does nothing for 150–220 ms,
then catches up: half of the final move by about 400 ms, 85 % by 1 s. That is a lag-then-relaxation
shape. The simplest model of relaxation to a level is first-order:

$$
\phi_\theta(h) = 1 - e^{-h/\theta}, \qquad t_{50} = \theta \ln 2 .
$$

With $t_{50} = 0.4$ s, $\theta \approx 0.58$ s and $\phi(1\,\text{s}) \approx 0.82$, close to the 85 % measured.
One exponential is too rigid though: the catch-up is a mixture of fast sweeps and slow repricing, and
some features are transient (they move the mid and the mid comes back).

**The dictionary of speeds.** Instead of one $\theta$ we fix a small grid of speeds and let each
feature's curve be a weighted sum of them:

$$
\beta_j(h) \;=\; \sum_{k=1}^{K} a_{jk}\, \phi_k(h), \qquad \phi_k(h) = 1 - e^{-h/\theta_k},
\qquad \theta_k \in \{0.1,\, 0.3,\, 1,\, 5,\, 30\}\ \text{s}.
$$

Properties that come for free:

- $\beta_j(0) = 0$: at zero horizon the forecast change is zero. Built into the basis, nothing to fit.
- $\beta_j(h) \to b_j = \sum_k a_{jk}$ as $h$ grows: every curve has a **plateau**, the permanent part of the response.
- Same-sign coefficients give a rising, settling curve (a permanent input such as the gap).
  Mixed signs give a hump: $a_{j1} > 0$, $a_{j3} < 0$ means "up within 0.1 s, back down over 1 s" (a transient input such as book imbalance).
- Fixed speeds keep the problem **linear in the parameters** $a_{jk}$, although it is nonlinear in $h$. Fitting the $\theta_k$ themselves would be a non-convex problem; with a dictionary we never have to.
- Log-spaced speeds (×3 apart) cover 0.1 s to 30 s evenly. Neighbouring curves are similar at the eight sampled horizons, i.e. collinear, which is why the solver below is ridge and not plain least squares.

**Why not something else for the curve.** A free spline in $h$ has about the same number of parameters
but no physical meaning, no automatic zero at $h = 0$ and no plateau. A polynomial in $\log h$ is
unbounded. Iterating a one-step model forward (VAR style) compounds errors and needs a model of how
the features themselves evolve; we keep it only as a sanity check.

**Matrix view.** Let $B$ be the $J \times 8$ matrix of free coefficients $\beta_j(h_m)$ and
$\Phi$ the $8 \times K$ matrix $\Phi_{mk} = \phi_k(h_m)$. The dictionary says

$$
B = A\,\Phi^\top, \qquad A = (a_{jk}) \in \mathbb{R}^{J \times K}.
$$

Every row of $B$ lives in the $K$-dimensional column space of $\Phi$. The free fit is unconstrained $B$
($8J$ numbers); the dictionary fit is $A$ ($5J$ numbers). The count barely changes; the structure is
what we buy: smoothness across horizons, the right behaviour at both ends, and a plateau pinned by the
short horizons where the data are clean, so the 30 s and 60 s points stop being free to wander.

## 2. One regression for all horizons

**Objective.** Estimate every $a_{jk}$ jointly from all horizons at once, so that one pass over the
events produces the whole vector.

**Construction.** For event $t$ and horizon $h$ build the regressor vector

$$
w_{t,h} \;=\; \phi(h) \otimes z_t \;=\; \big(\phi_k(h)\, z_{j,t}\big)_{j,k} \in \mathbb{R}^{JK},
$$

and the target $y_{t,h} = x_{t+h} - x_t$. Stack the eight horizons as eight rows per event:

$$
y_{t,h} = w_{t,h}^\top a + \varepsilon_{t,h}, \qquad a = \operatorname{vec}(A).
$$

The same coefficient vector $a$ serves every row; the horizon enters only through $\phi(h)$.
Prediction is one small bilinear product: compute $z_t$ once, then

$$
\hat x_t(h) - x_t = z_t^\top A\, \phi(h) \quad \text{for all eight } h,
$$

which is why one model gives the vector and the live engine evaluates it in microseconds.

## 3. The loss and the solver

**Objective.** A fit that (a) does not let the long horizons dominate just because their errors are
bigger, (b) is not dictated by a dozen jump events, (c) stays well-posed despite the collinear dictionary.

**(a) Per-horizon scaling.** $\operatorname{Var}(y_h)$ at 60 s is far larger than at 0.1 s (roughly like
$h$ for a diffusing price). Plain least squares over the stacked rows minimises the sum of squared
errors, so the long horizons would decide the coefficients and the 0.25 s and 1 s points we care
about would be an afterthought. This is the bias Yehor raised. Fix: standardise each row by a horizon
scale $\sigma_h$ estimated on training data from the zero-forecast benchmark,

$$
\tilde y_{t,h} = y_{t,h}/\sigma_h, \qquad \tilde w_{t,h} = w_{t,h}/\sigma_h ,
$$

so every horizon contributes about equally. Equivalent to weighted least squares with weights $1/\sigma_h^2$.
Item D13 of the plan fits the gap-only model under three weightings and checks that the curve does not move.

**(b) Huber loss.** Log-odds moves have fat tails: a 5 bp BTC jump produces a residual many times the
typical one, and squared loss would let a handful of them set the coefficients. Huber is quadratic
inside a band and linear outside:

$$
\rho_c(u) = \begin{cases} \tfrac12 u^2 & |u| \le c \\ c|u| - \tfrac12 c^2 & |u| > c \end{cases},
\qquad c = 1.345 .
$$

(With $c = 1.345$ the estimator keeps 95 % efficiency if the noise were Gaussian; the standard choice.)
It is solved by iteratively reweighted least squares: compute residuals $r_i$, set
$\omega_i = \min(1, c/|r_i|)$, re-solve the weighted problem, repeat two or three times.

There is a tension here. Jumps are where a market maker loses money, yet Huber down-weights them in
the fit. We resolve it in two places, not by changing the loss: the judge reports metrics conditional
on moves and on the jump-day hold-out separately, so we see if the down-weighting cost anything; and
the gap feature itself carries the jump, so the response to a 5 bp move is estimated from the many
1–2 bp moves. S1 says pass-through falls with move size (1.45 → 0.98 → 0.37 ¢/bp), so a pure linear
response is known to be wrong at the large end. That nonlinearity is handled by regime amplitudes in
Layer 2 (buckets by $|{\rm move}|$) and is exactly what the residual booster is meant to find.

**(c) Ridge.** The curves $\phi_{0.3}$ and $\phi_{1}$ sampled at eight points look alike; the
unregularised solution answers with huge offsetting coefficients. A quadratic penalty
$\lambda \lVert a \rVert^2$ pulls the solution toward small, smooth curves. $\lambda$ is chosen by a
fixed rule, never by hand: leave-one-day-out within the training days over a fixed grid, pick the
minimiser of the validation loss. Later, for a feature with a measured prior (the gap's pass-through),
the penalty can become $\lambda \lVert a - a^0 \rVert^2$; phase 1 shrinks to zero.

**The full objective.**

$$
\hat a = \arg\min_a \; \sum_{t}\sum_{h} \pi_t\, \rho_c\!\big(\tilde y_{t,h} - \tilde w_{t,h}^\top a\big) \;+\; \lambda \lVert a \rVert^2 ,
$$

with $\pi_t$ the sampling weight of the row (section A4 of the plan). Each IRLS step solves a weighted
ridge, whose closed form is

$$
a = \Big(\sum_i \omega_i \tilde w_i \tilde w_i^\top + \lambda I\Big)^{-1} \sum_i \omega_i \tilde w_i \tilde y_i ,
$$

where $i$ runs over all (event, horizon) rows and $\omega_i$ collects the sampling, horizon and Huber weights.

## 4. Sufficient statistics: why this scales and why walk-forward is free

**Objective.** Fit on 13 days × tens of millions of events × 8 horizons without holding it in memory,
and refit 13 times for walk-forward without re-reading anything.

**The trick.** Both sums in the closed form are sums over rows, so they decompose over days and over
horizons. Because $w_{t,h} = \phi(h)\otimes z_t$, we can store statistics in the small feature space:

$$
S_{d,h} = \sum_{t \in d} \omega_{t,h}\, z_t z_t^\top \in \mathbb{R}^{J\times J}, \qquad
s_{d,h} = \sum_{t \in d} \omega_{t,h}\, z_t\, y_{t,h} \in \mathbb{R}^{J},
$$

one pair per day $d$ and horizon $h$. Then for any training set $D$ and any horizon weights $v_h$,

$$
G = \sum_{d\in D}\sum_h v_h\, \phi(h)\phi(h)^\top \otimes S_{d,h}, \qquad
g = \sum_{d\in D}\sum_h v_h\, \phi(h) \otimes s_{d,h}, \qquad a = (G + \lambda I)^{-1} g .
$$

Consequences:

- Training on days 1..k is adding matrices. Thirteen walk-forward folds cost thirteen tiny solves.
- Leave-one-day-out for $\lambda$ is the same addition with one term left out.
- The **free per-horizon fit** uses the same statistics: $\beta(h) = (\sum_d S_{d,h} + \lambda I)^{-1}\sum_d s_{d,h}$. One pass over the data gives both the dictionary and the diagnostic.
- The D13 weighting experiment is a change of $v_h$ at solve time, no recomputation.
- Changing the dictionary (adding a speed) is a change of $\phi$, no recomputation.

**The one approximation.** The Huber weights $\omega_{t,h}$ depend on residuals, which depend on the
fit. Exact IRLS would need a pass over the data per iteration. We compute the Huber weights from a
preliminary fit on the same day (the ridge solution without robust weights), store the statistics
with those weights, and reuse them for every fold. This is "one-step Huber"; it removes the influence
of the outliers that matter and costs two passes per day instead of two per fold.

## 5. What comes out and how to read it

From $\hat a$ we form $B = A\Phi^\top$ and, per feature:

- **Plateau** $b_j = \sum_k a_{jk}$: the permanent response. For the gap, a plateau near 1 means the mid eventually absorbs the whole BTC-implied move; Angelini & De Angelis measure 0.64 across prediction markets; our S1 says most of it within 1 s.
- **Half-time** $h_{50,j}$: the horizon where $\beta_j$ reaches half its plateau, read off the curve numerically. For the gap, expect around 0.4 s.
- **Shape**: monotone (permanent) or hump (transient), with the overshoot size if any.
- **Error bars**: the naive formula is wrong because consecutive rows share almost all their future (the 60 s targets of two events 50 ms apart are nearly identical, so the effective sample is far smaller than the row count). We report the day-to-day spread of the 13 fold estimates and HAC errors.

How a desk reads the first result: if the gap curve has plateau ≈ 0.8–1.0, $h_{50}$ ≈ 0.4 s, and the
eight free-fit points sit on the dictionary curve within their error bars, the machine works and the
dictionary is rich enough. If the free points sit systematically off the curve, the dictionary is wrong
(add or move a speed), not the data.

## 6. Where this machine can fail

- Dictionary too coarse: free fit disagrees. Cure: another speed, checked by the same diagnostic.
- Collinearity producing offsetting coefficients: ridge; watch the size of $a$ and $\lambda$ across folds.
- $\sigma_h$ misestimated or regime-dependent: D13, and later per-regime scaling.
- Overlapping targets inflate confidence: fold spread and HAC, never naive standard errors.
- Huber hides what jumps do: jump-day and conditional-on-move metrics in the judge.
- Look-ahead in $z_t$ or $y_{t,h}$: leakage tests (shuffled targets, shifted features) before any number is believed.

## 7. Build map

`src/polymm/fv/basis.py` (speeds, $\phi$, $\Phi$), `stats.py` (per-day, per-horizon $S$, $s$ with
weights), `fit.py` (ridge solve, one-step Huber, $\lambda$ rule, free fit), `curves.py` ($B$, plateau,
half-time, fold spread), tests with synthetic data where the true curve is known and must be recovered.
