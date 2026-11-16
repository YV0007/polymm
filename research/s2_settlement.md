# S2 · The settlement price: what Chainlink is, how the TWAP is built, how uncertain it is near the end

Nowcast A1.1, stage S2 → goals G3 (settlement reproduction) and G4 (settlement forecast). Decision D-049.
Data: oracle streams 2026-11-13 21:07 → 11-16 00:00 UTC (183 168 seconds) and **202 resolved BTC 15m windows** (203 with a start price) with Gamma's `priceToBeat` / `finalPrice`. Weekend only, like S1.
Command: `polymm-feeds s2 --days 2026-11-13,2026-11-14,2026-11-15` (≈ 40 s). Tables: `research/s2/tables.md` and `research/s2/*.csv`.

**Status: measured, waiting for our review together.** Nothing in S3 starts until the points in §7 are covered.

## 1 · The answer in six lines

1. **The settlement value is a stream we already record.** `finalPrice` equals our recorded Chainlink TWAP60 value at the window's end second **exactly**: 0 bp error on all 202 windows. `priceToBeat` equals it at the start second, and window $k$'s end equals window $k+1$'s start in 202 of 202 pairs.
2. **The TWAP is an equal-weight mean of 60 Chainlink seconds that ends 2–3 s before its label.** It ends 3 s before in 57 % of prints and 2 s before in 31 %; 11 % match neither exactly. Rebuilt from our 1 s Chainlink prints, it reproduces `finalPrice` to a median of 0.001 bp and at most 0.8 bp. **Checkpoint 1 passes**: the rebuild is within 1 bp everywhere, not "a few bp".
3. **Chainlink is a 0.57 s delayed copy of the venues, mixed roughly equally.** Binance perp, Binance spot, Coinbase, Bybit and OKX each carry 15–23 % of its moves, and Hyperliquid none. Pyth tracks the same venues 0.26 s behind, so ~0.3 s ahead of Chainlink. RTDS prints Chainlink's identical values ~230 ms after PolyBolt.
4. **From the venues alone we can rebuild the settlement to ~0.2 bp.** The composite of perp, OKX and Bybit, moved to Chainlink's level and lag, matches `finalPrice` to a median of 0.19 bp and at most 1.3 bp. The nowcast can track the paying number without waiting for Chainlink.
5. **Checkpoint 2: the end-of-window variance law holds.** Its forecast error matches $\sigma\sqrt{\tau_{\mathrm{eff}}(m)}$ from 7 s to 5 min before the end, with variance ratios 0.9–1.5. In the last minute, the point-price law $\sigma\sqrt{m}$ overstates the variance by 3× at 60 s and 100× at 10 s.
6. **Chainlink's next second is ~45 % predictable** out of sample, from the venue composite's last change and its gap to Chainlink. Pyth alone gives 28–40 %; Chainlink's own last change, 5 %.

## 2 · What the oracles are

### 2.1 Prints

| Oracle | Seconds printed | Longest gap | Value changes | Reaches us after its second (p50 / p99) |
|---|---|---|---|---|
| Chainlink (PolyBolt) | 99.96 % | 36 s | 99 % of prints | 1.16 s / 2.0 s |
| Chainlink TWAP60 (PolyBolt) | 99.96 % | 36 s | 75 % of prints | 1.27 s / 2.1 s |
| Pyth (PolyBolt) | 99.96 % | 48 s | 95 % | 0.16 s / 0.18 s |
| Chainlink (RTDS) | 81 % | 1.8 h (our recorder) | identical values | 0.23 s after PolyBolt's |

Two things to read here:
- **Pyth reaches us a full second before Chainlink for the same second.** That is on our receive clock, where it matters for the engine (D-046 keeps it apart from the venue-time analysis).
- **The TWAP repeats its value in 25 % of seconds.** That is the 2-vs-3 s window from §3: when the end of the window does not move from one print to the next, the mean does not change either. It is an independent consistency check of the convention.

### 2.2 Lag and pass-through

For each oracle's change over second $(s-1, s]$, OLS on the venue composite's 200 ms changes over the previous 3 s:

$$
\Delta y_s = a + \sum_{j} b_j\,\Delta c_{(s-3 + 0.2j,\; s-3+0.2(j+1)]} + \varepsilon_s
$$

If the oracle were the composite delayed by $\ell$, the $b_j$ would form a 1 s wide plateau of height 1 centred at $\ell + 0.5$ s, so pass-through $= \sum_j b_j \cdot 0.2$ and the level lag $\ell =$ centre $- 0.5$ s. A synthetic oracle delayed 0.6 s is recovered to ±0.06 s (`tests/test_s2.py`).

