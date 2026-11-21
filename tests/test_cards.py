"""Result cards and the dashboard change log (D-061)."""
from __future__ import annotations

import json
from pathlib import Path

from polymm import dashboard_log
from polymm.cards import builders, chart, clean, collect, kpi, read_csv, table, validate


def _card(**kw) -> dict:
    c = {"id": "x", "tab": "T", "order": 1, "title": "X", "status": "current", "decision": "D-1", "as_of": "2026-11-20",
         "period": "p", "verdict": "v", "source": "s", "kpis": [kpi("a", 1.0)], "charts": [], "tables": []}
    c.update(kw)
    return c


def test_validate_catches_typos_and_bad_status():
    assert validate(_card()) == []
    assert any("unknown keys" in e for e in validate(_card(verdikt="oops")))
    assert any("status" in e for e in validate(_card(status="live")))
    assert any("fmt" in e for e in validate(_card(kpis=[{"label": "a", "value": 1, "fmt": "nope"}])))


def test_clean_makes_json_safe():
    assert clean(float("nan")) is None and clean(float("inf")) is None
    assert clean(0.123456789) == 0.123457
    json.dumps(chart("t", "line", [{"name": "s", "points": [[1, float("nan")]]}], "x", "y"), allow_nan=False)


def test_read_csv_parses_numbers_nan_and_text(tmp_path: Path):
    p = tmp_path / "a.csv"
    p.write_text("k,n,f,t,b\none-sided,3,0.5,NaN,true\n")
    r = read_csv(p)[0]
    assert r == {"k": "one-sided", "n": 3, "f": 0.5, "t": None, "b": True}


def test_table_keeps_only_named_columns():
    t = table("t", [("a", "A", "int")], [{"a": 1, "b": 2}])
    assert t["rows"] == [{"a": 1}] and t["columns"][0]["fmt"] == "int"


def test_every_shipped_builder_is_discovered():
    mods = builders()
    for m in ("polymm.fv.card", "polymm.takers.card", "polymm.competitors.card", "polymm.screen.card"):
        assert m in mods


def test_collect_falls_back_to_previous_card_when_a_builder_breaks(monkeypatch, tmp_path: Path):
    import polymm.cards as C

    monkeypatch.setattr(C, "builders", lambda: ["polymm.no_such_module.card"])
    prev = [{**_card(id="old"), "_module": "polymm.no_such_module.card"}]
    cards, chk = collect(tmp_path, prev)
    assert [c["id"] for c in cards] == ["old"]
    assert chk and chk[0]["ok"] is False


def test_diff_reports_new_results_moved_figures_and_flipped_checks():
    base = {"kpis": [{"data_through": "2026-11-19", "tests_passed": 10}], "cards": [_card()],
            "decisions": [{"id": "D-1", "date": "d", "title": "t", "status": "active"}],
            "checks": [{"check": "c1", "ok": True, "result": "ok"}]}
    new = json.loads(json.dumps(base))
    new["kpis"][0].update(data_through="2026-11-20", tests_passed=11)
    new["cards"][0]["kpis"][0]["value"] = 2.0
    new["cards"].append(_card(id="y", title="Y"))
    new["decisions"].insert(0, {"id": "D-2", "date": "d", "title": "new one", "status": "active"})
    new["checks"][0].update(ok=False, result="bad")
    items = dashboard_log.diff(base, new)
    text = "\n".join(items)
    assert "Data through 2026-11-19 → 2026-11-20" in text
    assert "New decision D-2" in text
    assert "X · a: 1 → 2" in text
    assert "New result · T · Y" in text
    assert "tests_passed: 10 → 11" in text
    assert "now FAILING: c1" in text
    assert dashboard_log.diff(base, base) == []          # nothing changed → nothing logged


def test_record_appends_only_when_something_changed(tmp_path: Path):
    data = {"kpis": [{"generated_at": "t1", "commit": "abc", "data_through": "2026-11-20"}], "cards": [], "decisions": [], "checks": []}
    e1 = dashboard_log.record(tmp_path, data, None)
    assert len(e1) == 1 and "Log started" in e1[0]["items"][0]
    e2 = dashboard_log.record(tmp_path, data, data)
    assert len(e2) == 1                                  # unchanged build adds no entry
    assert (tmp_path / "dashboard_log" / "CHANGELOG.md").exists()


def test_decisions_parse_ids_dates_and_status(tmp_path: Path):
    p = tmp_path / "D.md"
    p.write_text("### D-001 · 2026-11-05 · First\n- **Status:** active.\n\n### D-002 · 2026-11-06 · Second\n- **Status:** parked; see D-3\n")
    d = dashboard_log.decisions(p)
    assert [x["id"] for x in d] == ["D-002", "D-001"]
    assert d[0]["status"] == "parked" and d[1]["status"] == "active"
