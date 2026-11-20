# S5 · The nowcast in contract units, and does the book follow it (steps 2–4)

Nowcast A1.1, stage S5 (steps 2, 3 and 4 of the plan), goals G2, G7. Decision D-052. Data: 2026-11-13 21:07 → 11-16 24:00 UTC on the feeds grid (steps 2–3; 11-14 and 11-15 test, 11-16 lockbox) and 2026-11-14, 11-15 in the simulator (step 4, the days with both a replayed book and the feeds).
Command: `polymm-feeds s5 --days 2026-11-13,2026-11-14,2026-11-15,2026-11-16 --sim-days 2026-11-14,2026-11-15` (steps 2–3 ≈ 50 s; step 4 ≈ 25 min, 3 GB). Tables: `research/s5/tables.md`, `research/s5/*.csv`. Code: `src/polymm/feeds/s5_nowcast.py`, `src/polymm/sim/nowcast.py`, tests `tests/test_s5.py`.

**Everything here is on our receive clock**: a 100 ms bin holds what had reached the VPS by then. That is the clock an engine trades on; S1–S4 were on venue time.

## 1 · The question

S4 gave a BTC price that matches the Chainlink print to 0.30 bp. The money question is different: **does the Polymarket book move toward what that price implies, and if so how fast and by how much?** If the book already prices it, the nowcast buys nothing; if the book is late, the lateness is the edge (D-040: $\hat x_t(h) = x_t + \kappa(h)(x^*_t - x_t)$).

Three steps:
- **Step 2** maps the price to a probability of Up, $p^*_t$, through the settlement rule (S2) and checks it against the outcomes and against the book.
- **Step 3** measures $\kappa(h)$: the share of the gap $p^*_t - \text{book}_t$ the book closes in the next $h$ seconds, and what else the book does with the model's moves.
- **Step 4** reruns rung 3 in the simulator with the nowcast as its fair value and reads ②.

## 2 · Step 2: the nowcast

$$s^*_t = \bar P_t + \tilde\beta_t - \mu_t,\qquad \mathbb{E}[\ln \mathrm{TWAP}_T] = \frac{\sum_{\text{printed}} \ln \mathrm{CL}_s + n_f\, s^*_t}{60},\qquad p^*_t = \Phi\!\left(\frac{\mathbb{E}[\ln \mathrm{TWAP}_T] - \ln K}{\lambda\,\sigma_t\sqrt{\tau_{\text{eff}}(m)}}\right)$$

