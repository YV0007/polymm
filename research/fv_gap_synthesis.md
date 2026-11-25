# The Binance → Polymarket gap: from the measured structure to the feature we will test

*Synthesis of the fair-value research phase, written 2026-11-21, revised 2026-11-22 after the modelling discussion.
Sources: `research/s1_discovery.md` (§8 seven-day run), `research/s1_audit.md`, `research/fv_gap_feature.md` §5,
`research/fv_gap_split.md`, `research/fv_gap_logic_check.md`, `learning/notes/ridge_gradient_descent_eigen.md`,
`docs/DECISIONS.md` D-048, D-049, D-060. Nothing here is new measurement; it is the picture the measurements add up
to, what the fitting machine can learn from it, and the one feature design that follows. The sections run in the order
the reasoning runs: goal → mechanism → how we know → what went wrong the first time → what the model needs → the
design → the test.*

---

## 0. The goal: predict where the book converges, not what it does next

The fair value is the price we quote around. The P&L decomposition says where it matters:

$$
\mathrm{PnL} = \underbrace{\sum_i s_i(m_i - P_i)}_{①\ \mathrm{spread}} + \underbrace{\sum_i s_i(m_i^{\tau} - m_i)}_{②\ \mathrm{adverse\ selection}} + \ldots
$$

Term ② is the fair value a moment after our fill minus the fair value we quoted on. A resting quote is a free option:
when BTC jumps and the quote has not moved, it is filled at the old level and term ② pays the difference. So the
quantity we need is **the level the book will settle at once the information already in BTC has been absorbed**,
read at the horizon at which we can act. Not the next tick: the next tick is bounce and queue noise, and nobody picks
us off with bounce.

The harness target, in log-odds $x = \ln\frac{p}{1-p}$ of the mid:

$$
y_t(h) = x_{t+h} - x_t,\qquad h \in \{0.1, 0.25, 0.5, 1, 2, 5, 30, 60\}\ \mathrm{s}
$$

Notation: a numeric time offset in a subscript is in seconds, so $x_{t-2}$ is the log-odds 2 s before $t$ and $B_{t-0.5}$ the BTC price 0.5 s before.

Two horizons carry the decision (D14): 0.25 s, roughly our cancel latency, and 1 s, by which the book has done most
of its move. The plateau (60 s) is the settling level itself. Log-odds because $dx = dp/(p(1-p))$ makes a 1 ¢ move
at $p = 0.5$ and at $p = 0.04$ comparable, and makes the BTC-implied move and the book's move live in the same units.

---

## 1. The mechanism

**The instrument.** A BTC 15-minute market is a digital option paying 1 if the Chainlink 60 s TWAP at expiry is above
the strike $K$. With BTC log price $\ln B$, volatility $\sigma$ and TWAP-adjusted time to expiry $\tau_e$:

$$
p = \Phi(d),\quad d = \frac{\ln B - \ln K}{\sigma\sqrt{\tau_e}},\qquad
s_t = \frac{\partial x}{\partial \ln B} = \frac{\phi(d)}{\sigma\sqrt{\tau_e}\;p(1-p)}
$$

$s_t$ converts a BTC log return into the log-odds move it should produce. It varies about 100× inside a window
(21 ¢/bp at the money 30 s before expiry, D-049), so it sits inside every feature; no fixed cents-per-bp is structural.

**Where price is discovered.** Information share, 7 days: Binance perp 0.39, OKX 0.39, Bybit 0.48, spot 0.19,
Coinbase 0.13, Hyperliquid 0. The Polymarket book has no share of its own and reacts with the same half-time whichever
venue jumps first. The Binance perp stays the input: largest, cleanest feed, reaction time to it as short as to any.

**How the book absorbs a move.** After a perp move of $J$ bp in one 100 ms bin, the book's mid moves toward
$\pi\, s_t J$ along a response curve $F(h)$, $F(0) = 0$, $F(\infty) = 1$:

| quantity | value (7 days, 147 h, 71 163 events) |
|---|---|
| half-time t50 | 400 ms, every day |
| t80 | 700–1100 ms |
| done at 158 ms (first observable bin) | 15–21 % |
| done at 0.5 s / 1 s | 67 % / 89 % |
| plateau at 5 s | 1.75 ¢ per bp, SE 0.07, t = 25, no negative hour |
| pass-through π (book move over slope-implied move) | 0.55 at every window from 2 s to 120 s; 0.31 at 0.5 s |
| perp's own continuation after a jump, P(5 s) | 1.26 |
| Europe vs US session | t50 300 ms, 2.06 ¢/bp vs 500 ms, 1.58 ¢/bp |