| Oracle | Level lag behind the composite | Pass-through | R² |
|---|---|---|---|
| Chainlink (PolyBolt) | **0.57 s** | 0.93 | 0.80 |
| Chainlink (RTDS) | 0.58 s | 0.94 | 0.81 |
| Pyth | **0.26 s** | 0.95 | 0.89 |

![Oracle anatomy](s2/oracle_anatomy.png)

The kernel is not a sharp spike but a hump about 1.5 s wide: **Chainlink smooths**. A composite move is spread over roughly two of its prints. That is why its own 1 s changes are positively autocorrelated, and why σ is measured on 1-minute changes in §4.

S0 put Chainlink 0.8–1.0 s behind the perp on 100 ms changes. That number is the kernel's centre (1.07 s here) seen through a single bin; the level lag is the centre minus half a second.

### 2.3 What Chainlink is made of

Each venue's 200 ms changes are filtered through Chainlink's own kernel, so the timing is aligned. Then a non-negative regression of Chainlink's change on the six filtered series:

| Share of the oracle's moves | Binance perp | Binance spot | OKX | Bybit | Coinbase | Hyperliquid | R² |
|---|---|---|---|---|---|---|---|
| Chainlink | 0.22 | 0.23 | 0.15 | 0.18 | **0.22** | 0 | 0.81 |
| range over the 3 days | 0.22 | 0.23 | 0.13–0.18 | 0.17–0.20 | 0.18–0.25 | 0 | |
| Pyth | 0.25 | 0.29 | 0.15 | 0.19 | 0.12 | 0 | 0.90 |

The venues are ~0.9 correlated, so the shares are good to about ±0.05. What survives that error:
- **Chainlink weights Coinbase about as much as Binance**, about 4× Coinbase's share of price discovery in S1 (0.06). That fits an aggregator built from several exchanges, USD ones included.
- **Pyth leans more on Binance and less on Coinbase.**
- **Hyperliquid is in neither.**

Any single venue alone already explains 77–79 % of Chainlink's change; the mix adds 2–3 points. For the nowcast, **Chainlink ≈ a lagged, smoothed composite.** Which venues go in matters less than getting the lag and the smoothing right.

### 2.4 The level: USDT perps vs USD Chainlink

| Day | Composite − Chainlink, median | 5–95 % |
|---|---|---|
| 11-13 (evening) | +6.3 bp | 5.4 … 7.9 |
| 11-14 | +4.5 bp | 1.8 … 6.2 |
| 11-15 | +0.9 bp | −0.5 … 2.5 |

The gap is mostly USDT/USD, and it moved 5 bp over two days. Within a window it is nearly flat, which is why a trailing 15-minute median is enough for the rebuild in §3. That gap is exactly the question S3 answers; it is noted here, not decided.

## 3 · The TWAP convention (checkpoint 1)

For each published TWAP value at second $s$, which window of Chainlink seconds reproduces it exactly (< 0.005 bp)?

$$
\mathrm{TWAP}_s \stackrel{?}{=} \frac{1}{60}\sum_{k=s-d-59}^{s-d} \mathrm{CL}_k
$$

| $d$ (s) | 0 | 1 | 2 | **3** | 4 | 5–6 | none |
|---|---|---|---|---|---|---|---|
| exact match | 0.2 % | 0.3 % | **30.6 %** | **56.7 %** | 0.5 % | 0.3 % | 11.5 % |

$d$ switches between 2 and 3 independently from one second to the next: the next second repeats it 50 % of the time, with no hour pattern. **The reading:** Chainlink's TWAP is computed from its own sub-second reports, over a window ending about 2.6 s before the label. Our whole-second prints fall either side of that edge, and the 11.5 % with no exact match are seconds where the edge cuts through a print. The values are equal-weight; there is no volume or time weighting beyond one value per second.

Rebuilding the official prices, 405 boundary values (202 `finalPrice`s and 203 `priceToBeat`s):

| Rebuild | Median error | p95 | Max | Within 0.5 bp |
|---|---|---|---|---|
| our recorded TWAP stream at the boundary | **0** | 0 | 0 | 100 % |
| mean of our Chainlink prints, $d = 3$ | 0.001 bp | 0.21 | 0.82 | 99.5 % |
| 60/40 mix of $d = 3$ and $d = 2$ | 0.035 bp | 0.15 | **0.49** | 100 % |
| **venue composite only**, lagged 0.57 s, trailing basis | 0.19 bp | 0.72 | 1.28 | 88 % |
| Chainlink spot at the end second (no averaging) | 2.5 bp | 10.2 | **54** | 10 % |

