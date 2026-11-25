# Rung 3 with the core linear W2 forecast as its fair value — simulator A/B (2026-11-23)

> Question: the harness says the age-band W2 model forecasts the next mid better than rung 3's own fair value
> (`research/fv_bands_reading.md` §7). Does that better forecast earn anything when rung 3 quotes off it?
> Code: `src/polymm/fv/stream.py` (the forecast stream), `src/polymm/sim/fv_ab.py` (the A/B). Outputs: `reports/fv/stream/`,
> `reports/sim_fv/` (`windows.parquet`, `summary.csv`, `table.csv`, `meta.json`, `run.log`). Tables below are printed by
> `research/fv/sim_rung3_tables.py` from those files.

## 1. What was compared

Four fair-value streams, the same prepared day each time (book, trades, levels, latency 75 ms, seed, rung-3 setting selected
walk-forward in `reports/sim/sim_params.json`), both fill models (pessimistic, matched). Attribution ①②③④ (D-039) is always
against the **base** stream, one yardstick, so ② means the same thing in every row and the paired difference per window is the test.

| variant | fair value quoted | what it isolates |
|---|---|---|
| base | rung 3's own fair (formula below): book log-odds plus the Stoikov spread × imbalance adjustment, pulled 5 % toward the model anchor, on every touch change and Binance tick (D-038) | the reference |
| mid | the mid itself at every touch change, nothing else | removes the Stoikov adjustment and the model anchor, adds no forecast |
| W2 1s | mid in log-odds plus the 1 s forecast (formula below), at the union of touch-change and grid instants | mid + the harness's 1 s forecast |
| W2 0.25s | the same with the 0.25 s forecast | mid + the 0.25 s forecast |

$$
\mathrm{base:}\quad x = x_{book} + w\,(x_{anch} - x_{book}),\qquad x_{book} = \mathrm{logit}(mid) + adj
$$

$$
\mathrm{W2:}\quad p_t = \sigma\big(\mathrm{logit}(mid_t) + \hat y_t(h)\big),\qquad h \in \{1\ \mathrm{s},\ 0.25\ \mathrm{s}\}
$$

$\hat y_t(h) = \sum_j \beta_j(h)\, z_{j,t}$ is the age-band dictionary fit (`m0..m4`, `u0`, `u1`; W2 weighting, D-062), refitted for
each day $d$ on the cached statistics of 11-07 … $d-1$ only (λ by leave-one-day-out). It is written at every 100 ms grid stamp
where the seven features are finite and the row is inside the judge's window or in the last minute (`last_ok`); the simulator
uses the latest stamp $g \le t$ while $t - g \le 100$ ms, otherwise the mid. Grid stamps are ceil bins (an update at .030 belongs
to the .100 stamp), so a forecast stamped $t$ is known at $t$.

Why the mid variant is in: the harness measured that rung 3's whole excess error over the mid is the Stoikov `adj`
(§7 of the reading). If the mid variant beats base, that adjustment was costing money; if it loses, a good forecast of the mid
and a good quoting level are different things.

## 2. Checks before reading numbers

- **Stream stamps** (`research/fv/check_stream.py`, 11-10): the stream's own `p` at stamp $t$ equals the mid of the last
  top-of-book update received at or before $t$ in 100 % of 690 830 rows; in 0 rows does it equal the first update after $t$
  when that differs (360 636 such rows). Training days all strictly before the stream day; stamps on the 100 ms grid, inside the day.
- **Mid variant = base minus adj and anchor** (`meta.json` → `streams.mid`, 11-09): at base's whole seconds,
  $p_{mid} - p_{base}$ has mean +0.038 ¢, RMS 0.594 ¢, mean |·| 0.428 ¢; the same numbers computed directly from the fair grid
  ($p_{fair} - mid$ in `fair_sec.parquet`: mean −0.038, RMS 0.594, mean |·| 0.428; Stoikov adj alone mean |·| 0.422 ¢, anchor
  alone 0.131 ¢, $w$ = 0.072) agree to the third decimal. Nothing else differs.
