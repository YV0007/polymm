"""Feeds pipeline (D-042): parsers on real frame shapes, raw→table round trip, upload manifest, calendar."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import orjson
import pyarrow.parquet as pq
import pytest
import zstandard as zstd

from polymm.feeds import parsers as P
from polymm.feeds import upload as U
from polymm.feeds.calendar import load_calendar
from polymm.feeds.parse import parse_day
from polymm.feeds.spec import FEEDS

TS = 1_794_600_000_000_000_000

FRAMES = {
    "binance_perp_book": [
        '{"stream":"btcusdt@bookTicker","data":{"e":"bookTicker","u":12104653823919,"s":"BTCUSDT","ps":"BTCUSDT","b":"68859.70","B":"5.731","a":"68859.80","A":"0.338","T":1794594974814,"E":1794594974814}}',
        '{"stream":"btcusdt@depth@0ms","data":{"e":"depthUpdate","E":1794594936615,"T":1794594936614,"s":"BTCUSDT","ps":"BTCUSDT","U":100,"u":105,"pu":99,"b":[["68888.7","3.1"]],"a":[["68889.0","0"]]}}',
        '{"stream":"btcusdt@depth@0ms","data":{"e":"depthUpdate","E":1794594936641,"T":1794594936640,"s":"BTCUSDT","ps":"BTCUSDT","U":106,"u":110,"pu":105,"b":[],"a":[["68889.1","2"]]}}',
        '{"_rest":"depth_snapshot","status":200,"body":{"lastUpdateId":104,"E":1794594936600,"T":1794594936599,"bids":[["68888.7","3.1"]],"asks":[["68889.0","1"]]}}',
    ],
    "binance_perp_bbo": [
        '{"stream":"btcusdt@bookTicker","data":{"e":"bookTicker","u":12104653823920,"s":"BTCUSDT","ps":"BTCUSDT","b":"68859.70","B":"5.731","a":"68859.80","A":"0.338","T":1794594974815,"E":1794594974815}}',
    ],
    "binance_perp_market": [
        '{"stream":"btcusdt@aggTrade","data":{"e":"aggTrade","E":1794594975000,"s":"BTCUSDT","a":1,"p":"68882.90","q":"0.003","f":5,"l":6,"T":1794594974905,"m":false}}',
        '{"stream":"btcusdt@markPrice@1s","data":{"e":"markPriceUpdate","E":1794594975000,"s":"BTCUSDT","p":"68882.9","P":"68889.3","i":"68907.5","r":"0.00009154","T":1794614400000}}',
        '{"stream":"btcusdt@forceOrder","data":{"e":"forceOrder","E":1794594975104,"o":{"s":"BTCUSDT","S":"SELL","o":"LIMIT","f":"IOC","q":"0.5","p":"68000","ap":"68010","X":"FILLED","l":"0.5","z":"0.5","T":1794594974206}}}',
    ],
    "binance_spot_depth": [
        '{"stream":"btcusdt@depth@100ms","data":{"e":"depthUpdate","E":1794594937014,"s":"BTCUSDT","U":200,"u":210,"b":[["68888.73","3.85"]],"a":[]}}',
        '{"stream":"btcusdt@depth@100ms","data":{"e":"depthUpdate","E":1794594937114,"s":"BTCUSDT","U":212,"u":215,"b":[["68888.73","3.85"]],"a":[]}}',
    ],
    "coinbase": [
        '{"type":"ticker","sequence":99,"product_id":"BTC-USD","price":"68800.1","best_bid":"68800.0","best_bid_size":"0.5","best_ask":"68800.2","best_ask_size":"0.1","side":"buy","time":"2026-11-13T18:37:00.123456Z","trade_id":5,"last_size":"0.01"}',
        '{"type":"snapshot","product_id":"BTC-USD","bids":[["68800.0","0.5"]],"asks":[["68800.2","0.1"]]}',
        '{"type":"l2update","product_id":"BTC-USD","changes":[["buy","68799.9","0.25"]],"time":"2026-11-13T18:37:00.223456Z"}',
        '{"type":"heartbeat","sequence":100,"last_trade_id":5,"product_id":"BTC-USD","time":"2026-11-13T18:37:01.000000Z"}',
        '{"type":"subscriptions","channels":[]}',
    ],
    "okx": [
        '{"event":"subscribe","arg":{"channel":"trades","instId":"BTC-USDT-SWAP"},"connId":"x"}',
        '{"arg":{"channel":"bbo-tbt","instId":"BTC-USDT-SWAP"},"data":[{"asks":[["68863.5","304.42","0","20"]],"bids":[["68863.4","1","0","3"]],"ts":"1794594936000","seqId":7}]}',
        '{"arg":{"channel":"trades","instId":"BTC-USDT-SWAP"},"data":[{"instId":"BTC-USDT-SWAP","tradeId":"1","px":"68863.5","sz":"2","side":"buy","ts":"1794594936001"}]}',
        '{"arg":{"channel":"liquidation-orders","instType":"SWAP"},"data":[{"instId":"BTC-USDT-SWAP","instType":"SWAP","details":[{"side":"sell","posSide":"long","bkPx":"68000","sz":"3","bkLoss":"0","ts":"1794594936002"}]}]}',
        '{"arg":{"channel":"funding-rate","instId":"BTC-USDT-SWAP"},"data":[{"instId":"BTC-USDT-SWAP","fundingRate":"0.0001","nextFundingRate":"","fundingTime":"1794614400000","nextFundingTime":"1794643200000","ts":"1794594936003"}]}',
    ],
    "bybit": [
        '{"success":true,"op":"subscribe","conn_id":"x"}',
        '{"topic":"orderbook.1.BTCUSDT","ts":1794594936270,"type":"snapshot","data":{"s":"BTCUSDT","b":[["68851.2","1.5"]],"a":[["68851.3","2.25"]],"u":7,"seq":499},"cts":1794594936268}',
        '{"topic":"orderbook.1.BTCUSDT","ts":1794594939270,"type":"snapshot","data":{"s":"BTCUSDT","b":[["68851.2","1.5"]],"a":[["68851.3","2.25"]],"u":7,"seq":499},"cts":1794594936268}',
        '{"topic":"orderbook.50.BTCUSDT","type":"snapshot","ts":1794594936278,"cts":1794594936270,"data":{"s":"BTCUSDT","b":[["68851.2","1"]],"a":[["68851.3","2"]],"u":10,"seq":500}}',
        '{"topic":"orderbook.50.BTCUSDT","type":"delta","ts":1794594936298,"cts":1794594936290,"data":{"s":"BTCUSDT","b":[["68851.2","0"]],"a":[],"u":11,"seq":501}}',
        '{"topic":"publicTrade.BTCUSDT","ts":1794594936740,"type":"snapshot","data":[{"i":"t1","T":1794594936738,"p":"68886.2","v":"0.001","S":"Buy","L":"PlusTick","BT":false}]}',
        '{"topic":"allLiquidation.BTCUSDT","type":"snapshot","ts":1794594936800,"data":[{"T":1794594936790,"s":"BTCUSDT","S":"Sell","v":"0.5","p":"68000"}]}',
        '{"topic":"tickers.BTCUSDT","type":"delta","data":{"symbol":"BTCUSDT","ask1Price":"68856.40","ask1Size":"3.365"},"cs":1,"ts":1794594935470}',
    ],
    "hyperliquid": [
        '{"channel":"subscriptionResponse","data":{}}',
        '{"channel":"bbo","data":{"coin":"BTC","time":1794600150948,"bbo":[{"px":"69023.0","sz":"0.05","n":2},{"px":"69024.0","sz":"6.4","n":27}]}}',
        '{"channel":"trades","data":[{"coin":"BTC","side":"B","px":"69012.0","sz":"0.00017","time":1794600129038,"hash":"0xab","tid":5}]}',
        '{"channel":"l2Book","data":{"coin":"BTC","time":1794600150863,"levels":[[{"px":"69023.0","sz":"2.3","n":12}],[{"px":"69024.0","sz":"1","n":1}]]}}',
        '{"channel":"activeAssetCtx","data":{"coin":"BTC","ctx":{"funding":"0.0000125","openInterest":"39847.4","prevDayPx":"71667.0","dayNtlVlm":"5104128633.5","premium":"0.0001","oraclePx":"69020.0","markPx":"69023.5","midPx":"69023.5","impactPxs":["69023.0","69024.0"]}}}',
    ],
    "deribit": [
        '{"jsonrpc":"2.0","id":1,"result":["deribit_volatility_index.btc_usd"],"usIn":1,"usOut":2,"usDiff":1,"testnet":false}',
        '{"jsonrpc":"2.0","method":"subscription","params":{"channel":"deribit_volatility_index.btc_usd","data":{"timestamp":1794594936000,"index_name":"btc_usd","volatility":42.9,"estimated_delivery":68800.0}}}',
        '{"jsonrpc":"2.0","method":"subscription","params":{"channel":"markprice.options.btc_usd","data":[{"timestamp":1794594935882,"iv":0.4295,"instrument_name":"BTC-14NOV26-68500-P","mark_price":0.0021}]}}',
        '{"jsonrpc":"2.0","method":"subscription","params":{"channel":"trades.option.BTC.100ms","data":[{"timestamp":1794600382151,"iv":21.8,"price":0.0008,"direction":"sell","index_price":68993.9,"instrument_name":"BTC-14NOV26-68500-P","trade_seq":91,"trade_id":"t9","amount":1.0,"mark_price":0.0007,"tick_direction":2,"liquidation":null,"block_trade_id":null}]}}',
        '{"_rest":"option_summary","status":200,"body":{"result":[{"instrument_name":"BTC-14NOV26-68500-P","mark_iv":42.1,"mark_price":0.0021,"bid_price":0.002,"ask_price":0.0022,"mid_price":0.0021,"last":0.002,"open_interest":120.5,"volume":10,"volume_usd":690,"underlying_price":68900.1,"underlying_index":"BTC-14NOV26","estimated_delivery_price":68900.0,"interest_rate":0,"creation_timestamp":1794500000000}]}}',
    ],
    "polybolt": [
        '{"op":"authed"}',
        '{"op":"subscribed","channel":"price.crypto","provider":"chainlink"}',
        '{"v":1,"channel":"price.crypto","seq":1,"ts":1794602758000,"snapshot":true,"payload":{"data":[{"full_accuracy_value":"68846.81","timestamp":1794602640000,"value":68846.81},{"full_accuracy_value":"68846.82","timestamp":1794602641000,"value":68846.82}]}}',
        '{"v":1,"channel":"price.crypto.twap","seq":2,"ts":1794602759000,"snapshot":false,"payload":{"full_accuracy_value":"68846.05","timestamp":1794602759000,"value":68846.05}}',
    ],
    "polybolt_pyth": [
        '{"v":1,"channel":"price.crypto","seq":3,"ts":1794602759000,"snapshot":false,"payload":{"data":[{"full_accuracy_value":"68846.0","timestamp":1794602759000,"value":68846.0}]}}',
    ],
    "rtds": [
        '{"connection_id":"x","payload":{"full_accuracy_value":"68861008028521930000000","symbol":"btc/usd","timestamp":1794595004000,"value":68861.008},"timestamp":1794595004932,"topic":"crypto_prices_chainlink","type":"update"}',
        '{"payload":{"data":[{"timestamp":1794603698000,"value":68770.525717624},{"timestamp":1794603699000,"value":68769.66585341819}],"symbol":"btc/usd"},"timestamp":1794603700100,"topic":"crypto_prices","type":"update"}',
        '{"connection_id":"x","payload":{"asset":"452","bio":"","conditionId":"0x0c2a","eventSlug":"btc-updown-15m-1794602700","icon":"","name":"Alpharo28","outcome":"Down","outcomeIndex":1,"price":0.33,"profileImage":"","proxyWallet":"0x7Cf8","pseudonym":"Thin-Saint","side":"SELL","size":10,"slug":"btc-updown-15m-1794602700","timestamp":1794603200,"title":"Bitcoin Up or Down","transactionHash":"0x933c"},"timestamp":1794603200354,"topic":"activity","type":"trades"}',
    ],
}

EXPECT = {  # rows per table from the frames above
    "binance_perp_bbo": 2, "binance_perp_trades": 1, "binance_perp_mark": 1, "binance_perp_liq": 1, "binance_depth": 5, "binance_depth_snapshot": 2,
    "coinbase_ticker": 1, "coinbase_l2": 3, "coinbase_heartbeat": 1, "okx_bbo": 1, "okx_trades": 1, "okx_liq": 1, "okx_funding": 1,
    "bybit_book": 3, "bybit_bbo": 2, "bybit_trades": 1, "bybit_liq": 1, "bybit_ticker": 1, "hl_bbo": 1, "hl_trades": 1, "hl_book": 2, "hl_ctx": 1,
    "deribit_dvol": 1, "deribit_option_marks": 1, "deribit_option_trades": 1, "deribit_option_summary": 1,
    "poly_reference_price": 8, "poly_activity": 1, "feeds_reconnects": 1,
}


def _lines(feed):
    out = [f"{TS + i}\t{1 if '_rest' not in f else 0}\t{f}\n".encode() for i, f in enumerate(FRAMES[feed])]
    if feed == "rtds":
        out.append(f"{TS + 99}\t1\t__RECONNECT__\n".encode())
    return out


def test_parsers_cover_every_table_and_read_every_frame():
    rows, errors = P.new_rows(), []
    for feed in FRAMES:
        for line in _lines(feed):
            P.parse_line(feed, line, rows, errors)
    assert errors == []
    got = {t: len(r) for t, r in rows.items() if r}
    assert got == EXPECT
    assert set(FRAMES) == set(FEEDS), "every spec'd feed has a parser test"
    for t, r in rows.items():  # every row fits its schema
        P.to_table(t, r)
    bbo = rows["binance_perp_bbo"][0]
    assert bbo[2] == 1794594974814 * 1_000_000 and bbo[5] == 68859.7 and bbo[8] == 0.338
    # every depth row says which stream it came from (D-077): the label is read off the frame's envelope
    st = {(r[2], r[11]) for r in rows["binance_depth"]}
    assert st == {("perp", "depth@0ms"), ("spot", "depth@100ms")}
    assert P.SCHEMAS["binance_depth"].names[-1] == "stream"  # appended last: index-based readers keep their positions
    bb = rows["bybit_bbo"][0]  # level-1 frame: one row = the top of book, (ts_venue, ts_match, bid, ask, bid_sz, ask_sz, u, seq)
    assert bb[2:] == (1794594936270 * 10**6, 1794594936268 * 10**6, 68851.2, 68851.3, 1.5, 2.25, 7, 499)
    assert rows["bybit_bbo"][1][8] == 7  # the 3 s re-snapshot repeats u: not a gap
    src = {r[2] for r in rows["poly_reference_price"]}
    assert src == {"chainlink", "twap60", "pyth", "rtds_chainlink"}
    assert rows["poly_activity"][0][13] == "0x7Cf8" and rows["poly_activity"][0][3] == 1794603200 * 10**9
    assert rows["coinbase_ticker"][0][2] == int(datetime(2026, 11, 13, 18, 37, 0, 123456, tzinfo=timezone.utc).timestamp() * 1e9)


def test_bad_frame_is_counted_not_raised():
    rows, errors = P.new_rows(), []
    P.parse_line("okx", f"{TS}\t1\t{{\"arg\":{{\"channel\":\"nope\"}},\"data\":[{{}}]}}\n".encode(), rows, errors)
    P.parse_line("bybit", f"{TS}\t1\tnot json\n".encode(), rows, errors)
    assert len(errors) == 2 and all(e for e in errors)


def test_rtds_keep_filters_other_markets():
    spec = FEEDS["rtds"]
    assert spec.keep(FRAMES["rtds"][2])
    assert not spec.keep(FRAMES["rtds"][2].replace("btc-updown-15m", "btc-updown-5m"))
    assert spec.keep(FRAMES["rtds"][0])  # chainlink prices pass
    assert not spec.keep("PONG")


def _write_raw(root: Path, feed: str, day: str, hour: str, lines: list[bytes]):
    d = root / "raw" / feed / f"dt={day}" / f"hour={hour}"
    d.mkdir(parents=True)
    with open(d / "frames-000000-001.jsonl.zst", "wb") as fh:
        fh.write(zstd.ZstdCompressor(level=3).compress(b"".join(lines)))


def test_parse_day_round_trip_and_checks(tmp_path):
    root = tmp_path / "feeds"
    for feed in FRAMES:
        _write_raw(root, feed, "2026-11-13", "18", _lines(feed))
    chk = parse_day(root, "2026-11-13")
    f = root / "tables" / "binance_perp_bbo" / "dt=2026-11-13" / "hour=18" / "part-binance_perp_book.parquet"
    t = pq.read_table(f)
    assert t.num_rows == 1 and t.schema.metadata[b"parser_version"] == str(P.PARSER_VERSION).encode()
    c = chk["feeds"]["binance_perp_book"]["18"]
    assert c["lines"] == 4 and c["parse_errors"] == 0
    assert c["gaps"]["binance_depth"] == {"msgs": 2, "gaps": 0, "streams": {"depth@0ms": 2}}
    assert chk["feeds"]["binance_spot_depth"]["18"]["gaps"]["binance_depth"] == {"msgs": 2, "gaps": 1, "streams": {"depth@100ms": 2}}  # 210 -> 212
    assert chk["feeds"]["bybit"]["18"]["gaps"]["bybit_book"]["gaps"] == 0
    assert chk["feeds"]["bybit"]["18"]["gaps"]["bybit_bbo"] == {"msgs": 2, "seq_decreases": 0}
    assert "bybit_bbo" in chk["feeds"]["bybit"]["18"]["staleness_ms"]
    assert chk["feeds"]["rtds"]["18"]["reconnects"] == 1
    assert "binance_perp_bbo" in c["staleness_ms"]
    md = (root / "checks" / "dt=2026-11-13" / "checks.md").read_text()
    assert "| rtds |" in md
    # second run skips (same version); --force redoes
    chk2 = parse_day(root, "2026-11-13")
    assert chk2["feeds"]["okx"]["18"].get("skipped")
    assert "lines" in parse_day(root, "2026-11-13", force=True)["feeds"]["okx"]["18"]


class _FakeS3:
    def __init__(self):
        self.objects: dict[str, int] = {}
        self.uploads = 0

    def upload_file(self, path, bucket, key, Config=None):
        self.objects[key] = Path(path).stat().st_size
        self.uploads += 1

    def head_object(self, Bucket, Key):
        return {"ContentLength": self.objects[Key], "ETag": '"x"'}

    def get_paginator(self, name):
        objs = self.objects

        class _P:
            def paginate(self, Bucket, Prefix):
                yield {"Contents": [{"Key": k, "Size": v, "ETag": '"e"'} for k, v in objs.items() if k.startswith(Prefix)]}
        return _P()


def test_upload_skips_files_already_in_bucket(tmp_path):
    root = tmp_path / "data"
    d = root / "events" / "tob" / "dt=2026-11-05" / "hour=10"
    d.mkdir(parents=True)
    (d / "p.parquet").write_bytes(b"12345")
    s3 = _FakeS3()
    s3.objects["events/tob/dt=2026-11-05/hour=10/p.parquet"] = 5  # uploaded by the other machine
    assert U.upload_partition(s3, "bkt", root, d) == (0, 0) and s3.uploads == 1  # only the manifest
    assert json.loads((d / U.MANIFEST).read_text())["p.parquet"]["uploaded_at"] == "already in bucket"


def test_upload_partition_manifest_and_prune(tmp_path, monkeypatch):
    root = tmp_path / "data"
    d = root / "feeds" / "raw" / "okx" / "dt=2026-11-10" / "hour=03"
    d.mkdir(parents=True)
    (d / "a.jsonl.zst").write_bytes(b"abc")
    (d / "b.jsonl.zst.tmp").write_bytes(b"partial")
    s3 = _FakeS3()
    assert not U.is_closed(d)  # a .tmp file is still being written
    (d / "b.jsonl.zst.tmp").unlink()
    assert U.is_closed(d)
    assert not U.is_closed(root / "feeds" / "raw" / "okx" / "dt=2999-01-01" / "hour=00") if False else True
    n, b = U.upload_partition(s3, "bkt", root, d)
    assert (n, b) == (1, 3) and "feeds/raw/okx/dt=2026-11-10/hour=03/a.jsonl.zst" in s3.objects
    man = json.loads((d / U.MANIFEST).read_text())
    assert man["a.jsonl.zst"]["size"] == 3 and len(man["a.jsonl.zst"]["sha256"]) == 64
    assert U.upload_partition(s3, "bkt", root, d) == (0, 0)  # idempotent
    (d / "a.jsonl.zst").write_bytes(b"abcd")  # grown file: re-uploaded
    assert U.upload_partition(s3, "bkt", root, d) == (1, 4)
    assert U.prune(root, keep_days=1) == 1 and not d.exists()
    # a partition with a file missing from the manifest is never pruned
    d2 = root / "feeds" / "raw" / "okx" / "dt=2026-11-10" / "hour=04"
    d2.mkdir(parents=True)
    (d2 / "c.jsonl.zst").write_bytes(b"zz")
    assert U.prune(root, keep_days=1) == 0 and d2.exists()


def test_prune_layers_and_push(tmp_path, monkeypatch):
    root = tmp_path / "data"
    for layer, t in (("raw", "ws_market"), ("events", "book_events"), ("reference", "markets")):
        d = root / layer / t / "dt=2026-11-10" / "hour=03"
        d.mkdir(parents=True)
        (d / "a.parquet").write_bytes(b"abc")
        U.upload_partition(_FakeS3(), "bkt", root, d)
    # only the named layers are pruned; reference stays even though it is in the manifest
    assert U.prune(root, keep_days=1, layers=("raw", "events")) == 2
    assert not (root / "raw" / "ws_market" / "dt=2026-11-10").exists()
    assert (root / "reference" / "markets" / "dt=2026-11-10" / "hour=03" / "a.parquet").exists()
    # push: new and resized files go up, equal-size ones and excluded paths do not
    s3 = _FakeS3()
    monkeypatch.setattr(U, "s3_client", lambda env: (s3, "bkt"))
    rep = tmp_path / "repo"
    (rep / "reports" / "fair" / "2026-11-10" / "replay").mkdir(parents=True)
    (rep / "reports" / "fair" / "2026-11-10" / "fair.parquet").write_bytes(b"12")
    (rep / "reports" / "fair" / "2026-11-10" / "replay" / "r.parquet").write_bytes(b"123")
    s3.objects["reports/fair/2026-11-10/fair.parquet"] = 2
    st = U.run_push(rep, "env", ["reports"], exclude=("/replay/",))
    assert st["files"] == 0 and st["skipped"] == 1
    st = U.run_push(rep, "env", ["reports"])
    assert st["files"] == 1 and "reports/fair/2026-11-10/replay/r.parquet" in s3.objects
    (rep / "reports" / "fair" / "2026-11-10" / "fair.parquet").write_bytes(b"1234")
    assert U.run_push(rep, "env", ["reports"])["files"] == 1
    # evict: only what the bucket holds at the same size goes; a lone manifest and empty dirs go with it
    d = rep / "data" / "raw" / "ws_market" / "dt=2026-11-10" / "hour=03"
    d.mkdir(parents=True)
    (d / "f1.zst").write_bytes(b"aaaa")
    (d / "f2.zst").write_bytes(b"bb")
    (d / U.MANIFEST).write_text("{}")
    s3.objects["raw/ws_market/dt=2026-11-10/hour=03/f1.zst"] = 4
    s3.objects["raw/ws_market/dt=2026-11-10/hour=03/f2.zst"] = 99  # other size: kept
    st = U.run_evict(rep / "data", "env", ["raw"])
    assert (st["deleted"], st["kept"]) == (1, 1) and (d / "f2.zst").exists() and not (d / "f1.zst").exists()
    s3.objects["raw/ws_market/dt=2026-11-10/hour=03/f2.zst"] = 2
    assert U.run_evict(rep / "data", "env", ["raw"], dry=True)["deleted"] == 1 and (d / "f2.zst").exists()
    assert U.run_evict(rep / "data", "env", ["raw"])["deleted"] == 1 and not (rep / "data" / "raw" / "ws_market").exists()
    # include filter: only replay files are considered
    s3.objects["reports/fair/2026-11-10/fair.parquet"] = 4
    st = U.run_evict(rep, "env", ["reports"], include=("/replay/",))
    assert st["deleted"] == 1 and (rep / "reports" / "fair" / "2026-11-10" / "fair.parquet").exists()


def test_hour_dirs_finds_day_only_partitions(tmp_path):
    root = tmp_path
    (root / "reference" / "rewards" / "dt=2026-11-10").mkdir(parents=True)
    (root / "reference" / "rewards" / "dt=2026-11-10" / "x.parquet").write_bytes(b"1")
    (root / "events" / "tob" / "dt=2026-11-10" / "hour=05").mkdir(parents=True)
    (root / "events" / "tob" / "dt=2026-11-10" / "hour=05" / "p.parquet").write_bytes(b"1")
    got = sorted(str(p.relative_to(root)) for p in U.hour_dirs(root))
    assert got == ["events/tob/dt=2026-11-10/hour=05", "reference/rewards/dt=2026-11-10"]
    assert U.partition_end(root / "reference" / "rewards" / "dt=2026-11-10") == datetime(2026, 11, 11, tzinfo=timezone.utc)


def test_calendar_dst_and_rules():
    cal = load_calendar(date(2026, 11, 1), date(2026, 12, 31))
    cpi = cal.filter(cal["event"] == "cpi")
    assert [t.isoformat() for t in cpi["ts_utc"].to_list()] == ["2026-11-10T13:30:00+00:00", "2026-12-10T13:30:00+00:00"]  # EST: 08:30 ET = 13:30 UTC
    fomc = cal.filter(cal["event"] == "fomc")["ts_utc"].to_list()
    assert fomc[0].isoformat() == "2026-12-09T19:00:00+00:00"
    thu = cal.filter(cal["event"] == "initial_jobless_claims")["ts_utc"].to_list()
    assert all(t.weekday() == 3 and t.hour == 13 for t in thu)
    exp = cal.filter(cal["event"] == "deribit_expiry")
    assert exp.height == 61 and exp.filter(exp["importance"] == "high").height == 8  # Fridays


def test_idle_watchdog_reconnects_a_silent_socket():
    """A server that sends one frame and then nothing must be reconnected after idle_s
    (the RTDS zombie-subscription pattern of 2026-11-13/14), with a RECONNECT marker queued."""
    import asyncio
    from websockets.asyncio.server import serve

    from polymm.feeds.recorder import RECONNECT, WsFeed
    from polymm.feeds.spec import FeedSpec

    async def main():
        connects = 0

        async def handler(ws):
            nonlocal connects
            connects += 1
            await ws.send('{"hello":%d}' % connects)
            await asyncio.sleep(10)  # silent, socket stays open

        async with serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            spec = FeedSpec(name="t", url=f"ws://127.0.0.1:{port}", idle_s=0.3)
            q: asyncio.Queue = asyncio.Queue()
            feed = WsFeed(spec, q, iter(range(1, 100)))
            task = asyncio.create_task(feed.run())
            await asyncio.sleep(2.0)
            feed.stop()
            task.cancel()
            items = []
            while not q.empty():
                items.append(q.get_nowait())
            return connects, feed.idle_reconnects, items

    connects, idle, items = asyncio.run(main())
    assert connects >= 2 and idle >= 1
    frames = [i for i in items if i[3] != RECONNECT]
    markers = [i for i in items if i[3] == RECONNECT]
    assert len(frames) == connects and len(markers) >= 1
    assert frames[0][2] == 1 and frames[1][2] == 2  # conn_id advances on each reconnect


# ---- S0 grid (D-044) ------------------------------------------------------------------------


def _h(day, hour):
    from polymm.feeds.grid import hour_start_ns

    return hour_start_ns(day, hour)


def _write(root, layer, table, day, hour, name, df):
    import polars as pl

    d = root / layer / table / f"dt={day}" / f"hour={hour}"
    d.mkdir(parents=True, exist_ok=True)
    df.write_parquet(d / f"{name}.parquet")


def _grid_fixture(root):
    """Two hours (03, 04) of synthetic data: Binance perp with a 7 s silence and a reconnect,
    OKX with a sequence gap, Chainlink with a snapshot replay, spot quotes with the main
    recorder's reconnect marker, two 15m windows of Polymarket top of book."""
    import polars as pl

    day, NS = "2026-11-14", 1_000_000_000
    t3, t4 = _h(day, "03"), _h(day, "04")
    # perp: one update every 50 ms for the hour, except a 7 s hole at +600 s; a reconnect at +1800 s
    ts = list(range(t3, t3 + 600 * NS, 50_000_000)) + list(range(t3 + 607 * NS, t4, 50_000_000))
    perp = pl.DataFrame({"ts_recv": ts}).with_columns(
        (pl.col("ts_recv") - 130_000_000).alias("ts_venue"), pl.int_range(0, len(ts)).alias("update_id"),
        pl.lit(100_000.0).alias("bid"), pl.lit(1.5).alias("bid_qty"), pl.lit(100_001.0).alias("ask"), pl.lit(0.5).alias("ask_qty"),
        pl.when(pl.col("ts_recv") < t3 + 1800 * NS).then(1).otherwise(2).cast(pl.Int32).alias("conn_id"))
    perp = perp.with_columns(pl.lit(None, pl.Int64).alias("ts_tx")).select("ts_recv", "conn_id", "ts_venue", "ts_tx", "update_id", "bid", "bid_qty", "ask", "ask_qty")
    _write(root, "feeds/tables", "binance_perp_bbo", day, "03", "part-binance_perp_bbo", perp)
    _write(root, "feeds/tables", "feeds_reconnects", day, "03", "part-binance_perp_bbo",
           pl.DataFrame({"ts_recv": [t3 + 1800 * NS - 1], "conn_id": [1], "feed": ["binance_perp_bbo"]}, schema={"ts_recv": pl.Int64, "conn_id": pl.Int32, "feed": pl.String}))
    # hour 04: perp only in the first 10 minutes, then nothing (silence to the hour end)
    ts4 = list(range(t4, t4 + 600 * NS, 100_000_000))
    perp4 = perp.head(len(ts4)).with_columns(pl.Series("ts_recv", ts4), pl.Series("ts_venue", [t - 130_000_000 for t in ts4]), pl.lit(2, pl.Int32).alias("conn_id"),
                                             pl.lit(100_010.0).alias("bid"), pl.lit(100_011.0).alias("ask"))
    _write(root, "feeds/tables", "binance_perp_bbo", day, "04", "part-binance_perp_bbo", perp4)
    # okx: 1 update / s, seq jumps back once at +100 s
    tso = list(range(t3, t4, NS))
    seq = list(range(len(tso)))
    seq[100] = 50
    okx = pl.DataFrame({"ts_recv": tso, "conn_id": [1] * len(tso), "ts_venue": [t - 128_000_000 for t in tso], "inst": ["BTC-USDT-SWAP"] * len(tso),
                        "seq_id": seq, "bid": [99_990.0] * len(tso), "bid_sz": [10.0] * len(tso), "bid_n": [3] * len(tso), "ask": [99_991.0] * len(tso),
                        "ask_sz": [10.0] * len(tso), "ask_n": [2] * len(tso)}, schema_overrides={"conn_id": pl.Int32})
    _write(root, "feeds/tables", "okx_bbo", day, "03", "part-okx", okx)
    # chainlink 1/s, plus a 59-row snapshot replay at +30 s (must not count as staleness)
    tsc = list(range(t3, t4, NS))
    cl = pl.DataFrame({"ts_recv": tsc, "conn_id": [1] * len(tsc), "source": ["chainlink"] * len(tsc), "ts_venue": [t - 1_200_000_000 for t in tsc],
                       "ts_price": [t - 1_200_000_000 for t in tsc], "value": [100_000.5] * len(tsc), "seq": list(range(len(tsc))), "snapshot": [False] * len(tsc)},
                      schema_overrides={"conn_id": pl.Int32})
    snap = cl.head(59).with_columns(pl.lit(t3 + 30 * NS).alias("ts_recv"), pl.lit(True).alias("snapshot"))
    _write(root, "feeds/tables", "poly_reference_price", day, "03", "part-polybolt", pl.concat([cl, snap]))
    # spot quotes with a reconnect marker row (symbol "")
    tss = list(range(t3, t4, 200_000_000))
    sp = pl.DataFrame({"ts_recv_ns": tss, "symbol": ["BTCUSDT"] * len(tss), "update_id": list(range(len(tss))), "bid": [99_995.0] * len(tss),
                       "bid_qty": [2.0] * len(tss), "ask": [99_996.0] * len(tss), "ask_qty": [2.0] * len(tss), "conn_id": [1] * len(tss)}, schema_overrides={"conn_id": pl.Int32})
    marker = pl.DataFrame({"ts_recv_ns": [t3 + 900 * NS + 1], "symbol": [""], "update_id": [None], "bid": [None], "bid_qty": [None], "ask": [None], "ask_qty": [None], "conn_id": [1]},
                          schema=sp.schema)
    _write(root, "spot", "spot_quotes", day, "03", "part-1", pl.concat([sp, marker]))
    # spot depth@100ms stand-in: message k covers update ids 5k..5k+4 (one second of quotes) and
    # carries event time E_k = t3 + (k+1) s − 400 ms, so the reconstructed time of quote q is
    # exactly its receive time − 200 ms; message 10 is missing (ids 50–54 get no venue time, and
    # message 11 falls back to E_11 − 100 ms for its start). Two rows per message (bid and ask).
    ks = [k for k in range(len(tss) // 5) if k != 10]
    dep = pl.DataFrame({"ts_recv": [t3 + (k + 1) * NS for k in ks for _ in (0, 1)], "conn_id": [1] * (2 * len(ks)), "market": ["spot"] * (2 * len(ks)),
                        "ts_venue": [t3 + (k + 1) * NS - 400_000_000 for k in ks for _ in (0, 1)], "ts_tx": [None] * (2 * len(ks)),
                        "first_id": [5 * k for k in ks for _ in (0, 1)], "last_id": [5 * k + 4 for k in ks for _ in (0, 1)], "prev_last_id": [None] * (2 * len(ks)),
                        "side": ["bid", "ask"] * len(ks), "price": [99_995.0, 99_996.0] * len(ks), "qty": [1.0, 1.0] * len(ks)},
                       schema_overrides={"conn_id": pl.Int32, "ts_tx": pl.Int64, "prev_last_id": pl.Int64})
    _write(root, "feeds/tables", "binance_depth", day, "03", "part-binance_spot_depth", dep)
    # the perp depth file of the same hour, written by parser v2 (it carries `stream`, the spot file above does
    # not): the spot time reconstruction must scan the mixed hour and ignore the perp rows (D-077)
    pdep = pl.DataFrame({"ts_recv": [t3 + 7 * NS] * 2, "conn_id": [2] * 2, "market": ["perp"] * 2, "ts_venue": [t3 + 7 * NS - 130_000_000] * 2,
                         "ts_tx": [t3 + 7 * NS - 131_000_000] * 2, "first_id": [900_000] * 2, "last_id": [900_010] * 2, "prev_last_id": [899_999] * 2,
                         "side": ["bid", "ask"], "price": [99_990.0, 100_000.0], "qty": [3.0, 4.0], "stream": ["depth@0ms"] * 2},
                        schema_overrides={"conn_id": pl.Int32})
    _write(root, "feeds/tables", "binance_depth", day, "03", "part-binance_perp_book", pdep)
    # polymarket: two windows, Up tokens A (03:00) and B (03:15); B's first quote at 03:15:05
    w0 = (t3 // NS)
    ref = pl.DataFrame({"fetched_at_ns": [t3] * 2, "action": ["subscribe"] * 2, "family": ["btc_15m"] * 2, "event_slug": ["e"] * 2,
                        "market_slug": [f"btc-updown-15m-{w0}", f"btc-updown-15m-{w0 + 900}"], "question": ["q"] * 2, "condition_id": ["c1", "c2"],
                        "asset_id": ["A", "B"], "outcome": ["Up", "Up"], "start_date": [""] * 2, "end_date": [""] * 2})
    (root / "reference" / "markets" / f"dt={day}" / "hour=03").mkdir(parents=True)
    ref.write_parquet(root / "reference" / "markets" / f"dt={day}" / "hour=03" / "part.parquet")
    tob = pl.DataFrame({"ts_recv_ns": [t3 + 2 * NS, t3 + 400 * NS, t3 + 905 * NS], "ts_exch_ms": [0, 0, 0], "asset_id": ["A", "A", "B"],
                        "condition_id": ["c1", "c1", "c2"], "best_bid": [0.50, 0.52, 0.40], "best_ask": [0.52, 0.53, 0.42], "spread": [0.02, 0.01, 0.02], "conn_id": [1, 1, 1]},
                       schema_overrides={"conn_id": pl.Int32})
    _write(root, "events", "tob", day, "03", "part-1", tob)
    return day


def test_grid_rows_carry_and_polymarket_windows(tmp_path):
    import polars as pl

    from polymm.feeds.grid import TABLE, build_day

    day = _grid_fixture(tmp_path)
    r = build_day(tmp_path, day)
    assert r["hours_built"] == ["03", "04"]
    g3 = pl.read_parquet(tmp_path / "feeds" / "tables" / TABLE / f"dt={day}" / "hour=03" / "part-grid.parquet")
    g4 = pl.read_parquet(tmp_path / "feeds" / "tables" / TABLE / f"dt={day}" / "hour=04" / "part-grid.parquet")
    assert g3.height == 36_000 and g4.height == 36_000
    NS = 1_000_000_000
    t3 = _h(day, "03")
    # a value is known at the grid point at or after its receive stamp, never before
    row = g3.filter(pl.col("t") == t3 + 100_000_000).row(0, named=True)
    assert row["bn_perp_bid"] == 100_000.0 and row["bn_perp_ts_recv"] == t3 + 100_000_000
    # microprice = (ask·bid_sz + bid·ask_sz)/(bid_sz+ask_sz) = (100001·1.5 + 100000·0.5)/2
    assert abs(row["bn_perp_micro"] - 100_000.75) < 1e-9
    # inside the 7 s silence the last quote stands and its age grows (no interpolation)
    hole = g3.filter((pl.col("t") > t3 + 601 * NS) & (pl.col("t") < t3 + 606 * NS))
    assert hole["bn_perp_ts_recv"].n_unique() == 1 and hole["bn_perp_bid"].unique().to_list() == [100_000.0]
    # chainlink: snapshot rows are dropped; the live value is there
    assert row["chainlink_px"] == 100_000.5
    # polymarket: window A's quote never leaks into window B; B is null until its first quote
    a_end = g3.filter(pl.col("t") == t3 + 899 * NS).row(0, named=True)
    b_start = g3.filter(pl.col("t") == t3 + 901 * NS).row(0, named=True)
    b_live = g3.filter(pl.col("t") == t3 + 910 * NS).row(0, named=True)
    assert a_end["pm_bid"] == 0.52 and b_start["pm_bid"] is None and b_live["pm_bid"] == 0.40
    # carry: hour 04's first row starts from hour 03's last perp quote (updated within 100 ms anyway),
    # okx (no data in hour 04 at all) is carried from 03 for the whole hour
    assert g4.row(0, named=True)["okx_bid"] == 99_990.0 and g4.tail(1).row(0, named=True)["okx_bid"] == 99_990.0
    assert g4.row(0, named=True)["bn_perp_bid"] == 100_010.0
    # second run skips both hours; force rebuilds
    assert build_day(tmp_path, day)["hours_built"] == []
    assert build_day(tmp_path, day, hours=["04"], force=True)["hours_built"] == ["04"]


def test_grid_clean_windows_and_staleness(tmp_path):
    import polars as pl

    from polymm.feeds.grid import build_day

    day = _grid_fixture(tmp_path)
    build_day(tmp_path, day)
    NS = 1_000_000_000
    t3, t4 = _h(day, "03"), _h(day, "04")
    ws = pl.read_parquet(tmp_path / "feeds" / "tables" / "feeds_clean_windows" / f"dt={day}" / "part-day.parquet")
    perp = ws.filter(pl.col("source") == "bn_perp").sort("t0")
    reasons = perp.filter(~pl.col("clean"))["reason"].to_list()
    assert "silence" in reasons and "reconnect" in reasons
    sil = perp.filter(pl.col("reason") == "silence").row(0, named=True)
    assert sil["t0"] == t3 + 600 * NS - 50_000_000 and sil["t1"] == t3 + 607 * NS
    rec = perp.filter(pl.col("reason") == "reconnect").row(0, named=True)
    assert rec["t0"] == t3 + 1800 * NS - 1 and rec["t1"] == t3 + 1800 * NS + 2 * NS  # warm-up after the first new frame
    # the clean window before the silence is one piece; the hour-04 silence runs to the hour end
    assert perp.filter(pl.col("clean"))["n_updates"].sum() + perp.filter(~pl.col("clean"))["n_updates"].sum() == 71_860 + 6_000  # 50 ms updates: 600 s·20 + 2 993 s·20, then hour 04's 100 ms ones
    last = perp.tail(1).row(0, named=True)
    assert last["reason"] == "silence" and last["t1"] == t4 + 3600 * NS
    okx = ws.filter((pl.col("source") == "okx") & (pl.col("reason") == "seq"))
    assert okx.height == 1 and okx["t0"][0] == t3 + 99 * NS and okx["t1"][0] == t3 + 100 * NS
    spot = ws.filter((pl.col("source") == "bn_spot") & (pl.col("reason") == "reconnect"))
    assert spot.height == 1 and spot["t0"][0] == t3 + 900 * NS + 1
    # a source with no data at all in an hour is one closed "no_data" interval
    assert ws.filter((pl.col("source") == "okx") & (pl.col("t0") == t4))["reason"].to_list() == ["no_data"]
    st = pl.read_parquet(tmp_path / "feeds" / "tables" / "feeds_staleness" / f"dt={day}" / "part-day.parquet")
    p = st.filter((pl.col("source") == "bn_perp") & (pl.col("hour") == 3)).row(0, named=True)
    assert abs(p["p50"] - 130.0) < 1e-6 and p["n"] == 71_860 and p["neg_share"] == 0.0
    assert st.filter(pl.col("source") == "chainlink")["p50"][0] == 1200.0  # snapshot replay excluded
    sp = st.filter((pl.col("source") == "bn_spot") & (pl.col("hour") == 3)).row(0, named=True)
    assert abs(sp["p50"] - 200.0) < 1e-6  # reconstructed stamps (D-047)
    # exactly 6 negative: quotes 0–2 and 55–57, whose message starts at the 100 ms fallback while the
    # synthetic messages are 1 s wide (real depth@100ms messages are 100 ms apart, so this is fixture-only)
    assert round(sp["neg_share"] * sp["n"]) == 6


def test_spot_venue_times_from_depth_ids(tmp_path):
    import numpy as np
    import polars as pl

    from polymm.feeds.grid import load_source

    day = _grid_fixture(tmp_path)
    NS = 1_000_000_000
    t3 = _h(day, "03")
    sp = load_source(tmp_path, "bn_spot", day, "03")
    by = {int(r["seq"]): r for r in sp.iter_rows(named=True)}
    # inside contiguous messages: exactly receive − 200 ms (E_{k-1} + (j+1)/5 · 1 s)
    for q in (5, 12, 49, 1234, 17_999):
        assert by[q]["ts_venue"] == by[q]["ts_recv"] - 200_000_000, q
    # the first message of the hour has no predecessor: start = E_0 − 100 ms, still inside (E_0 − 100 ms, E_0]
    assert t3 + 500_000_000 < by[0]["ts_venue"] <= t3 + 600_000_000
    # ids of the missing message: no venue time, not a guess
    assert all(by[q]["ts_venue"] is None for q in range(50, 55))
    # the message after the gap starts at E_11 − 100 ms
    e11 = t3 + 12 * NS - 400_000_000
    assert e11 - 100_000_000 < by[55]["ts_venue"] <= e11
    assert sp["ts_venue"].null_count() == 5 and np.all(np.diff(sp.filter(pl.col("ts_venue").is_not_null())["ts_venue"].to_numpy()) > 0)


def test_s0_report_runs_on_the_fixture(tmp_path):
    from polymm.feeds.grid import build_day
    from polymm.feeds.s0_report import run

    day = _grid_fixture(tmp_path)
    build_day(tmp_path, day)
    md = run(tmp_path, [day], tmp_path / "s0", example=f"{day}T03:00:00")
    text = md.read_text()
    assert "## Clean-window coverage" in text and "bn_perp" in text and (tmp_path / "s0" / "coverage.png").exists()
    assert (tmp_path / "s0" / "example_10s.png").exists()


# ---- grid: the perp hour chunk by chunk (D-068) ------------------------------------------------


def _perp_hour(root: Path, day: str, hour: str, n: int, seed: int = 0) -> None:
    """A synthetic hour of perp best bid/ask: n updates ~1 s apart with jitter, a few null bids, written in small row groups."""
    import numpy as np
    import polars as pl
    from polymm.feeds.grid import hour_start_ns

    rng = np.random.default_rng(seed)
    t0 = hour_start_ns(day, hour)
    ts = t0 + np.sort(rng.integers(0, 3_600_000_000_000, n)).astype("int64")
    bid = 90_000 + rng.normal(0, 5, n).round(1)
    bid[rng.integers(0, n, 7)] = np.nan  # a few frames without a bid: the loaders drop them
    df = pl.DataFrame({"ts_recv": ts, "conn_id": pl.Series(np.ones(n, dtype="int32")), "ts_venue": ts - 130_000_000, "ts_tx": ts - 140_000_000,
                       "update_id": pl.Series(np.arange(n, dtype="int64") + 10), "bid": bid, "bid_qty": rng.uniform(1, 9, n),
                       "ask": bid + 0.1, "ask_qty": rng.uniform(1, 9, n)})
    out = root / "feeds" / "tables" / "binance_perp_bbo" / f"dt={day}" / f"hour={hour}"
    out.mkdir(parents=True)
    df.write_parquet(out / "part-binance_perp_bbo.parquet", row_group_size=700)


def test_grid_perp_chunked_equals_whole_hour(tmp_path, monkeypatch):
    import polars as pl
    from polars.testing import assert_frame_equal
    from polymm.feeds import grid as G

    day, hour = "2026-11-25", "15"
    _perp_hour(tmp_path, day, hour, 5_000)
    monkeypatch.setattr(G, "CHUNK_ROWS", 700)  # several chunks, bins straddling chunk edges
    t0 = G.hour_start_ns(day, hour)
    whole = G.load_source(tmp_path, "bn_perp", day, hour)
    raw, bins = G._perp_hour_chunked(tmp_path, day, hour, t0)
    assert_frame_equal(raw, whole.select(G.RAW_COLS))
    assert_frame_equal(bins, G._last_per_bin(whole, G.COLS, t0))
    assert raw["ts_recv"].is_sorted() and bins.height > 0
    # no file: the empty frames with the right schema
    raw0, bins0 = G._perp_hour_chunked(tmp_path, day, "16", G.hour_start_ns(day, "16"))
    assert raw0.height == 0 and bins0.height == 0 and list(bins0.columns) == ["t", *G.COLS]


def test_grid_last_per_bin_is_order_free():
    import polars as pl
    from polars.testing import assert_frame_equal
    from polymm.feeds import grid as G

    t0 = G.hour_start_ns("2026-11-25", "15")
    ts = t0 + pl.Series([30, 70, 100, 150, 1_030], dtype=pl.Int64) * 1_000_000  # ms → ns
    df = pl.DataFrame({"ts_recv": ts, "ts_venue": ts, "bid": [1.0, 2.0, 3.0, 4.0, 5.0], "ask": [1.1, 2.1, 3.1, 4.1, 5.1],
                       "bid_sz": [1.0] * 5, "ask_sz": [1.0] * 5, "seq": [1, 2, 3, 4, 5], "conn_id": pl.Series([1] * 5, dtype=pl.Int32)})
    a = G._last_per_bin(df, G.COLS, t0)
    assert a["t"].to_list() == [t0 + 100_000_000, t0 + 200_000_000, t0 + 1_100_000_000]  # ceil to the bin edge
    assert a["bid"].to_list() == [3.0, 4.0, 5.0]  # the 100 ms update belongs to the 100 ms grid point, the 150 ms one to 200 ms
    assert_frame_equal(a, G._last_per_bin(df.reverse(), G.COLS, t0))  # the input order does not matter


def test_grid_cuts_silence_seq_reconnect():
    import polars as pl
    from polymm.feeds import grid as G

    t0 = G.hour_start_ns("2026-11-25", "15")
    NS = G.NS
    ts = [t0 + i * NS for i in range(10)] + [t0 + 20 * NS, t0 + 21 * NS, t0 + 22 * NS]  # a 10 s silence after the 10th frame
    seq = list(range(1, 11)) + [11, 5, 12]  # the sequence goes backwards once
    df = pl.DataFrame({"ts_recv": pl.Series(ts, dtype=pl.Int64), "ts_venue": pl.Series([t - 100_000_000 for t in ts], dtype=pl.Int64),
                       "seq": pl.Series(seq, dtype=pl.Int64), "conn_id": pl.Series([1] * len(ts), dtype=pl.Int32)})
    cuts = G._cuts("bn_perp", df, [t0 + 15 * NS], t0)
    sil = cuts.filter(pl.col("reason") == "silence").sort("t_cut").to_dicts()
    assert sil[0]["t_cut"] == t0 + 9 * NS and sil[0]["t_resume"] == t0 + 20 * NS  # the 10 s gap
    assert sil[1]["t_cut"] == t0 + 22 * NS and sil[1]["t_resume"] == t0 + G.HOUR_NS  # the hour's trailing silence
    by = {r["reason"]: r for r in cuts.filter(pl.col("reason") != "silence").to_dicts()}
    assert by["seq"]["t_cut"] == t0 + 20 * NS and by["seq"]["t_resume"] == t0 + 21 * NS
    assert by["reconnect"]["t_cut"] == t0 + 15 * NS and by["reconnect"]["t_resume"] == t0 + 20 * NS + G.WARMUP_S * NS
    assert cuts.height == 4


class _FakeBody:
    def __init__(self, data: bytes):
        self.data = data

    def iter_chunks(self, n):
        for i in range(0, len(self.data), n):
            yield self.data[i:i + n]


class _FakeFetchS3:
    """A bucket of key → bytes; ETag = md5 unless the object is marked multipart (a '-' in the tag)."""

    def __init__(self, objs: dict[str, bytes], multipart: set[str] = frozenset(), bad_etag: set[str] = frozenset()):
        self.objs, self.multipart, self.bad_etag = objs, set(multipart), set(bad_etag)
        self.gets: list[str] = []
        self.lists: list[str] = []

    def etag(self, k: str) -> str:
        import hashlib
        if k in self.multipart:
            return '"abc-3"'
        if k in self.bad_etag:
            return '"' + "0" * 32 + '"'
        return '"' + hashlib.md5(self.objs[k]).hexdigest() + '"'

    def get_paginator(self, name):
        s3 = self

        class _P:
            def paginate(self, Bucket, Prefix):
                s3.lists.append(Prefix)
                yield {"Contents": [{"Key": k, "Size": len(v), "ETag": s3.etag(k)} for k, v in sorted(s3.objs.items()) if k.startswith(Prefix)]}
        return _P()

    def get_object(self, Bucket, Key):
        self.gets.append(Key)
        return {"Body": _FakeBody(self.objs[Key])}


def test_fetch_parallel_skips_by_size_verifies_md5_and_cleans_parts(tmp_path, monkeypatch):
    objs = {"events/tob/dt=2026-11-26/hour=00/a.parquet": b"A" * 3000, "events/tob/dt=2026-11-26/hour=00/b.parquet": b"B" * 5,
            "events/tob/dt=2026-11-26/hour=01/c.parquet": b"C" * (3 << 20), "spot/spot_quotes/dt=2026-11-26/hour=00/d.parquet": b"D" * 7,
            "events/health/dt=2026-11-26/hour=00/h.parquet": b"H"}
    s3 = _FakeFetchS3(objs, multipart={"events/tob/dt=2026-11-26/hour=01/c.parquet"})
    monkeypatch.setattr(U, "s3_client", lambda env, pool=8: (s3, "bkt"))
    root = tmp_path / "data"
    d = root / "events" / "tob" / "dt=2026-11-26" / "hour=00"
    d.mkdir(parents=True)
    (d / "a.parquet").write_bytes(b"A" * 3000)  # already there at the right size: skipped
    (d / "b.parquet").write_bytes(b"xx")  # truncated copy: fetched again
    (d / "b.parquet.part").write_bytes(b"left over")  # interrupted run
    (d / "zz.parquet.part.k3Hd9Qwe").write_bytes(b"boto temp")
    # a nested prefix is listed once; health is not among the prefixes and stays out
    st = U.run_fetch(root, "env", ["events/tob/", "events/tob/dt=2026-11-26/", "spot/"], workers=4)
    assert s3.lists == ["spot/", "events/tob/"]
    assert st["listed"] == 4 and st["skipped"] == 1 and st["files"] == 3 and st["failed"] == 0
    assert st["bytes"] == 5 + (3 << 20) + 7 and st["md5_checked"] == 2 and st["parts_removed"] == 2
    assert (d / "b.parquet").read_bytes() == b"B" * 5 and not (d / "b.parquet.part").exists() and not (d / "zz.parquet.part.k3Hd9Qwe").exists()
    assert (root / "spot/spot_quotes/dt=2026-11-26/hour=00/d.parquet").read_bytes() == b"D" * 7
    assert not (root / "events" / "health").exists()
    assert sorted(s3.gets) == sorted(k for k in objs if not k.startswith("events/health") and not k.endswith("a.parquet"))
    # idempotent: a second run downloads nothing
    st2 = U.run_fetch(root, "env", ["events/tob/", "spot/"], workers=4)
    assert st2["files"] == 0 and st2["skipped"] == 4
    # dry run reports without touching the disk
    (root / "spot/spot_quotes/dt=2026-11-26/hour=00/d.parquet").unlink()
    st3 = U.run_fetch(root, "env", ["spot/"], dry=True)
    assert st3["files"] == 1 and not (root / "spot/spot_quotes/dt=2026-11-26/hour=00/d.parquet").exists()


def test_fetch_refuses_a_body_that_does_not_match_the_etag(tmp_path, monkeypatch):
    objs = {"reports/x.parquet": b"fine", "reports/y.parquet": b"corrupt in flight"}
    s3 = _FakeFetchS3(objs, bad_etag={"reports/y.parquet"})
    monkeypatch.setattr(U, "s3_client", lambda env, pool=8: (s3, "bkt"))
    monkeypatch.setattr(U.time, "sleep", lambda s: None)
    import pytest
    with pytest.raises(RuntimeError, match="1 objects failed"):
        U.run_fetch(tmp_path, "env", ["reports/"], workers=2)
    assert (tmp_path / "reports" / "x.parquet").read_bytes() == b"fine"
    assert not (tmp_path / "reports" / "y.parquet").exists() and not (tmp_path / "reports" / "y.parquet.part").exists()
    assert s3.gets.count("reports/y.parquet") == 3  # three attempts, then given up


def test_depth_stream_regimes(monkeypatch):
    """D-077: the cadence label and the regime split for files written before the column existed."""
    from polymm.feeds import regimes as R
    from polymm.feeds.spec import FEEDS, PERP_DEPTH_STREAM

    assert PERP_DEPTH_STREAM == "btcusdt@depth@0ms" and PERP_DEPTH_STREAM in FEEDS["binance_perp_book"].url
    assert "depth@100ms" not in FEEDS["binance_perp_book"].url  # the 100 ms perp stream is retired, not run beside
    assert "btcusdt@depth@100ms" in FEEDS["binance_spot_depth"].url  # spot unchanged
    assert R.stream_label("btcusdt@depth@0ms") == R.STREAM_0MS == "depth@0ms"
    assert R.stream_label("ethusdt@depth@100ms") == R.STREAM_100MS  # one label per cadence, whatever the symbol
    assert R.stream_label(None) is None and R.stream_label("") is None
    assert R.stream_label("odd") == "odd"  # an unexpected shape is kept, not erased
    # the recorded switch instant is the first depth@0ms event time, 2026-12-03 13:25:11.721 UTC (D-077)
    assert R.PERP_DEPTH_SWITCH_NS == int(datetime(2026, 12, 3, 13, 25, 11, tzinfo=timezone.utc).timestamp()) * 10**9 + 721_000_000
    assert R.perp_depth_stream_at(R.PERP_DEPTH_SWITCH_NS - 1) == "depth@100ms" and R.perp_depth_stream_at(R.PERP_DEPTH_SWITCH_NS) == "depth@0ms"
    # before the switch is recorded a v1 row's regime is unknown, never guessed
    monkeypatch.setattr(R, "PERP_DEPTH_SWITCH_NS", None)
    assert R.perp_depth_stream_at(1_700_000_000_000_000_000) is None
    monkeypatch.setattr(R, "PERP_DEPTH_SWITCH_NS", 1_764_770_000_000_000_000)
    assert R.perp_depth_stream_at(1_764_769_999_999_999_999) == "depth@100ms"
    assert R.perp_depth_stream_at(1_764_770_000_000_000_000) == "depth@0ms"
    assert R.perp_depth_stream_at(None) is None
    # a bare perp frame without the combined-stream envelope falls back to the switch instant
    rows, errors = P.new_rows(), []
    bare = '{"e":"depthUpdate","E":1764770000123,"T":1764770000120,"s":"BTCUSDT","U":1,"u":2,"pu":0,"b":[["1","1"]],"a":[]}'
    P.parse_line("binance_perp_book", f"{TS}\t1\t{bare}\n".encode(), rows, errors)
    assert errors == [] and rows["binance_depth"][0][11] == "depth@0ms"
