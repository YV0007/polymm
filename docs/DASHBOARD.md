# Research dashboard

One page for every number Yehor reviews: **https://claude.ai/artifact/Lp6FVttHUNMFGWziGZ5uBk** (private, a claude.ai Dashboard artifact). Decision D-025.

## What goes on it

The dashboard is the review surface: it shows **what is true now**. A rerun replaces the old numbers on the page; the old ones are kept in git (see "History and rollback"). A chat that produces a result worth tracking makes it appear there in the same session, before reporting back.

- **Belongs:** each stage's headline numbers and the 1–3 charts that carry its finding (held-out where anything is fitted, with standard errors), its Gate verdicts, and every automated check that can pass or fail.
- **Doesn't belong:** exploration, intermediate tables, anything not reproducible from a `polymm` command.
- Ask Yehor before removing a section someone else added.

## Layout

- **Header** (compact since 2026-11-21): title + build stamp on one row, the newest current result in one line (filled from the cards, never typed), six small tiles (days recorded, book events, current results, last decision, checks failing, tests).
- **Latest** (first tab): every result card newest first (click opens it), the change list of every build, and every decision with its status.
- **Results**: one card per research stage, grouped by its `tab` field (Fair-value forecast, Counterparties, Market selection, …). Drawn by one generic renderer; nothing on this tab is typed by hand.
- The older hand-built tabs (Data, Nowcast, Fair value v1, …, Checks) stay as they are. Parked work is labelled (S4, S5 → D-053).

## How it is built

```
ops/weekly_refresh.sh  (laptop) burst server up → ops/refresh.sh there → wait → pull results → commit dashboard_log/
                       (only that folder; never pushed) → server down (D-063)
ops/refresh.sh         (burst server) fetch data + last reports/ from the bucket → quality + vol per new day → fair
                       → markouts → queue → rewards → sim → polymm dashboard → push reports/ back to the bucket
polymm dashboard       src/polymm/dashboard.py → reports/dashboard/dashboard_data.json (one file, all sections)
                       + every polymm.<pkg>.card found (src/polymm/cards.py) → key "cards"
                       + docs/DECISIONS.md → key "decisions"; what changed since the last build → key "changes"
                       + the same build into dashboard_log/ (src/polymm/dashboard_log.py)
scheduled task         polymm-dashboard-refresh, Sundays 10:00 Vienna (or "Run now" for an on-demand refresh): runs
                       ops/weekly_refresh.sh, uploads the file, repoints every dataset whose source is dashboard_data.json
```

The page lives in the artifact's store, not in this repo: `files/index.html` holds the HTML and scripts, one `datasets/<key>` document per section says it reads key `<key>` of the uploaded file, and a `dash.loader('<key>', …)` line in the page picks that key out. Rows reach the page flattened to two levels, so the `cards` loader sends each card's kpis/charts/tables as one JSON string (`body`) and the renderer parses it back; the `changes` loader does the same with `items`.

## Adding a result (the normal way: a card)

A stage adds itself to the dashboard with **one file in its own package** and no edit to `dashboard.py` or the page (D-061):

1. Write `src/polymm/<pkg>/card.py` with `build(repo: Path) -> list[dict]`. Read only that stage's own report files (`reports/<pkg>/…` or `research/<pkg>/…`); never recompute research there. Use the helpers in `src/polymm/cards.py` (`kpi`, `chart`, `table`, `read_csv`, `file_date`); the schema is in its docstring. Fill the verdict sentence from the data (f-strings), so a rerun can't leave stale words. One card per result; a stage whose runs pile up (the fair-value harness) builds one card per run plus a ladder card.
2. Run `.venv/bin/polymm dashboard`. The new card shows in `dashboard_log/CHANGELOG.md` as "New result · …"; a malformed one fails the check "card <id> is valid".
3. Upload and repoint as below (or wait for the Sunday refresh). The card appears on Latest and under its tab with no page change.
4. When a result is parked or superseded, change the card's `status`; it stays visible, marked, and drops out of the header. The fair-value card derives the status from the run's BTC source (`run.json` → `btc_source`): runs on the Binance perp are current, runs on the spot are superseded (D-066); the ladder table shows both with the source and the days, and "best rung" is chosen among the current ones only.

## Upload and repoint (after any `polymm dashboard`)

Artifact tool: `publish` with the dashboard url, `file_path` = `reports/dashboard/dashboard_data.json`, `asset: true`. Then repoint every dataset whose `source.name` is `dashboard_data.json` to the new `/_blob/<id>` (one ArtifactData batch of pinned updates, at most 50 per batch), exactly as step 3 of the scheduled task does.

## History and rollback

Every build is in git under `dashboard_log/`: `dashboard_data.json` (the exact file the page reads, one value per line so `git diff` shows the numbers that moved), `history.json` (headline figures per data day), `changes.jsonl` + `CHANGELOG.md` (what changed, in words).

- What changed and when: `dashboard_log/CHANGELOG.md`, or the Latest tab.
- List every recorded build: `ops/dashboard_at.sh`.
- Get one back: `ops/dashboard_at.sh <rev>` writes `reports/dashboard/at_<rev>.json` and prints its cards and changes.
- **Look at an old build on the page:** upload that file as an asset and repoint the datasets to it (as above); the next refresh puts the current build back.

