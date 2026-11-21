# Dashboard change log

Written by `polymm dashboard` (src/polymm/dashboard_log.py); one entry per build that changed something, newest first.
Every build is committed as `dashboard_log/dashboard_data.json`; to see an old one: `git log --oneline -- dashboard_log/dashboard_data.json`, then `ops/dashboard_at.sh <rev>`.

## 2026-11-21T10:10:42Z · data through 2026-11-21 · code 26f66a2

- New decision D-061 (2026-11-21): Dashboard shows current results only, fed by one result card per stage; every build is kept in git
- tests_passed: 192 → 201
- last_decision: D-060 → D-061
- last_decision_date: 2026-11-20 → 2026-11-21

## 2026-11-21T09:58:00Z · data through 2026-11-21 · code 26f66a2

- Decision list added to the dashboard: D-001 … D-060 (60 decisions).
- New result · Fair-value forecast · Feature ladder: every harness run against the benchmarks: 2 judged runs; the best against the Kalman benchmark at 1 s is 'gap_split' at -0.035 ¢ — still behind it. The Kalman itself beats no-move by +0.066 ¢ at 1 s.
- New result · Fair-value forecast · Harness run · gap · features [g]: Features [g] beat the no-move forecast at 1 s by +0.019 ¢ RMS (11/11 folds, t = 6.2) and lose to the Kalman benchmark by 0.047 ¢ (1/11 folds won).
- New result · Fair-value forecast · Harness run · gap_split · features [gu, gv]: Features [gu, gv] beat the no-move forecast at 1 s by +0.030 ¢ RMS (11/11 folds, t = 11.8) and lose to the Kalman benchmark by 0.035 ¢ (1/11 folds won).
- New result · Counterparties · Taker forensics: who takes term ② on BTC 15m: Term ② at 60 s is 238.6 k USD over 13 days; the top 50 wallets take 78 % of it with 28 % of volume. 50 'followers' trading 0.5–5 s behind Binance take 38 %. Cancelling on a ≥ 1 bp Binance move in the last 2 s avoids 30 % of term ② for 17 % of volume.
- New result · Counterparties · Incumbent makers on BTC 15m: All makers together net +11.8 k USD before rebates (72 k of rebates): the population earns the rebate and nothing else. They reprice a 3 bp Binance jump in 240 ms (median day), but 17 % of maker volume fills while Binance has already moved ≥ 1 bp against the quote in the last 2 s, at -0.51 ¢/share.
- New result · Market selection · Venue screen from public tape: Across 84 ranked markets (113 k USD/h) the volume-weighted maker markout is -0.17 ¢/share: the average resting maker loses venue-wide, as on BTC 15m. 34 have the score interval above zero; the credible positives are thin-touch event ladders and tick-floor sports, and every score is a pro-rata ceiling.
- queue_probes: 10,727,508 → 11,470,110
- queue_fill60_touch: 0.1364 → 0.1352
- queue_fill60_improve: 0.2313 → 0.2283
- queue_v60_touch_c: -0.162 → -0.1651
- queue_v60_improve_c: -0.1918 → -0.212
- queue_v60_touch_passive_c: -1.053 → -1.084
