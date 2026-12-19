import sqlite3,hashlib,json
import pandas as pd
from pathlib import Path
db=sqlite3.connect('memory.sqlite')
db.execute('CREATE TABLE IF NOT EXISTS evidence(id TEXT PRIMARY KEY,market TEXT, tf TEXT, source TEXT, record TEXT)')
for p in [Path('results/'+s+'.csv') for s in ['summary','selective','register']]+list(Path('specialists').glob('*.csv'))+list(Path('stress').glob('*.csv'))+list(Path('metals').glob('*.csv'))+list(Path('risk').glob('*.csv'))+list(Path('dual').glob('*.csv'))+list(Path('evidence').glob('*.csv'))+[Path('shadow.json')]:
    if not p.exists(): continue
    records=[p.read_text()] if p.suffix=='.json' else pd.read_csv(p).to_json(orient='records',lines=True,double_precision=15).splitlines()
    for row in records:
        uid=hashlib.sha256((str(p)+row).encode()).hexdigest()
        db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?)',(uid,'XAUUSD','M15',str(p),row))
db.commit()

db.execute("UPDATE evidence SET tf=coalesce(json_extract(record,'$.tf'),'unknown') WHERE source='dual/prior.csv'")
db.execute("UPDATE evidence SET tf='metadata',market='mixed' WHERE source='dual/inventory.csv'")
db.commit()
db.execute("UPDATE evidence SET tf='M1/session' WHERE source LIKE 'metals/%'")
db.execute("UPDATE evidence SET tf='tick' WHERE source='metals/ticks.csv'")
db.commit()
db.execute("UPDATE evidence SET tf='M1/session' WHERE source LIKE 'stress/%'")
db.commit()
db.execute("UPDATE evidence SET tf='M1/session' WHERE source LIKE 'specialists/%'")
db.execute("UPDATE evidence SET tf='tick' WHERE source='specialists/quotes.csv'")
db.commit()
# V6 normalized source rows; retain negative and inactive variants.
for p in sorted(Path('expansion').glob('*.csv')):
    tf='tick' if p.name in ('ticks.csv','quote_summary.csv') else 'M1/session'
    for row in pd.read_csv(p).to_json(orient='records',lines=True,double_precision=15).splitlines():
        uid=hashlib.sha256((str(p)+row).encode()).hexdigest()
        db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?)',(uid,'XAUUSD',tf,str(p),row))
db.commit()

for p in sorted(Path('reaction').glob('*.csv')) + sorted(Path('horizon').glob('*.csv')) + sorted(Path('continuation').glob('*.csv')) + sorted(Path('crossflow').glob('*.csv')):
    tf='tick' if 'tick' in p.name or 'burst' in p.name else ('M1/session' if p.parent.name=='continuation' else 'M1/M5')
    if p.name in ('calendar_audit.csv','bls_schedule.csv'):tf='calendar'
    for row in pd.read_csv(p).to_json(orient='records',lines=True,double_precision=15).splitlines():
        uid=hashlib.sha256((str(p)+row).encode()).hexdigest()
        db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?)',(uid,'XAUUSD',tf,str(p),row))
db.commit()
print('Total evidence rows',db.execute('select count(*) from evidence').fetchone()[0])
