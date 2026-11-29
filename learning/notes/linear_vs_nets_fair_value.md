# Linear model or neural net for the fair value: the maths, our data, and the decision rule

*Learning note, 2026-11-25. Context: the harness fits a linear core (D-054, D-062, D-065, D-066). Question: is the final model
still "linear in carefully engineered features", or do we move to a net, and what would make us switch? Companion to the
Notion page "Why engineered features beat raw data + a neural net" (2026-11-18), which argued from SNR ≈ 0.02 at the
outcome / 30 s level. This note redoes the argument at the quote horizons with the numbers we have now, and ends with a
vision and measurable switch rules.*

---

## 0. The two models are the same object with one difference

Both predict the log-odds change of the mid over horizon $h$ from information at $t$:

$$
\hat y_t(h) = \sum_{j} \beta_j(h)\, \phi_j(x_t)
$$

- **Linear core (ours):** the basis functions $\phi_j$ are **chosen by us** from research: the age bands $m_0 \ldots m_4$ of the
  BTC move, the own-move bands $u_0, u_1$, the bend $b_0 = m_0 \min(|m_0|, c)$. The coefficients are fitted by ridge, closed form,
  with honest standard errors. $\beta_j(h) = \sum_k a_{jk}\,\phi_k(h)$ with five relaxation blocks: 8 features × 5 blocks = 40 numbers.
- **Neural net:** the basis functions are **fitted too**: $\phi_j(x) = \sigma(w_j^\top \sigma(\ldots))$, the last layer is still a
  linear regression on them. A ReLU net is a piecewise-linear function of $x$ whose pieces are placed by the data.

So the question is not "linear or nonlinear". It is **who builds the basis: the researcher or the gradient**, and what each
costs in estimation error, extrapolation, drift and interpretability. Everything below is that trade-off made quantitative.

Two facts to keep in view:

1. A net with inputs $m$ and $\lvert m\rvert$ and a dozen hidden units would learn the bend $m \cdot g(\lvert m\rvert)$ on its own. We found $g$ by
   binning the conditional mean and looking (`research/fv_bands_analysis.md` §2.3). The net replaces an afternoon of
   looking with parameters: that is the whole trade.
2. The structural form we know from theory, $\partial p/\partial \ln S = \varphi(d)\big/\big(\sigma\sqrt{\tau_{\mathrm{eff}}}\big)$, entered
   the harness as a *benchmark* (theo) and **lost to the zero forecast** (RMS 0.81 ¢ vs 0.56 ¢ at 0.25 s, D-060). The book does
   not follow theory at 0.25 s; it follows it with a pass-through of 0.4 that rises to a plateau of 1.15 over seconds. Theory
   gives the *shape*; the data give the *amount*. Any model, linear or net, has to be built with that in mind.

---

## 1. The error decomposition, with the two kinds of error named

For a model class $\mathcal F$ fitted on $N$ rows, the expected squared error on a new row is

$$
\mathbb{E}\big[(y - \hat f)^2\big]
= \underbrace{\sigma^2_\varepsilon}_{\text{noise}}
+ \underbrace{\min_{f \in \mathcal F}\|f^\star - f\|^2}_{\text{approximation (bias)}}
+ \underbrace{\mathbb{E}\|\hat f - f_{\mathcal F}\|^2}_{\text{estimation (variance)}}
+ \underbrace{\|f^\star_{t+1} - f^\star_{t}\|^2}_{\text{drift}}
$$

The last term is usually left out of textbooks; it is the one that matters most for us (§4).

**Linear core.** If the researcher's basis contains the truth, approximation ≈ 0 and estimation is

$$
\mathbb{E}\|\hat f - f\|^2 \approx \sigma^2_\varepsilon \,\frac{p}{N_{\mathrm{eff}}}
$$

(exact for OLS with $p$ parameters and $N_{\mathrm{eff}}$ independent rows). If the basis misses structure, approximation is
whatever that structure carries; this is what the bend fixed: one $\beta$ fit the size-weighted average pass-through 0.23
while the truth ran 0.40 → 0.12 (D-065).

