"""Acquire public market data for local research. Verify the market directories before reuse."""
from pathlib import Path
import subprocess,calendar
from concurrent.futures import ThreadPoolExecutor
import hashlib
RAW=Path('/tmp/g13')
URLS={'gvz':'https://cdn.cboe.com/api/global/us_indices/daily_prices/GVZ_History.csv',
      'fred':'https://fred.stlouisfed.org/graph/fredgraph.csv?id=GVZCLS',
      'flow.xlsx':'https://api.spdrgoldshares.com/api/v1/historical-archive?product=gld&exchange=NYSE&lang=en',
      'chart':'https://en.sge.com.cn/graph/DayilyJzj'}
CNH='0a15c0ac11953d26f1296a0a18a5b743dbb164f1'
def files():
    yield from URLS.items()
    for year in range(2016,2027):
        for m in range(1,13):
            if year==2016 and m<4:continue
            d=f'{year}-{m:02}'
            name=f'OANDA_USDCNH_USDCNH_5_{d}-01_to_{d}-{calendar.monthrange(year,m)[1]}.parquet'
            yield name,'https://huggingface.co/datasets/bunqi/OANDA_USDCNH_USDCNH/resolve/'+CNH+'/5/'+name

def download(job):
    name,url=job
    path=RAW/name
    if not path.exists():
        subprocess.run(['curl','-fLsS','--max-time','45','--retry','3',url,'-o',str(path)+'.tmp'],check=True)
        Path(str(path)+'.tmp').rename(path)
    return name,hashlib.sha256(path.read_bytes()).hexdigest()

if __name__=='__main__':
    RAW.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(5) as pool:
        for name,digest in pool.map(download,files()):
            print(digest,name,flush=True)
