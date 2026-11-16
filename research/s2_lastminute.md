# S2 side test · Does the book misprice the last two minutes of a BTC 15m window?

A side test of S2 (`research/s2_settlement.md`, D-049). Earlier stages found BTC 15m minutes 12–14 "unquotable" and saw our old fair value lose near expiry. S2 showed why a naive model must lose there: the market settles on a 60-second TWAP of Chainlink, not on the price at the end. A quoter using the point-price law gets the token's sensitivity wrong by 2–4× in the last minute.

This test asks the next question: **does the Polymarket book make that mistake, and could we profit from it?**

Data: 2026-11-13 21:07 → 11-16 00:00 UTC, **201 resolved windows**, the last 120 s of each (weekend only; the 11-16 grid did not exist yet).
Command: `python -m polymm.feeds.s2_lastminute --days 2026-11-13,2026-11-14,2026-11-15` (≈ 15 s, ~1 GB peak).
Tables: `research/s2_lastminute/tables.md` and `*.csv`. Code: `src/polymm/feeds/s2_lastminute.py`. Tests: `tests/test_s2_lastminute.py`.

## 1 · Verdict

**No edge here.** The book already prices the TWAP rule, it forecasts the outcome at least as well as our TWAP-aware fair value, and a taker rule built on the gap loses after fees.

1. **The book is not a point-price quoter.** A fair value that assumes settlement on the price at $T$ sits **8–23 ¢** (RMS) from the mid in the last minute, and its Brier score is significantly worse than the mid's in every bin up to 63 s. The TWAP-aware fair value sits **1–4 ¢** from the mid. Whoever sets the book knows the averaging rule.
2. **Our TWAP fair value does not beat the book.** The mid's Brier score is equal or better in every bin, and significantly better 11–30 s before the end. In windows where the two forecasts really differ, ours is the better one only 13–31 % of the time. The gaps we see are mostly *our* model's error.
3. **The book barely moves toward us.** Regressing the mid's change over $h$ seconds on the gap gives a slope of 0.02 ± 0.01 with Chainlink as "now", and 0.06 ± 0.02 with the venue composite, at $h = 1$ s. Neither grows by 5 s. The composite's small slope is S1's venue lead (the book follows a perp move with a ~400 ms half-life), not the TWAP structure.
4. **Nothing is capturable after fees.** On our receive clock with a 25 ms order path, in the last 63 s (where the TWAP rule matters most) every variant has a negative point estimate:
   - **−0.5 to −5 ¢ per trade** at the outcome;
   - between **−1.9 and +0.3 ¢** at the mid 5 s later, never significantly positive.

   Over the full 120 s, a trade on every second the gap exceeds the fee loses **0.6–1.7 ¢ per trade at the 5 s mid**. The interval excludes zero in 9 of 10 variants. That is roughly the fee plus half the spread: the book does not move our way.
5. **The one positive-looking cell is luck** (§5.3): about 21 cheap-tail entries at ~30 ¢ placed 120 s before the end, one of ~60 variants tested, with a 5 s markout of zero.

## 2 · Method

### 2.1 The fair value

The Up token pays if $\mathrm{TWAP}_{60}(T) \ge K$, where $K$ = `priceToBeat` and the TWAP is the equal-weight mean of Chainlink's 1 s prints over $[T-62,\,T-3]$ (S2 §3). Suppose the Chainlink seconds up to $k$ are known and $X$ is our estimate of Chainlink "now". With $n_f$ averaged seconds still unknown:

$$
F = \frac{1}{60}\Big(\sum_{s \le k,\ s \in [T-62,\,T-3]} \mathrm{CL}_s + n_f\,X\Big),
\qquad
p = \Phi\!\left(\frac{10^4 \ln(F/K)}{\sqrt{\sigma^2\,\tau_{\mathrm{eff}}(T-k) + 0.1^2}}\right)
$$

- $\tau_{\mathrm{eff}}$ is S2's effective variance time: $n_f(n_f+1)(2n_f+1)/(6\cdot 3600)$ plus the seconds before the window opens.
- $\sigma^2$ is in bp² per second, from 1-minute Chainlink changes over the trailing hour (known at $t$).
- The 0.1 bp floor is the convention's own ambiguity (the window ends 2 or 3 s before the label, S2 §4). Without it, $p$ would be a hard step 3 s before the end.

There are two choices of $X$:
- **`p_cl`:** Chainlink's last print.
- **`p_comp`:** the venue composite (Binance perp, OKX, Bybit) moved to Chainlink's level with a trailing 15-minute median basis. Its unknown seconds are counted from "now", not from $k$.

