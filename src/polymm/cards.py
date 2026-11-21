"""Result cards: the one contract between a research stage and the dashboard.

A card is a small dict that says what a stage found *now*: a verdict sentence, a few headline
numbers, 0–3 charts and 0–3 tables, the decision it belongs to and its status. Every package
that has results ships a `card.py` with

    def build(repo: Path) -> list[dict]

reading only that stage's own report files (never recomputing research). `polymm dashboard`
imports every `polymm.<pkg>.card` it finds, validates each card and puts them all under the
`cards` key of the dashboard file; the page draws any card with one generic renderer.

Why this shape:
- **No shared file to edit.** Four sections (D-055 … D-060) waited for days because every new
  section meant editing `dashboard.py` and the page, which another chat was always changing.
  A stage now adds a card by adding a file inside its own package.
- **Replace, not accumulate.** A card has one id; a rerun of the stage rebuilds it and the new
  numbers replace the old ones on the page. The old ones are not lost: every dashboard build is
  committed to `dashboard_log/` (see `dashboard.log_version`), so any earlier state is a
  `git show` away.
- **Status is explicit.** `current` cards headline the page; `parked` / `superseded` ones stay
  visible under their tab but are marked, so a stale result can't pass for a live one.

Schema (keys not listed are rejected, so a typo fails loudly instead of silently not drawing):

    id        str   unique, kebab-case; the page's link anchor
    tab       str   tab title the card is grouped under ("Fair-value forecast")
    order     int   position of the tab and the card inside it (smaller first)
    title     str
    status    "current" | "partial" | "parked" | "superseded"
    decision  str   "D-060" (or "" when there is none yet)
    as_of     str   ISO date the result was produced (the report file's date)
    period    str   the data it covers, in words ("13 days, 2026-11-07 → 11-19")
    verdict   str   one or two sentences, numbers filled from the data
    source    str   the research note to read ("research/fv_gap.md")
    kpis      list  {label, value, unit?, fmt?, se?, tone?, note?}
    charts    list  {title, kind: line|bar, x_label, y_label, x_log?, zero?, note?,
                     series: [{name, points: [[x, y] or [x, y, lo, hi]]}]}   (bar: x is a label)
    tables    list  {title, note?, columns: [{key, label, fmt?}], rows: [{...}]}
    next      str?  what the stage does next
    limits    str?  the caveats that change how the numbers read
"""
from __future__ import annotations

import csv
import importlib
import math
import pkgutil
from datetime import datetime, timezone
from pathlib import Path

STATUSES = ("current", "partial", "parked", "superseded")
TONES = ("good", "bad", "neutral")
FMTS = ("int", "f1", "f2", "f3", "f4", "cents", "pct", "pct1", "usd", "ms", "text", "signed2", "signed3")
_REQUIRED = {"id", "tab", "order", "title", "status", "decision", "as_of", "period", "verdict", "source"}
_OPTIONAL = {"kpis", "charts", "tables", "next", "limits"}


# ---------- small builders a card.py uses ----------

def clean(v):
    """JSON-safe scalar: NaN/inf → None, floats rounded to 6 significant digits.
    Why: the dashboard file is written with allow_nan=False (a NaN would break the page's JSON
    parse), and 15-digit floats only bloat the file and the git log of it."""
    if isinstance(v, float):
        if not math.isfinite(v):
            return None
        return float(f"{v:.6g}")
    return v


def read_csv(path: Path) -> list[dict]:
    """Rows of a CSV with numbers parsed. Why not polars here: cards read tiny summary tables and
    must keep working even where a column is mixed text/number (e.g. 'inf' bucket edges)."""
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            row = {}
            for k, v in r.items():
                if v is None or v == "":
                    row[k] = None
                    continue
                low = v.strip().lower()
                if low in ("true", "false"):
                    row[k] = low == "true"
                    continue
                try:
                    row[k] = int(v)
                except ValueError:
                    try:
                        row[k] = clean(float(v))  # "NaN"/"inf" parse here and become None
                    except ValueError:
                        row[k] = v
            out.append(row)
    return out


def file_date(*paths: Path) -> str:
    """The newest modification date of the given report files, as the card's `as_of`."""
    ts = max((p.stat().st_mtime for p in paths if p.exists()), default=None)
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d") if ts else ""


