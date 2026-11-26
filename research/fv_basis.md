# The basis between the harness's BTC level and the strike's reference

Measurement, 2026-11-26. No harness code; the sensitivity conversion is redesigned afterwards with these results (Yehor's call).
Data: `grid_100ms` (D-044) 2026-11-14 → 11-24, 11 days, 1 001 windows with a strike; strikes from `reports/fair/reference/markets_ref.parquet`.
Scripts: `research/fv/basis_measure.py` (per-day cells and a 1 s series), `basis_report.py` (tables, figures); all tables in `research/fv/basis_tables.md`;
predictions written before any row was read in `research/fv/basis_predictions.md`.

## 0 · The question

The harness converts BTC log-increments into contract log-odds with the digital slope

$$s_t = \frac{\varphi(d_t)}{\sigma\sqrt{\tau_{\mathrm{eff}}}\;p_t(1-p_t)}, \qquad d_t = \frac{\ln B_t - \ln K}{\sigma\sqrt{\tau_{\mathrm{eff}}}}, \qquad p_t = \Phi(d_t)$$

Since D-066, $\ln B_t$ is the Binance USDT-M perp mid, raw. $K$ (`priceToBeat`) is a Chainlink BTC/USD number. If the perp sits $b$ bp away from Chainlink's level, $d_t$ is off by $b / (\sigma\sqrt{\tau_{\mathrm{eff}}})$ standard deviations of the settlement, and that error grows without bound as $\tau \to 0$. D-066 wrote "the perp sits ≈ 5 bp below the strike's level"; D-050's arithmetic (USDT venues read 6–11 bp above USD, the perps 5 bp below spot) says the opposite sign. Measured here.

Definitions, all in bp of log price:

$$b_t = 10^4\big[\ln \mathrm{perp}_t - \ln \mathrm{CL}_t\big], \qquad \beta_t = 10^4 \ln(\mathrm{USDT/USD}), \qquad \text{premium}_t = 10^4\big[\ln \mathrm{perp}_t - \ln \mathrm{Coinbase}_t\big] + \beta_t$$

so $b = (-\beta) + \text{premium} + (\text{Coinbase} - \mathrm{CL})$: the currency, the instrument premium, and the two USD references' gap.

**Clocks.** Chainlink's value for second $S$ reaches us ~1.1 s after $S$ (p50; p99 ~2.5 s) and reflects the venue composite ~0.57 s before $S$ (D-049). Two series are kept: $b_{\mathrm{raw}}(t)$ on the receive grid, the perp at $t$ against the Chainlink value *known* at $t$ (what the harness sees; Chainlink is ~1.5 s older than the perp there), and $b_{\mathrm{al}}(S)$ venue-aligned at 1 s: Chainlink's value for second $S$ against the perp received at $S - 0.4$ s (venue time $S - 0.53$ s). The alignment changes the sd (timing noise), never the medians; the slow states are trailing medians of $b_{\mathrm{al}}$, lagged 2 s so they are known at $t$.

## 1 · Predictions vs outcome

| # | Predicted | Measured | |
|---|---|---|---|
| P1 | $b$ = +1 … +6 bp, positive, moving with USDT/USD | **+6.7 bp median pooled** (mean 7.2, p5 1.0, p95 15.9); day medians +1.1 → +12.9; slope of $b$ on $-\beta$ 0.85–1.12 (R² 0.5–0.95) on 10 of 11 days | sign right, range wider: the currency went to −19 bp on 11-21 |
| P2 | sd at 100 ms, receive clock, 1.5–2.5 bp | 1.5–3.6 bp; 9.1 bp on 11-24 (a 44 s Chainlink delivery delay in hour 17) | ✓, plus a pipe lesson |
| P3 | sd after 60 s smoothing 0.5–1 bp | 0.7–1.3 on calm days, 2.4–3.2 on 11-21/22/23 (the level drifted 10 bp inside those days) | half: the residual sd is the level's own drift |
| P4 | within-window drift sd under 1 bp | 15-min state at minute 14: p50 0.25, p90 0.74, RMS 0.47 bp; 60 s state 0.37 / 1.02 / 1.07; raw 0.51 / 1.35 / 1.7 | ✓ |
| P5 | half-life hours; ACF(15 min) > 0.8 | AR(1) half-life of the 1-min means 7–112 min, median 19 min; ACF of the 1-min means at 15 min 0.83 (0.37–0.99); 1 s series 0.90 at 1 s, 0.70 at 60 s, 0.57 at 15 min | half: persistent over a window, not over hours |
| P6 | $-\beta$ +6 … +10, premium ≈ −5, no 8-h cycle | $-\beta$ +6.0 … +18.8 (day medians); perp premium −3.8 … −5.2; spot premium −0.3 … +0.6; Coinbase − CL −0.7 … +0.1; premium by hour mod 8: −4.1 … −4.6, no cycle | ✓ |
| P7 | Chainlink at the start second = $K$, 0 bp | **the TWAP60 value at the start second = $K$ to 0.000 bp (730 windows)**; the Chainlink *print* at that second differs from $K$ by 2.1 bp median, p90 5.8, max 54 | ✓ for the stream D-049 named; $K$ is the mean of the minute before the start, not the price at the start |
| P8 | perp at the start − $K$ = $b$ exactly, mean +1 … +6 | identity exact (0.000); perp − $K$ at the start: median 7.1 bp; after the 15-min state 2.5 bp (= the TWAP-to-print gap) | ✓ |
| P9 | level error ≥ 1 sd under 60 s, < 0.2 sd over 600 s | median 1.9 sd at 60–75 s, 4.7 at 30–45 s, 11 at 15–30 s; **0.33–0.55 sd in minutes 0–10** (p90 0.6–1.0) | ✓ near expiry; the body is worse than predicted ($b$ is 7 bp, $\sigma\sqrt{\tau_{\mathrm{eff}}}$ 19 bp at 10 min, not 30) |
| P10 | raw and Chainlink level on different sides of $K$: 5–10 %, 20–40 % in the last minute | 13–15 % flat from minute 2 to the end; 20–30 % in the first two minutes | ✗: the flip happens when the distance to $K$ is smaller than the basis, a bp scale that does not depend on τ |
| P11 | relative error of $s$: a few % body, > 30 % last minute | 2–5 % at τ > 600 s, 11 % at 5 min, 27 % at 2–3 min, 60 % at 90–105 s, ≈ 100 % under 75 s (one of the two slopes is ~0) | ✓ |
| P12 | RMS ¢ to the mid falls in minutes 10–14 with (b) or (c) | **body 15.0 → 3.5 ¢**, minutes 10–14 (τ 60–300 s) 25–39 → 3.5–6.2 ¢; (b) beats (c) on 11 of 11 days in both | ✓, and far larger than "falls" |
| P13 | pass-through β flatter in minutes 13–14 and the last minute with (c) | β at 0.25 s in 30–75 s: 0.165 / 0.200 / 0.267 → 0.172 / 0.237 / 0.285; R² there 0.034 / 0.055 / 0.081 → 0.094 / 0.089 / 0.104; the body unchanged | half: R² doubles to triples in the last minute, β only a little; the decline with τ stays |
| P14 | the increments need nothing (1–2 % of BTC) | 60 s-median state: 2.9 % of BTC's move at 1 s, 4.7 % at 60 s, 2.4 % at 15 min; β 1.5–7 %; **the raw $b$ at 1 s moves 64 % as much as BTC** (Chainlink's smoothing and lag, not level) | ✓ for the slow state; the raw figure is the reason the correction must be slow |

