"""Consistency checks for the included results, without downloading raw prices."""
from expansion_data import OUT,np,pd
from expansion_audit import check_stops
check_stops()
def read(k):return pd.read_csv(OUT/(k+'.csv'))
s=read('search')
assert len(s)==1584*4 and s[['model','bp']].duplicated().sum()==0
assert s.query('bp==2').eligible.sum()==12
w=read('weeks')
for r in read('periods').itertuples():
    a=w[(w.period==r.period)&(w.fee==r.bp)][r.model]
    assert len(a)==r.weeks and sum(a>=100)==r.hit100
    assert np.isclose(a.sum(),r.days*r.daily)
    assert np.isclose(a.drop(a.nlargest(3).index).mean(),r.ex_top3)
f=read('frozen')
assert not (f.iloc[:,2:].sum()>1.000001).any()
p=read('execution_paths')
assert p.delay_ms.min()>=1000 if 'delay_ms' in p else (p.entry_ms-p.observe_ms).min()>=1000
assert (p.exit_ms>=p.entry_ms).all() and (p.stress<=p.ret).all()
assert p.spread.between(0,1).all() and (p.spread<=p.risk).all()
assert not ((p.extended)&(p['style']!='adaptive')).any()
d=pd.read_csv(OUT/'execution_daily.csv',index_col=0,parse_dates=True)
t=read('execution').set_index('key')
assert d.notna().all().all()
np.testing.assert_allclose((d.resample('W-FRI').sum()*10000).mean(),t.loc[d.columns].weekly,atol=1e-8)
assert not read('barriers').query("side!=0 and not eligible").shape[0]
assert read('unfilled').empty
print('Verified mechanical tests, weekly totals, cost stress, execution timing and caps')
