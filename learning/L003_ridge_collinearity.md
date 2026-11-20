# L003 · Ridge and near-duplicate features: why least squares learns coincidences, and how the penalty makes it pay

Subjects: **ML** (least squares, normal equations, ridge, collinearity), **maths** (covariance matrix, directions, eigenvalues),
**coding** (sufficient statistics per day, leave-one-day-out in a closed form).
Quick test: `learning/L003_ridge_collinearity.py` (2 s on `reports/takers/fills.parquet`; output saved in `L003_ridge_collinearity.out`). Date: 2026-11-20.
Harness item: **D11 / D13** of the judge (the stacked feature ladder and the loss), fitting machine `research/fv_fitting_machine.md` §3–4.

## 1. Where this sits in the project

The fair-value model is $\hat y_t(h) = \sum_j b_j \kappa_j(h) z_{j,t}$: one amplitude $b_j$ per feature, fitted by ridge regression,
walk-forward by day (L002). The judge adds features one at a time on top of the gap: BTC return over 1 s, over 5 s, the perp
microprice change, order flow. Several of these say the same thing, "BTC moved", in slightly different words. Features that say the same
thing are **near-duplicates**, and near-duplicates are where plain least squares breaks: the weights it returns can be +3 and −3 for two
columns that each deserve 0.25. Ridge is the one line in the fitter that stops this. Without understanding it, every per-feature number
in the judge's report is read wrong.

## 2. Intuition

Two shop assistants, Gap and Flow, report the same customer count every hour; Flow's count is Gap's plus a typo of ±1. You want to learn
how sales depend on customers. Any rule of the form "$b_1$ × Gap's count + $b_2$ × Flow's count" with $b_1 + b_2 = 0.5$ fits sales
equally well, because the two counts are the same number. So far nothing is wrong: the *total* weight is pinned at 0.5.

Now the typos. In a short week, Flow's typos will by chance line up a little with the sales noise: on two days Flow over-counted and
sales happened to be high. Least squares sees a column (Flow − Gap, the typos) that explains some leftover variation, and it will use
it, because it is built to use anything that lowers the training error. How much weight does it need? The typo column is tiny, ±1
against counts of hundreds, so to move the forecast by a useful amount it needs a weight of 20. The fitted rule becomes
"20 × Flow − 19.5 × Gap". The sum is still 0.5. The split is nonsense, and next week, with fresh typos, the rule adds ±20 of garbage to
every forecast.

Ridge adds a flat tax on the size of the weights. Buying the typo coincidence costs $\lambda(20^2 + 19.5^2)$ and gains a crumb of
training error; buying the real relation costs $\lambda(0.25^2 + 0.25^2)$ and gains a lot. The tax is the same per unit of weight in
every direction, so it only bites where the gain is tiny: exactly the coincidences. The six-row example in the chat of 2026-11-20 had
$b_{\text{gap}} = +19.6$, $b_{\text{flow}} = -18.8$ for a truth of $0.25, 0.25$; the quick test below does the same on 300 real fills.

## 3. The maths

### 3.1 One feature: where "covariance over variance" comes from

Model $\hat y_t = b z_t$, loss $L(b) = \sum_t (y_t - b z_t)^2$. A parabola in $b$; its minimum is where the slope is zero:

$$
\frac{dL}{db} = -2 \sum_t (y_t - b z_t)\, z_t = 0
\quad\Longrightarrow\quad
b = \frac{\sum_t y_t z_t}{\sum_t z_t^2} .
$$

Divide top and bottom by $n$. If $y$ and $z$ have mean zero (we centre both with training-set means, so no intercept is needed), the
top is $\text{Cov}(y, z)$ and the bottom is $\text{Var}(z)$:

$$
b = \frac{\text{Cov}(y, z)}{\text{Var}(z)} = \rho \,\frac{\text{sd}(y)}{\text{sd}(z)} .
$$

Read it as "how much $y$ moves with $z$, per unit of how much $z$ moves at all". The second form, with the correlation $\rho$, is the
one to remember for what follows: a weight is a correlation scaled by $1/\text{sd}(z)$.

### 3.2 Many features: the normal equations

Stack the features of row $t$ into a vector $z_t$ and the weights into $b$. Loss $L(b) = \sum_t (y_t - b^\top z_t)^2 = \|y - Zb\|^2$
with $Z$ the $n \times J$ matrix of rows. Gradient to zero:

