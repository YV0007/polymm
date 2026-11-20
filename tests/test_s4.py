"""S4 step 1: the static composite's estimators recover known answers on synthetic data."""
import numpy as np
import polars as pl

from polymm.feeds import s4_composite as s4


def _venues(n=200_000, r=(0.2, 0.4, 0.8), sigma=0.3, seed=1):
    """A random-walk true price plus independent noise of known size per venue (bp)."""
    rng = np.random.default_rng(seed)
    s = np.cumsum(rng.normal(0, sigma, n))
    return s, np.column_stack([s + rng.normal(0, ri, n) for ri in r])


def test_simplex_ls_recovers_inverse_variance_weights():
    # Why this is the right answer: with independent noise and the truth as the target, the best
    # unbiased average is the inverse-variance one, so the constrained regression must find it
    s, Z = _venues()
    w, _ = s4.simplex_ls(*s4.ls_moments(Z, s))
    expect = s4.inverse_variance(np.array([0.2, 0.4, 0.8]) ** 2)
    assert abs(w.sum() - 1) < 1e-12 and (w >= 0).all()
    assert np.allclose(w, expect, atol=0.01)


def test_simplex_ls_drops_a_useless_venue_instead_of_going_negative():
    # A venue carrying venue 0's noise doubled: 2·Z0 − bad = s exactly, so unconstrained least squares
    # would "short" it (w = −1) for a perfect fit; the composite must give it zero instead
    s, Z = _venues(r=(0.2, 0.4))
    bad = Z[:, :1] + (Z[:, :1] - s[:, None])
    w, _ = s4.simplex_ls(*s4.ls_moments(np.column_stack([Z, bad]), s))
    assert w[2] == 0 and abs(w.sum() - 1) < 1e-12


def test_three_cornered_hat_recovers_noise():
    _, Z = _venues()
    assert np.allclose(np.sqrt(s4.three_cornered_hat(Z)), [0.2, 0.4, 0.8], rtol=0.03)


def test_signature_intercept_is_twice_the_noise_variance():
    s, Z = _venues(n=300_000, r=(0.3, 0.3, 0.6, 0.1, 0.2))
    V = {v: Z[:, i] for i, v in enumerate(s4.VENUES)}
    sig = s4.signature(V, np.ones(len(s), bool))
    f = s4.signature_fit(sig)
    got = np.sqrt(f["r2_sig_bp2"].to_numpy())
    assert np.allclose(got, [0.3, 0.3, 0.6, 0.1, 0.2], atol=0.04)
    assert np.allclose(f["slope_bp2_per_bin"].to_numpy(), 0.09, rtol=0.1)  # σ² per bin = 0.3²


def test_trailing_mean_uses_only_the_past():
    x = np.arange(10, dtype=float)
    m = s4.trailing_mean(x, 3)
    assert np.isnan(m[:2]).all() and m[2] == 1 and m[9] == 8
    x[5] = np.nan
    assert np.isnan(s4.trailing_mean(x, 3)[5:8]).all()


def test_block_skill_is_zero_against_itself_and_positive_for_a_better_model():
    rng = np.random.default_rng(3)
    e_ref = rng.normal(0, 1, 9000)
    blocks = np.arange(9000) // 900
    assert s4.block_skill(e_ref, e_ref, blocks)[0] == 0
    sk, lo, hi = s4.block_skill(0.5 * e_ref, e_ref, blocks)
    assert abs(sk - 0.75) < 1e-9 and lo <= sk <= hi
