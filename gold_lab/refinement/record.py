"""Keep successful and failed branches in machine-readable research memory."""
import sqlite3
from positions import HERE,pd,np,MAIN
from results import sample,blocks,stats

STEPS=[
 ('base','filter','Require 4 bp using all new inputs'),
 ('base','sizing','Forecast tiers with adverse risk cap and brake'),
 ('filter','combined','Add risk-capped sizing to full entry filter'),
 ('base','conviction','Forecast tiers alone'),
 ('filter','filter_no_tape','Remove direct local candle inputs from the second forecast'),
 ('base','filter_no_tape','Use reduced forecast to select trades at original size'),
 ('conviction','reduced_tiers','Use reduced forecast to set exposure'),
 ('base','reduced_tiers','Keep every original trade and vary exposure'),
 ('reduced_tiers','reduced_joint','Skip the lowest tier'),
 ('filter_no_tape','reduced_joint','Add sizing to reduced entry rule'),
 ('base','reduced_joint','Reduced entry rule plus sizing'),
 ('base','learned','Choose the refinement from earlier paired evidence'),
 ('combined','expanded','Add the two later windows at the original hurdle'),
 ('base','kelly_125','One-eighth Kelly with adverse risk limit'),
 ('base','kelly_250','One-quarter Kelly with adverse risk limit')]


def store():
    s=pd.read_csv(HERE/'scores.csv')
    s=s[s.period.eq('main')&s.delayed.eq(0)]
    w=pd.read_csv(HERE/'weekly.csv',parse_dates=['friday'])
    rows=[]
    for fee in [2,4,8]:
        x=w[w.period.eq('main')&w.fee.eq(fee)].set_index('friday')
        m=s[s.fee.eq(fee)].set_index('policy')
        diff=np.column_stack([(x[new]-x[old]).values for old,new,_ in STEPS])
        b=stats(diff,blocks(x.index),both=True)
        for i,(old,new,why) in enumerate(STEPS):
            a=m.loc[old];d=m.loc[new]
            rows.append([fee,old,new,why,d['mean'],b.at[i,'mean'],b.at[i,'low'],b.at[i,'high'],
                         b.at[i,'p_max'],d.dd-a.dd,d.positive-a.positive,d.hit100-a.hit100,d.ex3-a.ex3])
    changes=pd.DataFrame(rows,columns='fee prior policy change mean delta low high adjusted_p delta_dd delta_wins delta_hit100 delta_ex3'.split())
    changes.to_csv(HERE/'steps.csv',index=False)
    t,_=sample(pd.read_parquet(HERE/'forecasts.parquet'),MAIN)
    a=t[t.slot=='core'][['date','entryUTC','exitUTC','entry','exit','side','choice','raw','model','no_tape','risk','consensus','deletion_vote']].copy()
    positions=pd.read_parquet(HERE/'orders.parquet')
    for key in ['base','conviction','combined','filter_no_tape','reduced_tiers','reduced_joint','learned']:
        block=positions[positions.period.eq('main')&positions.policy.eq(key)].set_index('date')
        for c in ['exposure','pnl']:
            a[key+'_'+c]=a.date.map(block[c]).fillna(0.)
    a=a.rename(columns={'model':'full_forecast_bp','no_tape':'reduced_forecast_bp','risk':'adverse_estimate_bp','raw':'gold_return_bp'})
    a.to_csv(HERE/'decision_audit.csv',index=False)
    with sqlite3.connect(HERE/'study.sqlite') as db:
        for path in sorted(HERE.glob('*.csv')):
            pd.read_csv(path).to_sql('study_'+path.stem,db,index=False,if_exists='replace')
        for k in ['forecasts','orders']:
            data=pd.read_parquet(HERE/f'{k}.parquet')
            for c in data:
                if pd.api.types.is_datetime64_any_dtype(data[c]):
                    data[c]=data[c].astype(str)
            data.to_sql(k,db,index=False,if_exists='replace',chunksize=500)
        assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)


if __name__=='__main__':
    store()
