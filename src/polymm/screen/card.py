"""Dashboard card for the venue screen (D-057): which market families pay a resting maker.
Reads only `research/screen/*.csv` (written by `polymm screen report`)."""
from __future__ import annotations

from pathlib import Path

from polymm.cards import chart, file_date, kpi, read_csv, table


def build(repo: Path) -> list[dict]:
    d = repo / "research" / "screen"
    if not (d / "families.csv").exists():
        return []
    fam = read_csv(d / "families.csv")
    mk = read_csv(d / "markets.csv")
    top = read_csv(d / "top30_markets.csv")
    ranked = [m for m in mk if m.get("ranked") in (1, True) and m.get("M_star_c") is not None and m.get("usd_per_h")]
    vol = sum(m["usd_per_h"] for m in ranked)
    # Why volume-weighted: it is what the average resting dollar earns, the number D-057 headlines.
    vw = sum(m["M_star_c"] * m["usd_per_h"] for m in ranked) / vol if vol else None
    # Why the score's lower bound: D-057's "34 of 84 above 0" counts the score interval (markout + rebate + rewards).
    above = sum(1 for m in ranked if (m.get("score_lo") or -1) > 0)
    rf = sorted([f for f in fam if (f.get("ranked") or 0) > 0], key=lambda f: -(f.get("score_median") or -99))
    verdict = (f"Across {len(ranked)} ranked markets ({vol / 1e3:,.0f} k USD/h) the volume-weighted maker markout is {vw:+.2f} ¢/share: "
               f"the average resting maker loses venue-wide, as on BTC 15m. {above} have the score interval above zero; "
               f"the credible positives are thin-touch event ladders and tick-floor sports, and every score is a pro-rata ceiling.")
    kp = [kpi("markets sampled", len(mk), fmt="int", note=f"{len(fam)} families"),
          kpi("ranked markets", len(ranked), fmt="int", note=f"{vol / 1e3:,.0f} k USD/h"),
          kpi("volume-weighted M*", vw, "¢", "signed2", tone="bad" if (vw or 0) < 0 else "good"),
          kpi("score interval above 0", above, fmt="int", note=f"of {len(ranked)}")]
    charts = [chart("Median score by family (% of 1 000 USD per day, ceiling)", "bar",
                    [{"name": "median score %", "points": [[f["family"], f.get("score_median")] for f in rf if f.get("score_median") is not None]}],
                    "family", "% / day")]
    tables = [table("Families with ranked markets", [("family", "family", "text"), ("ranked", "ranked", "int"), ("usd_per_h", "USD/h", "usd"),
                                                     ("M_star_c", "M* ¢", "signed2"), ("rebate_c", "rebate ¢", "f2"), ("score_median", "median score %", "f2"),
                                                     ("score_ci_above_0", "score > 0 (CI)", "int")], rf),
              table("Top markets by score", [("question", "market", "text"), ("family", "family", "text"), ("M30_c", "M30 ¢", "signed2"),
                                             ("fill_share", "fill share", "pct1"), ("score", "score %", "f1"), ("score_lo", "lower bound %", "f1")], top[:15])]
    return [{"id": "screen", "tab": "Market selection", "order": 40, "title": "Venue screen from public tape",
             "status": "current", "decision": "D-057", "as_of": file_date(d / "families.csv"), "period": "one book snapshot + 24 h tape per market, pulled 2026-11-19",
             "verdict": verdict, "source": "research/screen.md", "kpis": kp, "charts": charts, "tables": tables,
             "limits": "One snapshot per market; fill share pro rata where matching is FIFO (scores are ceilings); tape mid calibrated only on BTC 15m."}]
