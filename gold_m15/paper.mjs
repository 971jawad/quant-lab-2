import fs from 'node:fs';
import crypto from 'node:crypto';
import {finalizedRows,reconcileBars} from './reconcile.mjs';
import {getHistoricalRates,getRealTimeRates} from 'dukascopy-node';
const root='docs/gold-m15',file=root+'/state.json',DT=900000,DAY=86400000;
const now=()=>Date.now(),iso=t=>new Date(t).toISOString(),day=t=>iso(t).slice(0,10),hr=t=>new Date(t).getUTCHours()+new Date(t).getUTCMinutes()/60;
const ids=['xauusd','xagusd','eurusd'], names=['DIV6-PM','DIV8-CONFIRM','DIV9-ADAPTIVE'];
const source=fs.readFileSync(new URL(import.meta.url),'utf8'), reference=fs.readFileSync(new URL('./frozen-paper-v1.mjs',import.meta.url),'utf8');
const sha=s=>crypto.createHash('sha256').update(s).digest('hex'),hash='c62bb6ef1860e714fe63fd9a05c408e583f34d2cd560194e01cb2d0f3574e2ed',implementationHash=sha(source);
if(sha(reference)!==hash)throw Error('Frozen reference hash mismatch');
const block=(s,a,b)=>{let i=s.indexOf('\n'+a)+1,j=b?s.indexOf('\n'+b,i)+1:s.length;if(i<=0||j<=i)throw Error('Frozen block missing');return s.slice(i,j);};
for(const [a,b] of [['const base=','function initial()'],['function validate(a)','try{\n let started='],['try{\n let started=',' // Initial warmup'],[' const maps=ids.slice(1)',null]])if(block(source,a,b)!==block(reference,a,b))throw Error('Frozen strategy or execution block changed');
const base=[[0,1,4,1.5,1],[0,1,16,1.5,0],[0,1,32,2,0],[1,1,4,1.5,1],[1,1,16,1.5,0],[1,4,16,1.5,0],[2,1,32,1.5,0],[2,4,16,1.5,1]];
const sleeves=[1,-1].flatMap(dir=>base.map(([fam,l,h,z,v])=>({dir,fam,l,h,z,v})));
const mean=a=>a.reduce((s,v)=>s+v,0)/a.length;
const rule=(name,q)=>q.hr>=12&&q.fam===0||name==='DIV8-CONFIRM'&&q.hr<12&&q.h===4&&q.fam===1||name==='DIV9-ADAPTIVE'&&(q.hr<12&&q.h===4&&q.dir===1||q.k===6&&q.trend>=0);
function signals(X){
 const days=[...new Set(X.map(a=>day(a[0][0])))],di=new Map(days.map((d,i)=>[d,i]));
 const r=X.map((a,i)=>i&&a[0][0]-X[i-1][0][0]===DT?a.map((v,j)=>Math.log(v[4]/X[i-1][j][4])):null);
 const virt=Array.from({length:16},()=>[]), pending=Array(16).fill(null),cool=Array(16).fill(-Infinity);
 let result=[], lastBoundary=X.at(-1)[0][0]+DT;
 for(let i=385;i<=X.length;i++){
  let t=i<X.length?X[i][0][0]:lastBoundary, H=hr(t),d=di.get(day(t))??days.length;
  for(let k=0;k<16;k++){let q=pending[k];if(q&&i<X.length&&t>=q.due){virt[k].push({d:q.d,r:q.dir*(X[i][0][1]/q.en-1)-.0008});pending[k]=null;cool[k]=t+DT;}}
  if(H<6||H>=20||t-X[i-1][0][0]!==DT)continue;
  let train=r.slice(i-385,i-1).filter(Boolean);if(train.length<250)continue;
  let m=[0,0,0];for(let a of train)for(let j=0;j<3;j++)m[j]+=a[j]/train.length;
  let gg=0,ss=0,ff=0,sf=0,gs=0,gf=0;for(let a of train){let [x,y,z]=a.map((v,j)=>v-m[j]);gg+=x*x;ss+=y*y;ff+=z*z;sf+=y*z;gs+=x*y;gf+=x*z;}
  let sigma=Math.sqrt(gg/train.length),det=1.21*ss*ff-sf*sf;if(!(sigma>0&&det>0))continue;
  let bs=(1.1*ff*gs-sf*gf)/det,bf=(1.1*ss*gf-sf*gs)/det,recent=r.slice(i-33,i-1).filter(Boolean);
  let active=Math.sqrt(mean(recent.map(a=>a[0]**2)))/sigma,trend=recent.reduce((s,a)=>s+a[0],0)/(sigma*Math.sqrt(recent.length));
  for(let k=0;k<16;k++){let s=sleeves[k];if(pending[k]||t<cool[k]||H+s.h/4>20||s.v&&active<1)continue;
   let rs=r.slice(i-s.l,i);if(rs.some(a=>!a))continue;let a=[0,0,0];for(let v of rs)for(let j=0;j<3;j++)a[j]+=v[j];
   let fair=bs*a[1]+bf*a[2],sig=s.fam===2?fair:fair-a[0];if(s.fam===1&&a[1]*a[2]<=0)continue;
   if(s.dir*sig<Math.max(.001,s.z*sigma*Math.sqrt(s.l)))continue;
   let hist=virt[k].filter(q=>q.d<d&&q.d>=d-30).slice(-20),q={...s,k,t,hr:H,trend,score:hist.length?mean(hist.map(q=>q.r)):0};
   if(i===X.length)result.push(q);else pending[k]={d,dir:s.dir,en:X[i][0][1],due:t+s.h*DT};
  }
 }
 return result;
}
function initial(){return {version:'gold-m15-prospective-v1',codeHash:hash,started:iso(now()),source:'Dukascopy bid M15 + observed gold bid/ask ticks; different vendor from research; 4bp per side modeled in addition to spread',accounts:Object.fromEntries(names.map(n=>[n,{equity:10000,peak:10000,maxDD:0,position:null,cool:0,trades:[],marks:[]} ])),bars:{},observations:[],lastBoundary:0,status:'initializing'};}
fs.mkdirSync(root,{recursive:true});
let state=fs.existsSync(file)?JSON.parse(fs.readFileSync(file)):initial();
if(state.codeHash!==hash)throw Error('Frozen engine hash changed; new experiment required');
function save(){state.implementationHash=implementationHash;fs.writeFileSync(file+'.tmp',JSON.stringify(state,null,2)+'\n');fs.renameSync(file+'.tmp',file);}
function obs(status,details={}){state.status=status;state.updated=iso(now());state.observations.push({at:state.updated,status,...details});save();}
function validate(a){return Array.isArray(a)&&a.length>=5&&a.slice(0,5).every(Number.isFinite)&&a[0]%DT===0&&a.slice(1,5).every(x=>x>0)&&a[2]>=Math.max(a[1],a[3],a[4])&&a[3]<=Math.min(a[1],a[2],a[4]);}
try{
 let started=now(),boundary=Math.floor(started/DT)*DT;
 const tickPromise=getRealTimeRates({instrument:'xauusd',timeframe:'tick',format:'array',last:10});
 const tick=(await tickPromise).filter(a=>a.length>=3&&a.slice(0,3).every(Number.isFinite)&&a[1]>=a[2]&&a[2]>0&&a[0]<=now()).sort((a,b)=>a[0]-b[0]).at(-1);
 if(!tick||now()-tick[0]>90000){obs('STALE_QUOTE',{lastTick:tick?iso(tick[0]):null});process.exit(2);}
 const [qt,ask,bid]=tick;
 for(let n of names){let a=state.accounts[n],p=a.position;if(p&&qt>=p.due){let px=p.dir===1?bid:ask,gross=p.dir*(px/p.entry-1),net=gross-.0008;a.equity=p.equity*(1+net);a.trades.push({...p,exit:qt,exitPrice:px,net,pnl:a.equity-p.equity,delayMs:qt-p.due});a.position=null;a.cool=Math.ceil(qt/DT)*DT+DT;}
 let mark=a.position?a.position.equity*(1+a.position.dir*((a.position.dir===1?bid:ask)/a.position.entry-1)-.0008):a.equity;
 a.peak=Math.max(a.peak,mark);a.maxDD=Math.max(a.maxDD,1-mark/a.peak);if(a.marks.at(-1)?.t!==qt)a.marks.push({t:qt,equity:mark});}
 save();
 if(boundary<=state.lastBoundary){obs('MONITORING',{quoteAt:iso(qt),bid,ask});process.exit(0);}
 // Initial warmup is for model history only, never paper fills.
 const staged={},revisions=[];
 for(let id of ids){
  let old=state.bars[id]??[],from=old.length?Math.max(old.at(-1)[0]-DAY,started-4*DAY):started-50*DAY;
  const load=async()=>{
   const midnight=Math.floor(started/DAY)*DAY;
   const hist=from<midnight?await getHistoricalRates({instrument:id,timeframe:'m15',format:'array',priceType:'bid',dates:{from:new Date(from),to:new Date(midnight)},retryCount:2,useCache:false}):[];
   const rt=await getRealTimeRates({instrument:id,timeframe:'m15',format:'array',priceType:'bid',dates:{from:new Date(midnight)}});
   return finalizedRows(hist,rt,boundary,started,validate);
  };
  const result=await reconcileBars({id,old,incoming:await load(),confirm:load,started});
  staged[id]=result.bars;revisions.push(...result.audit);
 }
 state.bars=staged;
 for(const revision of revisions)state.observations.push({at:iso(now()),status:'CANDLE_REVISION_ACCEPTED',...revision});
 const maps=ids.slice(1).map(id=>new Map(state.bars[id].map(a=>[a[0],a]))),X=state.bars.xauusd.filter(a=>maps.every(m=>m.has(a[0]))).map(a=>[a,...maps.map(m=>m.get(a[0]))]);
 if(X.length<385||X.at(-1)[0][0]!==boundary-DT){obs('DATA_GAP',{matched:X.length,lastMatched:X.length?iso(X.at(-1)[0][0]):null});process.exit(2);}
 // Reject any missed boundary; no backdated trades. Historical virtual trades only rank sleeves.
 if(state.lastBoundary&&boundary-state.lastBoundary>DT)state.observations.push({at:iso(now()),status:'MISSED_BOUNDARIES',count:(boundary-state.lastBoundary)/DT-1});
 let candidates=signals(X);
 // Fetch a new observed quote after signal formation, not the historical bar open.
 let fresh=(await getRealTimeRates({instrument:'xauusd',timeframe:'tick',format:'array',last:10})).filter(a=>a.length>=3&&a.slice(0,3).every(Number.isFinite)&&a[1]>=a[2]&&a[2]>0&&a[0]<=now()).sort((a,b)=>a[0]-b[0]).at(-1);
 state.lastBoundary=boundary;
 if(!fresh||fresh[0]<boundary||now()-fresh[0]>90000||now()-boundary>180000){obs('MISSED_ENTRY_WINDOW',{boundary:iso(boundary),matched:X.length,candidates:candidates.length});process.exit(0);}
 let [t,A,B]=fresh;
 for(let n of names){let a=state.accounts[n];if(a.position||boundary<a.cool)continue;
  let q=candidates.filter(q=>rule(n,q)).sort((a,b)=>b.score-a.score||a.k-b.k)[0];if(!q)continue;
  a.position={dir:q.dir,sleeve:q.k,signalBoundary:boundary,entered:t,entry:q.dir===1?A:B,equity:a.equity,due:boundary+q.h*DT,entryDelayMs:t-boundary};
 }
 obs('MONITORING',{boundary:iso(boundary),quoteAt:iso(t),bid:B,ask:A,matched:X.length,candidates:candidates.length});
}catch(e){obs('ERROR',{message:String(e)});process.exitCode=2;}
