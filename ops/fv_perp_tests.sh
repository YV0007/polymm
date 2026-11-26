#!/bin/bash
# 2026-11-26 evening tests on the perp (research/fv_perp_tests.md). Laptop: day tables two at a time (≈ 1.3 GB peak each),
# then the judges one after another (≈ 2–4 min each). Baseline first so every run compares with the same code.
set -euo pipefail
cd "$(dirname "$0")/.."
DAYS=${DAYS:-2026-11-14..2026-11-24}
CORE=m0,m1,m2,m3,m4,u0,u1,b0
PY=.venv/bin/python
LOG=reports/fv/logs; mkdir -p $LOG
T0=$(date +%s); log() { echo "$(date -u +%FT%TZ) [$(( $(date +%s) - T0 )) s] $*" | tee -a $LOG/perp_tests.log; }
days=$($PY -c "from polymm.fv.__main__ import parse_days; print(' '.join(parse_days('$DAYS')))")
log "start: $DAYS, hash $($PY -c "from polymm.fv import config as C; print(C.config_hash())")"
# Why no shared build: the DayStore cache keys the per-day sufficient statistics by the feature list, so each judge
# builds its own day tables (≈ 3 s a day on the laptop, D-066 smoke test); two judges at a time fit the 8 GB.
run() { name=$1; feats=$2; $PY -m polymm.fv judge --days $DAYS --feats $feats --name $name > $LOG/$name.log 2>&1 && log "$name done" || log "$name FAILED"; }
run perp_base      $CORE &
run perp_t1_scale  $CORE,r0 &
wait
run perp_t2_twap   w0,w1,w2,w3,w4,u0,u1,b0 &
run perp_t3_dir    m0t,m0a,m1,m2,m3,m4,u0,u1,b0 &
wait
log "all done"; echo done > $LOG/perp_tests.status
