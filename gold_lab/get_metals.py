from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import calendar,subprocess,sys
folder=Path(sys.argv[1])
folder.mkdir(exist_ok=True)
def get(path):
    dest=folder/path.split('/')[-1]
    if not dest.exists():
        tmp=dest.with_suffix('.tmp')
        if subprocess.call(['curl','-fsSL','--retry','2','--max-time','60','https://huggingface.co/datasets/'+path,'-o',str(tmp)])==0:tmp.rename(dest)
        else: print('missing',path)
paths=['Ehsanrs2/Forex_Factory_Calendar/resolve/main/forex_factory_cache.csv']
for k in ['OANDA_XAUUSD_Gold','OANDA_XAGUSD_Silver']:
    for y in range(2018,2026):
        for m in range(1,13):
            d=f'{y}-{m:02}'
            paths.append(f'bunqi/{k}/resolve/main/1/{k}_1_{d}-01_to_{d}-{calendar.monthrange(y,m)[1]}.parquet')
with ThreadPoolExecutor(6) as pool:list(pool.map(get,paths))
paths=[f'Snail000/Tickmill-XAUUSD-Ticks/resolve/main/ticks/XAUUSD_202509{d:02d}.parquet' for d in range(1,31) if calendar.weekday(2025,9,d)<5]
with ThreadPoolExecutor(4) as pool:list(pool.map(get,paths))
