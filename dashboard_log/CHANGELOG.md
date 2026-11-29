# Dashboard change log

Written by `polymm dashboard` (src/polymm/dashboard_log.py); one entry per build that changed something, newest first.
Every build is committed as `dashboard_log/dashboard_data.json`; to see an old one: `git log --oneline -- dashboard_log/dashboard_data.json`, then `ops/dashboard_at.sh <rev>`.

## 2026-11-27T16:32:36Z · data through 2026-11-23 · code b2cab24

- New decision D-067 (2026-11-26): Copy-trading the predict.fun wallet `predictingfuture` (0x37ad…20ae): not with money; paper-copy forward if pursued
- New decision D-068 (2026-11-26): The 100 ms grid never holds a full hour of the perp: chunked reduction, single-column clean-window pass
- New decision D-069 (2026-11-26): Bybit's 10 ms level-1 book is recorded as `bybit_bbo`, beside the 20 ms level-50 book and the 100 ms ticker
- New decision D-070 (2026-11-26): The precision-weighted perp composite is a third BTC source of the harness; judged against the perp it cuts the cent error 1.7 % on 9 of 9 days; equal weights; not promoted yet
- New decision D-071 (2026-11-26): The equal-weight perp composite is the harness BTC source; the perp becomes the control; jump rows fixed on the composite; the weighting is to be revisited
- New decision D-072 (2026-11-27): `polymm-feeds fetch` downloads 64 objects at a time, verifies each body against its ETag and renames atomically; 62× faster on the laptop, identical bytes
- New decision D-073 (2026-11-27): The refresh fetches an explicit allowlist: every prefix has a reader in the pipeline, found by reading the code; checks-only tables are opt-in (`WITH_CHECKS=1`)
- New decision D-074 (2026-11-27): The refresh stays on the legacy spot fair value for now; moving it to the composite harness is a seven-step plan, of which the adapter-free pieces are in place; `bybit_bbo` reaches the composite builder, an absent venue is dropped loudly, never cached
- Feature ladder: every harness run against the benchmarks · runs judged: 7 → 17
- Feature ladder: every harness run against the benchmarks · best vs Kalman, 1 s: 0.01133 → 0.024
- Feature ladder: every harness run against the benchmarks · Kalman vs no-move, 1 s: 0.09394 → 0.1053
- Feature ladder: every harness run against the benchmarks: rerun on 2026-11-26 — 17 judged runs (4 on the Binance composite, the BTC source since D-066); the best against the Kalman benchmark at 1 s is 'guard_e120' at +0.024 ¢ — ahead of it. The Kalman itself beats no-move by +0.105 ¢ at 1 s on those days.
- New result · Fair-value forecast · Harness run · comp_bnokx · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC composite: BTC from the perp composite: features [m0, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.117 ¢ RMS (9/9 folds, t = 29.5) and beat the Kalman benchmark by 0.015 ¢ (8/9 folds won).
- New result · Fair-value forecast · Harness run · comp_eq · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC composite: BTC from the perp composite: features [m0, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.129 ¢ RMS (9/9 folds, t = 34.3) and beat the Kalman benchmark by 0.020 ¢ (9/9 folds won).
- New result · Fair-value forecast · Harness run · comp_prec · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC composite: BTC from the perp composite: features [m0, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.126 ¢ RMS (9/9 folds, t = 32.5) and beat the Kalman benchmark by 0.019 ¢ (9/9 folds won).
- New result · Fair-value forecast · Harness run · guard_e120 · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC composite: BTC from the perp composite: features [m0, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.129 ¢ RMS (9/9 folds, t = 31.1) and beat the Kalman benchmark by 0.024 ¢ (9/9 folds won).
- Harness run · perp_bands_bend · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC perp: status current → superseded
- New result · Fair-value forecast · Harness run · perp_base · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC perp: BTC from the Binance perp (superseded by the composite runs, D-071): features [m0, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.107 ¢ RMS (8/8 folds, t = 27.8) and beat the Kalman benchmark by 0.011 ¢ (8/8 folds won).
- New result · Fair-value forecast · Harness run · perp_base9 · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC perp: BTC from the Binance perp (superseded by the composite runs, D-071): features [m0, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.105 ¢ RMS (9/9 folds, t = 27.3) and beat the Kalman benchmark by 0.011 ¢ (9/9 folds won).
- New result · Fair-value forecast · Harness run · perp_base9_jc · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC perp: BTC from the Binance perp (superseded by the composite runs, D-071): features [m0, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.105 ¢ RMS (9/9 folds, t = 27.3) and beat the Kalman benchmark by 0.011 ¢ (9/9 folds won).
- New result · Fair-value forecast · Harness run · perp_t1_scale · features [m0, m1, m2, m3, m4, u0, u1, b0, r0] · BTC perp: BTC from the Binance perp (superseded by the composite runs, D-071): features [m0, m1, m2, m3, m4, u0, u1, b0, r0] beat the no-move forecast at 1 s by +0.107 ¢ RMS (8/8 folds, t = 27.7) and beat the Kalman benchmark by 0.011 ¢ (8/8 folds won).
- New result · Fair-value forecast · Harness run · perp_t2_twap · features [w0, w1, w2, w3, w4, u0, u1, b0] · BTC perp: BTC from the Binance perp (superseded by the composite runs, D-071): features [w0, w1, w2, w3, w4, u0, u1, b0] beat the no-move forecast at 1 s by +0.107 ¢ RMS (8/8 folds, t = 27.8) and beat the Kalman benchmark by 0.011 ¢ (8/8 folds won).
- New result · Fair-value forecast · Harness run · perp_t3_dir · features [m0t, m0a, m1, m2, m3, m4, u0, u1, b0] · BTC perp: BTC from the Binance perp (superseded by the composite runs, D-071): features [m0t, m0a, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.107 ¢ RMS (8/8 folds, t = 27.9) and beat the Kalman benchmark by 0.011 ¢ (8/8 folds won).
- New result · Fair-value forecast · Book response to a BTC jump: composite vs single venues: After a ≥ 1 bp jump the book is half-way at 264 ms on the perp and 281 ms on the composite, 90 % done at 1 s on both: the delay is the book's own, not venue noise. The composite raises the final response from 1.79 to 1.98 ¢/bp with 18 % fewer events. 100 ms after we see a jump, 1.57 ¢ per bp is still to come.
- tests_passed: 204 → 217
- tests_failed: 1 → 0
- cards_current: 5 → 9
- cards_total: 11 → 22
- checks_failing: 9 → 8
- Check now passing: test suite (217 passed, 1 skipped, 19 warnings in 75.48s (0:01:15))

## 2026-11-25T18:12:06Z · data through 2026-11-23 · code 34aff2b

- Data through 2026-11-21 → 2026-11-23.
- New decision D-062 (2026-11-23): Judge weighting: W2 (horizon weights, squared loss) becomes the scored model; W3 (Huber) is carried as the side model
- New decision D-063 (2026-11-23): The bucket is the only store; the laptop stops pulling and keeps the small parsed layers; the refresh runs weekly on a burst server; the VPS prunes itself
- New decision D-064 (2026-11-23): Rung 3 quoted off the core linear W2 forecast: no better than its own fair value; the Stoikov adjustment, a worse forecast of the mid, is worth ≈ 0.84 USD per window
- New decision D-065 (2026-11-24): Size term $b_0 = m_0 \min(|m_0|, c)$ joins the age bands: the response is concave in move size, the term is negative on 13 of 13 folds
- New decision D-066 (2026-11-25): The Binance perp is the BTC source of the fair-value harness and its stream; the spot runs are superseded
- Feature ladder: every harness run against the benchmarks · runs judged: 2 → 7
- Feature ladder: every harness run against the benchmarks · best vs Kalman, 1 s: -0.03528 → 0.01133
- Feature ladder: every harness run against the benchmarks · Kalman vs no-move, 1 s: 0.06566 → 0.09394
- Feature ladder: every harness run against the benchmarks: rerun on 2026-11-25 — 7 judged runs (1 on the Binance perp, the BTC source since D-066); the best against the Kalman benchmark at 1 s is 'perp_bands_bend' at +0.011 ¢ — ahead of it. The Kalman itself beats no-move by +0.094 ¢ at 1 s on those days.
- New result · Fair-value forecast · Harness run · bands · features [m0, m1, m2, m3, m4, u0, u1] · BTC spot: BTC from the Binance spot (superseded by the perp runs, D-066): features [m0, m1, m2, m3, m4, u0, u1] beat the no-move forecast at 1 s by +0.075 ¢ RMS (13/13 folds, t = 18.7) and beat the Kalman benchmark by 0.009 ¢ (11/13 folds won).
- New result · Fair-value forecast · Harness run · bands_bend · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC spot: BTC from the Binance spot (superseded by the perp runs, D-066): features [m0, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.079 ¢ RMS (13/13 folds, t = 19.5) and beat the Kalman benchmark by 0.012 ¢ (13/13 folds won).
- New result · Fair-value forecast · Harness run · bands_w3 · features [m0, m1, m2, m3, m4, u0, u1] · BTC spot: BTC from the Binance spot (superseded by the perp runs, D-066): features [m0, m1, m2, m3, m4, u0, u1] beat the no-move forecast at 1 s by +0.074 ¢ RMS (13/13 folds, t = 19.5) and beat the Kalman benchmark by 0.008 ¢ (11/13 folds won).
- Harness run · gap · features [g] · BTC spot: status current → superseded
- Harness run · gap · features [g] · BTC spot · vs no-move, 0.25 s: 0.005878 → 0.00878
- Harness run · gap · features [g] · BTC spot · vs no-move, 1 s: 0.01891 → 0.02228
- Harness run · gap · features [g] · BTC spot · vs Kalman, 0.25 s: -0.02773 → -0.02483
- Harness run · gap · features [g] · BTC spot · vs Kalman, 1 s: -0.04675 → -0.04338
- Harness run · gap · features [g] · BTC spot · plateau β(g): 0.1068 → 0.1096
- Harness run · gap · features [g] · BTC spot: rerun on 2026-11-23 — BTC from the Binance spot (superseded by the perp runs, D-066): features [g] beat the no-move forecast at 1 s by +0.022 ¢ RMS (11/11 folds, t = 6.5) and lose to the Kalman benchmark by 0.043 ¢ (1/11 folds won).
- Harness run · gap_split · features [gu, gv] · BTC spot: status current → superseded
- New result · Fair-value forecast · Harness run · perp_bands_bend · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC perp: BTC from the Binance perp: features [m0, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.105 ¢ RMS (9/9 folds, t = 27.3) and beat the Kalman benchmark by 0.011 ¢ (9/9 folds won).
- New result · Fair-value forecast · Harness run · spot_bands_bend_1114 · features [m0, m1, m2, m3, m4, u0, u1, b0] · BTC spot: BTC from the Binance spot (superseded by the perp runs, D-066): features [m0, m1, m2, m3, m4, u0, u1, b0] beat the no-move forecast at 1 s by +0.082 ¢ RMS (9/9 folds, t = 27.4) and beat the Kalman benchmark by 0.014 ¢ (9/9 folds won).
- fair_skill30_15m: 0.01016 → 0.009772
- fair_skill30_15m_se: 0.000772 → 0.000699
- stoikov_skill30_15m: 0.007754 → 0.007572
- fair_brier_15m: 0.1457 → 0.1466
- mid_brier_15m: 0.1457 → 0.1467
- tests_passed: 201 → 204
- tests_failed: 0 → 1
- cards_current: 6 → 5
- cards_total: 6 → 11
- checks_failing: 7 → 9
- Check now FAILING: reward configuration snapshot is from the last 2 days (2026-11-21)
- Check now FAILING: test suite (1 failed, 204 passed, 1 skipped, 19 warnings in 69.57s (0:01:09))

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
