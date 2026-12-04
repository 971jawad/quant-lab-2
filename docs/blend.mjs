const id = x => document.getElementById(x);
const num = x => Number.isFinite(x) ? x.toFixed(2) : '—';
const pct = x => Number.isFinite(x) ? num(x) + '%' : '—';
const names = {investor:'Selected investor',team_original:'Original trader + investor',trader:'Trader family',
blend_75_25:'75% investor / 25% trader',blend_50_50:'50% investor / 50% trader',blend_25_75:'25% investor / 75% trader',
long_only_75_25:'75 / 25 long-only trader',gated_75_25:'75 / 25 investor gated',
investor_half_kelly:'Investor + half Kelly',blend_half_kelly:'75 / 25 + half Kelly'};
fetch('blend-study.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error();return r.json()}).then(report=>{
 const selected=report.selection.selected;
 id('summary').textContent = 'Development selected ' + names[selected] + '. All periods have been inspected in previous research.';
 function render(){
  const period=id('window').value, stressed=id('stress').checked, rows=id('rows');
  rows.replaceChildren();
  for(const [key,label] of Object.entries(names)){
   const entry=report.results[key][period], m=stressed?entry.stress:entry.metrics, normal=entry.metrics;
   const direction=stressed?null:normal.direction;
   const nulltest=period==='reused'&&!stressed?report.coin_flip[key]:null;
   const row=rows.insertRow();
   for(const value of [label+(selected===key?' (selected)':''),m.days,pct(m.cagr_pct),pct(m.max_dd_pct),
    num(m.sharpe),num(m.sortino),num(m.calmar),num(m.treynor_es),num(m.beta_es),
    pct(m.dsr_4572==null?null:m.dsr_4572*100),num(nulltest?.rank_p),num(m.daily_profit_factor),
    num(m.closed_cycle_profit_factor),pct(direction?.accuracy_pct),pct(direction?.always_long_pct),
    pct(direction?.coverage_pct),pct(normal.mean_gross_target*100)]) row.insertCell().textContent=value;
  }
 }
 id('window').addEventListener('change',render);id('stress').addEventListener('change',render);render();
 const s=report.signal_disagreement.reused;
 id('explanation').textContent = 'The investor uses one long-only 200-session guard. The original team averages three tactical rules and three investor rules, including short signals. On reused dates, the tactical sleeve pointed short on '+pct(s.fraction_opposed*100)+' of '+s.investor_active_and_trader_nonzero+' observations where the guard was long and the tactical sleeve was active.';
 id('correlation').textContent = 'The investor and original team had '+num(report.correlation.investor.team_original)+' correlation between daily net returns in the reused evaluation.';
 const interval=report.intervals_vs_investor[selected];
 if(interval) id('interval').textContent='The selected blend’s mean annual excess over the investor was '+pct(interval.annual_mean_excess_vs_momentum_pct)+' with a descriptive 95% paired block interval from '+interval.annual_mean_excess_ci95_pct.map(pct).join(' to ')+'.';
 for(const limit of report.limitations){const li=document.createElement('li');li.textContent=limit;id('limits').append(li)}
 id('report').hidden=false;
}).catch(()=>{id('summary').textContent='The comparison could not load.'});