Four facts about $F$ and $\pi$ that shape the feature:

1. **Linear in the jump.** The ≥ 5 bp row has the same cents per bp as the ≥ 1 bp row (195 events). The response to
   a move of size $u$ is $u$ times the response to a unit move: superposition holds. That makes the response a
   convolution (§4.1), not a threshold rule.
2. **The same across moneyness.** $0.55\,s_t$ fits deep OTM ($p = 0.04$) and ATM alike (raw timelines,
   `research/s1/jump_timeline.png`). The slope is the right normalisation; $\pi$ is one market-wide constant to fit.
3. **Level, not path.** Jumps arrive as bursts of 100 ms increments with partial reversals; the book moves in whole
   ticks to the net level. A convolution handles this by itself: reversing increments cancel.
4. **The perp keeps moving.** $P(5) = 1.26$. The book's long-horizon move prices BTC's continuation as well
   as its own absorption; the settling level is $\pi\, s_t J\, P(\infty)$, with the momentum inside $\pi$ once fitted.

**Clocks and latency.** Hayashi–Yoshida lead of the perp over the book: θ* = 150 ms (60–220), LLR 0.95; the book never
leads (perp 1.0 bp before a book move, 0.36 after; pre-event drift −0.09 ¢/bp; placebo ±0.06–0.25 ¢ with flipping
sign). But on *our receive clock* the book sometimes moves in the same 100 ms bin as our first BTC observation: fast
makers see Binance 100–200 ms before we do. The book's own last move therefore carries information about BTC we have
not received yet. It is a signal column with its own coefficient, not noise to subtract.

---

## 2. How we measured it, and why the measurement holds

**The response curve is a conditional expectation.** Event $i$: the perp mid moves $|\Delta p_i| \ge 1$ bp in one
100 ms bin (venue clock). Book move from just before: $w_i(h) = x(t_i + h) - x(t_i - \delta)$, cents of the mid.

$$
R(h) = \frac{\frac1n\sum_i \operatorname{sgn}(\Delta p_i)\, w_i(h)}{\frac1n\sum_i |\Delta p_i|}
$$

Sign-aligning stacks up- and down-jumps so they add. Dividing by the mean absolute jump turns the average into a
slope in cents per bp, so big-jump days do not count more. It is the regression-through-origin slope of $w$ on
$\Delta p$ and the event-study estimate of the book's step response to a unit BTC shock. Averaging over events removes
everything in the book's path that is unrelated to the jump (bounce, other flow), because that has zero mean given
the jump.

**Significance.** Hours are the independent units (events inside an hour share a regime). The standard error is the
dispersion of hourly $R(5)$ over 147 hours: SE 0.07 on 1.75, $t = 25$, no hour negative. Controls: placebo
events at random times give ±0.06–0.25 ¢ with a sign that flips between days; the pre-event window gives −0.09 ¢/bp,
so the book does not move before the jump; the reverse test (condition on a book move, look at the perp) puts the
perp's move before the book's. Direction is perp → book, one way.

**Lead-lag without the grid.** Hayashi–Yoshida correlation of asynchronous increments, maximised over the shift:
150 ms on the perp side, 60–220 band, log-likelihood ratio 0.95 for "perp leads" over "book leads". Confirms the
direction with a method that does not depend on 100 ms binning.

**Staleness in these units.** An unmoved quote is stale by $R(h)$ against the current mid (1.20 ¢/bp at 0.5 s) and
by $R(\infty) = 1.75$ against the settling level. The *mid itself* is stale by $R(\infty) - R(h)$: 0.55 ¢/bp at 0.5 s.
That difference is the quantity a fair-value model exists to predict.

---

## 3. The first feature: what we predicted, what we got, and the arithmetic of the gap

**Definition (D-060).** $g_t = s_t(\ln B_t - \ln B_{t-2}) - (x_t - x_{t-2})$: BTC's move over the
last 2 s in log-odds minus the book's own move. Idea: the part of the implied move the book has not yet made.