## Hand-built sections (older)

The sections built before D-061 are hand-written in the page. Prefer a card for anything new; edit these only to fix them.

### Changing a hand-built section

1. **Data.** In `build()` in `src/polymm/dashboard.py`, add a key to the `data` dict: a list of flat row objects (numbers rounded, no NaN). Read from the stage's report outputs under `reports/`, never recompute research there. Add a headline field to `kpis`, and to the `history` snapshot, if it should show at the top or be tracked over time. Run `.venv/bin/polymm dashboard`.
2. **Upload.** Artifact tool: `publish` with the dashboard url, `file_path` = `reports/dashboard/dashboard_data.json`, `asset: true`. Then repoint all `dashboard_data.json` datasets to the new `/_blob/<id>`, as step 3 of the scheduled task does.
3. **Dataset.** ArtifactData `set` on `datasets/<key>`: `title`, one-sentence `description`, `source: {kind: "file", url: <the new /_blob url>, name: "dashboard_data.json", format: "json"}`, `updated: {at, by: "Claude"}`, `schedule`, `staleAfterHours: 48`, `edit: {via: "claude", at}`. The weekly task picks it up automatically from then on.
4. **Page.** Read `files/index.html` first (ArtifactData `get`): someone may have changed it since. Before writing, read the type's guides with Artifact `read`, paths `artifact-type/reference/one-writer.md` and `artifact-type/reference/design-defaults.md`. Then:
   - add `dash.loader('<key>', {description: …, fn: ({answer}) => answer.<key>})` next to the others;
   - add a `<section class="pm-sec" id="…" hidden>` (eyebrow, `h2`, cards) and its drawing in the same style, plus its tab: a `<a class="pm-pill" href="#…">` in `.pm-nav` (see "Tabs" below);
   - every number or chart has `data-source="<key>"`, `data-field`, and `data-row`/`data-where` or a table `data-row-key`;
   - static words go in the HTML, data-decided values in `data-draw` elements;
   - charts clamp every mark to their axes (the svg is clipped);
   - write with an `update` of `edit` first, then `str_replace` on the `text` field, each pinned with `if_version`.
5. **Check.** Read ArtifactData `data/users/me` on the dashboard: `runs` lists failed loads and marks whose shown value differs from the data; `check` says whether the page passed. Both appear only while someone has the page open.

## Tabs

The header and the KPI strip stay on top; below them exactly one `<section class="pm-sec">` shows at a time, the others carry `hidden` (a hidden section loads no data and draws nothing until it opens).

- Each pill in `.pm-nav` is `<a class="pm-pill" href="#<section id>">`. A small script after the loaders opens the clicked section, hides the rest, marks the pill with `aria-current="page"` and calls `dash.setLink(id)`, so a copied link (`…/Lp6FVttHUNMFGWziGZ5uBk#fair`) opens that tab. With no hash the first section (Latest) opens; a hash naming an element inside a section (a card id) opens its section and scrolls to it.
- Sub-tabs: sections that share `data-group="<g>"` form one tab. The top pill points at the group's first section; a `<nav class="pm-subnav" data-group="<g>">` holds one pill per section and shows only while that group is open. Today only Nowcast is grouped (S0 `nowcast`, S1 `nowcast-s1`, S2 `nowcast-s2`, S3 `nowcast-s3`, S4 `nowcast-s4`, S5 `nowcast-s5`).
- The script finds everything with `querySelectorAll`, so adding a section needs no script change: the section with `hidden`, its pill, and `data-group` if it belongs under a sub-tab row.

## Plots

The committed research PNGs sit in a closed `<details class="pm-details pm-plots" id="<section id>-plots">` at the end of their section, under the live cards. To add one:

1. Upload it: Artifact `publish` with the dashboard url, `asset: true`, `file_paths: ["research/<stage>/<name>.png"]`. The result gives `/_blob/<id>`. Re-uploading a changed PNG gives a new id; point the page at it.
2. Add a figure inside that section's `.pm-plotgrid` (create the `<details>` block if the section has none), and bump the count in its `<summary>`:
   `<figure class="pm-fig"><a href="/_blob/<id>" target="_blank" rel="noopener"><img src="/_blob/<id>" alt="<title>" loading="lazy"></a><figcaption><b><title>.</b> <one line from the research note: what it shows></figcaption></figure>`
3. Write the page as in step 4 above (read `files/index.html` first, `str_replace` pinned with `if_version`).

Folder → section: `research/s0` → `nowcast`, `s1` → `nowcast-s1`, `s2` → `nowcast-s2`, `s3` → `nowcast-s3`, `s4` → `nowcast-s4`, `s5` → `nowcast-s5`, `fair_value` → `fair`, `adverse_selection` → `markouts` (the decision curve → `model`), `queue_fill` → `queue`, `rewards` → `rewards`, `simulator` → `sim`, `strategy_diagnosis` → `diagnosis`.

Style: dark page, silver gradient title, monospace numbers and uppercase labels, pill tabs, one section per research stage. Series colours: mid `#8b8b95`, microprice `#5ab0f0`, book `#3dd6c0`, fair value `#a78bfa`, raw model `#f47c8c`, highlight `#f5c451`.
