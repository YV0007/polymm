# L002 · Walk-forward by day: how the judge avoids grading itself on the answers

Subjects: **ML** (validation, leakage, overfitting), **statistics** (dependent observations, again), **coding** (window sums with `cumsum` + `searchsorted`, the shuffled-target check).
Quick test: `learning/L002_walk_forward.py` (6 s on `reports/takers/fills.parquet`; output saved in `L002_walk_forward.out`). Date: 2026-11-19.
Harness item: **D10** of the judge (Notion, Phase 1).

## 1. Where this sits in the project

The harness fits fair-value models; the judge scores them. A score is worth something only if the model could not have seen the
answer. In our data the answer leaks in three ways a textbook split ignores: targets overlap in time, days differ in regime, and the last
minute of a 15-minute market is a different world. D10 closes them: split by **day**, walk **forward**, **embargo** one horizon at every
cut, score **jump days** and the **last minute** apart. Get this wrong and every later card grades noise.

## 2. Intuition

A model is a student, the judge is the exam. If the exam questions were in the homework, the grade says nothing about the student.

Our homework and exam are fills in time. Two fills in the same market one second apart have 60 s targets that share 59 s of the same
future: if BTC jumps in that minute, both targets jump together. Put one in training and one in test, by a random split, and the model can
"predict" the test target by remembering its neighbour. It did not learn anything about BTC; it was shown the answer. The quick test makes
this concrete: a model that does nothing but copy the nearest training fill's target scores $R^2 = +0.16$ under a random split, and exactly
$0$ when the targets are shuffled, and exactly the fallback score when training stops at yesterday midnight. Same model, three verdicts;
only the split changed.

The fix is to split the way reality splits: the model sees the past, is scored on the future, and a gap of one target horizon separates
the two. Then two more rules, because an average hides what we care about most: jump days (where market makers lose, D-056) and the last
minute before expiry (where the target is four times as wide) get their own score.

## 3. The maths

**What a validation score estimates.** We want the error of $\hat f$ on future data, $\mathbb E[(y - \hat f(x))^2]$. A test set
estimates it by the average squared error over its rows. The estimate is honest only if (a) the test set comes from the distribution we
will trade in and (b) test targets are independent of training targets given the features. Random row splits break (b); ignoring regime
breaks (a).

**Why targets overlap.** With mid increments $\Delta m$, the 60 s target of a fill at $t$ is $y_t = \sum_{k=1}^{60}\Delta m_{t+k}$ (plus a
fill-specific term, the half spread, that does not overlap). For two fills $s$ seconds apart with $s < 60$ and i.i.d. increments,

$$\text{Cov}(y_t, y_{t+s}) = (60 - s)\,\sigma_\Delta^2, \qquad \rho(s) = \frac{60 - s}{60}\cdot\frac{\text{Var(shared)}}{\text{Var}(y)}$$

The first factor is the overlap, the second how much of the target is shared path rather than fill-specific noise. Measured:
$\rho = 0.395$ at gaps under 1 s, $0.08$ at 1–5 s, about $0$ beyond 15 s. Faster than $1 - s/60$ because the fill-specific part is large
and because fills within a second are often the same sweep.

**How much a leak is worth.** Write $y = c + e$ with $c$ the shared component, $\text{Var}(c) = \rho\sigma^2$, $\text{Var}(e) = (1-\rho)\sigma^2$.
A test fill's $k$ training neighbours give $\bar y_{nb} = c + \bar e$, so

$$\text{Var}(\bar y_{nb}) = \rho\sigma^2 + \frac{(1-\rho)\sigma^2}{k}, \qquad \text{Cov}(y, \bar y_{nb}) = \rho\sigma^2$$

The best linear predictor $\hat y = \beta\,\bar y_{nb}$ has $\beta = \text{Cov}/\text{Var}$ and

$$R^2_{\text{leak}} = \frac{\text{Cov}^2}{\text{Var}(\bar y_{nb})\,\sigma^2} = \frac{\rho^2}{\rho + (1-\rho)/k}$$

One neighbour: $R^2 = \rho^2 = 0.156$; many: $R^2 \to \rho$. The quick test measured $+0.157$. The leak is a property of the split, not
of the model, and its size follows from $\rho$.

**The three rules, formally.** Let $H$ be the longest target horizon (60 s).

1. *Walk-forward by day:* for each day $d$, fit on $\{i : \text{day}_i < d\}$, score on $\{i : \text{day}_i = d\}$. One score per day;
   D14 counts days ("beats the baseline on $\ge 10$ of 13"), so days are the unit of evidence, as clusters were in L001.
