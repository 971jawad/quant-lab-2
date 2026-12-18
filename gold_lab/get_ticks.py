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
with ThreadPoolExecutor(5) as pool:
    list(pool.map(get,['Snail000/Tickmill-XAUUSD-Ticks/resolve/main/'+k for k in Path('specialists/files.txt').read_text().splitlines()]))
