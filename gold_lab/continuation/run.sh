#!/bin/bash
set -euo pipefail
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python continuation/train.py "$1" earlier main
python continuation/primary.py earlier main
python continuation/discovery.py "$1" earlier main
python continuation/train.py "$2" transfer
python continuation/primary.py transfer
python continuation/discovery.py "$2" transfer
python continuation/quotes.py "$3"
python continuation/goal.py
python continuation/verify.py
python continuation/view.py
python memory.py