**Nonparametric / net.** Approximation → 0 for any smooth $f^\star$ (universal approximation). The price is in estimation.
For $f^\star$ with smoothness $s$ in $d$ input dimensions, no estimator beats the minimax rate (Stone 1982)

$$
\mathbb{E}\|\hat f - f^\star\|^2 \;\asymp\; \sigma^2_\varepsilon\, N_{\mathrm{eff}}^{-\frac{2s}{2s+d}}
$$

Compare the two at our scale. Take $d = 6$ (move, age, size, $\sigma$, $\tau$, $d$-to-strike), $s = 2$, $N_{\mathrm{eff}} = 3\times10^5$
(§2):

$$
N^{-2s/(2s+d)} = (3\times10^5)^{-0.4} \approx 6.5\times10^{-3},
\qquad
\frac{p}{N} = \frac{40}{3\times10^5} \approx 1.3\times10^{-4}
$$

**Not knowing the functional form costs about 50× in estimation error at the same data.** That factor is the quantitative
content of "domain knowledge is the best regulariser". It shrinks as $N$ grows (the nonparametric rate improves with $N^{-0.4}$,
the parametric with $N^{-1}$, so the gap *widens* with more data, not narrows, as long as the parametric form is right) and it
widens fast with $d$: at $d = 12$ the exponent is $0.25$.

Nets escape the curse partly: for functions with bounded Fourier spectral norm (the Barron class) a one-hidden-layer net
reaches $O(N^{-1/2})$ regardless of $d$ (Barron 1993). That is why nets win in images, where $d = 10^5$. In $d = 6$ there is no
curse to escape; the Barron advantage is worth nothing here. For tabular data of this kind, gradient-boosted trees beat
nets consistently in controlled studies (Grinsztajn, Oyallon & Varoquaux 2022), so "the flexible alternative" for us is
**GBM first, net second**.

---

## 2. Many rows are not many data points: $N_{\mathrm{eff}}$ and the parameter budget

### 2.1 Where the independent information is

The harness grid is 100 ms: $864{,}000$ rows per day, $\approx 9.5\times10^6$ rows over the 11 perp days. Three things cut this down.

1. **Overlapping targets.** The target $x_{t+h} - x_t$ at neighbouring rows shares most of its path. At $h = 1$ s, ten rows
   share one target; at $h = 60$ s, six hundred. Independent targets per day $\approx 86{,}400 / h$.
2. **Signal lives on events.** The features are BTC moves. On a row where BTC did not move, the row teaches nothing about
   the pass-through; it only estimates the intercept (zero). The 1 s return sd is 1.22 bp; rows with $\lvert r_{1\mathrm{s}}\rvert \ge 1$ bp are
   maybe 30 %. Distinct 1 s jump events per day $\approx 86{,}400 \times 0.3 \approx 2.6\times10^4$; over 11 days
   $\approx 3\times10^5$.
3. **Clustering.** Volatility clusters, so events within a burst are not independent; and the *regime* count is what matters
   for the drift term (§4): 11 days ≈ one vol regime.

So at the quote horizons the honest sample is $N_{\mathrm{eff}} \sim 10^5$–$10^6$ events; at 60 s it is $\sim 86{,}400/60 \times 11
\approx 1.6\times10^4$, and the share of those with a move that still matters at 60 s is small.

### 2.2 The marginal-parameter rule (the real form of $p \le N \cdot \mathrm{SNR}$)

Adding a standardised feature $z_k$ with true coefficient $\beta_k$ changes the out-of-sample MSE by

$$
\Delta \mathrm{MSE} \approx -\beta_k^2 + \frac{\sigma^2_\varepsilon}{N_{\mathrm{eff}}}
$$

