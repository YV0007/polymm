"""S2 estimators on synthetic data with a known answer (D-049)."""
import numpy as np

from polymm.feeds import s2_settlement as s2


def test_tau_eff_matches_a_simulated_twap():
    # random walk, unit variance per second; TWAP = mean of the 60 values ending 3 s before T.
    # At m seconds before T the forecast error variance must equal tau_eff(m).
    rng = np.random.default_rng(0)
    n, T = 20_000, 200
    paths = np.cumsum(rng.normal(0, 1, (n, T + 1)), axis=1)
    twap = paths[:, T - 3 - 59: T - 3 + 1].mean(1)
    for m in (5, 20, 40, 63, 120):
        t = T - m
        lo, hi = T - 62, T - 3
        k = min(t, hi)
        known = paths[:, lo:k + 1].sum(1) if k >= lo else 0.0
        nf = 60 - max(k - lo + 1, 0)
        f = (known + nf * paths[:, t]) / 60
        assert abs(np.var(twap - f) / s2.tau_eff(np.array([m]))[0] - 1) < 0.05
    assert s2.tau_eff(np.array([3]))[0] == 0
    assert abs(s2.tau_eff(np.array([63]))[0] - 20.5028) < 1e-3  # 60·61·121 / (6·3600)


def test_window_means_and_convention_detection():
    rng = np.random.default_rng(1)
    cl = 65000 * np.exp(np.cumsum(rng.normal(0, 1e-4, 5000)))
    cl[1000] = np.nan  # a missing second: windows that contain it give NaN, never a short mean
    tw = s2.window_means(cl, 3)
    assert np.isnan(tw[1020]) and np.isfinite(tw[2000])
    assert abs(tw[2000] - cl[2000 - 62: 2000 - 3 + 1].mean()) < 1e-9
    O = {"chainlink": {"value": cl}, "twap60": {"value": tw}}
    conv, D = s2.twap_convention(O)
    assert conv.filter(conv["d_s"] == 3)["exact_pct"][0] > 98


def test_lag_kernel_recovers_a_known_lag():
    # composite on a 100 ms clock; the oracle at second s = composite at s − 0.6 s
    rng = np.random.default_rng(2)
    n = 400_000
    comp = np.cumsum(rng.normal(0, 0.3, n))
    t0 = 1_000_000 * 10 ** 9
    secs = np.arange(1_000_010, 1_000_000 + n // 10 - 10)
    y = s2.at_seconds(t0, comp, secs, -6)
    k = s2.lag_kernel(secs, y, t0, comp)
    assert abs(k["lag_s"] - 0.6) < 0.06
    assert abs(k["sum"] - 1) < 0.05
    assert k["r2"] > 0.95


def test_nnls_recovers_non_negative_weights():
    rng = np.random.default_rng(3)
    X = rng.normal(0, 1, (5000, 4))
    y = X @ np.array([0.5, 0.3, 0.2, 0.0]) + rng.normal(0, 0.01, 5000)
    w = s2.nnls(X, y)
    assert np.allclose(w, [0.5, 0.3, 0.2, 0.0], atol=0.01)
