# S4 step 1 · The static composite: one BTC price that predicts Chainlink

Nowcast A1.1, stage S4 (step 1 of 3), goals G2 and G7 (part). Decision D-051. Data: 2026-11-13 21:07 → 11-16 24:00 UTC. Walk-forward by day: 11-14 and 11-15 test, 11-16 lockbox.
Command: `polymm-feeds s4 --days 2026-11-13,2026-11-14,2026-11-15,2026-11-16` (≈ 100 s, 1.4 GB peak). Tables: `research/s4/tables.md`, `research/s4/*.csv`. Code: `src/polymm/feeds/s4_composite.py`, tests `tests/test_s4.py`.

## 1 · The question

The strike and the settlement are Chainlink BTC/USD (S2), so the price we need is **the Chainlink print, before it arrives**. Chainlink's print for second $s$ reaches us a median 1.16 s after $s$ (5–95 %: 0.81–1.75 s). The venues' quotes up to $s$ reach us ~0.13 s after $s$. A composite built from them is therefore ready about **1 s before** the print it predicts.

Each venue is modelled as a delayed, biased, noisy copy of one price:

$$y_{i,t} = s_{t-\ell_i} + \mu_i + \varepsilon_{i,t}, \qquad \hat s_t = \sum_i w_i\,(y_{i,t-\ell_i} - \mu_i), \quad \sum_i w_i = 1,\ w_i \ge 0$$

- **Venues:** Binance perp, OKX perp, Bybit perp, Binance spot, Coinbase. All use the microprice, on venue time, and a quote counts as live for at most 2 s.
- **Lag $\ell_i$:** the 0–1.5 s shift with the lowest MSE vs Chainlink on the training days.
- **Bias $\mu_i$:** S3's conversion (D-050), applied per venue.
- **Weights:** three estimates of the venue noise, plus a regression.

## 2 · The answer

| Candidate (lockbox 11-16, 85,262 s, same seconds for all) | RMSE vs Chainlink | Skill vs perp micro | ¢ at 5 min / 30 s to go (ATM) |
|---|---|---|---|
| R0 Binance perp mid, no lag | 0.73 bp | −0.66 | 2.0 / 7.3 |
| R1 Binance perp microprice, lag 0.6 s | 0.56 bp | 0 | 1.5 / 5.6 |
| R1s same, smoothed (trailing 1.2 s mean) | 0.50 bp | +0.20 | 1.4 / 5.0 |
| R2 equal weights, five venues | 0.42 bp | +0.46 | 1.1 / 4.2 |
| R2 1/r², pairwise noise | 0.44 bp | +0.39 | 1.2 / 4.4 |
| R2 least squares vs Chainlink | 0.35 bp | +0.62 | 0.9 / 3.5 |
| **R2s least squares, smoothed** | **0.30 bp** | **+0.71 [0.69, 0.73]** | **0.8 / 3.0** |

The test days agree: R2s scores 0.37 bp on both 11-14 and 11-15, against 0.63–0.64 bp for R1 (skill 0.66–0.67), and every band clears zero by a wide margin.

**Settlement rebuild** (mean over $[T-62, T-3]$ vs `finalPrice`, worst window per day):

| | 11-14 | 11-15 | 11-16 |
|---|---|---|---|
| Binance perp microprice, lag | 0.97 bp | 1.59 bp | 0.94 bp |
| composite R2s | **0.51 bp** | **0.43 bp** | **0.46 bp** |

That halves the S3 worst case (1.02 bp, three perps equally weighted).

![rungs](s4/rungs.png)

## 3 · What the composite is

**Weights** (R2s, stable across the three folds):

| | Coinbase | Binance spot | Binance perp | OKX | Bybit |
|---|---|---|---|---|---|
| 11-14 | 0.55 | 0.31 | 0.06 | 0.09 | 0 |
| 11-15 | 0.52 | 0.32 | 0.12 | 0.04 | 0 |
| 11-16 | 0.50 | 0.35 | 0.10 | 0.05 | 0 |

