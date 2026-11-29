# Conversion structure: foundations (2026-11-27)

*Research note for the plan "Conversion structure — research plan (2026-11-27)" (Notion). Nothing here is a decision; it is the intuition and the formal model behind the eight steps, so that each step's result can be read against a prediction. Sources quoted: `research/s1_discovery.md`, `research/fv_guard120.md`, `research/fv_composite.md`, `research/fv_response_composite.md` with `research/fv/response_composite_table.csv`, `docs/DECISIONS.md` D-060 … D-071, `src/polymm/fv/data.py` (`slope_logodds`, `twap_slope`).*

---

## 1. What is actually different now

**Intuition.** S1 asked: after a BTC jump, *when* does the Polymarket book follow? One response curve, pooled over every hour, every time-left, every moneyness (`s1_discovery.md` §4: half of the response by 400 ms on venue clocks, plateau 1.75 cents per bp). The harness asked: *how much* of a slope-scaled BTC move reaches the book by each horizon? One weight per feature per horizon, pooled over every row of every day (D-060 … D-071). Both answer "how much, on average, by when".

The new object is the **pass-through as a function of the state**: the fraction of the theoretical move the book realises, by when, in every cell of (time left $\tau$, moneyness $p$, move size, spread), with the contract's own theory as the number to compare against. Same rows, same features, same regressions. A different question.

Why is it different? Because an average of slopes is not a slope. A pooled OLS slope is the regimes' true slopes weighted by how much *feature variance* each regime contributes. Call that weight the regime's **leverage**.

**Maths.** Two regimes, body $A$ and minute 13 $B$, one feature $m$, true slopes $\beta_A$ and $\beta_B$. The pooled estimator is

$$
\hat\beta = \frac{\sum_i m_i y_i}{\sum_i m_i^2}
= \frac{\sum_{i\in A} m_i y_i + \sum_{i\in B} m_i y_i}{S_A + S_B},
\qquad S_r = \sum_{i\in r} m_i^2 .
$$

Taking expectations inside each regime, $E[\sum_{i\in r} m_i y_i] = \beta_r S_r$, so

$$
E[\hat\beta] = w_A\,\beta_A + w_B\,\beta_B, \qquad w_r = \frac{S_r}{S_A + S_B}.
$$

$S_r = n_r\,\mathrm{Var}_r(m)$ up to a negligible mean term, so a regime with few rows but a large feature variance carries a large weight. In our data minute 13 is 1.4 % of the fit rows but its BTC feature sd is 4.6× the body's, so it holds about 20 % of $\sum m^2$ (`fv_guard120.md` §2). Its own fresh-band slope is 1.70× the body's (§3d, 0.25 s). Put $w_B = 0.2$, $\beta_B = 1.7\,\beta_A$:

$$
E[\hat\beta] = 0.8\,\beta_A + 0.2 \cdot 1.7\,\beta_A = 1.14\,\beta_A = 0.67\,\beta_B .
$$

The pooled slope is 14 % too high for the body and 33 % too low for minute 13. It is right on average and wrong in every state. Its RMSE is fine, because the error is small where the rows are (body) and the rows are few where the error is large (minute 13); the guard test saw a 0.1 % RMSE change from dropping the block, while the block's own coefficients differ by factors of 2 to 5 (`fv_guard120.md` §3b, §3d). A quoting engine does not live in the average: every quote sits in one state.

The cure is not more pooled fits. **Bias = leverage × heterogeneity.** We cannot change the leverage (it is the data), so we remove the heterogeneity: rescale the feature in each regime by its own true slope, so that every regime's effective slope is the same number. Then the pooled fit is unbiased for any weights. With a conversion $c_r$ and a conversion error $\delta$ in regime $B$, meaning $c_B = (\beta_B/\beta_A)(1+\delta)$, the residual bias is

$$
E[\hat\beta] - \beta_A \approx -\tilde w_B\,\beta_A\,\delta ,
$$

driven by the conversion error, not by the regime gap. The matrix form is the same statement with $A_r = \sum_{i\in r} x_i x_i^{\top}$: $E[\hat\beta] = (\sum_r A_r)^{-1}\sum_r A_r \beta_r$.

**The success criterion that makes this research different:** not a lower error. The slope fitted *separately in every state cell* must come out the same number, and that number has a predicted value, 1. The regression stops being the model and becomes the **audit** of the conversion.

*Takeaway: S1 and the harness measured one average over states; the new object is the whole surface, and the test is flatness of the per-cell slope at a predicted value, not RMSE.*

