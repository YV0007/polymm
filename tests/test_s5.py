"""S5 steps 2–4: the nowcast's pieces give known answers on synthetic data."""
import numpy as np
import polars as pl

from polymm.feeds import s5_nowcast as s5
from polymm.feeds.grid import NS, STEP_NS
from polymm.feeds.s2_settlement import tau_eff
from polymm.sim import nowcast as sn


def test_expected_twap_mixes_printed_and_expected_seconds():
    # a window ending at T = 1000 s averages seconds 938 … 997; the last received print is for second 950
    secs = np.arange(0, 1100)
    cl = np.full(len(secs), 100.0)
    cl[938:951] = 200.0  # the 13 printed seconds we have
    tb = np.array([960 * NS])
    win = np.array([100])
    e = s5.expected_twap(tb, win, np.array([950]), cl, secs, np.array([50.0]))
    assert np.isclose(e[0], (13 * 200.0 + 47 * 50.0) / 60)
    # before the averaged seconds have started printing, the expectation is the price now
    e0 = s5.expected_twap(np.array([800 * NS]), win, np.array([790]), cl, secs, np.array([50.0]))
    assert e0[0] == 50.0
    # a print for a second we did not receive (NaN) counts as future
    cl[945] = np.nan
    e2 = s5.expected_twap(tb, win, np.array([950]), cl, secs, np.array([50.0]))
    assert np.isclose(e2[0], (12 * 200.0 + 48 * 50.0) / 60)


def test_up_probability_limits():
    m = np.array([300.0, 300.0, 300.0, 1.0, 1.0])
    e = np.array([0.0, 10.0, -10.0, 1.0, -1.0])
    p = s5.up_probability(e, np.zeros(5), np.ones(5), m, 1.0)
    assert np.isclose(p[0], 0.5) and p[1] > 0.5 > p[2]
    assert p[3] == 1 - s5.P_CLIP and p[4] == s5.P_CLIP  # τ_eff = 0 in the last 3 s: decided
    # a larger λ (more uncertainty) pulls the probability toward one half
    p2 = s5.up_probability(e[:3], np.zeros(3), np.ones(3), m[:3], 2.0)
    assert abs(p2[1] - 0.5) < abs(p[1] - 0.5)


def test_fit_lambda_recovers_the_variance_scale():
    rng = np.random.default_rng(2)
    t0 = 1_000_000 * NS
    n_win = 200
    tb = t0 + np.arange(n_win * 9000) * STEP_NS
    win = (tb // NS) // 900 * 900
    sig2 = np.full(len(tb), 2.0)
    rows, e_twap = [], np.zeros(len(tb))
    for w in np.unique(win):
        end = int(w) + 900
        # the forecast at every bin is 0; the settlement error is N(0, (1.3 σ)² τ_eff(m)) drawn once per (window, m)
        rows.append({"start": int(w), "end": end, "ptb": 1.0, "final": 1.0})
    W = pl.DataFrame(rows)
    # Why per (window, m) noise on e_twap rather than on final: fit_lambda reads final − e_twap at the bin T − m
    for r in W.iter_rows(named=True):
        for m in s5.LAM_M:
            i = ((r["end"] - m) * NS - t0) // STEP_NS
            if 0 <= i < len(tb):
                e_twap[i] = -rng.normal(0, 1.3 * np.sqrt(2.0 * tau_eff(np.array([float(m)]))[0]))
    lam, n = s5.fit_lambda(tb, win, e_twap, sig2, W, set(W["start"].to_list()))
    assert n > 1000 and abs(lam - 1.3) < 0.06


def test_ols_blocks_recovers_slope_with_a_band():
    rng = np.random.default_rng(4)
    n = 40_000
    x = rng.normal(0, 1, n)
    y = 0.3 * x + rng.normal(0, 1, n)
    blocks = np.arange(n) // 500
    coef, lo, hi, r2 = s5.ols_blocks(np.column_stack([np.ones(n), x]), y, blocks, n_boot=200)
    assert abs(coef[1] - 0.3) < 0.02 and lo[1] < 0.3 < hi[1] and 0.05 < r2 < 0.12


def test_at_sec_uses_the_past_second():
    secs = np.arange(100, 110)
    x = secs.astype(float)
    tb = np.array([105 * NS + 3 * STEP_NS, 100 * NS])
    out = s5._at_sec(x, secs, tb, 2)
    assert out[0] == 103.0 and np.isnan(out[1])  # ⌊105.3⌋ − 2 = 103; 100 − 2 is before the series


def _streams():
    base = pl.DataFrame({"yes": ["A"] * 3, "t": [10 * NS, 11 * NS, 12 * NS], "p": [0.50, 0.52, 0.52], "v2": [0.0, 0.0, 0.0]})
    nc = pl.DataFrame({"yes": ["A"] * 3, "t": [10 * NS + 5 * STEP_NS, 11 * NS + 5 * STEP_NS, 12 * NS + 5 * STEP_NS], "p": [0.60, 0.60, 0.70], "v2": [0.0] * 3})
    return base, nc


def test_mix_stream_blends_at_every_instant():
    base, nc = _streams()
    u = sn.mix_stream(base, nc, 0.5).sort("t")
    assert u.height == 5  # 11.0, 11.5, 12.0, 12.5 plus 10.5 (10.0 has no nowcast yet)
    r = {int(t / NS * 10): p for t, p in zip(u["t"], u["p"])}
    assert np.isclose(r[105], 0.5 + 0.5 * (0.6 - 0.5)) and np.isclose(r[110], 0.52 + 0.5 * (0.6 - 0.52)) and np.isclose(r[125], 0.52 + 0.5 * (0.7 - 0.52))


def test_lead_stream_adds_the_models_last_second_move():
    base, nc = _streams()
    u = sn.lead_stream(base, nc, 0.4).sort("t")
    r = {int(t / NS * 10): p for t, p in zip(u["t"], u["p"])}
    assert np.isclose(r[115], 0.52 + 0.4 * (0.60 - 0.60))  # model flat over the last second → the base
    assert np.isclose(r[125], 0.52 + 0.4 * (0.70 - 0.60))  # model up 10 ¢ in the last second → base + 4 ¢


def test_nowcast_stream_keeps_only_changes():
    idx = pl.DataFrame({"family": ["btc_15m"], "oi": [0], "t_start_s": [900], "yes": ["A"]})
    nc = pl.DataFrame({"t": [900 * NS, 900 * NS + STEP_NS, 900 * NS + 2 * STEP_NS], "win": [900] * 3, "p_b": [0.5, 0.5, 0.6]})
    fs = pl.DataFrame({"family": ["btc_15m"], "asset_id": ["A"], "sec": [900], "v2": [0.01]})
    s = sn.nowcast_stream(nc, "p_b", idx, fs)
    assert s["p"].to_list() == [0.5, 0.6] and s["v2"].to_list() == [0.01, 0.01]
