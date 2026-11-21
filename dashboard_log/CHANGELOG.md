# Dashboard change log

Written by `polymm dashboard` (src/polymm/dashboard_log.py); one entry per build that changed something, newest first.
Every build is committed as `dashboard_log/dashboard_data.json`; to see an old one: `git log --oneline -- dashboard_log/dashboard_data.json`, then `ops/dashboard_at.sh <rev>`.

## 2026-11-21T20:50:11Z · data through 2026-11-21 · code 2805050

- rewards_live_markets: 8,153 → 7,909
- rewards_pool_usd_day: 7.393e+04 → 6.854e+04
- rewards_best_sector_yield1k: 0.008 → 0.007617
- rewards_screen_snaps: 3 → 6

## 2026-11-21T11:02:08Z · data through 2026-11-21 · code 2805050

- rewards_live_markets: 8,045 → 8,153
- rewards_pool_usd_day: 6.43e+04 → 7.393e+04
- rewards_best_sector_yield1k: 0.005741 → 0.008
- sim_best_mean: 0.19 → 0.2198
- sim_best_se: 0.3123 → 0.2918
- sim_best_lockbox_mean: 0.5773 → -0.4148
- sim_lockbox: 2026-11-19 → 2026-11-20
- sim_test_days: 2026-11-07, 2026-11-08, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-14, 2026-11-15, 2026-11-16, 2026-11-17, 2026-11-18 → 2026-11-07, 2026-11-08, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-14, 2026-11-15, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19
- mm_test_days: 2026-11-07, 2026-11-08, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-14, 2026-11-15, 2026-11-16, 2026-11-17, 2026-11-18 → 2026-11-07, 2026-11-08, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-14, 2026-11-15, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19
- mm_lockbox: 2026-11-19 → 2026-11-20
- mm_test_windows: 1,123 → 1,219
- mm_test_mean: -0.2659 → -0.2237
- mm_test_se: 0.1538 → 0.1435
- mm_test_lo95: -0.5673 → -0.5049
- mm_test_hi95: 0.0355 → 0.0574
- mm_test_c1_c: 0.761 → 0.765
- mm_test_c2_c: -1.529 → -1.48
- mm_test_c4_c: 0.26 → 0.258
- mm_test_net_c: -0.509 → -0.456
- mm_test_c3_mean: 0.4819 → 0.4521
- mm_test_total_mean: 0.216 → 0.2284
- mm_lockbox_mean: 0.2776 → -0.069
- mm_lockbox_se: 0.2864 → 0.3942
- mm_lockbox_lo95: -0.2837 → -0.8417
- mm_lockbox_hi95: 0.8389 → 0.7037
- mm_lockbox_c1_c: 1.023 → 0.516
- mm_lockbox_c2_c: 1.135 → -0.837
- mm_lockbox_c4_c: 0.249 → 0.148
- mm_lockbox_net_c: 2.407 → -0.173
- mm_lockbox_c3_mean: 0.1038 → 0.0576
- mm_lockbox_total_mean: 0.3814 → -0.0114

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
