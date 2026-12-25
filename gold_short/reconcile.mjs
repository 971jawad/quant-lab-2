// Market-data reconciliation only; no signal, sizing or execution rules.
const DT=900000,DAY=86400000;
export const sameOHLC=(a,b)=>a.slice(1,5).every((v,j)=>Math.abs(v-b[j+1])<=1e-8);
export function finalizedRows(hist,rt,boundary,started,validate){
  const dayStart=Math.floor(started/DAY)*DAY,map=new Map();
  for(const [rows,live] of [[hist,false],[rt,true]])for(const a of rows){
    if(!validate(a)||a[0]+DT>boundary||(live?a[0]<dayStart:a[0]>=dayStart))continue;
    const prev=map.get(a[0]);
    if(prev&&!sameOHLC(prev,a))throw Error('Conflicting provider rows '+new Date(a[0]).toISOString());
    map.set(a[0],a);
  }
  return map;
}
export async function reconcileBars({id,old,incoming,confirm,started}){
  const map=new Map(old.map(a=>[a[0],a]));
  const revisions=[...incoming].filter(([t,a])=>map.has(t)&&!sameOHLC(map.get(t),a));
  let audit=[];
  if(revisions.length){
    const checked=await confirm();
    for(const [t,a] of revisions){
      const b=checked.get(t);
      if(!b||!sameOHLC(a,b))throw Error('Unconfirmed finalized candle revision '+id+' '+new Date(t).toISOString());
      audit.push({instrument:id,candle:new Date(t).toISOString(),previous:map.get(t),revised:b,confirmedAt:new Date().toISOString(),method:'two uncached observations of same provider'});
    }
    for(const [t] of revisions)incoming.set(t,checked.get(t));
  }
  for(const [t,a] of incoming)map.set(t,a);
  return {bars:[...map.values()].filter(a=>a[0]>=started-55*DAY).sort((a,b)=>a[0]-b[0]),audit};
}