**Predicted before the run (fv_gap_feature §1):** plateau near the pass-through, $\beta(1)/\beta(\infty)$ near the
response curve's 0.89, better than zero on ≥ 10 of 13 days.
**Got:** beats zero 11 of 11 folds ($t \approx 6$–7); loses to the Kalman benchmark 11 of 11 (−0.028 ¢ at 0.25 s);
plateau 0.106, 17 % of it by 0.25 s, 56 % by 1 s; capture slope on jump rows 12.6 (forecast 12× too small).

**Why, with the arithmetic.** If the book responds to each slope-scaled increment of age $a$ by
$\pi[F(a+h) - F(a)]$ over the next $h$, a feature that sums increments over a window $W$ gets the *age average*:

$$
\bar\beta_W(h) = \frac{\pi}{W}\int_0^W \big[F(a+h) - F(a)\big]\,da
$$

With $\pi = 0.55$ and an exponential $F$ with half-time 0.4 s (24 % at 158 ms, 50 % at 400 ms, 79 % at 900 ms, close
to the measured 15–21 / 50 / 80):

| window W | predicted plateau | measured plateau (BTC part) |
|---|---|---|
| 0.2 s | 0.47 | 0.71 |
| 0.5 s | 0.37 | 0.44 |
| 1 s | 0.26 | 0.28 |
| 2 s | 0.15 | 0.165 |
| 5 s | 0.06 | 0.07 |

Three lessons:

1. **Age mixing explains the small plateau.** A 2 s window is five half-times long; most of its content is already
   absorbed, so the coefficient on the whole is a quarter of a fresh move's. The feature was diluted, not weak.
2. **Age mixing does not explain the slow shape.** The same calculation gives $\bar\beta_W(1)/\bar\beta_W(\infty) = 1 - e^{-\lambda_F} = 0.82$ for every window; we measured 0.56. The slow tail comes from elsewhere: the perp's own
   continuation (1.26 by 5 s), which the book also prices, and the own-move term (−0.03 at 5 s, 0 at 60 s in the split
   run: own moves do not revert, so subtracting them one-for-one adds variance and no forecast; it halves β at short
   windows).
3. **The fresh move carries more than the exponential says** (0.71 vs 0.47 at W = 0.2 s). Candidates: the first
   150 ms is less absorbed than an exponential (latency step), and a fresh move predicts further BTC moves (momentum).
   Either way the freshest increment is the most valuable column and must stand alone.

Plus the scale: $s_t$ is 1.8× the book's response. Built in with $\pi = 1$, the fit can only shrink; the
non-transmitted half of the BTC move stays in the feature as noise.

**Why the Kalman wins.** It is the same gap with an exponentially fading memory (κ = 0.16 per step, t50 400 ms), a
fitted pass-through π = 0.6, and a gain 0.05 on the book's own move: it carries the age of each increment implicitly,
does not force $\pi = 1$, and does not subtract the own move one-for-one. Capture slope 0.68–0.80 against 12–16. It is
a one-state version of the right feature, which is why it is the benchmark to beat.

**D13 outcome.** Huber weighting (W3) was worse than plain (W1) and precision (W2) weighting out of sample on 11 of 11
folds. The large residuals sit on the jump rows, which are the rows that carry the signal; a robust loss down-weights
exactly the information. Robustness is for rows that are wrong, not rows that are extreme.

---

## 4. What the model is, and what it can learn

### 4.1 The structure as an equation

Let $u_t = s_t\,\Delta\ln B_t$ be the slope-scaled BTC *increment* in each 100 ms bin (the change over one bin, not
the level and not the jump: every bin has one, most near zero). Linearity and time-invariance (§1, facts 1 and the
same t50 every day) mean the response to many increments is the sum of the responses to each, shifted to its own
start. The expected book move from $t$ to $t+h$ is a convolution of the increments with the *remaining* response:

$$
\mathbb{E}[x_{t+h} - x_t \mid \mathcal F_t] \;=\; \pi \sum_{a \ge 0} \underbrace{\big[F(a+h) - F(a)\big]}_{k_h(a)}\; u_{t-a}
\;+\; \gamma(h)\,\Delta x_t \;+\; (\mathrm{own\ book\ terms})
$$

The kernel $k_h(a)$ is "the part of a move of age $a$ that still arrives between now and $h$". The settling level is
$x_t + \pi\sum_a [1 - F(a)]\,u_{t-a}$: the mid plus the **unabsorbed** (not unobserved) part of every past move.
$\pi \approx 0.55$ (fitted, absorbs $P(\infty)$), $F$ has t50 ≈ 400 ms and is done by ~2 s, $\gamma$ is the
information in the book's own last move that our feed has not yet shown us.

