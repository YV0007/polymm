# Venue screen: where else is there maker money on Polymarket, from public tape only

Full report with every table: [`research/screen/summary.md`](screen/summary.md) (figures and CSVs beside it). Code: `src/polymm/screen/`
(`python -m polymm.screen universe | pull | measure | report`), tests `tests/test_screen.py`. Data: pulled 2026-11-19 09:30–11:30 UTC,
read-only public APIs (Gamma, CLOB book and price history, Data API trades and open interest), nothing recorded by us.
Universe: the top 2 100 open markets by 24 h volume (31.0 M USD/day, 38 k USD/day of liquidity rewards) plus the last closed windows of the
crypto Up/Down series; sample: 401 markets in 37 families, per market one book snapshot, 24 h of 1-minute prices, 7 d of 5-minute prices,
the last ≤ 3 000 taker trades with wallets (300 k trades in all), open interest.

## Question

Everything measured so far is BTC 15m, where the average maker nets ≈ 0 (D-045) and the money goes to ~100 taker wallets (D-055). Is that the
venue, or that market? **Where on Polymarket does a resting quote keep the most per unit of capital, and is what we see there believable?**
A proxy answers it: the maker's markout $M_\tau = h - a_\tau$ reconstructed from taker prints alone, calibrated on BTC 15m where the truth is known.

## Answer in five numbers

| | |
|---|---|
| calibration on BTC 15m, 65 windows, tape-mid proxy vs book truth (D-045) | $h$ 0.88 vs 0.84 ¢; $a$ 0.33 (1 min) / 0.80 (5 min) vs 0.79 (60 s); $M$ +0.74 / +0.13 vs +0.05 |
| the 84 markets with enough evidence (≥ 50 marked trades over ≥ 4 h, a book), 113 k USD/h of taker flow | volume-weighted $M^*$ = −0.17 ¢/share ($h$ 0.61, rebate +0.12): the average resting maker loses, venue-wide as on BTC 15m |
| per market | 34 of 84 have a markout interval above 0, 1 below; median score +1.2 % of 1 000 USD/day, median lower bound −0.3 % |
| where the credible positives sit | tech_finance 9/12 (Anthropic market-cap ladder, NVIDIA CEO), esports 3/5, NBA 2/4, economics 3/9; crypto_levels 2/11, geopolitics 1/7, politics 1/6 |
| what the venue pays makers to be there | 38 k USD/day of rewards, 86 % of it on tech_finance, culture, geopolitics, politics; in the ranked sample rewards are 476 USD/day against 762 USD/day of modelled markout income |

Score = (markout + rebate) × fills + reward share, per 1 000 USD quoted, with fills = taker flow × our share of the touch, capped at 10 turns
a day. It is a per-day *rate on capital*, the quantity D-017 ranks by, and optimistic: FIFO puts a new quote last, not pro rata.

## Where the money seems to be, and why

- **Thin-touch, high-flow event ladders (tech_finance).** The Anthropic market-cap buckets and the NVIDIA-CEO markets trade 1–17 k USD/h
  with 1–150 USD resting at the touch on 0.1 ¢ ticks. The markout per share is small (median 0.08 ¢) but the maker gets nearly every print,
  so 9 of 12 markets score above zero with intervals that stay above zero (1.5–25 %/day on 1 000 USD at 10 turns). The catch is in the
  same family: the single largest market, "market cap below 1.25 T" at 17 k USD/h, loses 1.45 ¢/share with the whole interval below zero.
  The flow is biggest exactly where it is informed. Same lesson as D-055, different market.
- **In-play sports with a 1 ¢ tick (esports, NBA, EPL).** Markouts of 0.4–1.1 ¢ with intervals above zero in 7 of 13 ranked markets:
  the tick is wider than the fair spread, so the maker earns the tick floor and the price moves in jumps the book has already widened for.
  Fills are the problem: 1–13 k USD rests at the touch, our share is 5–30 %, so the score is 0.1–13 %/day. Cricket and tennis show larger
  markouts (1–7 ¢) on 2–30-tick spreads but with intervals that cross zero; one afternoon of a few matches is not evidence.
- **Macro and Fed markets (economics).** Markouts of 0.05–0.19 ¢ on 0.1 ¢ ticks, 3 of 9 above zero, and 300 USD/day of rewards per market.
  But 300 k USD sits at the touch on the Fed ladder, so a 1 000 USD quote gets 0.3 % of the fills and 0.3 % of the reward: a professional
  reward-farming queue is already there. Capital-heavy, not for us at this size.
- **Rewards.** 64 of 401 sampled markets pay rewards; where they do, the share for 1 000 USD inside the max spread is median 0.36 %/day,
  so a reward-only quote earns 10 %/month before its term ②. It is the second income line, not the first, and it is where the depth is.
