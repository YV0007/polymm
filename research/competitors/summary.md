# Who we compete against on BTC 15m: the incumbent makers, their pick-off exposure, and the race after a Binance jump

Days: 2026-11-06 → 2026-11-18 (13). 2,000,040 maker fills (one per print × maker wallet) from 3,360 wallets, the Data API's
rows minus the taker row, priced on the stage 4 book (D-024, D-045 join: maker sizes add up to the print on 100 % of matches, sides agree 100 %).
Binance spot on its venue clock around every fill; fill time = Polymarket match time. Units: ¢ per share unless USD or bps. Maker view: h spread earned,
M_τ markout (terms ① + ②), a_τ = h − M_τ adverse selection, reb = estimated maker rebate (not counted in net). "in-state" = BTC had moved ≥ 1 bp against the
maker's fill over the last 2 s, ending 150 ms before the fill (the state a Binance-aware maker cancels in; D-055's rule from the taker side).

## Headline

- **The maker population earns the rebate and nothing else.** Spread earned 287,734 USD, adverse selection 238,613, net at 60 s
  **11,790 USD** (+0.035 ¢/share) over 13 days; estimated rebates 71,876. 446 wallets with ≥ 200 fills carry 95 % of maker volume.
- **The 103 two-sided makers (51 % of volume) net 21,644 USD + 38,939 rebate ≈ 4,660 USD/day for the whole group**,
  11 of them significantly positive (12 % of volume, +0.49 ¢/share, 17,979 USD + 9,289 rebate), 30 significantly negative (1.3 % of volume), the rest flat.
  The largest (`0x7e53…a456`, 3.7 % of volume) nets +0.49 ¢ [0.30, 0.60] + 0.22 rebate ≈ 675 USD/day.
