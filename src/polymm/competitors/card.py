"""Dashboard card for the incumbent makers on BTC 15m (D-056, D-058 part 2). Reads only
`research/competitors/*.csv` (written by `polymm competitors report`)."""
from __future__ import annotations

import statistics
from pathlib import Path

from polymm.cards import chart, file_date, kpi, read_csv, table


def build(repo: Path) -> list[dict]:
    d = repo / "research" / "competitors"
    if not (d / "by_style.csv").exists():
        return []
    style = read_csv(d / "by_style.csv")
    race = read_csv(d / "race_by_day.csv")
    minute = read_csv(d / "by_minute.csv")
    state = {r["state"]: r for r in read_csv(d / "state_all.csv")}
    rule = read_csv(d / "sim_rule.csv") if (d / "sim_rule.csv").exists() else []
    level = read_csv(d / "by_level.csv") + read_csv(d / "by_spread.csv")
    net = sum(r["net60_usd"] or 0 for r in style)
    reb = sum(r["reb_usd"] or 0 for r in style)
    # Why the median of daily medians, without 11-06: that day was a partial recording (D-056 limits).
    full = [r for r in race if r["date"] != "2026-11-06"]
    touch_ms = statistics.median(r["dt_touch_ms_p50"] for r in full) if full else None
    win = statistics.mean(r["takers_win"] for r in full) if full else None
    pk = state.get("in_2000_1", {})
    verdict = (f"All makers together net {net / 1e3:+,.1f} k USD before rebates ({reb / 1e3:,.0f} k of rebates): the population earns the rebate and nothing else. "
               f"They reprice a 3 bp Binance jump in {touch_ms:,.0f} ms (median day), but {100 * (pk.get('vol_share') or 0):.0f} % of maker volume fills while "
               f"Binance has already moved ≥ 1 bp against the quote in the last 2 s, at {pk.get('M60_in', 0):+.2f} ¢/share.")
    kp = [kpi("all makers, net before rebate", net, "USD", "usd", tone="neutral", note=f"rebates ≈ {reb / 1e3:,.0f} k USD"),
          kpi("jump repriced in", touch_ms, "ms", "ms", note="median over days, 3 bp jumps"),
          kpi("races takers win", 100 * (win or 0), "%", "f1"),
          kpi("volume filled in pick-off state", 100 * (pk.get("vol_share") or 0), "%", "f1", tone="bad", note=f"those fills {pk.get('M60_in', 0):+.2f} ¢/share")]
    if rule:
        both = rule[-1]
        kp.append(kpi("cancel 1bp/2s + skip min 8–11", both.get("maker_net60_c"), "¢", "signed2", tone="good" if (both.get("maker_net60_c") or 0) > 0 else "bad",
                      note=f"keeps {both.get('vol_pct_kept', 0):.0f} % of volume (ceiling, not simulated)"))
    charts = [chart("Maker markout at 60 s by minute of the 15-minute window (¢/share)", "bar",
                    [{"name": "M60 ¢", "points": [[str(r["minute"]), r["M60"]] for r in minute]}], "minute", "¢/share",
                    note="Minutes 8–11 lose, 12–13 and 0 earn (before rebate)."),
              chart("Time to reprice the stale touch after a 3 bp Binance jump, by day (ms)", "line",
                    [{"name": "median", "points": [[i, r["dt_touch_ms_p50"]] for i, r in enumerate(full)]},
                     {"name": "first pick-off trade, median", "points": [[i, r["dt_trade_ms_p50"]] for i, r in enumerate(full)]}],
                    "day (index from " + (full[0]["date"] if full else "") + ")", "ms", zero=False)]
    tables = [table("By quoting style", [("style", "style", "text"), ("vol_pct", "volume %", "f1"), ("h", "spread ¢", "f2"), ("a60", "② ¢", "f2"),
                                         ("M60", "net 60 s ¢", "signed2"), ("net60_usd", "net USD", "usd"), ("reb_usd", "rebate USD", "usd")], style),
              table("By queue level and by spread", [("level", "level", "text"), ("spread", "spread", "text"), ("vol_pct", "volume %", "f1"),
                                                     ("M60", "net 60 s ¢", "signed2"), ("net60_usd", "net USD", "usd")], level)]
    if rule:
        tables.append(table("Cancel rule ceiling on rung-3-like fills (not a simulation)", [("rule", "rule", "text"), ("vol_pct_kept", "volume kept %", "f1"),
                                                                                               ("maker_net60_c", "net 60 s ¢", "signed3"), ("a60_c", "② ¢", "f3")], rule))
    return [{"id": "competitors", "tab": "Counterparties", "order": 31, "title": "Incumbent makers on BTC 15m",
             "status": "current", "decision": "D-056", "as_of": file_date(d / "by_style.csv", d / "sim_rule.csv"),
             "period": f"{len(race)} days, {race[0]['date']} → {race[-1]['date'][5:]}" if race else "",
             "verdict": verdict, "source": "research/competitors.md", "kpis": kp, "charts": charts, "tables": tables,
             "limits": "'What a cancel keeps' assumes the cancelled quote is simply not filled; venue clocks without a measured offset; rebates estimated."}]