- **W2 with the forecast removed = mid**: the W2 streams' difference to base at whole seconds (mean +0.038, mean |·| 0.42 ¢) is
  the mid variant's; the forecast itself has sd 0.15–0.23 ¢ at 0.25 s and 0.32–0.49 ¢ at 1 s (`reports/fv/stream/meta.json`).
- Memory: peak RSS 3.7 GB on the first day (limit 5 GB, memory "no heavy runs on the laptop"); 220 s per day.

## 3. The cent-error comparison that motivated the run (from `fv_bands_reading.md` §7, not recomputed)

RMS cent error on the judge's rows, mean over the 12 test days 11-09 … 11-20:

| rows | h | zero (mid) | rung 3 per event | Kalman | W2 |
|---|---|---|---|---|---|
| all | 0.25 s | 0.553 | 0.848 | 0.520 | 0.515 |
| all | 1 s | 1.490 | 1.559 | 1.425 | 1.415 |
| jump | 0.25 s | 0.982 | 1.141 | 0.864 | 0.860 |
| jump | 1 s | 2.121 | 2.111 | 1.813 | 1.784 |

W2 over rung 3 per event: −39 % / −9 % RMS at 0.25 s / 1 s on all rows, −25 % / −15 % on jump rows, W2 better on all 12 days at
every horizon. Rung 3's excess over the mid is entirely the Stoikov adjustment (0.57 ¢ mean shift); the model anchor costs 0.025 ¢.

## 4. Results (12 days: test 11-09 … 11-19, lockbox 11-20; USD; ①+②+④ is the market-making edge, D-039; ③ shown, never counted)

Windows are the unit of independence (one 15-minute contract); SE = sd / √n over windows. "Days won" counts the days on which the
variant's mean paired difference to base is positive. Sign threshold at 5 % for 11 days: 9.

**test (11 days), pess fills**

| variant | windows | fills | shares | ① spread | ② adverse | ③ inventory | ④ rebate | ①+②+④ / window ± SE | Δ vs base / window ± SE | days won | ② / share (¢) | worst window |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| base | 1056 | 3258 | 27232 | 275.54 | -437.66 | 159.17 | 49.53 | -0.107 ± 0.135 | – | – | -1.61 | -59.92 |
| mid | 1056 | 5927 | 49138 | 102.87 | -1201.29 | 133.68 | 98.24 | -0.947 ± 0.166 | -0.841 ± 0.153 | 0/11 | -2.44 | -46.65 |
| W2 1s | 1056 | 4429 | 36784 | 127.50 | -515.98 | 92.79 | 73.52 | -0.298 ± 0.143 | -0.192 ± 0.145 | 3/11 | -1.40 | -49.61 |
| W2 0.25s | 1056 | 4478 | 37476 | 136.40 | -434.09 | -51.46 | 75.48 | -0.210 ± 0.148 | -0.104 ± 0.141 | 5/11 | -1.16 | -47.48 |

**test (11 days), matched fills**

| variant | windows | fills | shares | ① spread | ② adverse | ③ inventory | ④ rebate | ①+②+④ / window ± SE | Δ vs base / window ± SE | days won | ② / share (¢) | worst window |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| base | 1056 | 3744 | 31171 | 305.81 | -492.10 | 134.85 | 55.49 | -0.124 ± 0.139 | – | – | -1.58 | -52.93 |
| mid | 1056 | 6908 | 56566 | 141.29 | -1388.12 | -61.17 | 112.48 | -1.074 ± 0.171 | -0.950 ± 0.162 | 0/11 | -2.45 | -61.77 |
| W2 1s | 1056 | 5295 | 43875 | 151.85 | -587.66 | 122.41 | 87.25 | -0.330 ± 0.147 | -0.206 ± 0.159 | 3/11 | -1.34 | -49.61 |
| W2 0.25s | 1056 | 5310 | 43995 | 166.01 | -532.32 | -178.44 | 88.22 | -0.263 ± 0.151 | -0.139 ± 0.148 | 5/11 | -1.21 | -48.34 |

**lockbox (1 day), pess fills**