2. *Embargo:* at any cut $t_c$, drop training rows with $t_i > t_c - H$. Every training target then ends before the first test fill:
   $\text{Cov} = 0$ by construction, whatever $\rho(s)$ is. The rule follows from $H$, not from a measurement.
3. *Score apart:* jump days vs calm days, last 60 s vs the rest. An average weighted by counts gives rare, expensive fills no weight.

**When this breaks.** 13 days give 10 scores, and days are not independent (regimes last days), so the fold spread understates the error.
That is the HAC card later in this thread.

## 4. The code

The honest split is one line of polars, and the test for a leak is one shuffle. From `learning/L002_walk_forward.py`:

```python
for d in days[3:]:
    tr, te = f.filter(pl.col("date") < d), f.filter(pl.col("date") == d)   # the past, then one day of future
```

```python
f_sh = f.with_columns(pl.Series("tM60", rng.permutation(f["tM60"].to_numpy())))   # same features, targets shuffled
```

After the permutation there is no pattern left to learn, so any score above zero can only come from the split showing the model test
targets. The neighbour model fell from $+0.157$ to $-0.001$: the shuffle found the leak.

The window mean that powers the neighbour model is a reusable idiom:

```python
cs_y, cs_w = np.concatenate([[0.0], np.cumsum(y * w)]), np.concatenate([[0.0], np.cumsum(w)])
i0, i1 = np.searchsorted(key, key + lo_ms, "left"), np.searchsorted(key, key + hi_ms, "right")
sum_y, cnt = cs_y[i1] - cs_y[i0] - y * w, cs_w[i1] - cs_w[i0] - w          # subtract self
```

Line 1: prefix sums of the weighted target and of the weights ($w = 1$ for training rows, $0$ for test rows, so test targets never
enter a sum). Line 2: for every row, the index range of rows with key in $[t + lo,\ t + hi]$; binary search on a sorted key, $O(n\log n)$,
no Python loop. Line 3: a window sum is a difference of prefix sums; subtracting the row's own term keeps it out of its own
neighbourhood. The key is `market_id · 10¹² + t_ms`, so a window never crosses markets. The same three lines give rolling volume, trade
counts or signed flow over any window.

The embargo is a filter on the training set, nothing more:

```python
tr0 = ff.filter(pl.col("t_exch_ms") < pl.col("cut"))            # no embargo
tr1 = ff.filter(pl.col("t_exch_ms") < pl.col("cut") - h_ms)     # embargo of one horizon
```

## 5. Quick test on our data

Target: $y = tM_{60}$, the 60 s mid change after a fill in cents, taker-signed. Features: BTC's 1 s pre-move and the minute to expiry.

**Autocorrelation of the target by gap between consecutive fills in the same market**

| gap | $\rho$ | n |
|---|---|---|
| 0–1 s | +0.395 | 631 547 |
| 1–5 s | +0.083 | 180 530 |
| 5–15 s | +0.030 | 45 990 |
| 15–60 s | −0.06 to −0.14 | 7 364 |
| beyond 60 s | ≈ 0 | 2 479 |

**Same model, three splits ($R^2$ on the 60 s target)**

| split | cell model | neighbour model |
|---|---|---|
| random 70/30 split of rows | +0.004 | **+0.157** |
| same split, target shuffled | −0.002 | −0.001 |
| walk-forward by day (mean of 10 days) | −0.011 | −0.011 |

Under walk-forward no earlier-day fill is within 1 s of a test fill, so the neighbour model collapses to the cell model, whose honest
score is slightly negative on 9 of 10 days: fitted on earlier days, it is worse than the day's own mean. A real result, not a bug.

**Embargo, split in time inside each of the 1 170 markets, scored on the first $H$ seconds after the cut**

| $H$ | test fills | $R^2$ no embargo | $R^2$ with embargo |
|---|---|---|---|
| 1 s | 6 483 | +0.043 | −0.000 |
| 5 s | 19 437 | −0.005 | −0.000 |
| 60 s | 128 092 | −0.020 | −0.000 |

**What the average hides**

- Fills after a $\ge 5$ bp 1 s move are 0.8–2.4 % of each day and carry 0.5–2.7 % of $\sum y^2$: a pooled $R^2$ is blind to them.
- $\text{sd}(tM_5)$ is 16.2 ¢ in the last minute, 11.6 ¢ in the minute before, 5.1 ¢ at 2–5 min, 4.1 ¢ beyond: the last minute has 16
  times the variance of the body of the market. The 60 s target does not exist there at all.

