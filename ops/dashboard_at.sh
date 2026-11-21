#!/bin/bash
# Pull an earlier dashboard build out of git, to look at numbers the page has since replaced (D-061).
#   ops/dashboard_at.sh                 list the recorded builds (newest first)
#   ops/dashboard_at.sh <rev>           write that build to reports/dashboard/at_<rev>.json and
#                                       print its headline figures and its change entry
# To see it on the page, upload that file to the dashboard as an asset and point the datasets at it
# (docs/DASHBOARD.md, "Look at an old build"); the next morning refresh puts the current one back.
set -euo pipefail
cd "$(dirname "$0")/.."
F=dashboard_log/dashboard_data.json
if [[ $# -eq 0 ]]; then
  git log --format='%h  %ad  %s' --date=format:'%Y-%m-%d %H:%M' -- "$F"
  exit 0
fi
REV=$1
mkdir -p reports/dashboard
OUT=reports/dashboard/at_${REV}.json
git show "${REV}:${F}" > "$OUT"
.venv/bin/python -I - "$OUT" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
k = d["kpis"][0]
print(f"build {k.get('generated_at')} · data through {k.get('data_through')} · code {k.get('commit')}")
for c in d.get("cards", []):
    print(f"  [{c['status']}] {c['title']}: {c['verdict']}")
for e in (d.get("changes") or [])[:1]:
    print("changes at that build:")
    for i in e["items"]:
        print("  -", i)
print(f"-> {sys.argv[1]}")
PY