$$
-2 Z^\top (y - Zb) = 0
\quad\Longrightarrow\quad
(Z^\top Z)\, b = Z^\top y
\quad\Longrightarrow\quad
\hat b = (Z^\top Z)^{-1} Z^\top y .
$$

Divide by $n$: $Z^\top Z / n = C$ is the **covariance matrix** of the features (variances on the diagonal, covariances off it) and
$Z^\top y / n = c$ is the vector of covariances of each feature with the target. So

$$
\hat b = C^{-1} c ,
$$

which is 3.1 with the division replaced by a matrix inverse. The inverse is the only new thing, and it is where the trouble lives: a
matrix with a near-zero eigenvalue has an inverse with a near-infinite one.

### 3.3 Directions, signal and noise

The weight vector $b$ is a point in $J$ dimensions. A **direction** is a unit vector $v$ in that space: moving the weights by $v$
changes every forecast by $v^\top z_t$. The data's variance along $v$ is

$$
\text{Var}(v^\top z) = v^\top C v .
$$

Every symmetric matrix can be written as $C = \sum_k \ell_k u_k u_k^\top$ with orthogonal unit directions $u_k$ (eigenvectors) and
variances $\ell_k \ge 0$ along them (eigenvalues). Along each $u_k$ the many-feature fit is a one-feature fit: the OLS weight along
$u_k$ is

$$
w_k = \frac{u_k^\top c}{\ell_k} = \frac{\text{Cov}(y, u_k^\top z)}{\text{Var}(u_k^\top z)} .
$$

**The specific case, two near-copies.** Let flow $=$ gap $+\ \varepsilon$ with $\varepsilon$ tiny. The two directions are

| direction $v$ | the data along it, $v^\top z$ | what it is | variance |
|---|---|---|---|
| $(1, 1)/\sqrt2$ | gap $+$ flow $\approx 2\cdot$gap | the shared part, the real driver of $y$: **signal** | large |
| $(1, -1)/\sqrt2$ | gap $-$ flow $= -\varepsilon$ | only the difference between the copies: **noise** | $\text{Var}(\varepsilon)$, tiny |

Writing $b_1\,\text{gap} + b_2\,\text{flow} = (b_1 + b_2)\, s + \tfrac12 (b_1 - b_2)\, d$ with $s = \tfrac12(\text{gap} + \text{flow})$
and $d = \text{gap} - \text{flow}$: the *sum* of the weights is the signal weight, the *difference* is the noise weight. Giving the
model two near-copies is the same as giving it the signal once plus a tiny noise column $d$ it may also use.

**The general case.** Any set of features has its eigen-directions. The signal directions have large $\ell_k$; a direction with a tiny
$\ell_k$ exists whenever some combination of the features is almost constant, which is what "collinear" means. Two near-copies are the
most common way to create one; three BTC returns over overlapping windows are another (quick test §1: variances 2.64, 0.27, 0.09 along
the three directions).

### 3.4 Why least squares learns coincidences

Least squares has one goal: the smallest training error. Along every direction it fits $w_k = \text{Cov}(y, u_k^\top z)/\ell_k$, whether
that covariance is real or a coincidence. In a finite sample a coincidence is guaranteed: with $n$ rows, the chance covariance between
two unrelated columns has size about $\text{sd}(y)\,\sqrt{\ell_k}/\sqrt n$. So the chance weight along a direction with no true relation is

$$
w_k^{\text{chance}} \approx \frac{\text{sd}(y)\sqrt{\ell_k}/\sqrt n}{\ell_k} = \frac{\text{sd}(y)}{\sqrt{n\,\ell_k}} .
$$

Every direction gets some of this; it is why in-sample $R^2$ is always above out-of-sample. It becomes a disaster only when $\ell_k$ is
tiny: the chance covariance is small, but it is divided by something smaller. In the six-row chat example, $\text{Cov}(\text{leftover},
d) = 0.021$ and $\text{Var}(d) = 0.00116$, so $w_d = 18$, and the two weights came out $+19.6$ and $-18.8$ with a sum of $0.8$.

There is no structure in the noise direction; there is a chance alignment with the residuals, and least squares cannot tell the two
apart because on the training rows they look identical. Nothing charges it for the weight, so any gain, however small, is worth any
weight, however large. More data helps slowly ($1/\sqrt n$); a smaller $\ell_k$ hurts at any $n$.

### 3.5 Ridge: the flat tax

Add the squared size of the weight vector to the loss:

$$
L_\lambda(b) = \|y - Zb\|^2 + \lambda \|b\|^2 .
$$