---

## 2. What "structure" means and where it comes from

**Intuition.** The contract pays 1 if BTC ends above $K$. Far from $K$ with lots of time left, a 1 bp move barely changes the odds. Near $K$ with a minute left, the same 1 bp swings them. That dependence on moneyness and time left is not something to learn from 11 days of data; it follows from the payoff. Theory fixes the *shape*; the data only has to tell us a gain (how much of the theoretical move the book realises) and a lag (how fast). **Structure** means exactly this split: a zero-parameter skeleton from the contract, a handful of fitted numbers on top.

**Maths, the digital slope in five lines.** With $\ln B$ the BTC log price, $\sigma$ the 1 s volatility, $\tau_{\mathrm{eff}}$ the effective time left,

$$
d = \frac{\ln B - \ln K}{\sigma\sqrt{\tau_{\mathrm{eff}}}}, \qquad p = \Phi(d), \qquad x = \ln\frac{p}{1-p}.
$$

Chain rule, first from $\ln B$ to $p$:

$$
\frac{\partial p}{\partial \ln B} = \varphi(d)\,\frac{\partial d}{\partial \ln B} = \frac{\varphi(d)}{\sigma\sqrt{\tau_{\mathrm{eff}}}} .
$$

Then from $p$ to log-odds, using $\frac{dx}{dp} = \frac{1}{p} + \frac{1}{1-p} = \frac{1}{p(1-p)}$:

$$
s \equiv \frac{\partial x}{\partial \ln B} = \frac{\varphi(d)}{\sigma\sqrt{\tau_{\mathrm{eff}}}\; p(1-p)} .
$$

This is `slope_logodds` in `src/polymm/fv/data.py`, and the harness already applies it: every band feature is $m_b = s_t \cdot r_b$. Layer 0 is not new; what is new is measuring where it falls short in each state, the layers on top of it, and the audit. The formula has no free parameter. At the money, $\varphi(0)/0.25 = 1.60$, so with the composite's 1 s sd of about 1.06 bp (`fv_composite.md`), $\tau = 450$ s gives $\sigma\sqrt\tau = 22$ bp and $s = 0.071$ log-odds per bp, which is 1.77 cents per bp at $p = 0.5$; at $\tau = 90$ s it is 0.159 log-odds per bp, 3.97 cents per bp. The ratio is $\sqrt{450/90} = 2.24$ from theory alone. The measured plateau at the money-ish average state, 1.98 cents per bp (`response_composite_table.csv`), lands where the skeleton says it should, which is why layer 0 is credible.

Two shape facts worth holding on to. In cents the slope $\varphi(d)/(\sigma\sqrt\tau)$ falls fast away from the money (0.40, 0.24, 0.05 at $d = 0, 1, 2$). In log-odds it rises mildly (1.60, 1.81, 2.43), because log-odds stretch the rails. And one tick of 1 cent is 0.04 log-odds at $p = 0.5$ but 0.45 log-odds at $p = 0.98$: away from the money the tick is a coarse ruler for log-odds moves.

**Two inputs of layer 0 are assumptions, not theory, and both are open research items (Yehor, 2026-11-27).** $p = \Phi(d)$ assumes the remaining BTC log move is Gaussian with zero drift and a constant $\sigma$; fat tails and jumps make the true probability away from the money higher than $\Phi(d)$, the same effect as an option smile. And $\sigma$ is today a placeholder, the trailing root mean square of 1 s returns over 900 s (`trailing_sigma`, `SIGMA_WINDOW_S`), a backward-looking level where the slope needs a forecast over the time left. Neither is to be assumed true: $\sigma$ enters the slope as $1/(\sigma\sqrt\tau)$, so a 20 % error in $\sigma$ is a 20 % amplitude error in that state, and a wrong shape makes every layer above it fit the wrong residual. The rule for this plan and after it: **derive, then test on our data, then model, then use in production; never plug a textbook assumption into the conversion unverified.** Concretely, step 1 compares the model's $d$ with the book's own $z = \Phi^{-1}(\mathrm{mid})$ by moneyness cell (the shape test), step 6 compares candidate $\sigma$ estimators (EWMA, HAR with time of day, jump-robust bipower variation) against the book-implied $\sigma$ and judges each by the flatness of the per-cell slope across volatility terciles (the input test). Volatility and the distribution are then modelled by Yehor as their own step before any conversion number is frozen.

**The layers, each with its physics, its expected sign, and what falsifies it.**

