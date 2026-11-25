#!/bin/bash
# D-066: the fair-value harness on the Binance perp, with the spot as the control on the same days, on the burst
# server (ops/burst.sh). Day tables of both sources are built in parallel (one process per day, the DayStore cache is
# keyed by day + features + config hash, and the hash differs by source), then the two judges run side by side, then
# the perp stream at all eight horizons for every day with ≥ MIN_TRAIN_DAYS training days before it.
#
#   ops/burst.sh bg 'DAYS=2026-11-14..2026-11-24 ops/fv_perp_run.sh'     then  ops/burst.sh log
#
# Why one process per day for the build: a perp day is ~90 M bookTicker rows; the reader reduces it hour by hour
# (fv/data.py venue_bins), so one day peaks at a few GB and six at once fit the 64 GB ccx43 with room to spare.
set -euo pipefail
cd "$(dirname "$0")/.."
DAYS=${DAYS:-2026-11-14..2026-11-24}
FEATS=${FEATS:-m0,m1,m2,m3,m4,u0,u1,b0}
PAR=${PAR:-3}  # parallel day builds per source
PY=.venv/bin/python
LOG=reports/fv/logs; mkdir -p $LOG
T0=$(date +%s)
log() { echo "$(date -u +%FT%TZ) [$(( $(date +%s) - T0 )) s] $*" | tee -a $LOG/perp_run.log; }

days=$($PY -c "from polymm.fv.__main__ import parse_days; print(' '.join(parse_days('$DAYS')))")
first=$(echo $days | awk '{print $1}'); last=$(echo $days | awk '{print $NF}')
stream_first=$(echo $days | awk '{print $3}')  # the third day is the first with two training days before it
log "start: days $first → $last, feats $FEATS, perp hash $($PY -c "from polymm.fv import config as C; print(C.config_hash())") spot hash $($PY -c "from polymm.fv import config as C; C.set_btc_source('spot'); print(C.config_hash())")"

for src in perp spot; do
  ( echo $days | tr ' ' '\n' | xargs -P $PAR -I{} sh -c "$PY -m polymm.fv --btc-source $src build --days {} --feats $FEATS > $LOG/build_${src}_{}.log 2>&1 || echo 'FAILED {}'" ) &
done
wait
grep -l "Error\|Traceback" $LOG/build_*.log && log "WARNING: a build failed, see the files above" || true
log "day tables built ($(ls $LOG/build_*.log | wc -l) builds)"

( $PY -m polymm.fv --btc-source perp judge --days $DAYS --feats $FEATS --name perp_bands_bend --leak > $LOG/perp_bands_bend.log 2>&1 && log "perp judge done" || log "perp judge FAILED" ) &
( $PY -m polymm.fv --btc-source spot judge --days $DAYS --feats $FEATS --name spot_bands_bend_1114 --leak > $LOG/spot_bands_bend_1114.log 2>&1 && log "spot judge done" || log "spot judge FAILED" ) &
wait

$PY -m polymm.fv.stream --btc-source perp --days $stream_first..$last --train-days $DAYS --feats $FEATS --out reports/fv/stream_perp > $LOG/stream_perp.log 2>&1 && log "perp stream done ($stream_first → $last)" || log "perp stream FAILED"
log "all done"
echo done > $LOG/perp_run.status