- $\bar P_t$: the fresh average of the three perps' microprices (S4 §3c: the signal the book follows), $\tilde\beta_t$ the USDT/USD level (S3), $\mu_t$ a slow level offset. Four versions: **a** fresh perps at the S3 level ($\mu$ = 15-min median vs Chainlink); **b** fresh perps at the composite's level ($\mu$ = 60 s median vs S4's composite); **c** the late composite itself; **d** today's quoting fair value (stage 3/4, per second).
- The printed seconds are the Chainlink prints that had *reached* us (median 1.16 s late); the rest of the 60 are expected at $s^*_t$. $\tau_{\text{eff}}$ is S2's TWAP variance law, $\sigma_t$ the trailing hour of 1-minute Chainlink changes.
- **$\lambda$ is the one fitted number**, realised / predicted settlement variance on the training days: **0.950, 0.948, 0.970** per fold. S2's law holds to within 5 %.

### Checks

**Against the outcomes** (whole seconds, 95–96 windows a day; Brier, lower is better; difference model − book with a window-bootstrap band):

| Day | Brier book | Brier model b | model − book | version a |
|---|---|---|---|---|
| 11-14 | 0.1568 | 0.1584 | +0.0016 [−0.0027, +0.0061] | +0.0013 |
| 11-15 | 0.1577 | 0.1578 | +0.0002 [−0.0042, +0.0041] | +0.0005 |
| 11-16 | 0.1488 | 0.1470 | −0.0019 [−0.0042, +0.0005] | −0.0027 [−0.0053, −0.0002] |

The model's probability is **as good as the book's at predicting the outcome, not better** (one marginal day). The reliability deciles sit on the diagonal within the noise of 50–90 windows per decile. A 50/50 blend of model and book edges both on two of three days (11-15: 0.15739 vs 0.15770; 11-16: 0.14770 vs 0.14884) by 0.001–0.002: the two carry some independent information, but at the resolution horizon, which is a directional bet, not market making.

**Against the book** (version b; the gap $100p^* - \text{book}$ in ¢):

| Time to go | RMS gap 11-14 / 11-15 / 11-16 | median \|gap\| | gap beyond half the spread |
|---|---|---|---|
| > 5 min | 3.9 / 4.0 / 2.8 ¢ | 2.4 / 2.1 / 1.7 ¢ | 87 / 85 / 83 % |
| 1–5 min | 6.6 / 5.4 / 4.4 ¢ | 3.7 / 3.3 / 2.6 ¢ | 91 / 91 / 88 % |
| 10–60 s | 8.4 / 8.9 / 6.4 ¢ | 4.5 / 6.0 / 3.9 ¢ | 91 / 94 / 91 % |

The mean gap is within ±1 ¢ (the level is right), but the model and the book disagree by 2–4 ¢ most of the time, on a 1 ¢ spread. Today's fair value (d, 95 % book by construction) sits 0.55 ¢ from the mid.

**What the gap is made of** (outside the last minute): standard deviation 4.4 / 4.3 / 3.1 ¢; autocorrelation 0.96 at 1 s, 0.71 at 60 s, 0.38 at 5 min; about half its variance is a per-window constant (between-window 9.7 vs within-window 9.0 ¢² on 11-14). **The gap is a persistent disagreement with a half-life of minutes, not a book that is a second late.**

**Does the book make the model's moves?** Contemporaneous: $\Delta\text{book}$ over $h$ on $\Delta(100p^*)$ over the same $h$, outside the last minute:

| $h$ | 1 s | 2 s | 5 s | 10 s | 30 s | 60 s |
|---|---|---|---|---|---|---|
| slope (11-14 / 11-15 / 11-16) | 0.67 / 0.67 / 0.73 | 0.80 / 0.80 / 0.83 | 0.88 / 0.89 / 0.90 | 0.91 / 0.92 / 0.93 | 0.95 / 0.94 / 0.97 | 0.97 / 0.97 / 0.99 |
| R² | 0.42–0.51 | 0.60–0.67 | 0.76–0.83 | 0.83–0.90 | 0.90–0.95 | 0.93–0.96 |

The model's 1 s moves and the book's have the same size (1.5 ¢ each). Within one second the book has made two thirds of the move; 90 % in 5 s; all of it within a minute. So the mapping from bp to ¢ ($\sigma$, $\tau_{\text{eff}}$, the TWAP) is the book's own, in changes; what differs is the level.

**The lead** (the delta check): the book's *next*-second move on the model's *last*-second move has slope **0.35 / 0.32 / 0.27** with more than 5 min to go, 0.33 / 0.37 / 0.32 with 1–5 min, 0.13–0.21 in the last minute. That third is the part of a BTC move the book has not yet made when our feed shows it.

![calibration](s5/calibration.png)

## 3 · Step 3: $\kappa(h)$

$$\text{book}_{t+h} - \text{book}_t = \alpha + \kappa_h\,(100\,p^*_t - \text{book}_t) + \gamma\,(\text{book}_t - \text{book}_{t-1\,\text{s}}) + e$$

$\kappa$ estimated on each day with a 95 % band from resampling 15-minute windows; the out-of-sample R² uses $\kappa$ fitted on the days before. Version b (the others in `kappa.csv`):

| $h$ | 11-14 | 11-15 | **11-16 (lockbox)** | R² OOS 11-16 (book's own past only) |
|---|---|---|---|---|
| 0.2 s | 0.015 [0.011, 0.020] | 0.015 [0.012, 0.020] | **0.028 [0.022, 0.035]** | 3.2 % (1.8 %) |
| 1 s | 0.039 [0.028, 0.053] | 0.041 [0.031, 0.054] | **0.072 [0.057, 0.090]** | 2.1 % (0.7 %) |
| 5 s | 0.051 [0.020, 0.090] | 0.053 [0.033, 0.077] | **0.102 [0.074, 0.135]** | 0.6 % (0.1 %) |

- **The kill rule does not fire** ($\kappa > 0$ on every day, every horizon), but $\kappa$ is small: the book closes **4–7 % of the gap per second and about 10 % in five seconds**. Consistent with §2: most of the gap never closes because it is not lateness.
- In the last minute $\kappa(1\,\text{s})$ is larger and noisier: 0.24 [0.15, 0.46], 0.05 [−0.02, 0.19], 0.29 [0.16, 0.45].
- The late composite (c) has $\kappa(1\,\text{s})$ = 0.006–0.016: lagged and smoothed, it says nothing about the book's next move. Today's fair value (d) has $\kappa(1\,\text{s})$ ≈ 0.09–0.10 on a gap a quarter the size.

![kappa](s5/kappa.png)

**Reading of steps 2–3.** The book follows BTC fully and fast; it does not follow *our level*. The harvestable part is the lead: the third of each BTC move the book still has to make a second after our feed shows it. The D-040 form $x + \kappa(x^* - x)$ with one $\kappa$ on the raw gap is the wrong shape for this book: the gap mixes a persistent disagreement (do not quote on it) with a transient lag (quote on it). The right fair value for quoting is **book + $c\cdot$(model's last-second move)**, $c \approx 0.3$, not book + $\kappa\cdot$gap.

## 4 · Step 4: rung 3 in the simulator

Rung 3 (the stage-9 strategy with its selected setting per day, 75 ms latency, one seed) rerun on 2026-11-14 and 11-15 with the fair-value stream swapped and **nothing else changed**: same book, same 96 windows a day, same setting. Every run is attributed against the base stream, so ② is the same yardstick in every row (D-039). The base rows reproduce `reports/sim` to the cent (①, ②, ③, fills identical), so the differences below are the fair value's alone. Pessimistic fill model; `mm` = ①+②+④, the market-making edge without inventory; "vs base" is the paired per-window difference with its standard error over the 96 windows. USD per day on about $32 of capital locked per window in the base run.

| Day | Fair value | fills | ① | ② | ③ | ④ | mm | mm / window | vs base | ② per share |
|---|---|---|---|---|---|---|---|---|---|---|
| 11-14 | **base** (today's fair value) | 204 | 19.4 | −23.5 | −3.4 | 5.0 | **+0.9** | +0.01 | — | −1.30 ¢ |
| 11-14 | nowcast b, pure | 1719 | 6.9 | −3.4 | +198.1 | 31.5 | +35.0 | +0.36 | +0.36 ± 1.72 | −0.03 ¢ |
| 11-14 | nowcast a, pure | 1721 | 13.5 | −39.0 | +317.2 | 31.4 | +5.9 | +0.06 | +0.05 ± 1.72 | −0.31 ¢ |
| 11-14 | mix b, κ = 0.04 (fitted, 1 s) | 212 | 18.8 | −48.2 | −13.9 | 5.1 | −24.3 | −0.25 | −0.26 ± 0.14 | −2.59 ¢ |
| 11-14 | mix b, κ = 0.25 (sensitivity) | 495 | 27.0 | +33.3 | +4.4 | 9.7 | +69.9 | +0.73 | +0.72 ± 0.59 | +0.81 ¢ |
| 11-15 | **base** | 224 | 9.3 | −27.8 | −27.8 | 4.2 | **−14.3** | −0.15 | — | −1.47 ¢ |
| 11-15 | nowcast b, pure | 1478 | 12.6 | −108.2 | +138.6 | 30.5 | −65.1 | −0.68 | −0.53 ± 1.49 | −0.95 ¢ |
| 11-15 | nowcast a, pure | 1494 | 18.1 | −142.3 | +53.8 | 31.0 | −93.2 | −0.97 | −0.82 ± 1.48 | −1.23 ¢ |
| 11-15 | mix b, κ = 0.04 (fitted, 1 s) | 223 | 9.1 | −0.3 | −45.2 | 4.1 | +12.8 | +0.13 | +0.28 ± 0.17 | −0.02 ¢ |
| 11-15 | mix b, κ = 0.25 (sensitivity) | 398 | 14.9 | +33.8 | +96.1 | 6.3 | +55.0 | +0.57 | +0.72 ± 0.34 | +1.05 ¢ |
| 11-15 | **lead b**, c = 0.35 (fitted on 11-14) | 152 | 5.3 | −10.7 | +61.4 | 2.7 | −2.6 | −0.03 | +0.12 ± 0.22 | −0.86 ¢ |

(Matched fill model, same ordering, in `sim_rung3.csv`. The lead variant needs a training day for $c$, so it exists only on 11-15.)

**Reading, row by row.**

- **Base**: ①+②+④ ≈ 0 on both days (+$0.9, −$14.3). Adverse selection eats the spread: −1.3 to −1.5 ¢ per share against 1 ¢ of half-spread. This is the Gate B picture of stage 9, unchanged.
- **Pure nowcast (quote at $p^*$)**: 7–8× the fills, 3× the capital, ① shrinks to a third and ③ explodes (+$140 to +$320). Quoting 3–4 ¢ through the book is not market making; it is a directional bet on the model's level, and §2 said that level is not better than the book's. The mm term flips sign between the two days (+35 / −65, se 1.5–1.7 per window). **Reject**, as predicted by steps 2–3.
- **Mix with the fitted κ(1 s) = 0.04**: the honest D-040 strategy. −0.26 ± 0.14 on 11-14, +0.28 ± 0.17 on 11-15: **+0.01 ± 0.11 per window pooled**. Nothing. The 1-second κ moves the fair value by 4 % of a 4 ¢ gap, 0.16 ¢: it barely changes the quotes, and the little it changes them is noise.
- **Mix with κ = 0.25**: the one row that looks like edge. ② turns **positive** on both days (+$33 each, +0.8 to +1.0 ¢ per share: the fills are on the right side of the next minute), mm +0.72 ± 0.59 and +0.72 ± 0.34, **+0.72 ± 0.34 per window pooled (2.1σ over 192 windows, ≈ +$69 a day)**. Three reasons not to believe it yet: (i) κ = 0.25 was a sensitivity value, not fitted; it is one of two values tried and would have been picked on 11-14 for 11-15, so the 11-15 row is a fair out-of-sample read but of a one-bit selection; (ii) fills double, the worst window worsens (−67 vs −40), ③ is +$96 on 11-15: part of the quoting is still directional; (iii) +$0.72 on about $54 locked per window is 1.3 % per quarter hour, a number no desk believes from 192 windows.
- **Why 0.25 and not 0.04 would be the right κ for quoting**: ② is a **60-second** markout, and the κ that matters for a fill is the share of the gap the book closes over the *holding horizon*, not over one second. The gap's autocorrelation falls from 0.96 at 1 s to 0.71 at 60 s (§2): if the model is close to a martingale, about a quarter of the gap closes within the minute, which is where 0.25 comes from. The step-3 regression stopped at 5 s and so measured the wrong horizon for this use. **Next test: fit κ(60 s) on the training day and run that value.**
- **Lead b, c = 0.35** (the fair value steps 2–3 argued for): fewer fills (152 vs 224), ② per share improves from −1.47 to −0.86 ¢, mm from −$14.3 to −$2.6, **+0.12 ± 0.22 per window**: a defensive improvement in the markout, not significant on one day. It does what a lead should do (pull the quote before the book moves, so fewer bad fills), it does not create fills on the right side.

**Where the edge stands after S5.** On the measure that counts (①+②+④, pessimistic fills), today's rung 3 earns nothing; the fitted-κ nowcast earns nothing; the lead nowcast earns a little in markout and nothing significant in money; the only positive number, κ = 0.25, is a hypothesis with one bit of selection behind it and a 60-second explanation that can be tested properly (fit κ at the holding horizon, walk forward, three or more days). The simulator is now wired so that each such test is one line in `sim/nowcast.py` and 25 minutes of compute.

## 4b · Who is ahead of us in the queue after a BTC move?

Follow-up to the step-4 reading. Question: when the book reprices after a BTC move, is the size at the new best level (a) orders that were **already resting** there (a layered book: those people discovered nothing, they were always there) or (b) orders that **arrived after the move**, from people faster than us? Measured on the recorded L2 book, receive clock, for every Binance-perp move ≥ 2 bp (and ≥ 5 bp) over 500 ms, first crossing only, on the btc_15m YES token live at the time, outside the last minute; "moved" = the touch moved one tick in BTC's direction within 1 s (43–48 % of events). Script: scratch (`who_is_ahead2.py`), table `research/s5/queue_after_move.csv`, 2026-11-14 / 11-15.

Two different touches move, and they behave differently:

| | **Improving touch** (moves *into* the old spread; where an offensive quote goes) | **Retreating touch** (the level behind the old touch; where the stale side retreats to) |
|---|---|---|
| size there before the move | **0** (100 % of events; the spread was 1 ¢) | **median 440 shares**, populated in 97–99 % of events |
| share of the size at 1 s that was already resting | 0 % | **84–88 %** |
| added in the first 300 ms / 300–1000 ms | 15–22 % / 78–85 % | 6–11 % / 24–30 % |
| median size at 133 / 300 / 500 / 1000 ms | 0 / **0** / 10–25 / 140–270 | 280 / 200 / 150 / 110 |
| first order arrives after our perp receive (p10 / median / p75) | **100–200 / 440–560 / 700–800 ms** | — |
| nobody there yet at 300 ms | **64–74 %** of events | — |

And the **old touch** (the stale level the book leaves): median 50–73 shares before the move, 10–20 at 133 ms, **0 at 300 ms** on both days and both thresholds. The stale touch is taken or pulled within 130–300 ms of our feed receiving the move (≈ 250–430 ms after the Binance print).

**Reading.**
- On the improving side the answer to "were they always there?" is **no**: the level is empty, the first order shows up a median ~0.45 s after we know, and at a 300 ms reaction time we are **first in the queue two times out of three**. The fast tail (10 % under 100–200 ms) is who beats us. This corrects §4's "we go to the back of the queue": that is true only on the retreating side.
- On the retreating side the answer is **yes**: the book is layered, 440 shares sit one tick behind the touch, and a quote that retreats joins behind them. That is the defensive move and the queue there does not matter much (it is where we go to avoid being hit, not to be filled).
- The stale touch empties at about the speed our feed arrives: the takers and the cancellers of stale quotes act within 130–300 ms. A 300 ms reaction pulls the stale order in time only when it sits one tick or more behind the touch, which is what rung 3's hysteresis does; at the touch itself we are late.
- Why the offensive half still earns nothing in the simulator, given that the engine credits an empty level (queue position on arrival = the level's size, 0 here): being first at the new bid after an up-move is worth money only if someone **sells** into the up-move. The aggressive flow after an up-move is buying (that is what emptied the stale asks); the sellers who would fill the new bid are the reversal, i.e. informed, flow. The queue is not the constraint; **the direction of the flow in the second after the move is**. That is measurable (trades at the improving level in the next 2 s, signed) and is the right next check before any more latency work.

## 5 · Limits

- Three feed days (one weekday) for steps 2–3; two simulator days.
- The nowcast ticks sit on the 100 ms receive grid: the engine sees a move up to 100 ms after it reached the VPS.
- $\sigma$ is the trailing hour of Chainlink; the book may use a forward-looking vol. The level disagreement is measured, not explained (σ, skew, or the book's own risk premium are the candidates).
- One bootstrap unit (the 15-minute window) for every band; the κ regressions use overlapping bins, so the bands lean on the block structure.

## 6 · Skill note (CLAUDE.md §7, skills 3 and 5: fair-value construction and lead–lag)

A desk never quotes on a gap to its model until it has split the gap into **lateness** (the venue has not yet made a move the signal shows) and **disagreement** (the venue prices something the model does not). The split is a persistence check (autocorrelation, half-life, between- vs within-window variance) plus the two regressions here: contemporaneous catch-up by horizon and the lead of last-period changes. Lateness decays in seconds and is harvestable defensively (cancel, re-centre); disagreement lives minutes and is a directional bet. The common mistake is to see a 4 ¢ RMS gap and a 0.3 bp price, and to quote at the model.
