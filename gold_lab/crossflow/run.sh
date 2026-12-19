#!/bin/bash
set -euo pipefail
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
bars=$1
early=$2
quotes=$3
calendars=$4
python crossflow/clock_check.py "$bars" "$early"
for block in standard transfer; do
    src=$bars
    if [[ $block == transfer ]]; then src=$early; fi
    python crossflow/panel.py "$src" "$block" "$quotes/forex_factory_cache.csv"
    python crossflow/score.py "$block"
    python crossflow/releases.py "$src" "$block" "$calendars"
done
python crossflow/shorts.py "$bars" "$early"
python crossflow/tape.py "$quotes"
python crossflow/bursts.py "$quotes"
python crossflow/limits.py "$bars" "$early" "$quotes"
python crossflow/pooled.py
python crossflow/risk.py
python crossflow/verify.py
python crossflow/view.py
python memory.py
