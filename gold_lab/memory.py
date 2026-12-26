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

# Archive V11 comparisons once, without importing the original evidence a second time.
# Dated strategy-level inputs for the selector are rebuilt by attribution/archive.py.
for name in ('fits','choices','effects','accounts','sessions','quote_summary',
             'quote_intervals','quarterly','portfolio','portfolio_weeks','incremental',
             'families','survival','path_counts','archive_sources','grid'):
    path = Path('attribution')/(name+('.csv.gz' if name=='grid' else '.csv'))
    if not path.exists():
        continue
    tf = 'portfolio' if name in ('quarterly','portfolio','portfolio_weeks','incremental',
                                 'families','survival','archive_sources') else 'M1/session'
    if name.startswith('quote_'):
        tf = 'tick'
    for row in pd.read_csv(path).to_json(orient='records',lines=True,double_precision=15).splitlines():
        uid=hashlib.sha256((str(path)+row).encode()).hexdigest()
        db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?)',(uid,'XAUUSD',tf,str(path),row))
db.commit()
print('Including attribution rows',db.execute('SELECT COUNT(*) FROM evidence').fetchone()[0])
db.close()

# V12 stores losing tests alongside their dated comparison records and decision audit.
if Path('refinement/scores.csv').exists():
    from refinement.archive_results import record as record_refinements
    with sqlite3.connect('memory.sqlite') as research_db:
        print('V12 evidence rows',record_refinements(research_db))

# V13 keeps quarterly inputs, losing branches and execution checks.
if Path('frontier/scores.csv').exists():
    from frontier.archive_results import record as record_frontier
    with sqlite3.connect('memory.sqlite') as research_db:
        print('V13 evidence rows',record_frontier(research_db))
