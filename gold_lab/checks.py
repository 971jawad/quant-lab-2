import numpy as np
import pandas as pd
from engine import simulate,allocate,features

def bars():
    t=pd.date_range('2025-01-02 02:00',periods=6,freq='15min')
    return pd.DataFrame(dict(open=100.,high=101.,low=99.,close=100.),index=t)

def trade(first,second,side=1):
    x=bars()
    x.iloc[1]=first
    x.iloc[2]=second
    f=pd.DataFrame(dict(momentum=side,atr=1.),index=x.index)
    return simulate(x,f,'momentum',4).iloc[0]

assert trade([100,106,97,101],[100,101,99,100]).exit==98
assert trade([100,103,99,102],[102,103,99,101]).reason=='BE'
assert abs(trade([100,103,99,102],[102,103,99,101]).net)<1e-12
assert trade([100,107,99,106],[106,107,102,104]).exit==103
assert trade([100,101,99,100],[95,96,94,95]).exit==95
assert trade([100,101,97,98],[98,101,97,99],-1).reason=='BE'
x=bars()
pd.testing.assert_frame_equal(features(x).iloc[:4],features(x.iloc[:4]))
r=pd.DataFrame(np.random.default_rng(5).normal(.0005,.01,(600,4)))
w=allocate(r)
assert (w.sum(axis=1)<=1.0000001).all() and w.max().max()<=.5
pd.testing.assert_frame_equal(w.iloc[:550],allocate(r.iloc[:550]))
print('Stop ordering, gaps, break-even, trailing exits and sizing checks passed')
