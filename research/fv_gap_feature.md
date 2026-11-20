# The gap feature: hypothesis, evidence, measurement, build

> Brief for phase 1 of the fair-value forecast (D-054): the harness with the gap as the only input.
> Written 2026-11-20 before the build, so the hypothesis and the predicted numbers are on record first.
> Companion to `research/fv_architecture.md` (Layer 1), `research/fv_fitting_machine.md` (Layer 2), `research/fv_judge.md` (D10–D14).

## 1. Hypothesis

**H1 (lag).** The BTC 15m book is a delayed copy of BTC. After BTC moves, the mid does nothing for 150–220 ms,
then relaxes toward the BTC-implied level with a half-time of about 400 ms, 85 % done by 1 s, 95 % by 2–3 s.

**H2 (the gap predicts the next move).** Define the unabsorbed move at time $t$ as

$$
g_t = s_t \,(\ln B_t - \ln B_{t-W}) \;-\; (x_t - x_{t-W})
$$

(BTC's log move over the last $W$ seconds, converted to log-odds by the slope $s_t$, minus what the book has already done
over the same $W$). Then the target $y_t(h) = x_{t+h} - x_t$ obeys, to first order,

$$
\mathbb{E}[\,y_t(h) \mid g_t\,] = \beta(h)\, g_t, \qquad \beta(h) \approx 1 - 2^{-h/h_{50}}, \quad h_{50} \approx 0.4\ \text{s},
$$

a rising, settling curve with plateau near 1: the book eventually absorbs the whole move. A plateau of 0.7–0.9 is possible
(the measured 1.45 ¢/bp at 5 s is below the structural delta, and prediction markets elsewhere show 0.64).

**H3 (money).** The fills we lose to term ② are largely takers who trade on $g_t$ 0.5–5 s before the book catches up (D-034,
D-055). A quote that moves with $\beta(h)\, g_t$ removes the stale half of term ②; the diffuse half stays.

**Predicted numbers (predict before run, D-059).** Gap-only model, walk-forward over 13 days:

| quantity | prediction |
|---|---|
| $\beta(0.25\ \text{s})$ | 0.30–0.40 |
| $\beta(1\ \text{s})$ | 0.75–0.85 |
| plateau $\beta(60\ \text{s})$ | 0.85–1.0 |
| $h_{50}$ | 0.3–0.5 s, same on every day |
| cent error vs zero at 0.25 s | better on ≥ 10 of 13 days, gain of order 0.05–0.15 ¢ averaged over all events (most events have $g \approx 0$) |
| cent error vs zero on jump rows | gain of order 0.5–1 ¢ |
| vs theo alone ($\pi g_t$, $\pi$ hand-set) | small gain at 0.25 s and 1 s (the fitted curve beats one number), tie at 60 s |
| vs Kalman | tie: with one feature the Kalman and the fitted curve carry the same information |

If $\beta(0.25)$ comes out below 0.2 or the plateau below 0.5, H1 is wrong for the forecasting clock (the event study measured
jumps; the typical event may be different) and the first ladder step is to split $g_t$ into its two terms.

## 2. Evidence, with the statistics

### 2.1 S1 event study (D-048, `research/s1_discovery.md` §4, 11-13 → 11-15, 51 hours)

Mean signed path of the Polymarket 15m Up mid after a ≥ 1 bp move of the Binance perp in one 100 ms bin.

| perp move | events | response at 5 s | at our receive (133 ms) | +300 ms | +500 ms | +1 s | $t_{50}$ | $t_{80}$ |
|---|---|---|---|---|---|---|---|---|
| ≥ 1 bp | 38 724 | 1.45 ¢/bp | 10–15 % | 43 % | 65 % | 85 % | 400 ms | 900 ms |
| ≥ 2 bp | 5 551 | 0.98 ¢/bp | 6 % | 29 % | 51 % | 80 % | 500 ms | 1.1 s |
| ≥ 5 bp | 195 | 0.37 ¢/bp | 2 % | 15 % | 34 % | 53 % | 900 ms | 2.0 s |

- $t_{50}$ = 400 ms on each of the three days; per-hour quartiles 300 / 400 / 500 ms; Europe 300 ms, US/late 500 ms.
- Standard errors are across **hours** (51 independent units), not across events: ± 2 SE bands in the plots.
- Reverse test: around a ≥ 1 ¢ move of the mid, the perp had moved 1.0 bp in the second before and drifts 0.37 bp after,
  in line with the perp's own momentum. No sign that the book leads.
