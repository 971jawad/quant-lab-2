from expansion_sim import *
import sys
extended=len(sys.argv)>2
ext=sys.argv[2] if extended else None
suffix='_extended' if extended else ''
g=load_market(sys.argv[1],ext)
x=pd.read_csv(OUT/f'signals{suffix}.csv',parse_dates=['date'])
if extended:
    assert (OUT/'frozen.csv').exists()
    x=x[x.date>'2026-09-30']
data,cost,tape=simulate(g,x,extended)
if not extended:
    baseline=pd.read_csv('specialists/daily1.csv',index_col=0,parse_dates=True)
    for m in [240,525,630,780]:
        k=f'{m}:v5:now:time'
        dif=(data[k]-cost[k]-baseline[f'{m}_expansion_tree8']).abs()
        print(m,'mismatches',sum(dif>1e-10),max(dif))
        assert not (dif>1e-10).any()
else:
    cols=list(pd.read_csv(OUT/'frozen.csv').model)
    data=data[cols]
    cost=cost[cols]
data.to_parquet(OUT/f'gross{suffix}.parquet')
cost.to_parquet(OUT/f'cost{suffix}.parquet')
tape.to_parquet(OUT/f'paths{suffix}.parquet')
