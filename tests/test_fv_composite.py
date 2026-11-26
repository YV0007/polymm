"""The perp composite (D-070) recovers known answers on synthetic bin frames: identical venues give back the series, a stale
venue drops out without a level jump, weights sum to one, the three-cornered hat recovers planted noise variances."""
import math

import numpy as np
import polars as pl

from polymm.fv import composite as X
from polymm.fv import config as C
from polymm.fv import data as D

NS, STEP = D.NS, D.STEP_NS
T0 = 1_700_000_000 * NS


def _frame(t: np.ndarray, px: np.ndarray, conn: int = 1, lag_ns: int = 20_000_000) -> pl.DataFrame:
    """A venue's bin frame: one quote per bin, stamped 20 ms before the bin's close (as `venue_bins` would report)."""
    return pl.DataFrame({"t": t, "ts": t - lag_ns, "px": px, "conn": np.full(len(t), conn, dtype=np.int32)}, schema=D.BTC_BINS_SCHEMA)


def _walk(n: int, seed: int = 0, sd: float = 2e-5) -> np.ndarray:
    return 60_000.0 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, sd, n)))


def test_identical_venues_give_back_the_series():
    n = 3000
    t = T0 + np.arange(n) * STEP
    px = _walk(n)
    frames = {f"v{i}": _frame(t, px) for i in range(3)}
    out, cov = X.compose(frames, {"v0": 0.2, "v1": 0.5, "v2": 0.3}, T0, T0 + n * STEP, anchor="v0")
    assert cov["defined"] == n - X.on_grid(frames["v0"], T0, T0 + n * STEP, 0.7, C.RECONNECT_WARMUP_S)[2].argmax() and cov["bridges"] == 0
    j = out.join(frames["v0"], on="t", suffix="_v")
    assert np.allclose(j["px"].to_numpy(), j["px_v"].to_numpy(), rtol=1e-12)


