"""Archive study data locally without distributing the original market archives."""
import json,sqlite3,pandas as pd
from pathlib import Path
ROOT=Path(__file__).resolve().parent


def store():
    with sqlite3.connect(ROOT/'study.sqlite') as db:
        for p in sorted(ROOT.glob('*.csv')):
            if p.stem=='sleeves':continue  # Already created by the allocator
            pd.read_csv(p).to_sql(p.stem,db,index=False,if_exists='replace')
        for k in ['positions','predictions','quote_orders']:
            a=pd.read_parquet(ROOT/(k+'.parquet'))
            for c in a.select_dtypes(include=['datetimetz','datetime']):a[c]=a[c].astype(str)
            a.to_sql(k,db,index=False,if_exists='replace')
        db.execute('CREATE UNIQUE INDEX forecast_key ON predictions(date,slot)')
        db.execute('CREATE UNIQUE INDEX allocation_key ON weights(quarter,slot)')
        db.execute('CREATE UNIQUE INDEX score_key ON scores(period,fee,policy)')
        pd.DataFrame([json.loads((ROOT/'nomination.json').read_text())]).to_sql('nominations',db,index=False,if_exists='replace')
        assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
        print('Study tables',db.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0])

if __name__=='__main__':store()