- **Where the proxy says no.** BTC and ETH 1-hour and 1-day Up/Down (−0.7 to −3.9 ¢), NHL (−1.0 ¢), the BTC price-level ladder (11 ranked,
  2 above zero, volume-weighted −0.09 ¢): every market whose fair value moves with an external price that other people see first behaves
  like BTC 15m. Weather and NCAA show large nominal markouts on no fills and are not ranked.
- **Two structural reads.** Across 220 markets, quoted spread and 5-minute jump rate have Spearman 0.51: makers already widen where the
  price jumps. The half-spread earned and the top-10 taker share have Spearman −0.01: *nobody prices counterparty concentration*, which is the
  thing D-055 found to carry the money. Finer ticks halve what a maker keeps: median $M^*$ 0.05 ¢ on 0.1 ¢-tick markets vs 0.26 ¢ on 1 ¢ ticks.

## What the proxy cannot see

- **Queue position.** The fill share is $1000/(1000 + \text{depth at touch})$, pro rata. Real matching is FIFO: a new 1 000 USD quote behind
  10 k USD at the touch fills last and only in sweeps, which is the toxic part of the flow (CLAUDE.md §4). Every score is an upper bound.
- **Rewards competition.** The reward share uses today's depth within the max spread; a new quoter changes it, and the farmers who hold the
  Fed ladder will not leave. Reward rates per market are the Gamma snapshot and change daily.
- **Hedging and inventory (term ③).** Nothing here nets inventory across the Anthropic ladder or an NBA game's three markets; the score counts
  only ① + ② + ④, per D-039. A 25 %/day score on a 0.1-probability bucket is a 10-turn churn of a token that goes to 0 or 1 at the end of the day.
- **Resolution risk and capital lock.** Days to end is reported, not priced: a tennis match is capital for a day, a Fed market for a month,
  "Trump out before 2027" for six weeks, and the UMA dispute tail is on us in every one.
- **One afternoon.** Each ranked market has 6 h to 11 months of tape (median 4 days for sports, 16 days otherwise, the last ≤ 3 000 trades) and one book snapshot; the bootstrap is over hour blocks, and
  intervals on 4–8 blocks are honest but wide. The tape mid is unavailable where buys and sells do not alternate within 10 minutes (most sports),
  and the 1-minute history mid is then stale on anything that moves: the calibration row shows the direction of that bias (optimistic by 0.1–0.7 ¢
  on a fast market).

## Reading for the plan

The venue has no family where the average resting maker is paid; the money is market-by-market, in thin-touch high-flow ladders and
tick-floor sports, and it is the same trade as on BTC 15m: a small positive spread term against a flow whose toxic part is concentrated.
So the stack we are building transfers: markouts by counterparty, a cancel rule on the external price (for anything with an external price),
queue-aware fill modelling and reward economics. What changes is the *selection* step: the screen should run on recorded books, not one
snapshot, for the 30–50 markets this proxy flags, before any of them gets a quote. The BTC 15m recorder is the template; the candidate list
is `research/screen/top30_markets.csv`.

> note (skill 7): this is *liquidity-program economics* and market selection. A desk ranks venues and instruments by expected P&L per unit of
> capital, $\pi_j/\text{capital}_j$ with $\pi_j \approx \lambda_j(\bar h_j - \bar a_j) + R_j$, and reads three things before the number: how the
> fills were modelled (pro rata here, FIFO in life: the number is a ceiling), whether the reward $R_j$ survives one more quoter (it is split by
> depth), and what the capital is locked into until resolution. The common mistake is to rank by the point estimate: one afternoon of a tennis
> match gives +265 %/day with an interval from −35 to +480. We rank by the lower bound, require ≥ 50 marked trades over ≥ 4 hours, and keep
> the per-share markout and the fill rate separate, because a market with 0.08 ¢ and 20 k USD/day of fills and one with 5 ¢ and 500 USD/day
> of fills need different capital, different queue tactics and different risk.

## Limits

Public tape only: no book history, so spread and depth are one snapshot and markouts are against a reconstructed mid; the calibration shows
the tape-mid version within 0.1 ¢ on the half-spread and 0.1–0.7 ¢ optimistic on the markout at 1–5 min for a fast market, and the 1-minute
history mid is worse (−0.25 vs +0.05 truth). Sample of 401 markets with at most 18 per family (65 BTC 15m windows), one afternoon, families by
slug and tag rules; score assumptions (1 000 USD, 10 turns, pro rata fills, today's rewards) are knobs in `measure.py`. The venue's long tail
(offsets past ~2 000) is excluded; it trades ≈ 0. Fees and rebates from Gamma's per-market schedule (`feesEnabled` on nearly all sampled
markets); the rebate term is $100 \cdot \text{rebate} \cdot \text{fee} \cdot P(1-P)$, the taker-fee formula, not a measured payout.
