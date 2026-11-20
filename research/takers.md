# Taker forensics on BTC 15m: who takes the makers' adverse selection

Full report with every table: [`research/takers/summary.md`](takers/summary.md) (figures and CSVs beside it). Code: `src/polymm/takers/`
(`python -m polymm.takers build | wallets | report`), tests `tests/test_takers.py`. Decision D-055. Data: 2026-11-06 → 11-18, 13 days,
987 k taker fills with the wallet on 99.97 %, Binance spot on its own clock, Polymarket match time as the fill time.

## Question

The maker study (D-045) showed the average maker nets ~0 and that the winners differ in term ② (adverse selection), not spread. This
study turns the same fills around: **who takes that money, how fast after Binance, is it a few wallets or the crowd, and can a maker
filter it with something it can see before the fill?**

## Answer in five numbers

| | |
|---|---|
| makers' term ② at 60 s, 13 days | 238.6 k USD (18.4 k/day); 297 k at 1 s; takers paid 359 k of fees for it |
| top 10 / 20 / 50 / 100 taker wallets | 40 / 52 / 78 / 100 % of it, with 12 / 18 / 28 / 35 % of volume |
| without the top 100, the average maker nets | +0.69 ¢/share at 60 s (all fills: +0.04); term ② on the rest = 0 |
| persistence, days 1–6 → 7–13 | Spearman 0.67 on USD taken; top 20 still positive 19/20, taking 41 % of the second half |
| cancel rule "BTC moved ≥ 1 bp against the quote in the last 2 s, seen 150 ms before" | avoids 30 % of term ② for 17 % of volume; maker net on the rest 0.04 → 0.15 ¢ |

## What the toxic flow is

- **Followers (50 wallets, 14 % of volume, 38 % of the money, 2.15 ¢/share).** They trade in the direction BTC moved over the previous 0.5–5 s:
  mean pre-move 0.83 bps at 1 s and 1.26 at 5 s against 0.13 / 0.26 for the crowd, active 13/13 days, round the clock (hour entropy 0.99),
  regular clips, up at 60 s on 9–13 of 13 days each. **They are not fast.** On fills after a ≥ 3 bps move, 80 % of the move had happened
  1–1.5 s before the fill, the same as everyone; they are only slightly earlier than the crowd and no wallet with ≥ 100 fills reacts within
  500 ms. Their edge is in *following consistently*, into a book that S1 showed under-reacts to large moves (pass-through 0.37 ¢/bp for big moves).
- **Diffuse block.** 6 744 small wallets (< 100 fills, 15 % of volume) take 64 k USD at 1.41 ¢/share with no Binance signature at all
  (three whales with < 75 fills took 35 k of it in 1 000-share clips); 1 093 "flat" wallets (60 % of volume) take 90 k at 0.48 ¢, which the
  spread about covers. Together ≈ 65 % of the money on ≈ 75 % of the volume, with nothing in the previous seconds of BTC to see it by.
- **Nobody anticipates BTC.** The post-fill BTC move is ≈ 0 at 1–5 s for every class. The "informed_other" class (15 wallets, 0.8 % of volume,
  5.3 ¢/share) and the whales win at 60 s without a BTC signature: their information is about the Polymarket book or the last minutes, not about BTC.
