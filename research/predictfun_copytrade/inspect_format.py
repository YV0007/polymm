"""Step 1: check the match-event format on the target's own fills before the bulk download.

Prints a summary of GET /v1/orders/matches?first=5&signerAddress=<target>, then scans up to
SCAN_PAGES more pages to test the conventions the analysis relies on:
  - target side: taker.signer / makers[].signer, compared lower-case
  - units: wei strings (1e18 = 1 USDT or 1 share)
  - quoteType Bid = buy, Ask = sell (buy fees are taken in SHARES, sell fees in COLLATERAL)
  - price convention: in matches where taker and maker hold different outcomes, do the two
    prices sum to 1 (= priced per the order's own outcome) or are they equal (= Yes axis)?
Writes data/raw/inspect_sample.json (the first 5 raw events) for reference.
"""
from __future__ import annotations

import json
import os

from common import RAW, Client, config, wei

SCAN_PAGES = int(os.environ.get("SCAN_PAGES", "5"))


def main() -> None:
    base, key, target = config()
    tl = target.lower()
    c = Client(base, key)
    RAW.mkdir(parents=True, exist_ok=True)
    d = c.get("/orders/matches", {"first": 5, "signerAddress": target})
    (RAW / "inspect_sample.json").write_text(json.dumps(d, indent=1))
    print(f"success={d.get('success')} rows={len(d.get('data', []))} cursor={'yes' if d.get('cursor') else 'none'}")
    print("match keys:", sorted(d["data"][0].keys()) if d.get("data") else "-")
    print("leg keys:  ", sorted(d["data"][0]["taker"].keys()) if d.get("data") else "-")

    rows = list(d.get("data", []))
    cur = d.get("cursor")
    for _ in range(SCAN_PAGES):
        if not cur:
            break
        dd = c.get("/orders/matches", {"first": 150, "signerAddress": target, "after": cur})
        rows += dd.get("data", [])
        cur = dd.get("cursor")

    stats = dict(n=0, target_taker=0, target_maker=0, target_both=0, target_none=0,
                 cross=0, cross_sum1=0, cross_equal=0, same=0, same_equal=0,
                 bid_fee_shares=0, bid=0, ask_fee_coll=0, ask=0,
                 px_exec_eq_taker=0, taker_amt_eq_sum_makers=0, decimal_strings=0)
    examples = []
    for m in rows:
        stats["n"] += 1
        t = m["taker"]
        is_t = t["signer"].lower() == tl
        is_m = any(x["signer"].lower() == tl for x in m["makers"])
        stats["target_taker"] += is_t and not is_m
        stats["target_maker"] += is_m and not is_t
        stats["target_both"] += is_t and is_m
        stats["target_none"] += not (is_t or is_m)
        for leg in [t] + m["makers"]:
            if not str(leg["price"]).isdigit() or not str(leg["amount"]).isdigit():
                stats["decimal_strings"] += 1
            if leg["quoteType"] == "Bid":
                stats["bid"] += 1
                stats["bid_fee_shares"] += leg["fee"]["type"] == "SHARES" or int(leg["fee"]["amount"]) == 0
            else:
                stats["ask"] += 1
                stats["ask_fee_coll"] += leg["fee"]["type"] == "COLLATERAL" or int(leg["fee"]["amount"]) == 0
        stats["px_exec_eq_taker"] += m["priceExecuted"] == t["price"]
        stats["taker_amt_eq_sum_makers"] += int(t["amount"]) == sum(int(x["amount"]) for x in m["makers"])
        for mk in m["makers"]:
            pt, pm = wei(t["price"]), wei(mk["price"])
            if mk["outcome"]["indexSet"] != t["outcome"]["indexSet"]:
                stats["cross"] += 1
                stats["cross_sum1"] += abs(pt + pm - 1) < 1e-9
                stats["cross_equal"] += abs(pt - pm) < 1e-9
                if len(examples) < 3:
                    examples.append((m["executedAt"], m["market"]["id"], t["quoteType"], t["outcome"]["name"],
                                     pt, mk["quoteType"], mk["outcome"]["name"], pm))
            else:
                stats["same"] += 1
                stats["same_equal"] += abs(pt - pm) < 1e-9

    print(f"\nscanned {stats['n']} match events")
    for k, v in stats.items():
        print(f"  {k:24s} {v}")
    print("\ncross-outcome examples (time, market, taker side/outcome/price, maker side/outcome/price):")
    for e in examples:
        print("  ", e)
    for m in rows[:5]:
        t = m["taker"]
        role = "TAKER" if t["signer"].lower() == tl else "maker"
        print(f"\n{m['executedAt']} mkt {m['market']['id']} [{m['market'].get('categorySlug')}] "
              f"{m['market']['title'][:50]!r} target={role}")
        print(f"   amountFilled={wei(m['amountFilled']):.4f} priceExecuted={wei(m['priceExecuted']):.4f}")
        for lab, leg in [("T", t)] + [("M", x) for x in m["makers"]]:
            me = "*" if leg["signer"].lower() == tl else " "
            print(f"  {me}{lab} {leg['quoteType']:3s} {leg['outcome']['name']:>10s}(idx {leg['outcome']['indexSet']}) "
                  f"px {wei(leg['price']):.4f} amt {wei(leg['amount']):.4f} fee {wei(leg['fee']['amount']):.6f} {leg['fee']['type']}")


if __name__ == "__main__":
    main()
