"""The dashboard's memory: every build is kept in git, with a readable list of what changed.

`polymm dashboard` calls `record()` after it has gathered the numbers. It compares the new
build with the previous one and writes, into the tracked folder `dashboard_log/`:

    dashboard_data.json   the full build (the exact file the page reads)
    history.json          the headline figures once per data day (the old reports/dashboard/history.json)
    changes.jsonl         one line per build that changed something: {at, commit, data_through, items}
    CHANGELOG.md          the same, newest first, for reading on GitHub or in the editor

Why git and not the artifact: the page shows only the current numbers (old ones are replaced,
on purpose), but a result that was replaced must still be recoverable. Committing the build
each time makes every past dashboard one command away:

    git log --oneline -- dashboard_log/dashboard_data.json
    git show <rev>:dashboard_log/dashboard_data.json > /tmp/old.json     # then upload to look at it

Why a diff in words: a 400 kB JSON diff is unreadable; "fv-run-gap: vs Kalman 1 s −0.047 → −0.031"
is what a reviewer wants to see each morning, and the page shows the same list on its Latest tab.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

LOG_DIR = "dashboard_log"
KEEP_ON_PAGE = 60   # change entries shipped to the page; the full list stays in changes.jsonl
MAX_ITEMS = 40      # per entry, so one noisy build can't flood the log
# Why skip these: they change on every build and say nothing a reviewer needs (the data date has its own line).
_VOLATILE = {"generated_at", "commit", "data_through", "days_recorded", "gb_recorded", "book_rows_m", "fair_test_days",
             "headline", "headline_card", "headline_title", "headline_as_of", "headline_decision",
             "last_decision", "last_decision_date", "checks_total"}  # a new decision has its own line


def decisions(path: Path) -> list[dict]:
    """Every `### D-NNN · date · title` in DECISIONS.md with its status word, newest first."""
    if not path.exists():
        return []
    out, cur = [], None
    for line in path.read_text().splitlines():
        if m := re.match(r"^### (D-\d+) · (\d{4}-\d{2}-\d{2}) · (.*)$", line):
            cur = {"id": m[1], "date": m[2], "title": m[3].strip(), "status": ""}
            out.append(cur)
        elif cur and (m := re.match(r"^- \*\*Status:\*\*\s*(.*)$", line)):
            # Why only the first word(s) before ';' or '.': the rest is commentary; the page shows a chip.
            cur["status"] = re.split(r"[;.(]", m[1].strip(), maxsplit=1)[0].strip()
    return sorted(out, key=lambda d: int(d["id"][2:]), reverse=True)


def previous(repo: Path, fallback: Path | None = None) -> dict | None:
    """The last recorded build; before the first record, the last plain build (so the first entry
    already says which results are new)."""
    for p in (repo / LOG_DIR / "dashboard_data.json", fallback):
        if p and p.exists():
            try:
                return json.loads(p.read_text())
            except json.JSONDecodeError:
                continue
    return None


def _f(v) -> str:
    if isinstance(v, bool) or v is None:
        return str(v)
    if isinstance(v, (int, float)):
        if isinstance(v, int) or float(v).is_integer() and abs(v) >= 100:
            return f"{v:,.0f}"
        return f"{v:.4g}"
    return str(v)


def _changed(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        # Why a relative tolerance: rounding noise from re-reading the same report must not log a change.
        return abs(a - b) > 1e-9 + 1e-4 * max(abs(a), abs(b))
    return a != b


def diff(prev: dict | None, new: dict) -> list[str]:
    """What changed between two builds, as short sentences."""
    k1 = new["kpis"][0]
    if prev is None:
        return [f"Log started: {len(new.get('cards', []))} result cards, {len(new.get('decisions', []))} decisions, data through {k1.get('data_through')}."]
    items: list[str] = []
    k0 = (prev.get("kpis") or [{}])[0]
    if k0.get("data_through") != k1.get("data_through"):
        items.append(f"Data through {k0.get('data_through')} → {k1.get('data_through')}.")
    # decisions
    d0 = {d["id"]: d for d in prev.get("decisions", [])}
    if "decisions" not in prev and new.get("decisions"):
        # Why one line: the first build with a decision list would otherwise log all 60 as "new".
        ds = new["decisions"]
        items.append(f"Decision list added to the dashboard: {ds[-1]['id']} … {ds[0]['id']} ({len(ds)} decisions).")
        d0 = {d["id"]: d for d in ds}
    for d in reversed(new.get("decisions", [])):
        if d["id"] not in d0:
            items.append(f"New decision {d['id']} ({d['date']}): {d['title']}")
        elif d0[d["id"]].get("status") != d.get("status"):
            items.append(f"{d['id']} status: {d0[d['id']].get('status')} → {d.get('status')}")
    # cards
    c0 = {c["id"]: c for c in prev.get("cards", [])}
    c1 = {c["id"]: c for c in new.get("cards", [])}
    for cid, c in c1.items():
        o = c0.get(cid)
        if o is None:
            items.append(f"New result · {c['tab']} · {c['title']}: {c['verdict']}")
            continue
        if o.get("status") != c.get("status"):
            items.append(f"{c['title']}: status {o.get('status')} → {c.get('status')}")
        ok = {k["label"]: k.get("value") for k in o.get("kpis", [])}
        for k in c.get("kpis", []):
            if k["label"] in ok and _changed(ok[k["label"]], k.get("value")):
                items.append(f"{c['title']} · {k['label']}: {_f(ok[k['label']])} → {_f(k.get('value'))}")
            elif k["label"] not in ok:
                items.append(f"{c['title']} · new figure {k['label']} = {_f(k.get('value'))}")
        if o.get("as_of") != c.get("as_of") and o.get("verdict") != c.get("verdict"):
            items.append(f"{c['title']}: rerun on {c.get('as_of')} — {c['verdict']}")
    for cid in c0.keys() - c1.keys():
        items.append(f"Result removed: {c0[cid].get('title', cid)}")
    # headline figures of the hand-built sections
    for key, v in k1.items():
        if key in _VOLATILE or key not in k0:
            continue
        if _changed(k0[key], v):
            items.append(f"{key}: {_f(k0[key])} → {_f(v)}")
    # checks that flipped
    ch0 = {c["check"]: c.get("ok") for c in prev.get("checks", [])}
    for c in new.get("checks", []):
        if c["check"] in ch0 and ch0[c["check"]] != c.get("ok"):
            items.append(f"Check {'now passing' if c.get('ok') else 'now FAILING'}: {c['check']} ({c.get('result')})")
        elif c["check"] not in ch0 and not c.get("ok"):
            items.append(f"New check FAILING: {c['check']} ({c.get('result')})")
    if len(items) > MAX_ITEMS:
        items = items[:MAX_ITEMS] + [f"… and {len(items) - MAX_ITEMS} more (see the git diff of dashboard_log/dashboard_data.json)"]
    return items


def _markdown(entries: list[dict]) -> str:
    lines = ["# Dashboard change log", "",
             "Written by `polymm dashboard` (src/polymm/dashboard_log.py); one entry per build that changed something, newest first.",
             "Every build is committed as `dashboard_log/dashboard_data.json`; to see an old one: "
             "`git log --oneline -- dashboard_log/dashboard_data.json`, then `ops/dashboard_at.sh <rev>`.", ""]
    for e in reversed(entries):
        lines += [f"## {e['at']} · data through {e.get('data_through')} · code {e.get('commit')}", ""]
        lines += [f"- {i}" for i in e["items"]] + [""]
    return "\n".join(lines)


def record(repo: Path, data: dict, prev: dict | None) -> list[dict]:
    """Append this build's changes to the log and store the build. Returns the entries for the page
    (newest first). Writes nothing to `changes.jsonl` when nothing changed."""
    d = repo / LOG_DIR
    d.mkdir(exist_ok=True)
    k = data["kpis"][0]
    log = d / "changes.jsonl"
    entries = [json.loads(x) for x in log.read_text().splitlines() if x.strip()] if log.exists() else []
    items = diff(prev, data)
    if items:
        entries.append({"at": k.get("generated_at"), "commit": k.get("commit"), "data_through": k.get("data_through"), "items": items})
        log.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries))
        (d / "CHANGELOG.md").write_text(_markdown(entries))
    return [{"n": i, **e, "items": e["items"]} for i, e in enumerate(entries)][::-1][:KEEP_ON_PAGE]


def store(repo: Path, data: dict) -> None:
    """Keep the exact file the page reads, pretty enough for a line-based git diff.
    Why indent=1 with sorted keys: one value per line, stable order, so `git diff` shows the
    numbers that moved instead of one 400 kB changed line."""
    p = repo / LOG_DIR / "dashboard_data.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, default=str, indent=1, sort_keys=True))
    tmp.replace(p)
