"""Download earlier five-minute references for the independent cross-market check."""
from concurrent.futures import ThreadPoolExecutor
import calendar,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/"reaction"))
from get_data import SOURCES,get
def early(root):
    for sym,(tf,rev) in SOURCES.items():
        name="OANDA_"+sym
        for year in range(2006,2010):
            for m in range(1,13):
                if year==2006 and m<3:continue
                d=f"{year}-{m:02}"
                path=root/f"{name}_{tf}_{d}-01_to_{d}-{calendar.monthrange(year,m)[1]}.parquet"
                yield path,f"https://huggingface.co/datasets/bunqi/{name}/resolve/{rev}/{tf}/{path.name}"
if __name__=="__main__":
    root=Path(sys.argv[1])
    root.mkdir(exist_ok=True)
    files=list(early(root))
    with ThreadPoolExecutor(6) as pool:list(pool.map(get,files))
    print(sum(p.exists() for p,u in files),"of",len(files))
