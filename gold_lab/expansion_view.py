"""Build a standalone viewer for the committed tables."""
from pathlib import Path
import pandas as pd
root=Path('expansion')
page="""<!doctype html>
<html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
<title>Gold | Weekly research results</title>
<style>
*{box-sizing:border-box}body{background:#f5f4ef;color:#142e30;margin:auto;max-width:1080px;padding:26px;font:16px/1.5 system-ui}
header{border-bottom:2px solid #1a4a47;margin-bottom:20px}small,label{font-size:12px;letter-spacing:1px;text-transform:uppercase;font-weight:650}
h1{font:normal clamp(32px,5vw,52px) Georgia;margin:10px 0}section{padding:20px 0} .row{display:flex;gap:16px;flex-wrap:wrap}
.row>*{flex:1;min-width:170px}select{display:block;width:100%;background:white;padding:11px;border:1px solid #90a6a3;border-radius:4px;font-size:15px;margin-top:6px;color:#142e30}
b{display:block;font-size:27px;font-variant-numeric:tabular-nums}article{border-top:1px solid #9fb2b1;padding-top:10px}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap;font-size:14px}
td,th{padding:9px;text-align:right;border-bottom:1px solid #c6d1ce}th:first-child,td:first-child{text-align:left}
#plot{background:white;padding:10px;border-radius:6px}svg{display:block;width:100%;min-width:590px}p{max-width:890px}h2{font-size:21px}
.neg{color:#a43424}.pos{color:#086659}summary{cursor:pointer}footer{border-top:1px solid #9fb2b1;margin-top:24px;font-size:14px}
</style>
<header><small>XAU/USD · V6 &nbsp; / &nbsp; Historical simulation · $10,000</small>
<h1>How often did gold earn $100?</h1>
<p>The two new entries lost money together in the extended test. The earlier model earned a positive average over six matching weeks, with no $100 weeks. Keep these rules in research.</p></header>
<div class=row>
<label>Period<select id=period><option value=extension>Oct 1 – Dec 10, 2026</option><option value=matched>Oct 1 – Nov 6, 2026</option><option value=reused>Feb – Sep 2026</option><option value=discovery>2021 – 2025</option></select></label>
<label>Strategy<select id=model></select></label><label>Cost per side<select id=cost><option>1</option><option selected>2</option><option>4</option><option>8</option></select>basis points</label></div>
<section class=row id=cards></section>
<div class=scroll id=plot></div>
<p id=caption></p>
<h2>Same period and cost</h2><div class=scroll><table><thead><tr><th>Strategy</th><th>Weekly mean</th><th>Median</th><th>Worst week</th><th>Max DD</th><th>$100 weeks</th></tr></thead><tbody id=compare></tbody></table></div>
<p id=coverage></p>
<details><summary>Weekly dollar results</summary><div class=scroll><table><thead><tr><th>Week ending Friday</th><th>P&amp;L</th><th>Cumulative</th></tr></thead><tbody id=tape></tbody></table></div></details>
<h2>Separate bid/ask sample · June–November 2025</h2>
<p>This table always uses 129 quote dates and a one-second routing delay, independent of the date and cost selectors above. P&amp;L includes bid/ask crossing and one additional basis point per side. Stress doubles these frictions. The opposite-direction test was added after reviewing the losses.</p>
<div class=scroll><table><thead><tr><th>Replay</th><th>Trades</th><th>Weekly mean</th><th>Double cost</th><th>Without top 3</th><th>$100 weeks</th></tr></thead><tbody>__REPLAYS__</tbody></table></div>
<p>The detector measures unusually high volatility. Direction is a separate prediction. The upside and downside classifiers estimate whether gold touches +0.5% or −0.5% within 90 minutes. Both barriers can be reached during one trade. Quote snapshots are simulated fills.</p>
<footer><p>New York time. Fixed notional for dollar P&amp;L. Maximum drawdown uses compounded daily returns. Weeks include partial periods and flat days. The horizons overlap. The interval resamples four-week blocks and excludes uncertainty from model selection. Short periods give imprecise estimates.</p>
<p>The 2021–25 sample selected two of 1,584 configurations. No configuration cleared the adjusted significance test. February–September data had already been studied. October–December used fixed selections and weights. The macro-free reference made no trades in that extension. Live results can differ from minute-bar simulations.</p></footer>
<script>
const periods=__PERIODS__,weeks=__WEEKS__;
const $=id=>document.getElementById(id),money=x=>(x<0?'−':'')+'$'+Math.abs(x).toFixed(2);
const names={'equal':'Equal weights','Kelly0.0625':'1/16 Kelly','Kelly0.125':'1/8 Kelly','Kelly0.25':'1/4 Kelly','525:v5:now:time':'08:45 original tree','525:nomacro:now:time':'08:45 without macro','525:move:confirm1:3R':'08:45 confirmation','630:move:pullback5:BE':'10:30 pullback'};
function show(){
 const p=$('period').value,fee=+$('cost').value,select=$('model'),old=select.value;
 const rows=periods.filter(x=>x.period==p&&x.bp==fee);
 const keys=Object.keys(names).filter(k=>rows.some(r=>r.model==k));
 select.replaceChildren(...keys.map(k=>new Option(names[k],k)));select.value=keys.includes(old)?old:'equal';
 const k=select.value,a=rows.find(r=>r.model==k),w=weeks.filter(x=>x.period==p&&x.fee==fee);
 $('cards').innerHTML=[['Weekly average',money(a.weekly)],['$100 or more',a.hit100+' / '+a.weeks+' weeks'],['Without top 3 weeks',money(a.ex_top3)],['Worst drawdown',(100*a.DD).toFixed(2)+'%']].map(([l,v])=>'<article><small>'+l+'</small><b>'+v+'</b></article>').join('');
 const v=w.map(o=>o[k]),high=Math.max(115,...v)*1.05,low=Math.min(-15,...v)*1.05,Y=y=>20+210*(high-y)/(high-low),dx=800/v.length;
 $('plot').innerHTML='<svg viewBox="0 0 912 270" role="img" aria-label="Weekly profit in dollars. Green bars gain and rust bars lose.">'+
 [0,100].map(n=>'<path d="M70 '+Y(n)+'h810" stroke="'+(n?'#996100':'#92aaa5')+'" stroke-dasharray="'+(n?'6 4':'0')+'"/><text x="8" y="'+(Y(n)+4)+'" font-size="14">$'+n+'</text>').join('')+
 w.map((x,i)=>'<rect x="'+(72+i*dx)+'" width="'+(.8*dx)+'" y="'+Math.min(Y(0),Y(v[i]))+'" height="'+Math.abs(Y(0)-Y(v[i]))+'" fill="'+(v[i]<0?'#b24b33':'#157165')+'"><title>'+x.week+' · '+money(v[i])+'</title></rect>').join('')+
 '<text x="72" y="258" font-size="14">'+w[0].week+'</text><text text-anchor="end" x="872" y="258" font-size="14">'+w.at(-1).week+'</text></svg>';
 $('caption').textContent='The dashed line marks $100. '+a.down_weeks+' losing weeks and '+a.flat_weeks+' flat weeks. The 95% interval for average weekly P&L runs from '+money(a.lo)+' to '+money(a.hi)+'.';
 $('compare').innerHTML=rows.map(x=>'<tr><td>'+(x.model==k?'● ':'')+names[x.model]+'</td><td class="'+(x.weekly<0?'neg':'pos')+'">'+money(x.weekly)+'</td><td>'+money(x.median)+'</td><td>'+money(x.worst_week)+'</td><td>'+(x.DD*100).toFixed(2)+'%</td><td>'+x.hit100+'</td></tr>').join('');
 $('coverage').textContent=p=='extension'?'The original tree needs current dollar data. Select October 1 – November 6 for matching dates.':'Dollar and yield inputs use a seven-day lag. The two selected entries use only gold and silver.';
 let sum=0;$('tape').innerHTML=w.map(x=>'<tr><td>'+x.week+'</td><td>'+money(x[k])+'</td><td>'+money(sum+=x[k])+'</td></tr>').join('');
}document.querySelectorAll('select').forEach(s=>s.onchange=show);show();
</script></html>"""
for key in ['periods','weeks']:
    page=page.replace('__'+key.upper()+'__',pd.read_csv(root/(key+'.csv')).to_json(orient='records'))

e=pd.read_csv(root/'execution.csv',index_col='key')
labels={'v5:1:timed:fixed':'08:45 original · 90 min','v5:2:timed:fixed':'Wait for 1-minute confirmation',
'v5:1:trail:fixed':'Initial and trailing stops','v5:1:adaptive:fixed':'Conditional extension',
'v5:1:timed:risk':'Size by volatility','v5:1:timed:spread':'Size by forecast and spread',
'anticipate:1:timed:fixed':'Before expansion · four windows','active:1:timed:fixed':'Active expansion · four windows',
'inverse:1:timed:fixed':'Opposite direction · exploratory'}
rows=[]
for k,label in labels.items():
    r=e.loc[k+':ret']
    stressed=e.loc[k+':stress']
    cells=[label,str(int(r.trades)),*(f"${v:,.2f}" for v in [r.weekly,stressed.weekly,r.ex_top3]),f"{int(r.hit100)} / 26"]
    rows.append('<tr>'+''.join('<td>'+v+'</td>' for v in cells)+'</tr>')
(root/'weekly.html').write_text(page.replace('__REPLAYS__',''.join(rows)))
