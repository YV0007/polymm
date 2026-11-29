# L006 · Reading a pass-through surface: ratio estimator, block SE, dispersion test, attribution

**Thread:** statistics → conversion structure (Notion "Conversion structure — research plan", steps 0–3).
**Quick test:** `learning/L006_surface_method.py` (part 1, a sketch on made-up numbers; part 2 on `research/fv/conv_sums.parquet` once step 0 exists).
**Status:** new.

## 1. Where it sits

The harness fits one slope per feature on all rows together. That slope is a variance-weighted average over states (L005):
minute 13 is 1.4 % of the rows and 23 % of the weight, so the pooled slope is wrong in every state. The conversion plan
replaces "fit a pooled weight" with "measure how the realised pass-through differs from theory, state by state, find the
structure, write it into the feature, and keep the fitted weights at 1". This card is the measuring instrument: how one number
per state cell is defined, how its error is computed honestly, how an axis of the state space is declared to matter, and how a
piece of structure is attributed to a cause. Without it, we would either see structure that is sampling noise (and fit it) or miss
structure that is real (and average it away).

## 2. Intuition

The theory says: after a BTC move of $r$, with $\tau$ seconds left and the strike at distance $d$, the token mid should move by
$f = s(\tau, d, \sigma)\,r$ in log-odds. Put all rows that share a state (same $\tau$ bin, moneyness bin, volatility tercile, spread)
into one bucket and ask: for each unit the theory said, how much did the book actually move by horizon $h$? That ratio is
$G_c(h)$. A complete theory and an instantaneous book give $G_c(h) = 1$ everywhere.

A concrete picture, from the sketch figure (`L006_surface_sketch.png`): in the body $G$ is about 1 at 30 s; in minute 13 it is
1.5–1.6; far from the money it is 0.7. Each of those numbers carries an error bar. The job is to decide which differences are real,
then which cause produced them: a wrong input (σ), a misapplied theory (slope evaluated at the wrong state), or the book itself
(partial pricing, speed). Only the last belongs in the conversion.

Two things make the reading honest. First, every cell uses the same rows for every variant of $f$, so a change between variants is a
change of model, not of sample. Second, the error bar counts 15-minute windows, not 100 ms rows, because rows inside a window share
one regime and are not fresh information.

## 3. Maths, step by step

**3.1 The cell ratio is a one-feature least-squares slope.** For rows $i$ in cell $c$ and horizon $h$,

$$
G_c(h) = \frac{\sum_{i\in c} f_i\, y_{i,h}}{\sum_{i\in c} f_i^2}
$$

is the minimiser of $\sum_{i\in c}(y_{i,h} - G f_i)^2$. It estimates $E[f\,y]/E[f^2]$ in that cell; if the book's move is
$y = \beta_c(h)\,f + \varepsilon$ with $E[\varepsilon f] = 0$, then $G_c(h) \to \beta_c(h)$. There is no intercept because a zero
BTC move should give a zero expected token move; an intercept would absorb drift that belongs to the time-decay term (plan step 1d).

**3.2 Why sums per window are stored.** Write $S^{ff}_{c,w} = \sum_{i\in c\cap w} f_i^2$ and $S^{fy}_{c,w}(h) = \sum_{i\in c\cap w} f_i y_{i,h}$
for window $w$. Then any union of cells and windows is a sum of these numbers:

$$
G_{C}(h) = \frac{\sum_{c\in C}\sum_{w} S^{fy}_{c,w}(h)}{\sum_{c\in C}\sum_{w} S^{ff}_{c,w}}
$$

A marginal along $\tau$ is $C$ = all cells with that $\tau$ bin. It is exact, not an approximation, and it uses every row. A leave-one-
window-out estimate is the same formula with window $w$ subtracted. Nothing is ever refitted on rows.

**3.3 The standard error, and why $\sqrt{n}$ fails.** If rows were independent with residual $e_i = y_i - G f_i$,

$$
\mathrm{SE}_{\mathrm{iid}} = \frac{\sqrt{\sum_i f_i^2 e_i^2}}{\sum_i f_i^2}
$$

Rows 100 ms apart share the jump, the regime and the queue: they are not independent draws, so this formula divides by a
$\sqrt{n}$ that is too large. The honest unit is the 15-minute window (one contract). With $W$ windows, the leave-one-out estimates
$G_{(-w)}$ and their mean $\bar G_{(\cdot)}$,

$$
\mathrm{SE}_{\mathrm{block}} = \sqrt{\frac{W-1}{W}\sum_{w=1}^{W}\bigl(G_{(-w)} - \bar G_{(\cdot)}\bigr)^2}
$$

