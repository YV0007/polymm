# S1 · Price discovery across BTC venues, and the Polymarket book's response time

Nowcast A1.1, stage S1 → goal G1. Decision D-048. Data: 2026-11-13 21:00 → 11-15 24:00 UTC, 51 hours. All three days are **Friday evening, Saturday and Sunday**: there is no US weekday session in this sample.
Command: `polymm-feeds s1 --days 2026-11-13,2026-11-14,2026-11-15` (≈ 3 min on the laptop). Tables: `research/s1/tables.md` and `research/s1/*.csv`.

**Every clock is the venue's own stamp (D-046).** Venue clocks agree to roughly ±10 ms. Binance spot's stamp is reconstructed to ±10–25 ms (D-047). Bybit's ticker is a 100 ms snapshot, so its stamps sit on 100 ms boundaries. Differences under ~20 ms between venues are not resolved, and Bybit is resolved only to ~±50 ms.

## 1 · The answer in five lines

1. **There is no single leader.** Binance perp, OKX perp and Bybit perp move together within ±20 ms, which is the precision of the clocks. Together they form the leading group.
2. **Everything else follows the perps, with stable lags.** Binance spot follows by ~25 ms, Coinbase by 80 ms in every one of the 8 hours tested, Hyperliquid by 230–570 ms.
3. **The Polymarket 15m book follows too.** Its tick-level lag is 150–220 ms. Half of its full response to a perp move is in the book after **400 ms** and 80 % after ~900 ms. That holds on each of the three days, with a per-hour interquartile range of 300–500 ms.
4. **Our speed window is ~270 ms.** Our perp feed arrives 133 ms after Binance's stamp, when ~15 % of the book's response is in. That leaves ~270 ms to the book's half-response, before subtracting the order path.
5. **The order is stable.** The leading group and the followers' order are the same on all three days. Only Binance perp and OKX, near-equal co-leaders, swap places on 11-14. The median hour-to-hour Spearman ρ of the ranking is 0.94.

## 2 · Three instruments, and why all three

| Instrument | What it sees | Its blind spot |
|---|---|---|
| Hayashi–Yoshida on raw ticks | Timing to 10 ms; no grid, so no Epps bias | A correlation, not a share; with sparse series the peak is broad |
| VECM on a 100 ms (and 20 ms) venue grid | Who carries the permanent innovation: Hasbrouck information share, Gonzalo–Granger component share | Moves inside one grid step are unordered, and the bounds widen with residual correlation |
| Response curves (event study) | How much of a 1 bp move reaches venue $j$ by $t+h$, and whether $j$ moved first | Conditional on large moves only (≥ 1 bp in 100 ms) |

### 2.1 Hayashi–Yoshida

For log mids $X$ (Binance perp) and $Y$ observed on their own irregular times, with $I_i$ and $J_j$ the intervals between consecutive changes:

$$
U(\theta) = \sum_{i,j} \Delta X_i\, \Delta Y_j\, \mathbf 1\{ I_i \cap (J_j - \theta) \neq \emptyset \}, \qquad \rho(\theta) = \frac{U(\theta)}{\sqrt{RV_X^{1\,\mathrm s}\, RV_Y^{1\,\mathrm s}}}
$$

$\theta^\ast = \arg\max \rho(\theta)$, and $\theta^\ast > 0$ means $Y$ moves after the perp. The lead–lag ratio $\mathrm{LLR} = \sum_{\theta>0}\rho^2 / \sum_{\theta<0}\rho^2$ over a symmetric window is above 1 when the perp leads.

The kernel runs in $O(n+m)$ per $\theta$: the $Y$ intervals that overlap one $X$ interval are contiguous, so their increments telescope. One hour of all six pairs takes ~1.5 s.

Why normalise by the 1 s realized variance and not the tick one: at 100 ms the perp's returns are positively autocorrelated (S0 signature plot, variance ratio 0.64). Tick RV therefore understates the true variance, and $\rho$ came out at 1.36 for Bybit. Rescaling does not move $\theta^\ast$. It makes $\rho$ a correlation again. The synthetic test, a 200 ms delayed copy on random ticks, recovers $\theta^\ast$ = 200 ms with $\rho$ ≈ 1.

