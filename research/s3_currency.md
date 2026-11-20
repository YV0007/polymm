# S3 · The settlement currency: USDT venues vs a USD contract

Nowcast A1.1, stage S3 → goal G5. Decision D-050. Data: 2026-11-13 21:07 → 11-16 00:00 UTC, 50 hours, 193 resolved windows (weekend).
Command: `polymm-feeds s3 --days 2026-11-13,2026-11-14,2026-11-15` (≈ 7 s). Tables: `research/s3/tables.md`, `research/s3/*.csv`.

## 1 · Why this stage exists

The market settles on Chainlink **BTC/USD**. Our fastest sources (Binance perp and spot, OKX, Bybit) quote **BTC/USDT**:

$$\ln(\text{BTC/USD}) = \ln(\text{BTC/USDT}) + \ln(\text{USDT/USD}), \qquad \beta_t \equiv 10^4 \ln(\text{USDT/USD})$$

A USDT price therefore reads high by $-\beta_t$. If that is not removed, the nowcast sits several bp off the strike's currency. That is ~13 ¢ on an at-the-money token 5 minutes before the end, and ~21 ¢ per bp in the last 30 s (S2). Coinbase gives $\beta_t$ directly (its USDT-USD book) and a USD BTC price to check against.

## 2 · The answer in five lines

1. **USDT traded below a dollar**: 0.99887 → 0.99940 over the two days, so **USDT venues read 6–11 bp above USD** (median 7.3 bp).
2. **It moves slowly**: at every horizon from 1 s to 1 h its moves are **1–2 % of BTC's**. Inside a 15-minute window it shifts a median 0.15 bp and at most 2 bp, against a settlement uncertainty of ~28 bp at the window start.
3. **The gaps split cleanly into currency + premium.** Binance spot − Coinbase follows $-\beta$ one for one (slope −0.97, R² 0.89), leaving a spot premium of −0.25 bp, i.e. none. **The perps trade a steady ~5 bp below spot** (−4.8 to −5.1 bp after the currency). Coinbase and Chainlink agree to −0.02 bp (±0.6).
4. **The conversion is worth 2 bp of settlement error.** Rebuilding `finalPrice` from the venues: no conversion, median 2.3 bp off, worst 7.8 bp; with any level correction, 0.18–0.21 bp, worst 1.0–1.5 bp.
5. **Decision (checkpoint): treat the currency as a slow level, carried by a smoothed live β.** Converted composite = composite + β (60 s trailing median) − the trailing 15-min median of what is left against Chainlink. It gives the best tails: worst rebuild 1.02 bp vs 1.28 bp for S2's slow level. Fallback without Chainlink: anchor on Coinbase USD, worst 1.47 bp.

## 3 · The currency itself

| Day | median β | 5–95 % | min … max | changes per hour | USDT/USD |
|---|---|---|---|---|---|
| 11-13 (evening) | −11.4 bp | −12.0 … −10.4 | −12.0 … −10.3 | 35 | 0.99887 |
| 11-14 | −9.6 bp | −10.8 … −6.7 | −10.9 … −5.9 | 31 | 0.99904 |
| 11-15 | −6.0 bp | −7.1 … −4.8 | −8.2 … −1.0 | 21 | 0.99940 |

The book has a 0.1 bp tick and a one-tick spread, and updates ~20–35 times an hour.

**Two thin-book blips on 11-15:** +2.5 bp for 4 s at 05:51, and +5.8 bp for 2 s at 12:08 (it then settled 2 bp higher). Raw β passed live into the nowcast would turn them into fake BTC moves; a 60-second trailing median of β removes them.

