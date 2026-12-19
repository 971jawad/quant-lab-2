"""Reconstruct announcement clocks independently of consensus-feed placeholders."""
from panel import ROOT,Path,pd,np,sys,inputs,SYMBOLS,FLOORS,NY,pressure,outcome,BLOCKS,PERIODS
from engine import fill,selected
from score import assess
import re,html,hashlib
from datetime import datetime

TITLES={"Employment Situation":"jobs","Consumer Price Index":"cpi","Producer Price Index":"ppi"}
SPLITS={"transfer":PERIODS["transfer"],"early":PERIODS["early"],"bridge":PERIODS["bridge"],
        "development":("2021-01-01","2025-03-31"),"late":("2025-04-01","2026-11-06")}


def schedule(root):
    result=[]
    for year in range(2008,2027):
        raw=(root/f"{year}_home.htm").read_bytes()
        digest=hashlib.sha256(raw).hexdigest()
        text=raw.decode("utf-8",errors="replace")
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>",text,re.I|re.S):
            fields=re.findall(r"<td\b[^>]*>(.*?)</td>",row,re.I|re.S)
            if len(fields)!=3:continue
            cells=[" ".join(html.unescape(re.sub("<[^>]*>"," ",s)).split()) for s in fields]
            for title,key in TITLES.items():
                if cells[2].startswith(title+" for ") and cells[1] in ["08:30 AM","8:30 AM"]:
                    d=datetime.strptime(cells[0],"%A, %B %d, %Y")
                    assert d.year==year
                    result.append([d,key,cells[2],cells[1],f"https://www.bls.gov/schedule/{year}/home.htm",digest])
    s=pd.DataFrame(result,columns="date release label time_ET source sha256".split()).sort_values("date")
    assert not s.duplicated(["date","release"]).any()
    s.to_csv(ROOT/"bls_schedule.csv",index=False)
    print(pd.crosstab(s.date.dt.year,s.release).to_string(),flush=True)
    return s


def panel(root,block,bls):
    start,end,_=BLOCKS[block]
    days=pd.bdate_range(start,end)
    when=(days+pd.Timedelta(minutes=515)).tz_localize(NY).tz_convert("UTC")
    a=pd.DataFrame(dict(date=days,minute=515,window=3,clock=when))
    for sym in SYMBOLS:
        bars,step=inputs(root,sym,int(start[:4]),int(end[:4]))
        prices=bars.close
        def prior(offset):
            return prices.reindex(when-pd.Timedelta(minutes=offset+step)).values
        r=pd.Series((prior(0)/prior(5)-1)*10000)
        normal=(r.abs().shift().rolling(63,min_periods=25).quantile(.75)/1.15).clip(lower=FLOORS[sym])
        a[sym]=r/normal*(-1 if sym=="USD" else 1)
        if sym=="XAU":
            gold=bars.open
            a["reaction"]=np.sign(r)
    a["pressure"],a["votes"],a["gap_z"]=pressure(a)
    a["side"]=np.sign(a.pressure)
    a["release"]=a.date.map(bls.groupby("date").release.agg("+".join))
    c=pd.read_csv(ROOT/"calendar_audit.csv",parse_dates=["day"])
    agreed=c.merge(bls[["date","release"]],left_on=["day","family"],right_on=["date","release"])
    # Combine same-release surprises only on the matching official date. Do not use Previous.
    a["consensus"]=np.sign(a.date.map(agreed.groupby("date").score.mean()))
    payroll=agreed[agreed.Event=="Non-Farm Employment Change"]
    a["payroll"]=a.date.map(payroll.groupby("date").score.mean()).apply(np.sign)
    outcome_frames={lag:outcome(a,gold,lag,[15,60,120,240]) for lag in [1,5]}
    a.to_parquet(ROOT/f"{block}_release_inputs.parquet")
    for lag,t in outcome_frames.items():t.to_parquet(ROOT/f"{block}_release{lag}.parquet")
    return a,outcome_frames