Gradient to zero, as in 3.2, with one extra term:

$$
-2 Z^\top (y - Zb) + 2\lambda b = 0
\quad\Longrightarrow\quad
(Z^\top Z + \lambda I)\, b = Z^\top y
\quad\Longrightarrow\quad
\hat b_\lambda = (Z^\top Z + \lambda I)^{-1} Z^\top y .
$$

One closed form, no search: the same normal equations with $\lambda$ added to every diagonal entry. Along the eigen-directions, where
3.3 showed OLS is $w_k = u_k^\top c / \ell_k$, ridge is

$$
w_k^{\lambda} = \frac{u_k^\top c}{\ell_k + \lambda/n} = w_k \cdot \frac{\ell_k}{\ell_k + \lambda/n} .
$$

The factor $\ell_k / (\ell_k + \lambda/n)$ is the **shrinkage** along direction $k$. It is near 1 where the data has variance
($\ell_k \gg \lambda/n$) and near 0 where it does not. Ridge does not shrink all weights equally; it shrinks each *direction* by an
amount set by how much data supports it.

**The price list.** Why does a flat tax act so unevenly? Move the weights by a step $v$. The fit term changes by $v^\top (Z^\top Z) v =
n\, v^\top C v$ (the curvature along $v$: large along signal, tiny along noise) and the penalty by $\lambda \|v\|^2$ (the same in every
direction). On 300 real fills (quick test §4):

| step of length 1 along | fit curvature $v^\top Z^\top Z v$ | penalty curvature $\lambda$ | data variance along $v$ |
|---|---|---|---|
| signal $(1,1,1)/\sqrt3$ | 802 | 30 | 2.68 |
| noise $(1,0,-1)/\sqrt2$ | 69 | 30 | 0.23 |
| noise $(1,-2,1)/\sqrt6$ | 29 | 30 | 0.10 |

Along the signal the fit dominates and ridge barely changes the answer. Along the thinnest direction the penalty is as large as the
fit: a chance gain there cannot pay its bill, and the weight collapses. In the two-copy case this is the algebra
$b_1 = b_2 = c/(2 + \lambda)$: the fit term is indifferent to the split, the penalty prefers equal shares, so equal shares it is.

### 3.6 What ridge does not do, and how $\lambda$ is chosen

- It does **not** remove the collinearity. The sum $b_1 + b_2$ is pinned by the data; the split is still decided by noise, only now
  bounded. Individual weights of near-copies stay uninterpretable; the group total is the meaningful number.
- It does **not** know which direction is noise. It charges every direction; only the thin ones notice.
- $\lambda$ is not chosen by hand. Inside the training set, leave one day out, fit on the rest for a grid of $\lambda$, score on the
  left-out day, keep the best. We write $\lambda$ per row ($\lambda n$ in the matrix) so that the same $\lambda$ means the same shrinkage
  on a 300-row and a 60 000-row set, and we standardise features by training-set sd so that a feature measured in bp and one measured in
  cents face the same tax.
- Prerequisite: the fit term must be a sum of squares (or Huber, which is squares near zero) for the closed form. Our fitter is Huber;
  the one-step Huber of `fv_fitting_machine.md` §4 is this closed form with row weights.

## 4. The code

From `learning/L003_ridge_collinearity.py`; the same idioms are the fitter's.

```python
def day_stats(X, y):
    return X.T @ X, X.T @ y, len(y)            # G, g, n: the sufficient statistics of one day

def ridge_from_stats(G, g, n, lam):
    return np.linalg.solve(G + lam * n * np.eye(G.shape[0]), g)
```

- `X.T @ X` is $Z^\top Z$ ($n \cdot C$) and `X.T @ y` is $Z^\top y$ ($n \cdot c$). Once per day, stored. Any union of days is a sum of
  these, and leaving a day out is a subtraction; the raw rows are never touched again. This is why the fitter can try six $\lambda$s on
  ten training sets in milliseconds.
- `np.linalg.solve(A, g)` solves $Ab = g$ directly instead of forming $A^{-1}$ and multiplying: cheaper and numerically safer. `lam * n`
  is the per-row $\lambda$ scaled to the matrix; `lam = 0` is OLS.

```python
mu = tr.select(FEATS + [TARGET]).mean().to_numpy()[0]
sd = tr.select(FEATS).std().to_numpy()[0]
X = (d.select(FEATS).to_numpy() - mu[:-1]) / sd       # applied to train AND test
```

