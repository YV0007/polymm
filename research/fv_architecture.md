# Fair-value forecast: architecture choice

> Status: agreed 2026-11-18 (architecture, mid as target, harness-first workflow). Plan and phases: Notion → MM / Plan / "Fair value forecast — architecture and plan" (https://app.notion.com/p/41ce45929c1e81c798d6e1da4648f0c1). The model form is Yehor's call (D-053); this note is the research behind the recommendation.
> Target, agreed 2026-11-17: $\hat{x}_t(h) = \mathbb{E}\left[x^{\text{ref}}_{t+h} \mid \mathcal{F}_t\right]$, $x$ = log-odds of the Polymarket mid, $h \in \{0.1, 0.25, 0.5, 1, 2, 5, 30, 60\}$ s, $\mathcal{F}_t$ = everything received by $t$ on our clock. One model, the whole vector per event. Quote around $\hat{x}(h_{\text{rest}} \approx 1\text{ s})$, cancel on $\hat{x}(h_{\text{short}} \approx L + 0.25\text{ s})$.

## 1. The recommendation in one paragraph

A **layered linear core with parametric horizon curves, a gated nonlinear residual learner, and a tick-aware observation layer**. Every feature $j$ enters with one amplitude $b_j$ and one impulse-response curve $\kappa_j(h)$ from a small dictionary (permanent, transient, or free), fitted **jointly across the eight horizons** by ridge regression with shrinkage toward physical priors, refitted daily in walk-forward. A shallow, monotone-constrained gradient booster is trained on the residual at 0.25 s and 1 s only, and is kept only if it wins out of sample on tick-crossing accuracy across days; its first job is to tell us which nonlinearity we missed, so it can be moved into the linear core as a hand-built feature. A Kalman lagged-adjustment model of the latent BTC-implied price is the structural benchmark the core must beat. No nets, no raw-book inputs, no per-horizon independent fits.

This is the model class that the evidence says has the highest probability of being right **on 13 days of one market family with jumpy inputs**, and the one a desk would run: it carries the dominant signal (the lead–lag catch-up) with few parameters, fails gracefully on moves outside the training range, is attributable fill by fill, and evaluates as a dot product.

## 2. What we are up against (facts the choice must respect)

| Fact | Source | Consequence for the model |
|---|---|---|
| 13 full days, 96 contracts/day, ~30 M book events and 15–60 M perp ticks per day | our data | Rows are plentiful, **independent units are not**: hours or contracts, ~1 300 contracts in total. Variance, not bias, is the enemy. |
| Perp leads the book: 150–220 ms tick lag, half-response 400 ms, 85 % at 1 s, 1.45 ¢/bp | S1 | The dominant signal is mechanical catch-up, linear to first order. |
| Response per bp falls with move size: 1.45 → 0.98 → 0.37 ¢/bp (≥ 1 / 2 / 5 bp) | S1 | Nonlinearity in $\lvert\text{move}\rvert$: partly the digital's delta (state), partly reversals. Must be carried, by hand. |
| Perp momentum after a jump: 0.99 → 1.26 bp over 5 s | S1 | Inputs are autocorrelated; univariate markout curves are *dressed* responses. Fit jointly. |
| Response time varies by session: $t_{50}$ 300 / 400 / 500 ms | S1 | Curve time constants are state-dependent; allow a few regimes. |
| 82 % of the 60 s adverse selection lands within 1 s; 80 % of orders cancelled within 1 s | S5 direct, S2 | What we need is the 0.25–1 s end. Beyond ~5 s the book has absorbed everything and the forecast is the BTC-implied value. |
| ≥ 1 bp moves: ~13 k/day; ≥ 5 bp: ~50/day | S1, S5 | The tail is thin. Any model that learns the tail from data will overfit it. |
| 1 ¢ tick, spread 1–2 ticks most of the time | S2 | The mid is a thresholded observation of a latent value. Judge on tick crossings, not $R^2$. |

External anchors (verified):

- **Young 2026, OpenMarket** (arXiv 2607.26245): Binance vs Polymarket BTC 15 m, 54 days. Median first book response to a ≥ 5 bp move 347 ms. A 43-feature walk-forward logistic model **does not beat the book mid for the resolution outcome** (AUC 0.838 vs 0.841). The target was settlement, not the next-second mid. It says the directional end is efficient; it says nothing about our target. It is the null we must beat on the long end.
- **Angelini & De Angelis 2026** (arXiv 2606.07811): prediction-market prices pass through only ~0.64 of a one-minute benchmark-probability change; the unabsorbed part predicts drift over the following minutes, more so when liquidity is low. The catch-up term exists in prediction markets as a class.

## 3. Candidates considered and the verdict on each

| # | Family | Verdict | Why |
|---|---|---|---|
| 1 | Independent ridge per horizon (local projections, "direct") | Benchmark only | Eight noisy estimates of one curve; forecasts can cross between horizons; long end unusable. Taieb et al. 2012: direct loses to multi-output. |
| 2 | One multi-output ridge, free per-horizon heads | Diagnostic step | Needed once, to *see* the curve shapes before imposing them. |
| 3 | **Multi-output ridge with parametric horizon curves** (smooth local projections, MIDAS-style lag curves) | **Core** | Same estimand as 1–2 with 2–3 parameters per feature instead of 8; coherent and monotone by construction. Barnichon & Brownlees 2019, Tuzhilina et al. 2022, Benzaquen et al. 2017 (factorised kernels beat non-parametric out of sample). |
| 4 | VAR / VECM iterated forecasts (Hasbrouck) | Sanity check | Same population impulse responses as 3 (Plagborg-Møller & Wolf 2021) but one lag structure for everything; brittle under misspecification. Agreement with 3 in-sample is a check. |
| 5 | **Kalman latent price with lagged adjustment** (Menkveld–Koopman–Lucas 2007; Buccheri–Corsi–Peluso 2021) | **Structural benchmark** and the "theo" layer | Closest published model to "the book partially adjusts to the perp with a response-time distribution". Coherent across $h$ with very few parameters. Fragile: Gaussian MLE dominated by jumps, no ticks. Use it to tell us how much the richer model adds. |
| 6 | Propagator / transient impact on event flow (Bouchaud school) | Absorbed into 3 | Our curves *are* an exponential propagator. Their lesson: raw response ≠ kernel when inputs autocorrelate; fit jointly. Power-law tails irrelevant inside 60 s with a 15 min terminal time. |
| 7 | Gradient boosting as the main model | Rejected | Piecewise constant: cannot extrapolate beyond the training range of a feature, which is exactly where a BTC jump puts us. Leaf statistics are the first thing to break on regime shift. Documented pattern: wins on accuracy, loses on P&L (overfit). Unexplainable fills. |
| 8 | **Gradient boosting on the linear residual, monotone-constrained, gated** | **Layer 3, conditional** | Captures interactions (imbalance × spread, $\lvert\text{move}\rvert$ × tick, time to expiry) cheaply; linear part carries extrapolation; kept only on out-of-sample evidence. Primarily a feature-discovery tool. |
| 9 | GAM / spline additive model | Fallback for 8 | Smoother than trees and extrapolates linearly; use if trees find only one-dimensional nonlinearities. |
| 10 | MLP / LSTM / CNN on order-flow sequences (Kolm et al. 2023; Lucchese et al. 2024) | Rejected for now | Controlled comparisons: once inputs are stationary order flow, architecture barely matters; deep beats linear by a modest margin and only with 100+ instruments × months; LOBCAST shows large drops on new data. We have one family × 13 days. |
| 11 | DeepLOB-style nets on raw book states | Rejected | Raw-state inputs lose to order-flow inputs in every superior-set test (Lucchese: 11 % vs 89 %). |
| 12 | Transformers / TFT / N-BEATS multi-horizon decoders | Rejected | Gains reported on daily data only; at short horizons tie single-horizon models. N-BEATS's basis-over-horizon idea is what 3 does linearly. |
| 13 | Hawkes / queue-reactive models | Simulator, not forecaster | Right tool for fill and queue dynamics in the backtest; dominated by direct regressions as $\mathbb{E}[\Delta x_h]$ forecasters. |
| 14 | Microprice Markov chain (Stoikov 2018) | One feature | A fair-value *estimate* from imbalance; enters as the own-book feature, not as the model. |
| 15 | Logistic classification of next tick direction (Gould & Bonart) | Evaluation metric | The tick-crossing benchmark; not the production object. |
| 16 | Regime-switching / mixture models | Absorbed into 3 | State dependence enters as varying coefficients over a few named regimes, not latent ones. |
| 17 | Online recursive least squares with forgetting | Operational variant of 3 | Daily walk-forward refit first; move to recursive once curves are stable. |
| 18 | Quantile regression heads | Add-on for the cancel rule | The cancel decision needs the tail, not the mean; a quantile head at 0.25 s, same features. |
| 19 | Lasso / greedy signal selection | Rejected | Selection step overfits with ~13 independent days; ridge keeps all weak true signals (Delphic, Kakushadze). |
| 20 | Stacking / ensembles of the above | Later | Only once there are two models with different errors. |

## 4. The architecture

### Layer 0 — clocks, sampling, targets

- Receive clock only. Training rows at the events of the *inputs* (perp ticks and Polymarket book events). Target vector per row: $y_t(h) = x_{t+h} - x_t$ for all eight $h$ (forking targets, as in MQ-RNN: one row trains every horizon).
- Each horizon's target is scaled by its own $\sigma_h$ so the 60 s head cannot dominate the loss. Huber loss on the scaled residual.
- Walk-forward by day, embargo ≥ 60 s between train and test, HAC standard errors, a separate jump-day hold-out, last minute of each contract fitted separately or excluded.

### Layer 1 — theo: where the contract is now

A latent BTC-implied log-odds $\tilde{x}_t$, from the perp (primary) with spot venues as noisy confirmations weighted by information share, not volume. The **gap** $g_t = \tilde{x}_t - x_t$ is the unabsorbed move and the single most important feature. The slope from BTC to log-odds, $s(p_t, \tau_t, \sigma_t)$, is **estimated from the book** by moneyness and time-to-expiry bucket; the digital-option delta is the shape prior it is shrunk toward and a sanity check, not an imposed formula. The Kalman lagged-adjustment model lives here and is the structural benchmark.

### Layer 2 — forecast core: shared features × parametric impulse-response curves

$$
\hat{x}_t(h) - x_t = \sum_j b_j \, \kappa_j(h; \theta_j) \, z_{j,t}
$$

- $\kappa$ from a dictionary of three shapes: **permanent** $1 - e^{-h/\theta}$ (information that ends up in the price: the gap, perp returns, basis), **transient** $e^{-h/\theta_1} - e^{-h/\theta_2}$ (microstructure that reverses: own-book imbalance, Polymarket noise), **free** (a B-spline in $h$ with a smoothness penalty, for features that fit neither; a feature that needs it is a finding).
- Estimation: $\theta$ on a coarse grid (profiled), $b$ by closed-form ridge given $\theta$. Ridge shrinks toward priors: the gap's $b$ toward the measured pass-through, everything else toward zero.
- State dependence: amplitudes $b_j$ interact with a few named states (session, activity, $\tau$ bucket, $\lvert\text{move}\rvert$ bucket relative to the tick); $\theta_j$ fixed first, then allowed to vary by session if $t_{50}$'s 300–500 ms spread survives.
- Step order: fit the free multi-output ridge once, look at the curves, then impose the shapes where they hold. The parametric form is a hypothesis we test, not an assumption.

### Layer 3 — nonlinear residual, gated

LightGBM on the Layer 2 residual at $h \in \{0.25, 1\}$ s only: depth ≤ 3, strong shrinkage, monotone constraints where the sign is known (gap, perp returns), inputs clipped to the training range so extrapolation stays linear. Acceptance rule: beats Layer 2 out of sample on tick-crossing hit rate **and** cent error on at least 10 of 13 walk-forward days, and is not worse on the jump-day hold-out. Expected contribution: small. When it finds something, we name it and move it into Layer 2 as a feature. If it finds nothing, it is dropped and the production model is Layer 2 alone.

### Layer 4 — observation and decision

- The mid is a thresholded observation (uncertainty-zone view): $\hat{x}(h)$ in log-odds → probability → compared with the tick grid. Evaluation reports the probability that the touch crosses a tick within $h$, not only mean error.
- Quote centre: $\hat{x}_t(h_{\text{rest}})$. Cancel: a quantile head at $h_{\text{short}}$ on the same features, or the mean plus a state-dependent residual scale from the same regression.
- Separate from both: inventory skew. Theo, forecast, skew, tick discretisation are four layers, never one monolithic model.

### Benchmarks every horizon must beat

(a) the current mid, (b) the theo $\tilde{x}_t$ alone, (c) the Kalman lagged-adjustment forecast. Metrics: cent error at $h$; fraction of the eventual move captured at $h_{\text{rest}}$ conditional on a move event; tick-crossing hit rate; and in the simulator, markout of the fills that actually happen.

## 5. Why this has the highest probability of being right and robust

1. **The dominant effect is linear and mechanical.** The lead–lag catch-up is the signal: 1.45 ¢/bp with 85 % absorbed in 1 s (S1), 0.64 pass-through in prediction markets (Angelini & De Angelis). Huth & Abergel 2014 find the same regime in equities: the leader predicts the laggard's next mid move at ~60 %, but a market order cannot capture it through the spread. A linear core captures this with a handful of parameters, which is what 13 days can estimate.
2. **Inputs beat architecture.** Every controlled comparison (Kolm, Turiel & Westray 2023; Lucchese et al. 2024; Wang 2025 on Bybit BTC) finds that stationary order-flow features matter and model class barely does. Spending our capacity on the gap, the slope and the tick floor is where the evidence says the return is.
3. **The nonlinearities are few and nameable.** The delta slope, the tick floor, session speed, move-size concavity. Each is a hand-built feature or interaction, auditable and extrapolating sensibly. The residual booster exists only to catch what we did not name.
4. **Coherence across horizons for free.** Multi-output beats direct (Taieb et al. 2012); joint multi-horizon training lifts out-of-sample superior-set share from 71 % to 97 % (Lucchese); smooth-in-horizon penalties give large gains over raw local projections (Barnichon & Brownlees 2019); factorised kernels beat non-parametric ones out of sample (Benzaquen et al. 2017). Eight horizons estimate two or three numbers per feature.
5. **It fails gracefully.** A 10 bp move on a quiet day is outside every training range. The linear core extrapolates along the slope; trees return the nearest leaf; nets return anything. LOBCAST (Prata et al. 2024) shows every deep LOB model dropping sharply on new data.
6. **It is auditable.** A bad fill decomposes into $\sum_j b_j \kappa_j(h) z_{j,t}$: which feature said what, and whether the curve was wrong or the input was late. That is the post-trade review a desk runs.
7. **It ports.** Inference is one dot product per horizon; the Rust engine gets a coefficient table.
8. **It is the published practice.** HRT: prefer the linear model when it matches the random forest, because weak improvements do not generalise. Jane Street: artisanal regressions when data is scarce; deep learning at tens of terabytes a day. The crypto fair-value frameworks in the open (hftbacktest) are hand-weighted linear sums over a layered theo.

What this is **not**: the parked S4/S5 stack (D-053). That was a structural $p^*$ mapped from BTC with fitted $\lambda$, $\kappa$ and used as the fair value. This forecasts the **book's own mid at the quoting horizon**, the book is the target, and structure enters only as a prior and a benchmark.

## 6. Where it can fail, and the watch

- **Curves are dressed, not structural.** With autocorrelated inputs (perp momentum) the fitted $\kappa_j$ include the inputs' own dynamics. Fine for forecasting; never read $b_j$ as an impact coefficient.
- **The tail.** ~50 moves ≥ 5 bp per day. Tail behaviour comes from the slope's extrapolation and the jump-day hold-out, not from the fit.
- **Non-stationarity.** Daily refit; per-day coefficient signs and $\theta$ are the monitoring. A curve whose sign flips across days is rejected regardless of pooled fit.
- **Look-ahead through clocks.** Exchange-stamped inputs against receive-stamped targets manufacture an edge we cannot act on. Receive clock everywhere, order latency added in the simulator.
- **Overlapping targets.** Thousands of near-duplicate rows per 60 s window. HAC errors, embargo, day-level tests; t-statistics from naive rows are meaningless.
- **Tick-floor illusion.** A good latent $R^2$ can be a poor tick-crossing predictor (Briola et al. 2024). Both are reported; the crossing rate decides.

## 7. First measurements (order)

1. Free multi-output ridge on the gap and a few perp returns only: look at the curves. Does the gap come out permanent with $\theta \approx 0.3$ s?
2. Add own-book and Binance-book features: do they come out transient, peaking near 1 s?
3. Impose the shapes; compare with the free fit and with the Kalman benchmark, walk-forward by day.
4. Residual booster at 0.25 s and 1 s; acceptance rule.
5. Decompose the first-second adverse selection into (a) sweeps before our feed shows the move, (b) seen but late, (c) no BTC move behind it, using the forecast at each fill.

## Sources

Linear and order-flow: Cont, Kukanov & Stoikov 2014 (arXiv 1011.6402); Cont, Cucuringu & Zhang 2023 (arXiv 2112.13213); Easley, López de Prado, O'Hara & Zhang 2021 RFS. Deep LOB: Sirignano & Cont 2019 (arXiv 1803.06917); Zhang, Zohren & Roberts 2019 (arXiv 1808.03668); Kolm, Turiel & Westray 2023 (SSRN 3900141); Lucchese, Pakkanen & Veraart 2024 (arXiv 2211.13777); Briola, Bartolucci & Aste 2024 (arXiv 2403.09267); Prata et al. 2024 LOBCAST (arXiv 2308.01915); Zhang & Zohren 2021 (arXiv 2105.10430); Wang 2025 (arXiv 2506.05764). Multi-horizon: Ben Taieb et al. 2012 (arXiv 1108.3259); Wen et al. 2017 MQ-RNN (arXiv 1711.11053); Barnichon & Brownlees 2019 REStat; Tuzhilina et al. 2022 (arXiv 2202.09723); Jordà 2005; Plagborg-Møller & Wolf 2021; Athanasopoulos et al. 2017 EJOR. Propagator and VAR: Bouchaud, Gefen, Potters & Wyart 2004 (cond-mat/0307332); Taranto et al. 2018 (arXiv 1602.02735); Eisler, Bouchaud & Kockelkoren 2012 (arXiv 0904.0900); Benzaquen et al. 2017 (arXiv 1609.02395); Hasbrouck 1991, 1993, 2021. Lead–lag and state space: Hoffmann, Rosenbaum & Yoshida 2013 (arXiv 1303.4871); Huth & Abergel 2014 (arXiv 1111.7103); Menkveld, Koopman & Lucas 2007 JBES; Buccheri, Corsi & Peluso 2021 JBES; Robert & Rosenbaum 2011 (uncertainty zones). Prediction markets: Young 2026 (arXiv 2607.26245); Angelini & De Angelis 2026 (arXiv 2606.07811). Practice: HRT "Trading and machine learning"; Jane Street Signals & Threads 2025; hftbacktest pricing framework; Stoikov 2018 microprice; Delphic Alpha; Kakushadze 2015/2016; Aquilina, Budish & O'Neill 2022 (BIS WP 955).
