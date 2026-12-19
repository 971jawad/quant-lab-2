"""Build an offline dashboard from the weekly ledgers."""
from pathlib import Path
import json
import pandas as pd

root = Path(__file__).resolve().parent
sets = {
    "timing":("08:45 signal",{"yearly":"Chosen each January","hold_90":"90 minutes",
         "adaptive":"120 minutes","hold_210":"210 minutes","hold_240":"240 minutes"}),
    "grid":("Separate windows",{"adaptive":"Six windows","fixed_90":"Six at 90 minutes",
         "approved":"Prior profitable only","slot_120":"02:00 only","slot_255":"04:15 only",
         "slot_390":"06:30 only","slot_525":"08:45 only, up to 120 min",
         "slot_660":"11:00 only","slot_795":"13:15 only"}),
    "breaks":("Breakout model",{"adaptive":"Predicted size and direction","same_calls_60":"60-minute control",
        "anchored":"Expanding training history","v7":"Previous V7"}),
    "ranks":("High forecast movement",{"local_120":"By window, two hours",
        "window_match_60":"Same entries, one hour","window_match_90":"Same entries, 90 minutes",
        "adaptive":"Pooled, two hours","rank_60":"Pooled, one hour"}),
    "segments":("Delayed entry",{"adaptive":"10:16 to 10:46","all_windows":"All delayed entries"}),
    "sizing":("Quarterly allocation",{"fixed":"Fixed","equal_risk":"Equal risk","vol8":"8% volatility target",
        "kelly16":"1/16 Kelly","kelly8":"1/8 Kelly","kelly4":"1/4 Kelly"})
}
series = {}
for name,(_,options) in sets.items():
    prefix = {"breaks":"","ranks":"rank_"}.get(name,name+"_")
    df = pd.read_csv(root/f"{prefix}weekly.csv")
    if name=="breaks":
        df = df[df.family.eq("breaks")]
    series[name] = {}
    for (p,fee),w in df.groupby(["period","bp"]):
        key = p+str(fee)
        if "complete" not in w:
            w = w.copy()
            w["complete"] = True
            w.iloc[0,w.columns.get_loc("complete")] = False
            if p=="discovery":
                w.iloc[-1,w.columns.get_loc("complete")] = False
        series[name][key] = dict(days=list(w.friday),complete=list(w.complete),
            values={k:w[k].round(8).tolist() for k in options})
html = (root/"template.html").read_text()
(root/"weekly.html").write_text(html.replace("__OPTIONS__",json.dumps(sets,ensure_ascii=False)).replace(
    "__DATA__",json.dumps(series,separators=(",",":"))))
