"""Create the offline research comparison with no third-party assets."""
import json
from pathlib import Path
import pandas as pd
root=Path(__file__).resolve().parent
rules={"shorts_all_shorts":"08:45 · short signals","shorts_both":"08:45 · both directions",
       "shorts_base":"08:45 · shorts outside BLS days","cross_base":"Cross-market catch-up",
       "cross_fade":"Reverse the catch-up","repricing_base":"BLS release · continuation",
       "repricing_fade":"BLS release · reversal"}
capped=pd.read_csv(root/"capped_weekly.csv")
fixed=pd.read_csv(root/"pooled_weekly.csv")
stats=pd.read_csv(root/"pooled.csv")
data={}
for cost in [0,.5,1,2,4,8]:
    spec={}
    q=fixed[fixed.fee==cost].sort_values("friday")
    for k in rules:
        c=capped[(capped.fee==cost)&(capped.model==k)].sort_values("friday")
        assert c.friday.tolist()==q.friday.tolist()
        b=stats[(stats.fee==cost)&(stats.model==k)].iloc[0]
        spec[k]=[c.netUSD.round(8).tolist(),q[k].round(8).tolist(),b.low,b.high]
    data[str(cost)]=spec
obj=dict(rules=rules,dates=q.friday.tolist(),book=data)
html=(root/"report.html.in").read_text().replace("__INPUT__",json.dumps(obj,separators=(",",":"),allow_nan=False))
(root/"report.html").write_text(html)