- Pre-move drift of the book is −0.075 ¢/bp at −500 ms (it does not anticipate).

Plots: `research/s1/pm_response.png` (response, probability the mid moved, reverse test), `research/s1/pm_vs_btc.png`
(BTC and the book on their own 5 s scale; the gap when our order can land: BTC 86 % done, book 19 % done, 1.17 ¢/bp missing).

### 2.2 Where the money is (D-034, D-055, D-056)

- D-034 oracle: giving the simulator the fair value 1 s earlier recovers most of the loss; the loss is takers 0.5–1 s ahead of
  **our fair value**, not ahead of our feed (S1: the information arrives at 133 ms).
- D-055 taker forensics on 987 697 fills: half of term ② is a 0.5–5 s Binance-lag flow from ~50 wallets; the other half is
  diffuse. A plain Binance cancel rule removes 30 % / 17 % of it, which is the benchmark the harness must beat.
- D-056: incumbent makers reprice jumps in ~250 ms but do not read Binance; the 0.5–5 s drift state is what is left.

### 2.3 Why the size-dependence is not a contradiction

Cents per bp falls with move size (1.45 → 0.98 → 0.37). Large moves come in high-volatility hours where the digital delta is
smaller, and some partly reverse. That is a changing **slope** $s_t$, not a changing lag: $t_{50}$ rises only from 400 to 900 ms
while the response falls 4×. The feature therefore carries $s_t$ explicitly and the fit estimates one curve on $g_t$.

## 3. The maths behind the measurement, and why it is accurate

### 3.1 The event study is a conditional expectation

For events $i$ (perp move $\Delta_i \ge 1$ bp at venue time $\tau_i$), signed by the move's direction $\sigma_i = \pm 1$:

$$
\hat R(h) = \frac{1}{N}\sum_i \sigma_i\, \frac{p_{\tau_i + h} - p_{\tau_i - 0.1}}{|\Delta_i|}, \qquad
\mathrm{SE}(h) = \frac{\mathrm{sd}_{\text{hours}}\big(\hat R_{\text{hour}}(h)\big)}{\sqrt{51}} .
$$

$\hat R(h)$ estimates $\mathbb{E}[\text{book move by } h \mid \text{perp moved}]$ in cents per bp. Dividing by $\hat R(5\ \text{s})$
gives the fraction absorbed, which is the shape of $\beta(h)$ for a jump at $t = 0$.

Why it is trustworthy:

1. **Venue clocks** (D-046, D-047): Binance's stamp and Polymarket's server stamp, so the lag is the market's, not our pipe's.
2. **Independent units are hours.** Events 100 ms apart share their future; hours do not. SE across 51 hours, not 38 724 events.
3. **Roll excluded.** First 30 s and last 60 s of every 15-minute window are dropped and no path crosses a roll.
4. **Reverse test.** The same instrument run the other way shows the perp does not react to the book.
5. **Stability.** Same $t_{50}$ on each day and in each session, same across move sizes within a factor of 2.
6. **Agreement across instruments.** Hayashi–Yoshida (tick lag 150–220 ms), VECM information shares (book has none) and the
   event study say the same thing; each has a blind spot, the claims are where they agree.

Limits: weekend sample; the response is averaged over moneyness and time-to-expiry; cents per bp is not structural (see 2.3).

### 3.2 From the event study to the regression

The fitted model is the same expectation conditioned on the **remaining** gap at a random instant rather than on a jump at $t=0$.
For first-order relaxation the two agree: if the book closes a fraction $1 - e^{-h/\theta}$ of whatever gap remains, then

$$
\mathbb{E}[\,x_{t+h} - x_t \mid g_t\,] = \big(1 - e^{-h/\theta}\big)\, g_t \quad\text{for every } t,
$$

so $\beta(h)$ measured by regression on all events should reproduce the event-study shape, with $\theta = h_{50}/\ln 2 \approx 0.58$ s.
That agreement is the first thing the judge checks (fv_fitting_machine §6: plateau and half-time).

### 3.3 The slope $s_t$

$x = \ln\frac{p}{1-p}$ and $p = \Phi(d)$ with $d = \frac{\ln(B_t / K)}{\sigma\sqrt{\tau_{\text{eff}}}}$ (K = priceToBeat, D-049), so

$$
s_t = \frac{\partial x}{\partial \ln B} = \frac{\phi(d)}{\sigma\sqrt{\tau_{\text{eff}}}\; p(1-p)} .
$$

