"""Offline scorecard with paired comparisons, dated lineage and an inspectable order record."""
from pathlib import Path
import json
import pandas as pd

OUT=Path(__file__).resolve().parent
labels={'base':'Original leader','filter':'Full entry filter','sizing':'Risk-capped size','combined':'Full filter + risk cap',
        'conviction':'Full forecast tiers','filter_no_tape':'Reduced filter only','reduced_tiers':'Reduced tiers • all entries',
        'reduced_joint':'Reduced filter + tiers','learned':'Prior-only selector','fixed_2x':'Uniform 2×',
        'kelly_125':'⅛ Kelly','kelly_250':'¼ Kelly'}
def load(name):
    f=pd.read_csv(OUT/(name+'.csv'))
    if name=='scores':f=f[(f.period=='main')&(f.delayed==0)]
    if 'policy' in f:f=f[f.policy.isin(labels)]
    if name=='weekly':f=f[f.period=='main'][['friday','fee',*labels]]
    if name=='decision_audit':
        f=f[['date','side','entry','exit','reduced_forecast_bp','base_pnl','reduced_tiers_exposure','reduced_tiers_pnl','reduced_joint_pnl']]
    return json.loads(f.to_json(orient='records',double_precision=7))
raw={k:load(k) for k in ['weekly','scores','steps','annual','simulations','decision_audit','choices']}
raw['names']=labels
page=r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gold lab • Selective sizing</title><style>
*{box-sizing:border-box}body{margin:0;background:#f5f3ed;color:#163436;font:15px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}main{width:min(1140px,94%);margin:20px auto 60px}
header,section{border-radius:14px;padding:25px 3%;margin-bottom:16px}
header{background:#103134;color:#fef9ee}header p{color:#cfe2de}section{background:#fff;border:1px solid #e2e1db}
h1,h2{font:normal 29px/1.18 Georgia;margin:7px 0 12px}h1{font-size:clamp(34px,4.5vw,50px)}
small{font-weight:700;letter-spacing:2px;color:#ecc275}p{margin:10px 0;max-width:870px}.line{display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap}
select{font:inherit;color:inherit;background:white;max-width:100%;padding:8px;border-radius:7px;border:1px solid #abc0bd}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0}.cards div{background:#edf4ef;padding:13px;border-radius:8px;font-size:13px}strong{font-size:25px;display:block;line-height:1.3}
table{font-size:13px;border-collapse:collapse;width:100%;white-space:nowrap}td,th{padding:8px;text-align:right;border-bottom:1px solid #e5e7df}
th{color:#425e5f;background:#edf2ee}td:first-child,th:first-child{text-align:left;position:sticky;left:0;background:#fff}
tr.sel td{background:#fff1d2}tr:hover td{background:#edf5f0}.scroll{overflow:auto}.fine{font-size:13px;color:#516867}.down{color:#a34530}.up{color:#0b7462}
svg{display:block;width:100%}.note{padding:13px;background:#fff6e0;border-left:3px solid #c48e30;margin:13px 0}
@media(max-width:700px){section{padding:16px 12px}.cards{grid-template-columns:1fr 1fr}.cards div{padding:9px}strong{font-size:21px}table{font-size:12px}td,th{padding:7px}}
</style></head><body><main>
<header><small>GOLD LAB &nbsp; / &nbsp; 12 &nbsp; • &nbsp; XAUUSD</small><h1>Which trades deserve more capital?</h1>
<p>The original rule traded on 195 of 978 weekdays. Varying position size helped more than dropping the lowest forecasts. The higher average still depended on a few exceptional weeks.</p>
<p>January 2023 – September 2026 &nbsp; · &nbsp; $10,000 initial balance &nbsp; · &nbsp; Historical simulation</p></header>
<section><div class="line"><select id="model" aria-label="Pick a strategy"></select><select id="fee" aria-label="Cost per side"><option value="2">2 bp per side · base</option><option value="4">4 bp · double</option><option value="8">8 bp · quadruple</option></select></div>
<div id="cards" class="cards"></div>
<div class="line"><h2>Account balance</h2><div class="fine"><span class="up">● Selected</span> &nbsp; <span style="color:#96600b">● Original leader</span></div></div>
<svg id="chart" viewBox="0 0 960 245" role="img" aria-label="Weekly account balances"></svg>
<div id="summary" class="note"></div><div id="annual" class="scroll"></div>
<p class="fine">The chart includes every week. Annual totals use trade dates. The final year ends in September. The uncertainty interval uses 5,000 paired four-week block resamples.</p></section>
<section><h2>Entry quality and sizing</h2><p>All policies use the same original signal. The reduced forecast removes direct short-term candle inputs from the second model. It retains the original direction, forecast strength, feature agreement and lagged macro inputs.</p>
<div class="scroll" id="results"></div><p class="fine">The selector chooses each quarter from earlier records. The reduced variants were examined after the first comparisons. Their historical returns benefit from that selection. Drawdown uses realized equity and can miss intraday losses.</p></section>
<section><h2>What each change contributed</h2><p>Each row compares two runs on the same dates. Dollar changes are per calendar week. Positive drawdown changes mean greater losses from peak equity.</p>
<div class="scroll" id="steps"></div><div id="risk" class="note"></div>
<p class="fine">Simulated years use 13 four-week blocks of observed trades and reapply the sizing rules to each path. The simulations cannot include shocks absent from this sample.</p></section>
<section><h2>Where the improvement weakened</h2>
<p>In the earlier 2018–2022 transfer test, the original timing rule averaged $3.11 a week. Reduced sizing on every trade earned $2.20 and filtering first earned $0.92. Both used the earlier 210-minute exit.</p>
<p>On 129 dates with bid and ask quotes, the original averaged $13.63 per week and the filtered, sized rule averaged $13.25. This sample covers only 26 weeks. On the six-week October–November extension, the figures were $22.70 and $44.17. Previous research had already inspected these periods.</p>
<p class="fine">These comparisons stay fixed. Quote replay uses recorded bid and ask, one second of entry lag and one additional bp each way. The extension uses 2 bp per side.</p></section>
<section><div class="line"><h2>Inspect the original opportunities</h2><select id="year" aria-label="Trade year"><option>2023</option><option>2024</option><option>2025</option><option selected>2026</option></select></div>
<p>Each order is at 08:46 New York. This ledger always shows the base cost. The all-entry policy uses 0.5× below 4 bp, 1× from 4, 1.5× from 8 and 2× from 16. The filtered policy skips scores at or below 4 bp.</p>
<div class="scroll" id="audit" style="max-height:370px"></div></section>
<p class="fine">Research only. All sizing starts from the smaller of the realized account balance and $10,000. Two times exposure can mean $20,000 of gold exposure. The replay assumes requested amounts can fill and omits margin closeouts, financing and changing market impact. No live or paper orders were submitted.</p></main>
<script>
const D=PAYLOAD;
const $=id=>document.getElementById(id), usd=x=>(x<0?'−':'')+'$'+Math.abs(x).toFixed(2), pct=x=>(x*100).toFixed(2)+'%', money=x=>'<span class="'+(x<0?'down':'up')+'">'+usd(x)+'</span>';
for(let [k,v] of Object.entries(D.names))$('model').add(new Option(v,k));
$('model').value='reduced_tiers';
function table(id,h,rows){$(id).innerHTML='<table><thead><tr>'+h.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr class="'+(r[0]===D.names[$('model').value]?'sel':'')+'">'+r.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table>'}
function trace(w,key){
let path=k=>{let v=10000;return [v,...w.map(r=>v+=r[k])]},a=path(key),b=path('base'),lo=Math.floor(Math.min(...a,...b)/250)*250,hi=Math.ceil(Math.max(...a,...b)/250)*250;
let x=i=>82+843*i/(a.length-1),y=v=>201-178*(v-lo)/(hi-lo),g='';
for(let i=0;i<5;i++){let v=lo+(hi-lo)*i/4;g+='<path d="M82 '+y(v)+'H925" stroke="#dde2dc"/><text fill="#435c5d" font-size="14" x="75" y="'+(y(v)+5)+'" text-anchor="end">$'+Math.round(v)+'</text>'}
for(let i of [0,52,104,156,195])g+='<text fill="#435c5d" text-anchor="middle" font-size="14" x="'+x(i)+'" y="231">'+w[i].friday.slice(0,7)+'</text>';
for(let [values,color] of [[b,'#bd8433'],[a,'#0a7c68']])g+='<polyline stroke-width="2.8" fill="none" points="'+values.map((v,i)=>x(i)+','+y(v)).join(' ')+'" stroke="'+color+'"/>'; $('chart').innerHTML=g}
function update(){
let m=$('model').value,fee=+$('fee').value,get=n=>D[n].filter(z=>z.fee===fee),s=get('scores'),v=s.find(z=>z.policy===m);
$('cards').innerHTML=[[usd(v.mean),'Mean per week'],[v.positive+' / 196','Profitable weeks'],[pct(v.dd),'Max drawdown'],[usd(v.ending),'Ending balance']].map(([x,y])=>'<div><strong>'+x+'</strong>'+y+'</div>').join('');
trace(get('weekly'),m);
$('summary').innerHTML='The 95% interval for average weekly profit runs from '+usd(v.low4)+' to '+usd(v.high4)+'. Removing the three best weeks leaves '+usd(v.ex3)+' per week. There were '+v.hit100+' days up at least $100, '+v.loss100+' days down at least $100 and '+v.hit1000+' weeks up at least $1,000.';
table('annual',['Year','Active days','Profitable days','Days ≥ $100','Net profit'],get('annual').filter(r=>r.policy===m).map(r=>[r.year,r.active,r.profitable,r.hit100,money(r.pnl)]));
table('results',['Policy','Trades','Mean / wk','Win weeks','Flat','Worst week','Max DD','CAGR'],Object.keys(D.names).map(k=>s.find(r=>r.policy===k)).map(r=>[D.names[r.policy],r.trades,money(r.mean),r.positive,r.flat,usd(r.worst),pct(r.dd),pct(r.cagr)]));
table('steps',['Change','From','Δ / week','95% paired interval','Δ win weeks','Δ drawdown'],get('steps').filter(r=>D.names[r.prior]).map(r=>[r.change,D.names[r.prior],money(r.delta),usd(r.low)+' to '+usd(r.high),r.delta_wins,pct(r.delta_dd)]));
let mc=get('simulations').find(r=>r.policy===m);
$('risk').textContent=mc?'In 5,000 resampled years, '+pct(mc.loss)+' ended below $10,000. The 5th to 95th percentile range of annual profit was '+usd(mc.p05)+' to '+usd(mc.p95)+'.':'Annual simulations cover the nine main alternatives. See the historical turnover and drawdown comparison above.'}
function audit(){table('audit',['Date','Side','Entry','Exit','Forecast bp','Original','All-entry position','All-entry P&L','Filtered P&L'],D.decision_audit.filter(r=>r.date.startsWith($('year').value)).map(r=>[r.date,r.side===1?'Long':'Short',r.entry.toFixed(3),r.exit.toFixed(3),r.reduced_forecast_bp.toFixed(2),money(r.base_pnl),usd(r.reduced_tiers_exposure),money(r.reduced_tiers_pnl),money(r.reduced_joint_pnl)]))}
$('fee').onchange=update;$('model').onchange=update;$('year').onchange=audit;update();audit()
</script></body></html>"""
(OUT/'report.html').write_text(page.replace('=PAYLOAD;','='+json.dumps(raw,separators=(',',':'))+';'))
