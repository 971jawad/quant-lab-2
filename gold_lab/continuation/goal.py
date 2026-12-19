"""Post-trade attribution. Nothing in this file generates a signal."""
from features import ROOT,DATES,np,pd

def run():
    all_trades,all_weeks,goals=[],[],[]
    for period,(start,end) in DATES.items():
        t=pd.read_csv(ROOT/f"{period}_trades.csv",parse_dates=["date"])
        weekly=pd.read_csv(ROOT/f"{period}_weekly.csv",parse_dates=["friday"])
        for policy in ["combined","yearly","fixed240","hold","extras","winners_only"]:
            a=t[t.policy==policy].copy()
            a["gross"]=a.side*a.raw_bp
            a["fee"]=a.gross-a.net2
            a["hindsight"]=(a.raw_bp.abs()-a.fee).clip(lower=0)
            ix=pd.bdate_range(start,end)
            w=a.groupby("date")[["gross","fee","net2","hindsight"]].sum().reindex(ix,fill_value=0).resample("W-FRI").sum()
            n=len(w)
            w["trades"]=a.groupby("date").size().reindex(ix,fill_value=0).resample("W-FRI").sum()
            for bp in [1,2,4,8]:
                ref=weekly[weekly.bp==bp].set_index("friday")[policy]
                w[f"net_bp{bp}"]=w.gross-w.fee*bp/2
                np.testing.assert_allclose(w[f"net_bp{bp}"],ref,atol=1e-7)
            w["hit100"]=w.net2.ge(100)
            w["hit1000"]=w.net2.ge(1000)
            w["period"]=period
            w["policy"]=policy
            all_weeks.append(w.rename_axis("friday").reset_index())
            magnitude=a.gross.abs().sum()
            for goal in [100,1000]:
                needed=goal*n+a.fee.sum()
                goals.append(dict(period=period,policy=policy,target=goal,trades=len(a),weeks=n,
                    gross_per_week=w.gross.mean(),fee_per_week=w.fee.mean(),net_per_week=w.net2.mean(),
                    actual_gross_bp=a.gross.mean(),needed_gross_bp=needed/len(a),
                    direction_share=a.gross.clip(lower=0).sum()/magnitude,
                    needed_direction_share=.5+needed/(2*magnitude),ceiling=w.hindsight.mean(),
                    possible_weeks=w.hindsight.ge(goal).sum(),hits=w.net2.ge(goal).sum(),
                    cannot_reach_mean=w.hindsight.mean()<goal))
            if policy=="combined":all_trades.append(a.drop(columns=["hindsight"]))
    pd.concat(all_trades,ignore_index=True).sort_values("entryUTC").to_csv(ROOT/"selected_trades.csv",index=False)
    pd.concat(all_weeks,ignore_index=True).sort_values(["policy","friday"]).to_csv(ROOT/"cashflows.csv",index=False)
    pd.DataFrame(goals).to_csv(ROOT/"feasibility.csv",index=False)

if __name__=="__main__":run()