def kpi(label: str, value, unit: str = "", fmt: str = "f2", se=None, tone: str = "neutral", note: str = "") -> dict:
    d = {"label": label, "value": clean(value), "fmt": fmt, "tone": tone}
    if unit:
        d["unit"] = unit
    if se is not None:
        d["se"] = clean(se)
    if note:
        d["note"] = note
    return d


def table(title: str, columns: list[tuple], rows: list[dict], note: str = "") -> dict:
    """columns: (key, label) or (key, label, fmt). Only the named keys are kept per row."""
    cols = [{"key": c[0], "label": c[1], **({"fmt": c[2]} if len(c) > 2 else {})} for c in columns]
    keep = [c["key"] for c in cols]
    t = {"title": title, "columns": cols, "rows": [{k: clean(r.get(k)) for k in keep} for r in rows]}
    if note:
        t["note"] = note
    return t


def chart(title: str, kind: str, series: list[dict], x_label: str, y_label: str, x_log: bool = False,
          zero: bool = True, note: str = "") -> dict:
    c = {"title": title, "kind": kind, "x_label": x_label, "y_label": y_label, "x_log": x_log, "zero": zero,
         "series": [{"name": s["name"], "points": [[clean(v) for v in p] for p in s["points"]]} for s in series]}
    if note:
        c["note"] = note
    return c


# ---------- validation and collection ----------

def validate(card: dict) -> list[str]:
    """Every way a card can be malformed, as messages. Empty list = valid."""
    err = []
    keys = set(card)
    if missing := _REQUIRED - keys:
        err.append(f"missing {sorted(missing)}")
    if extra := keys - _REQUIRED - _OPTIONAL:
        err.append(f"unknown keys {sorted(extra)}")
    if card.get("status") not in STATUSES:
        err.append(f"status {card.get('status')!r} not in {STATUSES}")
    for k in card.get("kpis") or []:
        if not {"label", "value"} <= set(k):
            err.append(f"kpi without label/value: {k}")
        if k.get("fmt", "f2") not in FMTS:
            err.append(f"kpi fmt {k.get('fmt')!r}")
        if k.get("tone", "neutral") not in TONES:
            err.append(f"kpi tone {k.get('tone')!r}")
    for c in card.get("charts") or []:
        if c.get("kind") not in ("line", "bar"):
            err.append(f"chart kind {c.get('kind')!r}")
        if not c.get("series"):
            err.append(f"chart {c.get('title')!r} has no series")
    for t in card.get("tables") or []:
        if not t.get("columns"):
            err.append(f"table {t.get('title')!r} has no columns")
    return err


def builders() -> list[str]:
    """Every `polymm.<pkg>.card` module. Why discovery instead of a list: adding a card must not
    need an edit anywhere outside the stage's own package (see module docstring)."""
    import polymm
    out = []
    for m in pkgutil.iter_modules(polymm.__path__):
        if m.ispkg and importlib.util.find_spec(f"polymm.{m.name}.card") is not None:
            out.append(f"polymm.{m.name}.card")
    return sorted(out)


def collect(repo: Path, previous: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    """Build every card. Returns (cards, checks).

    Why fall back to the previous card on failure: a builder can break when a report file moves;
    the page should then keep showing the last good card, flagged as stale by a failed check,
    rather than silently drop a result."""
    prev = {c["id"]: c for c in previous or []}
    cards, chk, seen = [], [], set()
    for mod in builders():
        try:
            built = importlib.import_module(mod).build(repo)
        except Exception as e:  # noqa: BLE001 — any failure is reported, never fatal
            chk.append({"area": "cards", "check": f"{mod} builds", "result": f"{type(e).__name__}: {e}"[:200], "ok": False})
            olds = [c for c in prev.values() if c.get("_module") == mod]
            cards += olds
            seen |= {c["id"] for c in olds}
            continue
        for c in built:
            errs = validate(c)
            if c.get("id") in seen:
                errs.append("duplicate id")
            chk.append({"area": "cards", "check": f"card {c.get('id')} is valid", "result": "; ".join(errs) or "ok", "ok": not errs})
            if errs:
                continue
            seen.add(c["id"])
            cards.append({**c, "_module": mod})
    cards.sort(key=lambda c: (c["order"], c["id"]))
    return cards, chk
