import pandas as pd,numpy as np
d=pd.read_csv('metals/daily.csv',index_col=0)
rng=np.random.default_rng(31)
i=(rng.integers(len(d),size=(3000,(len(d)+19)//20,1))+np.arange(20)).reshape(3000,-1)[:,:len(d)]%len(d)
rows=[]
for k in d:
    v=d[k].values*10000
    delta=v-d.all_0_False.values*10000
    rows.append([k,v.mean(),*np.quantile(v[i].mean(1),[.025,.975]),delta.mean(),*np.quantile(delta[i].mean(1),[.025,.975])])
p=pd.DataFrame(rows,columns='model avg low high change change_low change_high'.split())
p.to_csv('metals/paired.csv',index=False)
print(p[p.model.str.contains('remove_sessions|all_1_True')].round(3))
q=pd.read_csv('metals/ticks.csv')
assert (q.correlation>.95).all() and (q.ask>=q.bid).all()
a=q.pivot(index='day',columns='NY_hour',values=['bid','ask']).dropna()
mid=(a.ask+a.bid)/2
drag=(mid[15]/mid[10]-a.bid[15]/a.ask[10])*10000
print(len(a),drag.median(),drag.max())
assert d.index.is_unique and d.notna().all().all()