The comparison is the **point-price fair value** a naive quoter uses, `p_naive`: $\Phi\big(10^4\ln(\mathrm{CL}_t/K)/(\sigma\sqrt{m})\big)$, with $m = T - t$.

### 2.2 Two clocks

- **Gap and convergence are on venue time** (D-046). Every Chainlink second counts as known at its own second, and the book is as-of its exchange stamp. This is the fair-value view with the least delay we could ever have.
- **The money test is on our receive clock** (D-044). At each 100 ms step $t$ in the last 120 s:
  - we know only the Chainlink prints received by $t$ (they arrive ~1.2 s after their second, S2 §2.1), the venue quotes received by $t$, and the book received by $t$;
  - an order sent at $t$ reaches Polymarket 25 ms later (D-031);
  - it meets the book we would see 25 + 12 ms after $t$ (12 ms = the Polymarket feed's p50 lag on the VPS).

  A 100 ms and a 300 ms order path are shown as sensitivities.

### 2.3 The taker rule

- **Signal:** buy Up when $p - \text{ask} - \text{fee}(\text{ask}) > \theta$. Sell Up when $\text{bid} - p - \text{fee}(\text{bid}) > \theta$.
- **Order:** a marketable limit at the price we saw. It fills at the arriving book's price only if that price is no worse.
- **Size:** 1 share. Top-of-book size is not in the `tob` events, so **capacity is unknown**.
- **Fee:** $\text{fee}(P) = 0.07\,P(1-P)$ per share. That is the Crypto taker rate on docs.polymarket.com/trading/fees (read 2026-11-16), the same 0.07 that `btc_15m`'s own Gamma `fee_rate` shows and that the simulator uses (`markouts.fills.fee_table`). The tiered taker-rebate programme is ignored, which is pessimistic for a large taker and irrelevant at our size.
- **Policies:**
  - `first`: the first signal per window;
  - `per_s`: at most one per second;
  - the `_m63` variants keep only signals in the last 63 s, where $\tau_{\mathrm{eff}}$ differs most from $m$ (20 s vs 63 s at $m = 63$, 1.9 s vs 30 s at $m = 30$).
- **Valuation:**
  - at the realised outcome (`finalPrice` ≥ `priceToBeat`): long $1 - P$, short $P - 1$, minus the fee;
  - at the mid 5 s after the fill (a short-horizon markout).
- **Intervals:** 95 % bootstrap, resampling **windows**. Trades in one window share an outcome, so they are not independent.

**The sample.** Quiet books are kept. In the last two minutes a decided market (bid 0.1 ¢ / ask 0.2 ¢, or 99.8 / 99.9 ¢) can go a minute without a change. The `tob` event fires on every change, so a quiet book is a real book. A first version dropped books older than 5 s; it kept only the undecided half of the sample and overstated every gap. Rows with a spread ≥ 50 ¢ (an empty side) are dropped. That leaves 23 987 window-seconds on venue time and 241 199 receive-clock steps.

## 3 · The gap

### By seconds to the end (venue time, 201 windows)

| $m$ (s) | RMS gap, TWAP-aware `p_cl` | `p_comp` | RMS gap, point-price | mean gap `p_cl` | median spread | `p_cl` outside the quote by more than the fee |
|---|---|---|---|---|---|---|
| 1–3 | 1.3 ¢ | 1.3 ¢ | **22.8 ¢** | −0.06 ¢ | 0.1 ¢ | 0.3 % |
| 4–10 | 1.1 | 1.0 | **19.9** | −0.03 | 0.1 | 1.0 % |
| 11–30 | 2.5 | 2.3 | **13.7** | −0.09 | 0.1 | 6.2 % |
| 31–63 | 3.8 | 3.8 | **10.7** | −0.30 | 0.1 | 23 % |
| 64–120 | 5.2 | 5.3 | 7.7 | −0.30 | 1.0 | 53 % |

![Gap by m](s2_lastminute/gap_by_m.png)

**By moneyness** $|\ln F - \ln K|/(\sigma\sqrt{\tau_{\mathrm{eff}}})$:
- **Near the strike** ($< 1$): the TWAP-aware fair value disagrees with the mid by **10 ¢ RMS** and sits ~1.2 ¢ below it on average. It is outside the quote by more than the fee 77–93 % of the time.
- **Nearly decided** ($> 4$): the gap is 0.4 ¢.
- Only 13 % of the last-two-minutes seconds are near the strike.

### Brier score: who forecasts the outcome better

Brier = mean of $(\text{forecast} - \text{outcome})^2$. The table shows our fair value's Brier minus the mid's, averaged over windows. Positive means the book is better.

| $m$ (s) | `p_cl` − mid | 95 % CI | point-price − mid | 95 % CI | `p_cl` better, in windows that differ |
|---|---|---|---|---|---|
| 1–3 | +0.0004 | −0.0000 … +0.0013 | **+0.054** | +0.028 … +0.083 | 0 of 1 |
| 4–10 | +0.0001 | −0.0001 … +0.0005 | **+0.042** | +0.023 … +0.065 | 2 of 3 |
| 11–30 | **+0.0011** | +0.0004 … +0.0020 | **+0.020** | +0.013 … +0.029 | 19 % of 16 |
| 31–63 | +0.0021 | −0.0007 … +0.0048 | **+0.009** | +0.002 … +0.016 | 30 % of 61 |
| 64–120 | +0.0014 | −0.0030 … +0.0056 | +0.003 | −0.004 … +0.008 | 31 % of 106 |

The two findings come straight from this table:
- **The book is far better than a point-price quoter** inside the last minute: significant in every bin up to 63 s.
- **The book is at least as good as our TWAP-aware model**, and significantly better 11–30 s before the end.

## 4 · Convergence

OLS of the mid's change over $h$ seconds on the gap at $t$ (both in ¢), with SEs clustered by window. 201 windows, ~23 000 window-seconds:

$$
\mathrm{mid}_{t+h} - \mathrm{mid}_t = a + b\,(p_t - \mathrm{mid}_t) + \varepsilon
$$

| $h$ | $b$ for `p_cl` | $b$ for `p_comp` | $b$ for point-price | `p_cl` and point-price together |
|---|---|---|---|---|
| 1 s | 0.021 ± 0.010 | **0.063 ± 0.016** | 0.003 ± 0.002 | 0.024 / −0.002 |
| 2 s | 0.031 ± 0.018 | 0.075 ± 0.022 | 0.005 ± 0.004 | 0.033 / −0.002 |
| 5 s | 0.037 ± 0.041 | 0.082 ± 0.044 | 0.010 ± 0.011 | 0.034 / 0.002 |

**How to read it.** If the book were lagging a fair value that is right, $b$ would rise toward 1 as $h$ grows. It doesn't: the book closes 2–8 % of the gap and no more, and $R^2 \le 0.015$.
- The composite version's 6 % within 1 s is the S1 effect: venues lead the book by a few hundred ms. It has nothing to do with the TWAP.
- The point-price gap has slope 0, and adds nothing next to the TWAP-aware gap. The book never drifts toward the naive value.

![Convergence and money](s2_lastminute/convergence_money.png)

## 5 · Money (receive clock, after fees, 1 share per trade)

### 5.1 The last 63 s, where the TWAP rule matters

| fair value | policy | θ | trades (windows) | edge we saw | P&L at the mid 5 s later, per trade | 95 % CI | P&L at the outcome, per trade | 95 % CI |
|---|---|---|---|---|---|---|---|---|
| `p_cl` | every second | 0 ¢ | 1 987 (93) | 5.8 ¢ | −0.91 ¢ | −1.77 … −0.04 | −1.83 ¢ | −5.2 … +1.7 |
| `p_cl` | every second | 2 ¢ | 1 310 (61) | 8.8 ¢ | −1.37 | −2.74 … +0.09 | −2.85 | −8.2 … +2.5 |
| `p_comp` | every second | 0 ¢ | 1 888 (93) | 4.2 ¢ | −0.78 | −1.65 … +0.18 | −2.21 | −6.8 … +2.6 |
| `p_comp` | every second | 2 ¢ | 1 109 (56) | 7.0 ¢ | −1.09 | −2.29 … +0.13 | −3.34 | −10.3 … +4.0 |
| `p_cl` | first per window | 0 ¢ | 90 (90) | 4.4 ¢ | −0.23 | −1.82 … +1.45 | −4.60 | −10.0 … +1.0 |
| `p_comp` | first per window | 0 ¢ | 90 (90) | 3.7 ¢ | −0.32 | −2.00 … +1.47 | −2.06 | −7.2 … +3.3 |

The "edge we saw" is our fair value against the quote after the fee: 4–9 ¢ a trade on paper. What we actually get is −1 to −3 ¢. The gap is not the book's mistake.

Where the per-second trades sit (θ = 2 ¢, `p_cl`): 11–30 s before the end they lose **5.4 ¢ a trade at the outcome** (210 trades, 21 windows); 31–63 s before, 2.3 ¢. Exactly where the TWAP rule should have helped most, betting against the book loses most.

### 5.2 The whole 120 s, every second

| fair value | θ | trades (windows) | at the mid 5 s later, per trade | 95 % CI | at the outcome, per trade | 95 % CI |
|---|---|---|---|---|---|---|
| `p_cl` | 0 ¢ | 8 423 (163) | **−0.97 ¢** | −1.29 … −0.67 | −0.38 ¢ | −3.4 … +2.8 |
| `p_cl` | 2 ¢ | 4 665 (103) | **−1.40** | −1.96 … −0.83 | −0.06 | −4.9 … +4.9 |
| `p_comp` | 0 ¢ | 8 159 (163) | **−0.70** | −1.02 … −0.37 | −0.07 | −3.9 … +3.9 |
| `p_comp` | 2 ¢ | 4 279 (100) | **−0.81** | −1.37 … −0.24 | +1.12 | −5.5 … +8.0 |

- **The 5 s markout is negative, with the interval excluding zero in 9 of 10 rows** (all shown here): about the 0.5–0.8 ¢ fee plus half a spread, so the gross markout is ~0.
- **At the outcome, ±5 ¢ per trade:** too wide to tell from zero, centred on zero.
- **Latency doesn't change it.** At 100 ms and 300 ms the fill rate falls from 90–97 % to 64–92 %, and the per-trade numbers move by a few tenths of a cent (`money.csv`).

### 5.3 The one positive cell, and why it is not an edge

`first` with `p_comp` at θ = 1 and 3 ¢ shows **+8 and +11 ¢ per trade at the outcome**, with intervals just above zero. It is not an edge:
- **It isn't a last-minute effect.** The median trade is placed at $m = 120$ s, the first step of the test range, where $\tau_{\mathrm{eff}}$ (77 s) is close to $m$. The same rule limited to the last 63 s loses (§5.1).
- **The 5 s markout is +0.1 to +0.9 ¢,** with intervals spanning zero. The gain is from holding a 1-share directional position for two minutes.
- **It comes from about 21 cheap-tail buys** at a cost of 20–40 ¢ that won more often than the fair value said: +21 ¢ each on 21 trades, versus a standard error of ~10 ¢ per trade at that price.
- **θ = 2 ¢, between the two, is not significant,** and the cell is one of ~60 variants. At a 5 % level, about three false positives are expected.

## 6 · Why the gaps are ours, not the book's

Three things the book has that our fair value does not (not tested here; listed for the record):
1. **Faster data.** Chainlink reaches us ~1.2 s after its second (S2 §2.1); the book's makers price off the venues directly. The receive-clock `p_cl` is 1–2 s stale against them.
2. **A better σ.** Ours is the trailing hour of 1-minute Chainlink changes. S2 §4 found it lags when volatility changes within the window (variance ratio 1.3–1.6 at 2–15 min).
3. **Flow.** Takers sweeping the book carry information about the next seconds. The book updates on it; a model of the price alone doesn't.

## 7 · Limits

- **201 windows, one weekend** (2.1 days). No weekday or macro-print window. The convergence and Brier tables are what to rerun on weekdays (one command, 15 s).
- **Capacity unknown.** The `tob` events carry no sizes, so every trade is 1 share. Even a positive per-share result could not be scaled from this data.
- **The receive clock is the VPS's.** The VPS is geoblocked for trading (memory: Polymarket geoblock). An engine elsewhere has a different feed and order path; the 100 / 300 ms sensitivities say this changes little here.
- **Our σ is one choice** (trailing hour). A better σ forecast is parked (A1.3). It could narrow the near-the-strike gap, but the Brier table says the book is already there.
- **Variants tested:** 2 fair values × 4 policies × 5 thresholds at 25 ms, plus 16 latency variants. Read any single "significant" cell with that in mind.

## 8 · Skill note (CLAUDE.md §7, skills 3 and 5)

**Before calling a gap mispricing, ask who is better calibrated.** A desk tests a model's disagreement with the market in three steps:
1. **Does the market move toward the model?** This is the convergence slope $b$; it should rise with $h$.
2. **Is the model a better forecaster of the payoff?** Use a proper scoring rule (Brier, log score), with uncertainty from resampling the independent units (here windows).
3. **Does a rule that trades the gap make money on the clock you can actually trade on, after fees and with a realistic fill?**

Here every step says the market knows the averaging rule.

The common mistake is the "edge we saw" column in §5: 4–9 ¢ a trade on paper, −1 to −3 ¢ realised. That is model error showing up as apparent opportunity, the same adverse selection the master decomposition's term ② measures. The fill happens exactly when our model is most wrong relative to the book.

A useful by-product for the quoting engine: near expiry, **the book mid is a better fair value than our model.** Any quoting or cancel rule for the last minute should anchor on the book (or on the venue composite's lead over it, S1), not on our model's value.
