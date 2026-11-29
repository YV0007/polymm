# S1 audit: is the perp → book lead-lag real, and what does it say for the gap feature?

> 2026-11-21. Rechecks the numbers of `research/s1_discovery.md` on seven days (11-13 → 11-19, 147 hours, `research/s1/`), recomputes one hour by hand, adds a placebo, and compares the venues as the source. Written before the gap feature is rebuilt (D-060 follow-up).

## 1. Where the numbers come from

- **Table.** `feeds/tables/grid_100ms`: every source's best bid and ask on one 100 ms grid, with **both** stamps kept (our receive time and the venue's own time). S1 uses the **venue time** for every exchange (D-046) and the **Polymarket server stamp** for the book, so our own delivery delay is out of every number. `feeds_clean_windows` removes reconnects, silences and stale stretches per source.
- **Series.** $p_j(t)$ = log mid of venue $j$ in bp; $x(t)$ = Polymarket BTC 15m Up mid in cents. The first 30 s and last 60 s of each 15-minute window are masked (roll and expiry delta); nothing carries across a roll.

## 2. The response curve (the number the gap feature was built on)

**Event.** The Binance perp mid moves at least 1 bp inside one 100 ms bin: $|p(t_i) - p(t_i - 1)| \ge 1$ bp. Seven days give 71 163 events.

**Response of the book at horizon $h$:**

$$
R(h) = \frac{\mathbb{E}\big[\,\mathrm{sgn}(\Delta p_i)\,\big(x(t_i + h) - x(t_i - 1)\big)\big]}{\mathbb{E}\,|\Delta p_i|}
\qquad \text{cents of book move per bp of perp move}
$$

The mean is taken over events inside an hour, then the hourly curves are averaged with ± 2 SE across hours. The fraction done at $h$ is $(R(h) - R(0)) / (R(5\,\text{s}) - R(0))$; $t_{50}$ is the first $h$ with fraction ≥ 0.5.

**Why this is the right measurement.**
- *Signed by the perp move* so up and down jumps add instead of cancelling.
- *From the level one bin before the event*, so the book's own change in the event bin counts as response, not as baseline.
- *Ratio of means*, not mean of ratios: one tiny $|\Delta p_i|$ cannot blow up a single event's weight.
- *Hours as the independent unit*: events cluster (one BTC move produces several ≥ 1 bp bins), so an SE over events would be far too small. An SE over hours is honest.
- *Venue clocks*: a lag measured on our receive clock would include our 133 ms feed delay.

**Hand check (11-18, hour 14).** Recomputing the curve from the grid outside the S1 code gives 0.713 ¢/bp at 5 s against the code's 0.713. 1 276 events, mean $|\Delta p|$ 1.48 bp.

## 3. Is it significant, or noise?

| check | result |
|---|---|
| response at 5 s across 147 hours | mean 1.75 ¢/bp, sd 0.85, SE 0.07, t = 25; lowest hour 0.30; no negative hour |
| within one hour (11-18 h14) | mean 0.71, sd across events 2.17, t = 11 |
| per day | $t_{50}$ = 400 ms on 7 of 7 days; fraction done at 158 ms 0.15–0.21 |
| before the event (−500 ms) | −0.09 ¢/bp (SE 0.005): the book had moved slightly *with* the coming jump, i.e. BTC momentum, not the book leading |
| placebo: 1 200 random moments where the perp moved < 1 bp | book path ± 0.06–0.25 ¢ with a sign that flips between days, against 2.6 ¢ after a real jump |
| reverse test | around a ≥ 1 ¢ book move the perp had moved 1.0 bp before and drifts 0.36 bp after: the book does not lead |
| out of sample (harness, D-060) | the 2 s gap beats the zero forecast on 11 of 11 walk-forward days, t ≈ 6–7 |

The effect is real at every level a desk would ask for: large relative to its own sampling error, present in every hour and day, absent at placebo moments, and absent in reverse.

## 4. The lead-lag number itself (Hayashi–Yoshida)

$$
U(\theta) = \sum_{i,j}\Delta X_i\,\Delta Y_j\,\mathbf 1\{I_i \cap (J_j - \theta) \ne \emptyset\},\qquad
\rho(\theta) = \frac{U(\theta)}{\sqrt{RV_X\,RV_Y}}
$$

