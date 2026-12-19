"""Idempotent import of comparison data and failed candidates to the gold research archive."""
import hashlib
import sqlite3
from pathlib import Path
import pandas as pd

HERE=Path(__file__).resolve().parent


def record(db):
    for p in sorted(HERE.glob('*.csv')):
        if p.stem=='benchmark':continue
        source='refinement/'+p.name
        tf='tick' if p.stem in ('quotes','quote_marks') else 'M1/session'
        for row in pd.read_csv(p).to_json(orient='records',lines=True,double_precision=15).splitlines():
            uid=hashlib.sha256((source+row).encode()).hexdigest()
            db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?)',(uid,'XAUUSD',tf,source,row))
    db.commit()
    return db.execute("SELECT COUNT(*) FROM evidence WHERE source LIKE 'refinement/%'").fetchone()[0]


if __name__=='__main__':
    with sqlite3.connect(HERE.parent/'memory.sqlite') as db:
        count=record(db)
        assert count==record(db)
        print('V12 records',count,'after repeat import. Total',db.execute('SELECT COUNT(*) FROM evidence').fetchone()[0])