- **Noise exists and pays** (71 wallets, 7 % of volume, −0.89 ¢/share at 60 s: the makers' only reliably profitable counterparties).

## Reading for the plan

Term ② is half a Binance-lag phenomenon on a 0.5–5 s scale and half diffuse. The lag half is what the fair-value forecast (D-054: the gap feature)
and a Binance-conditioned cancel rule address; **its benchmark is now a number**: a plain rule already avoids 30 % of term ② for 17 % of volume,
and the harness has to beat that. The diffuse half is the Glosten–Milgrom floor of this market: no timing signal will remove it, only the spread,
the last-minute rules (D-033, D-045) and market selection can. No millisecond race is needed: the takers that matter are seconds behind Binance.

> note (skills 1, 3, 6): this is *flow segmentation* / counterparty analysis. A desk never designs quotes for "the average taker": it asks
> which flow is toxic, whether toxicity persists by counterparty (it does, ρ = 0.67 → it is a property of the wallet, not luck), and what
> ex-ante observable separates it (here the last 2 s of BTC, nothing for the rest). The common mistake is to read a positive 1 s markout
> as information: a 1 000-share sweep moves the mid itself; we classify on the 60 s interval and check against the BTC-implied fair value
> for that reason (the `impact` class, 3.5 % of volume, wins at 1 s and loses at 60 s).

## Limits

13 days; mid as the markout reference (the fair-value version agrees); two venue clocks without a measured offset (NTP, a few ms, far below
the 0.5–5 s timing); one firm may run several wallets, so concentration is a lower bound; the cancel rule is measured on fills that happened,
not simulated with queue position; liquidity rewards invisible.

## The followers' trigger (partial, 15-minute study 2026-11-19)

Code `src/polymm/takers/trigger.py` (`python -m polymm.takers trigger`); tables `reports/takers/trigger/`, figures `research/takers/trigger_lr.png`, `trigger_surface.png`, CSVs `trigger_lr.csv`, `trigger_surface.csv`. Control = the fills of every other classified wallet, so every ratio is "relative to the crowd's fills", not to clock time (no 1 s state series was built; exposure by time is the open item).

- **The rule, one formula.** Logistic on the test days 11-13 → 11-18 (AUC 0.747, base rate 21 %), three features carry it:
  $\text{logit}\,P(\text{follower}) = -1.68 + 0.52\,\tilde r_{1s} - 0.04\,\tilde g + 0.29\,\widetilde{\ln \tau}$ (standardised: $r_{1s}$ mean 0.19 bps sd 1.17; gap mean −0.70 ¢ sd 3.8; $\ln\tau$ mean 5.57 sd 0.96), AUC 0.681 alone. The full nine-feature model adds hit-side depth (coefficient −0.52, drop-one AUC 0.747 → 0.709): **they hit thin touches**. The BTC-implied gap to fair (1.45 ¢/bp approximation) adds nothing once the 1 s move is in (drop-one 0.747 → 0.747); the 5 s move and the minute add nothing either.
- **Threshold.** The likelihood ratio follower/crowd crosses 3 at a 1 s pre-move of **2 bps** in the taker's direction (bins 2–3 bps 3.1×, 3–5 3.5×, 5–8 3.7×, > 12 4.8×); at 1–2 bps it is ≈ 2×, at 0.5–1 ≈ 1.5×, and negative moves 0.5×. Above 2 bps sit 12.7 % of follower volume vs 4.2 % of the crowd's. The gap's ratio peaks at only 1.8× (1.5–3 ¢ in their favour) and falls back to 1.0 above 5 ¢: they do not wait for a large gap, they act on the fresh move.
- **Who they hit.** Median depth on the hit side 46 shares vs 134 for the crowd; their order is 53 % of the touch (crowd 10 %); time to expiry median similar (≈ 300 s). Move age on fills after a ≥ 3 bp move: median 1.5 s, same as the crowd (`dist.csv`).
- **One rule or several.** k-means (k = 3) on the 50 wallets: 29 wallets / 119 k fills with a mean 1 s pre-move of 0.59 bps and 23 % of fills after a ≥ 1 bp move (25-share clips); 13 wallets / 24 k fills at 1.76 bps and 54 % after a move (7-share clips: the purest Binance followers); 8 wallets / 24 k fills at 0.98 bps, trading earlier in the window (median τ 712 s). Two behaviours, then: a sharp small-clip Binance follower and a softer, larger, mixed-signal one.
- **Not finished.** Exposure-normalised intensity by clock time (the surfaces in `surface_pre_age.csv` / `surface_gap_tte.csv` are relative to the crowd's fills); the per-wallet clusters were not checked for stability across days.

## Can we see the wallet in time? (partial)

Started and cut by the time budget on 2026-11-19: an API-only probe of the Data API's delay in showing a fill with its wallet ran for
160 s and saw no new fill in that window, so there is no latency number yet; the rows it saw carried the wallet. The faster path to test
offline is our own RTDS `activity` feed (`poly_activity` rows carry `proxy_wallet` and the trade time). Details and what remains:
[`research/takers/live_latency.md`](takers/live_latency.md).