Eight hours, two days × {Asian active 02, quiet 11 / 09, US open 15 / 14, late 22}, chosen from S0's σ-by-hour table:

| $Y$ vs Binance perp | $\theta^\ast$ pooled | median (min … max) over 8 h | $\rho$ at peak | LLR | Reading |
|---|---|---|---|---|---|
| OKX perp | −20 ms | −15 (−60 … 0) | 0.44 | 0.31 | simultaneous; OKX's stamp slightly earlier |
| Bybit perp | 0 ms | 0 (0 … +20) | 0.74 | 0.29 | simultaneous (100 ms snapshots) |
| Binance spot | +30 ms | +25 (+10 … +110) | 0.20 | 2.7 | follows the perp, at the precision of the reconstruction |
| Coinbase BTC-USD | +80 ms | +80 (+70 … +90) | 0.25 | 6.1 | follows, the most stable lag of all |
| Hyperliquid | +480 ms | +355 (+230 … +570) | 0.33 | 1.6 | follows by a block or two |
| **Polymarket 15m Up mid** | **+150 ms** | **+170 (+60 … +220)** | 0.24 | 0.95 | follows |

![HY curves](s1/hy_curves.png)

What to read in the chart: the **shape** matters as much as the peak.
- OKX and Bybit have a sharp peak at 0 with more mass on the left (LLR ≈ 0.3). Some of their moves carry the perp's next move, as much as the reverse. This is two-way, simultaneous price discovery among the perps, not a follower pattern.
- Coinbase is the textbook follower: nothing before 0, a sharp peak at +80 ms, then a slow tail.
- Polymarket's curve is broad (its mid changes ~6 000 times an hour against the perp's 30 000–90 000), so its peak is less sharp than its response curve (§4).
- A few thin lines sit high across all $\theta$. Those are quiet hours (11-14 11:00, 11-15 22:00) where a slow trend inflates the normaliser's ratio. The peak location is unaffected.

### 2.2 VECM: who carries the permanent innovation

On the 100 ms venue grid, log mids in bp, the six venues share one random walk:

$$
\Delta p_t = \alpha\,(\beta' p_{t-1}) + \sum_{k=1}^{10} \Gamma_k\, \Delta p_{t-k} + e_t, \qquad \beta' p = (p_j - p_{\text{perp}})_{j}, \qquad e_t \sim (0, \Omega)
$$

$\beta$ is known (same asset), so this is OLS. Sufficient statistics are stored per hour, and the fit is pooled into days and regimes by adding them.

The common trend has weights $\psi = \alpha_\perp' / (\alpha_\perp' \Gamma \iota)$, with $\Gamma = I - \sum_k \Gamma_k$. The two shares are:

