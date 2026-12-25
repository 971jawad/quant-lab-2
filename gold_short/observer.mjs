import fs from 'node:fs';
import crypto from 'node:crypto';
import {getHistoricalRates,getRealTimeRates} from 'dukascopy-node';
import {finalizedRows,reconcileBars} from './reconcile.mjs';
import {DT,DAY,CUTOFF,initial,signal,eligible,mark,trail,enter,validQuote,names} from './policy.mjs';
const file='docs/gold-short/state.json',now=()=>Date.now(),iso=t=>new Date(t).toISOString(),ids=['xauusd','xagusd','eurusd','xauusdAsk'];
const hash=crypto.createHash('sha256').update(fs.readFileSync(new URL('./policy.mjs',import.meta.url))).update(fs.readFileSync(new URL(import.meta.url))).update(fs.readFileSync(new URL('./reconcile.mjs',import.meta.url))).digest('hex');
fs.mkdirSync('docs/gold-short',{recursive:true});
const s=fs.existsSync(file)?JSON.parse(fs.readFileSync(file)):initial(hash,iso(now()));
if(s.codeHash!==hash)throw Error('Frozen policy/observer changed; new experiment required');
if(!s.bars.xauusd&&fs.existsSync('docs/gold-m15/state.json')){
 const old=JSON.parse(fs.readFileSync('docs/gold-m15/state.json'));
 for(const id of ids.slice(0,3))s.bars[id]=(old.bars[id]??[]).filter(a=>a[0]<=CUTOFF);
}
function save(){fs.writeFileSync(file+'.tmp',JSON.stringify(s,null,2)+'\n');fs.renameSync(file+'.tmp',file)}
function obs(status,details={}){s.status=status;s.updated=iso(now());s.observations.push({at:s.updated,status,...details});save();}
const validate=a=>Array.isArray(a)&&a.length>=5&&a.slice(0,5).every(Number.isFinite)&&a[0]%DT===0&&a.slice(1,5).every(x=>x>0)&&a[2]>=Math.max(a[1],a[3],a[4])&&a[3]<=Math.min(a[1],a[2],a[4]);
async function quote(){const rows=await getRealTimeRates({instrument:'xauusd',timeframe:'tick',format:'array',last:10});const t=now();return rows.filter(x=>Array.isArray(x)&&x.length>=3&&x.slice(0,3).every(Number.isFinite)&&x[1]>=x[2]&&x[2]>0&&x[0]<=t).sort((a,b)=>a[0]-b[0]).at(-1);}
try{
 const started=now(),boundary=Math.floor(started/DT)*DT;
 const tick=await quote();
 if(!validQuote(tick,now())){obs('STALE_QUOTE',{lastTick:tick?iso(tick[0]):null});process.exit(2)}
 if(s.lastQuote&&tick[0]-s.lastQuote>360000)s.observations.push({at:iso(now()),status:'QUOTE_GAP',previous:iso(s.lastQuote),received:iso(tick[0]),durationMs:tick[0]-s.lastQuote});
 mark(s,tick);save();
 if(boundary<=s.lastBoundary){obs('MONITORING',{quoteAt:iso(tick[0]),ask:tick[1],bid:tick[2]});process.exit(0)}
 const staged={},revisions=[];
 for(const id of ids){
  const isAsk=id==='xauusdAsk',instrument=isAsk?'xauusd':id,priceType=isAsk?'ask':'bid';
  const old=s.bars[id]??[],from=old.length?Math.max(old.at(-1)[0]-DAY,started-4*DAY):started-(isAsk?4:50)*DAY;
  const load=async()=>{const midnight=Math.floor(started/DAY)*DAY;const hist=from<midnight?await getHistoricalRates({instrument,timeframe:'m15',format:'array',priceType,dates:{from:new Date(from),to:new Date(midnight)},retryCount:2,useCache:false}):[];const rt=await getRealTimeRates({instrument,timeframe:'m15',format:'array',priceType,dates:{from:new Date(midnight)}});return finalizedRows(hist,rt,boundary,started,validate);};
  const result=await reconcileBars({id,old,incoming:await load(),confirm:load,started});staged[id]=result.bars;revisions.push(...result.audit);
 }
 s.bars=staged;
 for(const revision of revisions)s.observations.push({at:iso(now()),status:'CANDLE_REVISION_ACCEPTED',...revision});
 const maps=ids.slice(1,3).map(id=>new Map(s.bars[id].map(a=>[a[0],a]))),X=s.bars.xauusd.filter(a=>maps.every(m=>m.has(a[0]))).map(a=>[a,...maps.map(m=>m.get(a[0]))]);
 const askBar=s.bars.xauusdAsk.at(-1);
 if(X.length<385||X.at(-1)[0][0]!==boundary-DT||askBar?.[0]!==boundary-DT){obs('DATA_GAP',{boundary:iso(boundary),matched:X.length,lastMatched:X.length?iso(X.at(-1)[0][0]):null,lastAsk:askBar?iso(askBar[0]):null});process.exit(2);}
 if(s.lastBoundary&&boundary-s.lastBoundary>DT)s.observations.push({at:iso(now()),status:'MISSED_BOUNDARIES',count:(boundary-s.lastBoundary)/DT-1});
 // A missing earlier finalized close is never replayed to move a stop retroactively.
 trail(s,boundary,askBar[4]);
 const q=signal(X,boundary),decided=now(),fresh=await quote();
 if(validQuote(fresh,now()))mark(s,fresh);
 const entries=q?enter(s,q,fresh,now()):[];
 s.lastBoundary=boundary;
 if(!validQuote(fresh,now())||fresh[0]<boundary||now()-boundary>180000){obs('MISSED_ENTRY_WINDOW',{boundary:iso(boundary),features:q,decided:iso(decided),eligible:names.filter(n=>eligible(n,q)),matched:X.length});process.exit(0)}
 obs('MONITORING',{boundary:iso(boundary),matched:X.length,features:q,decided:iso(decided),quoteAt:iso(fresh[0]),bid:fresh[2],ask:fresh[1],eligible:names.filter(n=>eligible(n,q)),entries});
}catch(e){obs('ERROR',{message:String(e)});process.exitCode=2;}
