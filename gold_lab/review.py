"""Build a decision register and check the selected rule on later candles."""
import json
from engine import *

def check(x,source,start):
    f=features(x)
    f['high']=(x.close>x.high.rolling(1800).max().shift()).astype(int).shift()
    f.atr=f.atr.clip(lower=x.close.shift()*.0025)
    for cost in [4,8]:
        a=simulate(x,f,'high',cost)
        a=a[a.entry_time>=pd.Timestamp(start)]
        print(source,start,cost,len(a),round(a.net.sum()*10000,2),a.reason.value_counts().to_dict())
        a.to_csv(f'results/{source}_check_{cost}.csv',index=False)

def register():
    frames=[pd.read_csv('results/'+s+'.csv') for s in ['summary','selective']]
    r=pd.concat(frames)
    ledger=Path('../research/ledger.jsonl')
    if ledger.exists():
        prior=[json.loads(line) for line in ledger.read_text().splitlines()]
        pd.DataFrame([x for x in prior if x.get('inst')=='XAUUSD']).to_csv('results/prior_gold.csv',index=False)
    decisions=[]
    for k,g in r.groupby('model'):
        stress=g[g.side_bp==8]
        reasons=[]
        if stress.CAGR.min()<=0: reasons.append('nonpositive stressed period')
        if stress.DD.min()<-.12: reasons.append('drawdown over 12%')
        if stress.flat.max()==stress.days.max():reasons.append('inactive window')
        decisions.append(dict(model=k,worst_stress_CAGR=stress.CAGR.min(),worst_stress_DD=stress.DD.min(),
                              decision='reject' if reasons else 'paper review',reasons=', '.join(reasons)))
    pd.DataFrame(decisions).to_csv('results/register.csv',index=False)

if __name__=='__main__':
    register()
    x=pd.read_parquet(sys.argv[1])
    x.index=pd.to_datetime(x.time,unit='s')
    check(x.loc['2025':],'archive','2026-01-01')
    state=json.loads(Path('../docs/gold-m15/state.json').read_text())
    x=pd.DataFrame(state['bars']['xauusd'],columns='time open high low close volume'.split())
    x.index=pd.to_datetime(x.time,unit='ms')
    check(x,'dukascopy',str(x.index[1801]))
