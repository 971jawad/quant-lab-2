"""Render a standalone interactive report from the comparison tables."""
import json,pandas as pd
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def rows(name):
    a=pd.read_csv(ROOT/(name+'.csv'))
    if name=='execution':a=a[(a['mode']=='quotes')&a.policy.isin(['V12_all','tilt_options','split_pm','split_full_full','risk_cap'])]
    if name=='effects':a=a[(a.period=='main')&(a.fee==2)]
    return json.loads(a.to_json(orient='records',double_precision=7))
if __name__=='__main__':
    data={k:rows(k) for k in ['allocation','allocation_weeks','simulation','execution','effects']}
    page=(ROOT/'report.tpl').read_text().replace('__TABLES__',json.dumps(data,separators=(',',':'),allow_nan=False))
    (ROOT/'report.html').write_text(page)
