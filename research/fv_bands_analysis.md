# How to read the age-band run: context, what to look at, the maths, and what the data says

> A teaching note on the fair-value harness result of 2026-11-22 (bands, re-scored under W2 on 2026-11-23, D-062).
> It is written to be read top to bottom once, then used as a checklist for every later feature batch (§10).
> Judge output: `research/fv_bands.md`; reading of the run: `research/fv_bands_reading.md`; this note is the *how*.
> Plots: `fv/bands_data_shape.png`, `fv/bands_weights.png`, `fv/bands_feature_corr.png`, `fv/bands_curves.png`,
> `fv/bands_errors.png`, `fv/bands_folds.png`. Scripts: `fv/data_shape.py`, `fv/analyse_fit.py`, lesson card `learning/L005_reading_a_fit.md`.

Notation: a numeric offset in a subscript is in seconds, $x_{t-2}$ is the log-odds 2 s before $t$. Prices are in log-odds
$x = \ln\frac{p}{1-p}$; to read a log-odds move in cents use $\Delta p \approx p(1-p)\,\Delta x$, at most $\Delta x/4$ at $p = 0.5$.

---

## 1. The question the run answers, and the objects in it

**The question.** The quoting engine needs, at every instant $t$, a forecast of where the YES mid will be $h$ seconds later:

$$
\hat y_t(h) = \mathbb E[\,x_{t+h} - x_t \mid \mathcal F_t\,], \qquad h \in \{0.1, 0.25, 0.5, 1, 2, 5, 30, 60\}\ \mathrm{s}
$$