## 2 · The basis itself

![path](fv/basis_path.png)

The level is the currency. $b$ rides $-\beta$ (slope ≈ 1, R² 0.5–0.95 in 1-min means within a day) with a steady −4.5 bp perp premium under it and a spot premium of zero. Coinbase and Chainlink agree to within −0.7 … +0.1 bp, drifting slowly negative over the 11 days. The premium has no funding cycle (−4.1 … −4.6 bp by hour modulo 8, −3.9 … −4.9 by hour of day), as D-051 already noted; D-066's "5 bp below" is the perp − spot gap, and the sign against the strike is the opposite: **the perp reads 1–13 bp above Chainlink, 7 bp on a typical day**.

| Per day (bp) | 11-14 | 11-15 | 11-16 | 11-17 | 11-18 | 11-19 | 11-20 | 11-21 | 11-22 | 11-23 | 11-24 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| $b$ median | 4.7 | 1.1 | 4.7 | 5.8 | 7.1 | 6.6 | 6.2 | 12.9 | 12.3 | 9.5 | 8.1 |
| $b$ p5 … p95 | 2.1 … 6.2 | −0.4 … 2.7 | 0.7 … 7.1 | 4.2 … 8.0 | 5.9 … 10.2 | 5.4 … 8.0 | 4.5 … 7.6 | 9.1 … 16.9 | 8.9 … 18.4 | 7.0 … 12.5 | 6.3 … 9.9 |
| $-\beta$ (currency) | 9.6 | 6.0 | 10.0 | 10.3 | 11.4 | 11.3 | 11.1 | 18.8 | 16.8 | 14.4 | 12.3 |
| perp premium | −4.8 | −4.7 | −4.9 | −4.2 | −3.9 | −4.4 | −4.5 | −5.2 | −3.8 | −4.2 | −3.9 |
| sd, 100 ms receive | 2.3 | 2.0 | 2.2 | 1.7 | 1.7 | 1.5 | 1.7 | 3.3 | 3.5 | 3.6 | 9.1 |
| sd, 15-min state | 1.2 | 0.8 | 1.7 | 1.0 | 1.1 | 0.6 | 0.8 | 2.3 | 3.2 | 1.8 | 0.9 |

