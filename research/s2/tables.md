# S2 tables — 2026-11-13, 2026-11-14, 2026-11-15 (oracles on their own second, venues on venue time, D-046)

## Oracle prints
| oracle | seconds | printed_pct | gaps | longest_gap_s | value_changes_pct | recv_after_second_p50_ms | recv_after_second_p99_ms |
|---|---|---|---|---|---|---|---|
| chainlink | 183168 | 99.962 | 8 | 36 | 99.1 | 1161 | 2005 |
| twap60 | 183168 | 99.961 | 10 | 36 | 75.1 | 1265 | 2075 |
| pyth | 183168 | 99.955 | 9 | 48 | 94.5 | 155 | 180 |
| rtds_chainlink | 183168 | 81.042 | 1259 | 6651 | 99.8 | 1390 | 2208 |
| twap60 − chainlink (bp) | 183095 |  |  |  |  | 0.07 | 22.3 |
| rtds − chainlink same second (bp) | 148433 |  |  |  | 0 | 234 |  |

## Lag kernel vs the leaders' composite (OLS of the oracle's 1 s change on 200 ms composite changes)
| oracle | level_lag_s | kernel_centre_s | pass_through | r2 | n |
|---|---|---|---|---|---|
| chainlink | 0.573 | 1.073 | 0.933 | 0.803 | 181353 |
| pyth | 0.255 | 0.755 | 0.955 | 0.89 | 181339 |
| rtds_chainlink | 0.579 | 1.079 | 0.938 | 0.814 | 145766 |

level_lag = the oracle's value at second s ≈ the composite at s − level_lag; pass-through 1 = the whole composite move arrives.
## Venue mix: share of each venue in the oracle's moves (NNLS on kernel-filtered venue changes, shares sum to 1)
| oracle | bn_perp | bn_spot | okx | bybit | cb | hl | r2_joint |
|---|---|---|---|---|---|---|---|
| chainlink | 0.219 | 0.234 | 0.149 | 0.181 | 0.217 | 0 | 0.814 |
| rtds_chainlink | 0.226 | 0.226 | 0.153 | 0.183 | 0.213 | 0 | 0.824 |
| pyth | 0.249 | 0.29 | 0.147 | 0.194 | 0.119 | 0 | 0.904 |

### Same shares fitted per day: min … max over days
| oracle | bn_perp | bn_spot | okx | bybit | cb | hl |
|---|---|---|---|---|---|---|
| chainlink | 0.216 … 0.218 | 0.234 … 0.234 | 0.128 … 0.175 | 0.171 … 0.196 | 0.177 … 0.251 | 0.0 … 0.0 |
| pyth | 0.244 … 0.255 | 0.252 … 0.325 | 0.134 … 0.16 | 0.189 … 0.203 | 0.097 … 0.141 | 0.0 … 0.0 |
| rtds_chainlink | 0.219 … 0.232 | 0.219 … 0.233 | 0.127 … 0.187 | 0.169 … 0.203 | 0.159 … 0.251 | 0.0 … 0.0 |

## R² of each venue alone (kernel-filtered)
| oracle | bn_perp | bn_spot | okx | bybit | cb | hl |
|---|---|---|---|---|---|---|
| chainlink | 0.789 | 0.767 | 0.771 | 0.773 | 0.776 | 0.375 |
| pyth | 0.871 | 0.849 | 0.846 | 0.848 | 0.834 | 0.34 |
| rtds_chainlink | 0.8 | 0.777 | 0.783 | 0.785 | 0.787 | 0.379 |

## Composite (USDT perps) minus Chainlink (USD), lag-aligned, bp
| day | seconds | median_bp | p05_bp | p95_bp |
|---|---|---|---|---|
| 2026-11-13 | 10294 | 6.33 | 5.43 | 7.86 |
| 2026-11-14 | 85422 | 4.47 | 1.79 | 6.16 |
| 2026-11-15 | 86029 | 0.93 | -0.49 | 2.53 |

## TWAP convention: share of TWAP prints equal to the mean of Chainlink [s − d − 59, s − d]
| d_s | exact_pct | median_abs_err_bp | p99_abs_err_bp |
|---|---|---|---|
| 0 | 0.16 | 0.191 | 1.664 |
| 1 | 0.31 | 0.1145 | 1.086 |
| 2 | 30.63 | 0.0321 | 0.544 |
| 3 | 56.66 | 0.0005 | 0.427 |
| 4 | 0.47 | 0.0921 | 0.899 |
| 5 | 0.19 | 0.1681 | 1.481 |
| 6 | 0.13 | 0.2423 | 2.059 |
| -1 | 11.45 |  |  |

P(same d as the previous second) = 0.50
## Rebuilding the official boundary prices (202 resolved windows with finalPrice, 203 with priceToBeat)
| rebuild | n | median_abs_bp | p95_abs_bp | max_abs_bp | within_0.5bp_pct | within_2bp_pct | mean_bp | chain_breaks | chain_pairs |
|---|---|---|---|---|---|---|---|---|---|
| twap_stream | 405 | 0 | 0 | 0 | 100 | 100 | 0 | 0 | 202 |
| cl_d3 | 405 | 0.001 | 0.209 | 0.817 | 99.5 | 100 | -0 | 0 | 202 |
| cl_d2 | 405 | 0.0288 | 0.266 | 1.14 | 98.5 | 100 | -0.004 | 0 | 202 |
| cl_mix | 405 | 0.0349 | 0.152 | 0.49 | 100 | 100 | -0.002 | 0 | 202 |
| composite | 387 | 0.1864 | 0.723 | 1.278 | 87.6 | 100 | -0 | 0 | 202 |
| cl_point | 405 | 2.5306 | 10.237 | 53.834 | 9.9 | 42 | -0.108 | 0 | 202 |