(gain from the signal it carries, cost of estimating one more number; this is the logic of Mallows' $C_p$ and AIC). A
feature pays iff

$$
|\beta_k| > \frac{\sigma_\varepsilon}{\sqrt{N_{\mathrm{eff}}}} \quad\Longleftrightarrow\quad |t_k| > 1
$$

Summing over features: a model with $p$ parameters pays iff the signal they capture together exceeds $p\,\sigma^2_\varepsilon/N_{\mathrm{eff}}$,
i.e. $p \lesssim N_{\mathrm{eff}} \cdot R^2/(1-R^2) \approx N_{\mathrm{eff}}\cdot\mathrm{SNR}$. The Notion note's rule is this with everything
spent on signal of equal strength. In practice the signal is concentrated: a few strong features ($m_0$: $t \approx 10$) and a tail of
weak ones. **The budget question is therefore not "how many parameters may I have" but "how many features have $\lvert t\rvert > 1$ out of
sample", and the flexible model's problem is that it spends parameters on the tail where $\lvert t\rvert < 1$.**

### 2.3 Our numbers, read this way

Perp run (D-066, 9 test days):

| | 0.25 s | 1 s |
|---|---|---|
| RMS ¢, zero forecast | ≈ 0.576 | ≈ 1.558 |
| RMS ¢, linear core | 0.518 | 1.453 |
| implied $R^2 = 1 - (\mathrm{model}/\mathrm{zero})^2$ | ≈ 0.19 | ≈ 0.13 |
| $\lambda$ chosen by leave-one-day-out | 0 on every fold | 0 on every fold |
| $\beta_{m_0}$ fold sd (relative) | ≈ 10 % | ≈ 10 % |

Three readings:

- $R^2 \approx 0.13$–$0.19$ at the quote horizons, mostly earned on jump rows. This is not the 0.02 of the Notion note; that was
  the outcome / 30 s number. **At 0.25–1 s the SNR is ten times higher than the earlier argument assumed.**
- $\lambda = 0$ on every fold says the ridge penalty is never needed: the 40 coefficients are estimated with room to spare.
  The budget $N_{\mathrm{eff}} \cdot \mathrm{SNR} \approx 3\times10^5 \times 0.2 \approx 6\times10^4$ at 0.25 s. **Data is not what stops us
  from fitting $10^3$–$10^4$ parameters at the quote horizons.** At 60 s the budget is $\sim 10^3$ at best, and a flexible model is
  out.
- The fold-to-fold sd of $\beta$ (≈ 10 %) is the estimation error made visible. If the gap between folds were much bigger than
  the within-fold standard error, that would be drift, not noise (§4).

**Drill (derive):** from $\mathrm{se}(\hat\beta_j) \approx \sigma_\varepsilon \big/ \big(\sigma_{z_j}\sqrt{N_{\mathrm{eff}}\,(1 - R_j^2)}\big)$, where
$R_j^2$ is how well the other features explain $z_j$ (L003), back out $N_{\mathrm{eff}}$ from $\beta_{b_0} = -0.96 \pm 0.09$ and the
column statistics in `reports/fv/bands_bend/`. Compare with the event count in §2.1.

---

## 3. The example from today: the sensitivity structure

### 3.1 What the truth probably looks like

The book's response to a BTC move is not one number. Theory and the binned means say

$$
\Delta x_{\mathrm{poly}}(h) \;\approx\; \kappa\big(h, \mathrm{age}, |m|, \sigma, \tau_{\mathrm{eff}}, d, \mathrm{book}\big)\cdot m
$$

with, in log-odds,

$$
\frac{\partial x}{\partial \ln S} = \frac{\varphi(d)}{\sigma\sqrt{\tau_{\mathrm{eff}}}\; p(1-p)}, \qquad d = \frac{\ln S - \ln K}{\sigma\sqrt{\tau_{\mathrm{eff}}}}
$$

so the theoretical sensitivity rises as $\tau_{\mathrm{eff}} \to 0$ and falls as $\lvert d\rvert$ grows; and empirically the pass-through is
concave in $\lvert m\rvert$ (0.40 → 0.12 from 1 to 25 bp at 0.25 s) and rises with age towards a plateau. The harness today carries
**the horizon and age structure (bands × blocks) and one slice of the size structure (the bend)**; it carries nothing of
$\sigma$, $\tau_{\mathrm{eff}}$, $d$ or book state. One $\beta$ per band averages over all of them.

### 3.2 Three ways to carry it

**(a) Structural feature.** Use the theory as the feature: $z = m \cdot \varphi(d)/(\sigma\sqrt{\tau_{\mathrm{eff}}}\,p(1-p))$. One
coefficient. This is what "theo" did and it lost, because (i) the sensitivity in the book is the theoretical one times a
state-dependent pass-through we do not know, and (ii) $\sigma$ is itself an estimate with its own noise, which the theoretical
form puts in the denominator. The structural form is a *prior on shape*, not a feature to use raw.

**(b) Varying-coefficient linear model.** Let the pass-through depend on state through a small basis:

$$
\beta_j(h, s_t) = \sum_k \sum_l a_{jkl}\, \phi_k(h)\, \psi_l(s_t),
\qquad s_t = \big(|m|, \tfrac{1}{\sigma\sqrt{\tau}}, d^2, \mathrm{imbalance}, \ldots\big)
$$

The design is the stacked tensor $\phi_k(h)\,\psi_l(s_t)\,z_{j,t}$; still linear in the coefficients, still closed form, still
leave-one-day-out, still a standard error per number. Parameter count $8 \times 5 \times L$: with $L = 5$ state functions, 200
numbers, well inside the budget at the quote horizons. The bend is the case $L = 2$, $\psi = (1, \min(|m|, c))$. **This is a
net with one hidden layer whose hidden units we designed.** A low-rank version ($a_{jkl} = a_{jk}\, c_{jl}$, "the state scales
the whole curve") has $8 \times (5 + L)$ numbers and is the first thing to try.

**(c) Learned coefficient ("$\kappa$-net" or GBM).** Keep the linear backbone, learn only the coefficient function:

$$
\hat y(h) = \sum_j \underbrace{\mathrm{softplus}\big(g_j(h, s_t;\theta)\big)}_{\kappa_j \ge 0}\, z_{j,t}
$$

The architecture enforces the sign and the multiplicative structure (the move enters linearly), so the net can only bend
*how much* of a move passes through, never invent a response with no move. Inputs are the engineered state, not raw ticks. This
is the honest "neural" version of our model: it is not a net on the order book; it is a learned $\kappa$ surface. It needs
$10^3$–$10^4$ parameters, which §2.3 says the quote horizons can afford, and it needs regime variety to learn a $\sigma$ or
$\tau$ dependence at all (§4).

### 3.3 Where the three differ, concretely: the 25 bp bin

The ≥ 5 bp rows are 1–2 % of rows and carry the adverse selection. At 25 bp the bend over-predicts because the cap stops the
fall (D-065). Each model does something different there:

- (b) extrapolates along whatever $\psi$ says: a concave transform without a cap (e.g. $m / (1 + |m|/c)$) would keep falling.
  We choose the tail behaviour.
- a GBM returns the mean of the nearest leaf: flat beyond the training range. Safe but blind.
- a $\kappa$-net with softplus: positive, but the slope beyond 25 bp is whatever the last hidden units do. With a few hundred
  samples there, it may fit them (good) or fit their noise (bad); we cannot tell until the next jump day.

**This is the real argument for structure at the tail, and it is not about the number of parameters.** The tail is where the
money is lost and where $N_{\mathrm{eff}}$ is tiny *by construction*, however many days we buy; the shape we impose there is a
decision, and the linear-with-chosen-transform model makes the decision explicit.

---

## 4. Nonstationarity: the term more data does not fix

Write the fit on days $1..k$, applied to day $k+1$:

$$
\mathbb{E}\big[(y_{k+1} - \hat f_{1:k})^2\big]
= \sigma^2 + \underbrace{\tfrac{\sigma^2 p}{N_{1:k}}}_{\downarrow \text{ with } k}
+ \underbrace{\big\|f^\star_{k+1} - \bar f^\star_{1:k}\big\|^2}_{\text{drift: does not fall with } k}
$$

Once estimation error is below drift, more past days buy nothing; they may cost, by averaging in regimes that are gone.
The diagnostic is cheap and we already produce it: **the fold-to-fold path of each coefficient against its standard error.**

- $\beta$ wanders within ±2 se across folds → estimation-limited → more data helps, more parameters may help.
- $\beta$ trends or jumps by many se → drift-limited → more data of the *same* kind does not help; the fix is to make the
  drift part of the state (a feature that explains why $\beta$ moved) or to shorten the window.

Our evidence so far: on the gap run the plateau went 0.006 → 0.176 across folds (D-060) — mostly estimation with 2–4
training days, but not only; on the bands run the plateau is 1.22 → 1.15 ± 0.11 between spot and perp (D-066), i.e. stable to
within one se; $\beta_{b_0}$ negative on 13 of 13 folds. The eight-feature core looks estimation-limited, not drift-limited,
*within* this one regime. **We have not seen a second vol regime.** Whether $\kappa$ depends on $\sigma$ cannot be learned from
11 days where $\sigma$ barely varied, by any model. That is the strongest case for buying history: not more rows, but
**more regimes** (Mar–Nov covers several).

Is drift solvable by data? Partly:

1. If the drift has a cause we can measure ($\sigma$, $\tau_{\mathrm{eff}}$, who the makers are, time of day), it becomes a state
   variable and the model is stationary *conditional on state*. Buying months of data is what lets us estimate that
   dependence. A net needs the same regime coverage and offers no shortcut.
2. If the drift is unmeasured (a new maker arrives, the venue changes its matching), no model extrapolates. The defence is
   operational: short refit windows, a shadow linear model, kill rules on the measured mechanism (lead time, pass-through).

A structural prior ($\Phi(d)$, $\kappa$ rising as $\tau \to 0$) is a *claim about how $\kappa$ moves across regimes we have not
seen*. It can be wrong, but it is checkable on the first day of the new regime; a learned surface is silent there.

---

## 5. If we did build a net: what the workflow would look like

Nothing below starts from raw ticks. The data landscape forbids it: two venues on two clocks, a 100 ms receive grid, a 170 ms
lead, ticks of 1 ¢, resolution every 15 minutes. A net given raw messages would spend its capacity learning clock alignment
and the tick floor.

1. **Inputs stay engineered:** log-odds, BTC bands in venue time, moves scaled by $\sigma$, state $s_t$ as in §3.2, clipped to
   the training range so extrapolation is linear.
2. **Targets stay scaled by $\sigma_h$** and all eight horizons come out of one head (the relaxation blocks become the output
   layer's basis, or are kept as a fixed final layer).
3. **Architecture carries the structure:** the $\kappa$-net form of §3.2(c). Sign and multiplicativity by construction; depth 1–2,
   width 16–64; weight decay; early stopping on the previous day.
4. **Training is walk-forward daily**, an ensemble over seeds, judged by the frozen judge against the linear core on the same
   days (W2, RMS cents, jump block, jump-day hold-out, leakage check). Same acceptance tiers as D14.
5. **Distillation back:** every learned $\kappa$ surface is plotted against each state variable; what has a nameable shape becomes
   a $\psi_l$ in the linear model. The net is a discovery instrument first and a production model only if the linear model
   cannot catch up after two rounds.
6. **Production** keeps a shadow linear core; a divergence between the two is an alarm, not a feature.

Cost in time: the net itself is a week. The judge, the features, the data clocks and the regime coverage are the months, and
they are the same months whichever model sits on top.

---

## 6. What buying data changes, and what it does not

Eight months of BTC 15m books (Feb/Mar → Nov 2026, §vendor notes in the chat of 2026-11-25) move:

- $N_{\mathrm{days}}$ 11 → ~250: estimation error $\div 20$; the budget at 60 s goes from $\sim 10^3$ to $\sim 2\times10^4$, enough
  for the varying-coefficient model at long horizons too.
- Regimes: several vol levels, calm and jumpy weeks, before/after venue changes. This is what makes a $\sigma$- or
  $\tau$-dependence estimable, for any model.

They do not move:

- The tail. Rows with $\lvert m\rvert \ge 5$ bp stay 1–2 %; at 25 bp there will be thousands of rows instead of hundreds, still few
  regimes of them.
- The clock problem; they add one. Our age bands are on **our** receive grid (D-044); a vendor's `recv_ts` is their pipe
  (London, 4.6 ms median for PMData; different jitter). Mixing clocks corrupts the sub-second bands. Rule: build features on
  the venue timestamp (`exch_ts`) and add our measured delivery delay as a constant (D-066 logic), or use bought history only
  for the state-dependence and long-horizon work, and keep our own capture for the sub-second structure. Audit on the overlap
  days first.

Pooling ETH / SOL 15m is the cheaper source of regime variety: same mechanism, different $\sigma$. Scaling moves by $\sigma$
is what would make them poolable, and leave-one-asset-out is the test that it worked.

---

## 7. The vision: what the final model looks like and where the time goes

**Final form.** Linear in the signal, nonlinear in the state:

$$
\hat x_t(h) - x_t = \sum_j \kappa_j(h, s_t)\, z_{j,t}
$$

with $z$ the hand-built signal features (bands in venue time, own-move, imbalance, flow), $s_t$ a low-dimensional engineered
state, and $\kappa_j$ fitted by the cheapest method the data budget and the drift diagnostic allow:

1. **now:** horizon curves × a few hand-chosen state functions (varying-coefficient ridge, §3.2b);
2. **when a GBM on the residual wins out of sample:** read its shape, name it, move it into (1);
3. **only if** state dimension grows past ~5 *and* we hold months of multi-regime data *and* (2) keeps winning after two
   rounds: a $\kappa$-net at 0.25–1 s, judged by the same judge, with (1) as shadow. Never at 30–60 s.

**Switch rules, measurable in the harness:**

| Test | Estimation-limited (stay linear, add data) | Bias-limited (add structure or capacity) |
|---|---|---|
| Learning curve: test RMS vs training days (2, 4, 6, 8, 10) | still falling | flat, with train ≈ test |
| $\beta$ path across folds vs se | inside ±2 se | n/a (if far outside: drift, §4) |
| GBM on the residual, same judge | loses or ties | wins ≥ 10 of 13 days, both horizons |
| Binned conditional mean of the residual vs each state variable | flat | a shape with a name |
| Horizon | 30–60 s: always linear | 0.25–1 s: candidates |

**Where the time goes:** roughly 60 % on data and descriptive research (clocks, binned means like `fv_bands_analysis.md` §2.3,
regime coverage, the overlap audit of bought data), 20 % on the judge and the simulator link (term ② is the score, not RMS),
15 % on fitting (the varying-coefficient model, the residual GBM), 5 % on architecture. If a net ever enters, it does not
change these shares; it adds a week to the 15 %.

**The one-line rule.** Spend parameters where $\lvert t\rvert > 1$ out of sample and regimes are covered; spend structure where the money is
and the data are not (the tail, the long horizons, the unseen regime). On this problem, the first set is small and the second
is where the P&L lives.

---

## References

Stone 1982 (minimax rates, *Ann. Stat.*); Barron 1993 (*IEEE Trans. Inf. Theory*, approximation bounds for sigmoidal nets);
Grinsztajn, Oyallon & Varoquaux 2022 (arXiv 2207.08815, tree models vs deep learning on tabular data); Hastie & Tibshirani
1993 (varying-coefficient models, *JRSS B*); Belkin et al. 2019 (double descent, *PNAS*); Mallows 1973 ($C_p$); HRT "Trading and
machine learning" (prefer the linear model when it matches the forest). Project: D-053, D-054, D-060, D-062, D-065, D-066;
`research/fv_architecture.md`; `research/fv_bands_analysis.md`; Notion "Why engineered features beat raw data + a neural net".