- Centring makes "no intercept" exact (3.1). The test day is centred with the *training* mean and sd: its own mean would be a small
  leak (L002).
- Standardising by sd puts every feature on the same scale so that one $\lambda$ taxes them fairly; the weights then read as "cents of
  markout per sd of the feature".

```python
for lam in LAM_GRID:
    for k in held-out training days:
        b = ridge_from_stats(G - G_k, g - g_k, n - n_k, lam)   # fit on the other days
        err += ((y_k - X_k @ b) ** 2).sum()                      # score on day k
```

- Leave-one-day-out by subtraction. The score is on a day the fit did not see; the $\lambda$ with the lowest total wins. Days, not
  rows, because rows within a day are dependent (L002).

## 5. Quick test on our data

Features: BTC return in the 750, 1000 and 1500 ms before the fill. Target: the 5 s markout `tM5` in cents. Walk-forward by day,
expanding window, 10 folds.

**§1 The features are near-copies.** Correlations 0.88 (750 vs 1000), 0.85 (1000 vs 1500), 0.73 (750 vs 1500); each has correlation
0.10 with the target. Variance along $(1,1,1)$: 2.64. Along $(1,-2,1)$: 0.09. Eigenvalue ratio 30.

**§2 Full days, about 60 000 fills per training day.**

| fold | OLS $b_{750}, b_{1000}, b_{1500}$ | sum | ridge | sum | error / zero, OLS | ridge |
|---|---|---|---|---|---|---|
| 11-09 | +0.47, +0.22, −0.07 | 0.62 | +0.38, +0.21, −0.00 | 0.59 | 0.9969 | 0.9957 |
| 11-13 | +0.51, +0.13, +0.18 | 0.82 | +0.40, +0.20, +0.18 | 0.78 | 1.0010 | 1.0004 |
| 11-18 | +0.48, +0.10, +0.28 | 0.85 | +0.38, +0.19, +0.24 | 0.82 | 0.9929 | 0.9931 |
| sd across folds | 0.02, 0.04, 0.12 | 0.09 | 0.02, 0.01, 0.09 | 0.08 | | |

With 60 000 rows per day, correlation 0.88 is not thin enough to hurt: OLS and ridge agree to the second decimal and both beat the zero
forecast by 0.6 %. The drift of $b_{1500}$ from −0.07 to +0.28 is the training window changing regime, not noise (it moves one way).

**§3 Thin data, 300 fills per training day.**

| fold | OLS $b_{750}, b_{1000}, b_{1500}$ | sum | ridge | sum | error / zero, OLS | ridge |
|---|---|---|---|---|---|---|
| 11-09 | +0.95, −0.27, −0.23 | 0.45 | +0.19, +0.10, +0.05 | 0.33 | 0.9974 | 0.9928 |
| 11-10 | +0.30, −0.48, +0.91 | 0.73 | +0.18, −0.01, +0.51 | 0.69 | 1.0065 | 0.9980 |
| 11-14 | +1.48, −0.89, +0.16 | 0.75 | +1.36, −0.73, +0.12 | 0.74 | 1.0030 | 1.0017 |
| 11-17 | −0.11, +0.63, +0.56 | 1.07 | +0.05, +0.46, +0.52 | 1.04 | 0.9850 | 0.9848 |
| sd across folds | 0.44, 0.54, 0.55 | 0.18 | 0.39, 0.34, 0.39 | 0.18 | | |
| mean error / zero | | | | | 0.9964 | 0.9944 |

Same features, 200 times fewer rows: OLS weights swing by ±1 and flip sign fold to fold while their sum stays between 0.45 and 1.07.
Ridge halves the swing where leave-one-day-out picks a large $\lambda$ (folds 11-09, 11-10, 11-13: $\lambda = 1$) and does nothing where
it picks a small one (11-12, 11-14: $\lambda = 0.01$, the held-out day happened to reward the OLS split). Out of sample, ridge is better
on 7 of 10 days and on average (0.9944 vs 0.9964). The sum is the stable object in both tables; the split never is.

**§4 The price list** is the table in 3.5.

## 6. How to read it, and the common mistake

A desk reads a fitted feature by its **coefficient path across folds**, not by its value in one fit. Stable path, earlier weights
unchanged, test error improves: new information. Weight swings while an earlier weight swings the other way and their sum holds:
a near-copy, drop it. Weight swings and test error worsens: overfitting, raise $\lambda$ or drop it. Stability is necessary, not
sufficient: a rock-stable weight with no error improvement is real but useless at these horizons.

