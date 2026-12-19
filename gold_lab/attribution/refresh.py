"""Rebuild this dated study in order. No trading or network calls."""
from pathlib import Path
import os
import subprocess
import sys
ROOT = Path(__file__).resolve().parent.parent


def step(script,*args):
    print('Running',script,*args,flush=True)
    subprocess.run([sys.executable,script,*args],cwd=ROOT,check=True)


if __name__=='__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--raw',action='store_true',help='Read local bar and quote archives in /tmp')
    parser.add_argument('--standalone',action='store_true',help='Use the packaged ledger and panels')
    opts = parser.parse_args()
    if opts.raw and opts.standalone:
        parser.error('Select one input mode')
    for name in ['OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS']:
        os.environ[name]='1'
    if not opts.standalone:
        step('memory.py')
        step('attribution/ledger.py')
    if opts.raw:
        step('attribution/build.py')
        step('attribution/windows.py')
    for script in ['grid_run','review','conjectures','verify']:
        step(f'attribution/{script}.py')
    if not opts.standalone:
        step('attribution/archive.py')
    step('attribution/pool.py',*(['--standalone'] if opts.standalone else []))
    step('attribution/additions.py',*([] if opts.raw else ['--standalone']))
    step('attribution/pool_check.py')
    if not opts.standalone:
        step('memory.py')
    step('attribution/report.py')
