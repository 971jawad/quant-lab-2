"""Audit history truncation, capital use, and next-quarter attribution."""
import sqlite3
from pool import OUT,OOS,FEES,history,allocate,WEIGHTS,np,pd


def check(db):
    alloc = pd.read_sql('SELECT * FROM v11_allocations',db)
    assert (alloc.groupby('quarter')[WEIGHTS].sum()<=1+1e-8).all().all()
    assert (alloc[WEIGHTS]>=-1e-9).all().all()
    audit = pd.read_csv(OUT/'quarterly.csv')
    assert (alloc.groupby('quarter').eligible.sum().values==audit.positive).all()
    assert not alloc[(alloc.quarter.str.startswith('2026'))&alloc.name.str.startswith('dual/')].shape[0]
    # Physically remove all later observations from an independent copy.
    sample = sqlite3.connect(':memory:')
    sample.execute('CREATE TABLE v11_archive_daily(date TEXT,name TEXT,p2 REAL,p4 REAL)')
    rows = db.execute("SELECT date,name,p2,p4 FROM v11_archive_daily WHERE date<'2024-12-25'").fetchall()
    sample.executemany('INSERT INTO v11_archive_daily VALUES(?,?,?,?)',rows)
    r = allocate(*history(sample,pd.Timestamp('2025-01-01')))
    saved = alloc[alloc.quarter=='2025Q1'].set_index('name')
    assert r.index.equals(saved.index)
    np.testing.assert_allclose(r[WEIGHTS],saved[WEIGHTS],atol=1e-9)
    # Removing the leader's prior evidence must actually change the next choice.
    winner = r.index[r.best_prior.eq(1)].item()
    sample.execute('DELETE FROM v11_archive_daily WHERE name=?',(winner,))
    changed = allocate(*history(sample,pd.Timestamp('2025-01-01')))
    replacement = changed.index[changed.best_prior.eq(1)].item()
    assert winner!=replacement
    print('2025 Q1 truncation preserved weights. Removing',winner,'changed choice to',replacement)
    daily = pd.read_sql('SELECT * FROM v11_archive_daily',db,parse_dates=['date'])
    daily['quarter'] = daily.date.dt.to_period('Q').astype(str)
    past = alloc[alloc.any_gain>0].copy()
    next_q = daily.groupby(['quarter','name'])[['p2','p4','p8']].sum().add_prefix('next_')
    past = past.join(next_q,on=['quarter','name']).fillna(0)
    past['family'] = past.name.str.split('/').str[0]
    past['next_win'] = past.next_p2>0
    past['next_loss'] = past.next_p2<0
    past['idle_or_even'] = past.next_p2==0
    for fee in FEES:
        past['weighted'+str(fee)] = past['next_p'+str(fee)]*past.any_gain
    past.to_csv(OUT/'survival.csv',index=False)
    overall = past.groupby('family').agg(selected=('name','size'),distinct=('name','nunique'),
        positive=('next_win','sum'),negative=('next_loss','sum'),zero=('idle_or_even','sum'),
        contribution=('weighted2','sum'),stress=('weighted4','sum'))
    overall.to_csv(OUT/'families.csv')
    result = pd.read_csv(OUT/'portfolio.csv')
    for fee in FEES:
        prior = result[(result.model=='any_gain')&(result.fee==fee)].iloc[0]
        np.testing.assert_allclose(past['weighted'+str(fee)].sum(),prior.fixed_mean*prior.weeks,atol=1e-7)
    print('Previous positive selections',len(past),'distinct',past.name.nunique())
    print(overall.sum().to_dict())
    reuse = pd.read_csv(OUT/'reuse.csv.gz',parse_dates=['entryUTC','exitUTC','date'])
    for name,t in reuse.groupby('model'):
        assert not (t.exitUTC>t.entryUTC.shift(-1)).any()
        assert len(t)==audit[name+'_filled'].sum()
        np.testing.assert_allclose(t.p2,t.side*(t.exit/t.entry-1)*10000-2*(1+t.exit/t.entry),atol=1e-7)
    weekly = pd.read_csv(OUT/'portfolio_weeks.csv',parse_dates=['friday'])
    for v in result.itertuples():
        s = weekly[weekly.fee==v.fee].set_index('friday')[v.model]
        np.testing.assert_allclose(s.sum()+1e4,v.ending)
        assert (s>=100).sum()==v.hit100 and len(s)==196
    return past


if __name__=='__main__':
    with sqlite3.connect(OUT/'ledger.sqlite') as db:
        check(db)