## 6. How to read it, and the common mistake

A desk reads a validation score with one question first: **could the model have seen this?** A random-split score on time-series data
is an upper bound, discarded. The shuffled-target run is the standard tripwire: one line, and a model above zero on shuffled targets is
leaking. Then the per-day scores, not the mean: 10 of 13 days beating the baseline is a result, a mean of +0.01 is not.

The embargo table next to the autocorrelation table says the leak is gone by five seconds, so 60 s looks like overkill. It is not: the
horizon-length embargo makes the covariance zero by construction in every regime; a measured decay is a property of 13 particular days.

The common mistake has three forms: (1) `train_test_split(shuffle=True)` on fills, which hands the model its neighbours' futures;
(2) tuning a hyper-parameter on the walk-forward score, which turns the exam back into homework (the frozen judge, D14); (3) one pooled
number over the whole market life, so the last minute's 16 ¢ noise sets the score and the 14 minutes where we actually quote are invisible.

## 7. Drills

**Predict.** The autocorrelation of the 60 s target at gaps under 1 s is $\rho = 0.395$. Each test fill in a random split has exactly one
training neighbour within 1 s. What $R^2$ does the best shrunk neighbour predictor reach, and what would it reach with ten neighbours?

**Derive.** Starting from $y = c + e$ with $\text{Var}(c) = \rho\sigma^2$, show that the optimal shrinkage is
$\beta = \rho \big/ \big(\rho + (1-\rho)/k\big)$ and that $\beta \to 1$ as $k \to \infty$. Why is the unshrunk single-neighbour
predictor ($\beta = 1$, $k = 1$) worse than predicting the mean, and at what $\rho$ does it break even?

**Code.** Write `walk_forward(f, days, h_ms)` in `learning/drills/`: a generator over days that yields `(train, test)` polars frames,
training on all earlier days with an embargo of `h_ms` before the test day's first fill, and asserts inside the loop that
`train["t_exch_ms"].max() < test["t_exch_ms"].min() - h_ms`. Run it on `reports/takers/fills.parquet` and print the number of
training rows dropped by the embargo per day.

<details><summary>Answers</summary>

**Predict.** $R^2 = \rho^2/(\rho + (1-\rho)/k)$. With $k=1$: $0.395^2 = 0.156$ (measured $+0.157$). With $k=10$:
$0.156 / (0.395 + 0.0605) = 0.342$.

**Derive.** $\text{Var}(\bar y_{nb}) = \rho\sigma^2 + (1-\rho)\sigma^2/k$, $\text{Cov}(y,\bar y_{nb}) = \rho\sigma^2$, so
$\beta = \text{Cov}/\text{Var} = \rho/(\rho + (1-\rho)/k)$; as $k\to\infty$ the second term vanishes and $\beta \to 1$. Unshrunk with
$k=1$: $\hat y = y_{nb}$, error $= e - e_{nb}$, $\text{MSE} = 2(1-\rho)\sigma^2$, so $R^2 = 1 - 2(1-\rho) = 2\rho - 1$, negative for
$\rho < 0.5$ (at $\rho = 0.395$: $-0.21$; the first version of the quick test measured $-0.14$). Break-even at $\rho = 0.5$.

**Code.** Sketch:

```python
def walk_forward(f, days, h_ms):
    for d in days[1:]:
        te = f.filter(pl.col("date") == d)
        t0 = te["t_exch_ms"].min()
        tr_all = f.filter(pl.col("date") < d)
        tr = tr_all.filter(pl.col("t_exch_ms") < t0 - h_ms)
        assert tr["t_exch_ms"].max() < t0 - h_ms
        yield d, tr, te, tr_all.height - tr.height
```

On our data this drops zero rows on every day: a fill needs 60 s of market left to have a 60 s target, so the last target of a day ends
at midnight, and the next day's first fills come 76 s or more later. The day split already contains the embargo; the embargo matters for
cuts inside a day.

</details>

## 8. Takeaway

**When you see a score, ask what the model could have seen.** On time-series data: split by time, never by row; embargo one full target
horizon at every cut; run the shuffled-target tripwire once; read the per-day scores, and score the rare expensive regimes (jump days,
last minute) on their own lines. Next card in this thread: **D11, the three benchmarks** (zero, theo with S1 pass-through, Kalman): a score
means nothing until you know what beating "do nothing" is worth.
