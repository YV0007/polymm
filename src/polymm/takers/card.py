"""Dashboard card for taker forensics (D-055, D-058): who takes term ② on BTC 15m and what a
Binance cancel rule would avoid. Reads only `research/takers/*.csv` (written by `polymm takers report`)."""
from __future__ import annotations

from pathlib import Path

from polymm.cards import chart, file_date, kpi, read_csv, table


def build(repo: Path) -> list[dict]:
    d = repo / "research" / "takers"
    if not (d / "by_class.csv").exists():
        return []
    cls = read_csv(d / "by_class.csv")
    days = read_csv(d / "by_day.csv")
    conc = [r for r in read_csv(d / "concentration.csv") if r["measure"] == "a60_usd"]
    filt = read_csv(d / "filter_curve.csv")
    total = sum(r["a60_usd"] or 0 for r in cls)
    fol = next((r for r in cls if r["cls"] == "follower"), {})
    top = {r["top_k"]: r for r in conc}
    # Why 1 bp over 2 s as the headline rule: it is the one D-055 names as the benchmark the harness must beat.
    rule = next((r for r in filt if r["window_ms"] == 2000 and r["x_bps"] == 1), {})
    span = f"{days[0]['date']} → {days[-1]['date'][5:]}" if days else ""
    verdict = (f"Term ② at 60 s is {total / 1e3:,.1f} k USD over {len(days)} days; the top 50 wallets take "
               f"{top.get(50, {}).get('pct_of_total', 0):.0f} % of it with {top.get(50, {}).get('pct_of_volume', 0):.0f} % of volume. "
               f"{fol.get('wallets', 0)} 'followers' trading 0.5–5 s behind Binance take {100 * (fol.get('a60_usd') or 0) / total:.0f} %. "
               f"Cancelling on a ≥ 1 bp Binance move in the last 2 s avoids {rule.get('a60_in_pct', 0):.0f} % of term ② for "
               f"{rule.get('vol_in_pct', 0):.0f} % of volume.")
    kp = [kpi("term ② at 60 s", total, "USD", "usd", note=f"{total / max(len(days), 1) / 1e3:,.1f} k/day"),
          kpi("top-50 wallets' share of ②", top.get(50, {}).get("pct_of_total"), "%", "f1", tone="bad",
              note=f"with {top.get(50, {}).get('pct_of_volume', 0):.0f} % of volume"),
          kpi("followers' share of ②", 100 * (fol.get("a60_usd") or 0) / total, "%", "f1", note=f"{fol.get('wallets')} wallets, {fol.get('a60', 0):.2f} ¢/share"),
          kpi("cancel 1 bp / 2 s: ② avoided", rule.get("a60_in_pct"), "%", "f1", tone="good", note=f"for {rule.get('vol_in_pct', 0):.0f} % of volume"),
          kpi("maker net without top 100", top.get(100, {}).get("maker_net60_ex_topk_c"), "¢", "signed2", note="vs +0.04 with them")]
    charts = [chart("Who takes term ② (USD at 60 s, by taker class)", "bar",
                    [{"name": "term ② USD", "points": [[r["cls"], r["a60_usd"]] for r in sorted(cls, key=lambda r: -(r["a60_usd"] or 0))]}],
                    "taker class", "USD", note="Negative = the class pays makers on average."),
              chart("Cancel rule frontier: share of term ② avoided vs share of volume given up", "line",
                    [{"name": f"last {w / 1000:g} s", "points": [[r["vol_in_pct"], r["a60_in_pct"]] for r in sorted(filt, key=lambda r: r["vol_in_pct"]) if r["window_ms"] == w]}
                     for w in (500, 1000, 2000, 5000)],
                    "volume cancelled (%)", "term ② avoided (%)", note="Each point is a threshold of 1–12 bps; up-left is better.")]
    tables = [table("By taker class", [("cls", "class", "text"), ("wallets", "wallets", "int"), ("vol_pct", "volume %", "f1"),
                                       ("a60", "② ¢/share", "f2"), ("a60_usd", "② USD", "usd"), ("tM1", "taker markout 1 s ¢", "signed2")],
                    sorted(cls, key=lambda r: -(r["a60_usd"] or 0)))]
    return [{"id": "takers", "tab": "Counterparties", "order": 30, "title": "Taker forensics: who takes term ② on BTC 15m",
             "status": "current", "decision": "D-055", "as_of": file_date(d / "by_class.csv"), "period": f"{len(days)} days, {span}",
             "verdict": verdict, "source": "research/takers.md", "kpis": kp, "charts": charts, "tables": tables,
             "limits": "13 days; mid reference; one firm may run several wallets; the rule is measured on realised fills, not simulated with queue position."}]
