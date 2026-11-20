"""Queue-engine tests on hand-built books with known answers: FIFO consumption, the four cancel
models (including the worked example from the stage-5 plan), pseudo-L3, trades through our
price, post-only rejection, being left behind, the x ≤ L cap, and the model ordering
pessimistic ≤ proportional ≤ optimistic on random books."""
from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from polymm.queue.engine import simulate
from polymm.queue.events import _match

NS = 1_000_000_000
P0 = 520  # 0.52 in pk units


def _levels(rows):
    """rows: (t, cons, res, L, addt) at one level: the YES ask at 0.52."""
    return pl.DataFrame([{"yes": "Y", "s": -1, "pk": P0, "level": 0, "t": t, "cons": float(c), "res": float(r), "L": float(L), "addt": a}
                         for t, c, r, L, a in rows], schema_overrides={"s": pl.Int8})


def _book(rows=None):
    rows = rows or [(0, 510, P0)]
    return pl.DataFrame([{"yes": "Y", "t": t, "bid_pk": b, "ask_pk": a} for t, b, a in rows])


def _trades(rows=None):
    rows = rows or []
    return pl.DataFrame([{"yes": "Y", "s": s, "t": t, "pk": pk, "v": float(v)} for t, s, pk, v in rows],
                        schema={"yes": pl.String, "s": pl.Int8, "t": pl.Int64, "pk": pl.Int64, "v": pl.Float64})


def _probe(t_arr=2 * NS, s=-1, pk=P0, t_max=100 * NS):
    return pl.DataFrame({"pid": [0], "yes": ["Y"], "s": [s], "pk": [pk], "t_arr": [t_arr], "t_max": [t_max]},
                        schema_overrides={"s": pl.Int8, "pid": pl.UInt32})


def _run(levels, probe=None, trades=None, book=None):
    return simulate(probe if probe is not None else _probe(), levels, trades if trades is not None else _trades(),
                    book if book is not None else _book()).row(0, named=True)


def test_worked_example_from_the_plan():
    # join behind 300; add 200 behind us; trade 100; cancel 150 (unknown origin); trade 180
    ev = _levels([(1 * NS, 0, 300, 300, -1), (3 * NS, 0, 200, 500, -1), (4 * NS, 100, 0, 400, -1),
                  (5 * NS, 0, -150, 250, -1), (6 * NS, 180, 0, 70, -1)])
    r = _run(ev)
    assert r["x0"] == 300
    assert r["filled5_pess"] == 0 and r["x_end_pess"] == pytest.approx(20)          # 200 → 20 ahead, never reached
    assert r["filled200_prop"] == pytest.approx(55)                                 # x 200 − 150·200/400 = 125; 180 − 125
    assert r["filled200_opt"] == pytest.approx(130)                                 # x 50; 180 − 50
    assert r["t_first_prop"] == 6 * NS and r["t_first_pess"] == -1
    assert r["filled200_matched"] == pytest.approx(55)                              # unmatched → proportional


def test_matched_cancel_ahead_or_behind():
    # 160 ahead of us (two orders: 100 at t=1, 60 at t=1+); 50 joins behind at t=3; the 60-share
    # order that joined BEFORE us cancels (matched): all of it was ahead → x = 100; a 120 trade fills 20.
    ev = [(1 * NS, 0, 100, 100, -1), (1 * NS + 1, 0, 60, 160, -1), (3 * NS, 0, 50, 210, -1),
          (4 * NS, 0, -60, 150, 1 * NS + 1), (5 * NS, 120, 0, 30, -1)]
    r = _run(_levels(ev))
    assert r["filled200_matched"] == pytest.approx(20)
    assert r["filled200_pess"] == 0                            # pessimist: still 160 − 120 = 40 ahead


def test_matched_cancel_behind_us_does_not_help():
    ev = [(1 * NS, 0, 100, 100, -1), (3 * NS, 0, 60, 160, -1), (4 * NS, 0, -60, 100, 3 * NS), (5 * NS, 120, 0, 0, -1)]
    r = _run(_levels(ev))
    assert r["filled200_matched"] == pytest.approx(20)        # the add at t=3 was behind us: x stays 100
    assert r["filled200_prop"] > 20                            # proportional wrongly credits part of it


