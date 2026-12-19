"""Forecast signed gains. The order simulator consults realized prices after selection."""
from panel import ROOT,sys,np,pd,WEIGHTS,PERIODS,BLOCKS,NY
sys.path.append(str(ROOT.parent/"horizon"))
from policies import net_bp,reserve
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

LOCAL=["side","minute","weekday","scale","XAU","fast","slow","activity"]
CROSS=list(WEIGHTS)+["pressure","votes","gap_z"]
MODEL=LOCAL+CROSS


def panels(block):
    def get(name):return pd.read_parquet(ROOT/f"{block}_{name}.parquet")
    f=get("candidates")
    return ({k:z for k,z in f.groupby("rule")},{n:get(f"delay{n}") for n in [0,1,2,5]},
            get("signals"))


def predict(a,marks,first):
    y=marks.loc[a.index,"raw60"]*a.side
    z=a[MODEL].copy()
    for c in ["XAU","fast","slow","pressure",*WEIGHTS]:
        z[c]=z[c]*a.side
    fits=[]
    audit=[]
    for year in range(first,a.date.dt.year.max()+1):
        cutoff=pd.Timestamp(f"{year}-01-01",tz="UTC")
        mask=(a.date.dt.year<year)&marks.loc[a.index,"available"]&(marks.loc[a.index,"exitUTC60"]<cutoff)
        test=a.loc[a.date.dt.year==year].copy()
        if test.empty:continue
        for k,cols in [("model",MODEL),("expanded",MODEL),("local",LOCAL),
                       ("no_activity",[c for c in MODEL if c!="activity"]),("ridge",MODEL)]:
            valid=mask if k=="expanded" else mask&(a.date.dt.year>=year-3)
            X=z.loc[valid,cols]
            if len(X)<150:
                test[k]=0.
                continue
            assert marks.loc[X.index,"exitUTC60"].max()<cutoff<=test.clock.min()
            target=y[valid].clip(*y[valid].quantile([.01,.99]))
            if k=="ridge":
                fit=make_pipeline(SimpleImputer(strategy="median"),StandardScaler(),Ridge(alpha=.5*len(X)))
            else:
                fit=HistGradientBoostingRegressor(max_iter=50,max_leaf_nodes=5,learning_rate=.05,
                    min_samples_leaf=max(50,len(X)//35),l2_regularization=40,early_stopping=False,random_state=1001)
            test[k]=fit.fit(X,target).predict(z.loc[test.index,cols])
            audit.append([year,k,len(X),len(test),marks.loc[X.index,"exitUTC60"].max(),test.clock.min()])
        fits.append(test)
    return pd.concat(fits),pd.DataFrame(audit,columns="year model train test last_label first_signal".split())


def fill(a,prices,h=60,lag=1,side=None):
    signal=a.side if side is None else side
    t=a.loc[signal.ne(0),["date","clock","window","minute","pressure","gap_z"]].copy()
    t["side"]=signal.loc[t.index]
    t["source"]="shock"
    o=prices[lag].loc[t.index]
    t["entryUTC"]=o.entryUTC
    t["exitUTC"]=o[f"exitUTC{h}"]
    t["entry"]=o.entry
    t["exit"]=o[f"exit{h}"]
    t["raw_bp"]=o[f"raw{h}"]
    t["net2"]=net_bp(t.side,t.raw_bp,2)
    t["hold"]=h
    t["lag"]=lag
    t["gap"]=o.first_gap.between(0,h)
    t["available"]=o.available
    return t


def primary(a,prices,first):
    choices={k:fill(v,prices) for k,v in a.items() if k!="news"}
    b=a["base"]
    choices["fade"]=fill(b,prices,side=-b.side)
    choices["gold_direction"]=fill(b,prices,side=np.sign(b.XAU))
    for h in [15,30,120]:choices[f"hold_{h}"]=fill(b,prices,h=h)
    for lag in [0,5]:choices[f"lag_{lag}"]=fill(b,prices,lag=lag)
    choices["confirm"]=fill(b[b.side*b.first_response>0],prices,lag=2)
    for w in range(6):choices[f"window_{w}"]=fill(b[b.window==w],prices)
    for side,key in [(1,"long"),(-1,"short")]:choices[key]=fill(b[b.side==side],prices)
    scored,audit=predict(a["wide"],prices[1],first)
    for k in ["model","local","expanded","no_activity","ridge","strict_model"]:
        edge=scored["model" if k=="strict_model" else k]
        sign=scored.side*np.sign(edge)*edge.abs().ge(10 if k=="strict_model" else 6)
        choices[k]=fill(scored,prices,side=sign)
        choices[k]["predicted"]=edge.loc[choices[k].index]
    return choices,scored,audit


def news(a,prices):
    f=a["news"]
    z={"surprise":fill(f,prices),"reverse":fill(f,prices,side=-f.side),
        "agree":fill(f[f.pressure*f.side>0],prices),"reaction":fill(f,prices,side=np.sign(f.fast.fillna(0)))}
    for k in ["jobs","cpi"]:z[k]=fill(f[f[k].notna()],prices)
    return z


def baseline(period,orders):
    file=ROOT.parent/"continuation"/f"{period}_trades.csv"
    v=pd.read_csv(file,parse_dates=["date","entryUTC","exitUTC"])
    v=v[v.policy=="yearly"].copy()
    v=v.assign(clock=v.entryUTC-pd.Timedelta(minutes=1),minute=525,lag=1,available=True,source="v8")
    v=v[["date","clock","window","minute","side","source","entryUTC","exitUTC","entry","exit","raw_bp","net2","hold","lag","gap","available"]]
    # Reserve the whole 08:46–12:46 block, even on dates without a V8 order.
    t=orders["base"]
    keep=(t.minute+1+t.hold<=526)|(t.minute+1>=766)
    return {"v8":v,"merged":pd.concat([v,t],ignore_index=True),
            "protected":pd.concat([v,t[keep]],ignore_index=True)}


def selected(requests):
    available=requests[requests.available].sort_values("entryUTC",kind="stable").reset_index(drop=True)
    return reserve(available).copy()


def decompose(b,signals,start,end):
    x=b[b.date.between(start,end)].copy()
    signals=signals.loc[x.index]
    out=[]
    for h in [15,60]:
        gold=signals[f"XAU_forward{h}"]*x.side
        basket=sum(w*signals[f"{s}_forward{h}"] for s,w in WEIGHTS.items())*x.side
        good=gold.notna()&basket.notna()
        r=pd.DataFrame(dict(gold=gold[good],reversal=-basket[good],closure=gold[good]-basket[good],
                            gold_bp=gold[good]*x.scale[good],gold_up=gold[good]>0,
                            leader_reversed=basket[good]<0,closed=gold[good]>basket[good],
                            gap=x.gap_z[good]))
        out.append(dict(minutes=h,n=len(r),opportunities=len(x),**r.mean().to_dict()))
    return pd.DataFrame(out)
