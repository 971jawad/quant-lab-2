#!/bin/bash
set -euo pipefail
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python horizon/forecast.py "$1"
python horizon/evaluate.py
python horizon/grid.py "$1"
python horizon/extensions.py
python horizon/timing.py "$1"
python horizon/ticks.py "$2"
python horizon/verify.py
python horizon/view.py
python memory.py