def test_trade_through_our_price_fills_an_empty_level():
    # improve probe: an ask at 0.51 where nobody rests; a taker buys at 0.52 (worse for them)
    ev = _levels([(1 * NS, 0, 300, 300, -1)])                  # the real level at 0.52
    r = _run(ev, probe=_probe(pk=510), trades=_trades([(3 * NS, -1, 520, 40)]), book=_book([(0, 500, 520)]))
    assert r["x0"] == 0 and r["filled200_pess"] == pytest.approx(40) and r["through_pess"]
    assert r["t_first_pess"] == 3 * NS


def test_post_only_rejection():
    r = _run(_levels([(1 * NS, 0, 300, 300, -1)]), probe=_probe(pk=510), book=_book([(0, 500, 520), (NS, 510, 520)]))
    # an ask at 0.51 with the best bid at 0.51 would cross: rejected
    assert r["stop"] == "rejected" and r["filled5_opt"] == 0


def test_left_behind_stops_the_probe():
    ev = _levels([(1 * NS, 0, 300, 300, -1), (5 * NS, 400, 0, 0, -1)])
    # our ask at 0.52; at t=3 the best ask drops to 0.50 (2 ticks better): a quoter re-prices
    r = _run(ev, book=_book([(0, 510, 520), (3 * NS, 490, 500)]))
    assert r["stop"] == "left_behind" and r["t_stop"] == 3 * NS and r["filled5_opt"] == 0


def test_cap_at_level_size():
    ev = _levels([(1 * NS, 0, 300, 300, -1), (3 * NS, 0, -300, 0, -1), (4 * NS, 0, 50, 50, -1), (5 * NS, 10, 0, 40, -1)])
    r = _run(ev)
    assert r["t_front_pess"] == 3 * NS                         # everyone ahead left: even the pessimist is first
    assert r["filled5_pess"] == pytest.approx(5) and r["filled200_pess"] == pytest.approx(10)


def test_model_ordering_on_random_books():
    rng = np.random.default_rng(3)
    for trial in range(30):
        L, rows, t = 0.0, [], NS
        for _ in range(200):
            t += int(rng.integers(1, 50)) * 10_000_000
            u = rng.random()
            if u < 0.45 or L < 1:
                a = float(rng.integers(1, 200)); L += a; rows.append((t, 0, a, L, -1))
            elif u < 0.9:
                c = float(min(L, rng.integers(1, 200))); L -= c; rows.append((t, 0, -c, L, -1))
            else:
                v = float(min(L, rng.integers(1, 100))); L -= v; rows.append((t, v, 0, L, -1))
        r = _run(_levels(rows), probe=_probe(t_arr=rows[20][0] + 1, t_max=t + NS))
        for q in (5, 50, 200):
            assert r[f"filled{q}_pess"] <= r[f"filled{q}_prop"] + 1e-9 <= r[f"filled{q}_opt"] + 2e-9


def test_pseudo_l3_lifo_match():
    # level 0, size key 100: add t=1, add t=2, cancel t=3 → matches the t=2 add (LIFO); cancel t=4 → t=1
    level = np.array([0, 0, 0, 0]); key = np.array([100, 100, 100, 100])
    kind = np.array([1, 1, -1, -1], np.int8); t = np.array([1, 2, 3, 4]) * NS
    assert _match(level, key, kind, t, 60 * NS).tolist() == [-1, -1, 2 * NS, 1 * NS]
    # too old: an add 61 s earlier is not trusted
    assert _match(level[:2], key[:2], np.array([1, -1], np.int8), np.array([0, 61 * NS]), 60 * NS).tolist() == [-1, -1]


def test_cancel_triggers_alone_and_stale():
    from polymm.queue.analysis import apply_policy
    ev = _levels([(1 * NS, 0, 300, 300, -1), (2 * NS + 5, 0, -300, 0, -1)])
    # our ask at 0.52 joins behind 300; at t=3 the real best ask moves up to 0.53 (everyone at 0.52
    # left): we are alone; at t=6 a taker buys at 0.53 → through us
    book = _book([(0, 510, 520), (3 * NS, 510, 530)])
    fair = pl.DataFrame({"asset_id": "Y", "sec": list(range(0, 10)), "p_fair": [0.515] * 4 + [0.525] * 6})
    R = simulate(_probe(), ev, _trades([(6 * NS, -1, 530, 50)]), book, fair)
    r = R.row(0, named=True)
    assert r["t_alone"] == 3 * NS
    assert r["t_stale"] == 4 * NS                              # fair 0.525 > our ask 0.52 from second 4
    assert r["t_first_pess"] == 6 * NS                          # the passive order is picked off
    assert apply_policy(R, "alone", 128).row(0, named=True)["t_first_pess"] == -1
    assert apply_policy(R, "stale", 5000).row(0, named=True)["t_first_pess"] == 6 * NS   # cancel lands at 8 s: too late
    assert apply_policy(R, "stale", 1000).row(0, named=True)["t_first_pess"] == -1


