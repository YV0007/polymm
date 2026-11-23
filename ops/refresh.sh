#!/bin/bash
# Research refresh, run ON the burst server (D-063), started by ops/weekly_refresh.sh from the laptop:
#   1. fetch from the bucket: the parsed data layers (events, spot, reference, backfill) and the
#      previous run's derived reports/ (replays, .complete markers, queue/sim per-day caches);
#      then check every Parquet file is complete; stop on either failure
#   2. for every UTC day from FIRST to yesterday without a .complete marker:
#        polymm quality (replay + checks + strict clean windows) and polymm vol (σ series)
#   3. polymm fair over all days (walk-forward; refreshes the Gamma strikes/outcomes)
#   4. polymm markouts over all days
#   5. polymm queue (new days only; --reuse), polymm rewards, polymm sim (--reuse)
#   6. polymm dashboard  -> reports/dashboard/dashboard_data.json and dashboard_log/ (D-061)
#   7. push reports/ and the rewards snapshots back to the bucket, so the next run reuses them
# Writes logs/refresh.status = running | done | failed; the laptop waits on it.
# Why the bucket and not the laptop (D-063): the server sits in the bucket's datacenter (fsn1), so
# ~40 GB comes in minutes, and the laptop (8 GB RAM, small disk) holds none of it.
# Why plots are off: the reports' PNGs live in research/ (tracked); a refresh must not rewrite them.
# Why a .complete marker: a day is final once it has ended and been uploaded; a day run on partial
# data (no marker) is redone in full. The markers travel with reports/ through the bucket.
set -uo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs
LOG=logs/refresh.log
N0=$(cat "$LOG" 2>/dev/null | wc -l)   # this run's lines start after these (ERROR check at the end)
exec > >(tee -a "$LOG") 2>&1
P=.venv/bin/polymm
F=.venv/bin/polymm-feeds
FIRST=${FIRST:-2026-11-06}
STATUS=logs/refresh.status
echo running > "$STATUS"
fail() { echo "ERROR: $*"; echo failed > "$STATUS"; exit 1; }
echo "== $(date -u +%FT%TZ) start (commit $(cat DEPLOYED_COMMIT 2>/dev/null || echo ?))"

echo "-- fetch"
# Why every day of these four layers: fair, markouts and sim are walk-forward over all days.
# Why not raw/ or feeds/: no step here reads them (raw is the re-parse backup, feeds have their own
# research commands). The dashboard's GB-per-day therefore counts the parsed layers only.
$F fetch --root data --prefix events/ --prefix spot/ --prefix reference/ --prefix backfill/ | tail -1 \
  || fail "fetch of the data layers failed"
$F fetch --root . --prefix reports/ | tail -1 || fail "fetch of the reports cache failed"
.venv/bin/python -I ops/check_parquet.py data_vps || fail "damaged Parquet files (listed above)"

YDAY=$(date -u -d yesterday +%F)
DATES=()
d=$FIRST
while [[ ! "$d" > "$YDAY" ]]; do DATES+=("$d"); d=$(date -u -d "$d + 1 day" +%F); done
echo "days: ${DATES[*]}"

for d in "${DATES[@]}"; do
  out=reports/fair/$d
  [[ -f $out/.complete ]] && continue
  echo "-- $d: quality + vol"
  rm -rf "$out/replay"   # rebuild from the full day, not a partial earlier run
  if $P quality --date "$d" --data data_vps --out "$out" | tail -3 \
     && $P vol --date "$d" --data data_vps --spot-data data_vps --replay-out "$out/replay" \
          --strict "$out/clean_windows_strict.parquet" --out "$out/vol" --no-plots | tail -2; then
    touch "$out/.complete"
  else
    # Why stop here: fair, markouts and queue need every day's replay and clean windows.
    fail "$d quality/vol failed; stopping before fair/markouts/queue"
  fi
done

echo "-- fair"
$P fair "${DATES[@]}" --no-plots 2>&1 | grep -v "Sortedness\|join_asof" | tail -2 || echo "ERROR: fair failed"
echo "-- markouts"
$P markouts "${DATES[@]}" --no-plots 2>&1 | tail -2 || echo "ERROR: markouts failed"
echo "-- queue"
# Why --reuse: a finished day's probes never change; only new days are built (D-026, D-037).
$P queue "${DATES[@]}" --reuse --no-plots 2>&1 | tail -2 || echo "ERROR: queue failed"
echo "-- rewards"
# Why --sample 3: only today's reward configs/books are published; 3 REST snapshots 10 min apart
# keep the screen and the config snapshot (reference/rewards/dt=…) current (D-029). Weekly now,
# so the snapshot history has one day a week.
if [[ "${SKIP_REWARDS:-0}" != 1 ]]; then
  $P rewards "${DATES[@]}" --sample 3 --every 600 --no-plots 2>&1 | tail -2 || echo "ERROR: rewards failed"
fi
echo "-- sim"
# Why --reuse: a day's grid and walk-forward band depend only on that day and earlier ones (D-032).
if [[ "${SKIP_SIM:-0}" != 1 ]]; then
  $P sim "${DATES[@]}" --reuse --no-plots 2>&1 | grep -v "Sortedness\|join_asof" | tail -2 || echo "ERROR: sim failed"
fi
echo "-- dashboard"
$P dashboard | tail -1 || echo "ERROR: dashboard failed"

echo "-- push"
# Why push everything under reports/ (replays included, ~1 GB a day): recomputing quality + vol for
# every day each week would grow without bound; storage is ~€6.5/TB-month.
$F push --root . --prefix reports | tail -1 || fail "push of reports/ failed (results are still on the server)"
$F push --root data --prefix reference/rewards --prefix reference/rewards_books | tail -1 || echo "ERROR: push of the rewards snapshots failed"
if tail -n +$((N0 + 1)) "$LOG" | grep -q "^ERROR"; then
  echo "== $(date -u +%FT%TZ) finished with errors (see ERROR lines above)"
  echo failed > "$STATUS"
else
  echo "== $(date -u +%FT%TZ) done"
  echo done > "$STATUS"
fi