At the money with 7.5 min left and $\sigma$ = 40 % a year: $\sigma\sqrt{\tau} \approx 1.5 \times 10^{-3}$, $\phi(0) = 0.399$,
$p(1-p) = 0.25$, so $s \approx 1060$ log-odds per unit log return, i.e. 0.106 log-odds per bp; in price that is
$\phi(0)/(\sigma\sqrt\tau) \approx 2.6$ ¢ per bp. S1's 1.45 ¢/bp is the average over moneyness and time-to-expiry
(early in the window and away from the strike the delta is smaller), so the two are consistent. The slope moves by ~100×
inside a window (D-049: 21 ¢/bp at the money 30 s before the end), which is why it must sit in the feature and cannot be
absorbed by the fitted amplitude.

**Phase 1 slope:** digital delta with $\tau_{\text{eff}}$ from D-049 and $\sigma$ = trailing 15-minute realized vol of 1 s BTC
returns (a placeholder: volatility modelling is Yehor's later work). Sanity check against S1: the delta averaged over the
S1 events' moneyness and time-to-expiry must land near 1.45 ¢/bp / pass-through.

**Parked improvements to $s_t$ (2026-11-20, Yehor's call: later, as a separate topic).** (1) Implied moneyness: take
$d_t = \Phi^{-1}(p_t)$ from the book instead of $\ln(B_t/K)/(\sigma\sqrt\tau)$, so only $\sigma\sqrt\tau$ stays model-dependent.
(2) TWAP delta in the last minute: the expected settlement is $\hat T_t = \frac{1}{60}[\int_{T-60}^{t} B_u\,du + (T-t)B_t]$, so the
slope is scaled by $(T-t)/60$ inside the last 60 s and the moneyness uses $\hat T_t$. (3) Phase 2: slope estimated from the book
by (moneyness, time-left) bucket, shrunk toward the formula. Phase 1 keeps the formula as written above.

### 3.4 The window $W$

If a BTC move older than $W$ is already absorbed, its two terms in $g_t$ cancel in expectation, so a longer $W$ adds only noise
(slope error × BTC move, book noise); a shorter $W$ misses unabsorbed moves older than $W$. With 95 % absorbed by 2–3 s,
$W = 2$ s is the default; $W \in \{1, 2, 5\}$ s is run as a sensitivity row in the D13 spirit (checked, not tuned).

Note that $g_t$ also contains $-(x_t - x_{t-W})$ when the book moved on its own (Polymarket flow, not BTC). The gap then
predicts reversion of own moves, a transient effect. Phase 1 keeps the single feature as the plan says; the first ladder
step in phase 2 splits it into $s_t \Delta\ln B$ and $\Delta x$ to see the two curves separately.

## 4. Build (phase 1, `src/polymm/fv/`)

| step | file | what | check |
|---|---|---|---|
| 1 | `slope.py` | $s_t$ from (B, K, τ_eff, σ_RV) on the 100 ms clock | unit test against the closed form; mean over S1 events vs 1.45 ¢/bp |
| 2 | `gap.py` | $g_t$ with $W$ = 2 s on the event table (A4) | synthetic: a BTC step gives $g = s\cdot$step decaying as the book follows; absorbed move gives 0 |
| 3 | `targets.py` | $y_t(h)$ at the 8 horizons, $\sigma_h$ per day, jump flags | $\sigma_h$ grows like $\sqrt h$ up to the S0 variance ratio |
| 4 | `fit.py` | dictionary curves, per-day sufficient statistics, IRLS Huber ridge, λ by leave-one-day-out (L003 pattern) | recovers a planted curve on synthetic data |
| 5 | `judge.py` | benchmarks (a) zero (b) theo (c) Kalman; metrics D12; fold spread + sign test; D13 weighting rows; D14 tiers | the Kalman and theo rows reproduce S1's shape |
| 6 | `__main__.py` | `polymm-fv gap --days 2026-11-06..18` → `reports/fv/gap/` (tables, curves, per-day CSVs) and `research/fv_gap.md` with plots | predicted numbers in §1 vs measured |

Run: one day in memory at a time (D-035 pattern), laptop, background; per-day statistics are a few MB, the event table
~30 M rows/day sampled per A4. Estimate before the run; above 5 GB or 1 h it goes to `ops/burst.sh`.

Lesson cards along the way (D-059): the event table and sampling weights; the dictionary-of-speeds fit (why ridge on
collinear curves, L003 applied); reading an impulse-response curve.

## 5. Measured against the predictions (run of 2026-11-20, `research/fv_gap.md`)

13 days (11-07 → 11-19), 11 walk-forward folds, W3 weighting, config hash `0918d5270bf5`.

| quantity | predicted | measured | verdict |
|---|---|---|---|
| β at 0.25 s | 0.30–0.40 | 0.018 ± 0.008 | far below |
| β at 1 s | 0.75–0.85 | 0.059 ± 0.032 | far below |
| plateau β at 60 s | 0.85–1.0 | 0.106 ± 0.058 (0.17 on the last folds) | far below |
| half-time | 0.3–0.5 s | 0.8–1.0 s | slower |
| vs zero at 0.25 s, all rows | 11 of 13 days, 0.05–0.15 ¢ | 11 of 11 folds, 0.006 ¢, t = 7.1 | sign right, size 10× smaller |
| vs zero, jump rows at 1 s | 0.5–1 ¢ | 0.098 ¢ | 5–10× smaller |
| vs theo | small gain | 0.26 ¢ at 0.25 s, 0.51 ¢ at 1 s, clearly | theo (π = 1, h50 = 0.4 s) is badly wrong |
| vs Kalman | tie | loses on 11 of 11 folds, −0.028 ¢ at 0.25 s, −0.047 ¢ at 1 s | lost |

H1 (the gap predicts the next move, sign right) holds: the curve is positive at every horizon, the free per-horizon fit agrees with the dictionary, 11 of 11 folds beat zero on all rows and on jump rows, jump days included, and the shuffled-target test sits exactly at zero. H2 (most of the gap is unabsorbed, plateau near 1) fails: only one tenth of a 2 s gap shows up in the later move. H3 (the absorption half-time is 0.4 s) fails: 0.9 s.

**Why the plateau is small.** On 11-12 and 11-18 the BTC-implied 2 s move $s_t\,\Delta\ln B$ has 1.25–1.30× the standard deviation of the realised 2 s Polymarket move, correlation 0.67 and slope 0.52. Roughly half of what the option formula says should move never moves, within the window or later. So $g_t = (\text{BTC-implied}) - (\text{own move})$ is dominated by BTC moves the book never transmits plus the book's own idiosyncratic moves, not by moves still on their way. With the pass-through $\pi$ built into the feature as 1, the fit can only shrink the whole thing. The two-component preview (`research/fv_gap_split.md`) confirms it: the BTC part alone reaches a plateau of 0.165 ± 0.026 at 60 s, the own-move part is −0.03 at 5 s and zero at 60 s, and the split beats the single gap (0.544 vs 0.549 ¢ at 0.25 s, 11 of 11 folds vs zero at $t = 15.6$) but still loses to the Kalman (−0.022 ¢ at 0.25 s).

**Why the Kalman wins.** It carries $\pi$ as a parameter (chosen 0.6 on every fold from fold 3) and its gain 0.05 means it averages the gap over roughly the last 2 s rather than reading one window. Its capture slope on jump rows is 0.68–0.80 (forecast slightly too large) against 12–16 for the linear core (forecast far too small).

**D13 outcome.** W1 and W2 agree within fold sd at both quote horizons; W3 (Huber) sits 1.0 sd below W2 at 0.25 s and out of sample W3 is worse than W1 and W2 on 11 of 11 folds ($t = -7$ to $-8$, 0.003 ¢). The Huber step down-weights exactly the rows where the gap is informative (large BTC moves), which is the wrong robustness for this feature. Per `research/fv_judge.md` §D13, a W2 ≠ W3 disagreement is a feature question, not a tuning question: the robust weighting should be revisited when the feature carries a fitted pass-through.

**Leakage (E17, last fold).** Shuffled targets score exactly the zero forecast; the delayed gap, refitted, is worse than live (0.5792 vs 0.5726 ¢); the pure future probe (next second's own move, refitted) scores far better (0.150 vs 1.585 ¢ at 1 s, 0.502 vs 0.580 at 0.25 s). A future *gap* does not work as a probe even refitted because its BTC part is mostly non-transmitted noise, which is the same fact as the small plateau.

**What this changes.** Ladder row 1 is not "the gap with π = 1". The next feature is the gap with a fitted pass-through, equivalently the two-component split $(g_u, g_v)$ as two columns, with the Kalman as the benchmark to beat; the slope improvements in §3.3 stay parked until the pass-through is in.