def test_sweep_already_under_way_does_not_fill_us():
    # improve ask at 0.51 lands at t=2 s; a taker order that STARTED at 1.99 s (its first book
    # decrease) prints through 0.52 at 2.02 s: the exchange matched it before our order existed
    ev = _levels([(1 * NS, 0, 300, 300, -1)])
    tr = _trades([(2 * NS - 10_000_000, -1, 520, 40), (3 * NS, -1, 520, 25)])   # t = order start
    r = _run(ev, probe=_probe(pk=510), trades=tr, book=_book([(0, 500, 520)]))
    assert r["filled200_pess"] == pytest.approx(25) and r["t_first_pess"] == 3 * NS


def test_position_on_arrival():
    ev = _levels([(1 * NS, 0, 300, 300, -1)])
    assert _run(ev)["pos_arr"] == 0                                               # ask at the touch
    assert _run(ev, probe=_probe(pk=510), book=_book([(0, 500, 520)]))["pos_arr"] == -1   # improving


# ------------------------------------------------------------------------------------------------
# D-037: tables pooled from per-day sums equal the old all-at-once tables
# ------------------------------------------------------------------------------------------------
def _fake_probes(date: str, n: int, seed: int) -> pl.DataFrame:
    """Random probes with probes.parquet's columns. Fed markets reuse the same condition_id on
    every day, so their clusters span days (the case the pooled SE must merge)."""
    from polymm.queue.engine import MODELS
    rng = np.random.default_rng(seed)
    fam = rng.choice(["btc_15m", "btc_15m", "fed"], n)
    design = rng.choice(["grid", "grid", "sweep", "opening"], n)
    typ = np.where(design == "opening", "improve", rng.choice(["touch", "behind", "improve"], n))
    lat = np.where(design == "grid", 128, rng.choice([0, 50, 128, 300, 1000], n))
    cond = np.where(fam == "fed", np.char.add("fed", rng.integers(0, 4, n).astype(str)),
                    np.char.add(f"btc{date}_", rng.integers(0, 40, n).astype(str)))
    t_arr = rng.integers(0, 3_600, n) * NS
    t_hi = t_arr + rng.integers(5, 200, n) * NS
    d = {"pid": np.arange(n), "date": date, "family": fam, "condition_id": cond, "yes": np.char.add("Y", cond),
         "t_start_s": 0, "t_end_s": 10_000, "design": design, "type": typ, "s": rng.choice([1, -1], n), "pk": 500,
         "P": rng.uniform(0.1, 0.9, n), "lat_ms": lat, "t_dec": t_arr - lat * 1_000_000, "t_arr": t_arr, "t_hi": t_hi,
         "t_stop": np.minimum(t_hi, t_arr + rng.integers(1, 80, n) * NS),
         "stop": rng.choice(["horizon", "window_end", "left_behind", "rejected", "filled"], n),
         "t_alone": np.where(rng.random(n) < 0.4, t_arr + rng.integers(0, 60, n) * NS, -1),
         "t_stale": np.where(rng.random(n) < 0.4, t_arr + rng.integers(0, 60, n) * NS, -1),
         "pos_arr": rng.integers(-1, 2, n), "x0": rng.exponential(200, n), "spread_c": rng.integers(1, 8, n).astype(float),
         "imb_adv": rng.random(n), "q_touch": rng.exponential(300, n), "h_dec": np.where(rng.random(n) < 0.1, np.nan, rng.normal(0, 2, n)),
         "x0b": rng.choice(["0", "1-50", "50-200", "200-1k"], n), "qtb": rng.choice(["0", "1-50", "50-200", "200-1k", "1k-5k", ">5k"], n),
         "qpos": rng.choice(["0", "1-50", "50-200", None], n), "spread_b": rng.choice(["1c", "2c", "3-5c", ">5c"], n),
         "imb_b": rng.choice(["<0.2", "0.2-0.4", "0.4-0.6", ">=0.8", None], n),
         "minute": np.where(fam == "btc_15m", rng.integers(0, 15, n), -1), "rebate_c": rng.uniform(0, 0.3, n)}
    for m in MODELS:
        filled = rng.random(n) < 0.35
        d[f"t_first_{m}"] = np.where(filled, t_arr + rng.integers(0, 70, n) * NS, -1)
        d[f"t_pre_{m}"] = d[f"t_first_{m}"]
        d[f"through_{m}"] = rng.random(n) < 0.3
        for q in (5, 50, 200):
            d[f"filled{q}_{m}"] = np.where(filled, rng.uniform(0, q, n), 0.0)
        for c in ("h_fair", "M1_fair", "M5_fair", "M10_fair", "M30_fair", "M60_fair", "M_res"):
            d[f"{c}_{m}"] = np.where(filled & (rng.random(n) < 0.9), rng.normal(-0.5, 3, n), np.nan)
    P = pl.DataFrame(d, strict=False).with_columns(pl.col("s").cast(pl.Int8),
                                                   pl.when(pl.col("minute") >= 0).then(pl.col("minute")).otherwise(None).alias("minute"))
    return P.with_columns(pl.col(pl.Float64).fill_nan(None))