def rules(a,prices):
    b=a[a.release.notna()]
    test=b[b.votes.ge(3)&b.pressure.abs().ge(1)]
    other=a[a.release.isna()&a.votes.ge(3)&a.pressure.abs().ge(1)]
    def buy(x,side="side",h=120,lag=1):
        z=fill(x,prices,h=h,lag=lag,side=x[side].fillna(0))
        z["source"]="release"
        z["release"]=x.loc[z.index,"release"]
        return z
    p={"base":buy(test),"fade":buy(test.assign(side=-test.side)),
       "agree":buy(test[test.side==test.reaction]),"lagging":buy(test[test.gap_z>=.5]),
       "unfiltered":buy(b),"gold":buy(b,"reaction"),"nonrelease":buy(other),
       "hold_15":buy(test,h=15),"hold_60":buy(test,h=60),"hold_240":buy(test,h=240),
       "lag_5":buy(test,lag=5)}
    for key in TITLES.values():p[key]=buy(test[test.release==key])
    for sym in SYMBOLS[1:]:
        c=b.copy()
        c["pressure"],c["votes"],c["gap_z"]=pressure(c,omit=sym)
        c["side"]=np.sign(c.pressure)
        p["no_"+sym]=buy(c[c.votes.ge(2)&c.pressure.abs().ge(1)])
    q=b[b.consensus.fillna(0).ne(0)]
    signals={"surprise":buy(q,"consensus"),"reverse":buy(q.assign(side=-q.consensus)),
            "agree":buy(q[q.consensus==q.side],"consensus"),"payroll":buy(b,"payroll"),
            "jobs":buy(q[q.release=="jobs"],"consensus"),"cpi":buy(q[q.release=="cpi"],"consensus"),
            "reaction":buy(q,"reaction")}
    return p,signals


def comparison(trades,controls,period):
    rng=np.random.default_rng(1016)
    paired=[]
    pool=[]
    for row in trades.itertuples():
        z=controls[(controls.date.dt.year==row.date.year)&(controls.date.dt.weekday==row.date.weekday())]
        if z.empty:continue
        paired.append(row.net2)
        pool.append(rng.choice(z.net2.values,size=5000))
    if not pool:
        return [period,len(trades),0,*([np.nan]*5)]
    ref=np.array(pool).mean(axis=0)
    actual=np.mean(paired)
    return [period,len(trades),len(paired),actual,ref.mean(),*np.quantile(ref,[.025,.975]),(1+(ref>=actual).sum())/5001]


def run(root,block,bls):
    a,prices=panel(root,block,bls)
    primary,surprises=rules(a,prices)
    group=[];match=[];records=[]
    for period in (["transfer"] if block=="transfer" else ["early","bridge","development","late"]):
        start,end=SPLITS[period]
        for family,plans in [("repricing",primary),("reconstructed",surprises)]:
            if family=="reconstructed" and period=="late":continue
            res=assess(plans,period,start,end,family)
            for k,t in plans.items():
                z=selected(t[t.date.between(start,end)])
                records.append(z.assign(family=family,model=k,period=period))
            group.append(res)
        def pick(key):
            x=primary[key]
            return selected(x[x.date.between(start,end)])
        match.append(comparison(pick("base"),pick("nonrelease"),period))
    for key in ["stats","weekly","bootstrap"]:
        pd.concat([result[key] for result in group],ignore_index=True).to_csv(ROOT/f"{block}_bls_{key}.csv",index=False)
    pd.concat(records,ignore_index=True).to_csv(ROOT/f"{block}_bls_trades.csv",index=False)
    pd.DataFrame(match,columns="period trades matched net_bp control_bp low high tail_p".split()).to_csv(ROOT/f"{block}_matched.csv",index=False)

if __name__=="__main__":
    run(Path(sys.argv[1]),sys.argv[2],schedule(Path(sys.argv[3])))