*Layer 0, theory, zero parameters.* The digital slope above; $\tau_{\mathrm{eff}}$ and the TWAP weight from the settlement rule (D-049, `twap_slope`): settlement is the mean of 60 Chainlink seconds ending 3 s before the label, so a move $m$ seconds before the label reaches the settlement only through the $n_f = \min(\max(m-3, 0), 60)$ future seconds, and the slope carries a factor $n_f/60$. Falsified if the last-minute amplitude needs its own fitted number after this factor is in.

*Layer 1, amplitude $A(\tau, p)$.* How much of the theoretical log-odds move the book realises in the end. Candidate form $(\tau_0/\tau_{\mathrm{eff}})^{a}\,(1 - 2|p - 0.5|)^{b}$, two numbers. Expected $a > 0$: minute 13's fresh-band slope is 1.7× the body's *after* the $1/\sqrt\tau$ of layer 0, so the book realises more than theory late in the window, either because the near payoff is priced more fully (more takers, fewer stale makers) or because our 15-minute trailing $\sigma$ is the wrong volatility for a 90 s horizon (step 6 separates the two). Expected $b > 0$: pass-through falls with moneyness (`fv_perp_tests.md` §1), consistent with the tick being a coarse ruler away from the money. Falsified if the exponents change sign day to day, or if a body-only fit does not predict minute 13's ratio within its standard error.

*Layer 2, speed.* A normalised **kernel** $F(t;\lambda)$, the fraction of a move that has reached the book $t$ seconds after it happened, with $F(0) = 0$, $F(\infty) = 1$, and one rate $\lambda(\tau, p)$ in place of the five free band weights. Expected: half-life near 0.28 s in the body (section 3 derives it), faster late in the window (minute 13 puts 1.70 on the freshest band and 0.68, 0.39, 0.21 on the older ones, `fv_guard120.md` §3d: the move completes sooner), slower for big moves (half-way 300, 400, 700 ms for ≥ 1, 2, 5 bp, `response_composite_table.csv`). Physically the fast part is takers sweeping stale quotes, the slow part is makers re-quoting. Falsified if the ratios of responses across horizons in a cell cannot be matched by one $\lambda$ and one kernel shape (section 3 shows the test).

*Layer 3, book-side terms in their own units.* Size concavity (the per-bp plateau 1.98, 1.30, 0.53 for ≥ 1, 2, 5 bp; the fitted $b_0$ is negative on 13 of 13 folds, D-065) and the own-move reversal ($u_0$ at −0.05 to −0.17): small gains, and step 4 and 5 decide whether concavity is amplitude, speed or BTC's own partial reversal, and whether the reversal is homogeneous in cents, ticks or log-odds.

**The gift: a feature with a known slope.** Hold BTC fixed and let time pass from $\tau$ to $\tau'$. Theory says $d$ moves to $d\sqrt{\tau/\tau'}$ because only the denominator changed, so the log-odds should drift by