- **The race after a Binance jump is won by the makers.** 16,974 jumps of ≥ 3 bps in 1 s: the stale touch is repriced or gone after **253 ms** (p25 112, p75 569),
  the first taker trade on the stale side comes after 609 ms; takers win the race on 25 % of jumps, but the money at stake is small:
  the stale-side fills before the touch moved cost the makers 4,421 USD of adverse selection over 13 days (stake proxy 30,362), **≈ 2 % of term ②**.
  Jumps are handled; the money leaks in the slow 0.5–5 s drift (D-055's followers).
- **The incumbents do not use a Binance cancel.** In-state volume share is 16.6 % over all fills; the significant winners sit at 14.3 %, the flat
  two-sided makers at 12.5 %, the losers at 25.2 % (figure). The winners even net +0.34 ¢ on their in-state fills; the losers −2.11. Winning is not about
  cancelling on Binance; it is about what the quote looks like (level, spread state, minute) and whom it meets.
- **Where the money is left.** In-state fills carry 30 % of all adverse selection on 17 % of volume and net **-0.51 ¢/share**
  (= 28,559 USD over 13 days, 2,197 USD/day across all makers, that a cancel would have kept; 1 s / 1 bp: 32,700 USD on 11 % of volume).
  For a maker with 3 % of the volume that is ≈ 75 USD/day, ≈ +0.10 ¢ per share on everything it trades. Beyond that: fills **behind the touch** (swept levels, 13 % of volume) net +0.55 ¢ while
  fills at the touch net -0.02 and price-improving fills -0.38; books of **3+ ticks** net +1.23 ¢ (6 % of volume) against -0.05 at 1 tick (87 %);
  **minutes 8–11 lose** (-0.51 ¢ at minute 9) while minutes 12–13 and 0 earn (+0.51, +0.29).

**Reading for the plan.** The competition is a few dozen round-the-clock bots quoting the 1-tick touch, fast enough on jumps (250 ms) and not reading
Binance for cancels; as a group they clear ≈ 0 before rebates. The free money is not in speed: it is (1) the slow-drift state, worth ≈ 0.1 ¢ per share on
everything a Binance-aware quoter trades (≈ 2.5 k USD/day across the market), (2) quoting deeper than the touch and in wide-spread states, where fills
net +0.5 to +1.2 ¢, (3) not quoting minutes 8–11 and quoting 12–13. These are exactly the levers of the fair-value harness (where to centre) and of the
quoting rules on top of it. The rebate, ≈ 0.22 ¢/share, is bigger than any of the incumbents' net edge except the very top.

## The incumbents (makers with ≥ 200 fills)

| style | fills | vol_pct | h | M1 | M60 | a1 | a60 | reb | net60_usd | reb_usd | in_state_vol_share | in_state_a60_share | M60_out_of_state |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| mixed | 336179 | 26.03 | 0.82 | -0.01 | 0.19 | 0.83 | 0.59 | 0.20 | 15,816 | 17,945 | 0.19 | 0.49 | 0.38 |
| one-sided | 361569 | 22.50 | 0.89 | -0.51 | -0.36 | 1.40 | 1.21 | 0.20 | -24,797 | 14,857 | 0.22 | 0.31 | -0.16 |
| two-sided | 1302292 | 51.47 | 0.85 | 0.17 | 0.13 | 0.68 | 0.66 | 0.22 | 20,771 | 39,074 | 0.13 | 0.20 | 0.15 |

Two-sided makers split by the 95 % interval on their 60 s net:

| group | n | vol | h | a60 | M60 | in_vol | M60_in | behind | last2 | net | reb |
|---|---|---|---|---|---|---|---|---|---|---|---|
| winners (95 % above 0) | 11 | 11.87 | 0.97 | 0.37 | 0.49 | 0.14 | 0.34 | 0.15 | 0.21 | 17,979 | 9,289 |
| flat | 62 | 38.15 | 0.80 | 0.70 | 0.07 | 0.13 | -0.02 | 0.13 | 0.16 | 8,542 | 28,443 |
| losers (95 % below 0) | 30 | 1.31 | 1.02 | 2.12 | -1.16 | 0.25 | -2.11 | 0.16 | 0.10 | -4,877 | 1,208 |

Top 25 by volume:

| wallet | style | fills | days | vol_share_pct | h | M1 | M60 | M60_lo | M60_hi | a60 | net60_usd | reb_usd | one_sided | modal_clip_share | size_p50 | one_tick_share | touch_share | behind_share | improving_share | hours_entropy | last2min_share | in_2000_1_vol_share | in_2000_1_a60_share | in_2000_1_M60_in | in_2000_1_M60_out | days_pos60 | taker_cls |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0x7e53…a456 | two-sided | 51017 | 13 | 3.74 | 0.85 | 0.36 | 0.49 | 0.30 | 0.60 | 0.32 | 5,697 | 3,077 | 0.06 | 0.11 | 12.41 | 0.84 | 0.83 | 0.14 | 0.03 | 0.99 | 0.23 | 0.14 | 0.17 | 0.63 | 0.42 | 13 |  |
| 0xb55f…64d4 | mixed | 24602 | 13 | 3.71 | 0.55 | -0.47 | -0.19 | -0.72 | 0.34 | 0.74 | -2,222 | 2,132 | 0.41 | 0.10 | 20.00 | 0.93 | 0.92 | 0.06 | 0.02 | 0.99 | 0.19 | 0.20 | 0.89 | -2.49 | 0.39 | 3 | impact |
| 0xb945…db68 | two-sided | 70969 | 13 | 3.48 | 0.64 | 0.03 | -0.03 | -0.22 | 0.16 | 0.65 | -336.26 | 2,703 | 0.14 | 0.32 | 15.00 | 0.93 | 0.87 | 0.09 | 0.04 | 0.99 | 0.16 | 0.20 | 0.26 | -0.16 | 0.00 | 6 | flat |
| 0xcfdd…e5da | two-sided | 60601 | 13 | 3.14 | 0.63 | -0.02 | 0.12 | -0.06 | 0.28 | 0.49 | 1,184 | 2,305 | 0.17 | 0.36 | 18.00 | 0.93 | 0.87 | 0.09 | 0.04 | 1.00 | 0.16 | 0.20 | 0.36 | -0.23 | 0.19 | 9 | follower |
| 0x21f4…691d | two-sided | 47121 | 13 | 2.97 | 0.88 | 0.13 | 0.03 | -0.43 | 0.49 | 0.78 | 287.13 | 2,233 | 0.28 | 0.10 | 12.00 | 0.90 | 0.82 | 0.16 | 0.03 | 1.00 | 0.17 | 0.16 | 0.20 | -0.05 | 0.04 | 7 | flat |
| 0x86b9…6d67 | two-sided | 23507 | 13 | 2.85 | 1.00 | 0.27 | 0.24 | -0.07 | 0.54 | 0.73 | 2,257 | 2,303 | 0.04 | 0.09 | 28.42 | 0.82 | 0.76 | 0.20 | 0.03 | 0.99 | 0.04 | 0.15 | 0.10 | 0.52 | 0.19 | 11 |  |
| 0xf548…c20e | two-sided | 37167 | 13 | 2.48 | 1.10 | 0.25 | 0.03 | -0.24 | 0.31 | 1.06 | 279.41 | 2,072 | 0.04 | 0.19 | 19.08 | 0.77 | 0.73 | 0.23 | 0.04 | 0.96 | 0.13 | 0.13 | 0.05 | 0.78 | -0.08 | 7 |  |
| 0x32ed…8ec3 | mixed | 10679 | 13 | 2.40 | 0.73 | 0.10 | 0.22 | -0.65 | 0.99 | 0.47 | 1,668 | 1,570 | 0.43 | 0.09 | 25.00 | 0.93 | 0.87 | 0.11 | 0.02 | 0.99 | 0.18 | 0.14 | -0.08 | 0.82 | 0.10 | 6 | follower |
| 0x3725…ad88 | mixed | 10527 | 13 | 2.38 | 0.70 | 0.12 | 0.41 | -0.59 | 1.31 | 0.25 | 3,068 | 1,504 | 0.43 | 0.08 | 25.00 | 0.94 | 0.88 | 0.10 | 0.01 | 0.99 | 0.18 | 0.13 | -0.23 | 0.98 | 0.29 | 8 | flat |
| 0xc2ad…40ed | mixed | 9949 | 13 | 2.31 | 0.69 | 0.12 | 0.78 | -0.13 | 1.51 | -0.13 | 5,661 | 1,462 | 0.44 | 0.09 | 25.25 | 0.93 | 0.88 | 0.10 | 0.02 | 0.99 | 0.19 | 0.13 | -0.64 | -0.09 | 0.85 | 8 | follower |
| 0xc389…d228 | one-sided | 18354 | 13 | 2.24 | 0.61 | -1.79 | -2.24 | -4.69 | 0.53 | 2.84 | -15,738 | 2,167 | 0.83 | 0.21 | 10.00 | 0.93 | 0.95 | 0.04 | 0.01 | 0.96 | 0.23 | 0.17 | 0.16 | -1.95 | -2.10 | 4 | small |
| 0x80ef…e019 | two-sided | 45202 | 13 | 2.20 | 0.93 | 0.36 | 0.36 | 0.15 | 0.52 | 0.48 | 2,417 | 1,512 | 0.11 | 0.25 | 12.00 | 0.78 | 0.72 | 0.22 | 0.05 | 0.99 | 0.20 | 0.15 | 0.22 | 0.20 | 0.35 | 10 |  |
| 0xcd4a…224e | two-sided | 44131 | 13 | 2.03 | 0.80 | 0.32 | 0.12 | -0.06 | 0.28 | 0.59 | 751.70 | 1,299 | 0.11 | 0.27 | 12.00 | 0.82 | 0.75 | 0.19 | 0.06 | 0.98 | 0.22 | 0.12 | 0.02 | 0.57 | 0.05 | 8 |  |
| 0xbbe7…6114 | two-sided | 36543 | 13 | 1.84 | 0.69 | 0.09 | 0.10 | -0.06 | 0.25 | 0.55 | 582.46 | 1,428 | 0.04 | 0.15 | 10.00 | 0.90 | 0.87 | 0.09 | 0.04 | 0.99 | 0.21 | 0.14 | 0.24 | -0.20 | 0.14 | 10 | small |
| 0x57b8…8274 | two-sided | 41302 | 13 | 1.52 | 1.79 | 0.43 | 0.38 | 0.07 | 0.55 | 0.91 | 1,647 | 1,325 | 0.08 | 0.41 | 13.32 | 0.78 | 0.75 | 0.20 | 0.04 | 0.99 | 0.26 | 0.20 | 0.34 | -0.05 | 0.41 | 10 | follower |
| 0xbdac…dc45 | two-sided | 20865 | 12 | 1.39 | 0.94 | 0.23 | 0.28 | -0.21 | 0.71 | 0.63 | 1,241 | 923.01 | 0.12 | 0.16 | 16.11 | 0.87 | 0.78 | 0.19 | 0.03 | 1.00 | 0.22 | 0.28 | 0.60 | -0.39 | 0.52 | 9 |  |
| 0xe290…a33f | two-sided | 31049 | 9 | 1.34 | 1.11 | 0.33 | 0.74 | 0.21 | 1.08 | 0.33 | 2,922 | 1,090 | 0.17 | 0.14 | 12.00 | 0.86 | 0.77 | 0.20 | 0.03 | 1.00 | 0.24 | 0.18 | 0.30 | 0.78 | 0.62 | 9 | follower |
| 0xe309…1433 | mixed | 11624 | 13 | 1.16 | 1.09 | -0.03 | -1.25 | -2.15 | -0.15 | 2.34 | -4,589 | 915.54 | 0.43 | 0.07 | 18.83 | 0.91 | 0.79 | 0.19 | 0.02 | 0.99 | 0.21 | 0.14 | 0.16 | -1.58 | -1.10 | 4 |  |
| 0x7e5d…c4c3 | mixed | 18641 | 12 | 1.14 | 0.90 | -0.08 | 0.32 | -0.45 | 1.08 | 0.55 | 1,202 | 1,027 | 0.38 | 0.12 | 11.40 | 0.86 | 0.83 | 0.14 | 0.03 | 0.99 | 0.07 | 0.31 | 0.89 | -0.63 | 0.73 | 8 | flat |
| 0x9d57…56ea | mixed | 22242 | 13 | 1.06 | 0.74 | 0.18 | 0.11 | -0.27 | 0.49 | 0.63 | 388.49 | 709.48 | 0.32 | 0.23 | 10.00 | 0.91 | 0.80 | 0.15 | 0.04 | 0.99 | 0.11 | 0.18 | 0.19 | 0.11 | 0.11 | 9 | noise |
| 0x8852…c569 | mixed | 14767 | 13 | 1.05 | 1.02 | 0.05 | 0.68 | -0.03 | 1.36 | 0.32 | 2,385 | 378.19 | 0.67 | 0.07 | 14.14 | 0.85 | 0.83 | 0.15 | 0.02 | 0.99 | 0.25 | 0.24 | 0.29 | 0.40 | 0.75 | 9 |  |
| 0xba01…8535 | two-sided | 12598 | 13 | 0.83 | 0.72 | 0.13 | -0.04 | -0.33 | 0.28 | 0.74 | -95.93 | 532.41 | 0.20 | 0.20 | 18.00 | 0.89 | 0.82 | 0.14 | 0.04 | 1.00 | 0.08 | 0.07 | 0.05 | 0.25 | -0.06 | 7 |  |
| 0xe761…0522 | two-sided | 27868 | 13 | 0.82 | 0.47 | 0.04 | -0.10 | -0.23 | 0.04 | 0.57 | -270.94 | 520.74 | 0.06 | 0.33 | 5.37 | 0.96 | 0.94 | 0.03 | 0.04 | 0.99 | 0.14 | 0.04 | 0.09 | -0.68 | -0.07 | 3 | small |
| 0x3ab0…0a44 | two-sided | 27799 | 13 | 0.82 | 0.46 | 0.01 | 0.02 | -0.13 | 0.16 | 0.44 | 48.89 | 506.77 | 0.06 | 0.34 | 5.12 | 0.96 | 0.93 | 0.03 | 0.04 | 0.99 | 0.13 | 0.04 | 0.15 | -1.06 | 0.06 | 7 | small |
| 0xb957…6d55 | one-sided | 34043 | 12 | 0.80 | 0.61 | -0.61 | 0.05 | -0.95 | 1.61 | 0.56 | 124.39 | 398.25 | 0.84 | 0.53 | 5.00 | 0.92 | 0.85 | 0.11 | 0.03 | 0.99 | 0.24 | 0.04 | 0.33 | -3.83 | 0.19 | 3 |  |

Top 15 two-sided by USD net at 60 s:

| wallet | style | fills | days | vol_share_pct | h | M1 | M60 | M60_lo | M60_hi | a60 | net60_usd | reb_usd | one_sided | modal_clip_share | size_p50 | one_tick_share | touch_share | behind_share | improving_share | hours_entropy | last2min_share | in_2000_1_vol_share | in_2000_1_a60_share | in_2000_1_M60_in | in_2000_1_M60_out | days_pos60 | taker_cls |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0x7e53…a456 | two-sided | 51017 | 13 | 3.74 | 0.85 | 0.36 | 0.49 | 0.30 | 0.60 | 0.32 | 5,697 | 3,077 | 0.06 | 0.11 | 12.41 | 0.84 | 0.83 | 0.14 | 0.03 | 0.99 | 0.23 | 0.14 | 0.17 | 0.63 | 0.42 | 13 |  |
| 0xe290…a33f | two-sided | 31049 | 9 | 1.34 | 1.11 | 0.33 | 0.74 | 0.21 | 1.08 | 0.33 | 2,922 | 1,090 | 0.17 | 0.14 | 12.00 | 0.86 | 0.77 | 0.20 | 0.03 | 1.00 | 0.24 | 0.18 | 0.30 | 0.78 | 0.62 | 9 | follower |
| 0x80ef…e019 | two-sided | 45202 | 13 | 2.20 | 0.93 | 0.36 | 0.36 | 0.15 | 0.52 | 0.48 | 2,417 | 1,512 | 0.11 | 0.25 | 12.00 | 0.78 | 0.72 | 0.22 | 0.05 | 0.99 | 0.20 | 0.15 | 0.22 | 0.20 | 0.35 | 10 |  |
| 0x86b9…6d67 | two-sided | 23507 | 13 | 2.85 | 1.00 | 0.27 | 0.24 | -0.07 | 0.54 | 0.73 | 2,257 | 2,303 | 0.04 | 0.09 | 28.42 | 0.82 | 0.76 | 0.20 | 0.03 | 0.99 | 0.04 | 0.15 | 0.10 | 0.52 | 0.19 | 11 |  |
| 0x57b8…8274 | two-sided | 41302 | 13 | 1.52 | 1.79 | 0.43 | 0.38 | 0.07 | 0.55 | 0.91 | 1,647 | 1,325 | 0.08 | 0.41 | 13.32 | 0.78 | 0.75 | 0.20 | 0.04 | 0.99 | 0.26 | 0.20 | 0.34 | -0.05 | 0.41 | 10 | follower |
| 0xbdac…dc45 | two-sided | 20865 | 12 | 1.39 | 0.94 | 0.23 | 0.28 | -0.21 | 0.71 | 0.63 | 1,241 | 923.01 | 0.12 | 0.16 | 16.11 | 0.87 | 0.78 | 0.19 | 0.03 | 1.00 | 0.22 | 0.28 | 0.60 | -0.39 | 0.52 | 9 |  |
| 0x4681…4504 | two-sided | 16787 | 12 | 0.47 | 0.70 | 0.87 | 0.83 | 0.51 | 1.03 | -0.19 | 1,212 | 417.22 | 0.09 | 0.22 | 9.00 | 0.88 | 0.92 | 0.04 | 0.03 | 0.99 | 0.15 | 0.05 | 0.13 | 1.00 | 0.76 | 11 |  |
| 0xcfdd…e5da | two-sided | 60601 | 13 | 3.14 | 0.63 | -0.02 | 0.12 | -0.06 | 0.28 | 0.49 | 1,184 | 2,305 | 0.17 | 0.36 | 18.00 | 0.93 | 0.87 | 0.09 | 0.04 | 1.00 | 0.16 | 0.20 | 0.36 | -0.23 | 0.19 | 9 | follower |
| 0x89e8…9f7b | two-sided | 21004 | 7 | 0.52 | 0.90 | 0.30 | 0.67 | 0.15 | 1.13 | 0.23 | 1,138 | 414.05 | 0.11 | 0.58 | 10.00 | 0.87 | 0.79 | 0.17 | 0.03 | 0.98 | 0.12 | 0.15 | 0.89 | -0.23 | 0.80 | 4 | flat |
| 0x2a54…f4ae | two-sided | 6481 | 13 | 0.35 | 0.66 | 0.69 | 0.94 | 0.43 | 1.43 | -0.29 | 1,100 | 334.58 | 0.29 | 0.06 | 16.10 | 0.90 | 0.89 | 0.07 | 0.05 | 0.99 | 0.04 | 0.06 | 0.22 | 1.62 | 0.88 | 11 |  |
| 0xcd4a…224e | two-sided | 44131 | 13 | 2.03 | 0.80 | 0.32 | 0.12 | -0.06 | 0.28 | 0.59 | 751.70 | 1,299 | 0.11 | 0.27 | 12.00 | 0.82 | 0.75 | 0.19 | 0.06 | 0.98 | 0.22 | 0.12 | 0.02 | 0.57 | 0.05 | 8 |  |
| 0x239e…1c10 | two-sided | 8013 | 5 | 0.36 | 0.78 | 0.18 | 0.68 | 0.21 | 0.99 | 0.04 | 709.04 | 143.98 | 0.22 | 0.33 | 12.12 | 0.89 | 0.83 | 0.15 | 0.02 | 0.99 | 0.29 | 0.25 | 5.58 | -0.17 | 0.84 | 4 | flat |
| 0x0795…b281 | two-sided | 21689 | 6 | 0.77 | 0.66 | 0.19 | 0.29 | 0.09 | 0.44 | 0.34 | 698.35 | 585.39 | 0.04 | 0.19 | 10.00 | 0.90 | 0.89 | 0.07 | 0.04 | 0.98 | 0.17 | 0.06 | 0.14 | -0.11 | 0.29 | 6 | small |
| 0xbbe7…6114 | two-sided | 36543 | 13 | 1.84 | 0.69 | 0.09 | 0.10 | -0.06 | 0.25 | 0.55 | 582.46 | 1,428 | 0.04 | 0.15 | 10.00 | 0.90 | 0.87 | 0.09 | 0.04 | 0.99 | 0.21 | 0.14 | 0.24 | -0.20 | 0.14 | 10 | small |
| 0x0374…b542 | two-sided | 27232 | 11 | 0.70 | 0.64 | -0.00 | 0.26 | -0.01 | 0.45 | 0.33 | 523.29 | 546.42 | 0.08 | 0.22 | 6.81 | 0.85 | 0.87 | 0.05 | 0.08 | 0.98 | 0.28 | 0.09 | 0.26 | -0.28 | 0.27 | 10 |  |

Bottom 10 by USD:

| wallet | style | fills | days | vol_share_pct | h | M1 | M60 | M60_lo | M60_hi | a60 | net60_usd | reb_usd | one_sided | modal_clip_share | size_p50 | one_tick_share | touch_share | behind_share | improving_share | hours_entropy | last2min_share | in_2000_1_vol_share | in_2000_1_a60_share | in_2000_1_M60_in | in_2000_1_M60_out | days_pos60 | taker_cls |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0xc389…d228 | one-sided | 18354 | 13 | 2.24 | 0.61 | -1.79 | -2.24 | -4.69 | 0.53 | 2.84 | -15,738 | 2,167 | 0.83 | 0.21 | 10.00 | 0.93 | 0.95 | 0.04 | 0.01 | 0.96 | 0.23 | 0.17 | 0.16 | -1.95 | -2.10 | 4 | small |
| 0xe309…1433 | mixed | 11624 | 13 | 1.16 | 1.09 | -0.03 | -1.25 | -2.15 | -0.15 | 2.34 | -4,589 | 915.54 | 0.43 | 0.07 | 18.83 | 0.91 | 0.79 | 0.19 | 0.02 | 0.99 | 0.21 | 0.14 | 0.16 | -1.58 | -1.10 | 4 |  |
| 0xd84c…e0a5 | one-sided | 518 | 2 | 0.09 | 2.04 | -1.85 | -9.80 | -14.87 | -3.05 | 11.84 | -3,116 | 82.02 | 1.00 | 0.11 | 8.18 | 0.83 | 0.67 | 0.33 | 0.00 | 0.36 | 0.39 | 0.00 | -0.00 | 7.50 | -9.81 | 1 | small |
| 0x0dbd…fcd5 | one-sided | 3620 | 13 | 0.50 | 0.80 | -0.81 | -1.78 | -3.59 | -0.19 | 2.58 | -2,991 | 285.80 | 0.87 | 0.15 | 14.00 | 0.85 | 0.88 | 0.10 | 0.02 | 0.98 | 0.04 | 0.18 | 0.26 | -2.89 | -1.52 | 2 | flat |
| 0x433f…a0dc | one-sided | 1481 | 9 | 0.28 | 0.43 | -1.35 | -3.09 | -12.11 | 6.94 | 3.53 | -2,767 | 122.33 | 1.00 | 0.18 | 26.50 | 0.97 | 0.95 | 0.05 | 0.00 | 0.59 | 0.20 | 0.27 | -0.27 | 3.65 | -5.34 | 3 | small |
| 0x664a…fc5f | one-sided | 1613 | 9 | 0.19 | 0.93 | -0.87 | -3.77 | -7.33 | 0.46 | 4.71 | -2,462 | 145.35 | 0.84 | 0.11 | 16.26 | 0.82 | 0.79 | 0.20 | 0.01 | 0.91 | 0.12 | 0.29 | 0.19 | -2.26 | -4.38 | 5 | small |
| 0xb55f…64d4 | mixed | 24602 | 13 | 3.71 | 0.55 | -0.47 | -0.19 | -0.72 | 0.34 | 0.74 | -2,222 | 2,132 | 0.41 | 0.10 | 20.00 | 0.93 | 0.92 | 0.06 | 0.02 | 0.99 | 0.19 | 0.20 | 0.89 | -2.49 | 0.39 | 3 | impact |
| 0x01e8…e002 | one-sided | 5356 | 13 | 0.20 | 1.27 | -1.56 | -3.25 | -7.89 | 1.23 | 4.52 | -2,132 | 206.25 | 0.81 | 0.26 | 5.56 | 0.71 | 0.77 | 0.17 | 0.07 | 0.95 | 0.33 | 0.04 | 0.11 | -10.66 | -2.83 | 7 | flat |
| 0x64c7…985f | mixed | 4535 | 13 | 0.55 | 1.13 | -0.05 | -0.98 | -2.19 | 0.25 | 2.12 | -1,745 | 448.76 | 0.42 | 0.08 | 20.04 | 0.91 | 0.78 | 0.20 | 0.02 | 0.99 | 0.09 | 0.15 | 0.08 | -0.19 | -1.07 | 8 |  |
| 0x4a11…4899 | one-sided | 310 | 8 | 0.04 | 1.43 | -3.39 | -13.77 | -28.05 | 2.09 | 14.75 | -1,715 | 40.06 | 0.83 | 0.11 | 11.40 | 0.71 | 0.86 | 0.11 | 0.02 | 0.61 | 0.48 | 0.04 | 0.01 | -3.53 | -12.20 | 3 | flat |

![pickoff](../../research/competitors/makers_pickoff.png)

## The race after a Binance jump

Jump = first Binance tick at which |1 s move| crosses the threshold, 3 s refractory, Binance venue clock; the window's Up token; stale side = the ask for an
up-move, the bid for a down-move. t_touch = first top-of-book change removing the stale level, t_trade = first taker trade on the stale side; takers win if
t_trade ≤ t_touch. "touch never moved" = no change within 10 s (a 3 bp move is < ½ tick far from p = 0.5, and in the last 2 min the book is pinned).
Caveat: Polymarket ms vs Binance µs, both venue clocks, no measured offset (NTP-level). 11-06 is a partial recording day.

| thr | jumps | takers_win | hit_within_10s | hit_within_2s | touch_never_moved | dt_touch_ms_p25 | dt_touch_ms_p50 | dt_touch_ms_p75 | dt_trade_ms_p25 | dt_trade_ms_p50 | dt_trade_ms_p75 | shares_before_touch_mean | stake_usd | a60_usd_before_touch | maker_M60_usd_before_touch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3.00 | 16974 | 0.25 | 0.82 | 0.62 | 0.21 | 112.00 | 253.00 | 569.00 | 301.00 | 609.00 | 1,899 | 36.42 | 30,362 | 4,421 | -1,304 |
| 5.00 | 4970 | 0.29 | 0.82 | 0.66 | 0.23 | 120.00 | 277.00 | 612.00 | 277.00 | 550.00 | 1,446 | 47.44 | 18,608 | 2,602 | -1,332 |

| size_bps | jumps | takers_win | hit_within_10s | hit_within_2s | touch_never_moved | dt_touch_ms_p25 | dt_touch_ms_p50 | dt_touch_ms_p75 | dt_trade_ms_p25 | dt_trade_ms_p50 | dt_trade_ms_p75 | shares_before_touch_mean | stake_usd | a60_usd_before_touch | maker_M60_usd_before_touch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 10+ | 6 | 0.00 | 0.50 | 0.17 | 0.50 | 2,211 | 2,211 | 2,301 | 2,283 | 2,283 | 5,391 | 0.00 | 0.00 | 0.00 | 0.00 |
| 3-5 | 16805 | 0.25 | 0.82 | 0.62 | 0.21 | 112.00 | 252.00 | 568.00 | 301.00 | 610.00 | 1,906 | 36.01 | 29,158 | 4,569 | -1,537 |
| 5-10 | 163 | 0.36 | 0.84 | 0.70 | 0.25 | 177.00 | 350.00 | 740.00 | 279.00 | 569.00 | 1,228 | 79.62 | 1,205 | -148.44 | 232.88 |

| phase | jumps | takers_win | hit_within_10s | hit_within_2s | touch_never_moved | dt_touch_ms_p25 | dt_touch_ms_p50 | dt_touch_ms_p75 | dt_trade_ms_p25 | dt_trade_ms_p50 | dt_trade_ms_p75 | shares_before_touch_mean | stake_usd | a60_usd_before_touch | maker_M60_usd_before_touch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| first min | 1449 | 0.30 | 0.99 | 0.84 | 0.05 | 115.00 | 252.00 | 503.00 | 270.00 | 523.00 | 1,232 | 29.99 | 2,307 | -646.56 | 927.43 |
| last 2 min | 1878 | 0.10 | 0.26 | 0.22 | 0.75 | 73.00 | 221.00 | 515.00 | 139.00 | 346.00 | 1,042 | 15.36 | 1,398 | -336.43 | 476.64 |
| middle | 13647 | 0.27 | 0.88 | 0.66 | 0.16 | 113.00 | 254.00 | 582.00 | 311.00 | 638.00 | 2,057 | 39.99 | 26,657 | 5,404 | -2,708 |

| spread | jumps | takers_win | hit_within_10s | hit_within_2s | touch_never_moved | dt_touch_ms_p25 | dt_touch_ms_p50 | dt_touch_ms_p75 | dt_trade_ms_p25 | dt_trade_ms_p50 | dt_trade_ms_p75 | shares_before_touch_mean | stake_usd | a60_usd_before_touch | maker_M60_usd_before_touch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 tick | 15286 | 0.25 | 0.81 | 0.61 | 0.23 | 114.00 | 256.00 | 592.00 | 306.00 | 617.00 | 1,939 | 36.80 | 27,493 | 2,167 | 605.32 |
| wider | 1688 | 0.28 | 0.95 | 0.74 | 0.05 | 96.00 | 229.00 | 478.00 | 243.00 | 550.00 | 1,695 | 32.93 | 2,870 | 2,254 | -1,910 |

| date | jumps | takers_win | hit_within_10s | hit_within_2s | touch_never_moved | dt_touch_ms_p25 | dt_touch_ms_p50 | dt_touch_ms_p75 | dt_trade_ms_p25 | dt_trade_ms_p50 | dt_trade_ms_p75 | shares_before_touch_mean | stake_usd | a60_usd_before_touch | maker_M60_usd_before_touch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-11-06 | 330 | 0.63 | 0.88 | 0.69 | 0.63 | 133.00 | 285.00 | 1,036 | 257.00 | 481.00 | 1,676 | 150.03 | 2,298 | 666.39 | -287.46 |
| 2026-11-07 | 30 | 0.30 | 0.83 | 0.83 | 0.20 | 72.00 | 214.00 | 463.00 | 231.00 | 350.00 | 550.00 | 49.34 | 108.00 | -181.48 | 199.90 |
| 2026-11-08 | 451 | 0.35 | 0.79 | 0.59 | 0.26 | 144.00 | 315.00 | 826.00 | 269.00 | 575.00 | 2,089 | 33.69 | 764.88 | 100.02 | -31.93 |
| 2026-11-09 | 911 | 0.23 | 0.85 | 0.69 | 0.18 | 88.00 | 206.00 | 396.00 | 249.00 | 455.00 | 1,266 | 43.25 | 1,902 | 167.74 | 14.17 |
| 2026-11-10 | 1016 | 0.27 | 0.83 | 0.64 | 0.22 | 108.00 | 240.00 | 696.00 | 275.00 | 558.00 | 1,766 | 46.20 | 2,429 | 289.11 | -47.65 |
| 2026-11-11 | 592 | 0.22 | 0.87 | 0.76 | 0.15 | 101.00 | 236.00 | 478.00 | 261.00 | 448.00 | 807.00 | 31.58 | 912.94 | 265.50 | -167.03 |
| 2026-11-12 | 1013 | 0.24 | 0.85 | 0.67 | 0.16 | 106.00 | 240.00 | 531.00 | 276.00 | 558.00 | 1,657 | 31.39 | 1,503 | 923.53 | -775.32 |
| 2026-11-13 | 2288 | 0.24 | 0.82 | 0.62 | 0.21 | 100.00 | 219.00 | 487.00 | 299.00 | 623.00 | 2,032 | 40.53 | 4,667 | 1,015 | -553.45 |
| 2026-11-14 | 3176 | 0.28 | 0.83 | 0.59 | 0.20 | 130.00 | 305.00 | 739.00 | 359.00 | 794.00 | 2,332 | 36.22 | 5,706 | 1,450 | -889.32 |
| 2026-11-15 | 2890 | 0.24 | 0.78 | 0.55 | 0.24 | 130.00 | 280.00 | 670.00 | 345.00 | 806.00 | 2,364 | 30.61 | 4,311 | 364.38 | 66.90 |
| 2026-11-16 | 1501 | 0.23 | 0.82 | 0.62 | 0.20 | 98.00 | 227.00 | 503.00 | 286.00 | 558.00 | 1,848 | 30.24 | 2,192 | 377.85 | -183.74 |
| 2026-11-17 | 1548 | 0.21 | 0.82 | 0.65 | 0.20 | 116.00 | 247.00 | 468.00 | 306.00 | 556.00 | 1,665 | 25.30 | 1,917 | -296.73 | 466.28 |
| 2026-11-18 | 1228 | 0.20 | 0.83 | 0.67 | 0.18 | 103.00 | 244.00 | 493.00 | 282.00 | 494.00 | 1,427 | 27.96 | 1,652 | -720.50 | 884.36 |

![race](../../research/competitors/race_ecdf.png)

## Where the money is left

Binance-move states over all maker fills (vol_share = share of volume in state, a60_share = share of adverse selection, M60_in = net per share in state,
M60_in_usd = net USD in state over 13 days: the negative of what a cancel in that state would have kept):

| state | vol_share | a60_share | a60_in | a60_out | M60_in | M60_out | M60_in_usd |
|---|---|---|---|---|---|---|---|
| in_1000_1 | 0.110 | 0.259 | 1.672 | 0.587 | -0.884 | 0.148 | -32,700 |
| in_1000_3 | 0.023 | 0.092 | 2.874 | 0.656 | -1.874 | 0.079 | -14,279 |
| in_2000_1 | 0.166 | 0.298 | 1.270 | 0.594 | -0.510 | 0.143 | -28,559 |
| in_2000_3 | 0.045 | 0.142 | 2.224 | 0.635 | -1.289 | 0.097 | -19,566 |
| in_5000_1 | 0.250 | 0.327 | 0.924 | 0.633 | -0.199 | 0.113 | -16,776 |
| in_5000_3 | 0.093 | 0.117 | 0.888 | 0.687 | -0.074 | 0.046 | -2,318 |

By level, spread and minute:

| level | fills | vol_pct | h | M1 | M60 | a1 | a60 | reb | net60_usd | reb_usd | in_state_vol_share | in_state_a60_share | M60_out_of_state |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| behind | 227439 | 13.10 | 2.78 | 0.68 | 0.55 | 2.10 | 2.06 | 0.23 | 21,726 | 10,306 | 0.14 | 0.20 | 0.57 |
| improving | 64518 | 3.40 | 0.06 | -0.58 | -0.38 | 0.64 | 0.40 | 0.22 | -3,881 | 2,536 | 0.11 | 0.28 | -0.28 |
| touch | 1708083 | 83.49 | 0.58 | -0.12 | -0.02 | 0.70 | 0.59 | 0.21 | -6,054 | 59,034 | 0.17 | 0.35 | 0.09 |

| spread | fills | vol_pct | h | M1 | M60 | a1 | a60 | reb | net60_usd | reb_usd | in_state_vol_share | in_state_a60_share | M60_out_of_state |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 tick | 1737023 | 87.07 | 0.67 | -0.12 | -0.05 | 0.79 | 0.71 | 0.20 | -14,916 | 60,032 | 0.17 | 0.28 | 0.04 |
| 2 ticks | 145537 | 7.18 | 1.27 | 0.02 | 0.34 | 1.24 | 0.86 | 0.26 | 7,479 | 6,366 | 0.17 | 0.37 | 0.47 |
| 3+ ticks | 117480 | 5.75 | 3.13 | 1.32 | 1.23 | 1.81 | 1.60 | 0.28 | 19,227 | 5,479 | 0.16 | 0.43 | 1.35 |

| minute | fills | vol_pct | h | M1 | M60 | a1 | a60 | reb | net60_usd | reb_usd | in_state_vol_share | in_state_a60_share | M60_out_of_state |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 195759 | 9.21 | 0.80 | 0.10 | 0.29 | 0.70 | 0.51 | 0.33 | 8,797 | 10,397 | 0.21 | 0.54 | 0.50 |
| 1 | 81498 | 3.95 | 0.70 | 0.02 | 0.03 | 0.68 | 0.66 | 0.30 | 405.55 | 4,008 | 0.24 | 0.50 | 0.24 |
| 2 | 78481 | 3.74 | 0.70 | 0.04 | 0.23 | 0.66 | 0.47 | 0.28 | 2,867 | 3,493 | 0.23 | 0.48 | 0.36 |
| 3 | 79884 | 3.96 | 0.72 | 0.18 | 0.16 | 0.54 | 0.56 | 0.26 | 2,046 | 3,542 | 0.21 | 0.53 | 0.37 |
| 4 | 96084 | 5.23 | 1.06 | -0.05 | -0.15 | 1.11 | 1.22 | 0.27 | -2,527 | 4,734 | 0.16 | 0.15 | -0.10 |
| 5 | 93270 | 4.59 | 0.81 | -0.01 | -0.12 | 0.82 | 0.93 | 0.25 | -1,808 | 3,803 | 0.19 | 0.22 | -0.06 |
| 6 | 96316 | 4.87 | 0.81 | -0.08 | -0.27 | 0.88 | 1.08 | 0.24 | -4,487 | 3,867 | 0.19 | 0.27 | -0.16 |
| 7 | 110720 | 5.38 | 0.77 | -0.12 | 0.32 | 0.89 | 0.45 | 0.22 | 5,708 | 3,985 | 0.19 | 0.33 | 0.39 |
| 8 | 126487 | 6.19 | 0.73 | 0.05 | -0.29 | 0.69 | 1.02 | 0.20 | -6,014 | 4,166 | 0.17 | 0.21 | -0.24 |
| 9 | 131175 | 6.63 | 0.75 | -0.05 | -0.51 | 0.80 | 1.25 | 0.19 | -11,167 | 4,214 | 0.15 | 0.17 | -0.48 |
| 10 | 162922 | 8.38 | 0.68 | 0.05 | -0.39 | 0.63 | 1.06 | 0.17 | -10,876 | 4,780 | 0.15 | 0.28 | -0.23 |
| 11 | 175917 | 9.46 | 0.80 | 0.01 | -0.09 | 0.80 | 0.89 | 0.17 | -2,721 | 5,355 | 0.14 | 0.39 | 0.16 |
| 12 | 179284 | 9.68 | 0.73 | 0.01 | 0.35 | 0.73 | 0.38 | 0.16 | 11,390 | 5,217 | 0.14 | 0.16 | 0.36 |
| 13 | 223173 | 12.24 | 1.04 | -0.47 | 0.51 | 1.51 | 0.52 | 0.18 | 20,176 | 7,305 | 0.12 | 0.35 | 0.59 |
| 14 | 169070 | 6.50 | 1.48 | 0.29 |  | 1.19 |  | 0.14 | 0.00 | 3,009 | 0.11 |  | 0.00 |

![level spread](../../research/competitors/by_level_spread.png) ![minute](../../research/competitors/by_minute.png)

Per day: all makers' spread, net and rebate; the top 10 two-sided makers' net; the in-state net (negative = money a Binance cancel keeps):

| date | spread_usd | net60_usd | reb_usd | top10_twosided_net60_usd | top10_twosided_reb_usd | in_state_net60_usd | in_state_spread_usd | in_state_vol_share |
|---|---|---|---|---|---|---|---|---|
| 2026-11-06 | 19,389 | -1,488 | 4,510 | 115.08 | 741.50 | -1,379 | 2,520 | 0.13 |
| 2026-11-07 | 19,962 | -13,423 | 4,583 | 140.34 | 666.09 | -3,942 | 1,084 | 0.04 |
| 2026-11-08 | 55,214 | -10,525 | 11,018 | 676.76 | 1,419 | -1,696 | 2,076 | 0.04 |
| 2026-11-09 | 13,019 | 4,525 | 3,878 | 2,175 | 805.79 | -2,059 | 2,640 | 0.18 |
| 2026-11-10 | 17,059 | 13,541 | 4,733 | 3,066 | 1,007 | -2,390 | 3,308 | 0.16 |
| 2026-11-11 | 22,937 | 9,236 | 5,993 | 3,054 | 1,386 | -3,295 | 4,104 | 0.15 |
| 2026-11-12 | 20,314 | -3,738 | 4,801 | 558.74 | 1,083 | -3,843 | 3,973 | 0.18 |
| 2026-11-13 | 16,448 | 9,100 | 4,801 | 2,681 | 980.09 | -3,175 | 4,744 | 0.26 |
| 2026-11-14 | 26,049 | 2,727 | 6,471 | 1,939 | 1,280 | -6,604 | 6,180 | 0.25 |
| 2026-11-15 | 24,603 | 5,567 | 6,447 | 1,518 | 1,324 | -1,071 | 4,726 | 0.21 |
| 2026-11-16 | 16,237 | -59.79 | 4,870 | 3,664 | 1,055 | -131.29 | 3,777 | 0.21 |
| 2026-11-17 | 16,322 | 4,611 | 4,508 | 1,071 | 905.73 | -404.11 | 4,049 | 0.21 |
| 2026-11-18 | 20,181 | -8,281 | 5,264 | 156.65 | 1,051 | 1,432 | 5,253 | 0.20 |

![edge](../../research/competitors/edge_by_day.png)

## Checks

- Maker sizes sum to the print on 100 % of matches; maker side agrees with the stage 4 side on 100 %; sign test (sale at/above the prior ask, purchase at/below the bid) 96.8 %.
- Σ over wallets of net USD = Σ over fills: True. All-maker a60 0.706 ¢ and net +0.035 ¢ reproduce D-045 / D-055 (taker tM60 = −0.035).
- Mean BTC pre-move against the maker over the last 1 s, all fills: +0.15 bps (the takers' +0.25 from the other side, up to the maker-row weighting).
- 169 of the 446 ranked makers also take ≥ 100 times (taker class in the tables).

## Limits

13 days; mid as the markout reference; rebates estimated from the fee schedule, liquidity rewards invisible; one firm may run several wallets; the
"what a cancel keeps" number assumes the cancelled quote is simply not filled (no queue simulation, no re-entry); the race uses the first threshold
crossing as the jump time, so reaction times include the remainder of the move; venue clocks without a measured offset.
