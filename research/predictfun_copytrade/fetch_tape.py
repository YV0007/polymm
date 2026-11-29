"""Download the market-wide trade tape around the target's fills, plus market metadata.

For every market in data/raw/fills.jsonl:
  1. GET /v1/markets/{id}             -> data/raw/markets/{id}.json (current status / resolution)
  2. GET /v1/markets/{id}/last-sale   -> stored in the same file, for unresolved markets
  3. GET /v1/orders/matches?marketId  -> data/raw/tape/{id}.jsonl, only inside windows
     [fill - PRE_S, fill + POST_S] around the target's fills (overlapping windows merged),
     which is all the markout analysis needs.

Resumable: data/raw/tape_state.json records finished windows and the cursor of the one
in progress. Paced under MAX_RPM (default 220/min) by common.Client.
Env knobs: TAPE_PRE_S (default 3600), TAPE_POST_S (default 21600 = 6h),
MAX_PAGES_PER_WINDOW (default 40 x 150 matches).
"""
from __future__ import annotations

import json
import os
import time
from collections import defaultdict
from datetime import datetime, timezone

from common import RAW, Client, config, match_key, read_jsonl, save_json

PRE_S = int(os.environ.get("TAPE_PRE_S", "3600"))
POST_S = int(os.environ.get("TAPE_POST_S", "21600"))
MAX_PAGES = int(os.environ.get("MAX_PAGES_PER_WINDOW", "40"))
# Recurring up/down rounds can number in the tens of thousands; markouts only need a sample.
# Markets that are not series rounds are always included.
TAPE_MAX_MARKETS = int(os.environ.get("TAPE_MAX_MARKETS", "1500"))
SEED = int(os.environ.get("TAPE_SEED", "7"))
# Why: a refresh must not redraw the original 1,500-market sample (rng.sample over a longer list picks
# different markets). TAPE_SINCE limits the draw to markets whose first fill is at or after this ISO time,
# and the sample is saved under its own name, so the old sample and its tape stay valid.
TAPE_SINCE = os.environ.get("TAPE_SINCE")


def ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


EMBEDDED: dict[int, dict] = {}


def windows_by_market() -> dict[int, list[list[int]]]:
    times: dict[int, list[int]] = defaultdict(list)
    for m in read_jsonl(RAW / "fills.jsonl"):
        mid = int(m["market"]["id"])
        times[mid].append(ms(m["executedAt"]))
        EMBEDDED.setdefault(mid, m["market"])  # newest first: the latest snapshot
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    out = {}
    for mid, ts in times.items():
        ts.sort()
        merged: list[list[int]] = []
        for t in ts:
            lo, hi = t - PRE_S * 1000, min(now, t + POST_S * 1000)
            if merged and lo <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], hi)
            else:
                merged.append([lo, hi])
        out[mid] = merged
    return out


def main() -> None:
    base, key, _ = config()
    c = Client(base, key)
    (RAW / "tape").mkdir(parents=True, exist_ok=True)
    (RAW / "markets").mkdir(parents=True, exist_ok=True)
    state_p = RAW / "tape_state.json"
    state = json.loads(state_p.read_text()) if state_p.exists() else {}

    wins = windows_by_market()
    if TAPE_SINCE:
        cut = ms(TAPE_SINCE)
        wins = {m: w for m, w in wins.items() if w[0][0] + PRE_S * 1000 >= cut}
    series = sorted(m for m in wins if EMBEDDED[m].get("seriesSlug"))
    other = sorted(m for m in wins if not EMBEDDED[m].get("seriesSlug"))
    import random
    rng = random.Random(SEED)
    pick = set(other) | set(rng.sample(series, min(len(series), max(0, TAPE_MAX_MARKETS - len(other)))))
    sample_name = f"tape_sample_since_{TAPE_SINCE[:10]}.json" if TAPE_SINCE else "tape_sample.json"
    save_json(RAW / sample_name, {"seed": SEED, "max": TAPE_MAX_MARKETS, "series_total": len(series),
                                         "other_total": len(other), "markets": sorted(pick)})
    print(f"tape sample: {len(pick)} of {len(wins)} markets ({len(other)} non-series always in)")
    wins = {m: w for m, w in wins.items() if m in pick}
    n_win = sum(len(v) for v in wins.values())
    print(f"{len(wins)} markets, {n_win} tape windows (pre {PRE_S}s, post {POST_S}s)")
    t0 = time.time()
    truncated = 0

    for i, (mid, mw) in enumerate(sorted(wins.items()), 1):
        st = state.setdefault(str(mid), {"meta": False, "done": [], "cur": None})

        if not st["meta"]:
            e = EMBEDDED[mid]
            if e.get("status") == "RESOLVED" and any(o.get("status") == "WON" for o in e.get("outcomes", [])):
                meta = {"market": e}  # fills were fetched just now and already carry the resolution
            else:
                meta = {"market": c.get(f"/markets/{mid}").get("data")}
            if (meta["market"] or {}).get("status") != "RESOLVED":
                try:
                    meta["lastSale"] = c.get(f"/markets/{mid}/last-sale").get("data")
                except RuntimeError as e:
                    meta["lastSale"] = None
            meta["fetchedAt"] = datetime.now(timezone.utc).isoformat()
            save_json(RAW / "markets" / f"{mid}.json", meta)
            st["meta"] = True
            save_json(state_p, state)

        tape_p = RAW / "tape" / f"{mid}.jsonl"
        seen = None
        for lo, hi in mw:
            wid = f"{lo}-{hi}"
            if wid in st["done"]:
                continue
            if seen is None:
                seen = {match_key(m) for m in read_jsonl(tape_p)}
            cursor = st["cur"][1] if st["cur"] and st["cur"][0] == wid else None
            pages = 0
            with tape_p.open("a") as f:
                while True:
                    p = {"marketId": mid, "first": 150,
                         "executedAfter": lo - 1, "executedBefore": hi + 1}
                    if cursor:
                        p["after"] = cursor
                    d = c.get("/orders/matches", p)
                    rows = d.get("data") or []
                    for m in rows:
                        k = match_key(m)
                        if k not in seen:
                            seen.add(k)
                            f.write(json.dumps(m) + "\n")
                    f.flush()
                    cursor = d.get("cursor")
                    pages += 1
                    st["cur"] = [wid, cursor]
                    save_json(state_p, state)
                    if not cursor or not rows:
                        break
                    if pages >= MAX_PAGES:
                        truncated += 1
                        st.setdefault("truncated", []).append(wid)
                        break
            st["done"].append(wid)
            st["cur"] = None
            save_json(state_p, state)
        if i % 25 == 0 or i == len(wins):
            el = time.time() - t0
            print(f"  {i}/{len(wins)} markets, {c.calls} calls, {el:.0f}s, "
                  f"{c.calls / max(el, 1) * 60:.0f} req/min")
    print(f"done. windows truncated at {MAX_PAGES} pages: {truncated}")


if __name__ == "__main__":
    main()
