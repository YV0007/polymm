# Fair value: five quick tests of the BTC-move feature on the perp (2026-11-26, evening)

Source: Binance perp (D-066), days 2026-11-14 → 2026-11-24, W2, frozen contract `f3ac9ff9dd79`, judged on the laptop
(`ops/fv_perp_tests.sh`, 5 min for the four runs). The baseline was rerun locally (`reports/fv/perp_base/`) so every
comparison is same code, same data, same machine. The local store has no Polymarket events for 11-24 and only part of
11-23, so there are **8 paired test days** here (the server run of D-066 had 9); the numbers differ from D-066's for that
reason only (per-day values agree to 1e-15 on the 7 complete days). Nothing here is promoted; the table holds the
prediction written before each run and the number after it. Comparison script: `research/fv/perp_tests_compare.py`;
measurement script for 2, 4, 5: `research/fv/state_tests_perp.py` → `research/fv/state_tests_perp_sums.csv`.

| # | run | columns | prediction (before) | result (after) | verdict |
|---|---|---|---|---|---|
| 1 | scale test | core + `r0` (fresh BTC return, bp, unscaled) | weight on r0 within ±0.05 of 0 at 0.25 s; RMS change under 0.3 % | β(r0) = −0.005 ± 0.001 at 0.25 s, −0.002 ± 0.002 at 1 s (about one tenth of m0's contribution per bp, opposite sign); RMS −0.04 % all, +0.3 % last block (0 of 8) | **confirmed**: in the body the slope carries the state the data knows |
| 2 | TWAP weight | `w0..w4,u0,u1,b0` | body RMS within 0.5 %; last-block RMS −5 to −10 %; last-minute β flat at 0.20–0.24 | body identical (β 0.451 = 0.451, RMS −0.0005 %); **last-minute β by 15 s bucket: m0 0.27 / 0.20 / 0.16 / 0.08 / −0.05 → w0 0.27 / 0.23 / 0.26 / 0.25 / 0.03** (60 → 0 s); last-block RMS +0.7 % at 0.25 s, 5 of 8 days better, t 0.4 (no change); bucket R² unchanged 1–5 % | **half confirmed**: the weight makes the scale right down to 15 s before the end; it adds no explanatory power because the last minute's moves are mostly not BTC's (R² 1–5 %) |
| 3 | direction split | `m0t` (toward 0.5) + `m0a` (away) | toward passes through 10–20 % more at 0.25 s; RMS under 0.5 % | toward 0.464 vs away 0.438 at 0.25 s (+6 %), 0.911 vs 0.854 at 1 s (+7 %); RMS −0.01 % at 1 s (7 of 8, t −2.0); **at 60 s the curves split: away 1.86 ± 0.07, toward 0.49 ± 0.08** | **smaller than predicted** at the quote horizons; the 60 s split is a new fact, read below |
| 4 | cents vs log-odds | β by moneyness in both units | in cents the 1 s decline shrinks to within 15 % of flat | within a moneyness bucket the two units give the same β (the conversion is a scalar inside a narrow bucket; the test could not distinguish them); **β falls with moneyness in both units: 0.32 → 0.29 → 0.27 → 0.235 → 0.11 at 0.25 s, 0.77 → 0.65 → 0.59 → 0.49 → 0.24 at 1 s** across |p − 0.5| = 0–0.1 / 0.2–0.3 / 0.3–0.4 / 0.4–0.45 / 0.45–0.5 | **rejected as a units artefact**; the decline is a real state dependence of the pass-through |
| 5 | minute 13–14 split | Σ(Δx²) by moneyness | decided contracts carry over half of Σ(Δx²) in minute 13–14; at-the-money R² stays 10–15 % | **|p − 0.5| ≥ 0.45 holds 58 % of Σ(Δx²) in minute 13–14 with 43 % of rows (57 % with 13 % of rows in the body); its R² is 0.6–1.9 %; at-the-money R² 14.8 % in minute 13–14, 9 % in the last minute** | **confirmed**: the R² collapse through the window is composition, not conversion |

## Reading

1. **The conversion is right in time and wrong in moneyness.** Pooled β(m0, 0.25 s) by 60 s bucket of τ sits at 0.23–0.28
   from the first minute to the last two (run 2's table); by moneyness it falls by a quarter inside the fit band and by two
   thirds at the edge (run 4). The digital slope φ(d)/(σ√τ · p(1−p)) says how much the *fair value* moves; the book moves
   less when the contract is far from 0.5. Where sd of the 0.25 s cent move is 0.29 ¢ (bucket 0.40–0.45) 70 % of the
   variance is single-tick moves: the expected move sits below the tick, so the book reacts to some moves and not to
   others, and the average pass-through is lower. A pass-through factor c(|p − 0.5|) on the bands, read off the binned
   curve like b0 was, is the fix to test (plan H3 becomes this; prediction to be written before the run).
2. **The TWAP weight is the right slope for the last minute** (β flat at 0.23–0.27 from 60 s to 15 s, where the unweighted
   slope falls to zero), so it goes in as a correction of the feature. It does not lower the cent error there, because
   the last minute's book moves are 95 % not BTC's. For quoting this changes nothing (reduce-only there); for the
   exit price it gives a feature with the right scale.
3. **R² falls 14 % → 4 % through the window while β stays flat**: it is the growing share of decided contracts, whose
   one-tick bounces are large in log-odds and carry no BTC information. The fit band [0.05, 0.95] already keeps them out
   of the fit; the cent error already weights them little. No change needed; the state plots should be read per
   moneyness bucket, not pooled.
4. **The 60 s direction split is probably time decay, not a response asymmetry.** For a fixed BTC level the digital's
   log-odds drifts away from 0 as τ falls (θ of the option); a column that is positive when the move points away from
   0.5 absorbs that drift at long horizons. The quote horizons (0.25–1 s) show only a 6–7 % asymmetry. A θ feature
   (the model's own expected drift per second, x_model(τ − 1) − x_model(τ)) is the clean test; it also speaks to the
   D-039 inventory drift (③ positive after 60 s). Candidate for the plan, not built.
5. **Run 4 was mis-designed** (units cancel inside a bucket); the question it meant to ask is answered by the moneyness
   curve itself. Recorded so it is not repeated.

## Data note
The perp quotes 11-14 → 11-24 (10 GB) are on the laptop under `data_vps/feeds/tables/binance_perp_bbo/` for the rest of
the week's runs; evict on Sunday after the refresh (`polymm-feeds evict --root data_vps --prefix feeds/tables/binance_perp_bbo`).
Polymarket events for 11-24 and the rest of 11-23 are being fetched so the local store matches the server's 9 test days.