def test_stale_venue_drops_out_without_a_level_jump():
    n = 3000
    t = T0 + np.arange(n) * STEP
    common = _walk(n, seed=1)
    a = common * np.exp(np.random.default_rng(2).normal(0, 3e-6, n))
    b = common * np.exp(np.random.default_rng(3).normal(0, 3e-6, n) + 5e-4)  # venue b sits 5 bp above a (its basis)
    keep = np.ones(n, dtype=bool); keep[1000:1300] = False  # venue b silent for 30 s: stale after 0.7 s
    frames = {"a": _frame(t, a), "b": _frame(t[keep], b[keep])}
    out, cov = X.compose(frames, {"a": 0.5, "b": 0.5}, T0, T0 + n * STEP, anchor="a")
    lnc = np.log(out["px"].to_numpy()); dc = np.diff(lnc)
    # no increment is larger than the venues' own moves (no jump when b leaves at bin ~1007 or returns at 1300)
    assert np.abs(dc).max() < 1.5e-4 and cov["bridges"] == 0 and cov["defined"] > n - 50
    # while b is stale the composite follows a one for one
    la = np.log(a)
    seg = (out["t"].to_numpy() >= t[1010]) & (out["t"].to_numpy() < t[1299])
    idx = ((out["t"].to_numpy()[seg] - T0) // STEP).astype(int)
    assert np.allclose(np.diff(lnc[seg]), np.diff(la[idx]), atol=1e-12)
    # the level never drifted to b's basis: composite − a stays within a fraction of a bp
    assert np.abs(lnc[seg] - la[idx]).max() < 2e-5


def test_weights_sum_to_one_and_floor_holds():
    rng = np.random.default_rng(4)
    n = 50_000
    B = rng.normal(0, 1e-5, n)
    incs = {"x": B + rng.normal(0, 1e-5, n), "y": B + rng.normal(0, 2e-5, n), "z": B.copy()}  # z carries no noise: floored
    hat = X.three_cornered_hat(incs, floor=0.02)
    w = hat["weights"]
    assert math.isclose(sum(w.values()), 1.0, rel_tol=1e-12) and all(v > 0 for v in w.values())
    assert w["z"] > w["x"] > w["y"]
    assert hat["noise_var"]["z"] >= 0.02 * hat["venue_var"]["z"] * 0.999  # the floor keeps z from taking everything


def test_three_cornered_hat_recovers_planted_noise():
    rng = np.random.default_rng(5)
    n = 400_000
    B = rng.normal(0, 1e-5, n)
    sd = {"bn": 4e-6, "okx": 8e-6, "bybit": 6e-6}
    incs = {k: B + rng.normal(0, s, n) for k, s in sd.items()}
    hat = X.three_cornered_hat(incs, floor=0.02)
    assert abs(hat["var_b"] - 1e-10) / 1e-10 < 0.02
    for k, s in sd.items():
        assert abs(hat["noise_var"][k] - s * s) / (s * s) < 0.05, (k, hat["noise_var"][k], s * s)
    # precision weights: ∝ 1/σ² → bn : bybit : okx = 1/16 : 1/36 : 1/64
    p = np.array([1 / 16, 1 / 64, 1 / 36]); p /= p.sum()
    assert np.allclose([hat["weights"][k] for k in ("bn", "okx", "bybit")], p, atol=0.02)


def test_bybit_replay_tracks_the_top_across_snapshots_and_deletes():
    rows = [  # (ts, conn, kind, side, price, size): a snapshot, a delete of the best bid, a new best ask, a re-snapshot
        (1, 1, "snapshot", "bid", 100.0, 1.0), (1, 1, "snapshot", "bid", 99.0, 2.0), (1, 1, "snapshot", "ask", 101.0, 1.0), (1, 1, "snapshot", "ask", 102.0, 1.0),
        (2, 1, "delta", "bid", 100.0, 0.0),
        (3, 1, "delta", "ask", 100.5, 0.3),
        (4, 2, "snapshot", "bid", 98.0, 1.0), (4, 2, "snapshot", "ask", 98.5, 1.0),
    ]
    fr = pl.DataFrame(rows, schema=["ts_recv", "conn_id", "kind", "side", "price", "size"], orient="row")
    top = X.replay_bybit_top(fr, {"bids": {}, "asks": {}, "conn": None})
    assert top == [(1, 1, 100.0, 101.0), (2, 1, 99.0, 101.0), (3, 1, 99.0, 100.5), (4, 2, 98.0, 98.5)]


C0_SOURCE, C0_WEIGHTS, C0_VENUES, C0_REF, C0_HASH = C.BTC_SOURCE, C.composite()["weights"], C.composite()["venues"], C.jump_ref(), C.config_hash()


def test_composite_is_its_own_contract():
    try:
        C.set_btc_source("perp"); C.set_jump_ref("same")
        h_perp = C.config_hash()
        assert "COMPOSITE" not in C.frozen()
        C.set_btc_source("composite", "precision")
        h_prec = C.config_hash()
        C.set_btc_source("composite", "equal")
        h_eq = C.config_hash()
        assert "COMPOSITE" in C.frozen() and len({h_perp, h_prec, h_eq}) == 3
    finally:
        C.set_btc_source(C0_SOURCE, C0_WEIGHTS, C0_VENUES); C.set_jump_ref(C0_REF)  # back to the production contract
    assert C.config_hash() == C0_HASH


def test_jump_reference_selects_rows_on_its_own_series_and_is_its_own_contract():
    """The jump flag follows the reference series, not the BTC source; a fixed reference is its own contract (hash)."""
    n = 20 * D.SEC_STEPS
    t = T0 + np.arange(n) * STEP
    quiet = 60_000.0 * np.exp(np.cumsum(np.random.default_rng(6).normal(0, 1e-7, n)))  # the source: never 1 bp in 1 s
    jumpy = quiet * np.exp(np.where(np.arange(n) >= 10 * D.SEC_STEPS, 3e-4, 0.0))  # the reference: +3 bp at second 10
    ln_src, ok = D.series_on_grid(_frame(t, quiet), t)
    ln_ref, _ = D.series_on_grid(_frame(t, jumpy), t)
    assert not ok[:5].any() and ok[int(C.RECONNECT_WARMUP_S * D.SEC_STEPS) + 1:].all()  # the connection's warm-up is masked, then all valid
    _, jump_src = D.jump_flags(ln_src)
    move_ref, jump_ref = D.jump_flags(ln_ref)
    assert not jump_src.any()
    assert jump_ref.sum() == D.SEC_STEPS and jump_ref[10 * D.SEC_STEPS:11 * D.SEC_STEPS].all()  # flagged for the 1 s the move is in the window
    assert abs(move_ref[10 * D.SEC_STEPS] - 3.0) < 0.05
    # the contract: a reference equal to the source is the same contract as "same"; another reference is its own hash
    src0, ref0 = C.BTC_SOURCE, C.jump_ref()
    try:
        C.set_btc_source("perp"); C.set_jump_ref("same")
        h_perp = C.config_hash()
        C.set_jump_ref("perp")
        assert C.config_hash() == h_perp and "JUMP_REF" not in C.frozen()
        C.set_jump_ref("composite")
        f = C.frozen()
        assert f["JUMP_REF"] == "composite" and "COMPOSITE" in f and C.config_hash() != h_perp
    finally:
        C.set_btc_source(src0); C.set_jump_ref(ref0)
