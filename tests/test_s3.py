"""S3 helpers on synthetic data with a known answer (D-050)."""
import numpy as np

from polymm.feeds import s3_currency as s3


def test_minute_means_need_most_of_the_minute():
    x = np.arange(180, dtype=float)
    x[60:75] = np.nan  # 15 of 60 missing in minute 2: below the 50-second floor
    m = s3.minute_means(x)
    assert m[0] == np.mean(np.arange(60)) and np.isnan(m[1]) and m[2] == np.mean(np.arange(120, 180))


def test_gap_decomposition_recovers_currency_and_premium():
    # a USD price, β drifting slowly, a USDT venue = USD − β + 5 bp premium; Chainlink = USD
    rng = np.random.default_rng(0)
    n = 60 * 600
    usd = np.cumsum(rng.normal(0, 1, n))
    beta = -8 + np.cumsum(rng.normal(0, 0.01, n))
    perp = usd - beta + 5
    S = {"bn_perp": perp, "bn_spot": usd - beta, "okx": perp, "bybit": perp, "cb": usd, "comp": perp, "comp_cl": perp, "beta": beta, "cl": usd}
    gt, _ = s3.gap_table(S)
    row = gt.filter(gt["gap"] == "bn_perp − cb")
    assert abs(row["premium_bp"][0] - 5) < 1e-6
    assert abs(row["slope_on_beta_levels"][0] + 1) < 1e-6
    spot = gt.filter(gt["gap"] == "bn_spot − cb")
    assert abs(spot["premium_bp"][0]) < 1e-6


def test_trailing_median_uses_only_the_past():
    x = np.r_[np.zeros(400), np.full(10, 100.0)]
    m = s3.trailing_median(x, 300, 100)
    assert m[400] == 0  # the jump at 400 is not yet in its own trailing median
