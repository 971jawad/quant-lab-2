#!/bin/bash
set -euo pipefail
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python reaction/panel.py "$1"
python reaction/study.py
python reaction/panel.py "$1" --back
python reaction/study.py --back
