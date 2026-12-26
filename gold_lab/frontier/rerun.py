"""Offline study rebuild. Raw mode requires the documented upstream sources."""
from pathlib import Path
import os,subprocess,sys,argparse

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--raw',action='store_true')
    raw=parser.parse_args().raw
    for k in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[k]='1'
    folder=Path(__file__).resolve().parent
    steps=(['prepare'] if raw else [])+['nominate','evaluate']+(['ticks','marks'] if raw else [])
    for step in steps+['execution','allocation','late','verify','store','report']:
        subprocess.run([sys.executable,step+'.py',*(['--raw'] if raw and step=='late' else [])],cwd=folder,check=True)
