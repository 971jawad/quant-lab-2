"""Keep failures, decisions and successful variants once in the parent research archive."""
from pathlib import Path
import sqlite3,hashlib
import pandas as pd
HERE=Path(__file__).resolve().parent


def record(db):
    for p in sorted(HERE.glob('*.csv')):
        if p.stem=='reference':continue
        source='frontier/'+p.name
        tf='M1/session'
        if p.stem in ('execution','alignment'):tf='tick'
        if p.stem in ('sleeves','weights','allocation','allocation_weeks','simulation','realized'):tf='portfolio'
        records=pd.read_csv(p).to_json(orient='records',lines=True,double_precision=15).splitlines()
        db.executemany('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?)',(
            (hashlib.sha256((source+row).encode()).hexdigest(),'XAUUSD',tf,source,row) for row in records))
    db.commit()
    return db.execute("SELECT count(*) FROM evidence WHERE source LIKE 'frontier/%'").fetchone()[0]


if __name__=='__main__':
    path=HERE.parent/'memory.sqlite'
    assert path.is_file()
    with sqlite3.connect(path) as db:
        n=record(db)
        assert n==record(db)
        print('V13 records',n,'after repeat import. Total',db.execute('SELECT count(*) FROM evidence').fetchone()[0])