![window](fv/basis_window.png)

Two components. The 1 s autocorrelation drops from 0.90 at 1 s to 0.70 at 60 s and then falls slowly (0.57 at 15 min, 0.42 at 1 h): a fast timing component (Chainlink's ~1.5 s smoothing and 0.57 s lag against a leading perp, roughly 30 % of the 1 s variance) sits on a slow level whose AR(1) half-life in 1-min means is 7–112 min (median 19). Only the slow part shifts $d$ relative to a strike fixed at the start, and that part moves little inside a window: the 15-min median drifts a median 0.25 bp (p90 0.74) from the start to minute 14, the 60 s median 0.37 (p90 1.0), the currency alone 0.2 (p90 0.7). Against $\sigma\sqrt{\tau_{\mathrm{eff}}}$ = 3.9 bp at 60 s, a frozen-at-start state would be 0.06–0.2 sd stale in the last minute; an updating one is better still and costs nothing.

**The increments.** The slow state's changes are 2.4–4.7 % of BTC's at 1 s … 15 min, β's 1.5–7 %: nothing in the increments needs a correction, as D-050 found. The raw $b$'s 1 s changes are 64 % of BTC's (0.67 vs 1.05 bp): that is not the level moving, it is Chainlink lagging the perp, and it is why a *live* basis must never be subtracted at the increment level. Subtracting it replaces the perp's increments by Chainlink's lagged, smoothed ones, which is the Chainlink-anchored level (c) below.

**Pipe.** On 11-24 between 17:00 and 18:00 UTC Chainlink values arrived up to 44 s late. On the receive clock the basis then equals "BTC's move since the last delivery" (sd 9 bp that day); indexed by Chainlink's own price second it is unaffected (sd 1.2). A basis state must be built on `ts_price`, with a staleness guard, not on arrival time.

## 3 · The strike

`priceToBeat` equals our recorded TWAP60 value at the start second to 0.000 bp on all 730 windows where both are present (D-049 confirmed on 11 weekdays). The TWAP60 labelled $W$ averages Chainlink over $[W-62, W-3]$, so $K$ is **the mean of the minute before the start**, and the Chainlink print at the start second differs from it by the last minute's drift: median 2.1 bp, p90 5.8, max 54. Consequences:

- At the start, $\ln \mathrm{perp}_W - \ln K = b_W + (\ln \mathrm{CL}_W - \ln K)$ exactly (identity check 0.000 bp). The first term is the basis (median 7.1 bp measured as perp − $K$; 2.5 bp after the 15-min state), the second is real information: BTC has already moved away from the strike's minute, and the contract starts off the money by that much. The harness must keep it; only the first term is an error.
- Through the window the two comparisons differ by $b_t$ at every $t$, by construction; the error of the raw level is $b_t$, not $b_W$, so the correction should track $t$, with the within-window drift above as its cost.

## 4 · What the basis does to the slope

![slope](fv/basis_slope.png)

By time to expiry, pooled over the 11 days (τ_eff from D-049, σ the harness's trailing 900 s σ of 1 s returns):

| τ (s) | $\sigma\sqrt{\tau_{\mathrm{eff}}}$ bp | level error, sd (p50 / p90) | opposite side of $K$ | rel. error of $s$ (p50) |
|---|---|---|---|---|
| 840–900 | 22.6 | 0.33 / 0.59 | 30 % | 2 % |
| 600–660 | 19.4 | 0.38 / 0.69 | 21 % | 5 % |
| 300–360 | 13.5 | 0.55 / 0.98 | 14 % | 11 % |
| 120–180 | 8.1 | 0.90 / 1.63 | 14 % | 27 % |
| 60–75 | 3.9 | 1.9 / 3.4 | 14 % | 95 % |
| 30–45 | 1.6 | 4.7 / 9.0 | 14 % | 100 % |
| 15–30 | 0.7 | 11 / 24 | 15 % | ≈ 40× |

Inside the last two minutes the raw level is more than a settlement standard deviation off the money and the slope is wrong by its own size: $\varphi(d)$ evaluated one or more sd away from where the contract really is. In the body the slope error is 2–11 %, small against the fit's own uncertainty, which is why the harness's body results (D-060 … D-066) stand; the last-two-minute rows, where D-066 found the R² collapse, are where the basis bites.

![cents](fv/basis_cents.png)

The yardstick is the book's mid. RMS of $p_{\text{model}} - \text{mid}$ in cents for six levels: (a) the raw perp, (b) perp minus the trailing 15-min median of $b$, (c) the Chainlink level known at $t$ (perp minus the live basis), (c2) 60 s median, (c3) 1 h median, (d) the S3 split (live 60 s-median β, 15-min median premium):

| τ (s) | (a) raw | (b) 15 min | (c) Chainlink live | (c2) 60 s | (c3) 1 h | (d) S3 split |
|---|---|---|---|---|---|---|
| 840–900 | 15.3 | 3.0 | 3.4 | 3.0 | 3.1 | 3.0 |
| 600–660 | 15.4 | 3.8 | 4.1 | 3.7 | 3.9 | 3.8 |
| 300–360 | 17.5 | 3.3 | 3.8 | 3.3 | 3.5 | 3.3 |
| 180–240 | 21.0 | 3.6 | 4.4 | 3.5 | 3.7 | 3.6 |
| 120–180 | 24.7 | 3.8 | 5.0 | 3.7 | 4.0 | 3.8 |
| 90–105 | 30.7 | 5.3 | 6.4 | 5.2 | 5.8 | 5.3 |
| 60–75 | 39.5 | 6.2 | 8.3 | 5.9 | 6.9 | 6.2 |
| 45–60 | 46.9 | 7.0 | 9.3 | 7.0 | 8.4 | 6.9 |
| 30–45 | 56.6 | 16.3 | 13.4 | 15.1 | 16.6 | 16.0 |
| 15–30 | 62.5 | 37.4 | 33.4 | 38.0 | 36.9 | 37.1 |

Reading it:

- **The raw level is 15 ¢ off the mid in the body and 25–40 ¢ in minutes 10–14.** A 7 bp level error at $\sigma\sqrt{\tau_{\mathrm{eff}}}$ = 19 bp is 0.37 sd, which at the money is $\varphi(0)\cdot 0.37 \approx 0.15$ in probability. By moneyness the raw error is 19 ¢ at $|\text{mid}-0.5| < 0.1$ in the body and 30 ¢ at 2–5 min to go, falling to 3.6 ¢ at the extremes. Every harness run so far has had its $p_{\text{model}}$ there; only $s$ entered the fits.
- **A slow state fixes it: 3–4 ¢ in the body, 5–6 ¢ in minutes 13–14, on every day.** (b) beats (a) and (c) on 11 of 11 days in minutes 10–14 and in the body (per-day table in `basis_tables.md`). (c2) ties (b) pooled (within 0.1 ¢ at every τ above 45 s, ahead by 0.1–0.3 ¢ at 60–105 s), (c3) is 0.1–1.4 ¢ worse (too slow for the 10 bp intraday drifts of 11-21/22), (d) equals (b) to 0.05 ¢ because β moves 0.2 bp per window.
- **The live Chainlink level (c) loses 0.3–2 ¢ to the slow states everywhere above 45 s**: it drops the perp's lead, carries Chainlink's smoothing as noise, and depends on our Chainlink pipe (on 11-24 it is 6.3 ¢ vs 3.1 in minutes 10–14). Under 45 s it is 2–4 ¢ better than the states, with the caveat below.
- **Under 30 s the yardstick breaks.** $\tau_{\mathrm{eff}}$ is below 1 s, $p_{\text{model}}$ saturates at 0 or 1, the book is thin (1.5 k valid mid rows in the last 15 s against 285 k per 60 s bucket in the body) and often a wide 2–98 quote whose mid says nothing; the 35–60 ¢ there measures the book, not the level. In the last minute the settlement is literally Chainlink's TWAP, so being on Chainlink's level matters more than being 0.57 s earlier; that is the one place (c) is the better anchor, and a design for the last 60 s is a separate question (D-049's TWAP weighting, not this note).

**Pass-through.** In the body β is identical across levels (0.23–0.28 at 0.25 s, 0.45–0.70 at 1 s). In the last two minutes the corrected slopes raise R² two- to threefold in the 15–60 s buckets (0.25 s: 0.013 → 0.051, 0.034 → 0.094, 0.055 → 0.089; 1 s: 0.002 → 0.013, 0.016 → 0.036, 0.033 → 0.046) and β by 0.01–0.04, but β still falls from 0.27 at 60–75 s to 0.09 at 15–30 s. The basis explains part of the R² loss in minute 14 (the slope was pointing at the wrong moneyness), not the decline of β, which is the tick floor and decided contracts of `research/fv_perp_tests.md`.

## 5 · Recommendation

1. **Where it belongs: a slow basis state subtracted from the level before $d$**, $\ln B^{\mathrm{corr}}_t = \ln \mathrm{perp}_t - \hat b_t / 10^4$, with $d_t = (\ln B^{\mathrm{corr}}_t - \ln K)/(\sigma\sqrt{\tau_{\mathrm{eff}}})$ and the increments $\Delta \ln \mathrm{perp}$ untouched. Not the Chainlink-anchored level itself: it loses 0.3–2 ¢ above 45 s, removes the perp's lead that D-048 and D-066 bought, and hangs on our Chainlink delivery. Not the S3 currency + premium split in the sensitivity: it equals the single state to 0.05 ¢ because β moves 0.2 bp per window; keep S3's live β only as the engine's de-peg alarm (D-050, |β| > 30 bp).
2. **Update rule and window.** Per second, $\hat b_t$ = trailing median over 900 s of $b_{\mathrm{al}}(S) = 10^4[\ln \mathrm{perp}(S - 0.5\,\text{s}) - \ln \mathrm{CL}(S)]$, indexed by Chainlink's price second, used from $S + 2$ s (delivery), at least 450 values, else hold the last state; bound $|\hat b| < 30$ bp, flag otherwise. It keeps updating through the window (drift p50 0.25 bp, p90 0.74 at minute 14: 0.06–0.2 sd at 60 s). 60 s ties it pooled and is 0.1–0.3 ¢ ahead at 60–105 s, but carries 0.42 bp of Chainlink timing noise per minute and a p90 drift of 1.0 bp; 15 min is the robust choice, 5 min a reasonable middle if the intraday drift days (11-21/22, 10 bp in hours) turn out common. The choice between 60 s and 15 min is worth 0.1 ¢; the choice between any state and none is worth 12 ¢ in the body and 30 ¢ in minutes 10–14.
3. **The composite.** Its level is Binance's by construction, so it inherits $b$ one for one and needs the same correction; compute $\hat b$ on the composite itself (composite − Chainlink, same window) rather than carrying Binance's, so the state also absorbs whatever small level the weighting introduces. The increments of the composite need nothing, as the perp's do not.
4. **The strike is the previous minute's TWAP**, so $\ln B^{\mathrm{corr}}_W - \ln K$ at the start is the real distance from the strike's minute (median 2.5 bp), not zero; the harness keeps it.
5. **What changes in the record.** The harness's $s$ in the body was 2–11 % off and its fits stand; its $p_{\text{model}}$ was 15 ¢ off at the money everywhere and the last-two-minute slopes were wrong by their own size. D-066's "perp ≈ 5 bp below the strike's level" is the perp − spot gap; against Chainlink the perp is +1 … +13 bp, +7 typical. A D-entry is Yehor's to write.

**What a desk takes from it (skill 5, settlement currency and basis).** A level error that is invisible in the increments is the classic way a fair-value model is wrong while its regressions look fine: the slope enters the fit, the level only enters $p_{\text{model}}$ and $d$, so a 7 bp offset cost 2 % of slope in the body and 100 % at the end, and nobody saw 15 ¢ of theo error because the theo was never compared with the mid. The practitioner's habits here: measure every level against the instrument's own settlement reference, not a proxy (Chainlink, not spot); split it into drivers with different speeds (currency, instrument premium) before deciding what to carry live; decide live versus slow by the ratio of the correction's moves to the price's moves at the horizons traded (2–5 % here, so slow); and build any oracle-based state on the oracle's own timestamp with a staleness guard, because a late delivery turns a level into a fake move. The common mistake is the one D-066 made in words: reading the perp − spot gap as the perp − strike gap, and the one (c) makes in code: anchoring a fast price to a slow oracle at every tick.

## 6 · Limits

- 11 days, two of them partial (11-20 15 h, 11-23 14 h with the book outage); one regime of USDT (0.9979–0.9994 USD). A de-peg would move $b$ by tens of bp in minutes, faster than a 15-min median; the |β| alarm covers that, the state does not.
- σ is the harness's trailing 900 s realized σ (placeholder, D-054); a wrong σ scales every level's RMS in the same direction, so the comparison between levels is robust to it, the absolute 3–4 ¢ floor is not.
- The venue alignment is a fixed 0.4 s receive shift, not a fitted lag; the 1 s raw sd and the "64 %" are upper bounds on the timing part.
- Moneyness buckets use the mid itself, so a bucket's RMS mixes the level error with the book's own noise near 50 ¢; the raw-vs-corrected ordering is unaffected.
- Rows in the last 30 s are judged by a saturated model against a thin book; nothing about the last 30 s is decided here.
- The pass-through check uses the 0–0.2 s band only (m0), one estimator (Σmy/Σm²), no fold structure; it is a check of direction, not a judged run.
- Not built: the correction in `src/`, the composite's own basis, a D-entry, a lesson card (the level-vs-increment distinction and the median-state design would make one).