- **Each venue is lagged and smoothed:** a trailing mean of 0.8–2.0 s (mostly 1.2–1.6 s), ending 0–0.1 s before the Chainlink second. That makes the mean's centre 0.5–1.0 s back, which matches S2's 0.57 s lag kernel.
- **Chainlink's level tracks the spot venues (USD and USDT).** S2's change-based mix found the five venues carrying 15–23 % each. Both are true: over one second all venues move together, so changes can't tell them apart. Over minutes, though, the perps' premium wanders (S3: up to 1.4 bp in 15 min), and the trailing 15-min median doesn't fully remove it. A level fit therefore down-weights the perps.

## 3b · Matching the print vs forecasting it (lockbox 11-16)

The lagged, smoothed composite copies Chainlink's *current* print, which is built from slightly older venue prices. To forecast Chainlink $h$ seconds ahead, the same constrained regression is refitted with fresh prices (no lag, no smoothing) and the target shifted to $\mathrm{CL}_{s+h}$ (trained on 11-13 → 11-15). RMSE in bp:

| Target | Perp, fresh | Composite, fresh, refitted for $h$ | Composite of §2 (lag + smoothing) | Fresh weights: perps / spot / Coinbase |
|---|---|---|---|---|
| print now ($h$ = 0) | 0.73 | 0.48 | **0.30** | 0 / 0.45 / 0.55 |
| 1 s ahead | 0.66 | **0.53** | 0.72 | 0.36 / 0.25 / 0.38 |
| 2 s ahead | 1.00 | **0.94** | 1.10 | 0.49 / 0.16 / 0.36 |
| 5 s ahead | 1.81 | **1.78** | 1.89 | 0.57 / 0.05 / 0.37 |
| 10 s ahead | 2.74 | **2.72** | 2.80 | 0.58 / 0 / 0.42 |

- **The lag and smoothing are right for the print now and wrong for the future.** One second ahead, fresh prices beat the lagged composite by 0.19 bp, and the weights move toward the perps, which carry the newest moves.
- **Beyond ~2 s, every candidate converges to BTC's own volatility** (error grows like $\sqrt h$). Weighting buys almost nothing there (1.78 vs 1.81 bp at 5 s): what happens next is new information.
- **For Step 2:** the TWAP's remaining seconds and the book's ~0.4–1.5 s reaction are forecasts, so they use fresh, horizon-fitted weights. The §2 composite stays the tool for the already-printed part, the level and the settlement rebuild.
- Exploratory (scratch script, not yet in `polymm-feeds s4`).

## 3c · Which fresh signal predicts the book's next move (first look at Step 3)

Out-of-sample R² for the Polymarket 15m Up mid's change over the next 0.2 / 0.5 / 1 s. Trained 11-13 → 11-15, scored on 11-16 (617 k bins of 100 ms, the same bins for every signal, venue time). Each regression uses the signal's changes over the last 0–0.2, 0.2–0.5 and 0.5–1 s, scaled by the book's ¢-per-bp sensitivity $100\,\varphi(\Phi^{-1}(p))/(\sigma\sqrt{\tau_{\text{eff}}})$, plus the book's own changes over the same slices. Gain is in R² points over the Binance perp, with 95 % bands from resampling 15-minute windows.

| Signal | 0.2 s | 0.5 s | 1 s | Gain vs perp at 0.5 s |
|---|---|---|---|---|
| book's own past only | 4.0 % | 3.1 % | 1.8 % | −24.9 |
| Binance perp | 25.2 % | 28.1 % | 19.3 % | 0 |
| OKX perp | 21.8 % | 25.1 % | 17.6 % | −2.9 [−3.6, −2.2] |
| Coinbase | 18.6 % | 20.4 % | 14.5 % | −7.7 [−8.6, −6.9] |
| fresh composite (1 s-ahead weights, 63 % spot/Coinbase) | 24.5 % | 28.1 % | 19.9 % | +0.0 [−0.4, +0.5] |
| **three perps, equal weights** | **26.7 %** | **30.7 %** | **21.5 %** | **+2.6 [+2.2, +3.0]** |

