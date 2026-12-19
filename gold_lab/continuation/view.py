"""Generate the stand-alone weekly research report."""
import json
from features import ROOT,pd,DATES
from evaluate import complete

sets={
 "core":["Weekly goal",{"combined":"V9 combined","yearly":"Previous V8 rule","hold":"New exits only",
      "fixed240":"Fixed four hours","winners_only":"Recheck winners only","extras":"Other sessions only"}],
 "sessions":["Entry windows",{"extras":"All added windows","asia":"Asia","london":"London",
      "afternoon":"New York afternoon","extra_6":"6 bp threshold","extra_10":"10 bp threshold",
      "inverse":"Reverse all entries","drift":"Fixed session direction"}],
 "exit":["Exit decisions",{"hold":"Both models","yearly":"Previous V8 rule","fixed240":"Fixed four hours",
      "hold_linear":"Linear only","hold_boost":"Boosting only","hold_no_silver":"Without silver",
      "hold_no_path":"Without path features","hold_expanding":"Expanding history","winners_only":"Winners only",
      "cut_losers":"Close losers","bank":"Close winners"}],
 "secondary":["Exploratory tests",{"trend":"Longs above trend only","fixed":"Fixed four hours",
      "short":"Short leg","long":"Long leg","all_high_short":"Short all expansion dates","flip_long":"Reverse longs",
      "walk":"Conservative clock search","unrestricted":"Unrestricted search","plus_grid":"Add approved windows"}]
}
facts={}
data={k:{} for k in sets}
budget=pd.read_csv(ROOT/"feasibility.csv")
for period,(start,end) in DATES.items():
    block="main" if period in ["development","recent"] else period
    facts[period]={}
    for r in budget[(budget.period==period)&(budget.target==100)].itertuples():
        facts[period][r.policy]=[r.gross_per_week,r.fee_per_week,r.actual_gross_bp,r.needed_gross_bp,
                                  r.ceiling,r.possible_weeks]
    core=pd.read_csv(ROOT/f"{period}_weekly.csv")
    more=pd.read_csv(ROOT/f"{block}_secondary_weekly.csv")
    for name,(_,items) in sets.items():
        f=more[more.period==period] if name=="secondary" else core
        for fee,w in f.groupby("bp"):
            w=w.copy()
            flags=complete(pd.DatetimeIndex(w.friday),start,end)
            data[name][period+str(fee)]=dict(days=w.friday.tolist(),complete=flags.tolist(),
                values={k:w[k].round(9).tolist() for k in items})
html=(ROOT/"template.html").read_text()
for tag,values in [("__OPTIONS__",sets),("__DATA__",data),("__FACTS__",facts)]:
    html=html.replace(tag,json.dumps(values,ensure_ascii=False,separators=(",",":"),allow_nan=False))
(ROOT/"weekly.html").write_text(html)