$$
IS_i = \frac{\big([\psi F]_i\big)^2}{\psi\, \Omega\, \psi'} \quad (F = \text{Cholesky of } \Omega \text{ under one ordering}), \qquad CS_i = \frac{\alpha_{\perp,i}}{\sum_j \alpha_{\perp,j}}
$$

IS is reported as min/max over all 720 orderings, plus the average over orderings, which sums to 1.

| All 51 hours, 100 ms | IS low | IS high | **IS avg** | **CS** | Reading |
|---|---|---|---|---|---|
| Binance perp | 0.03 | 0.78 | **0.25** | **0.23** | leading group |
| OKX perp | 0.03 | 0.79 | **0.26** | **0.22** | leading group |
| Bybit perp | 0.09 | 0.86 | **0.32** | **0.36** | leading group at 100 ms; see the 20 ms row below |
| Binance spot | 0.00 | 0.42 | **0.10** | **0.00** | adjusts to the others |
| Coinbase | 0.01 | 0.21 | **0.06** | **0.14** | small, rises outside Asia |
| Hyperliquid | 0.002 | 0.003 | **0.002** | 0.05 | nothing at this horizon |

The bounds of the three perps are 0.03–0.86 wide. That is not a bug. Their 100 ms innovations are 0.72–0.75 correlated (the residual correlation table in `tables.md`), and Hasbrouck cannot order moves that land in the same bin. **On a 100 ms clock the honest statement is "the three perps share ~80 % of price discovery, spot ~10 %, Coinbase ~6 %, Hyperliquid ~0".**

**The same model on a 20 ms tick clock** (the 8 HY hours, Hyperliquid excluded, 25 lags = 500 ms):

| | IS range at 20 ms | IS avg at 20 ms | CS at 20 ms | IS avg at 100 ms, same hours |
|---|---|---|---|---|
| Binance perp | 0.14–0.61 | **0.35** | 0.28 | 0.28 |
| Binance spot | 0.20–0.49 | 0.32 | 0.33 | 0.20 |
| OKX perp | 0.10–0.52 | **0.28** | 0.20 | 0.27 |
| Bybit perp | 0.03–0.05 | **0.04** | 0.09 | 0.19 |
| Coinbase | 0.01–0.02 | **0.02** | 0.10 | 0.06 |

A finer clock separates the venues: residual correlation drops from 0.83 to 0.52 for perp/OKX, and the bounds narrow.
- **Bybit collapses from 0.19 to 0.04.** Its ticker pushes a 100 ms snapshot. On a 100 ms grid that looks simultaneous; on a 20 ms grid it is a follower by up to 100 ms. Its information reaches anyone, us included, in 100 ms batches.
- **Binance spot rises to 0.32 at 20 ms, but this is not trusted.** The reconstruction scatters spot's stamps by ±10–25 ms, about one grid step, so some spot moves get placed before the perp move that caused them. HY (8 of 8 hours $\theta^\ast > 0$, LLR 1.6–3.3), the 100 ms component share (≈ 0) and the response curves (§3) all say spot follows the perp. Spot's real share needs Binance's native spot stamp (SBE `bestBidAsk`, D-047).
- **Coinbase is ~2 %**: an 80 ms lag is 4 steps at 20 ms, so nothing it shows is new.

![Information shares](s1/information_shares.png)

The bottom-right panel shows Putniņš's information leadership share. It combines IS and CS to cancel quote noise, but it needs IS to be pinned down. With bounds this wide it is unstable: it says spot leads the perp, which every other instrument contradicts. **ILS is shown but not used.**

### 2.3 By regime

| IS avg, 100 ms | Asia 00–07 (17 h) | Europe 07–13 (12 h) | US 13–21 (16 h) | late 21–24 (6 h) | calm σ (17 h) | busy σ (17 h) |
|---|---|---|---|---|---|---|
| Binance perp | 0.25 | 0.24 | 0.24 | 0.24 | 0.23 | 0.26 |
| OKX | 0.27 | 0.25 | 0.24 | 0.27 | 0.25 | 0.27 |
| Bybit | 0.33 | 0.34 | 0.35 | 0.26 | 0.36 | 0.31 |
| Binance spot | 0.11 | 0.08 | 0.09 | 0.12 | 0.07 | 0.12 |
| Coinbase | **0.03** | **0.09** | **0.09** | **0.12** | 0.09 | 0.05 |
| Hyperliquid | 0.003 | 0.003 | 0.001 | 0.002 | 0.001 | 0.003 |

Coinbase's component share moves the same way: −0.01 in Asia, 0.22 in Europe and US hours. Its lag does not change: perp → Coinbase reaches 0.79 / 0.76 / 0.80 / 0.77 of the move at +100 ms in the four sessions.

**Coinbase gains share but not speed outside Asian hours.** Hourly volatility barely moves the shares; busy hours tilt slightly toward the Binance venues.

## 3 · Response curves: how a 1 bp move travels

Event: a venue's mid moves ≥ 1 bp in one 100 ms bin of its own clock. Response of venue $j$ at $h$ is the mean of $s\,(p_j(t+h) - p_j(t-100\,\mathrm{ms}))$ divided by the mean $|$move$|$. Mean over hours, with ±2 SE across hours, because hours are the independent units, not events. 38 724 perp events.

| | −1 s | 0 | +100 ms | +300 ms | +1 s | +5 s |
|---|---|---|---|---|---|---|
| perp → perp (own) | −0.11 | 0.99 | 1.07 | 1.12 | 1.18 | **1.26** |
| perp → OKX | **−0.24** | 0.81 | 0.88 | 0.94 | 1.02 | 1.10 |
| perp → Bybit | **−0.26** | 0.76 | 0.88 | 0.95 | 1.02 | 1.09 |
| perp → spot | −0.15 | 0.50 | 0.76 | 0.88 | 1.01 | 1.18 |
| perp → Coinbase | −0.11 | 0.31 | 0.78 | 0.97 | 1.11 | 1.23 |
| perp → Hyperliquid | −0.05 | 0.02 | 0.04 | 0.18 | 0.95 | 1.30 |
| OKX → perp | −0.13 | 0.59 | 0.73 | 0.78 | 0.87 | 0.95 |
| spot → perp | **−0.50** | 0.57 | 0.69 | 0.75 | 0.82 | 0.91 |
| Coinbase → perp | **−0.83** | 0.41 | 0.45 | 0.52 | 0.58 | 0.66 |
| Hyperliquid → perp | **−1.15** | 0.03 | 0.06 | 0.10 | 0.14 | 0.20 |

![Response curves](s1/response_curves.png)

How to read the −1 s column: it is where the target was, relative to its level just before the event, in units of the event's size.
- **OKX and Bybit had already moved a quarter of the perp's jump in the second before it.** The perp had moved only 0.13 of theirs before their jumps. Two-way, roughly symmetric, consistent with HY.
- **When Coinbase jumps, the perp had already done 83 % of it.** When spot jumps, 50 %; when Hyperliquid jumps, 115 %. Their jumps are catching up, not news.
- **The perp's own curve rises from 0.99 to 1.26 over 5 s**: a 1 bp jump is followed by another 0.26 bp in the same direction. Every venue shows the same short-horizon momentum, also in S0's variance ratio. The nowcast must treat a jump as the start of a move, not a finished one; this is input for S4.

## 4 · The market's own response time, and the speed edge

Same event study with $j$ = the Polymarket BTC 15m Up mid. It uses Polymarket's server stamp, excludes the first 30 s and the last 60 s of each window, and never carries across the window roll.

| Perp move | Events | Book response at 5 s | at our receive (~133 ms) | +300 ms | +500 ms | +1 s | **$t_{50}$** | $t_{80}$ |
|---|---|---|---|---|---|---|---|---|
| ≥ 1 bp | 38 724 | **1.45 ¢ per bp** | ~15 % | 43 % | 65 % | 85 % | **400 ms** | 900 ms |
| ≥ 2 bp | 5 551 | 0.98 ¢ per bp | ~8 % | 29 % | 51 % | 80 % | 500 ms | 1.1 s |
| ≥ 5 bp | 195 (4 h) | 0.37 ¢ per bp | ~3 % | 15 % | 34 % | 53 % | 900 ms | 2.0 s |

Stability of $t_{50}$ for ≥ 1 bp: 400 ms on 11-13, 11-14 and 11-15; per hour 300 / 400 / 500 ms at the quartiles. By session, Europe is fastest (300 ms) and US/late hours slowest (500 ms).

The book **starts** moving early. The probability that the mid has changed, above its unconditional rate, reaches half its peak by +200 ms and peaks at +500 ms (middle panel). Some makers react within the first 100–200 ms, but the bulk of the price adjustment takes ~0.4–1 s.

The reverse test (right panel) shows no sign that the book leads. Around a ≥ 1 ¢ move of the Polymarket mid, the perp had moved 1.0 bp in the second before and drifts 0.37 bp after. That drift is in line with the perp's own momentum after its own jumps.

![Polymarket response](s1/pm_response.png)

**Speed edge (plan §2, item 1).** The book needs 400 ms to show half its response; our perp feed arrives 133 ms after Binance's stamp (p50, S0):

$$
\text{window} \approx t_{50}^{\text{book}} - \text{staleness}_{\text{perp}} \approx 400 - 133 \approx 270\ \text{ms}
$$

Minus the order path (VPS → CLOB ~25 ms one way, D-031), that leaves ~240 ms. On a median ≥ 1 bp perp move, ~85 % of the book's 1.45 ¢/bp adjustment is still missing when we know. That is **~1.2 ¢ of stale price per bp of move**, on ~760 such moves an hour.

This is a measured window, not a profit. S4's $\beta_h$ test turns it into cents per window with fills, queue position and fees. It also says the D-033 diagnosis ("takers 0.5–1 s ahead of our fair value") was about our fair value, not our feed: the information arrives in time.

Two cautions for S4:
- **Cents per bp falls with move size** (1.45 → 0.98 → 0.37). Large moves come in high-volatility hours, where the token's delta $\phi(d)/(\sigma\sqrt\tau)$ is smaller, and some of them partly reverse. The book's response must be measured in units of the structural delta, not in raw cents per bp, before comparing across regimes.
- The book response is averaged over moneyness and time-to-expiry inside the window. Near-the-money, late-in-window moves are where the cents are; S4 conditions on both.

## 5 · Hypotheses of the plan

| Hypothesis | Verdict | Evidence |
|---|---|---|
| Binance perp leads by 50–300 ms with > 50 % share | **Rejected as stated.** | The perp is one of three co-leaders: lag to OKX/Bybit within ±20 ms, IS avg 0.25 at 100 ms and 0.35 at 20 ms, never > 0.5 on any hour's midpoint. It does lead spot (~25 ms), Coinbase (80 ms), Hyperliquid (~350 ms) and the Polymarket book (150–220 ms tick lag, 400 ms half-response). |
| Coinbase rises in US hours | **Supported for share, not for speed** (weekend sample) | IS avg 0.03 Asia → 0.09 Europe/US, CS −0.01 → 0.22; lag 80 ms in every session |
| OKX / Bybit follow | **Rejected.** | OKX is a co-leader (HY −15 ms median, moves a quarter of the perp's jump before it). Bybit is simultaneous on its stamps, but its 100 ms snapshot feed makes it a follower in practice (IS 0.04 at 20 ms). |
| Hyperliquid lags (block time) | **Confirmed.** | +230 … +570 ms, IS 0.002, half its response at ~500 ms |
| Order stable across days | **Confirmed.** | Same leading group and follower order on all three days (perp and OKX swap on 11-14); hour-to-hour Spearman 0.94; Coinbase lag 70–90 ms in 8/8 hours; book $t_{50}$ 400 ms on every day |

## 6 · Checkpoint for Yehor: the venue set

Proposal for the S4 composite (D-048 records it as proposed until you decide):

| Venue | In the composite? | Role | Why |
|---|---|---|---|
| Binance perp | **yes** | leader | co-leader, deepest tick stream, our fastest feed |
| OKX perp | **yes** | leader | co-leader, tick-by-tick, independent matching engine and stamp |
| Coinbase BTC-USD | **yes, as a lagged witness** ($\ell \approx 80$ ms) | USD level | adds little speed, but it is the USD venue S2 (Chainlink composition) and S3 (USDT basis) need, and its share rises outside Asian hours |
| Binance spot | **test in S4** | lagged witness ($\ell \approx 25$ ms) | follows the perp; keep only if it lowers the composite's error out of sample |
| Bybit perp | **no** (keep recording) | backup | its information is the perps' information in 100 ms batches; residual correlation 0.73 with perp/OKX |
| Hyperliquid | **no** (keep recording) | — | lags 230–570 ms, IS ≈ 0 |

The question for you: accept this set, or keep Bybit and spot in from the start and let S4's walk-forward drop them?

## 7 · Limits

- **Weekend only.** No Monday–Friday US session, no macro print. The Coinbase result is the one most likely to change on weekdays. Rerun with 11-16 → 11-19 before S4 (one command).
- **Clock precision.** ±10 ms between venues, ±10–25 ms for spot, ±50 ms for Bybit. Nothing in this note depends on a difference smaller than that, except the reading of OKX vs Binance perp, which is reported as simultaneous.
- **Polymarket stamp** is the book event's server stamp (ms). The Binance → Polymarket comparison crosses two operators' clocks, so ~±10 ms more.
- **HY at 8 hours.** Enough for lags that agree in 8/8 hours, as all except spot's do. More hours only for spot.
- **100 ms VECM shares are bounds, not points.** The 20 ms run is on 8 hours; a 20 ms run on all hours needs all tick tables (~2 GB/day), which is a burst-server job (~€0.40), worth doing with the weekday data.

## 8 · Skill note (CLAUDE.md §7, skills 5 and 2)

This is cross-venue price discovery. A desk reads it in this order:
1. **Clock and resolution first.** No lead is reported below the clock's precision, and the feed's own conflation (Bybit's 100 ms) is part of the venue's information speed for anyone consuming it.
2. **Timing and share are different questions.** HY says when, IS/CS say who carries the permanent part, and the response curve says how much and how fast. When they disagree, as on spot at 20 ms, find which assumption broke (here the reconstructed stamp) before believing any of them.
3. **The market's response time is the number that pays**, because it is what makes a resting quote stale. Our edge is that time minus our own delay.

The common mistakes:
- reading Hasbrouck midpoints as point estimates when the bounds are 0.03–0.86;
- trusting ILS when IS is that loose;
- treating events inside an hour as independent samples, which is why the SEs here are across hours;
- quoting a response in raw cents per bp across regimes with different deltas.

## 8 · Update 2026-11-21: the same metrics on seven days (11-13 → 11-19)

Rerun of `polymm-feeds s1` on every parsed grid day (147 hours, 71 163 perp events ≥ 1 bp; 11-20's tables were not in the bucket yet). Outputs in `research/s1_all/`; the three-day tables above stay as they were. 139 s, 1.4 GB peak on the laptop.

| Perp move | Events | Hours | Book response at 5 s | at our receive (~134 ms) | +300 ms | +500 ms | +1 s | $t_{50}$ | $t_{80}$ |
|---|---|---|---|---|---|---|---|---|---|
| ≥ 1 bp, 3 days | 38 724 | 51 | 1.45 ¢ per bp | 10 % | 43 % | 65 % | 85 % | 400 ms | 900 ms |
| ≥ 1 bp, 7 days | 71 163 | 147 | 1.75 ¢ per bp | 11 % | 45 % | 68 % | 89 % | 400 ms | 700 ms |
| ≥ 2 bp, 7 days | 8 437 | 98 | 1.23 ¢ per bp | 5 % | 26 % | 51 % | 80 % | 500 ms | 1.1 s |
| ≥ 5 bp | 195 | 4 | 0.37 ¢ per bp | unchanged: only the four weekend hours have ≥ 20 such events | | | | | |

Per day: $t_{50}$ = 400 ms on all seven days; $t_{80}$ 700–1100 ms; fraction done at 158 ms 0.15–0.21; response at 5 s 1.35 (11-15) → 2.07 ¢ per bp (11-18). The weekdays 11-16 → 11-19 have a third of the weekend's ≥ 1 bp events per day (7–9 k vs 18–20 k) and a larger response in cents, as §3 predicted: calmer hours, smaller σ, larger delta. By session: Europe fastest ($t_{50}$ 300 ms, 2.06 ¢ per bp), US slowest (500 ms, 1.58 ¢ per bp).

Information shares pooled over the 147 hours are within 0.02 of the three-day values for every venue (perp 0.39, OKX 0.39, Bybit 0.48, spot 0.19, Coinbase 0.13, Hyperliquid 0.00 at the midpoint). Nothing in §1–§6 changes.

What it says for the fair-value feature (D-060): the book's absorption clock is stable at 400 ms, so a feature read through a 2 s window is on average three quarters absorbed when read. The feature must carry the age of the BTC move.
