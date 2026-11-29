"""Download every match event the target took part in (maker or taker).

GET /v1/orders/matches?signerAddress=<target>, newest first, 150 per page.
Output: data/raw/fills.jsonl (one raw match event per line).
Resumable: data/raw/fills_state.json keeps the cursor. Once a full pass is done,
re-running fetches only matches newer than the newest one already stored.
"""
from __future__ import annotations

import json
import time
from datetime import datetime

from common import RAW, Client, config, match_key, read_jsonl, save_json


def ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


def main() -> None:
    base, key, target = config()
    c = Client(base, key)
    RAW.mkdir(parents=True, exist_ok=True)
    out = RAW / "fills.jsonl"
    state_p = RAW / "fills_state.json"
    state = json.loads(state_p.read_text()) if state_p.exists() else {}

    seen = {match_key(m) for m in read_jsonl(out)}
    params = {"signerAddress": target, "first": 150}
    if state.get("done"):
        newest = max((ms(m["executedAt"]) for m in read_jsonl(out)), default=0)
        params["executedAfter"] = newest - 1  # bounds are exclusive; dedupe handles overlap
        cursor = None
        print(f"incremental pass: matches after {newest}")
    else:
        cursor = state.get("cursor")
        if cursor:
            print(f"resuming from saved cursor, {len(seen)} stored")

    pages = new = 0
    t0 = time.time()
    with out.open("a") as f:
        while True:
            p = dict(params)
            if cursor:
                p["after"] = cursor
            d = c.get("/orders/matches", p)
            rows = d.get("data") or []
            for m in rows:
                k = match_key(m)
                if k not in seen:
                    seen.add(k)
                    f.write(json.dumps(m) + "\n")
                    new += 1
            f.flush()
            cursor = d.get("cursor")
            pages += 1
            if "executedAfter" not in params:
                save_json(state_p, {"cursor": cursor, "done": False})
            if pages % 10 == 0:
                last = rows[-1]["executedAt"] if rows else "?"
                print(f"  page {pages}: {len(seen)} stored, reached {last}, {time.time()-t0:.0f}s")
            if not cursor or not rows:
                break
    save_json(state_p, {"cursor": None, "done": True})
    # platform-computed PnL series, used only as a cross-check in analyze.py
    try:
        save_json(RAW / "pnl.json", c.get(f"/account/{target}/pnl", {"period": "all"}))
    except RuntimeError as e:
        print(f"pnl history unavailable: {e}")
    print(f"done: {pages} pages, {new} new, {len(seen)} total match events -> {out}")


if __name__ == "__main__":
    main()
