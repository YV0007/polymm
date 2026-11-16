"""S1 estimators on synthetic data with a known answer (D-048)."""
import numpy as np

from polymm.feeds import s1_discovery as s1


def _rw(n, seed=0):
    rng = np.random.default_rng(seed)
    return np.cumsum(rng.normal(0, 1, n)), rng


def test_hy_finds_a_known_delay_on_irregular_ticks():
    # efficient price on a 1 ms clock; X observed at random times, Y = the same price 200 ms later,
    # observed at its own random times. HY must put the peak at θ = +200 ms (Y lags X).
    p, rng = _rw(600_000)
    tx = np.sort(rng.choice(np.arange(1000, 590_000), 20_000, replace=False))
    ty = np.sort(rng.choice(np.arange(1000, 590_000), 8_000, replace=False))
    ms = 1_000_000
    x, y = p[tx], p[ty - 200]  # Y at time t shows the price of t − 200 ms
    th = np.arange(-500, 501, 10)
    rho = s1.hy_pair(tx * ms, x, ty * ms, y, [(0, 600_000 * ms)], th)
    out = s1.hy_summary(th, rho)
    assert abs(out["theta_ms"] - 200) <= 10
    assert out["llr"] > 5  # X clearly leads
    assert 0.8 < out["rho_max"] < 1.2  # with the 1 s normaliser ρ is a correlation again


def test_hy_window_is_symmetric_for_llr():
    th = np.arange(-100, 501, 10)
    rho = np.where(th > 200, 1.0, 0.0)  # mass only beyond the symmetric range must not count
    assert s1.hy_summary(th, rho + 1e-3)["llr"] == 1.0


def test_vecm_leader_takes_the_information_share():
    # venue A = efficient price + small noise; venue B follows A with a 3-bin delay and its own noise
    p, rng = _rw(200_000, 1)
    a = p + rng.normal(0, 0.1, len(p))
    b = np.r_[np.full(3, p[0]), p[:-3]] + rng.normal(0, 0.1, len(p))
    m = s1.vecm_moments(np.column_stack([a, b]), K=5)
    sh = s1.shares_from_moments(m)
    assert sh["is_lo"][0] > 0.9  # both bounds: the leader owns the innovations
    assert sh["cs"][0] > 0.8
    assert s1.ils(sh["is_mid"][0], sh["is_mid"][1], sh["cs"][0], sh["cs"][1]) > 0.9


def test_vecm_moments_pool_by_addition():
    p, rng = _rw(80_000, 2)
    P = np.column_stack([p, np.r_[p[0], p[:-1]] + rng.normal(0, 0.05, len(p))])
    whole = s1.vecm_moments(P, 3)
    halves = s1.add_moments([s1.vecm_moments(P[:40_000], 3), s1.vecm_moments(P[40_000:], 3)])
    # the halves lose the K + 1 rows at the seam, nothing else
    assert whole["n"] - halves["n"] == 4
    assert np.allclose(s1.shares_from_moments(whole)["is_mid"], s1.shares_from_moments(halves)["is_mid"], atol=0.01)


def test_response_curve_of_a_delayed_copy():
    p, rng = _rw(36_000, 3)
    S = {"a": p, "b": np.r_[np.full(2, p[0]), p[:-2]]}  # b = a two bins (200 ms) later
    out = s1.response_hour(S, "a", ["a", "b"], thr=1.0)
    r = out["b"]["resp"]
    H = np.arange(-s1.PRE, s1.POST + 1)
    assert abs(r[H == 0][0]) < 0.05 and abs(r[H == 1][0]) < 0.05  # nothing at 0 and +100 ms
    assert r[H == 2][0] > 0.95  # all of it at +200 ms
    assert s1.half_time_ms(H * 100, r) == 200
