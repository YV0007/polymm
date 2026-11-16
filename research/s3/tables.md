# S3 tables — 2026-11-13, 2026-11-14, 2026-11-15 (venue clocks, D-046)

## β = 10⁴·ln(USDT/USD) from Coinbase USDT-USD, per day
| day | seconds | median_bp | p05_bp | p95_bp | min_bp | max_bp | changes_per_hour | usdt_usd_median |
|---|---|---|---|---|---|---|---|---|
| 2026-11-13 | 10343 | -11.36 | -11.96 | -10.36 | -11.96 | -10.26 | 34.8 | 0.99887 |
| 2026-11-14 | 86386 | -9.55 | -10.76 | -6.65 | -10.86 | -5.85 | 30.5 | 0.99904 |
| 2026-11-15 | 86377 | -5.95 | -7.05 | -4.75 | -8.15 | -0.95 | 21.4 | 0.9994 |

A USDT price reads high by −β: with USDT at 0.9993 USD, BTC/USDT is 7 bp above BTC/USD.
## How far β moves vs BTC over the same horizon
| horizon_s | n | beta_std_bp | btc_std_bp | beta_share_of_btc_std | beta_p99_abs_bp | beta_max_abs_bp | share_beta_moved |
|---|---|---|---|---|---|---|---|
| 1 | 181710 | 0.023 | 1.16 | 0.0194 | 0 | 5.802 | 0.007 |
| 10 | 181125 | 0.051 | 3.9 | 0.013 | 0.2 | 5.802 | 0.05 |
| 60 | 180575 | 0.102 | 9.58 | 0.0106 | 0.4 | 5.802 | 0.177 |
| 300 | 180214 | 0.219 | 21.51 | 0.0102 | 0.9 | 5.902 | 0.464 |
| 900 | 179607 | 0.386 | 39.19 | 0.0098 | 1.301 | 5.702 | 0.726 |
| 3600 | 177270 | 0.78 | 83.94 | 0.0093 | 2.702 | 5.802 | 0.944 |

## The gaps (1-minute means): level, currency part, premium; regression on β
| gap | minutes | median_bp | currency_part_bp | premium_bp | premium_p05_bp | premium_p95_bp | slope_on_beta_levels | r2_levels | slope_on_beta_15min_changes | r2_15min_changes |
|---|---|---|---|---|---|---|---|---|---|---|
| bn_perp − cb | 3002 | 2.74 | 7.29 | -4.78 | -5.71 | -3.49 | -0.974 | 0.877 | -0.763 | 0.143 |
| bn_spot − cb | 3010 | 7.05 | 7.29 | -0.25 | -1.21 | 0.93 | -0.969 | 0.893 | -0.82 | 0.212 |
| okx − cb | 3019 | 2.09 | 7.29 | -5.08 | -6.05 | -3.9 | -1.025 | 0.896 | -0.68 | 0.13 |
| bybit − cb | 3019 | 2.73 | 7.29 | -4.98 | -6.17 | -3.54 | -1.03 | 0.862 | -0.729 | 0.127 |
| comp − chainlink | 3001 | 2.5 | 7.29 | -4.95 | -5.7 | -4.08 | -1.048 | 0.946 | -0.715 | 0.222 |
| cb − chainlink | 3017 | -0.02 |  | -0.02 | -0.63 | 0.51 | -0.036 | 0.038 | 0.017 | 0 |

slope −1 with high R² = the gap moves one for one with the currency; premium = gap + β (what is left).
## β inside a 15-minute window vs the settlement's uncertainty at the window start
| windows | median_abs_beta_change_bp | p95_abs_beta_change_bp | max_abs_beta_change_bp | median_settlement_sd_bp | p95_ratio_change_to_sd |
|---|---|---|---|---|---|
| 196 | 0.15 | 0.9 | 2.051 | 28.2 | 0.0319 |

## Tracking Chainlink each second with the converted composite (lagged 0.57 s)
| conversion | seconds | median_abs_bp | p95_abs_bp | mean_bp |
|---|---|---|---|---|
| none | 181746 | 2.509 | 6.246 | 2.814 |
| slow_level | 181449 | 0.305 | 1.163 | -0.019 |
| live_beta | 181437 | 0.299 | 1.113 | -0.009 |
| live_beta_60s_median | 181449 | 0.3 | 1.115 | -0.009 |
| coinbase | 180863 | 0.32 | 1.167 | -0.015 |

## Rebuilding finalPrice from the venues under each conversion (mean over [T−62, T−3])
| conversion | windows | median_abs_bp | p95_abs_bp | max_abs_bp | within_0.5bp_pct | mean_bp |
|---|---|---|---|---|---|---|
| none | 193 | 2.284 | 6.054 | 7.766 | 13 | 2.762 |
| slow_level | 193 | 0.186 | 0.712 | 1.278 | 87.6 | 0 |
| live_beta | 193 | 0.184 | 0.598 | 1.12 | 89.6 | 0.011 |
| live_beta_60s_median | 193 | 0.183 | 0.618 | 1.017 | 89.1 | 0.013 |
| coinbase | 193 | 0.209 | 0.69 | 1.466 | 86 | 0.008 |
