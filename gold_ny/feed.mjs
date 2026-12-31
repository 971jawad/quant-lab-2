// Read-only Dukascopy market data. Zero prices and unpaired minute bars stay missing.
import {getRealTimeRates,getHistoricalRates} from 'dukascopy-node';
import {complete,minute} from './candles.mjs';
const [mode,from,to]=process.argv.slice(2);
async function minutes(instrument) {
  const dates={from:new Date(+from),to:new Date(+to)};
  const [b,a]=await Promise.all(['bid','ask'].map(priceType=>getHistoricalRates({
    instrument,priceType,dates,timeframe:'m1',format:'array',volumes:false,
    useCache:false,retryCount:1,rateLimitRetryCount:1
  })));
  const ask=new Map(a.map(x=>[x[0],x]));
  if(ask.size!==a.length || new Set(b.map(x=>x[0])).size!==b.length)throw Error('Duplicate minute');
  return b.flatMap(x=>{
    const y=ask.get(x[0]);
    if(!y || x[0]<+from || x[0]>=+to)return [];
    if(![x,y].every(z=>z.length>=5&&z.slice(0,5).every(q=>Number.isFinite(q)&&q>0)
      && z[2]>=Math.max(z[1],z[4])&&z[3]<=Math.min(z[1],z[4])))return [];
    if(x[1]>y[1]||x[4]>y[4])return [];
    return [[x[0],...[1,2,3,4].map(i=>(x[i]+y[i])/2)]];
  });
}
async function liveBars(instrument) {
  const rows = await minutes(instrument);
  const end = Number(to);
  return complete(rows,end,Date.now(),()=>getHistoricalRates({
    instrument,timeframe:'tick',format:'array',useCache:false,
    dates:{from:new Date(end-2*minute),to:new Date()},retryCount:1,rateLimitRetryCount:1
  }));
}
if(mode==='quote'){
  const rows=await getRealTimeRates({instrument:'xauusd',timeframe:'tick',format:'array',last:10});
  const r=rows.filter(x=>x[2]>0 && x[1]>=x[2] && x[0]<=Date.now()).sort((a,b)=>b[0]-a[0])[0];
  if(!r)throw Error('No valid gold quote');
  console.log(JSON.stringify({ms:r[0],bid:r[2],ask:r[1]}));
}else if(mode==='bars'){
  const [gold,silver]=await Promise.all(['xauusd','xagusd'].map(liveBars));
  console.log(JSON.stringify({gold:gold.rows,silver:silver.rows,
    finalMinuteTicks:{gold:gold.count,silver:silver.count}}));
}else if(mode==='seed'){
  console.log(JSON.stringify(await minutes('xauusd')));
}else throw Error('Read-only adapter requires quote, bars or seed');