$$
\Delta x_\theta = x\!\left(\Phi\!\left(d\sqrt{\tau_{\mathrm{eff}}/\tau'_{\mathrm{eff}}}\right)\right) - x(\Phi(d)) .
$$

To first order in $d$ this is

$$
\Delta d_\theta = d\left(\sqrt{\tau_{\mathrm{eff}}/\tau'_{\mathrm{eff}}} - 1\right),
$$

and the regression feature is the finite log-odds version. A contract above the strike drifts toward 1, one below toward 0, and the amount has no parameter. Its predicted regression slope is **exactly 1**. The drift is tiny at short horizons in the body ($\sqrt{450/445} - 1 = 0.6\,\%$) and large late and at long horizons ($\sqrt{90/30} - 1 = 73\,\%$: a $d = 1$ token moves to $d = 1.73$, $p$ from 0.84 to 0.96), so it is identified by the 30–60 s horizons and the late cells. A fitted slope of 1 there says the book uses the contract's clock and our $\tau_{\mathrm{eff}}$ and $d$ are right; a slope of 0.6 says one of them is wrong. That is **calibration** for free: a check with a predicted answer, costing no parameter.

*Takeaway: the contract fixes the shape in $(\tau, p)$ with zero parameters; what is left to fit is one gain and one lag per layer, and one feature comes with its answer written on it.*

---

## 3. How state dependence is measured without fitting the model

**Intuition.** Fitting a regression per cell by re-reading 860 000 rows a day for every variant would make each question an hour's job. Instead, run over the data once and write down, per cell, the few sums that any later regression needs. After that every slope, standard error, placebo and pooling is arithmetic on a small table. Those sums are the **sufficient statistics**: the numbers that carry everything the estimator will ever use.

**Maths.** For $y$ on one feature $x$ with intercept, inside one cell, keep

$$
n,\quad \sum x,\quad \sum y,\quad \sum xy,\quad \sum x^2,\quad \sum y^2 .
$$

Centre them: $S_{xx} = \sum x^2 - (\sum x)^2/n$, $S_{xy} = \sum xy - \sum x \sum y / n$, $S_{yy}$ likewise. Then

$$
\hat\beta = \frac{S_{xy}}{S_{xx}}, \qquad
\hat\sigma^2 = \frac{S_{yy} - \hat\beta\, S_{xy}}{n-2}, \qquad
\widehat{\mathrm{Var}}_{iid}(\hat\beta) = \frac{\hat\sigma^2}{S_{xx}} .
$$

With several features the sums become the matrices $X^{\top}X$ and $X^{\top}y$ per cell and $\hat\beta = (X^{\top}X)^{-1}X^{\top}y$; the same idea. **Pooling is addition**: the statistics of a union of cells are the sums of the cells' statistics, so "all $\tau$ bins for one $|z|$ bin" or "all days for one cell" is a read, not a recomputation. Step 0 writes them per day × 15-minute window × state cell × horizon.

**Why the i.i.d. standard error is wrong here and the blocked jackknife is right.** The rows sit on a 100 ms grid; a 1 s target shares nine of its ten steps with the next row's target, the age-band features slide along with the grid, and the book's own state persists for seconds. Rows are far from independent, so $n$ overstates the information and $\widehat{\mathrm{Var}}_{iid}$ is too small by a large factor. The guard test shows the symptom: a heterogeneity statistic of 4 900 on i.i.d. errors (`fv_guard120.md` §3d), a number nobody can read. The dependence, however, dies within about a minute (longest horizon 60 s plus the 5 s feature window), while a 15-minute window is nine times that. So windows are nearly independent blocks. Leave one window $k$ of $K$ out, which is subtracting its sums from the totals, refit, and

$$
\widehat{\mathrm{Var}}_{JK}(\hat\beta) = \frac{K-1}{K}\sum_{k=1}^{K}\left(\hat\beta_{(-k)} - \bar\beta_{(\cdot)}\right)^2 .
$$

Day blocks are the conservative version (regimes persist across windows); window blocks give more degrees of freedom in a cell. Both come from the same sums.

**Identifiability: why eight horizons are needed.** At one horizon, "big and slow" equals "small and fast". Write the response to a fresh move of age $a \approx 0$ at horizon $h$ as amplitude times kernel:

$$
R(h) = A\left(1 - e^{-\lambda h}\right).
$$

One number $R(0.25)$ is matched by every pair $(A, \lambda)$ on a curve: the two are not **identifiable** from one horizon. With two horizons the ratio drops $A$:

$$
\frac{R(0.25)}{R(1)} = \frac{1 - e^{-0.25\lambda}}{1 - e^{-\lambda}},
$$

which pins $\lambda$; the level then pins $A$. Take the composite harness slopes of the fresh band, $0.493$ at 0.25 s and $0.994$ at 1 s (`fv_composite.md`; the band is 0–0.2 s old, so $a \approx 0$ is an approximation and the numbers below are illustrative). The ratio 0.496 gives $\lambda \approx 2.4$ per second, half-life $\ln 2/\lambda = 0.29$ s, matching the event-study half-way time of 281 ms on the composite. Then $A = 0.994/(1 - e^{-2.4}) = 1.09$, and the single exponential predicts $R(5) = 1.09$. The measured plateau is $1.33$. The third horizon has falsified the one-exponential kernel: the book keeps moving after the fast part, either a slow second component or BTC's own momentum after a jump (the perp's own curve runs 0.99 to 1.26 over 5 s, `s1_discovery.md` §3). Eight horizons give six such over-identifying checks per cell. That is the argument: amplitude is the level, speed is the ratios, and the spare horizons test the kernel's shape.

**The row-matched placebo: what zero looks like.** Keep every row, its state, its target and its slope, and replace the BTC increments by another day's at the same time of day. The features now carry the real slope and a BTC path that cannot have moved this book. Every per-cell slope should be 0 within its jackknife error. The placebo's per-cell dispersion is the empirical null for the flatness statistic of section 4, and its per-cell bias (if any) is what autocorrelation and the time-of-day structure alone can produce. A cell whose real slope is not well outside its placebo range has not been measured.

*Takeaway: write six sums per cell once; slopes, pooled slopes, jackknife errors and placebos are then reads, and eight horizons are what lets amplitude and speed be told apart.*

---

## 4. How the structure is put into the formal model

**Intuition.** The conversion is one function that takes a BTC increment and the state it happened in and returns the log-odds move the book is predicted to show by horizon $h$. The regression then has one shared slope on the sum of the converted increments. If the conversion is right, that slope is 1 everywhere.

**Maths.** For a BTC log return $r_b$ in age band $b$ (age $a_b$), in state $(\tau, p)$, at horizon $h$,

$$
c_b(r_b, \tau, p, a_b; \theta) =
\underbrace{s(\tau_{\mathrm{eff}}, p)\,\frac{n_f}{60}}_{\mathrm{layer\ 0}}\;
\underbrace{A(\tau, p;\, a, b)}_{\mathrm{layer\ 1}}\;
\underbrace{\left[F(a_b + h;\, \lambda(\tau,p)) - F(a_b;\, \lambda(\tau,p))\right]}_{\mathrm{layer\ 2}}\;
\underbrace{g(r_b;\, \kappa)}_{\mathrm{layer\ 3}}\; r_b ,
$$

and the regression at each horizon is

$$
y_h = \beta\,\sum_b c_b(\cdot;\theta) + \gamma\, u(\cdot) + \Delta x_\theta + \varepsilon_h ,
$$

with $\beta$ **shared** across horizons and states and predicted to be 1, $u$ the own-move term in its own units with gain $\gamma$, and the drift $\Delta x_\theta$ entering with coefficient 1, not fitted. The parameter count: layer 0 none; layer 1 two exponents; layer 2 one rate plus one exponent for its state dependence, a third number if a fast-plus-slow mixture is needed; layer 3 one concavity and one reversal gain. Six or seven numbers in all, fitted jointly over all eight horizons by least squares on the sufficient statistics, and $\beta$ beside them.

**Identifiability of $\beta$ against the amplitude level.** $\beta$ multiplies everything, and so does the level of $A$. Doubling $A$ and halving $\beta$ changes nothing. One must be pinned: fix $A(\tau_0, 0.5) = 1$ at a reference state (the body, at the money), so that $A$ carries only the *shape* across states and $\beta$ carries the level. Then "$\beta = 1$" means the book realises the full theoretical move in the reference state, and $A$ says how other states compare.

**The audit as a formal test.** Fit the few numbers on the estimation days (11-14 → 11-20). On the check days (11-21 → 11-24), fix $\theta$, and in every cell $c$ fit $\beta_c$ alone from the cell's sums, with its blocked jackknife error $SE_c$. Define the heterogeneity statistic

$$
Q = \sum_{c=1}^{C}\frac{(\hat\beta_c - \bar\beta)^2}{SE_c^2}, \qquad
\bar\beta = \frac{\sum_c \hat\beta_c / SE_c^2}{\sum_c 1/SE_c^2} ,
$$

which under homogeneity is $\chi^2(C-1)$, and its scale-free companion $I^2 = \max(0, (Q - (C-1))/Q)$, the share of the dispersion not explained by sampling noise. Report also the plain spread $\mathrm{sd}_c(\hat\beta_c)/\bar\beta$, the number a desk reads.

Acceptance, written before the fit: (0) the shape test of step 1 and the input test of step 6 have been run and their verdict written down, so that no layer is fitted on an unverified $\Phi$ or $\sigma$; (i) $\mathrm{sd}_c(\hat\beta_c)/\bar\beta$ on the check days at least halved against the current eight-feature model's per-cell slopes; (ii) $\bar\beta$ within its jackknife error of 1, and the drift coefficient, if freed as a check, also at 1; (iii) cent RMSE not worse in the body and better in minute 13 (the state the pooled fit got wrong by a third); (iv) every one of the six numbers stable when a day is left out; (v) the untouched days from 11-25 confirm (i)–(iii) once, without refitting. $Q$ is compared with the placebo's $Q$, not with the $\chi^2$ table alone, because even the jackknife errors are approximate.

**Why "add a weight per horizon per band" passes the RMSE test and fails the flatness test.** That is the current harness: one $\beta_{h,b}$ per horizon and band, 40 numbers. Each is the leverage-weighted average of section 1, so it minimises squared error where the variance is and the RMSE is as low as any linear fit of these features can be. But nothing in the feature varies with the state beyond $s$, so the per-cell slopes are what they were: 1.70 in minute 13 against 1.0 in the body on the fresh band, 0.39 against 1.0 on the 0.5–1 s band. Flatness fails by construction. The other shortcut, a slope per cell (state dummies interacted with bands), passes flatness trivially, with cells × bands parameters, each with a large error in the thin cells, no predicted value, and nothing that transfers to a state or a contract not in the 11 days. The conversion is the middle: few numbers, a prediction, and the audit as the referee.

*Takeaway: one function, six numbers, one shared slope predicted to be 1; the test is the dispersion of the per-cell slope on days the fit never saw.*

---

## 5. Where the edge is and how to read the numbers

**Intuition.** Tie it to the P&L decomposition (CLAUDE.md §4): spread ①, adverse selection ②, inventory ③, rewards ④. A **markout** is the move of fair value after a fill, signed by the side; its mean over fills is the adverse-selection term ②. When BTC has moved and the book has not yet, every resting quote on the wrong side is stale, and whoever hits it collects the move that is still to come. The pass-through lag *is* term ② for a maker who quotes off the book, and the sniping edge for a taker who quotes off BTC. The fair-value precision sets term ①'s break-even: quote a side only if the half-spread covers the expected adverse markout plus the fair-value error. And "the market is wrong about the level, hold until it corrects" is term ③: a position, not market making, and we do not count it (D-039).

**Worked read of today's composite numbers** (`response_composite_table.csv`, ≥ 1 bp jumps of the equal-weight composite, 103 530 events in 251 hours, about 410 an hour):

| | value |
|---|---|
| plateau at 5 s | 1.98 cents per bp |
| done at 100 ms | 21 % |
| done at 300 ms | 53 % |
| done at 1 s | 90 % |
| half-way (interpolated) | 281 ms (perp 264 ms) |
| ≥ 2 bp: plateau, done at 100 ms | 1.30 cents per bp, 11 % (about 47 events an hour) |

So at the moment an order could land, about 100 ms after the move,

$$
1.98 \times (1 - 0.21) \approx 1.6
$$

cents per bp of the response is still to come; for a ≥ 2 bp jump, $1.30 \times (1 - 0.11) \times 2 \approx 2.3$ cents per event. These are averages over states; section 2 says the same jump in minute 13 is worth about twice that per bp in theory, and the guard test says the book realises 1.7× the body's fraction of it on the fresh band.

**How a desk reads it.** First, as **toxicity**: 1.6 cents per bp is what a resting quote gives away to a taker who reads BTC, per bp of jump, on 410 jumps an hour. A maker who cannot reprice inside the book's 281 ms half-life is the stale side of that. Second, as the quoting rule per state: the lag tells us how long a quote may rest after a BTC move before it must be pulled or moved, and it is state-dependent, so the rule is too. Third, as room: the delay is the book's own (perp 264 ms, composite 281 ms: stripping venue noise did not shorten it, `fv_response_composite.md`), so a feed that is 100 ms behind the venue still sees 79 % of the move before the book does.

**The common mistake.** A backtest that reprices quotes off the BTC feed shows positive markouts, and the author credits the fair-value model for "being right". Most of it is "being first": the same markout vanishes when the feed is delayed by the book's half-life. The honest test is to add the delay and look again; what survives is fair-value edge, what dies was speed. The conversion research is about what survives: a fair value whose error does not grow when the state changes.

**Before → now.**

| | S1 (`s1_discovery.md`) | Harness (D-060 … D-071) | Conversion structure (this plan) |
|---|---|---|---|
| question | when does the book follow a BTC jump? | how much of the slope-scaled move arrives by each horizon? | how much, by when, in every state, against the contract's theory? |
| object measured | one response curve, pooled | one weight per feature per horizon, pooled | the pass-through surface over (τ, moneyness, size, spread) and its kernel |
| unit | cents per bp | log-odds per theoretical log-odds | ratio to theory, predicted 1 |
| success test | stable half-way time across hours and days | lower cent RMSE than the Kalman, 8 of 9 days | flat per-cell slope at 1 on unseen days; RMSE not worse |
| what it enables | the speed window (about 270 ms) | a forecast stream for the simulator | a fair value and a per-state quoting rule that extrapolate to new states and contracts |

*Takeaway: the lag is term ②, the precision is term ①'s break-even, and the number to carry is 1.6 cents per bp still to come at 100 ms, read per state, not on average.*