The honest error bar on a weight is its sd across folds, not the formula standard error, which assumes independent rows.

The common mistake is the stripped ablation: score each feature alone against the zero forecast. Every near-copy of the gap then looks
useful, because alone it borrows the gap's credit, and the final stack is worse than its parts. The judge adds features *on top of*
what is already in, and reads the marginal change.

Standard vocabulary: *collinearity* (a thin direction exists), *variance inflation factor* $1/(1 - R_j^2)$ where $R_j^2$ is the fit of
feature $j$ on the others (about 1000 at correlation 0.9995, about 4 at 0.88), *Tikhonov regularisation* (ridge), *shrinkage*
(the factor $\ell_k / (\ell_k + \lambda/n)$).

## 7. Drills

**Predict.** In §3 the OLS weights had sd 0.44, 0.54, 0.55 across folds with 300 fills per day. If the sample were 3 000 fills per day,
what sd would you expect for the OLS weights, and what for their sum? Then run `walk_forward(f, per_day=3000)` and compare.

**Derive.** Two identical features ($z_1 = z_2 = z$, $\text{Var}(z) = 1$, $\text{Cov}(y, z) = c$) and ridge with per-row $\lambda$.
Show from the normal equations that $b_1 = b_2 = c / (2 + \lambda)$, that the single-feature ridge weight is $c / (1 + \lambda)$, and that
the two-feature total $2c/(2+\lambda)$ is larger. What does that say about adding copies of a feature to escape shrinkage?

**Code.** In `learning/drills/`, write `along(X, y, v, lam)` that returns, for a unit direction `v`: the data variance along it
$v^\top C v$, the OLS weight along it $\text{Cov}(y, v^\top z) / \text{Var}(v^\top z)$, and the ridge shrinkage factor
$\ell / (\ell + \lambda)$. Run it on the three standardised BTC returns of one day for the three directions of §4 and for the three
eigenvectors of $C$ (`np.linalg.eigh`), and check that the eigenvector results reproduce `ridge_from_stats` when summed as
$\sum_k w_k^\lambda u_k$.

<details><summary>Answers</summary>

**Predict.** Chance weights scale as $1/\sqrt n$ (3.4): ten times the rows, sd about $0.5/\sqrt{10} \approx 0.16$ per weight. The sum
is pinned by signal, not noise; its sd stays near 0.1 to 0.2 (regime drift). Expect roughly 0.15, 0.17, 0.17 and 0.15.

**Derive.** Normal equations: $(Z^\top Z + \lambda n I) b = Z^\top y$ with $Z^\top Z = n \begin{pmatrix} 1 & 1 \\ 1 & 1 \end{pmatrix}$ and
$Z^\top y = n (c, c)^\top$. Divide by $n$: $(1+\lambda) b_1 + b_2 = c$ and $b_1 + (1+\lambda) b_2 = c$. Subtract: $\lambda(b_1 - b_2) = 0$,
so $b_1 = b_2$; then $(2 + \lambda) b_1 = c$. Single feature: $(1 + \lambda) b = c$. Total $2c/(2+\lambda) > c/(1+\lambda)$ since
$2(1+\lambda) > 2 + \lambda$. A duplicated feature escapes part of its tax: a stack of near-copies is less shrunk than it looks, which is
a reason to drop copies rather than let ridge "handle" them.

**Code.** Sketch:

```python
def along(X, y, v, lam):
    v = v / np.linalg.norm(v)
    p = X @ v                                    # the data along v
    var = p.var(); w_ols = np.mean(p * y) / var  # Cov/Var, both centred
    return var, w_ols, var / (var + lam)
```

For eigenvectors `l, U = np.linalg.eigh(np.cov(X.T))`, the ridge solution is `sum(along(X, y, U[:, k], lam)[1] * along(...)[2] * U[:, k])`
over `k`, which equals `ridge_from_stats(X.T @ X, X.T @ y, len(y), lam)` up to the $n$ vs $n-1$ convention in `np.cov`.

</details>

## 8. Takeaway

**When two features say the same thing, read their sum, never their split, and judge the pair by its path across folds and its
marginal error change.** Least squares will spend any weight to buy any training gain; ridge prices the weight, which only matters
along directions the data cannot support. Keep $\lambda$ chosen by leave-one-day-out, features standardised, and drop a feature whose
entry makes an earlier one swing.

Next card: **D12**, the judge's metrics and their error bars: cent error at $h$, fraction of the move captured, tick crossings, and why
the fold spread and HAC errors replace the formula standard error.
