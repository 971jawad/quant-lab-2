"""Retrieve older gold and silver bars from the same pinned releases used in V7."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import sys,calendar
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"reaction"))
from get_data import SOURCES, get

def files(root):
    for sym in list(SOURCES)[:2]:
        tf,rev=SOURCES[sym]
        name="OANDA_"+sym
        for year in range(2006,2010):
            for month in range(1,13):
                if year==2006 and month<3:continue
                day=calendar.monthrange(year,month)[1]
                prefix=f"{year}-{month:02}"
                path=root/f"{name}_{tf}_{prefix}-01_to_{prefix}-{day}.parquet"
                yield path, f"https://huggingface.co/datasets/bunqi/{name}/resolve/{rev}/{tf}/{path.name}"

if __name__=="__main__":
    root=Path(sys.argv[1])
    root.mkdir(exist_ok=True)
    jobs=list(files(root))
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(get,jobs))
    print(sum(p.exists() for p,u in jobs),"of",len(jobs))
