# L001 · Is it significant? Standard errors when observations are not independent

Subjects: **statistics** (inference, clustered standard errors, bootstrap), **coding** (numpy vectorisation), **MM science** (markouts).
Quick test: `learning/L001_significance.py` (runs in 1 s on `reports/takers/fills.parquet`). Date: 2026-11-19.

## 1. Where this sits in the project

The taker study (D-055) said the top follower wallet earns about 1.6 ¢ per fill at 60 s and the result is "significant". The maker study
(D-045) ranked wallets by an interval. Every claim of an edge in this project is a mean plus an error bar. If the error bar is wrong, the
claim is wrong, and we would trade on noise.

## 2. Intuition

A mean is reliable when it averages many **independent** pieces of evidence. Fills are not independent. Two fills of the same wallet in
the same 15-minute window, five seconds apart, share 55 of their 60 seconds of future price path: if BTC jumps in that minute, both
markouts jump together. Thirty fills in one window are closer to one piece of evidence than to thirty. Count them as thirty and the
error bar comes out too small, and everything looks significant.

## 3. The maths

The mean of $n$ observations is $\bar y = \frac{1}{n}\sum_i y_i$. Its variance is the sum of all variances and all covariances:

$$\text{Var}(\bar y) = \frac{1}{n^2}\Big[\sum_i \text{Var}(y_i) + \sum_{i \ne j} \text{Cov}(y_i, y_j)\Big]$$

**Independent case.** All covariances are zero and $\text{Var}(y_i) = \sigma^2$:

$$\text{Var}(\bar y) = \frac{\sigma^2}{n}, \qquad \text{SE} = \frac{\sigma}{\sqrt n}$$

**Clustered case.** $G$ clusters (markets) of $m$ observations each, $n = Gm$. Inside a cluster every pair has correlation $\rho$, across
clusters zero. Each cluster contributes $m(m-1)$ ordered pairs with covariance $\rho\sigma^2$:

$$\text{Var}(\bar y) = \frac{1}{n^2}\Big[n\sigma^2 + G\,m(m-1)\rho\sigma^2\Big] = \frac{\sigma^2}{n}\Big[1 + (m-1)\rho\Big]$$

The bracket is the **design effect** (Kish). The data behave like $n_{\text{eff}} = n / [1 + (m-1)\rho]$ independent observations.
The key point: a tiny $\rho$ still destroys you when $m$ is large. With $\rho = 0.03$ and $m = 740$ the design effect is about 23.

**Estimating it without knowing $\rho$.** The cluster-robust variance sums the residuals $e_i = y_i - \bar y$ inside each cluster first,
then squares:

$$\widehat{\text{Var}}(\bar y) = \frac{1}{n^2}\sum_{g=1}^{G}\Big(\sum_{i \in g} e_i\Big)^2$$

Expanding the square gives every within-cluster product $e_i e_j$, which estimates exactly the within-cluster covariances; products
across clusters never appear, which is the assumption "independent across clusters". Multiply by $G/(G-1)$ for small $G$.

**Significance.** The $t$-statistic is signal over noise:

$$t = \frac{\bar y}{\text{SE}}$$

If the true mean is zero, the central limit theorem makes $t$ approximately standard normal when the number of **clusters** is large, so
$\lvert t \rvert > 1.96$ happens only 5 % of the time by chance: that is "significant at 5 %". With few clusters use the $t$-distribution with
$G - 1$ degrees of freedom: with 13 days the cut-off is 2.18, not 1.96.

**Bootstrap version.** Resample whole markets with replacement, recompute the mean each time, read the 2.5 % and 97.5 % percentiles.
Resampling whole clusters keeps the within-cluster dependence inside every resample, so the spread of the resampled means is honest.

## 4. The code

`learning/L001_significance.py`, the cluster-robust SE in five lines:

```python
def se_cluster(y, g):
    e = y - y.mean()                                  # residuals
    _, inv = np.unique(g, return_inverse=True)        # market id -> 0..G-1
    sums = np.bincount(inv, weights=e)                # sum of residuals per market, one C loop, no Python loop
    G = sums.size
    return np.sqrt((sums ** 2).sum()) / len(y) * np.sqrt(G / (G - 1))
```

- `np.unique(..., return_inverse=True)` turns string labels into integers 0 … G−1. It is the standard trick before any group operation in numpy.
- `np.bincount(inv, weights=e)` adds `e[i]` into bucket `inv[i]`: a group-by-sum in one vectorised call. In polars the same line is
  `df.group_by("g").agg(pl.col("e").sum())`.

The bootstrap in `src/polymm/takers/wallets.py` (`_boot`), vectorised over 1 000 resamples at once:

```python
w = rng.poisson(1.0, size=(B, num.size))   # B worlds x G markets: how many times each market is drawn
r = (w @ num) / (w @ den)                  # per world: sum of markouts / number of fills, one matrix product
```

- Drawing each market a Poisson(1) number of times approximates "draw G markets with replacement" (each market is drawn on average once,
  sometimes 0, 2, 3 times), and it turns the whole bootstrap into a single matrix product instead of a Python loop of 1 000 iterations.
- `num` holds the per-market **sum** and `den` the per-market **count**, so the ratio is a properly weighted mean in every world.

## 5. Quick test on our data

Per-fill taker markout at 60 s, unweighted mean per fill (the study's headline numbers are size-weighted, so they differ).

| | n | clusters | mean ¢ | SE | t |
|---|---|---|---|---|---|
| top follower, naive | 32 604 fills | | 1.57 | 0.089 | 17.6 |
| top follower, by market | | 1 133 markets | 1.57 | 0.107 | 14.7 |
| top follower, by day | | 13 days | 1.57 | 0.140 | 11.2 |
| whole market, naive | 869 803 fills | | 0.29 | 0.019 | 15.0 |
| whole market, by market | | 1 170 markets | 0.29 | 0.100 | 2.9 |

Bootstrap by market for the top follower: 95 % interval 1.36 to 1.77 ¢. Its design effect is 1.44, implied $\rho \approx 0.016$ with
$m \approx 29$ fills per market. The whole market has a design effect of 27: about 740 fills per market, so the same small correlation
multiplies the variance by 27 and the standard error by 5.

## 6. How to read it, and the common mistake

- The follower's edge survives every version: $t > 11$ even with only 13 day-clusters. That claim is safe.
- The whole-market number goes from "overwhelming" ($t = 15$) to "barely" ($t = 2.9$) once the dependence is counted. A paper or a
  backtest that reports per-fill $t$-stats on market data is almost always overstating its evidence by this factor.
- **Cluster at the level where the shocks are shared.** Fills share a market's price path, so cluster by market at least. If whole days
  share a regime (a volatile day lifts every markout), cluster by day, and accept the wide interval: 13 days is 13 pieces of evidence.
- The common mistake is to pick the clustering that gives the smallest error bar. Pick it before looking, from how the data are generated.

## 7. Drills

Answer in the chat. Answers are at the bottom, folded.

1. **Predict.** A market has $m = 50$ fills per window and within-window correlation $\rho = 0.1$. By what factor is the naive standard
   error too small?
2. **Derive.** Clusters have unequal sizes $m_g$, with $n = \sum_g m_g$. Show that $\text{Var}(\bar y) = \frac{\sigma^2}{n}\big[1 + (m^* - 1)\rho\big]$
   with $m^* = \sum_g m_g^2 / n$. Which clusters dominate $m^*$, and what does that mean for a wallet that trades a lot in a few markets?
3. **Code.** Without looking at section 4, write `se_cluster` in polars instead of numpy (group by the cluster, sum the residuals, square,
   sum). Put it in `learning/drills/D001.py`, run it on the top follower, and check that it prints 0.1067.

<details>
<summary>Answers</summary>

1. $\sqrt{1 + 49 \cdot 0.1} = \sqrt{5.9} \approx 2.4$. The true SE is 2.4 times the naive one, so a naive $t$ of 4 is really about 1.6.
2. Each cluster gives $m_g\sigma^2$ from variances and $m_g(m_g - 1)\rho\sigma^2$ from covariances. Summing and dividing by $n^2$:
   $\frac{\sigma^2}{n^2}\big[n + \rho\sum_g m_g(m_g - 1)\big] = \frac{\sigma^2}{n}\big[1 + \rho(\sum_g m_g^2/n - 1)\big]$. $m^*$ is
   a size-weighted average cluster size, dominated by the **largest** clusters. A wallet with most of its fills in a few busy markets has a
   large $m^*$ and much less evidence than its fill count suggests.
3. `e = df.with_columns((pl.col("y") - pl.col("y").mean()).alias("e"))`, then
   `s = e.group_by("g").agg(pl.col("e").sum())["e"]`, then `se = (s ** 2).sum() ** 0.5 / n * (G / (G - 1)) ** 0.5`.

</details>

## 8. Takeaway

**Rule:** before any significance claim, ask "what is one independent piece of evidence here?" Count those, not rows. Cluster the
standard error at that level, or bootstrap whole clusters.

**Next in this thread (L00x):** multiple testing. We ranked 1 230 wallets; at 5 % about 60 of them look significant by luck alone.
How to correct for that, and why the persistence test across halves of the data (D-055) is the stronger answer.