### 4.2 The fitting machine

A weighted ridge regression, one coefficient vector per horizon, closed form:

$$
L(\beta) = \sum_t w_t\,\big(y_t(h) - \beta^\top f_t\big)^2 + \lambda\|\beta\|^2,\qquad
\hat\beta = (F^\top W F + \lambda I)^{-1} F^\top W y
$$

$F$ is the feature matrix (row $t$ is $f_t$), $y$ the targets, $W$ the row weights, $\lambda$ chosen on held-out days.
The two matrices $F^\top WF$ and $F^\top Wy$ are sums over rows, so they are stored per day and any leave-one-day-out
fold is a subtraction and one small solve; that is why the judge runs in seconds. Squared error is the right loss
because its minimiser is the conditional mean, and the conditional mean of the future move is the fair value. The
eight horizons are tied through a basis in $h$: $\beta(h) = \sum_k a_k(1 - e^{-h/\theta_k})$, $\theta_k \in \{0.1, 0.3, 1, 5, 30\}$ s, fitted jointly, which forces $\beta(0) = 0$ and a plateau. Gradient descent on the same loss would
end at the same $\hat\beta$; the closed form is the gradient set to zero and solved. Nothing here needs iteration
because the unknowns enter linearly.

**Row weights $w_t$ are not the regulariser.** They hold the sampling weight (quiet rows thinned with probability $q$
and weighted $1/q$, Horvitz–Thompson, so the fit is unbiased for the full day) and, under W2, the per-day precision
$1/\sigma_h^2$. $\lambda$ is what generalises.

**Training and inference see the same thing.** Every feature at row $t$ is computed from data with receive timestamp
$\le t$. The future enters training only through the target. The engine computes the same $f_t$ live, every 100 ms,
and multiplies by $\hat\beta(h)$; a jump walks through the age columns as it ages and the forecast of the remaining
move falls as the book absorbs it, while $x_t + \hat y_t(60)$ should stay roughly constant. The model is
never shown the response curve; the curve is what its coefficients come out as. E17 guards the invariant: shuffled
targets score exactly zero, a delayed feature scores worse than live, the next second's own move scores absurdly well.

### 4.3 What a constant coefficient can and cannot learn

$\hat\beta_j$ is the average effect of column $j$ per unit, over all rows, holding the other columns fixed. Therefore:

- **Anything that varies by row must be separated into columns.** The response to a BTC increment depends on its
  age; one column that mixes ages gets the age-average coefficient (that is §3, lesson 1). Moneyness and time to expiry
  vary by row; they enter through $s_t$ inside the feature. The own move and the BTC move have different coefficients;
  they must be different columns.
- **Two time axes, two bases.** The harness has a basis in the horizon $h$ (the speed dictionary, which worked). It
  had none in the age $a$. The convolution in 4.1 with a piecewise-constant kernel *is* a linear model whose columns are
  the increments grouped by age cell and whose coefficients are the kernel values: $\beta_k(h) = \pi\,\overline{F(a+h) - F(a)}$ over cell $k$. The fitting machine and the physics have the same form, which is why the fit can measure
  $F$ rather than assume it.
- **Restrictions are hypotheses.** $\pi = 1$, one coefficient for BTC and own move, a 2 s window: each was a
  restriction imposed inside the first feature, and each was false. A restriction the data can reject should be a
  column the fit can zero, not a constant baked into the feature.

### 4.4 Collinearity, the ridge, and readable coefficients

$F^\top WF$ has seven eigen-directions; the eigenvalue of each is the curvature of the loss bowl along it, i.e. how
much independent information the features carry in that direction. Two columns with correlation $\rho$ give
curvatures $1 + \rho$ (both up together) and $1 - \rho$ (one up, one down). At $\rho = 0.99$ the second is 0.01: a
flat valley along which one day's noise moves the minimum far, and along which $\lambda$, not the data, sets the
answer. Adding $\lambda I$ adds $\lambda$ to every eigenvalue; the valley gets a floor. Consequence for design: columns
that overlap in time (decaying states with neighbouring half-lives) share one strong direction and several near-flat
ones, so their individual coefficients are set by the penalty and are not readable, only their sum is. Columns that
are disjoint in time (age bands) are close to orthogonal, their curvatures are all of similar size, and each
coefficient is pinned by data. Both forecast about the same; only one measures the curve.

