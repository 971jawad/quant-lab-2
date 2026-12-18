"""Download monthly, version-pinned OANDA-labelled bars. Reuse prior downloads."""
import calendar
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess, sys

SOURCES={
'XAUUSD_Gold': (1,'3b2c751e94a0bb45dd527554014d522bf3ebd7fd'),
'XAGUSD_Silver': (1,'a4228cf84dc277d0d0fa2cb3926036f26a597643'),
'USB10YUSD_US-10Y-T-Note': (5,'182461da7c332ca063e7235fb17233cea75eb378'),
'EURUSD_EURUSD': (5,'dfe276cc646748bc959aea1eece17f5eaafc69dc'),
'USDJPY_USDJPY': (5,'d2082fac650f3cf5e05c2d9224f26dee0be3bf65')}

def jobs(root):
    for years in [range(2018,2027),range(2010,2018)]:
        for sym,(tf,sha) in SOURCES.items():
            k='OANDA_'+sym
            for year in years:
                for month in range(1,13):
                    d=f'{year}-{month:02}'
                    file=f'{k}_{tf}_{d}-01_to_{d}-{calendar.monthrange(year,month)[1]}.parquet'
                    yield root/file,f'https://huggingface.co/datasets/bunqi/{k}/resolve/{sha}/{tf}/{file}'

def get(pair):
    path,url=pair
    if path.exists():return
    temp=path.with_suffix('.part')
    res=subprocess.run(['curl','-fsSL','--retry','3','--max-time','50','-o',str(temp),url])
    if not res.returncode:temp.rename(path)
    else:print('missing',path,flush=True)
if __name__=='__main__':
    root=Path(sys.argv[1])
    root.mkdir(exist_ok=True)
    files=list(jobs(root))
    with ThreadPoolExecutor(6) as pool:list(pool.map(get,files))
    print('present',sum(p.exists() for p,u in files),'of',len(files))
