"""S2 last-minute test: fair value, trade signs and the clustered OLS on cases with a known answer."""
import numpy as np
import polars as pl

from polymm.feeds import s2_lastminute as L

NS = 1_000_000_000


def _settle(price: float, n: int = 4000) -> L.Settle:
    secs = np.arange(1_000_000, 1_000_000 + n)
    O = {"chainlink": {"value": np.full(n, price), "ts_recv": (secs + 1.2) * NS}}
    S = L.Settle.__new__(L.Settle)
    S.t0 = int(secs[0])
    S.cl = O["chainlink"]["value"]
    S.lcl = 1e4 * np.log(S.cl)
    S.cs = np.r_[0.0, np.cumsum(S.cl)]
    S.s2 = np.full(n, 0.5)
    S.recv = O["chainlink"]["ts_recv"]
    return S


def test_fair_value_at_and_off_the_strike():
    S = _settle(100.0)
    T = np.array([1_003_000])
    for m in (1, 30, 63, 120):
        k = T - m
        p, _, x = S.prob(T, k, S.lcl[k - S.t0], S.s2[k - S.t0], np.array([m]), np.array([100.0]))
        assert abs(p[0] - 0.5) < 1e-9 and abs(x[0]) < 1e-9  # F = K exactly: a coin flip
    # 1 bp above the strike: almost sure with 1 s of averaging left, much less sure 2 minutes out
    p_late, _, _ = S.prob(T, T - 5, np.array([1e4 * np.log(100.0)]), np.array([0.5]), np.array([5]), np.array([100.0 / np.exp(1e-4)]))
    p_early, _, _ = S.prob(T, T - 120, np.array([1e4 * np.log(100.0)]), np.array([0.5]), np.array([120]), np.array([100.0 / np.exp(1e-4)]))
    assert p_late[0] > 0.99 and 0.5 < p_early[0] < 0.6


def test_known_part_of_the_average_moves_the_forecast():
    # Chainlink sat at 101 for the first half of the averaging window, then dropped to 100: with 30 s of the
    # window known the forecast is the mean of the known 101s and 100 for the rest, not the spot 100
    S = _settle(100.0)
    T = 1_003_000
    lo = T - 62 - S.t0
    S.cl[lo: lo + 30] = 101.0
    S.cs = np.r_[0.0, np.cumsum(S.cl)]
    F, n_known, _ = S.fair(np.array([T]), np.array([T - 62 + 29]), np.array([1e4 * np.log(100.0)]), np.array([33]))
    assert n_known[0] == 30
    assert abs(F[0] - 100.5) < 1e-9


def test_trade_signs_and_fee():
    # p = 0.9 > ask 0.50 + fee: buy Up at 0.50; the window resolves Up (y = 1)
    win, T = 1_000_000, 1_000_900
    t = (T - 30) * NS
    R = pl.DataFrame({"win": [win], "T": [T], "t_ns": [t], "m": [30.0], "y": [1], "p_cl": [0.9], "p_comp": [0.9], "z": [1.0],
                      "cl_age_s": [1.0], "bid": [0.49], "ask": [0.50], "mid": [0.495], "age_s": [0.1]})
    bk = pl.DataFrame({"win": [win, win], "ts_recv": [t - NS, t + 3 * NS], "ts_venue": [t - NS, t + 3 * NS], "bid": [0.49, 0.60], "ask": [0.50, 0.62],
                       "mid": [0.495, 0.61]})
    tr = L.trades(R, bk, "p_cl", 0.0, 25, "first")
    assert tr.height == 1 and tr["side"][0] == 1 and tr["filled"][0]
    f = 0.07 * 0.5 * 0.5
    assert abs(tr["pnl_outcome"][0] - (1 - 0.50 - f)) < 1e-12
    assert abs(tr["pnl_mid5s"][0] - (0.61 - 0.50 - f)) < 1e-12
    # the mirror: p = 0.1 < bid − fee → sell Up at the bid; the outcome is Up, so it loses
    tr2 = L.trades(R.with_columns(pl.lit(0.1).alias("p_cl")), bk, "p_cl", 0.0, 25, "first")
    assert tr2["side"][0] == -1 and abs(tr2["pnl_outcome"][0] - (0.49 - 1 - 0.07 * 0.49 * 0.51)) < 1e-12


def test_order_does_not_fill_when_the_ask_moved_up():
    win, T = 1_000_000, 1_000_900
    t = (T - 30) * NS
    R = pl.DataFrame({"win": [win], "T": [T], "t_ns": [t], "m": [30.0], "y": [1], "p_cl": [0.9], "p_comp": [0.9], "z": [1.0],
                      "cl_age_s": [1.0], "bid": [0.49], "ask": [0.50], "mid": [0.495], "age_s": [0.1]})
    # the ask lifts to 0.55 20 ms after we decide: our 0.50 limit arrives 25 ms later and misses
    bk = pl.DataFrame({"win": [win, win], "ts_recv": [t - NS, t + 20_000_000], "ts_venue": [t - NS, t + 20_000_000], "bid": [0.49, 0.54],
                       "ask": [0.50, 0.55], "mid": [0.495, 0.545]})
    tr = L.trades(R, bk, "p_cl", 0.0, 25, "first")
    assert not tr["filled"][0]


def test_clustered_ols_recovers_a_slope():
    rng = np.random.default_rng(1)
    g = np.repeat(np.arange(200), 50)
    x = rng.normal(size=len(g)) + rng.normal(size=200)[g]
    y = 0.3 * x + rng.normal(size=200)[g] + rng.normal(size=len(g))
    b, se = L.ols_cluster(y, x[:, None], g)
    assert abs(b[1] - 0.3) < 3 * se[1] and se[1] > 0
