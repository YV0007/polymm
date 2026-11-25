"""Markdown tables for research/fv_sim_rung3.md from reports/sim_fv/table.csv and summary.csv (no recomputation)."""
import json
import polars as pl

T = pl.read_csv("reports/sim_fv/table.csv")
S = pl.read_csv("reports/sim_fv/summary.csv")
meta = json.load(open("reports/sim_fv/meta.json"))
order = {"base": 0, "mid": 1, "W2 1s": 2, "W2 0.25s": 3}


def f(x, d=2, plus=False):
    if x is None:
        return "–"
    return f"{x:+.{d}f}" if plus else f"{x:.{d}f}"


for block in ("test", "lockbox"):
    for mdl in ("pess", "matched"):
        g = T.filter((pl.col("block") == block) & (pl.col("model") == mdl)).sort(pl.col("variant").replace_strict(order, return_dtype=pl.Int64))
        if not g.height:
            continue
        nd = g["days"][0]
        print(f"\n**{block} ({nd} day{'s' if nd != 1 else ''}), {mdl} fills**\n")
        print("| variant | windows | fills | shares | ① spread | ② adverse | ③ inventory | ④ rebate | ①+②+④ / window ± SE | Δ vs base / window ± SE | days won | ② / share (¢) | worst window |")
        print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in g.iter_rows(named=True):
            dlt = "–" if r["variant"] == "base" else f"{f(r['diff_per_window'], 3, True)} ± {f(r['diff_se'], 3)}"
            won = "–" if r["variant"] == "base" else f"{r['days_won']}/{nd}"
            print(f"| {r['variant']} | {r['windows']} | {r['fills']} | {r['shares']:.0f} | {f(r['c1_spread'])} | {f(r['c2_adverse'])} | {f(r['c3_inventory'])} | {f(r['c4_rebate'])} | "
                  f"{f(r['mm_per_window'], 3, True)} ± {f(r['mm_se'], 3)} | {dlt} | {won} | {f(r['c2_per_share_c'])} | {f(r['worst_window'])} |")

print("\n**Per day, pessimistic fills: ①+②+④ per window (Δ vs base)**\n")
days = sorted(S["date"].unique())
print("| day | fold | " + " | ".join(v for v in order) + " |")
print("|---|---|" + "---|" * len(order))
for d in days:
    g = S.filter((pl.col("date") == d) & (pl.col("model") == "pess"))
    cells = []
    for v in order:
        r = g.filter(pl.col("variant") == v)
        if not r.height:
            cells.append("–"); continue
        r = r.row(0, named=True)
        cells.append(f"{r['mm_per_window']:+.3f}" if v == "base" else f"{r['mm_per_window']:+.3f} ({r['mm_minus_base_per_window']:+.3f})")
    print(f"| {d[5:]} | {g['fold'][0] if g.height else ''} | " + " | ".join(cells) + " |")

print("\n**Streams (per day meta): ticks and the whole-second difference to base, ¢**\n")
print("| day | variant | ticks | mean(p − p_base) | RMS | mean abs |")
print("|---|---|---|---|---|---|")
for d, m in meta["days"].items():
    for v, s in m["streams"].items():
        if v == "base":
            continue
        print(f"| {d[5:]} | {v} | {s['ticks']} | {f(s['diff_vs_base_mean_c'], 3, True)} | {f(s['diff_vs_base_rms_c'], 3)} | {f(s['diff_vs_base_mean_abs_c'], 3)} |")
print("\npeak RSS GB per day:", {d: m["peak_rss_gb"] for d, m in meta["days"].items()})
print("day seconds:", {d: m["day_s"] for d, m in meta["days"].items()})