twap_stream = our recorded TWAP60 value at the boundary second; cl_* = mean of our 1 s Chainlink prints; composite = the leaders' mean moved to Chainlink's level (trailing 15-min median basis) and lag; cl_point = Chainlink spot at the boundary (no averaging).
Outcome rule check: Up iff finalPrice ≥ priceToBeat holds by construction on Gamma; 202 windows with both values.
## Settlement forecast error by seconds to the end (random walk from Chainlink; σ from trailing-hour 1-min changes)
| m_s | n | n_future_s | tau_eff_s | rms_err_bp | pred_tau_eff_bp | pred_naive_bp | vr_tau_eff | vr_tau_eff_se | vr_naive | rms_err_comp_bp | median_abs_err_bp | cents_per_bp_atm_realised | cents_per_bp_atm_naive |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 201 | 0 | 0 | 0.098 | 0 | 1.273 |  |  | 0.008 | 0.099 | 0.001 |  | 31.3 |
| 2 | 201 | 0 | 0 | 0.098 | 0 | 1.801 |  |  | 0.004 | 0.099 | 0.001 |  | 22.1 |
| 3 | 201 | 0 | 0 | 0.098 | 0 | 2.206 |  |  | 0.003 | 0.099 | 0.001 |  | 18.1 |
| 4 | 201 | 1 | 0 | 0.1 | 0.021 | 2.547 | 28.882 | 11.316 | 0.002 | 0.098 | 0.011 |  | 15.7 |
| 5 | 201 | 2 | 0 | 0.106 | 0.047 | 2.848 | 6.356 | 2.481 | 0.002 | 0.101 | 0.018 |  | 14 |
| 7 | 201 | 4 | 0.01 | 0.138 | 0.116 | 3.369 | 1.612 | 0.503 | 0.002 | 0.124 | 0.043 |  | 11.8 |
| 10 | 201 | 7 | 0.04 | 0.293 | 0.251 | 4.027 | 1.375 | 0.531 | 0.005 | 0.286 | 0.096 |  | 9.9 |
| 15 | 201 | 12 | 0.18 | 0.565 | 0.541 | 4.932 | 1.204 | 0.309 | 0.014 | 0.555 | 0.168 | 70.5 | 8.1 |
| 20 | 201 | 17 | 0.5 | 0.988 | 0.897 | 5.695 | 1.073 | 0.196 | 0.027 | 0.927 | 0.325 | 40.4 | 7 |
| 30 | 201 | 27 | 1.93 | 1.948 | 1.767 | 6.975 | 1.485 | 0.481 | 0.095 | 1.825 | 0.692 | 20.5 | 5.7 |
| 40 | 201 | 37 | 4.88 | 2.538 | 2.814 | 8.054 | 1.078 | 0.301 | 0.132 | 2.441 | 1.2 | 15.7 | 5 |
| 50 | 201 | 47 | 9.92 | 3.664 | 4.011 | 9.005 | 0.948 | 0.202 | 0.188 | 3.562 | 1.519 | 10.9 | 4.4 |
| 60 | 201 | 57 | 17.6 | 5.077 | 5.343 | 9.864 | 1.085 | 0.165 | 0.318 | 5.027 | 2.263 | 7.9 | 4 |
| 63 | 201 | 60 | 20.5 | 5.48 | 5.766 | 10.107 | 1.011 | 0.152 | 0.329 | 5.577 | 2.307 | 7.3 | 3.9 |
| 70 | 201 | 60 | 27.5 | 5.843 | 6.678 | 10.654 | 0.875 | 0.11 | 0.344 | 5.843 | 2.644 | 6.8 | 3.7 |
| 90 | 201 | 60 | 47.5 | 8.47 | 8.776 | 12.08 | 0.978 | 0.138 | 0.516 | 8.528 | 3.623 | 4.7 | 3.3 |
| 120 | 201 | 60 | 77.5 | 12.017 | 11.21 | 13.948 | 1.261 | 0.214 | 0.814 | 11.566 | 5.123 | 3.3 | 2.9 |
| 180 | 201 | 60 | 137.5 | 14.777 | 14.93 | 17.082 | 1.312 | 0.441 | 1.002 | 14.648 | 6.513 | 2.7 | 2.3 |
| 300 | 201 | 60 | 257.5 | 17.809 | 20.435 | 22.057 | 1.046 | 0.256 | 0.898 | 17.941 | 9.496 | 2.2 | 1.8 |
| 600 | 200 | 60 | 557.5 | 29.126 | 30.081 | 31.207 | 1.631 | 0.582 | 1.516 | 29.044 | 12.657 | 1.4 | 1.3 |
| 900 | 200 | 60 | 857.5 | 37.627 | 37.239 | 38.15 | 1.399 | 0.431 | 1.333 | 36.99 | 17.36 | 1.1 | 1 |

τ_eff uses d = 3: the TWAP at T averages Chainlink [T − 62, T − 3], so at m ≤ 3 nothing is left to forecast.
## Predicting Chainlink's next-second change (out of sample: fit one day, score another)
| predictors | r2_out_of_sample | r2_min | coefs_pooled | n |
|---|---|---|---|---|
| pyth change | 0.277 | 0.268 | pyth_change +0.497 | 183017 |
| pyth change + gap | 0.396 | 0.384 | pyth_change +0.209, pyth_gap +0.746 | 183017 |
| composite change + gap | 0.45 | 0.438 | comp_change +0.184, comp_gap +0.535 | 181315 |
| chainlink own change | 0.051 | 0.047 | cl_change +0.228 | 183083 |
| pyth + composite + own | 0.466 | 0.454 | pyth_change -0.062, pyth_gap +0.316, comp_change +0.270, comp_gap +0.347, cl_change -0.068 | 181242 |
