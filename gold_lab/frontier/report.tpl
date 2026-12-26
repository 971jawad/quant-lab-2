<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gold research 13 · Sizing and session tests</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f3ee;color:#182f30;font:16px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1160px;margin:auto;padding:28px 4% 60px}header{border-top:4px solid #234641;padding:22px 0 8px}
.kicker{font-size:12px;font-weight:750;letter-spacing:.14em;text-transform:uppercase;color:#50665f}h1,h2{font:normal clamp(30px,4.6vw,54px)/1.08 Georgia,serif;letter-spacing:-.025em;margin:16px 0}h2{font-size:28px}p{max-width:82ch;margin:8px 0 16px}
small,.hint,label{color:#48605d;font-size:14px}.hint{margin:10px 0 0}section{background:#fffefa;border:1px solid #dbdfd6;border-radius:12px;padding:clamp(15px,3vw,28px);margin:16px 0}
.bar,.stats{display:flex;align-items:center;gap:14px;flex-wrap:wrap}label{flex:1;font-weight:600;min-width:160px}label:first-child{flex:1.3}
select{display:block;border:1px solid #9faea7;font:inherit;padding:10px 6px;border-radius:5px;color:#143531;background:#fff;width:100%;margin-top:5px}
.stats{display:grid;grid-template-columns:repeat(4,1fr);margin:22px 0;border-block:1px solid #d5ddd9;padding:14px 0;gap:16px}.stats b{display:block;font-size:clamp(20px,2.7vw,29px);font-weight:590;letter-spacing:-.04em}
.warning{border-left:4px solid #b77928;padding:10px 14px;background:#fbf2e1;color:#624817;font-size:15px}
svg{width:100%;display:block;overflow:visible}input{accent-color:#096961;width:100%;margin:10px 0}#point{font-size:14px;min-height:24px}
.scroll{max-width:100%;overflow:auto}table{border-collapse:collapse;font-size:14px;min-width:100%}td,th{text-align:right;padding:9px 10px;border-bottom:1px solid #dde4de;white-space:nowrap}
td:first-child,th:first-child{text-align:left;padding-left:2px}th{color:#4c615e;font-size:13px}tr[data-sel=true]{background:#e1f2ed}
button{background:none;font:inherit;font-weight:550;color:#086254;border:0;cursor:pointer;padding:2px;text-decoration:underline;text-underline-offset:3px}
.neg{color:#a73d28}.teal{color:#00695c}.gold{color:#975b10}details{margin-top:16px}summary{cursor:pointer;font-weight:600}
@media(max-width:650px){.stats{grid-template-columns:repeat(2,1fr)}label{min-width:100%}section{border-radius:6px}main{padding:14px 3%}h2{font-size:24px}body{font-size:15px}td,th{padding:8px}}
</style></head><body><main>
<header><div class="kicker">XAU/USD &nbsp; / &nbsp; Research 13 &nbsp; / &nbsp; $10,000 simulation</div>
<h1>What did the extra trades earn?</h1>
<p>Gold options volatility helped size the New York trade. A later Shanghai window lifted the historical average but lost money over five additional weeks. The morning window undermined the combination selected for the 2026 check.</p>
<p class="warning"><b>Keep V12 as the comparison.</b> Neither the income targets nor the test for a reliable improvement passed. No account settings changed.</p></header>
<section>
<div class="bar">
<label>Strategy<select id="policy"></select></label>
<label>Calendar<select id="period"><option value="main">Jan 2023 – Sep 2026</option><option value="review">Review · 2023–25</option><option value="challenge">Check · Jan–Sep 2026</option><option value="extension">Oct 1 – Nov 6, 2026</option></select></label>
<label>Cost on each fill<select id="fee"><option value="2">Base · 2 bp</option><option value="4">Double · 4 bp</option><option value="8">Quadruple · 8 bp</option></select></label>
</div>
<p class="hint" id="explain"></p>
<div class="stats" id="metrics"></div>
<div class="kicker">Closing balance in USD</div>
<div class="hint"><b class="teal" id="legend"></b> &nbsp; / &nbsp; <b class="gold">V12 comparison</b></div>
<svg role="img" aria-label="Weekly closing balances versus V12" id="chart"></svg>
<input id="week" type="range" min="0" aria-label="Inspect a week">
<div id="point" aria-live="polite"></div>
<p class="hint" id="risk"></p><p class="hint" id="test"></p>
<h2>How often did it pay?</h2><div class="stats" id="hits"></div><p id="tail"></p>
<div class="scroll"><table><thead><tr><th>Compare a rule</th><th>Trades</th><th>Mean / wk</th><th>Median</th><th>Excl. top 3</th><th>Worst wk</th><th>Closed DD</th><th>Open DD¹</th></tr></thead><tbody id="policies"></tbody></table></div>
<p class="hint">Each period starts with $10,000 and includes idle weekdays. Weeks end Friday. Boundary weeks can be partial. ¹Open drawdown includes one-minute extremes across the main period, with the high-water mark first if the order of two extremes is unknown.</p>
</section>
<section>
<div class="kicker">Execution check &nbsp; / &nbsp; Jan 2023 – May 22, 2026</div><h2>Changing the fill assumption</h2>
<p>These 177 weeks have a second source of bid and ask quotes. The clock, trade direction and exit decision stay fixed. The table reports dollars per week over this shorter interval.</p>
<div class="bar"><label>Route delay on both sides<select id="lag"><option value="0">Immediate</option><option value="1" selected>1 second</option><option value="5">5 seconds</option></select></label>
<label>Trading friction<select id="friction"><option value="1,0">Spread only</option><option value="1,1" selected>Spread + 1 bp per fill</option><option value="1,2">Spread + 2 bp per fill</option><option value="2,2">2× spread + 2 bp per fill</option></select></label></div>
<div class="scroll"><table><thead><tr><th>Rule</th><th>Trades</th><th>Mean / wk</th><th>Vs V12</th><th>95% interval</th><th>Adjusted p</th><th>Closed DD</th></tr></thead><tbody id="quotes"></tbody></table></div>
<p class="hint">The quote archive overlaps the original test. A second price source can check fills, but the shared dates supply no independent test of the signal. Available quantity, broker fees, rejection rates and market impact are unknown.</p>
</section>
<section><div class="kicker">Component analysis &nbsp; / &nbsp; Jan 2023 – Sep 2026 · 2 bp</div>
<h2>Which inputs helped?</h2><p>Each contribution averages the effect of adding that input family across all combinations of the other two. The result depends on where the model uses the input. The intervals include zero for every input here.</p>
<div class="scroll"><table><thead><tr><th>Test</th><th>Change / wk</th><th>95% interval</th><th>Adjusted p</th></tr></thead><tbody id="effects"></tbody></table></div>
<details><summary>How the tests fit together</summary><p>Of 38 eligible original variants, none cleared the 2023–25 review. A second comparison selected New York sizing with both Asian windows before the 2026 challenge. It averaged $19.35 a week in that challenge versus $51.88 for V12. Removing the morning leg looked better after examining the results.</p>
<p>The options indicator comes from GVZ, an index of volatility implied by gold ETF options. The other inputs use GLD holdings and pricing, and Shanghai benchmark gaps after converting gold to yuan. The default uses the second previous observation in each series. Quarterly models combine expanding and trailing three-year histories.</p>
<p>Pointwise intervals use 5,000 paired circular block draws of four weeks. Adjusted p-values use centered maximum statistics within each reported test family. Earlier inspection of these markets remains a source of selection risk. Kelly draws on the last 156 available weeks and stops allocating when conservative estimates fail.</p></details>
</section>
<section><div class="kicker">Five more weeks &nbsp; / &nbsp; Nov 9 – Dec 11, 2026</div><h2>The extra windows lost $151.45</h2>
<p>Four morning trades lost $124.93. Seven later trades lost $26.72. Sizing each Asian trade to a 50 bp volatility budget reduced the combined loss to $87.00. These are separate account replays at 2 bp per fill. The New York forecasts ended November 6.</p></section>
<footer class="hint">Historical research only · No forward fills · USD · 1 basis point equals 0.01% of notional. Source and reproduction notes accompany this report.</footer>
</main>
<script>
const data=__TABLES__;
const names={V12_all:'V12 · all entries',tilt_options:'New York + GVZ',split_full_full:'GVZ + both windows',split_pm:'GVZ + later window',risk_cap:'Both · Asian risk cap',fixed_brake:'Both · loss brake',equal_risk:'Equal risk',vol_target:'Volatility target',eligible:'Eligibility switch',kelly125:'⅛ Kelly',kelly250:'¼ Kelly',raw125:'⅛ Kelly · no brake',raw250:'¼ Kelly · no brake'};
const descriptions={V12_all:'Original control retained after the review. The same New York direction is used in every comparison.',tilt_options:'Changes size using lagged implied volatility. The New York trades stay the same.',split_full_full:'Secondary selection made before looking at the 2026 check. Adds both Shanghai windows to New York with GVZ.',split_pm:'Exploratory comparison. The morning window was left out. It looked favorable after seeing 2026.',risk_cap:'Follow-up diagnostic after observing losses. Scales both Asian windows down when expected volatility rises.'};
const el=k=>document.getElementById(k),usd=x=>x.toLocaleString('en-US',{style:'currency',currency:'USD'}),pct=x=>x==null?'—':(100*x).toFixed(2)+'%', interval=(a,b)=>usd(a)+' to '+usd(b);
const metric=(a,b)=>'<div><small>'+a+'</small><b>'+b+'</b></div>',tr=(cells,sel=false)=>'<tr data-sel="'+sel+'">'+cells.map(c=>'<td class="'+(String(c).startsWith('-$')?'neg':'')+'">'+c+'</td>').join('')+'</tr>';
el('policy').innerHTML=Object.entries(names).map(([a,b])=>'<option value="'+a+'">'+b+'</option>').join('');
el('policy').value='split_pm';
function render(){
 const k=el('policy').value,period=el('period').value,fee=+el('fee').value,keep=a=>a.period==period&&a.fee==fee;
 const rows=data.allocation.filter(keep),a=rows.find(r=>r.policy==k),w=data.allocation_weeks.filter(keep);
 el('explain').textContent=descriptions[k]||'Retrospective portfolio comparison across all three windows. Quarterly weights use only earlier settled weeks.';
 el('metrics').innerHTML=metric('Mean per week',usd(a.mean))+metric('Total net',usd(a.net))+metric('Closed drawdown',pct(a.dd))+metric('Open drawdown¹',pct(a.marked_dd));
 el('legend').textContent=names[k];
 const sums=key=>{let acc=10000;return [acc,...w.map(r=>acc+=r[key])]},line=sums(k),base=sums('V12_all');
 let svg=el('chart'),width=Math.max(280,svg.clientWidth),h=230;
 svg.setAttribute('viewBox','0 0 '+width+' '+h);
 const high=Math.max(...line,...base)+60,low=Math.min(...line,...base)-60,X=i=>65+(width-76)*i/w.length,Y=v=>10+(high-v)/(high-low)*(h-42);
 let axis='';
 for(let i=0;i<=4;i++){let val=low+(high-low)*i/4;axis+='<path d="M65 '+Y(val)+' H'+(width-10)+'" stroke="#dfe1de"/><text x="0" y="'+(Y(val)+4)+'" font-size="12" fill="#49635a">$'+Math.round(val).toLocaleString('en-US')+'</text>'}
 const path=(l,c)=>'<polyline fill="none" stroke="'+c+'" stroke-width="2.4" points="'+l.map((v,i)=>X(i)+','+Y(v)).join(' ')+'"/>';
 svg.innerHTML=axis+path(base,'#ae7221')+path(line,'#036b62')+'<g id="cursor"></g><g font-size="12" fill="#48605d"><text x="65" y="225">'+w[0].friday+'</text><text text-anchor="end" x="'+(width-10)+'" y="225">'+w[w.length-1].friday+'</text></g>';
 const sl=el('week');sl.max=w.length-1;sl.value=w.length-1;
 function inspect(){let i=+sl.value,r=w[i];el('point').textContent='Week ending '+r.friday+'   ·   '+usd(r[k])+'   ·   Balance '+usd(line[i+1])+'   ·   V12 '+usd(base[i+1]);el('cursor').innerHTML='<circle r="4.7" fill="#00695c" cx="'+X(i+1)+'" cy="'+Y(line[i+1])+'"/>'}
 sl.oninput=inspect;inspect();
 svg.onpointermove=e=>{sl.value=Math.round((e.clientX-svg.getBoundingClientRect().left-65)/(width-76)*w.length)-1;inspect()};
 let sim=data.simulation.find(v=>v.fee==fee&&v.policy==k);
 el('risk').textContent=(a.cagr==null?'Short interval. Annualized statistics omitted.':'CAGR '+pct(a.cagr)+'  ·  CAGR / closed drawdown '+(a.calmar==null?'—':a.calmar.toFixed(2)))+(period=='main'?'  ·  CAGR / open drawdown '+(a.cagr/a.marked_dd).toFixed(2)+'  ·  '+pct(sim.loss)+' of 5,000 resampled years lost money.':'');
 el('test').textContent=(k=='V12_all'?'This is the original comparison.':period=='extension'?'The six-week extension is too short for a useful interval.':'Weekly difference versus V12 is '+usd(a.delta_mean)+'. The paired 95% interval runs from '+interval(a.delta_low,a.delta_high)+'.');
 el('hits').innerHTML=metric('Days ≥ $100',a.hit100+' / '+a.days)+metric('Days ≤ −$100',a.loss100+' / '+a.days)+metric('Weeks ≥ $1,000',a.hit1000+' / '+a.weeks)+metric('Mean per weekday',usd(a.net/a.days));
 el('tail').textContent=a.positive+' profitable weeks, '+a.negative+' losing and '+a.idle+' flat. Best week '+usd(a.best)+'. Worst week '+usd(a.worst)+'.';
 el('policies').innerHTML=rows.map(r=>tr(['<button data-policy="'+r.policy+'">'+names[r.policy]+'</button>',r.trades,usd(r.mean),usd(r.median),usd(r.ex3),usd(r.worst),pct(r.dd),pct(r.marked_dd)],r.policy==k)).join('');
 el('policies').querySelectorAll('button').forEach(b=>b.onclick=()=>{el('policy').value=b.dataset.policy;render();el('policy').focus()});
}
function quotes(){
 const [width,fee]=el('friction').value.split(',').map(Number);
 el('quotes').innerHTML=data.execution.filter(a=>a.lag==+el('lag').value&&a.fee==fee&&a.width==width).map(a=>tr([names[a.policy],a.trades,usd(a.mean),usd(a.delta_mean),interval(a.delta_low,a.delta_high),a.policy=='V12_all'?'—':a.delta_p_max.toFixed(3),pct(a.dd)])).join('')
}
let labels={asia:'Asia',tilt:'NY sizing',both:'Both',fund:'Fund demand',options:'GVZ',shanghai:'Shanghai gap'};
el('effects').innerHTML=data.effects.slice(0,9).map(a=>tr([a.contrast.split('_').map(v=>labels[v]).join(' · '),usd(a.mean),interval(a.low,a.high),a.p_max.toFixed(3)])).join('');
for(let k of ['policy','period','fee'])el(k).onchange=render;
for(let k of ['lag','friction'])el(k).onchange=quotes;
window.onresize=render;render();quotes();
</script></body></html>
