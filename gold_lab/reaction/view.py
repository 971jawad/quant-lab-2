from pathlib import Path
import pandas as pd
root=Path(__file__).parent
def dataset(suffix):
    return pd.concat([pd.read_csv(root/(k+'_'+suffix+'.csv')) for k in ('old','main')])
stats=dataset('stats')
weekly=dataset('weekly')
h=pd.read_csv(root/'hindsight_only.csv').query("opportunities=='selected'")
page="""<!doctype html><html lang="en"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gold breakout research | Weekly results</title>
<style>
*{box-sizing:border-box}body{max-width:1100px;padding:28px;margin:auto;background:#f4f3ef;color:#153432;font:16px/1.48 system-ui}
h1{font:normal clamp(34px,5vw,50px) Georgia;margin:9px 0}p{max-width:880px}small,label{letter-spacing:1.1px;text-transform:uppercase;color:#43635d;font-size:12px;font-weight:700}
h2{font-size:20px;margin:24px 0 7px}.grid{display:flex;flex-wrap:wrap;gap:15px;margin:20px 0}.grid>*{flex:1;min-width:160px}
select{width:100%;display:block;font-size:16px;color:inherit;background:white;border:1px solid #8da39f;padding:10px;margin-top:6px}
b{display:block;font-size:26px}article{padding-top:10px;border-top:2px solid #45605f}.pane{overflow:auto;background:white;padding:12px}svg{min-width:650px;width:100%;display:block}td,th{padding:9px;text-align:right;white-space:nowrap;border-bottom:1px solid #dbe1de}td:first-child,th:first-child{text-align:left}table{width:100%;font-variant-numeric:tabular-nums;border-collapse:collapse;font-size:14px}details{padding:15px 0}summary{cursor:pointer}.note{padding:12px 20px;background:#e8e5d6;margin:24px 0}footer{font-size:14px}
</style><small>V7 · XAU/USD · simulated · $10,000</small>
<h1>Can gold breakouts earn $100 a week?</h1>
<p>The conditional rule lost money across three periods at two basis points per side. Compare the cost of trading more often with the opportunities lost when the model waits for stronger evidence.</p>
<div class="grid"><label>Market period<select id="p"><option value="recent">2026 through Dec 10</option><option value="discovery">2021–2025</option><option value="earlier">2013–2017</option></select></label>
<label>Trading rule<select id="model"></select></label><label>Basis points per side<select id="b"><option>1</option><option selected>2</option><option>4</option><option>8</option></select></label></div>
<div class="grid" id="metrics"></div>
<div class="pane" id="chart"></div><p id="detail"></p>
<div class="note"><strong>What if every direction call were correct?</strong><p id="oracle"></p></div>
<h2>Compare rules on the same dates</h2><div class="pane"><table><thead><tr><th>Rule</th><th>Trades</th><th>Mean week</th><th>Median</th><th>Excluding best 3</th><th>Max drawdown</th><th>$100 weeks</th></tr></thead><tbody id="rows"></tbody></table></div>
<details><summary>All weeks for the selected rule</summary><div class="pane"><table><thead><tr><th>Friday</th><th>Weekly result</th><th>Running total</th></tr></thead><tbody id="dates"></tbody></table></div></details>
<footer>All dollar figures use fixed notional. Drawdown compounds daily returns. Dates include partial weeks, holidays and idle periods. Signals use closed one- and five-minute bars. The primary rule holds for an hour, with delayed exits when bars are missing. The protected version adds a stop and a 2R target. A separate bid/ask replay, the 08:45 comparison and the quarterly filter are in the accompanying files.</footer>
<script>
const data=__S__,weeks=__W__,oracle=__H__;
const labels={full:"Conditional direction",local:"Gold candles only",level:"One-minute level",always_follow:"Always follow",always_fade:"Always fade",prob_only:"Probability only",excursion_only:"Excursions only",follow_leg:"Continuation trades",reverse_leg:"Reversal trades",protected:"Stop and 2R target",scaled:"Risk and cost sizing",no_bond:"Without Treasury",no_fx:"Without FX",no_silver:"Without silver",no_confirmation:"Without confirmation",slot_180:"London window",slot_510:"US release window",slot_615:"US midmorning",slot_780:"US afternoon"};
const $=i=>document.getElementById(i),usd=v=>(v<0?"−":"")+"$"+Math.abs(v).toFixed(2);
for (const [id,label] of Object.entries(labels)) $("model").add(new Option(label,id));
function show(){
const p=$("p").value,b=+$("b").value,k=$("model").value,keep=r=>r.period===p&&r.bp===b;
const t=data.filter(keep),s=t.find(r=>r.model===k),w=weeks.filter(keep),a=w.map(r=>r[k]);
$("metrics").innerHTML=[["Weekly mean",usd(s.meanUSD)],["Weeks at $100+",s.weekly100+" of "+s.weeks],["Worst week",usd(s.worst)],["After top 3 removed",usd(s.minus_best3)]].map(([x,y])=>'<article><small>'+x+'</small><b>'+y+'</b></article>').join("");
const low=Math.min(-25,...a)*1.05,high=Math.max(115,...a)*1.05,Y=v=>15+210*(high-v)/(high-low),dx=810/a.length;
$("chart").innerHTML='<svg viewBox="0 0 900 260" role="img" aria-label="Weekly dollar profit and loss with $100 target">'+[0,100].map(n=>'<path d="M65 '+Y(n)+'h825" stroke="'+(n?'#91680f':'#92a5a0')+'" stroke-dasharray="'+(n?'6 5':'0')+'"/><text x="6" y="'+(Y(n)+4)+'">$'+n+'</text>').join('')+a.map((r,i)=>'<rect x="'+(70+dx*i)+'" width="'+dx*.82+'" height="'+Math.abs(Y(r)-Y(0))+'" y="'+Math.min(Y(r),Y(0))+'" fill="'+(r<0?'#b24934':'#0b7461')+'"><title>'+w[i].friday+' · '+usd(r)+'</title></rect>').join("")+'<text x="70" y="250">'+w[0].friday+'</text><text x="880" y="250" text-anchor="end">'+w.at(-1).friday+'</text></svg>';
$("detail").textContent=s.won+" winning weeks, "+s.lost+" losing weeks and "+s.idle+" flat weeks. The dashed line marks the $100 target.";
const h=oracle.find(keep);
$("oracle").textContent="For the primary conditional rule only, "+h.trades+" selected entry times could have generated at most "+usd(h.hindsight_mean)+" a week on average with the same one-hour exits. Only "+h.possible100+" of "+h.weeks+" weeks could have reached $100. This deliberately impossible calculation looks ahead to choose the best direction or skip the trade.";
$("rows").innerHTML=t.map(r=>'<tr><td>'+(r.model===k?'● ':'')+labels[r.model]+'</td><td>'+r.trades+'</td><td>'+usd(r.meanUSD)+'</td><td>'+usd(r.medianUSD)+'</td><td>'+usd(r.minus_best3)+'</td><td>'+(r.maxDD*100).toFixed(1)+'%</td><td>'+r.weekly100+'</td></tr>').join("");
let sum=0;$("dates").innerHTML=w.map(r=>'<tr><td>'+r.friday+'</td><td>'+usd(r[k])+'</td><td>'+usd(sum+=r[k])+'</td></tr>').join("");
}
document.querySelectorAll("select").forEach(a=>a.onchange=show);show();
</script></html>"""
for key,d in [('S',stats),('W',weekly),('H',h)]:page=page.replace('__'+key+'__',d.to_json(orient='records'))
(root/'weekly.html').write_text(page)
