#!/bin/zsh
# Weekly (Sunday, scheduled task polymm-dashboard-refresh) or on demand: the research refresh on a
# burst server, from the laptop (D-063).
#   ops/weekly_refresh.sh            up → ops/refresh.sh on the server → wait → pull results → commit
#                                    dashboard_log/ → down. Log: logs/weekly_refresh.log
# The server fetches its data from the bucket, computes, pushes reports/ back to the bucket and
# writes logs/refresh.status; this side only waits and collects the small results
# (reports/ without the replays, dashboard_log/). Typical cost: 1–3 h × €0.38.
# Why the code is the last commit: burst.sh ships `git archive HEAD` (D-042); uncommitted edits in
# the tree do not run there.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
mkdir -p logs
LOG=logs/weekly_refresh.log
exec > >(tee -a "$LOG") 2>&1
B=(zsh ops/burst.sh)
TTL=${TTL:-8}
echo "== $(date -u +%FT%TZ) start (HEAD $(git rev-parse --short HEAD))"
# Why the trap: whatever fails below, the server is deleted (a forgotten one costs €9/day); its
# own TTL timer is the second guard if this laptop dies first.
trap '"${B[@]}" down' EXIT
"${B[@]}" up --ttl "$TTL" || { echo "ERROR: burst server did not come up"; exit 1; }
# Why forward these: `bg` runs the command through ssh, which carries no environment, so the knobs
# refresh.sh already understands (SKIP_SIM, SKIP_REWARDS, WITH_CHECKS, FETCH_WORKERS) are unreachable
# from here unless they are written into the command line. Defaults = refresh.sh's own.
"${B[@]}" bg "SKIP_SIM=${SKIP_SIM:-0} SKIP_REWARDS=${SKIP_REWARDS:-0} WITH_CHECKS=${WITH_CHECKS:-0} FETCH_WORKERS=${FETCH_WORKERS:-64} bash ops/refresh.sh" \
  || { echo "ERROR: could not start the refresh"; exit 1; }

# Why poll a status file and not hold one ssh session: a Wi-Fi drop or a sleeping laptop would
# kill a long session (and the job with it); the job runs detached, this loop just looks.
st=running; t0=$(date +%s)
while [[ $st == running || -z $st ]]; do
  sleep 60
  st=$("${B[@]}" q 'cat logs/refresh.status 2>/dev/null' 2>/dev/null | tr -d '[:space:]')
  if (( $(date +%s) - t0 > (TTL * 3600 - 900) )); then echo "ERROR: still running near the TTL; giving up"; st=timeout; break; fi
done
"${B[@]}" q 'grep -E "^(== |-- |ERROR)" logs/refresh.log' || true
echo "refresh status: $st after $(( ($(date +%s) - t0) / 60 )) min"
"${B[@]}" pull || echo "ERROR: pull of the results failed"
[[ $st == done ]] || { echo "ERROR: the refresh did not finish cleanly (status $st); dashboard_log not committed"; exit 1; }

# Why commit here (D-061): every build is kept in git as dashboard_log/. A pathspec commit records
# only that folder, so other chats' staged or edited files are left alone. Not pushed.
if [[ -n "$(git status --porcelain -- dashboard_log)" ]]; then
  THRU=$(.venv/bin/python -I -c "import json; print(json.load(open('dashboard_log/dashboard_data.json'))['kpis'][0]['data_through'])" 2>/dev/null)
  git add -- dashboard_log && git commit -q -m "dashboard: build $(date -u +%FT%H:%MZ), data through ${THRU:-?}" -- dashboard_log \
    && echo "committed dashboard_log ($(git rev-parse --short HEAD))" || echo "WARN: dashboard_log commit failed (left uncommitted)"
else
  echo "dashboard_log unchanged"
fi
# The scheduled task uploads reports/dashboard/dashboard_data.json to the dashboard; the pull above
# brought this run's build there. Its time is printed so the task can check it is fresh.
ls -la reports/dashboard/dashboard_data.json
echo "== $(date -u +%FT%TZ) done"
