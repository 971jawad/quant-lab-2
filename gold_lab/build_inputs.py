from expansion_data import *
import sys
extension=sys.argv[2] if len(sys.argv)>2 else None
if extension and not (OUT/'frozen.csv').exists():raise RuntimeError('Freeze discovery first')
days=pd.bdate_range('2018-01-01','2026-12-10' if extension else '2026-09-30')
g,s=read_pair(sys.argv[1],extension)
prepared=prepare(g)
previous=pd.read_csv('specialists/directions.csv',index_col=0,parse_dates=True)
parts=[]
for m in CLOCKS:
    a,labels=signals(g,s,prepared,days,m)
    if m in [240,525,630,780]:
        available=g.open.reindex(stamp(previous.index,m+1)).notna().values
        np.testing.assert_equal(a.loc[previous.index,'v5'].values*available,previous[f'{m}_expansion_tree8'].values)
    parts.append(pd.concat([a,labels],axis=1).assign(clock=m))
x=pd.concat(parts).rename_axis('date').reset_index().query("date>='2021-01-01'")
if extension:
    old=pd.read_csv(OUT/'signals.csv',parse_dates=['date'])
    prior=x[x.date<='2026-09-30'].reset_index(drop=True)
    pd.testing.assert_frame_equal(prior.drop(columns='actual'),old.drop(columns='actual'),check_dtype=False,rtol=1e-9,atol=1e-11)
x.to_csv(OUT/('signals_extended.csv' if extension else 'signals.csv'),index=False)