| Horizon | 1 s | 10 s | 60 s | 5 min | 15 min | 1 h |
|---|---|---|---|---|---|---|
| β, std of the move | 0.02 bp | 0.05 | 0.10 | 0.22 | 0.39 | 0.78 |
| BTC (Binance perp), std of the move | 1.16 bp | 3.9 | 9.6 | 21.5 | 39.2 | 84 |
| **β as % of BTC** | **1.9 %** | 1.3 % | 1.1 % | 1.0 % | 1.0 % | 0.9 % |
| share of horizons where β moved at all | 0.7 % | 5 % | 18 % | 46 % | 73 % | 94 % |

![currency horizons](s3/currency_horizons.png)

## 4 · The gaps: currency and premium

All in 1-minute means. That takes out the sub-second timing differences between venues and keeps the slow level.

| Gap | median | currency part $-\beta$ | **premium** (gap + β) | premium 5–95 % | slope on β (levels) | R² levels | slope on β (15-min changes) | R² 15-min |
|---|---|---|---|---|---|---|---|---|
| Binance perp − Coinbase | 2.7 bp | 7.3 | **−4.8** | −5.7 … −3.5 | −0.97 | 0.88 | −0.76 | 0.14 |
| Binance spot − Coinbase | 7.1 bp | 7.3 | **−0.25** | −1.2 … +0.9 | −0.97 | 0.89 | −0.82 | 0.21 |
| OKX perp − Coinbase | 2.1 bp | 7.3 | **−5.1** | −6.1 … −3.9 | −1.03 | 0.90 | −0.68 | 0.13 |
| Bybit perp − Coinbase | 2.7 bp | 7.3 | **−5.0** | −6.2 … −3.5 | −1.03 | 0.86 | −0.73 | 0.13 |
| composite − Chainlink | 2.5 bp | 7.3 | **−5.0** | −5.7 … −4.1 | −1.05 | 0.95 | −0.72 | 0.22 |
| Coinbase − Chainlink (both USD) | −0.02 bp | — | −0.02 | −0.6 … +0.5 | −0.04 | 0.04 | — | 0 |

![currency gaps](s3/currency_gaps.png)

How to read it:
- **Over two days, the currency is the whole level story.** The slope is −1 within 5 % for every USDT venue, with R² 0.86–0.95 in levels. The top panel shows the gaps riding the green line.
- **Over 15 minutes it explains little** (R² 0.13–0.22): β barely moves in 15 minutes, so the gap's short wiggles come from the perp premium and venue noise.
- **The perp premium is negative and steady (~−5 bp).** The perps trade at a discount to spot. It is not funding pressure: OKX funding on 11-16 was a median +0.13 bp per 8 h (−0.4 … +0.6). Under the standard funding formula $F = P + \operatorname{clamp}(I - P, \pm 5\,\text{bp})$ with $I = 1$ bp per 8 h, a −5 bp premium gives funding ≈ 0, and a 5 bp gap is inside the round-trip cost of a spot–perp arbitrage, so nothing pulls it back. It is the second level in the conversion, and it moves too (−6 … −3.5 bp), so it needs its own slow estimate, not a constant.
- **It is a level, not the perp's lead.** Binance perp − spot, by spot's move over the previous 10 s: −4.54 bp when flat (±1 bp), −4.53 after falls > 5 bp, −4.41 after rises > 5 bp (weekend; Monday −4.88 / −4.70 / −4.46). A lead would make the gap follow the move's sign and vanish when flat; the slope is 0.01–0.04 bp per bp. The conversion's 15-minute median shifts the level only, so the lead in the changes passes through.
- **Chainlink is a USD price at Coinbase's level** (−0.02 bp). That is consistent with S2's venue mix: the USDT venues' currency effect is removed inside Chainlink's aggregation.

## 5 · The decision test

The venue composite (lagged 0.57 s, S2) converted to Chainlink's USD level four ways. Tracking Chainlink every second, and rebuilding `finalPrice` as the mean over $[T-62, T-3]$:

