"""Start early enough for the frozen 08:45 decision without using its exit budget."""
from datetime import datetime, time as wall_time
from zoneinfo import ZoneInfo
from pathlib import Path
import json, os, time

NY = ZoneInfo('America/New_York')
STATE = Path(__file__).resolve().parent.parent/'docs/gold-ny/state.json'

def plan(s, when):
    local = when.astimezone(NY)
    if s['position'] is not None:
        return True, 0
    if local.weekday() >= 5 or s.get('lastSession') == local.date().isoformat():
        return False, 0
    if not wall_time(4, 10) <= local.time() < wall_time(20):
        return False, 0
    # The observer returns immediately if more than 100 minutes early.
    launch = local.replace(hour=7, minute=15, second=0, microsecond=0)
    return True, max(0, (launch-local).total_seconds())

if __name__=='__main__':
    run, delay = plan(json.loads(STATE.read_text()),datetime.now(NY))
    print(f"Run {run}, staging delay {delay:.1f} seconds",flush=True)
    if delay:
        time.sleep(delay)
    with open(os.environ['GITHUB_OUTPUT'],'a') as file:
        print('start='+str(run).lower(),file=file)