- **The book is predictable from BTC within a second.** The venues' last second of moves explains 19–31 % of the book's next 0.2–1 s change, against 2–4 % from the book's own past. The book lags the exchanges.
- **The fresh composite does not beat the perp at this job** (−0.75 points at 0.2 s, 0 at 0.5 s, +0.6 at 1 s). Its weights were chosen for Chainlink's level, and that leans on the slower spot venues. **The book follows the perps:** the average of the three perps is best at every horizon.
- **Design consequence (Step 2):** two inputs with two jobs. The *level* comes from the Chainlink-fitted composite. The *newest move* comes from the three-perp average.
- **Not a delta check.** The summed coefficients (0.6–0.7 at 0.2 s, 1.2–1.9 at 0.5–1 s) add up three separate time slices, so they are not bounded by 1 and say nothing about whether our $\sigma$ is right. Whether the model's ¢-per-bp matches the book's is an explicit test in Step 2. Venue time, not our receive time: what we can still act on after our ~130 ms feed delay is Step 3's question. Exploratory, scratch script.

## 4 · What did not work, and why (the planned method)

- **Signature-plot noise ($1/r^2$, the plan's method A): failed.** Every venue's intercept is negative ($2r^2$ from −0.18 to −0.33 bp²). The mean squared change grows *faster* than linearly up to ~3 s, so 100 ms–3 s moves continue rather than reverse. That's the fingerprint of sluggish, catching-up quotes, not of bounce noise. On BTC venues the tick is ~0.01 bp, so the bounce noise the method measures is almost nil, and the method has nothing to see. The weights fall back to equal ($w = 0.2$ each, via the floor).

![signature](s4/signature.png)

- **Pairwise noise ("three-cornered hat"): worse than equal weights** (0.44 vs 0.42 bp). It rates Binance perp the most precise venue (0.30–0.35 bp) and OKX next (0.37–0.41), against 0.40–0.53 for spot, Coinbase and Bybit. But three of the five venues are perps that share the same premium drift. Noise shared between venues looks like agreement, which breaks the method's independence assumption.
- **What worked was fitting against the target that pays** (constrained least squares, method B), which handles correlated noise by construction.

## 5 · Checks

- **Walk-forward:** day $k$ uses parameters fitted only on days before $k$, and the 11-16 lockbox confirms the test days. The conversion and the smoothing look only backward.
- **Same seconds for every candidate** (all five venues live; the hourly recorder silences are dropped by the clean windows). The skill bands come from resampling whole 15-minute blocks, 1,000 times.
- **Weights and lags are stable across folds** (Coinbase 0.50–0.55, spot 0.31–0.35; lags 0.4–0.7 s).
- **Unit tests** (6): the constrained regression recovers inverse-variance weights and refuses a negative weight; the pairwise and signature estimators recover known noise on synthetic data; the trailing mean is past-only; the block skill is exact.

## 6 · Limits

- **3 scored days, one of them a weekday.** Weights and lags look stable, but a regime change (US macro day, a USDT event) is untested.
- **The ¢ figures are a sensitivity, not P&L.** At the money, 1 bp ≈ 2.7 ¢ with 5 min to go and ≈ 10 ¢ with 30 s to go. Whether the book already knows this price is Step 3 ($\beta_h$).
- **A smaller error on Chainlink** is only valuable if Chainlink is what the book converges to. The edge test is against the book, not against Chainlink.

## 7 · Skill note (CLAUDE.md §7, skill 5: fair-value construction)

A desk builds a composite against **the price that settles**, not against an abstract "true" price, and checks the noise model's assumptions before trusting its weights. Two textbook estimators failed here for textbook reasons: no bounce to measure (signature plot), and correlated noise across the perps (pairwise). The regression on the target survived because it makes no independence assumption. The common mistake is reporting the planned method's weights without checking that its noise estimates are positive and its venues independent.
