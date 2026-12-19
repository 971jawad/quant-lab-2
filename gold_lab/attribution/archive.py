"""Materialize comparable daily dollars and timestamped orders from the original evidence table."""
import json
import sqlite3
import pandas as pd
import numpy as np
from trades import OUT

DATES = pd.bdate_range('2021-01-01','2026-09-30')
FEES = [2,4,8]
BOOKS = {
    'crossflow/standard_trades.csv':'cross',
    'crossflow/standard_bls_trades.csv':'repricing',
    'crossflow/short_trades.csv':'shorts',
    'continuation/development_trades.csv':'continuation',
    'continuation/recent_trades.csv':'continuation',
    'continuation/main_secondary_trades.csv':'secondary',
    'expansion/trades.csv':'expansion',
    'stress/fills.csv':'stress',
    'reaction/main_trades.csv':'reaction',
    **{'horizon/'+name+'trades.csv':'horizon' for name in ['','grid_','rank_','segments_','timing_']}
}
WIDE = ['specialists/daily2.csv','specialists/daily4.csv','specialists/daily8.csv',
        'dual/daily4.csv','dual/daily8.csv']


def source(db,name):
    # The JSON actually archived is the source of truth, including for daily series.
    query = """SELECT id,record FROM evidence WHERE source=? AND
            substr(coalesce(json_extract(record,'$.date'), json_extract(record,'$.time'),
                            json_extract(record,'$."Unnamed: 0"')),1,10) BETWEEN ? AND ?"""
    result = db.execute(query,(name,'2021-01-01','2026-09-30'))
    return pd.DataFrame([{**json.loads(r),'evidence_id':key} for key,r in result])


def trades(df,kind):
    if kind in ('cross','repricing'):
        df = df[df.family==kind].copy()
    if kind=='horizon':
        label = df.family+'/'+df.policy
    elif kind=='reaction':
        label = 'selected'
    elif kind=='stress':
        df['side'] = df.direction
        label = df['style']+'/'+df.side.astype(str)
    else:
        label = df.model if 'model' in df else df.policy
    if kind=='expansion':
        assert df.allowed.all()
        df['entry'],df['exit'] = df.px,df.exitPx
    df['name'] = kind+'/'+label
    for c in ['entryUTC','exitUTC']:
        df[c] = pd.to_datetime(df[c],utc=True)
    df['date'] = pd.to_datetime(df.date)
    assert df.side.abs().eq(1).all() and df.entry.gt(0).all() and df.exit.gt(0).all()
    assert (df.exitUTC>=df.entryUTC).all()
    assert (df.exitUTC.dt.tz_localize(None)-df.date<pd.Timedelta(days=7)).all()
    raw = (df.exit/df.entry-1)*10000
    for fee in FEES:
        z = raw*df.side-fee*(2+raw/10000)
        if fee==2 and 'net2' in df and kind!='reaction':
            np.testing.assert_allclose(z,df.net2,atol=1e-6)
        df['p'+str(fee)] = z
    return df[['evidence_id','name','date','entryUTC','exitUTC','side','entry','exit','p2','p4','p8']]


def wide(df,kind):
    key = 'time' if kind=='dual' else 'Unnamed: 0'
    df = df.set_index(key).drop(columns='evidence_id')
    df.index = pd.to_datetime(df.index)
    assert df.index.is_unique
    if kind=='dual':
        use = [k for k in df if k.startswith(('top_','bottom_','joint_'))]
    else:
        use = [k for k in df if k[0].isdigit() and '_event_' not in k]
    x = df[use].sort_index()*1e4
    assert np.isfinite(x.values).all()
    return x.add_prefix(kind+'/')


def prepare(db):
    logs,frames,tapes = [],[],{}
    for filename in [*BOOKS,*WIDE]:
        data = source(db,filename)
        before = len(data)
        if filename in BOOKS:
            f = trades(data,BOOKS[filename])
            frames.append(f)
            count,rows = f.name.nunique(),len(f)
        else:
            kind = filename.split('/')[0]
            fee = int(filename[-5])
            tapes[kind,fee] = wide(data,kind)
            count,rows = tapes[kind,fee].shape[1],before
        logs.append([filename,before,rows,count])
    orders = pd.concat(frames,ignore_index=True).sort_values(['name','entryUTC'])
    orders = orders.drop_duplicates(['name','entryUTC','exitUTC','side','entry','exit'])
    # If a legacy rule overlaps itself, reserve the first fill and reject later arrivals.
    accepted = []
    for _,block in orders.groupby('name'):
        end = pd.Timestamp.min.tz_localize('UTC')
        for r in block.itertuples():
            if r.entryUTC>=end:
                accepted.append(r.Index)
                end = r.exitUTC
    skipped = len(orders)-len(accepted)
    orders = orders.loc[accepted]
    assert orders.date.isin(DATES).all()
    tapes['dual',2] = 1.5*tapes['dual',4]-.5*tapes['dual',8]
    values = []
    for fee in FEES:
        paid = orders.pivot_table(index='date',columns='name',values='p'+str(fee),aggfunc='sum')
        book = pd.concat([paid,tapes['dual',fee],tapes['specialists',fee]],axis=1)
        assert book.columns.is_unique
        values.append(book.reindex(DATES).fillna(0).rename_axis(index='date',columns='name').stack().rename('p'+str(fee)))
    day = pd.concat(values,axis=1)
    day = day[day.abs().sum(axis=1)>0].reset_index()
    assert ((day.p2+1e-7>=day.p4)&(day.p4+1e-7>=day.p8)).all()
    audit = pd.DataFrame(logs,columns='source dated_rows retained_rows streams'.split())
    audit.to_csv(OUT/'archive_sources.csv',index=False)
    print('Retrieved',audit.dated_rows.sum(),'rows, retained',len(orders),'orders;',skipped,'self overlaps')
    print(day.groupby(day.name.str.split('/').str[0]).name.nunique())
    print(len(day),day.name.nunique())
    for k in ['date','entryUTC','exitUTC']:
        orders[k] = orders[k].astype(str)
    day.date = day.date.dt.strftime('%Y-%m-%d')
    # The persistent archive and standalone study use the identical dated SQL representation.
    for target in [db,sqlite3.connect(OUT/'ledger.sqlite')]:
        for key,frame in [('archive_orders',orders),('archive_daily',day),('archive_sources',audit)]:
            frame.to_sql('v11_'+key,target,if_exists='replace',index=False)
        target.execute('CREATE UNIQUE INDEX v11_day ON v11_archive_daily(date,name)')
        target.execute('CREATE INDEX v11_time ON v11_archive_orders(date,entryUTC)')
        target.commit()
        if target is not db:
            target.close()


if __name__=='__main__':
    with sqlite3.connect(OUT.parent/'memory.sqlite') as db:
        prepare(db)
