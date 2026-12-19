"""Separate earlier research context from dated evidence usable for sequential choice."""
import sqlite3
import json
from trades import OUT, NAMES, SIZE, REF, np, pd


def snapshot():
    db = sqlite3.connect(f"file:{OUT.parent/'memory.sqlite'}?mode=ro",uri=True)
    summary = pd.read_sql("""SELECT source, count(*) AS records FROM evidence
                              WHERE source NOT LIKE 'attribution/%' GROUP BY source ORDER BY source""",db)
    summary.to_csv(OUT/'inventory.csv',index=False)
    def read(source,where='1'):
        rows = db.execute(f"SELECT id,record FROM evidence WHERE source=? AND {where}",(source,))
        return pd.DataFrame([dict(**json.loads(record),source_id=uid) for uid,record in rows])
    cohort = read('crossflow/short_trades.csv',"json_extract(record,'$.model')='all_shorts'")
    assert len(cohort)==400
    cohort.sort_values('entryUTC')[['entryUTC','exitUTC','entry','exit','score','net2','source_id']].to_csv(
        OUT/'reference.csv',index=False)
    read('metals/components.csv').to_csv(OUT/'legacy_components.csv',index=False)
    read('crossflow/pooled.csv',"json_extract(record,'$.fee') IN (2,4,8)").to_csv(
        OUT/'legacy_pooled.csv',index=False)
    count = db.execute("""WITH t AS (SELECT json_extract(record,'$.entryUTC') AS en,
       json_extract(record,'$.exitUTC') AS ex,json_extract(record,'$.side') AS s,
       json_extract(record,'$.date') AS d FROM evidence WHERE source='crossflow/standard_trades.csv')
       SELECT count(*), count(distinct d), (SELECT count(*) FROM (SELECT distinct en,ex,s FROM t)) FROM t""").fetchone()
    print(summary.records.sum(),len(summary),count)
    pd.DataFrame([count],columns=['rows','dates','distinct_entry_exit_side']).to_csv(OUT/'overlap.csv',index=False)
    db.close()


def write_ledger(db, weeks, net4, counts):
    for name in ['inventory','legacy_components','legacy_pooled','reference','overlap']:
        pd.read_csv(OUT/f'{name}.csv').to_sql(name,db,if_exists='replace',index=False)
    variants = pd.DataFrame({'mask':np.arange(SIZE)})
    for i, key in enumerate(NAMES):
        variants[key] = (variants['mask'].to_numpy()>>i)&1
    variants.to_sql('variants',db,index=False,if_exists='replace')
    # Only completed Friday weeks enter annual selection. The full 2010 boundary
    # observation belongs to 2009's partial last week, outside the ranking era.
    frames = []
    for yr in sorted(set(weeks.year)):
        rows = weeks.year == yr
        x = net4[rows]
        top = np.sort(x.clip(min=0),axis=0)[-3:][::-1]
        top = np.pad(top,((0,3-len(top)),(0,0)))
        frames.append(pd.DataFrame(dict(year=yr,mask=np.arange(SIZE),weeks=len(x),
            through=weeks[rows].max().date().isoformat(),trades=counts[rows].sum(axis=0),
            net=x.sum(axis=0),squares=(x*x).sum(axis=0),w1=top[0],w2=top[1],w3=top[2])))
    pd.concat(frames).to_sql('annual4',db,if_exists='replace',index=False)
    db.execute('CREATE UNIQUE INDEX annual_key ON annual4(year,mask)')
    db.commit()


def history(db, year, start):
    # No later observations or summary-table rankings are visible in this query.
    rows = db.execute("""SELECT mask,weeks,trades,net,squares,w1,w2,w3 FROM annual4
                         WHERE year>=? AND year<? AND through<? ORDER BY year,mask""",
                      (start,year,f'{year:04d}-01-01')).fetchall()
    r = np.array(rows).reshape(year-start,SIZE,8)
    assert (r[:,:,0] == np.arange(SIZE)).all()
    n, count, total, ss = r[:,:,1:5].sum(axis=0).T
    best = np.sort(r[:,:,5:].transpose(1,0,2).reshape(SIZE,-1),axis=1)[:,-3:].sum(axis=1)
    stderr_total = np.sqrt(np.maximum(0,(ss-total**2/n)*n/(n-1)))
    return count,total,best,stderr_total,total-best-stderr_total


def choose(score, method):
    if method=='grid':
        return [int(np.argmax(score))]
    assert method in ('top_down','bottom_up')
    path = [REF if method=='top_down' else 0]
    while True:
        base = path[-1]
        options = [base^(1<<k) for k in range(len(NAMES))
                   if bool((base>>k)&1)==(method=='top_down')]
        if not options:
            return path
        best = max(options,key=lambda j:(score[j],-j))
        if score[best] <= score[base]+1e-9:
            return path
        path.append(best)


def decisions(db):
    moves = []
    for year in range(2016,2027):
        for mode,start in [('anchored',2013),('rolling',year-3)]:
            count,total,best,se,score = history(db,year,start)
            rank = np.where(count>=30,score,-np.inf)
            for method in ['bottom_up','top_down','grid']:
                path = choose(rank,method)
                m = path[-1]
                verdict = 'sample' if count[m]<30 else 'stress' if score[m]<=0 else 'trade'
                moves.append([year,mode,method,start,int(count[m]),total[m],best[m],se[m],score[m],
                         (rank>0).sum(),m,verdict,m if verdict=='trade' else -1,'>'.join(map(str,path))])
    return pd.DataFrame(moves,columns=('year memory method start past_trades net4 best3 se_total score '
                                     'admissible candidate status mask path').split())


if __name__ == '__main__':
    snapshot()