with $X$ the perp, $Y$ the book, both on their own tick times; $\theta^\ast = \arg\max\rho$. Pooled over the eight reference hours: $\theta^\ast$ = 150 ms (60–220 ms per hour), $\rho$ = 0.24, LLR 0.95. The LLR near 1 is not a contradiction of the response curve: the book's adjustment is spread over seconds, so $\rho(\theta)$ is broad and the ±1.5 s window splits it almost evenly. HY gives *when the book's ticks line up best* (150 ms); the response curve gives *how much arrives by when* (half by 400 ms). Information shares say the perp is one of three co-leaders (perp 0.39, OKX 0.39, Bybit 0.48 midpoints) with Coinbase 80 ms and spot 25 ms behind.

## 5. Is the Binance perp the right source?

Book response to a ≥ 1 bp jump on each venue (two days):

| trigger venue | events 11-14 / 11-18 | at 5 s, ¢ per bp | done at 158 ms | $t_{50}$ | level at −500 ms |
|---|---|---|---|---|---|
| Binance perp | 18 351 / 7 230 | 1.53 / 2.07 | 0.17 / 0.15 | 400 / 400 | −0.08 / −0.10 |
| OKX | 26 117 / 11 216 | 1.22 / 1.68 | 0.18 / 0.18 | 400 / 400 | −0.06 / −0.13 |
| Bybit | 24 313 / 11 227 | 1.39 / 1.79 | 0.17 / 0.18 | 400 / 400 | −0.04 / −0.08 |
| Binance spot | 18 411 / 5 793 | 1.46 / 2.13 | 0.20 / 0.17 | 400 / 400 | −0.12 / −0.19 |
| Coinbase | 14 705 / 5 017 | 1.59 / 2.28 | 0.21 / 0.17 | 400 / 400 | −0.11 / −0.15 |

The book's clock is the same whoever jumps. Spot and Coinbase look "bigger" per bp only because they jump after the perp has already moved (the more negative pre-event level), so part of the book's response was already under way. The three perps are interchangeable within the ±20 ms clock precision; Binance's feed is the cleanest (Bybit is a 100 ms snapshot). **Binance perp stays the source.** A composite of the three perps is a later refinement (S4, parked).

## 6. What this says about the gap feature (the 60 s puzzle)

The harness curve $\beta(h)$ is **cumulative**: the share of a unit of today's feature that has arrived in the book by $h$. So $\beta(60\,\text{s}) \ge \beta(1\,\text{s})$ always; the plateau is not "weight going to 60 s". The real anomaly is the ratio $\beta(1)/\beta(60) = 0.56$ against 0.85–0.89 from the response curve. Three measured reasons (D-060 follow-up, 11-12 and 11-18):

1. **Age mixing.** The feature reads BTC over a fixed 2 s window, 5 half-times long. A move's remaining response at age $a$ is $1 - F(a)$; averaged over ages 0–2 s it is about a quarter of the move, and what remains for old moves arrives slowly. Measured: $\beta(60)$ on the BTC part is 0.71 for a 0.2 s window and 0.16 for 2 s.
2. **BTC momentum.** After a ≥ 1 bp jump the perp itself drifts to 1.26 of the jump by 5 s, and the book prices that too. The slow tail is partly BTC's, not the book's.
3. **The own-move term.** $-\Delta x$ adds the book's own moves, which do not revert (β ≈ 0 at 60 s in the split run): variance without forecast, halving β at short windows.

Plus the scale: the option slope $s_t$ is 1.8× the book's actual response (pass-through 0.55 at every window from 2 s to 120 s), which the fit absorbs but which inflates the noise in the feature.

## 7. The feature, properly stated

Hypothesis: the book's response to a BTC move of age $a$ is $\pi\,s_t\,J\,(1 - F(a))$ with $F$ the response curve of §2 and $\pi \approx 0.55$. A feature that carries the age is a set of decaying states

$$
e_\theta(t) = \sum_{j \ge 0} \lambda_\theta^{\,j}\; s_{t-j}\,\Delta\ln B_{t-j},\qquad \lambda_\theta = 2^{-0.1/\theta},\quad \theta \in \{0.2, 0.5, 1, 2\}\ \text{s}
$$

as separate columns, with the book's own recent move as its own column, so the fit chooses $\pi$ and the age weighting itself. Quick test on two days: one state with $\theta$ = 0.2 s alone gives $\beta(60)$ = 0.67–0.78 and $\beta(1)$ = 0.55, ten times the plateau of the 2 s gap. Predictions for the judge, written before the run: plateau on the fresh state 0.5–0.8; $\beta(1)/\beta(60)$ ≥ 0.7; the model matches or beats the Kalman at 0.25 s and 1 s (the Kalman *is* a one-state version of this).