This is the delete-one jackknife. The factor $(W-1)/W$ compensates for each $G_{(-w)}$ being nearly the full estimate. It is valid
when windows are approximately independent and $G$ is a smooth function of the sums (a ratio is). In the sketch the block SE is
about 5× the i.i.d. one; on real data L001 found similar ratios.

**3.4 Does an axis matter: the dispersion test.** Take the marginal along one axis with $B$ bins, $G_b \pm \mathrm{SE}_b$. Under
the null "one $G$ for all bins", the precision-weighted pooled value is $\bar G = \sum_b G_b/\mathrm{SE}_b^2 \big/ \sum_b 1/\mathrm{SE}_b^2$
and

$$
Q = \sum_{b=1}^{B}\frac{(G_b - \bar G)^2}{\mathrm{SE}_b^2} \;\sim\; \chi^2_{B-1}
$$

approximately. $Q \approx B-1$: the axis is flat, drop it. $Q \gg B-1$: the axis carries structure. Report next to $Q$ the cent
range: $(\max_b G_b - \min_b G_b)\times$ the typical $|f|$ in those states, converted to cents at the local $p(1-p)$. Significance
says it is real; cents say whether it earns a term.

**3.5 Two axes: separable or not.** With marginals $G_a$, $G_b$ and the grand ratio $G_\cdot$, the product hypothesis is
$G_{ab} \approx G_a G_b / G_\cdot$. Test the two-way table against it with the same $Q$ construction, $(A-1)(B-1)$ degrees of
freedom. Separable means the formula can use a product of one-dimensional functions; not separable means one axis is a proxy for
the other or they interact, which is itself a finding.

**3.6 Collapse.** Before parametrising, plot every cell's $G$ against a candidate scaling variable $u$ (for example $\sigma\sqrt{\tau}$).
If the points from different $\tau$ and $\sigma$ bins fall on one curve $G(u)$ within their SEs, the two axes are one variable, and
the conversion needs one function of $u$. This is the dimensional-analysis step and it is where most of the simplification comes from.

**3.7 Attribution by signature.** Three causes, three fingerprints, all testable on the same table:

| cause | fingerprint on $G$ | fix |
|---|---|---|
| input error (σ, basis) | moves with the vol tercile; same at every horizon | upstream (σ model, basis) |
| misapplied theory (state point, finite move, drift) | moves with $\lvert z\rvert$ or τ; vanishes under the corrected variant of $f$ | step 1, no parameter |
| book behaviour (partial pricing, speed, tick floor) | depends on $h$; same shape across cells after rescaling time | the conversion, 1–2 numbers |

**3.8 From structure to formula.** Only the third kind is parametrised: an amplitude $A(u)$ read at the plateau, a rate $\lambda(u)$
read from the rise, each a function of the collapsed variable with one or two numbers. The new feature is $\tilde f = A\,K(a;\lambda)\,s\,r$
and the acceptance test is the same instrument run again: $G_c(h)$ on the check days flat at 1 across every axis ($Q \approx B-1$
for each). What remains non-flat is written down as the residual map, never absorbed by a free weight.

**Assumptions, and when they break.** Linearity of $y$ in $f$ within a cell (checked by the size split, step 4); windows independent
(a day-level shock would make the block SE too small; the day-to-day dispersion is reported beside it for that reason); the
$\chi^2$ approximation needs each $G_b$ roughly normal, which holds with dozens of windows per bin and fails for the thinnest cells,
where the SE is wide anyway.

## 4. Code

From `learning/L006_surface_method.py`:

```python
def ratio_and_se(Sff, Sfy):
    G = Sfy.sum(0) / Sff.sum(0)                                     # 3.1 and 3.2: ratio of the pooled sums
    Gw = (Sfy.sum(0)[None, :] - Sfy) / (Sff.sum(0) - Sff)[:, None]  # leave-one-window-out by subtraction, all h at once
    se = np.sqrt((W - 1) / W * ((Gw - Gw.mean(0)) ** 2).sum(0))      # 3.3 delete-one jackknife
    return G, se
```

- `Sff` has shape (W,), `Sfy` shape (W, 8): one row per window, one column per horizon. Summing over axis 0 pools windows.
- `Sfy.sum(0)[None, :] - Sfy` is every leave-one-out numerator in one broadcast: no loop over windows, no refit.
- `(Sff.sum(0) - Sff)[:, None]` matches the denominator to each row. The `[:, None]` turns a (W,) vector into a (W, 1) column so it
  broadcasts against (W, 8). Forgetting it gives a shape error, or worse, silently wrong alignment with a (W,) numerator.
- The marginal in the script is `sum(cells[(i, j)][0] for j ...)`: adding the sums over the other axis, then calling the same function.