| Conversion | 1 s tracking, median / p95 | Rebuild median | p95 | **max** | within 0.5 bp |
|---|---|---|---|---|---|
| none (USDT as is) | 2.51 / 6.25 bp | 2.28 bp | 6.05 | 7.77 | 13 % |
| slow level: trailing 15-min median of composite − Chainlink (S2) | 0.31 / 1.16 | 0.186 | 0.71 | 1.28 | 88 % |
| live β + slow premium | 0.30 / 1.11 | 0.184 | **0.60** | 1.12 | 90 % |
| **live β (60 s median) + slow premium** | 0.30 / 1.12 | 0.183 | 0.62 | **1.02** | 89 % |
| Coinbase USD anchor (no Chainlink for the level) | 0.32 / 1.17 | 0.209 | 0.69 | 1.47 | 86 % |

**Decision rule of the plan:** correct live if β's 1–60 s moves are comparable to BTC's. They are 1–2 %, so **the currency is a slow level**. We still carry it with live β, smoothed over 60 s, because it costs nothing, is recorded, and trims the rebuild's tail by 20 %. The premium stays a trailing 15-minute median.

**Why keep the Coinbase anchor:** it needs no Chainlink feed at all for the level, and loses only 0.02 bp at the median. It is the fallback for Chainlink outages and the cross-check when the two disagree.

## 6 · Consequences

- **G5 met:** one table (§5), one decision (D-050). For the S4 nowcast, the conversion is:

$$\hat s^{\text{USD}}_t = c_t + \tilde\beta_t - \operatorname{median}_{15\,\text{min}}\big(c + \tilde\beta - \mathrm{CL}\big), \qquad \tilde\beta_t = \operatorname{median}_{60\,\text{s}}\beta$$

  Here $c_t$ is the composite lagged 0.57 s.
- The **perp premium (−5 bp) is not currency**, so it must not be "corrected" with β. Treating the whole perp gap as currency would be wrong by 5 bp.
- If the composite ever includes Coinbase or another USD venue, it needs no β, only its own small premium.
- **Risk to watch:** USDT is a stablecoin. A de-peg would move β by tens of bp within minutes. The live β is the guard; a sanity alarm on |β| > 30 bp belongs in the engine.

## 7 · Limits

- **Weekend first, then one weekday.** The data starts 2026-11-13 21:07 UTC (Friday evening, when the external feeds went live, D-042) and the first run used the parsed days available, Fri evening–Sun. Monday 11-16, rerun on its own (95 windows): β median −9.95 bp (USDT 0.9990), perp premium −4.87 (Binance), −4.84 (OKX), −4.56 (Bybit), spot premium +0.02, Coinbase − Chainlink −0.12 bp; rebuild worst error none 7.6 · slow level 1.75 · **live β 60 s median 0.96** · Coinbase anchor 1.15 bp. The decision holds on a weekday, and the slow-level-only method's tail is worse there.
- **A 27 bp β spike on Monday** (min −38 bp, a thin-book print): raw β would have passed it into the nowcast as a 27 bp BTC move; the 60 s median removed it. Keep the |β| > 30 bp alarm at the engine, but as a sustained-level check, not a single print.
- **Two blips in two days** on a thin book; the 60 s median handles them, but a longer sample will show how often they happen.
- The rebuild test reuses S2's lag and window; errors under ~0.2 bp are at the resolution of our 1 s Chainlink prints.

## 8 · Skill note (CLAUDE.md §7, skill 5: settlement currency and basis)

A desk separates **currency basis** (USDT/USD) from **instrument basis** (perp vs spot, driven by funding) because they have different drivers and speeds, and correcting one with the other is a classic silent bias. The workflow: measure each leg against an independent anchor (here Coinbase USD), check the slope is −1 before trusting a decomposition, and decide live vs slow by comparing each leg's variance with the price's at the horizons the model trades on.

The common mistakes:
- assuming USDT = USD;
- folding the perp discount into the currency;
- feeding a thin stablecoin book raw into a fast model.
