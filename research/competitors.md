# Who we compete against on BTC 15m: the incumbent makers

Full report with every table: [`research/competitors/summary.md`](competitors/summary.md) (figures and CSVs beside it). Code: `src/polymm/competitors/`
(`python -m polymm.competitors build | makers | race | report`), tests `tests/test_competitors.py`. Data: 2026-11-06 → 11-18, 13 days, 2.0 M maker
fills (print × maker wallet) from 3 360 wallets, Binance spot on its own clock, Polymarket match time as the fill time. Companion of the taker study
(`research/takers.md`, D-055): the same fills seen from the resting side.

## Question

Who are the makers we would be quoting against, what does their quoting look like, do they read Binance, how fast do they reprice after a jump,
and where do they leave money a better quoter could take?

## Answer in five numbers

| | |
|---|---|
| all makers, 13 days | spread 288 k USD, adverse selection 239 k, **net +11.8 k (+0.035 ¢/share)**; estimated rebates 72 k: the population earns the rebate and nothing else |
| the 103 two-sided makers (51 % of volume) | net +21.6 k + 38.9 k rebate ≈ 4.7 k USD/day for the whole group; 11 significantly positive (12 % of volume, +0.49 ¢/share), the largest ≈ 675 USD/day |
| race after a ≥ 3 bp Binance jump (16 974 jumps) | stale touch repriced after **253 ms** median (p25 112, p75 569); first pick-off trade 609 ms; takers win 25 % of races; cost of the lost races 4.4 k USD = **2 % of term ②** |
| do they cancel on Binance? | no: 16.6 % of all volume is filled with BTC ≥ 1 bp against the quote in the last 2 s; the significant winners 14 %, the losers 25 %; winners net +0.34 ¢ even in-state |
| money left in that state | in-state fills: 30 % of term ② on 17 % of volume, net **−0.51 ¢/share** = 28.6 k USD / 13 days (1 s / 1 bp: 32.7 k on 11 % of volume) ≈ +0.10 ¢ on every share a Binance-aware quoter trades |

## Who they are

- **A few dozen round-the-clock bots at the 1-tick touch.** The top 15 by volume (2–4 % each, 30 % together) trade 13/13 days, hour entropy 0.96–1.00,
  10–28-share clips, 77–94 % of fills in a 1-tick book, 72–95 % at the touch. 169 of the 446 ranked makers also take ≥ 100 times.
- **Three tiers.** Two-sided (103 wallets, 51 % of volume): +0.13 ¢ net + 0.22 rebate. Mixed (118, 26 %): +0.19 net. One-sided (225, 22 %): −0.36 net,
  −28.7 k USD: resting bettors, the makers' real losers (the largest, `0xc389…d228`, 2.2 % of volume, −15.7 k).
- **Winners vs losers among the two-sided**: same spread earned (0.97 vs 1.02 ¢), adverse selection 0.37 vs 2.12 ¢; same share at the touch (81 vs 80 %),
  same share behind it (15 vs 16 %); the winners trade *more* in the last 2 minutes (21 vs 11 % of volume) and are *not* more Binance-aware (14 vs 25 % in-state,
  but the flat middle sits at 12.5 %). Their edge is selection of when and where to rest, not speed and not a Binance feed.
- **Jumps are handled.** 253 ms to reprice a stale touch on a 3 bp jump, every day the same (p50 206–315 ms), slower in the first minute and on
  1-tick books; the takers' first hit lands at 600 ms. The stale-side fills before the touch moved are 2 % of term ②: the competition is fast enough on
  the fast stuff. The leak is the slow 0.5–5 s drift where nobody reprices (D-055's followers).

## Where the money is left

1. **The slow-drift state.** BTC ≥ 1 bp against the quote in the last 1–2 s: 11–17 % of volume, 26–30 % of adverse selection, net −0.5 to −0.9 ¢/share.
   A quoter that pulls there keeps ≈ 2.2–2.5 k USD/day market-wide, ≈ +0.10 ¢ per share on everything it trades (≈ 75 USD/day at a 3 % share). Small
   against the 0.22 ¢ rebate, but it is the only lever nobody on the book uses today.
2. **Depth and wide books.** Fills reached by a sweep behind the touch (13 % of volume) net +0.55 ¢; fills at the touch −0.02; price-improving −0.38.
   Books of 3+ ticks (6 % of volume) net +1.23 ¢, 2 ticks +0.34, 1 tick −0.05 (87 % of volume). The touch in a 1-tick book is where the rebate is farmed
   and nothing else.
3. **The clock.** Minutes 8–11 lose (−0.3 to −0.5 ¢/share, −31 k USD over 13 days), minutes 12–13 earn (+0.35, +0.51), minute 0 +0.29. The winners
   are over-weight in the last 2 minutes; the losers under-weight.

## Reading for the plan

The competition clears ≈ 0 before rebates, reprices jumps in 250 ms without reading Binance, and leaves three things on the table: the slow-drift
cancel state (the fair-value harness's gap feature, D-054, is exactly that signal, now with a market-wide price tag of ≈ 0.1 ¢/share), depth and
wide-spread quoting (+0.5 to +1.2 ¢/share on a small share of volume), and the minute-of-window profile. No latency project is needed to match
them: 250 ms is reachable from the VPS (feed 130 ms + order path ~50 ms, D-031). The rebate (0.22 ¢) remains the largest single term for any
maker here, which is why the population survives at zero.

> note (skills 2, 6, 7): this is a *cancel race* and *flow attribution* measurement. A desk measures its competitors' reaction time from the public
> book, in venue time, as the ECDF of "stale level gone" after an external shock, and reads its own place on that curve; it attributes P&L by level
> (queue position bought with a worse price), spread state and clock before touching the model. The common mistake is to assume the incumbents
> are fast and informed because the market is: here they are fast on jumps and blind on drift, and the money sits in the blind spot, not in the race.

## Limits

13 days; mid reference; rebates estimated from the fee schedule, liquidity rewards invisible; one firm may run several wallets; "what a cancel keeps"
assumes the cancelled quote is simply not filled (no queue simulation, no re-entry, no fills lost that would have been good); the jump time is the first
threshold crossing, so reaction times include the remainder of the move; 11-06 is a partial recording day (its race row is off); venue clocks without a
measured offset (NTP-level, far below the 250 ms found).


## Cancel rule in the simulator (partial, 2026-11-19)

No simulator run was done (budget cut). A measured-fill ceiling on rung-3-like fills is in [`competitors/sim_rule.md`](competitors/sim_rule.md): not a simulation, not a Gate B number.
