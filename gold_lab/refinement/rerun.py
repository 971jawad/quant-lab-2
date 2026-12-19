"""Rebuild the study from its offline input files. Optional raw rebuild uses V11 and local archives."""
from pathlib import Path
import os
import subprocess
import sys
import argparse

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--raw',action='store_true')
    raw=parser.parse_args().raw
    for name in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:
        os.environ[name]='1'
    folder=Path(__file__).resolve().parent
    for k in ['build','learn','choices','results','challenge','quotes','verify','record','report']:
        if k=='build' and not raw:
            continue
        subprocess.run([sys.executable,k+'.py',*(['--raw'] if k=='quotes' and raw else [])],
                       cwd=folder,check=True)
