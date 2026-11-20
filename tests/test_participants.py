"""Sign and split rules of the wallet study (src/polymm/participants/makers.py).

The two places a wrong sign would silently flip every wallet's P&L:
  1. which row of a transaction is the maker (all rows minus the taker row)
  2. the maker's side and price in YES terms, including mint matches on the NO token
"""
import polars as pl

from polymm.participants.makers import maker_fills, split_makers

YES, NO = "yes_tok", "no_tok"


def _rows(rows):
    cols = ["transaction_hash", "proxy_wallet", "token_id", "side", "price", "size"]
    return pl.DataFrame([dict(zip(cols, r)) for r in rows])


def test_split_removes_exactly_the_taker_row():
    # taker T buys YES 10 @ 0.51; maker A sells YES 4 @ 0.51; maker B buys NO 6 @ 0.49 (mint)
    all_rows = _rows([("tx", "T", YES, "BUY", 0.51, 10.0), ("tx", "A", YES, "SELL", 0.51, 4.0), ("tx", "B", NO, "BUY", 0.49, 6.0)])
    taker = _rows([("tx", "T", YES, "BUY", 0.51, 10.0)])
    makers, _ = split_makers(all_rows, taker)
    assert sorted(makers["proxy_wallet"].to_list()) == ["A", "B"]
    assert makers["size"].sum() == 10.0  # maker sizes add up to the taker's


def test_split_keeps_a_wallet_that_is_taker_and_maker_with_identical_rows():
    all_rows = _rows([("tx", "W", YES, "BUY", 0.5, 5.0), ("tx", "W", YES, "BUY", 0.5, 5.0)])
    taker = _rows([("tx", "W", YES, "BUY", 0.5, 5.0)])
    makers, _ = split_makers(all_rows, taker)
    assert makers.height == 1 and makers["size"][0] == 5.0


def _print(**kw):
    base = {"date": "d", "condition_id": "c", "yes": YES, "oi": 0, "t_recv": 0, "side_raw": "BUY", "price_raw": 0.51, "size": 10.0,
            "s": -1, "P": 0.51, "bid": 0.49, "ask": 0.51, "mid": 0.50, "spread_c": 2.0, "minute": 5, "tte_s": 400.0, "outcome": 1,
            "fee_rate": 0.0, "fee_rebate_rate": 0.0, "h_mid": 1.0, "m1_mid": 0.53, "m5_mid": 0.53, "m60_mid": 0.53,
            "M1_mid": -2.0, "M5_mid": -2.0, "M60_mid": -2.0, "M_res": -49.0, "tx_hash": "tx"}
    base.update(kw)
    return pl.DataFrame([base])


def test_mint_maker_on_no_token_is_short_yes():
    # maker B bought NO at 0.49 against a taker buying YES at 0.51 => B SOLD YES at 0.51
    makers = _rows([("tx", "B", NO, "BUY", 0.49, 10.0)])
    f = maker_fills(_print(), makers)
    r = f.row(0, named=True)
    assert r["s"] == -1 and abs(r["P"] - 0.51) < 1e-12
    assert abs(r["h"] - 1.0) < 1e-9          # sold 1 ¢ above the 0.50 mid
    assert abs(r["M60"] - (-2.0)) < 1e-9     # mid went to 0.53: lost 2 ¢ per share
    assert abs(r["a60"] - 3.0) < 1e-9        # adverse selection 3 ¢
    assert abs(r["M_res"] - (-49.0)) < 1e-9  # YES won: sold at 0.51, owes 1.00 => -49 ¢
    assert r["side_agrees"] and r["sign_ok"]


def test_maker_selling_yes_directly_matches_mint_case():
    makers = _rows([("tx", "A", YES, "SELL", 0.51, 10.0)])
    r = maker_fills(_print(), makers).row(0, named=True)
    assert r["s"] == -1 and abs(r["P"] - 0.51) < 1e-12 and abs(r["M60"] + 2.0) < 1e-9


def test_maker_buying_yes_is_long():
    # taker sold YES into maker's bid at 0.49; mid rose to 0.53 => maker gains 4 ¢
    makers = _rows([("tx", "A", YES, "BUY", 0.49, 10.0)])
    pr = _print(side_raw="SELL", price_raw=0.49, s=1, P=0.49)
    r = maker_fills(pr, makers).row(0, named=True)
    assert r["s"] == 1 and abs(r["P"] - 0.49) < 1e-12
    assert abs(r["h"] - 1.0) < 1e-9 and abs(r["M60"] - 4.0) < 1e-9