Everything in the run is about how much of $x_{t+h} - x_t$ a given set of features can see at $t$. The two horizons that matter
for quoting are 0.25 s (our reaction time) and 1 s (the book's catch-up time), the "quote horizons".

**The rows.** One row per 100 ms of the receive clock, every BTC 15-minute market, 15 days (2026-11-07 → 11-21): 864 000 grid
points a day, about 80 % of them usable (book and spot both fresh, inside the window, not the last minute). Pooled fit rows
per horizon: 8.6 M. The first 30 s of a window and the last 60 s are never scored.

**The target.** $y_t(h) = x_{t+h} - x_t$, the mid's own future move, same window, both ends known.

**The features** (design A, `research/fv_gap_synthesis.md` §3). BTC's log return is cut into *age bands* and converted to
log-odds with the digital-option slope $s_t$ at the row:

$$
m_{k,t} = s_t\,(\ln B_{t-a_k} - \ln B_{t-a_{k+1}}), \qquad (a_0,\dots,a_5) = (0, 0.2, 0.5, 1, 2, 5)\ \mathrm{s}
$$

so $m_0$ is "what BTC did in the last 200 ms, in log-odds of this market", $m_4$ "what it did 2 to 5 s ago". The five sum to
the 5 s move (partition identity). Two bands of the mid's own move, $u_0 = x_t - x_{t-0.5}$ and $u_1 = x_{t-0.5} - x_{t-2}$,
let the fit see the book's own recent motion. Seven features, $J = 7$.

**The model.** Linear in the features, with one impulse-response curve per feature:

$$
\hat y_t(h) = \sum_{j=1}^{7} \beta_j(h)\, z_{j,t}, \qquad \beta_j(h) = \sum_{k=1}^{5} a_{jk}\,\phi_k(h), \quad \phi_k(h) = 1 - e^{-h/\theta_k}
$$

with $\theta_k \in \{0.1, 0.3, 1, 5, 30\}$ s. The 35 numbers $a_{jk}$ are fitted by ridge on per-day sufficient statistics,
walk-forward: fold $i$ trains on days $1 \dots i$, tests on day $i+1$; 13 folds. Weighting W2: each horizon's squared error is
divided by $\sigma_h^2$, the target's own variance at that horizon, so the loud 60 s rows cannot steer the 0.25 s weights.

**The benchmarks.** (a) *zero*: the mid stays where it is, $\hat y = 0$. (b) *theo*: the BTC move passes through fully with
the S1 half-time, nothing fitted. (c) *Kalman*: a two-state lagged-adjustment model with three parameters chosen per fold.
A feature is accepted (D14) when it beats the benchmarks on the out-of-sample cent error at both quote horizons by the sign test
and a HAC t-statistic; §6 has the rule.

**What "pass-through" means.** Because $m_k$ is already in log-odds of this market, $\beta_j(h)$ is dimensionless: 0.46 on $m_0$
at 1 s says 46 % of what BTC implied in the last 200 ms is in the mid one second later. The S1 study measured this same object
for the whole move (`research/s1_discovery.md` §4, `fv_gap_synthesis.md` §1): pass-through $\pi = 0.55$ (the book's move over the
slope-implied move) at every window from 2 s to 120 s, 0.31 at 0.5 s; of the book's eventual response to a ≥ 1 bp perp move,
10 % is done at our receive (134 ms), 43 % at 300 ms, 65 % at 500 ms, 85 % at 1 s; $t_{50}$ = 400 ms, $t_{80}$ = 900 ms;
the perp itself continues after a jump, $P(5\ \mathrm{s}) = 1.26$.

---

## 2. Look at the data before the model

A fit is only as readable as the data under it. Three things to know about this data, from `fv/data_shape.py` (three days,
11-10 calm, 11-17 mid, 11-21 jump day; 2.1 M rows).

![data shape](fv/bands_data_shape.png)

### 2.1 The target is a spike at zero with fat tails

| h | share of rows with $y = 0$ | kurtosis | $q_{99.9}(\lvert y \rvert)/\sigma_h$ |
|---|---|---|---|
| 0.1 s | 91 % | 339 | 13 |
| 0.25 s | 85 % | 179 | 11 |
| 1 s | 62 % | 51 | 9 |
| 5 s | 25 % | 35 | 7 |
| 60 s | 4 % | 9 | 6 |

A normal distribution has kurtosis 3 and its 99.9 % quantile at 3.3 standard deviations. At 0.25 s the mid is unchanged on
85 % of rows (the tick floor: a 1 ¢ tick, nothing to move to) and the rest is a few large jumps. The consequences for reading
any number in the run:

- **RMS error is a jump-row statistic.** The mean squared error is $\frac1n\sum y^2$; with kurtosis 179, the top 0.1 % of rows
  carry a large share of it. A model that does nothing on quiet rows and gets jumps right wins RMS; a model that is a bit
  better on every quiet row and misses jumps does not. That is why the judge scores `all` and `jump` blocks separately.
- **MAE is a tick-floor statistic** (L004): on 85 % of rows the best forecast is exactly zero, so any forecast that is not
  zero loses MAE on those rows even if it is right on average. The run's MAE is worse than zero's at 0.25 s (0.170 vs 0.158 ¢)
  for this reason, and that is not a defect of the forecast.
- **Standard errors must respect the tails and the overlap.** Rows 100 ms apart share most of their 1 s target; the error
  bars in the run are batch-means over 120 s blocks (§6), never $\sigma/\sqrt n$ over rows.

### 2.2 The mid's variance grows like a random walk

The right panel: $\sigma_h$ against $h$ on log axes, with the line $\sigma_1\sqrt h$. If the mid were a random walk,
$\mathrm{Var}(x_{t+h} - x_t) = \sigma^2 h$ and the points sit on the line. They do, from 0.5 s to 60 s, with
$\sigma_h/\sqrt h$ between 0.092 and 0.106 log-odds per $\sqrt{\mathrm s}$; the one dip is at 0.25 s (0.092), where the tick
floor stops the mid from moving at all for a quarter second. The reading:

- no mean reversion and no momentum in the mid itself at these horizons (a reverting mid would bend the curve below the line
  at long $h$, a trending one above): the mid's own past is not a feature, which the small $u_0, u_1$ weights confirm (§4);
- the dip at 0.25 s is discreteness (0.1 s sits on the line, probably because brief flickers of one side of the touch add variance at
  the shortest horizon), so a forecast that crosses half a tick at 0.25 s is a strong
  statement (E15 tick-crossing precision is the metric for it);
- the scale: $\sigma_h$ is the RMS of the mid's move over $h$, i.e. the error of the zero forecast; $\sigma_1 = 0.088$ log-odds on the
  15-day fit rows, about 2.2 ¢ at $p = 0.5$. It is set by the jumps (62 % of 1 s moves are zero), so it is not the typical move.
  §4 measures every coefficient against $\sigma_h$ at its own horizon.

### 2.3 The features are sparse and the response is concave in size

$m_0$ is exactly zero on 88 % of rows (BTC did not tick in those 200 ms) and has kurtosis 340: the fresh-band forecast is
zero most of the time and acts on a tenth of the rows. $m_4$ (2 to 5 s) is zero on 41 %, $u_0$ on 75 %.

The middle panel is the single most informative picture in the run: the **conditional mean of the target in bins of $m_0$**,
with standard errors, at three horizons. The slope of this curve is what the linear fit estimates. Two things to see:

1. It passes through zero and is odd-symmetric: no bias, and up-moves and down-moves are passed through alike.
2. It is **concave**: the ratio $\mathbb E[y \mid m_0]/m_0$ falls with the size of the move.

| bin, $\bar m_0$ (log-odds) | ratio at 0.25 s | ratio at 1 s | ratio at 5 s |
|---|---|---|---|
| ±0.05 (≈ 1 bp) | 0.38 / 0.41 | 0.83 / 0.87 | 1.10 / 1.10 |
| ±0.11 | 0.28 / 0.29 | 0.58 / 0.61 | 0.74 / 0.77 |
| ±0.23 | 0.22 / 0.23 | 0.49 / 0.49 | 0.59 / 0.61 |
| ±0.48 | 0.18 / 0.18 | 0.42 / 0.41 | 0.54 / 0.47 |
| ±1.15 (≈ 25 bp) | 0.12 / 0.13 | 0.38 / 0.37 | 0.51 / 0.43 |

(two numbers per cell: the negative and the positive bin.) The bins nearest zero have ratios above 1 at 5 s because a 1 bp
BTC tick is followed by more BTC moves in the same direction over the next seconds (S1's continuation $P(5\ \mathrm{s}) = 1.26$);
ignore them for the shape and read the four larger bins.

![zoom on the concave part: left, the conditional mean against the straight line the fit assumes, |m0| ≤ 0.6; right, the ratio E[y | m0] / m0 by move size, dashed = fitted β](fv/bands_concavity_zoom.png)

(`research/fv/data_shape.py` writes the binned csv; the zoom is drawn from it.)

Why this matters and what it means, in order:

- **A linear fit's $\beta$ is the variance-weighted average of these slopes.** With one feature,

  $$
  \beta = \frac{\mathrm{Cov}(y, z)}{\mathrm{Var}(z)} = \sum_b w_b \, \mathrm{slope}_b,
  \qquad w_b \propto \sum_{t \in b} z_t^2 .
  $$

  The weight sits in the large bins, so the fitted $\beta_{m_0}(0.25) = 0.23$ is the slope of the ±0.2 to ±0.5 bins:
  the model **under-reacts to small moves (true 0.3 to 0.4) and over-reacts slightly to the largest (true 0.12)**.
- **The concavity shrinks with $h$**: 0.38 → 0.12 across sizes at 0.25 s, 0.83 → 0.37 at 1 s, 0.74 → 0.45 at 5 s. S1 saw
  the same thing in raw cents (1.45, 0.98, 0.37 ¢ per bp for ≥ 1, ≥ 2, ≥ 5 bp moves at 5 s) and put it down to regime: large
  moves come in high-volatility hours where the token's delta is smaller, and some partly reverse. The bands are in log-odds
  with the row's own slope, so the delta explanation is removed, and the concavity remains, strongest at 0.25 s and fading by
  5 s. That shape says **big moves are absorbed more slowly, not less**: the book clears a 25 bp move level by level and is
  still catching up at 1 s, while a 2 bp move is one tick and done. A finite speed of the book, in ticks per second,
  produces this picture; partial reversal of large perp moves would add a level effect on top, which is what is left at 5 s.
- **It is a hypothesis for the next batch, not a fix to make now**: a size-dependent speed is still linear in parameters if
  written as a second feature $m_0 \cdot \min(\lvert m_0 \rvert, c)$ or as a two-piece spline in $m_0$; the judge can
  size it. The 30-day rule applies: write the prediction before running.

### 2.4 How the features relate to each other

![correlation](fv/bands_feature_corr.png)

All pairs are below 0.2 except three: $u_1$ with $m_3$ at 0.58, $u_0$ with $m_1$ at 0.40, $u_0$ with $m_2$ at 0.31. These are
not redundancy, they are the market: the mid's move 0.5 to 2 s ago correlates with BTC's move 1 to 2 s ago because the book
follows BTC with about a second of lag (S0 lead-lag: the perp leads by 170 ms at the median; S1: 85 % of the book's response
to a perp move is done within a second, $t_{50}$ = 400 ms).
Low correlation is why ridge found nothing to do: λ = 0 on 11 of 13 folds (L003: the penalty only acts along near-duplicate
directions, and there are none).

---

## 3. What the fit learned: the curves

![curves](fv/bands_curves.png)

Each panel is one feature's $\beta_j(h)$ over the eight horizons: the mean over the 13 folds, the band one fold standard
deviation. Read a curve in three numbers: its **plateau** (where it settles), its **half-time** $t_{50}$ (the $h$ at which it
reaches half the plateau), and its **sign**.

| feature | $\beta$ at 0.25 s | at 1 s | plateau | $t_{50}$ | reading |
|---|---|---|---|---|---|
| $m_0$, 0–0.2 s | 0.23 | 0.46 | 0.64 | 0.45 s | the carrier: fresh BTC passes through, two thirds of it within a few seconds |
| $m_1$, 0.2–0.5 s | 0.08 | 0.17 | 0.27 | 0.7 s | the same kernel, already partly absorbed before $t$ |
| $m_2$, 0.5–1 s | 0.02 | 0.07 | 0.12 | 1.4 s | mostly absorbed |
| $m_3$, 1–2 s | 0.01 | 0.03 | 0.05 | 2 s | nearly done |
| $m_4$, 2–5 s | 0.00 | 0.00 | 0.03 | long | nothing left at the quote horizons; a small bump at 30–60 s |
| $u_0$, own 0–0.5 s | 0.02 | 0.01 | 0.06 | long | a small positive at 0.1–0.25 s: feed latency (the book is already moving) |
| $u_1$, own 0.5–2 s | −0.01 | −0.02 | ≈ 0 | — | tick bounce: a mid that moved comes back a little |

**Why the bands fall off the way they do.** The response to a BTC increment of age $a$ at horizon $h$ is the kernel
$k_h(a) = \pi\,[F(a + h) - F(a)]$, where $F$ is the book's cumulative response and $\pi$ the pass-through. A band's
coefficient is the kernel averaged over the ages in the band. If $F$ were one exponential with the S1 half-time, the plateaus
would fall as $0.65, 0.36, 0.13, 0.01$ relative to $m_0$; they fall as $0.44, 0.19, 0.08, 0.05$. Faster early, slower late:
**two rates**, a fast one that absorbs most of a move in the first half second and a slow one that finishes it over seconds.
The engine form will be a two-exponential kernel, which keeps the convolution structure (one curve, applied to every increment,
summed).

**Why the fresh-band plateau is 0.64 and not 1.** The plateau is pass-through times BTC's own continuation: S1 measured
$\pi = 0.55$ and a perp continuation $P(5\ \mathrm{s}) = 1.26$ (a jump is followed by 26 % more of the same within 5 s), so
the mid settles at $0.55 \times 1.26 = 0.69$ of the first 200 ms. The synthesis note's §7 yardstick, built from $\pi = 0.55$
and $t_{50}$ = 0.4 s without continuation, was 0.47; the run gave 0.64 (0.73 on the latest fold), between the two and within
the fold band of 0.69.

**The old gap feature, for contrast.** The 2 s gap

$$
g = s_t(\ln B_t - \ln B_{t-2}) - (x_t - x_{t-2})
$$

mixes the four ages 0–2 s into one number and subtracts the own move. Its curve had $\beta_g(0.25) = 0.03$, $\beta_g(1) = 0.075$, plateau 0.11,
and $R^2$ 2.4 % at 0.25 s. The bands let the fit put 0.23 on the fresh 200 ms and 0.01 on the stale 1–2 s instead of 0.03 on
their average: that is the whole gain, a factor four in $R^2$ at the quote horizons.

---

## 4. Read the fit in target units, not coefficient units (lesson card L005)

![weights](fv/bands_weights.png)

Raw coefficients mislead when features have different scales. Three normalised readings, all from the sufficient statistics
$S_h = \sum \omega z z^\top$, $s_h = \sum \omega z y$, $yy_h = \sum \omega y^2$, $n_h$:

**Weight in effect** $\beta_j\,\mathrm{sd}(z_j)/\sigma_h$: one typical unit of the feature in units of one typical target
move. Left panel. At 0.25 s: $m_0$ 0.28, $m_1$ 0.12, everything else under 0.04. The 2–5 s band has a unit five times larger
than the fresh band (sd 0.20 against 0.04 log-odds), so its "small" coefficient is smaller still in effect.

**Variance share** $\beta_j (S b)_j / (b^\top S b)$, the part of the forecast's variance owed to feature $j$, summing to one.
Middle panel: $m_0$ owns 74 % at 0.25 s and 72 % at 1 s, $m_1$ 20 %, the other five together 6 %. **The forecast is a
fast-BTC forecast and nothing else yet.**

**Explained variance** $R^2_h = 1 - (yy - 2b^\top s + b^\top S b)/yy$, right panel:

| h | 0.1 s | 0.25 s | 0.5 s | 1 s | 2 s | 5 s | 30 s | 60 s |
|---|---|---|---|---|---|---|---|---|
| $R^2$ | 7.4 % | 10.7 % | 11.1 % | 8.2 % | 5.1 % | 2.1 % | 0.5 % | 0.2 % |

Two curves that look contradictory and are not: the fresh plateau keeps rising to 0.73 at 60 s while $R^2$ dies by 5 s. The
feature's *information* is fully realised within a second or two (the plateau), but at 60 s the mid has moved for a hundred
other reasons and the 200 ms of BTC we know is a drop in that variance. How a desk reads it: **at 1 s, 92 % of the move is
unexplained, and that is where the next features must come from.** The mistake is to read 0.73 as "we predict 73 % of the move".

---

## 5. Is it stable: folds, drift, λ

![folds](fv/bands_folds.png)

Three checks, each with a reason:

- **The fold band on the curves** (§3 plot): narrow for $m_0$ and $m_1$. Thirteen different training sets give the same shape,
  so the shape is a property of the market, not of a week.
- **Drift with the training set, and why it is not a regime.** The fresh plateau of the fold fits rises monotonically
  from 0.48 (fold 2, 2 training days) to 0.73 (fold 14, 14 days). Monotone is not evidence against noise here: each fold
  trains on all days before it, so the fold plateau is a running average, and a running average climbs monotonically
  whenever its first members are low. Fitting each day alone shows that is the case: 11-07 (half a day, 2 671 jump rows)
  gives 0.42 and 11-08 gives 0.58, then from 11-09 the single-day plateau scatters between 0.62 and 0.93 with no trend
  (mean 0.75, sd 0.08). The quote-horizon coefficient barely moves day to day, β(0.25 s) 0.21 to 0.26 (sd 0.017), and
  $t_{50}$ stays at 0.38 to 0.49 s. So the drift is two thin early days being diluted, not a regime variable changing.
  What remains open is the day-to-day scatter of the plateau (0.08), which a session or realised-volatility column might
  explain; a hypothesis for a later batch, not a fix now.

  ![single-day plateau vs the expanding-window fold plateau, and the quote-horizon coefficients day by day](fv/bands_fold_drift.png)

- **λ.** Zero on 11 of 13 folds, tiny on the first two: the design is well conditioned (§2.4) and the fit is plain least squares
  in effect. If a later batch pushes λ up, it is telling you that two of the new columns say the same thing.

---

## 6. Did it beat the benchmarks, and how sure are we

### 6.1 The metric

The judge scores the **cent error**

$$
\lvert\,\mathrm{logit}^{-1}(x_t + \hat y_t(h)) - p_{t+h}\,\rvert \times 100 ,
$$

the distance in cents between the forecast mid and the realised mid: the quantity a quote is wrong by. RMS over the block's rows, per test
day, then the mean over the 13 days (each day one observation, so the fold spread is the honest error bar).

RMS cent error, mean of 13 test days:

| rows | h | zero | theo | Kalman | **W2 (model)** | W3 side |
|---|---|---|---|---|---|---|
| all | 0.25 s | 0.556 | 0.812 | 0.523 | **0.519** | 0.520 |
| all | 1 s | 1.497 | 1.986 | 1.431 | **1.422** | 1.423 |
| jump | 0.25 s | 0.972 | 1.269 | 0.858 | **0.854** | 0.859 |
| jump | 1 s | 2.116 | 2.641 | 1.814 | **1.787** | 1.792 |

Read the row, not the column: against the mid the bands remove 7 % / 5 % of RMS on all rows and 12 % / 16 % on jump rows;
against the Kalman they remove 0.8 % / 0.6 % and 0.5 % / 1.5 %. Theo (pass-through 1, nothing fitted) is *worse* than the
mid: assuming full pass-through at the S1 speed over-predicts (the plateau is 0.64, not 1; S1's own $\pi$ was 0.55).

### 6.2 The evidence rule, piece by piece

For candidate against benchmark, at each quote horizon and block, the per-day paired gain $g_d = \mathrm{MSE}_{bench,d} -
\mathrm{MSE}_{cand,d}$ over the 13 days gives:

- **the sign test**: how many of 13 days the candidate wins. Under "no difference" wins are a fair coin,
  $P(\ge 10\ \mathrm{of}\ 13) = 4.6\,\%$, so 10 is the threshold at the 5 % level;
- **the t-statistic** $t = \bar g / (\mathrm{sd}(g)/\sqrt{13})$; tiers: $t \ge \sqrt{13} = 3.6$ "clearly", $t \ge 2$ "marginal"
  (ships only if the candidate adds no parameter), below "barely";
- **the jump-day hold-out**: the mean gain on the three jump days alone (11-14, 11-15, 11-21), because a feature built for
  jumps must not lose on the days that have them.

And within a day, the **HAC standard error** of the mean gain: the per-row gain series is cut into 120 s blocks, each block's
mean is one observation, and the SE is the sd of block means over $\sqrt{\mathrm{blocks}}$. Why: rows 100 ms apart share their
targets (overlap) and their regime (volatility clusters), so the row count overstates the information by a factor of hundreds;
blocks longer than the longest target (60 s) are nearly independent.

The verdict table (`reports/fv/bands/d14_model.csv`):

| bench | rows | h | wins of 13 | mean gain | t | tier | jump-day hold-out |
|---|---|---|---|---|---|---|---|
| zero | all | 0.25 s | 13 | 0.037 | 26.2 | clearly | ok |
| zero | all | 1 s | 13 | 0.075 | 18.7 | clearly | ok |
| zero | jump | 0.25 s | 13 | 0.118 | 15.0 | clearly | ok |
| zero | jump | 1 s | 13 | 0.329 | 12.6 | clearly | ok |
| Kalman | all | 0.25 s | 12 | 0.0043 | 4.0 | clearly | ok |
| Kalman | all | 1 s | 11 | 0.0089 | 2.8 | marginal | ok |
| Kalman | jump | 0.25 s | 7 | 0.0037 | 1.0 | barely | behind |
| Kalman | jump | 1 s | 10 | 0.027 | 2.4 | marginal | behind |

(gains in squared cents.) Per day, the HAC t of the gain against zero at 0.25 s is between 9.7 and 20.3 on every one of the
13 days: nothing to discuss against the mid. Against the Kalman the picture is honest and small: the Kalman is a two-state
model with three parameters per fold using the same BTC information; the bands' extra five parameters buy 0.004 ¢ RMS at
0.25 s and lose on jump rows on the jump days. **The bands and the Kalman are the same forecast in two parametrisations.**
The bands' value is structural: they are additive, so other features can join them; a Kalman cannot take a book feature
without a redesign.

### 6.3 Size: does the forecast have the right magnitude

The capture slope, $\sum y \hat y / \sum \hat y^2$ on jump rows at 1 s: W2 0.91, Kalman 0.68, theo 0.25. A slope of 1 means the
forecast is the right size on average; 0.68 says the Kalman's forecast should be scaled up by a half; 0.25 says theo over-predicts
four times. Read with §2.3: the 0.91 is an average over sizes, right in the middle bins, too small for 1 bp moves and too large
for 25 bp moves.

---

## 7. Leakage: can the pipeline see the future by accident

Four runs, same fit, 0.25 s and 1 s RMS on the live day:

| test | 0.25 s | 1 s | what it proves |
|---|---|---|---|
| live | 0.562 | 1.507 | the reference |
| shuffled targets | 0.5917 vs zero 0.5917 | 1.5852 vs 1.5852 | with the target permuted the fit learns nothing: no leak through the fitting machinery |
| all features delayed 1 s | 0.5912 | 1.5834 | the information is gone: it lives in the last second, exactly where the bands say |
| own future move, 1 s | 0.519 | 0.160 | a column that *does* see the future drops the 1 s error ten-fold: the pipeline would show a leak if there were one |

The delayed-column test is the one to repeat on every batch: a feature whose gain survives a one-second delay is either slow
information (fine, say so) or a clock error (not fine).

---

## 8. The weighting question, settled by the data

Three fits from the same statistics: W1 (no weights), W2 ($1/\sigma_h^2$), W3 ($1/\sigma_h^2$ + Huber, $c = 1.345$). The
D13 check asks whether the curve at the quote horizons moves with the weighting; W1 and W2 agree, W3 shrinks the 0.2–0.5 s
band at 0.25 s by a third and loses to W2 on 12 of 13 folds. The mechanism (§2.1): a Huber loss down-weights rows whose
residual exceeds $1.345\,\sigma_h$, and in this data those rows are the jump rows, which are the signal. Huber is for bad
ticks, not for a target whose information is in its tails. D-062: W2 is scored, W3 carried as the side model.

---

## 9. What the data told us about the market, in one place

1. **The mid is a random walk with a tick floor.** No reversion or momentum in its own past between 0.5 s and 60 s; 85 % of
   quarter-seconds it does not move at all.
2. **BTC's last 200 ms is the only thing in this feature set that matters**: three quarters of the forecast, $R^2$ 11 % at
   0.25–0.5 s, dead by 5 s.
3. **The book absorbs with two speeds**: most of a move in the first half second, the rest over seconds; half-time 0.45 s.
4. **Pass-through is about two thirds**, not one: the plateau is 0.64 (0.73 on the latest fold), consistent with $\pi \approx
   0.55$ times BTC's own continuation.
5. **Big moves are absorbed more slowly, not less** (§2.3): the response is concave in size at 0.25 s and nearly linear by 5 s.
6. **The book lags BTC by about a second**, visible as the 0.58 correlation between the mid's move 0.5–2 s ago and BTC's move
   1–2 s ago; the mid's own recent move adds nothing to the forecast beyond a latency sliver and a tick bounce.
7. **The pass-through level scatters across days but does not drift** (§5): single-day plateaus 0.62 to 0.93 from 11-09, sd 0.08, no trend; the fold rise 0.48 → 0.73 is the expanding window diluting two thin early days. β(0.25 s) is stable day to day (sd 0.017).
8. **A two-parameter Kalman on the same information is as good**: the bands' gain over it is 0.004 ¢. The feature set, not
   the parametrisation, is what limits us.
9. **Rung 3's old quoting fair value was a worse forecast than the mid** (`research/fv_bands_reading.md` §7): the Stoikov
   adjustment shifted the quote centre by 0.57 ¢ in directions the mid did not go.

---

## 10. Hypotheses and the next batches

| hypothesis | feature to test | prediction to write before running |
|---|---|---|
| finite book speed makes the response concave in size | $m_0 \cdot \min(\lvert m_0 \rvert, c)$ or a two-knot spline in $m_0$ | negative coefficient on the size term at 0.25 s, shrinking by 5 s; jump-row RMS at 0.25 s falls, all-rows unchanged; the loss to the Kalman on the ≥ 5 bp block (every day, 0.05 to 0.8 ¢ at 1 s) closes, so the jump-day gain vs Kalman turns positive |
| pass-through level depends on regime | session dummy × $m_0$, or trailing realised vol × $m_0$ | the day-to-day scatter of the single-day plateau (sd 0.08) shrinks; β(0.25 s) itself is already stable (sd 0.017) |
| the unexplained 92 % at 1 s is book-side | touch imbalance, depth at the touch, queue depletion (batch 2) | $R^2$ at 0.25 s rises on *all* rows, not only jump rows; coefficients sized in ticks, far below the Stoikov 0.57 ¢ |
| 30–60 s bump is slow momentum we do not quote on | none; drop 30 and 60 s from the decision layer | — |
| Huber may win once features are many | keep W3 as the side column (D-062) | decided on forward days |

---

## 11. Checklist for reading any future batch

1. **Data first**: share of zero targets, kurtosis, $\sigma_h$ scaling, feature sparsity, the binned conditional mean of the
   target in the new feature (`fv/data_shape.py`). Is the response linear? Through zero? Symmetric?
2. **Curves**: plateau, half-time, sign, fold band per feature. Do they match the prediction written before the run?
3. **Target units** (`fv/analyse_fit.py`): weight in effect, variance share, $R^2_h$. Who owns the forecast? How much is left?
4. **Stability**: drift of plateau with fold, λ chosen.
5. **Verdict**: the D14 table against zero and Kalman at 0.25 s and 1 s, all and jump rows, sign test and t, jump-day hold-out;
   capture slope on jump rows.
6. **Leakage**: shuffled targets, all columns delayed 1 s.
7. **Write the reading** before touching the model; a new hypothesis goes into the table in §10 with its prediction.