| variant | windows | fills | shares | ① spread | ② adverse | ③ inventory | ④ rebate | ①+②+④ / window ± SE | Δ vs base / window ± SE | days won | ② / share (¢) | worst window |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| base | 96 | 452 | 3819 | 21.78 | -31.36 | -12.25 | 5.66 | -0.041 ± 0.399 | – | – | -0.82 | -50.72 |
| mid | 96 | 789 | 6612 | 2.58 | -133.65 | 19.77 | 12.06 | -1.240 ± 0.499 | -1.199 ± 0.426 | 0/1 | -2.02 | -40.91 |
| W2 1s | 96 | 648 | 5292 | 9.08 | 11.92 | -1.25 | 9.82 | +0.321 ± 0.386 | +0.362 ± 0.454 | 1/1 | 0.23 | -34.65 |
| W2 0.25s | 96 | 606 | 5109 | 5.76 | -74.42 | 85.57 | 9.61 | -0.615 ± 0.410 | -0.574 ± 0.409 | 0/1 | -1.46 | -32.65 |

**lockbox (1 day), matched fills**

| variant | windows | fills | shares | ① spread | ② adverse | ③ inventory | ④ rebate | ①+②+④ / window ± SE | Δ vs base / window ± SE | days won | ② / share (¢) | worst window |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| base | 96 | 575 | 4826 | 26.26 | -35.90 | -49.40 | 6.87 | -0.029 ± 0.425 | – | – | -0.74 | -71.86 |
| mid | 96 | 1001 | 8270 | 5.19 | -141.58 | 52.76 | 15.13 | -1.263 ± 0.471 | -1.234 ± 0.444 | 0/1 | -1.71 | -43.77 |
| W2 1s | 96 | 853 | 6982 | 10.17 | 24.89 | 10.79 | 12.81 | +0.499 ± 0.408 | +0.527 ± 0.515 | 1/1 | 0.36 | -35.13 |
| W2 0.25s | 96 | 786 | 6605 | 6.17 | -87.42 | 84.96 | 12.53 | -0.716 ± 0.411 | -0.687 ± 0.429 | 0/1 | -1.32 | -44.22 |

**Per day, pessimistic fills: ①+②+④ per window (Δ vs base)**

| day | fold | base | mid | W2 1s | W2 0.25s |
|---|---|---|---|---|---|
| 11-09 | test | +0.258 | -1.210 (-1.468) | -0.289 (-0.547) | -0.178 (-0.435) |
| 11-10 | test | -0.452 | -1.004 (-0.552) | +0.216 (+0.668) | -0.139 (+0.314) |
| 11-11 | test | -0.638 | -1.893 (-1.255) | -0.963 (-0.326) | -1.073 (-0.435) |
| 11-12 | test | +0.674 | +0.455 (-0.219) | +1.038 (+0.364) | +1.058 (+0.384) |
| 11-13 | test | -0.620 | -0.855 (-0.235) | -0.794 (-0.174) | -0.460 (+0.160) |
| 11-14 | test | +0.183 | -1.091 (-1.274) | -0.239 (-0.422) | +0.077 (-0.106) |
| 11-15 | test | -0.273 | -0.560 (-0.288) | -0.202 (+0.071) | -0.030 (+0.243) |
| 11-16 | test | -0.247 | -1.251 (-1.004) | -0.645 (-0.397) | -0.426 (-0.179) |
| 11-17 | test | -0.217 | -1.376 (-1.159) | -1.031 (-0.815) | -0.947 (-0.730) |
| 11-18 | test | -0.164 | -0.948 (-0.784) | -0.504 (-0.340) | -0.068 (+0.097) |
| 11-19 | test | +0.324 | -0.685 (-1.009) | +0.133 (-0.191) | -0.130 (-0.454) |
| 11-20 | lockbox | -0.041 | -1.240 (-1.199) | +0.321 (+0.362) | -0.615 (-0.574) |


Per filled share (yardstick-free: ① + ② = s (m_60s − P) uses only the common 60 s fair), test days, pessimistic fills:

| variant | fills / window | ① / share | ② / share | ① + ② / share | ④ / share | ① + ② + ④ / share |
|---|---|---|---|---|---|---|
| base | 3.09 | +1.01 ¢ | −1.61 ¢ | −0.60 ¢ | +0.18 ¢ | −0.41 ¢ |
| mid | 5.61 | +0.21 ¢ | −2.44 ¢ | −2.24 ¢ | +0.20 ¢ | −2.04 ¢ |
| W2 1s | 4.19 | +0.35 ¢ | −1.40 ¢ | −1.06 ¢ | +0.20 ¢ | −0.86 ¢ |
| W2 0.25s | 4.24 | +0.36 ¢ | −1.16 ¢ | −0.79 ¢ | +0.20 ¢ | −0.59 ¢ |

(matched fills: base −0.60, mid −2.20, W2 1s −0.99, W2 0.25s −0.83 ¢ of ① + ② per share.)

## 5. Reading

1. **Neither W2 stream beats rung 3's own fair value.** Test days, pessimistic fills: base −0.11 ± 0.14 USD per window; W2 1s −0.30 ± 0.14
   (Δ −0.19 ± 0.15, 3 of 11 days), W2 0.25s −0.21 ± 0.15 (Δ −0.10 ± 0.14, 5 of 11). The matched model says the same. Both are
   within 1.4 σ of base, so "no better" is the finding, not "worse"; the mid alone is clearly worse (Δ −0.84 ± 0.15, 0 of 11, both models).
2. **The Stoikov adjustment is worth ≈ 0.84 USD per window although it is a worse forecast of the next mid than the mid itself.**
   Removing it (the mid variant) raises fills by 80 % and the 60 s loss per share from 1.61 ¢ to 2.44 ¢: the quotes centred on the mid
   sit on the side the imbalance says is about to be hit. The harness scores the forecast on every grid row; the quoter is paid on the
   rows where it is filled. A 0.4 ¢ shift away from the heavy side costs RMS on every row and saves money on the fills — the
   unconditional cent error and the fill-conditional markout are different objectives, and only the second is P&L.
   (Skill 3: adverse selection is measured conditional on the fill; a signal that is useless unconditionally can be worth a lot
   there. The common mistake is to rank fair-value candidates by RMS alone.)
3. **The W2 forecast recovers most of what the mid loses, but not all.** From mid to W2 1s: +0.65 USD per window (77 % of the
   0.84); to W2 0.25s: +0.74 (88 %). ② per share at 0.25 s, −1.16 ¢, is the best of the four (base −1.61), so the forecast does
   dodge part of the adverse selection; it gives it back in ① (+0.36 vs +1.01 ¢ per share: filled at prices the 60 s fair calls
   worse) and in 37 % more fills. The shorter horizon does better in the simulator, as in the judge, where W2's gain over zero is
   proportionally largest at 0.25 s.
4. **Lockbox 11-20**: W2 1s +0.32 vs base −0.04 (Δ +0.36 ± 0.45), ② per share +0.23 ¢ — the only positive ② in the run; W2 0.25s
   −0.57 ± 0.41. One day, inside its error; not evidence either way.
5. **③ moves around** (base +159, W2 0.25s −51, mid +134 USD on the test days): directional drift after 60 s and the leftover
   position, not counted (D-039), and it is not stable across variants, which is why it is not counted.

What the run does not show: whether the forecast adds value **on top of** rung 3's fair (base + ŷ), whether the Stoikov table's
value is its imbalance part or its spread part, and whether rung 3's jump guard (which fires on the fair stream) behaves the same on a
stream that ticks 5× more often (617 k vs 130 k ticks per day; the base has 1.6 M).

## 6. What it means for the next step

Decision (Yehor, 2026-11-24, D-064): **nothing changes in the plan because of this run.** The fair value is unfinished, one feature
family of several, so a quoting A/B at this stage is information, not a verdict. The metric the harness is judged on is the cent error
of the predicted change at the quote horizons, and on that metric the core linear model clearly beats rung 3's fair (39 % / 9 % at
0.25 / 1 s, §1). The feature batches proceed in their planned order; the simulator is rerun when the fair value is quotable.

Noted for that rerun, without priority:

- a fill-conditional yardstick beside the unconditional cent error (markout per share on the rows a quote centred on the candidate
  would have filled, or by spread × imbalance state), so the harness can see the value of the Stoikov table;
- the variant `base + ŷ` (forecast added to rung 3's fair, not replacing it), and the Stoikov table split into spread and imbalance parts;
- Gate B status unchanged (FAIL); rung 3 on its own fair stays the benchmark.

## Appendix: streams per day

**Streams (per day meta): ticks and the whole-second difference to base, ¢**

| day | variant | ticks | mean(p − p_base) | RMS | mean abs |
|---|---|---|---|---|---|
| 11-09 | mid | 129812 | +0.038 | 0.594 | 0.428 |
| 11-09 | W2 1s | 617360 | +0.038 | 0.611 | 0.427 |
| 11-09 | W2 0.25s | 617927 | +0.038 | 0.584 | 0.419 |
| 11-10 | mid | 130539 | +0.012 | 0.685 | 0.463 |
| 11-10 | W2 1s | 591119 | +0.011 | 0.695 | 0.459 |
| 11-10 | W2 0.25s | 591014 | +0.012 | 0.677 | 0.455 |
| 11-11 | mid | 151920 | +0.020 | 0.682 | 0.495 |
| 11-11 | W2 1s | 643589 | +0.021 | 0.715 | 0.495 |
| 11-11 | W2 0.25s | 643394 | +0.020 | 0.673 | 0.486 |
| 11-12 | mid | 154518 | +0.019 | 0.694 | 0.507 |
| 11-12 | W2 1s | 638780 | +0.016 | 0.725 | 0.509 |
| 11-12 | W2 0.25s | 638656 | +0.018 | 0.686 | 0.499 |
| 11-13 | mid | 162216 | +0.002 | 0.698 | 0.503 |
| 11-13 | W2 1s | 750665 | -0.001 | 0.707 | 0.493 |
| 11-13 | W2 0.25s | 750543 | +0.001 | 0.681 | 0.489 |
| 11-14 | mid | 172290 | +0.008 | 0.682 | 0.493 |
| 11-14 | W2 1s | 771164 | +0.003 | 0.710 | 0.491 |
| 11-14 | W2 0.25s | 771090 | +0.005 | 0.673 | 0.483 |
| 11-15 | mid | 158718 | +0.009 | 0.696 | 0.503 |
| 11-15 | W2 1s | 770241 | +0.008 | 0.719 | 0.498 |
| 11-15 | W2 0.25s | 770199 | +0.008 | 0.684 | 0.491 |
| 11-16 | mid | 156143 | +0.021 | 0.702 | 0.518 |
| 11-16 | W2 1s | 739708 | +0.020 | 0.715 | 0.508 |
| 11-16 | W2 0.25s | 739666 | +0.021 | 0.685 | 0.503 |
| 11-17 | mid | 143415 | +0.027 | 0.718 | 0.531 |
| 11-17 | W2 1s | 680233 | +0.024 | 0.753 | 0.526 |
| 11-17 | W2 0.25s | 680163 | +0.025 | 0.708 | 0.518 |
| 11-18 | mid | 176956 | +0.046 | 0.737 | 0.558 |
| 11-18 | W2 1s | 740354 | +0.041 | 0.784 | 0.551 |
| 11-18 | W2 0.25s | 740210 | +0.044 | 0.726 | 0.542 |
| 11-19 | mid | 180262 | +0.006 | 0.717 | 0.537 |
| 11-19 | W2 1s | 759549 | +0.001 | 0.740 | 0.531 |
| 11-19 | W2 0.25s | 759418 | +0.003 | 0.700 | 0.520 |
| 11-20 | mid | 218944 | +0.015 | 0.701 | 0.506 |
| 11-20 | W2 1s | 865929 | +0.012 | 0.700 | 0.489 |
| 11-20 | W2 0.25s | 865866 | +0.013 | 0.678 | 0.487 |

Peak RSS 3.7–4.5 GB per day, 120–330 s per day, 12 days in 41 min on the laptop (`reports/sim_fv/run.log`).