**What the loss can and cannot tell us.** RMSE over all 100 ms rows is mostly tick noise on quiet rows (MAE shown for
that reason); the gain from any BTC feature shows only on jump rows (0.05–0.15 ¢ over zero when averaged over all
rows). The capture slope on jump rows (realised move regressed on the forecast after a ≥ 1 bp second) is the direct
structural check: 1.0 means the feature's scale is right, 12 means diluted, 0.7 means over-stated. Read it before the
RMSE.

---

## 5. From the structure to the feature

### 5.1 What the feature must represent

For each horizon, the unabsorbed BTC move in log-odds units, resolved by age so the fit can weight fresh and old
increments differently, with the book's own recent move as its own column. The coefficients then *are* the response
curve, and the fit tests the hypothesis of §4.1 instead of only lowering RMSE.

### 5.2 Requirements, each traced to a finding

| requirement | from | consequence for the design |
|---|---|---|
| units: log-odds, slope inside | §0, §1 instrument | every BTC column is $s_t \times$ a log return |
| age resolved | §3 lesson 1, §4.3 | columns indexed by age cell, no single window |
| cells follow the half-times | §1 table | finer near 0, coarse past 1 s; nothing past 5 s |
| freshest cell alone | §3 lesson 3, latency | a 0–0.2 s cell |
| pass-through fitted, not 1 | §1 fact 2, §3 | no $\pi$ inside the feature |
| own move separate, free sign | §1 latency, §3 lesson 2 | own-move columns, not subtracted |
| reversals cancel | §1 fact 3 | increments summed inside a cell, not absolute moves |
| coefficients readable | §4.4 | cells disjoint in time, near-orthogonal |
| engine can compute it | §4.2 training = inference | a handful of lookbacks of two series |
| no robust down-weighting of jumps | §3 D13 | W1 or W2 weights, not W3 |

### 5.3 Three bases, one convolution, and the choice

| design | columns | kernel family | learns F? | collinear? | engine |
|---|---|---|---|---|---|
| A. age bands | $m_k = s_t(\ln B_{t-a_k} - \ln B_{t-a_{k+1}})$, edges 0, 0.2, 0.5, 1, 2, 5 s | piecewise constant | yes, non-parametric | no, disjoint in time | 5 lookbacks |
| B. decaying states | $e_\theta = \sum_j \lambda_\theta^j u_{t-j}$, $\theta \in \{0.2, 0.5, 1, 2\}$ s | sums of exponentials | only through a chosen basis | yes, heavily | O(1) recursion |
| C. one filtered state | the Kalman $\hat g_t$, fitted κ, π, gain | one exponential | no, assumed | one column | O(1) recursion |

A, B and C are the same equation with a different basis for $k_h(a)$. The decision follows from §4.3 and §4.4: the
research fit has to **measure** $F$, which requires columns whose coefficients are each pinned by data, which
requires disjoint age cells. That is A. B is what the engine will run once $F$ is known, collapsed to the fewest
exponentials that reproduce A's coefficients; C stays the benchmark, because it is the one-state version of the same
idea and beating it is the economic bar.

**Decision for the next test: design A, age bands plus two own-move columns, through the existing judge.**

---

## 6. The feature we implement

**Inputs per 100 ms row** (receive clock, same as today): $\ln B_t$ (Binance perp mid), $x_t$ (book mid, log-odds),
$s_t$ (slope, as computed now), window id, the existing validity masks.

**BTC age bands**, edges $a_0 \ldots a_5 = 0, 0.2, 0.5, 1, 2, 5$ s (steps 0, 2, 5, 10, 20, 50):

$$
m_{k,t} = s_t\,\big(\ln B_{t-a_k} - \ln B_{t-a_{k+1}}\big),\qquad k = 0, \ldots, 4
$$

