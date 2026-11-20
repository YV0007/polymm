"""Synthetic checks of the taker study's sign conventions and taxonomy (polymm.takers)."""
from __future__ import annotations

import numpy as np
import polars as pl

from polymm.takers.build import POST_MS, PRE_MS, add_binance, taker_view
from polymm.takers.wallets import MIN_FILLS, classify


def _fill(t_ms: int, d: int, P: float, mid: float, m60: float) -> dict:
    return {"t_exch_ms": t_ms, "taker_dir": d, "P": P, "mid": mid, "fair0": mid, "size": 10.0, "outcome": 1,
            "h_mid": 100 * (-d) * (mid - P), **{f"M{k}_mid": 100 * (-d) * (m60 - P) for k in (1, 2, 5, 10, 30, 60)},
            **{f"M{k}_fair": 100 * (-d) * (m60 - P) for k in (1, 5, 60)}}


def test_binance_returns_are_signed_by_taker_direction():
    # BTC steps up 10 bps at t = 1000 ms; a fill at 1500 ms buying Up has r_pre_1000 ≈ +10, selling Up ≈ −10, r_post ≈ 0
    bn = pl.DataFrame({"ts_exch_us": [0, 1_000_000, 2_000_000, 70_000_000], "price": [100_000.0, 100_100.0, 100_100.0, 100_100.0]})
    f = pl.DataFrame([_fill(1500, 1, 0.52, 0.515, 0.53), _fill(1500, -1, 0.51, 0.515, 0.50)])
    out = add_binance(f, bn)
    r = out["r_pre_1000"].to_list()
    assert abs(r[0] - 1e4 * np.log(1.001)) < 1e-6 and abs(r[1] + 1e4 * np.log(1.001)) < 1e-6
    assert abs(out["r_pre_250"][0]) < 1e-9          # the step is older than 250 ms
    assert all(abs(x) < 1e-9 for x in out["r_post_1000"].to_list())
    assert set(c for c in out.columns if c.startswith("r_pre_")) == {f"r_pre_{m}" for m in PRE_MS}
    assert set(c for c in out.columns if c.startswith("r_post_")) == {f"r_post_{m}" for m in POST_MS}


def test_taker_markout_is_minus_maker_markout_and_positive_when_mid_moves_their_way():
    bn = pl.DataFrame({"ts_exch_us": [0], "price": [1.0]})
    f = taker_view(add_binance(pl.DataFrame([_fill(1000, 1, 0.52, 0.515, 0.55)]), bn))
    assert abs(f["tM60"][0] - 3.0) < 1e-9      # bought at 0.52, mid 0.55 a minute later: +3 ¢
    assert abs(f["t_h"][0] + 0.5) < 1e-9       # paid half a cent over the mid
    assert abs(f["tM60"][0] + f["M60_mid"][0]) < 1e-12


def _wallet(**kw) -> dict:
    base = {"fills": MIN_FILLS, "tM1_lo": 0.0, "tM60_lo": 0.0, "tM60_hi": 1.0, "r_pre_1000_lo": -1.0, "r_post_5000_lo": -1.0, "react_ms_80": 1500.0}
    base.update(kw)
    return base


def test_classify_rules():
    w = pl.DataFrame([
        _wallet(fills=5),                                                                   # small
        _wallet(tM60_lo=0.1, r_pre_1000_lo=0.1, react_ms_80=300.0),                          # sniper
        _wallet(tM60_lo=0.1, r_pre_1000_lo=0.1, react_ms_80=1500.0),                         # follower
        _wallet(tM60_lo=0.1, r_post_5000_lo=0.1),                                            # anticipator
        _wallet(tM60_lo=0.1),                                                                # informed_other
        _wallet(tM1_lo=0.2, tM60_lo=-2.0, tM60_hi=-0.1),                                     # impact
        _wallet(tM60_lo=-2.0, tM60_hi=-0.1),                                                 # noise
        _wallet(tM60_lo=-0.5, tM60_hi=0.5),                                                  # flat
    ])
    assert classify(w)["cls"].to_list() == ["small", "sniper", "follower", "anticipator", "informed_other", "impact", "noise", "flat"]