def _all_at_once(P: pl.DataFrame, dates: list[str]):
    """The pre-D-037 run_queue analysis, verbatim, on all rows at once."""
    from polymm.queue import analysis as A
    T, R, acc = {}, {}, {}
    def add(name, t, pol):
        if t is not None and t.height:
            acc.setdefault(name, []).append(t.with_columns(pl.lit(pol).alias("policy")))
    T["stop_mix"] = A.stop_mix(P)
    T["fill_model"], R["fill_model_coefs"] = A.fill_model(P, dates)
    R["x_star"], R["gate_ours"], R["intensity_fit"] = {}, {}, {}
    for pol in A.POLICIES:
        Pp = A.apply_policy(P, pol)
        grid = Pp.filter(pl.col("design") == "grid")
        btc = grid.filter(pl.col("family") == "btc_15m")
        add("fill_type", A.fill_prob(grid, ["family", "type"]), pol)
        add("fill_day", A.fill_prob(grid, ["family", "type", "date"], models=("pess", "matched"), Ts=(10, 60)), pol)
        add("fill_x", A.fill_prob(btc.filter(pl.col("type") == "touch"), ["qtb"], Ts=(1, 10, 60)), pol)
        add("fill_spread", A.fill_prob(btc, ["type", "spread_b"], models=("pess", "matched"), Ts=(10, 60)), pol)
        if pol == "passive":
            add("fill_imb", A.fill_prob(btc, ["type", "imb_b"], models=("matched",), Ts=(10, 60)), pol)
            add("fill_minute", A.fill_prob(btc.filter(pl.col("type") == "touch"), ["minute"], models=("matched",), Ts=(10, 60)), pol)
            for m in ("pess", "matched"):
                g, fit = A.intensity(grid, m)
                add("intensity", g, pol)
                R["intensity_fit"][m] = fit
        F = A.fills_long(grid)
        add("tox_type", A.toxicity(F, ["family", "model", "type"]), pol)
        tx = A.toxicity(F.filter((pl.col("family") == "btc_15m") & pl.col("qpos").is_not_null()), ["model", "qpos"])
        add("tox_x", A.back_of_queue_penalty(tx, ["model"]), pol)
        add("tox_through", A.toxicity(F.filter(pl.col("family") == "btc_15m").with_columns(
            pl.when(pl.col("through")).then(pl.lit("through")).otherwise(pl.lit("at our level")).alias("via")), ["model", "type", "via"]), pol)
        add("value_type", A.value(grid, ["family", "type"]), pol)
        add("value_type_norebate", A.value(grid, ["family", "type"], rebate=False), pol)
        vx = A.value(btc.filter(pl.col("type") == "touch"), ["family", "qtb"])
        add("value_x", vx, pol)
        R["x_star"][pol] = A.x_star(vx)
        add("value_spread", A.value(btc, ["type", "spread_b"], models=("pess", "matched")), pol)
        add("value_imb", A.value(btc, ["type", "imb_b"], models=("matched",)), pol)
        add("value_day", A.value(grid, ["family", "type", "date"], models=("pess", "matched")), pol)
        add("latency", A.latency(Pp.filter(pl.col("family") == "btc_15m")), pol)
        g, R["gate_ours"][pol] = A.gate_ours(Pp, dates[1:], min_clusters=2)
        add("gate_ours", g, pol)
        if pol == "passive":
            add("capacity", A.capacity(Pp), pol)
    for lc in A.CANCEL_LAT_MS:
        Pc = A.apply_policy(P.filter((pl.col("family") == "btc_15m") & (pl.col("design") == "grid")), "stale", lc)
        add("cancel_latency", A.value(Pc, ["type"], models=("pess", "matched")).with_columns(pl.lit(lc).alias("lc_ms")), "stale")
    for k, v in acc.items():
        T[k] = pl.concat(v, how="diagonal_relaxed")
    return T, R


