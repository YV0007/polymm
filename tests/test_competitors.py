"""Synthetic checks of the competitor study's sign conventions and jump detection (polymm.competitors)."""
from __future__ import annotations

import polars as pl

from polymm.competitors.build import add_states, maker_fills
from polymm.competitors.race import jumps
from polymm.takers.build import add_binance


def _print(**kw) -> dict:
    base = {"tx_hash": "0xaa", "yes": "Y", "t_exch_ms": 1500, "size": 10.0, "s": -1, "P": 0.52, "bid": 0.51, "ask": 0.52, "mid": 0.515,
            "outcome": 1, "fee_rate": 0.07, "fee_rebate_rate": 0.2, **{f"m{k}_mid": 0.515 for k in (1, 2, 5, 10, 30, 60)}}
    base.update(kw)
    return base


def test_maker_rows_get_their_own_side_price_and_level():
    # one print: taker bought YES at 0.52 from two makers; one sold YES at 0.52, one bought NO at 0.48 (a mint) -> both SOLD YES at 0.52
    p = pl.DataFrame([_print(m60_mid=0.55)])
    mk = pl.DataFrame({"tx_hash": ["0xaa", "0xaa"], "wallet": ["A", "B"], "mk_token": ["Y", "N"], "mk_side": ["SELL", "BUY"],
                       "mk_price": [0.52, 0.48], "mk_size": [6.0, 4.0]})
    f = maker_fills(p, mk)
    assert f["s"].to_list() == [-1, -1] and f["P"].to_list() == [0.52, 0.52]
    assert all(abs(x + 3.0) < 1e-9 for x in f["M60"].to_list())      # sold at 0.52, mid 0.55 a minute later: -3 ¢ each
    assert f["level"].to_list() == ["touch", "touch"] and all(f["sign_ok"].to_list())


def test_maker_markout_and_adverse_selection_signs():
    p = pl.DataFrame([_print(s=-1, P=0.52, mid=0.515, m60_mid=0.55)])
    mk = pl.DataFrame({"tx_hash": ["0xaa"], "wallet": ["A"], "mk_token": ["Y"], "mk_side": ["SELL"], "mk_price": [0.52], "mk_size": [10.0]})
    f = maker_fills(p, mk)
    assert abs(f["h"][0] - 0.5) < 1e-9 and abs(f["M60"][0] + 3.0) < 1e-9 and abs(f["a60"][0] - 3.5) < 1e-9


def test_binance_move_is_signed_against_the_maker_and_state_flags():
    # maker SOLD YES at t = 1500 ms; BTC jumped up 10 bps at t = 1000 ms -> against the maker: r_pre_1000 ≈ +10, state in_1000_1 true
    p = pl.DataFrame([_print(s=-1, t_exch_ms=1500)])
    mk = pl.DataFrame({"tx_hash": ["0xaa"], "wallet": ["A"], "mk_token": ["Y"], "mk_side": ["SELL"], "mk_price": [0.52], "mk_size": [10.0]})
    bn = pl.DataFrame({"ts_exch_us": [0, 1_000_000, 70_000_000], "price": [100_000.0, 100_100.0, 100_100.0]})
    f = add_states(add_binance(maker_fills(p, mk), bn))
    assert f["r_pre_1000"][0] > 9.9 and f["in_1000_1"][0] and f["in_1000_3"][0]
    # the same jump for a maker that BOUGHT YES is in its favour: negative, no state
    p2 = pl.DataFrame([_print(s=1, P=0.51, t_exch_ms=1500)])
    mk2 = pl.DataFrame({"tx_hash": ["0xaa"], "wallet": ["A"], "mk_token": ["Y"], "mk_side": ["BUY"], "mk_price": [0.51], "mk_size": [10.0]})
    f2 = add_states(add_binance(maker_fills(p2, mk2), bn))
    assert f2["r_pre_1000"][0] < -9.9 and not f2["in_1000_1"][0]


def test_jump_detection_first_crossing_with_refractory():
    # flat, then +5 bps at 10 s, +1 bps more at 10.5 s (same event), -5 bps at 20 s
    t = [0, 5_000_000, 10_000_000, 10_500_000, 11_000_000, 20_000_000, 25_000_000]
    p = [100_000.0, 100_000.0, 100_050.0, 100_060.0, 100_060.0, 100_010.0, 100_010.0]
    j = jumps(pl.DataFrame({"ts_exch_us": t, "price": p}), 3.0)
    assert j["t"].to_list() == [10_000_000, 20_000_000] and j["dir"].to_list() == [1, -1]