Pitfall avoided: computing the SE from `np.std(G_by_window)`, the per-window ratios. Thin windows give wild ratios and that standard
deviation measures the windows' noise, not the pooled estimate's uncertainty. The jackknife perturbs the pooled estimate.

## 5. Quick test

Part 1, the sketch, `.venv/bin/python learning/L006_surface_method.py`: 7 τ bins × 4 $|z|$ bins, true $G$ ≈ 1 in the body, 1.6
in minute 13, half-life 300 ms body and 150 ms minute 13, a 25 % per-window regime wobble, 120 windows.

```
body ATM cell at 30 s: block SE = 0.022, i.i.d. SE = 0.005 (ratio 4.8×)
τ marginal at 30 s: Q = 1001 against B−1 = 6
```

So the i.i.d. error is five times too optimistic, and the τ axis is declared to carry structure by a wide margin, as built in.
Figure `learning/L006_surface_sketch.png`: the marginal with its null band, the two-way table with per-cell SEs (thin far-from-the-
money cells have wider bars), and two cells' response curves showing amplitude (plateau) and speed (rise) separately.

Part 2, real data: once `research/fv/conv_sums.parquet` exists, the same function on the reference feature gives the first real
surface; the predictions for it are written in `research/fv_conversion.md` before the run (D-059).

## 6. How a desk reads it

A desk reads $Q$ per axis as a ranking of what the model is missing, and the cent range as whether it is worth a term. The
response curves are read in pairs: a cell with a higher plateau is "priced more", a cell that rises faster is "priced sooner", and
the two look identical at one horizon, which is why eight horizons are stored. The common mistake is the i.i.d. error bar: with it,
every axis looks significant, every bump gets a parameter, and the formula fits 11 days of noise. The second mistake is reading
the finest grid first; thin cells mislead, the marginals do not.

## 7. Drills

**D1 (predict).** The sketch's τ marginal has $Q = 1001$ with 6 degrees of freedom. If the regime wobble were set to 0 and the
windows to 300, would the block SE go up, down, or stay? Would $Q$ go up or down? Say by roughly how much before running.

**D2 (derive).** Show that the marginal along $\tau$ computed from the sums equals the one-feature least-squares slope on the union
of those rows, and that it is in general *not* the average of the per-cell $G$'s along $|z|$. What weights do the cells get?

**D3 (code).** Write `q_stat(G, se)` returning $Q$ and the degrees of freedom for one marginal, and a `separable(table, se)` that tests
the product hypothesis of 3.5 on the 7 × 4 sketch table. Run it on the sketch: is τ × $|z|$ separable there? (It was built as a
product, so it should pass.)

<details><summary>Answers</summary>

**D1.** The block SE falls: no between-window wobble leaves only the row noise, and more windows means more rows, so it falls by
roughly the wobble's share of the variance and then by $\sqrt{300/120}$; expect about 0.005–0.008 instead of 0.022. $Q$ rises in
proportion to $1/\mathrm{SE}^2$, so by an order of magnitude or more: the true differences are unchanged, the bars shrank.

**D2.** The union slope is $\sum_c S^{fy}_c / \sum_c S^{ff}_c = \sum_c w_c G_c$ with $w_c = S^{ff}_c / \sum_{c'} S^{ff}_{c'}$. So it
is a weighted average of the per-cell ratios, weighted by each cell's $\sum f^2$ (its count times its feature variance), not the
plain average. That is exactly L005's leverage weighting, now applied within one marginal; it is why a marginal can be dominated by
the cells where the feature is large.

**D3.** Sketch of the code:

```python
def q_stat(G, se):
    w = 1 / se**2; Gbar = (w * G).sum() / w.sum()
    return ((G - Gbar)**2 * w).sum(), len(G) - 1

def separable(T, S):          # T, S: (A, B) tables of G and SE; marginals from the same sums in the real case
    Ga, Gb, Gd = T.mean(1, keepdims=True), T.mean(0, keepdims=True), T.mean()
    pred = Ga * Gb / Gd
    return ((T - pred)**2 / S**2).sum(), (T.shape[0] - 1) * (T.shape[1] - 1)
```

On the sketch, the product hypothesis holds by construction, so $Q$ should be of the order of $(7-1)(4-1) = 18$. (In the real case
the marginals must come from the pooled sums, not from averaging the table; the drill accepts the table average for the sketch.)

</details>

## 8. Takeaway

When you want to know whether a model's error depends on state, do not fit a bigger model: compute the ratio of realised to
predicted per state cell from stored sums, give it a block error, test each axis for flatness with $Q$ against $B-1$, collapse what
you can, attribute what remains by its fingerprint, and parametrise only what the book itself does. Next card in the thread:
L007, separating amplitude from speed across horizons (why one horizon cannot identify them, and the joint fit).