![TWAP rebuild](s2/twap_rebuild.png)

The last row is what a quoter gets who assumes the market settles on the price at the end time: **2.5 bp off on a typical window, 54 bp on the worst.** At the sensitivities in §4, that is several cents of the probability in the last minute.

## 4 · How uncertain the settlement is near the end (checkpoint 2)

At $t = T - m$ the TWAP's window $[T-62,\,T-3]$ is partly in the past. With $n_f = \min(\max(m-3, 0), 60)$ future seconds left in it, the random-walk forecast and its variance are:

$$
\hat F_m = \frac{1}{60}\Big(\sum_{k \le t,\,k \in \text{window}} \mathrm{CL}_k + n_f\, \mathrm{CL}_t\Big), \qquad
\mathrm{Var}[\mathrm{TWAP}_T - \hat F_m] = \sigma^2 \Big(\frac{n_f(n_f+1)(2n_f+1)}{6\cdot 3600} + \max(m-63,\,0)\Big) \equiv \sigma^2 \tau_{\mathrm{eff}}(m)
$$

$\sigma^2$ is per second, from 1-minute Chainlink changes over the trailing hour. It is known at $t$, and 1-minute changes avoid the smoothing bias of 1 s changes. The formula is checked against 20 000 simulated paths (`tests/test_s2.py`).

| $m$ (s before end) | 3 | 10 | 20 | 30 | 60 | 63 | 120 | 300 | 900 |
|---|---|---|---|---|---|---|---|---|---|
| $\tau_{\mathrm{eff}}$ (s) | 0 | 0.04 | 0.5 | 1.9 | 17.6 | 20.5 | 77.5 | 257.5 | 857.5 |
| realized RMS error (bp) | 0.10 | 0.29 | 0.99 | 1.95 | 5.08 | 5.48 | 12.0 | 17.8 | 37.6 |
| TWAP law $\sigma\sqrt{\tau_{\mathrm{eff}}}$ (bp) | 0 | 0.25 | 0.90 | 1.77 | 5.34 | 5.77 | 11.2 | 20.4 | 37.2 |
| point-price law $\sigma\sqrt{m}$ (bp) | 2.2 | 4.0 | 5.7 | 7.0 | 9.9 | 10.1 | 13.9 | 22.1 | 38.2 |
| variance ratio vs TWAP law (± SE) | — | 1.4 ± 0.5 | 1.1 ± 0.2 | 1.5 ± 0.5 | 1.1 ± 0.2 | 1.0 ± 0.15 | 1.3 ± 0.2 | 1.0 ± 0.3 | 1.4 ± 0.4 |
| at-the-money ¢ per bp, true | > 100 | > 100 | 40 | 21 | 8 | 7 | 3.3 | 2.2 | 1.1 |
| at-the-money ¢ per bp, point-price quoter | 18 | 10 | 7 | 5.7 | 4 | 3.9 | 2.9 | 1.8 | 1.0 |

![tau_eff](s2/tau_eff.png)

How to read it:
- **The law holds where it matters.** From 7 s to 5 min the variance ratio is 1 within about two standard errors, on 201 windows. At 10 and 15 min it is 1.4–1.6 ± 0.4–0.6: the trailing-hour σ lags when volatility changes within the window. That is a σ-forecast question (A1.3, parked), not a TWAP one.
- **There is a floor of 0.1 bp at $m \le 5$.** It is the 2-vs-3 s ambiguity; the law's own variance is zero there. Three seconds before the end, the outcome is decided up to that 0.1 bp.
- **The cents.** Thirty seconds before the end, an at-the-money token moves **21 ¢ per bp** of settlement price; a quoter using $\sigma\sqrt{m}$ believes it is 5.7 ¢. Sixty seconds before, it is 8 ¢ against 4 ¢. A quoter on the point-price law under-reacts by 2–4× in the last minute, and misprices the known part of the average. This is the structural mispricing of plan §2, item 3, now with numbers. Whether the Polymarket book actually makes that mistake is S4's $\beta_h$ test on the book, not this stage.
- **The venue composite as the 'now' value lowers the error only slightly**, by 1–10 % at 7–60 s. Over these horizons the remaining random walk dwarfs Chainlink's 0.6 s lag. The composite's lead matters for the next print (§5), not for the settlement's variance.

