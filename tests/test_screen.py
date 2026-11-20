"""Synthetic checks of the venue screen: family rules, YES-terms sign, and the tape markout arithmetic."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import polars as pl

from polymm.screen.measure import _asof, measure_market
from polymm.screen.pull import sample
from polymm.screen.universe import family


def test_family_rules():
    assert family("btc-updown-15m-1794441600", "Bitcoin Up or Down", [], None) == "crypto_updown_btc_15m"
    assert family("eth-updown-1h-1", "", ["Crypto"], None) == "crypto_updown_eth_1h"
    assert family("lakers-vs-celtics", "Lakers vs Celtics", ["Sports", "NBA"], None) == "sports_nba"
    assert family("some-game", "Who wins", ["Sports"], None) == "sports_other"
    assert family("fed-dec", "Fed decision", ["Fed Rates"], None) == "economics"
    assert family("btc-100k", "Will Bitcoin reach $100k?", [], None) == "crypto_levels"
    assert family("nyc-temp", "Highest temperature in NYC", ["Weather"], None) == "weather"
    assert family("x", "y", [], "Politics") == "politics"
    assert family("x", "y", [], None) == "other"


def test_sample_keeps_closed_windows_and_caps_families():
    u = pl.DataFrame({"condition_id": [str(i) for i in range(30)], "family": ["a"] * 20 + ["b"] * 5 + ["crypto_updown_btc_15m"] * 5,
                      "volume24h": list(range(30, 0, -1)), "accepting_orders": [True] * 25 + [False] * 5, "yes_token": ["t"] * 30,
                      "closed_window": [False] * 25 + [True] * 5})
    s = sample(u, target=16, cap=10, floor=4)
    assert s.filter(pl.col("closed_window")).height == 5
    assert s.filter(pl.col("family") == "a").height <= 10 and s.filter(pl.col("family") == "b").height == 5


def test_asof_and_markout_signs(tmp_path: Path):
    # price history: YES at 0.50 for the first hour, then 0.60. A taker who BUYS YES at 0.51 just before the move earns
    # a30 = +10 ¢ of impact; the maker who sold earned h = +1 ¢ and marks out M30 = 1 − 10 = −9 ¢.
    t0 = 1_700_000_000
    p1 = pl.DataFrame({"t": [t0 + 60 * i for i in range(240)], "p": [0.50] * 60 + [0.60] * 180})
    assert _asof(p1, np.array([t0 + 90]))[0] == 0.50 and _asof(p1, np.array([t0 + 3600 + 30]))[0] == 0.60
    d = tmp_path / "m"
    d.mkdir()
    p1.write_parquet(d / "prices_1m.parquet")
    p1.write_parquet(d / "prices_5m.parquet")
    (d / "book.json").write_text(json.dumps({"bids": [{"price": "0.59", "size": "100"}], "asks": [{"price": "0.61", "size": "100"}], "tick_size": "0.01"}))
    n = 40
    trades = pl.DataFrame({"timestamp": [t0 + 3500 + i for i in range(n)], "price": [0.51] * (n // 2) + [0.51] * (n // 2),
                           "size": [10.0] * n, "side": ["BUY"] * (n // 2) + ["BUY"] * (n // 2),
                           "outcome_index": [0] * (n // 2) + [1] * (n // 2), "token_id": ["y"] * (n // 2) + ["n"] * (n // 2),
                           "proxy_wallet": [f"w{i % 7}" for i in range(n)], "transaction_hash": [str(i) for i in range(n)]})
    # second half: buying NO at 0.51 = selling YES at 0.49 (d = −1): also 1 ¢ through the 0.50 mid, opposite direction
    trades.write_parquet(d / "trades.parquet")
    row = {"condition_id": "c", "family": "f", "slug": "s", "question": "q", "volume24h": 1.0, "liquidity": 1.0, "tick": 0.01, "fees_enabled": False,
           "fee_rate": 0.0, "rebate_rate": 0.0, "reward_usd_day": 0.0, "rewards_max_spread_c": 3.0, "neg_risk": False,
           "end_date": "2030-01-01T00:00:00Z", "closed_window": False, "p_yes": 0.6}
    out = measure_market(row, d, None, np.random.default_rng(0))
    assert abs(out["h_c"] - 1.0) < 1e-9                      # both halves pay 1 ¢ over the 0.50 mid
    assert abs(out["a30_c"] - 0.0) < 1e-9                    # buyers +10, sellers −10: cancels in the mean
    assert abs(out["M30_c"] - 1.0) < 1e-9
    assert abs(out["spread_ticks"] - 2) < 1e-9 and abs(out["depth_touch_usd"] - 120) < 1e-9
