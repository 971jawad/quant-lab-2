"""Enumerate and retain all counterfactuals. Run from the prepared inputs."""
import sqlite3
from time import monotonic
from trades import (OUT, pd, np, SIZE, REF, FEES, run, check, weeks, matrix, reduce)
from ledger import write_ledger, decisions
from inference import contrasts, blocks, stats, effects, describe

def main():
    started = monotonic()
    events,pred,sides,paths,audit = run(pd.read_parquet(OUT/'inputs.parquet'),
                                         np.load(OUT/'paths.npz')['bars'])
    gross, units = matrix(events,sides,paths)
    dates, ix = weeks(events.date)
    check(events,pred,sides,gross,units,dates,ix)
    assert (paths.exitUTC < paths.entryUTC.dt.normalize()+pd.Timedelta(days=1)).all()
    audit.to_csv(OUT/'fits.csv',index=False)
    paths.to_parquet(OUT/'exits.parquet',index=False)
    events.to_parquet(OUT/'decisions.parquet',index=False)
    np.savez_compressed(OUT/'predictions.npz',pred=pred,sides=sides)
    g = reduce(gross,ix,len(dates))
    u = reduce(units,ix,len(dates))
    count = reduce((units>0).astype(np.int16),ix,len(dates))
    del gross,units
    db = sqlite3.connect(OUT/'ledger.sqlite')
    write_ledger(db,dates,g-4*u,count)
    decisions_log = decisions(db)
    decisions_log.to_csv(OUT/'choices.csv',index=False)
    decisions_log.to_sql('choices',db,if_exists='replace',index=False)
    categories, mapping = contrasts()
    mat = blocks(dates)
    attrs, results, segments = [], [], []
    print('Prepared in',monotonic()-started,flush=True)
    for fee in [2,4,8,0]:
        w = g-fee*u
        always = -events.r240-fee*(2+events.r240/10000)
        baseline = np.bincount(ix,weights=always,minlength=len(dates))
        frame, paired = effects(w,categories,mapping,mat)
        frame['fee'] = fee
        for key,start,end in [('transfer',2008,2012),('early',2013,2017),('bridge',2018,2020),
                              ('development',2021,2025),('recent',2026,2026)]:
            keep = (dates.year>=start)&(dates.year<=end)
            frame[key] = paired[keep].mean(axis=0)
            segments.append(pd.DataFrame(dict(fee=fee,mask=np.arange(SIZE),period=key,
                weeks=keep.sum(),net=w[keep].sum(axis=0),trades=count[keep].sum(axis=0))))
        attrs.append(frame)
        s = describe(w)
        test = stats(w,mat,benchmark=baseline)
        for col in test: s[col] = test[col]
        s['mask'],s['trades'],s['fee'] = np.arange(SIZE),count.sum(axis=0),fee
        print(fee,s['mean'].max(),s['mean'].idxmax(),(s.p_max<.05).sum(),monotonic()-started,flush=True)
        results.append(s)
    grid = pd.concat(results,ignore_index=True)
    grid.to_sql('scores',db,if_exists='replace',index=False)
    pd.concat(segments).to_sql('segments',db,if_exists='replace',index=False)
    attribution = pd.concat(attrs,ignore_index=True)
    attribution.to_csv(OUT/'effects.csv',index=False,float_format='%.10g')
    attribution.to_sql('effects',db,if_exists='replace',index=False)
    grid.to_csv(OUT/'grid.csv.gz',compression={'method':'gzip','mtime':0},index=False,float_format='%.10g')
    db.close()

if __name__ == '__main__':
    main()