def _same_table(a: pl.DataFrame, b: pl.DataFrame, name: str) -> None:
    assert sorted(a.columns) == sorted(b.columns), name
    # values: float columns and the counts; everything else (labels, buckets, T, τ, minute…) is a key
    num = [c for c in a.columns if a.schema[c].is_float() or c in ("n", "n_clusters", "fills", "placements", "len")]
    num = [c for c in num if c != "delta"]
    keys = [c for c in a.columns if c not in num]
    a, b = a.sort(keys, nulls_last=True), b.select(a.columns).sort(keys, nulls_last=True)
    assert a.height == b.height, name
    assert a.select(keys).equals(b.select(keys)), name
    for c in num:
        x, y = a[c].cast(pl.Float64).to_numpy(), b[c].cast(pl.Float64).to_numpy()
        assert np.array_equal(np.isnan(x), np.isnan(y)), (name, c)
        ok = ~np.isnan(x)
        assert np.allclose(x[ok], y[ok], rtol=1e-9, atol=1e-12), (name, c)


def test_pooled_sums_equal_all_at_once():
    from polymm.queue import pool as Q
    dates = ["2026-01-01", "2026-01-02", "2026-01-03"]
    days = {d: _fake_probes(d, 3000, i) for i, d in enumerate(dates)}
    P = pl.concat(days.values())
    old_T, old_R = _all_at_once(P, dates)
    # each day split into two "token batches" whose sums are merged, as build_day does
    sums = {}
    for d, Pd in days.items():
        parts = [Q.day_sums(Pd.slice(0, 1200)), Q.day_sums(Pd.slice(1200))]
        sums[d] = {k: Q.merge(k, pl.concat([p[k] for p in parts if k in p], how="diagonal_relaxed")) for k in set(parts[0]) | set(parts[1])}
    Q_gate = Q.A.gate_verdict
    Q.A.gate_verdict = lambda T, td, min_clusters=10: Q_gate(T, td, min_clusters=2)   # small fake days
    try:
        T, R = Q.pool(sums, dates)
    finally:
        Q.A.gate_verdict = Q_gate
    assert set(T) == set(old_T)
    for k in old_T:
        _same_table(old_T[k], T[k], k)
    assert R["x_star"] == old_R["x_star"] and R["gate_ours"] == old_R["gate_ours"]
    assert R["intensity_fit"] == old_R["intensity_fit"]
    for day, c in old_R["fill_model_coefs"].items():
        assert R["fill_model_coefs"][day] == pytest.approx(c, abs=2e-4)


def test_q0_checks_add_up_over_token_batches():
    from polymm.queue.events import add_pseudo_l3, check_parts, checks_from_parts
    rng = np.random.default_rng(1)
    rows = []
    for lv in range(30):
        L = 0.0
        for k in range(200):
            r = float(rng.choice([100, -100, 50, -50, 0])) if L > 100 else 100.0
            c = float(rng.choice([0, 0, 0, 20]))
            Lb, L = L, max(L + r - c, 0.0)
            rows.append({"level": lv, "yes": f"Y{lv // 10}", "t": k * NS + lv, "cons": c, "res": r, "L": L, "Lb": Lb})
    el = add_pseudo_l3(pl.DataFrame(rows))
    tr = pl.DataFrame({"yes": ["Y0", "Y1", "Y2"], "v": [10.0, 20.0, 30.0]})
    whole = checks_from_parts([check_parts(el, tr)])
    parts = [check_parts(el.filter(pl.col("yes") == y), tr.filter(pl.col("yes") == y)) for y in ("Y0", "Y1", "Y2")]
    assert checks_from_parts(parts) == whole
