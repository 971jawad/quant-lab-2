"""Cache the public BLS annual release calendars for timestamp checks."""
from pathlib import Path
import subprocess,sys,time
root=Path(sys.argv[1])
root.mkdir(exist_ok=True)
for yr in range(2007,2027):
    url=f"https://www.bls.gov/schedule/{yr}/home.htm"
    dest=root/f"{yr}_home.htm"
    if not dest.exists():
        tmp=dest.with_suffix(".part")
        if subprocess.run(["curl","-fsSL","--retry","2","--max-time","20",url,"-o",str(tmp)]).returncode==0:
            tmp.rename(dest)
        time.sleep(.55)
    print(yr,dest.stat().st_size if dest.exists() else "missing",flush=True)
