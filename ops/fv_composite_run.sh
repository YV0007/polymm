#!/bin/bash
# 2026-11-26: the perp composite as the harness BTC source (D-070, research/fv_composite.md). Laptop: the per-venue bin
# caches first (python -m polymm.fv.composite, ~35 s a day, 0.9 GB peak), then the judges two at a time (≈ 1.3 GB each).
# Baseline rerun as perp_base9 so every comparison is same code, same data, same nine paired test days.
set -euo pipefail
cd "$(dirname "$0")/.."
DAYS=${DAYS:-2026-11-14..2026-11-24}
CORE=m0,m1,m2,m3,m4,u0,u1,b0
PY=.venv/bin/python
LOG=reports/fv/logs; mkdir -p $LOG
T0=$(date +%s); log() { echo "$(date -u +%FT%TZ) [$(( $(date +%s) - T0 )) s] $*" | tee -a $LOG/composite_run.log; }
log "start: $DAYS"
$PY -m polymm.fv.composite --days $DAYS > $LOG/composite_cache.log 2>&1 && log "venue caches ready"
run() { name=$1; shift; $PY -m polymm.fv "$@" judge --days $DAYS --feats $CORE --name $name > $LOG/$name.log 2>&1 && log "$name done" || log "$name FAILED"; }
run perp_base9 --btc-source perp &
run comp_eq    --btc-source composite --composite-weights equal &
wait
run comp_prec  --btc-source composite --composite-weights precision &
run comp_bnokx --btc-source composite --composite-weights precision --composite-venues binance_perp_bbo,okx_bbo &
wait
log "all done"; echo done > $LOG/composite_run.status