## 5 · Predicting Chainlink's next second

Chainlink's change over $(s, s+1]$ is regressed on what is known at $s$. Fitted on one day, scored on another, both ways:

| Predictors | Out-of-sample R² (mean; worst) |
|---|---|
| Chainlink's own last change | 0.05; 0.05 |
| Pyth's last change | 0.28; 0.27 |
| Pyth's change + its gap to Chainlink | 0.40; 0.38 |
| **Composite's change + its gap to Chainlink** | **0.45; 0.44** |
| all of the above | 0.47; 0.45 |

The gap terms carry most of it. Chainlink is a lagged, smoothed copy, so it closes its distance to a faster source: about half of the composite's gap within the next second (coefficient 0.53). Pyth is useful because it reaches us 1 s earlier on our receive clock. On venue time the composite already contains what Pyth knows.

## 6 · Hypotheses and goals

| Plan item | Result |
|---|---|
| G3: rebuild the TWAP within 2 bp of `finalPrice` on every resolved market of ≥ 3 days | **Met**: max 0.49 bp (Chainlink rebuild) and 1.28 bp (venues only), 202 windows, 2.1 days |
| G4: forecast error curve vs seconds to expiry; the $\tau_{\mathrm{eff}}$ law verified | **Met**: variance ratio 1 from 7 s to 5 min; point-price law off by 3–100× in the last minute |
| Pyth ~1 s before Chainlink (plan §2, breadth) | **Confirmed on our receive clock** (1.0 s earlier); 0.3 s earlier on venue time |
| Chainlink is a lagged, USD-denominated function of the venues (plan §3.5) | **Confirmed**: lag 0.57 s, pass-through 0.93, near-equal venue mix incl. Coinbase; the level gap moves with USDT/USD (S3) |

## 7 · Points for our review before anything else

1. **The convention.** Settlement is the TWAP stream at the end second, an equal-weight 60 s mean ending ~2.6 s before the label. Agree that we use the recorded stream as ground truth and the $d = 3$ rebuild only where we need a forecast.
2. **The last 3 seconds.** The outcome is fixed 2–3 s before the official end, up to 0.1 bp. Any quoting or cancel rule for the final seconds should use that.
3. **The $\tau_{\mathrm{eff}}$ law and the cents table in §4.** This is the main idea of the stage, and the one to understand from first principles: why averaging cuts the remaining variance, and why that makes the token *more* sensitive to the price near the end, not less.
4. **Chainlink as a lagged, smoothed composite.** Do we model Chainlink inside the nowcast as composite + 0.57 s lag + smoothing kernel, rather than as one more witness?
5. **The USDT/USD gap.** It moved 5 bp in two days. S3 decides how to treat it; this stage only measured it.
6. **Weekend sample.** Rerun on weekdays: one command, 40 s.

## 8 · Limits

- 202 windows over 2.1 weekend days; no macro print. The variance law will be rechecked on weekdays, especially at 10–15 minutes, where σ moves.
- Our Chainlink prints are whole seconds; the TWAP uses finer reports. The 11.5 % of unmatched prints and the 0.1 bp floor are that resolution, not an error in the rule.
- RTDS has a 1.8 h recording gap on 11-14 (our recorder); it carries the same values, so nothing here depends on it.
- The at-the-money cents assume the token is near 50 ¢. Away from the money the sensitivity is lower, and S4 measures it per window.

## 9 · Skill note (CLAUDE.md §7, skill 5: settlement and instrument design)

Before modelling a contract, a desk pins three things: **which number pays, how it is computed, and from what**. Here they are a stream we record, an equal-weight 60 s mean ending ~2.6 s early, and Chainlink, itself a 0.57 s lagged, smoothed USD composite of five venues.

The averaging changes the risk profile near expiry, and that is the edge, not a detail. The token's sensitivity to the price is $\phi(d)/(\sigma\sqrt{\tau_{\mathrm{eff}}})$, so where $\tau_{\mathrm{eff}}$ collapses the token becomes almost a step function of a price that is already mostly known.

The common mistakes:
- modelling the venue price, Binance, instead of the oracle;
- treating the oracle as instantaneous;
- using $\sigma\sqrt{m}$ instead of $\sigma\sqrt{\tau_{\mathrm{eff}}}$;
- estimating σ from 1 s changes of a smoothed series, which understates it.
