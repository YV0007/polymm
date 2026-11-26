# Predictions written before computing (2026-11-26 14:10 UTC, before any grid row was read)

Arithmetic from D-050: perp in USDT = Chainlink USD + (−β) + premium, with −β = +6 … +11 bp (USDT at 0.9989 … 0.9994 USD)
and the perp premium −4.8 … −5.1 bp, so b = ln(perp) − ln(Chainlink) should be **+1 … +6 bp, positive**, and D-066's
"perp ≈ 5 bp below the strike's level" should turn out to be the perp − spot gap, not the perp − Chainlink gap.

| # | Quantity | Prediction |
|---|---|---|
| P1 | sign and size of the pooled basis b | +1 … +6 bp, day medians moving with USDT/USD (β) one for one |
| P2 | sd of b at 100 ms, receive clock | 1.5 … 2.5 bp (mostly Chainlink's 0.6 s lag + 1.5 s smoothing × BTC moves, not level noise) |
| P3 | sd of b after 60 s smoothing | 0.5 … 1.0 bp |
| P4 | within-window drift sd(b_t − b_start) at minute 14 | under 1 bp (D-050: median 0.15 bp, max 2 bp for β; premium slower) |
| P5 | half-life of b (1 s series, after removing the timing part) | hours (level), ACF at 15 min above 0.8 |
| P6 | USDT/USD part of b | −β ≈ +6 … +10 bp; perp premium after currency ≈ −5 bp; no visible 8-hour funding cycle |
| P7 | Chainlink at the start second = priceToBeat | 0 bp on every window (D-049) |
| P8 | ln(perp_start) − ln K | = b_start exactly, mean +1 … +6 bp, i.e. the harness starts every window a few bp off the money |
| P9 | level error / σ√τ_eff, median | ≥ 1 sd for τ < 60 s (σ√τ_eff ≈ 3.6 bp at 60 s, ≈ 1 bp at 20 s), < 0.2 sd for τ > 600 s |
| P10 | share of rows where (a) and (c) disagree on the side of the strike | 5–10 % overall, 20–40 % in the last minute |
| P11 | median relative error of s_t, (a) vs (c) | a few % in the body, > 30 % in the last minute (φ(d) falls fast when d is 1 sd off) |
| P12 | RMS cents, p_model vs mid in minutes 10–14 | falls with (b) and (c) vs (a); the fall is largest in the last 2 min; in the body the three are within 0.2 ¢ of each other |
| P13 | pass-through β at 0.25 s and 1 s in minutes 13–14 and the last minute | flatter (closer to the body value) with (c); little change in the body |
| P14 | the increments | b's 1 s moves are 1–2 % of BTC's (D-050); nothing to correct in the increments |