Note the single $s_t$ at the row (not at the increment's time): the slope now is what converts any pending BTC move
into a book move now. The five cells partition the last 5 s exactly, so $\sum_k m_{k,t} = s_t(\ln B_t - \ln B_{t-5s})$.

**Own-move bands**: $u_{0,t} = x_t - x_{t-0.5}$, $u_{1,t} = x_{t-0.5} - x_{t-2}$.

**Validity**: a band is NaN if either endpoint lies in a different 15-minute window or fails the book/spot/slope
masks (same rule as the 2 s gap today). Rows need all seven columns finite to enter the fit.

**Fit**: the existing core unchanged: standardised ridge, speed basis in $h$, LODO $\lambda$, W1 and W2 weights (W3
reported, not scored), A4 sampling weight. Seven columns in place of one; the sufficient statistics grow from
$K \times K$ to $7K \times 7K$ with $K = 5$ speeds, still a small solve.

**Benchmarks**: zero, the Kalman (unchanged, same $(\kappa, K, \pi)$ grid), and the old 2 s gap as a reference row.

**Outputs to read, in this order**: (1) capture slope on jump rows at 1 s and 5 s; (2) the five band curves
$\beta_k(h)$ with fold sd, against the yardstick in §7; (3) the two own-move curves; (4) D14 tiers against zero and
Kalman at 0.25 s and 1 s; (5) RMS and MAE in cents; (6) E17.

**Engine form, after the test**: the band coefficients give a step-kernel estimate of $\pi[F(a+h) - F(a)]$; fit the
fewest exponentials that reproduce it and run those as EWMA states of $u_t$. Not part of this test.

---

## 7. Predictions, written before the run

From the exponential model (π = 0.55, t50 = 0.4 s), the yardstick; the data decides:

| band | plateau | β at 0.25 s | β at 1 s |
|---|---|---|---|
| 0–0.2 s | 0.47 | 0.16 | 0.38 |
| 0.2–0.5 s | 0.30 | 0.11 | 0.25 |
| 0.5–1 s | 0.15 | 0.05 | 0.13 |
| 1–2 s | 0.05 | 0.02 | 0.04 |
| 2–5 s | 0.00 | 0.00 | 0.00 |

Expected departures and what each would mean:

- 0–0.2 s plateau above 0.47 (the W = 0.2 s window gave 0.71): momentum or a higher fresh π.
- short-horizon β of the older bands below the table: the first 250 ms absorb less than an exponential (latency step).
- 2–5 s band above zero: a slow component the exponential misses.
- own-move columns: small positive at 0.1–0.25 s (latency information), near zero at the plateau; if zero
  throughout, they are dropped.
- bands monotone in age at every horizon; if not, the cell edges or the masks are wrong, not the physics.

Acceptance (D14 unchanged): clearly better than zero at 0.25 s and 1 s; the economic bar is beating the Kalman at both
quote horizons; the structural bar is a capture slope on jump rows within 0.8–1.2 and a fresh-band plateau in the
0.45–0.8 range. A model that beats the Kalman with an unreadable curve has not passed; a readable curve that loses to
the Kalman says the kernel is right and something else (the own-book terms, the weights) is missing.

---

## 8. Points to keep in view

- **Units.** Log-odds everywhere; $s_t$ inside every BTC column; cents only for reporting.
- **Clocks.** Venue clock for the response curve (how the market behaves), receive clock for the harness (what we can
  know when). The 150 ms lead is venue time; the book partly leading our BTC feed is receive time. Both are real.
- **Pass-through is a parameter.** Under-reaction or an over-stated $\sigma\sqrt{\tau_e}$ is an open
  question (volatility modelling is Yehor's later work); either way it is fitted, never fixed.
- **BTC momentum.** The long-horizon coefficients contain the perp's continuation. For quoting we want the total, so
  it stays in; to isolate the book's own absorption, condition on the perp's realised path later.
- **Session.** Europe 300 ms, US 500 ms. Second order; a per-session fit later.
- **Jump rows carry the signal.** Judge on all rows, read the capture slope on jump rows, never Huber them away.
- **The own move is informative only because we are slow.** With a faster feed $\gamma$ shrinks; the feature should
  not depend on it structurally.
- **Nothing in the book predicts BTC.** Reverse test, pre-event drift and placebo all flat. The edge is one-directional.
- **Readable beats marginally better.** A coefficient set by $\lambda$ along a flat direction is not a measurement.

## 9. Where this leaves us

Measured and audited: the mechanism (§1), the method (§2), the first feature's failure with its arithmetic (§3).
Understood: what the ridge fit is, what a constant coefficient averages over, why disjoint columns are readable and
overlapping ones are not (§4). Decided: age bands with two own-move columns, through the unchanged judge, with the
predictions of §7 on record (§5–7). Not yet done: the run, the reading of the band curves against the response curve,
and the collapse to the engine recursion. Lesson cards: L005 (event study / impulse response) for §2, L006 (ridge from
the loss to the closed form, eigenvalues as curvature) for §4.2–4.4, and a card on features as a kernel basis for §4.1
and §5.
