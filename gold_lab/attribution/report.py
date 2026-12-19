"""Single-file offline review. Values come from reproducible CSV tables."""
import json
from pathlib import Path
import pandas as pd
OUT=Path(__file__).resolve().parent
def table(name):
    return json.loads(pd.read_csv(OUT/(name+'.csv')).to_json(orient='records',double_precision=7))

data={name:table(name) for name in ['portfolio','portfolio_weeks','families','incremental','quarterly','effects','sessions','quote_summary']}
html=r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gold research • What survived?</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f2ec;color:#162d30;font:15px/1.52 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{margin:auto;width:min(1140px,94%);padding:20px 0 48px}
header{background:#102e32;color:#fbfaf3;padding:30px 4%;border-radius:16px}
h1{font:normal clamp(31px,4vw,51px)/1.15 Georgia;margin:14px 0}h2{font:normal 27px/1.2 Georgia;margin:0 0 10px}
p{margin:8px 0 15px;max-width:850px}header p{color:#c4d8d5}.eyebrow{font-weight:700;font-size:11px;letter-spacing:2px;color:#dbbb79}
nav,.line{display:flex;gap:8px;align-items:center;flex-wrap:wrap;justify-content:space-between;margin:15px 0}
a{color:#135c59}nav a{font-weight:600;text-decoration:none;padding:6px 0}
select{font:inherit;border:1px solid #b2bfb9;border-radius:6px;color:#162d30;background:white;padding:6px 11px;max-width:100%}
section{background:#fffefa;border:1px solid #dbdfd8;border-radius:14px;padding:22px 3%;margin:16px 0}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;padding-top:15px}.cards div{border-top:1px solid #517075;padding:11px 0;font-size:12px;color:#c4d8d5}
b{font-size:28px;display:block;color:#f0cd88}.wrap{overflow:auto}
table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:13px}td,th{text-align:right;padding:9px 8px;border-bottom:1px solid #e9e9df}
th{font-size:12px;color:#415a5c;background:#f2f4f0}td:first-child,th:first-child{text-align:left;position:sticky;left:0;background:#fffefa}
.neg{color:#a1392b}.pos{color:#096852}tr.hot td{background:#f6ecd4}.fine{font-size:13px;color:#526868}
svg{width:100%;display:block}.track{display:flex;height:15px;border-radius:4px;overflow:hidden;margin:21px 0 8px}
.track span{display:block}.note{padding:13px 16px;background:#ecf3ed;border-left:3px solid #20806a;margin:16px 0}
@media(max-width:650px){.cards{grid-template-columns:1fr 1fr}header{padding:22px}section{padding:18px 12px}.line{align-items:flex-start}nav{font-size:13px}table{font-size:12px}td,th{padding:8px 6px}}
</style></head><body><main>
<header><div class="eyebrow">XAUUSD &nbsp; / &nbsp; RESEARCH NOTE 11</div>
<h1>Do small gold edges add up?</h1>
<p>At the base cost, pooling every prior winner reduced drawdown and earned less than the quarterly leader. Both fell well short of the weekly goal.</p>
<div class="cards"><div><b>391</b>Active archived strategies</div><div><b>15</b>Quarterly decisions</div><div><b>196</b>Weeks in the portfolio test</div><div><b>$10,000</b>One shared budget</div></div></header>
<nav><a href="#portfolio">Portfolio</a><a href="#survival">Next quarter</a><a href="#signals">Features &amp; rules</a><a href="#windows">Trading windows</a><label>Cost per side <select id="fee"><option value="2">2 bp · base</option><option value="4">4 bp · double</option><option value="8">8 bp · quadruple</option></select></label></nav>
<section id="portfolio"><h2>What the same account earned</h2>
<p>January 2023 through September 2026. The account starts at $10,000. Weekly results include flat and partial weeks. The central 95% interval uses 5,000 paired four-week block resamples.</p>
<div class="line"><select id="model" aria-label="Portfolio to chart"></select><span class="fine">Account balance &nbsp; • &nbsp; <span class="pos">selected strategy</span> &nbsp; • &nbsp; <span style="color:#996515">quarterly leader</span></span></div>
<svg id="chart" viewBox="0 0 960 238" role="img" aria-label="Simulated account balance by week"></svg><div id="caption" class="note"></div>
<div id="compare" class="wrap"></div>
<p class="fine">The leader held the 08:46 New York entry for 210 minutes through 2025. In 2026 it switched to the rule that reassesses profitable positions. Both were chosen from preceding records. The two Kelly fractions apply to a regularized portfolio estimate.</p>
<h2>Adding trades around the leader</h2><p>These post hoc tests keep the central position and use spare time at 04:01 and 13:01 New York. The change is measured against the same leader, week by week.</p><div id="extra" class="wrap"></div></section>
<section id="survival"><h2>How often did a past winner win again?</h2>
<p>Each quarter, the database supplied all earlier positive strategies, including small gains. Across 1,305 selections, 139 distinct strategies appeared. A strategy can appear in several quarters.</p>
<div class="track"><span style="width:41.9157%;background:#14836a"></span><span style="width:50.6513%;background:#b45a43"></span><span style="flex:1;background:#bcbbb2"></span></div>
<div class="line"><strong class="pos">547 gained</strong><strong class="neg">661 lost</strong><strong>97 flat or inactive</strong></div>
<p class="fine">This table always shows base-cost selection outcomes. Contributions use a fixed $10,000 split equally across the selected strategies. They are before the balance cap. The final column reprices those same allocations at double costs.</p>
<div id="survive" class="wrap"></div></section>
<section id="signals"><h2>What did each input add?</h2><p>2008–09 and 2013 through 6 November 2026. The 08:45 New York expansion study crossed 256 input sets with 64 execution rules. It used 966 eligible mornings across 828 weeks. Each cell is the estimated change in dollars per week at fixed exposure.</p>
<div class="note">Even with hindsight, choosing the better direction, exit or cash at each eligible entry averaged $70.52 a week at base costs. That upper bound applies only to this entry schedule, exposure and exit menu.</div>
<div id="features" class="wrap"></div><p class="fine">Alone adds one switch while holding the other layer at the reference. At reference measures adding the switch to the otherwise unchanged benchmark. Joint contribution is the Shapley allocation over all 14 switches. Related price inputs can share information. None of the base-cost contrasts survived family correction.</p>
<div class="line"><h2>Pair interactions</h2><select id="factor" aria-label="Interaction input"></select></div>
<p class="fine">A positive interaction means that adding one switch helped more when the other was already present. It does not establish a profitable trading rule. Intervals are pointwise, adjusted probabilities account for the family of comparisons.</p><div id="pairs" class="wrap"></div></section>
<section id="windows"><h2>Six windows and the silver test</h2>
<p>On large gold moves, following gold when silver agrees and reversing when it disagrees always produces silver’s direction. The agreement and disagreement legs exhaust the same 5,561 entries. The comparison clocks shift both London observations by an hour.</p>
<div id="sessions" class="wrap"></div>
<p class="fine">The quote replay covers 129 dates in June–November 2025. With a one-second delay, observed spreads and 1 bp extra each way, the combined rule averaged $6.40 a week. Doubling those frictions reduced that to −$10.67. This limited sample has different coverage and costs from the long candle replay.</p></section>
<p class="fine">Retrospective simulation. The design uses previously inspected history and no untouched final holdout. Reported drawdowns use daily or trade-close values and can miss intraday excursions. No orders were sent. All figures are in US dollars. One basis point is 0.01%.</p>
</main><script>
const db=DATA;
const el=id=>document.getElementById(id), money=x=>(x<0?'−':'')+'$'+Math.abs(x).toFixed(2), pct=x=>(100*x).toFixed(2)+'%', color=x=>'<span class="'+(x<0?'neg':'pos')+'">'+money(x)+'</span>', interval=(a,b)=>money(a)+' to '+money(b);
const names={any_gain:'All prior winners',best_prior:'Quarterly leader',pruned_equal:'Remove similar signals',equal_risk:'Inverse volatility',kelly125:'⅛ Kelly',kelly250:'¼ Kelly',stress_equal:'Double-cost survivors',reuse:'First available trade',stress_reuse:'First available, stress filter',grid_pool:'New grid winners',half_each:'Half archive, half grid',reference:'Existing short rule'};
const label={fast:'15-minute return',slow:'120-minute return',silver:'Gold minus silver',vol:'Volatility',dollar:'Dollar index',yield:'Treasury yield',speed:'Scaled momentum',accel:'Acceleration',short_only:'Short only',cutoff_8:'8 bp cutoff',hold_240:'240-minute hold',stop_1R:'Initial stop',breakeven:'Break-even',trail:'Trailing exit'};
for(const [k,v] of Object.entries(names))el('model').add(new Option(v,k));
for(const [k,v] of Object.entries(label))el('factor').add(new Option(v,k));
el('factor').value='silver';
function table(id,head,rows){el(id).innerHTML='<table><thead><tr>'+head.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr class="'+(r[0]===names[el('model').value]?'hot':'')+'">'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table>'}
function chart(w,key){
const path=k=>{let y=10000;return [y,...w.map(r=>y+=r[k])]},a=path(key),b=path('best_prior'),lo=Math.floor(Math.min(...a,...b)/250)*250,hi=Math.ceil(Math.max(...a,...b)/250)*250+50;
let x=i=>82+850*i/(a.length-1),y=v=>193-176*(v-lo)/(hi-lo);
let svg='';
for(let j=0;j<5;j++){let v=lo+j*(hi-lo)/4;svg+='<path d="M82 '+y(v)+'H932" stroke="#dce3dd"/><text x="74" y="'+(y(v)+4)+'" fill="#435a59" text-anchor="end" font-size="14">$'+Math.round(v)+'</text>'}
for(const i of [0,52,104,156,195])svg+='<text font-size="14" fill="#435a59" text-anchor="middle" x="'+x(i)+'" y="221">'+w[i].friday.slice(0,7)+'</text>';
for(let [v,c] of [[b,'#ac7927'],[a,'#087664']])svg+='<polyline points="'+v.map((n,j)=>x(j)+','+y(n)).join(' ')+'" stroke="'+c+'" fill="none" stroke-width="2.5"/>';
el('chart').innerHTML=svg}
function update(){
let fee=+el('fee').value,key=el('model').value,subset=k=>db[k].filter(r=>r.fee===fee),rows=subset('portfolio'),r=rows.find(z=>z.model===key);
chart(subset('portfolio_weeks'),key);
el('caption').innerHTML=names[key]+' averaged <strong>'+money(r.mean)+'</strong> per week. It reached $100 in '+r.hit100+' weeks and $1,000 in '+r.hit1000+'. The worst week was '+money(r.worst)+'.';
table('compare',['Allocation','Mean / wk','95% interval','Median','Weeks ≥ $100','Max drawdown','CAGR','Ending balance'],rows.map(r=>[names[r.model],color(r.mean),interval(r.low,r.high),money(r.median),r.hit100,pct(r.mdd),pct(r.cagr),money(r.ending)]));
table('extra',['Extra windows','Mean / wk','Change','95% interval for change'],subset('incremental').map(r=>[({all:'All prior winners',pick:'One per window',all_stress:'All, stress filter',pick_stress:'One, stress filter'})[r.model],money(r.mean),color(r.delta_mean),interval(r.delta_low,r.delta_high)]));
table('survive',['Family','Selections','Gained','Lost','Flat','Base total','Stress total'],db.families.map(r=>[r.family,r.selected,r.positive,r.negative,r.zero,color(r.contribution),color(r.stress)]));
let effects=subset('effects'),find=(k,s)=>effects.find(r=>r.first===k&&r.scope===s);
table('features',['Input or rule','Alone','At reference','Joint contribution','95% joint interval'],Object.keys(label).map(k=>{let z=find(k,'joint');return [label[k],color(find(k,'standalone').mean),color(find(k,'at_reference').mean),color(z.mean),interval(z.low,z.high)]}));
let f=el('factor').value;
table('pairs',['Paired with '+label[f],'Change','95% interval','Adjusted p'],effects.filter(r=>r.scope==='interaction'&&(r.first===f||r.second===f)).sort((a,b)=>Math.abs(b.mean)-Math.abs(a.mean)).map(r=>[label[r.first===f?r.second:r.first],color(r.mean),interval(r.low,r.high),r.p_max.toFixed(3)]));
table('sessions',['Rule','Trades','Mean / wk','95% interval','Weeks ≥ $100'],subset('sessions').filter(r=>r.lag===0&&['joined','opposite','agreement','disagreement','benchmark_clock','earlier','later'].includes(r.model)).map(r=>[r.model.replaceAll('_',' '),r.trades,color(r.mean),interval(r.low,r.high),r.hit100]))}
for(const k of ['fee','model','factor'])el(k).onchange=update;update()
</script></body></html>"""
(OUT/'report.html').write_text(html.replace('=DATA;','='+json.dumps(data,separators=(',',':'))+';'))
