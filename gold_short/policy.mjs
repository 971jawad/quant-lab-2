// Gold short selective regime: frozen prospective policy v1. Paper only.
export const DT=900000, DAY=86400000, CUTOFF=Date.parse('2026-12-24T18:15:00Z'), QTY=3, FEE=.0004;
export const names=['SHORT-D','SHORT-EARLY-OR','SHORT-STRENGTH-15'];
const mean=a=>a.reduce((s,v)=>s+v,0)/a.length;
export function signal(X,boundary){
 const i=X.length,H=new Date(boundary).getUTCHours()+new Date(boundary).getUTCMinutes()/60;
 if(i<385||X.at(-1)[0][0]+DT!==boundary||H<12||H>16)return null;
 const r=X.map((a,j)=>j&&a[0][0]-X[j-1][0][0]===DT?a.map((v,k)=>Math.log(v[4]/X[j-1][k][4])):null);
 const train=r.slice(i-385,i-1).filter(Boolean);
 if(train.length<250||!r[i-1])return null;
 const m=[0,0,0];for(const a of train)for(let k=0;k<3;k++)m[k]+=a[k]/train.length;
 let gg=0,ss=0,ff=0,sf=0,gs=0,gf=0;
 for(const a of train){const [x,y,z]=a.map((v,j)=>v-m[j]);gg+=x*x;ss+=y*y;ff+=z*z;sf+=y*z;gs+=x*y;gf+=x*z;}
 const sigma=Math.sqrt(gg/train.length),det=1.21*ss*ff-sf*sf;
 if(!(sigma>0&&det>0))return null;
 const bs=(1.1*ff*gs-sf*gf)/det,bf=(1.1*ss*gf-sf*gs)/det,recent=r.slice(i-33,i-1).filter(Boolean);
 if(!recent.length)return null;
 const active=Math.sqrt(mean(recent.map(a=>a[0]**2)))/sigma,trend=recent.reduce((s,a)=>s+a[0],0)/(sigma*Math.sqrt(recent.length));
 const a=r[i-1],fair=bs*a[1]+bf*a[2],residual=fair-a[0],threshold=Math.max(.001,1.5*sigma),z=-residual/threshold;
 const ar=[];for(let k=i-14;k<i;k++){const b=X[k][0],p=X[k-1][0][4];ar.push(Math.max(b[2]-b[3],Math.abs(b[2]-p),Math.abs(b[3]-p)));}
 const atr=mean(ar);
 if(![active,trend,z,atr].every(Number.isFinite)||atr<=0)return null;
 return {boundary,H,active,trend,z,atr,residual,threshold,admit:residual<=-threshold};
}
export function eligible(n,q){return !!q?.admit&&(n===names[0]||n===names[1]&&(q.trend<=0||(q.active>=1&&q.H<14))||n===names[2]&&(q.trend<=0||q.z>=1.5));}
export const validQuote=(q,now)=>Array.isArray(q)&&q.length>=3&&q.slice(0,3).every(Number.isFinite)&&q[1]>=q[2]&&q[2]>0&&q[0]<=now&&now-q[0]<=90000;
export function initial(hash,started){return {version:'gold-short-prospective-v1',codeHash:hash,started,lastBoundary:0,lastQuote:0,status:'INITIALIZING',source:'Dukascopy synchronized finalized bid M15, finalized gold ask M15 for trailing close, observed bid/ask ticks only for fills; three troy ounces; 4bp/side plus observed spread; stress 8bp/side; no broker orders',accounts:Object.fromEntries(names.map(n=>[n,{equity:10000,stressEquity:10000,peak:10000,maxDD:0,position:null,cool:0,trades:[],marks:[]} ])),bars:{},observations:[]};}
export function mark(s,q){
 const [t,ask,bid]=q;
 if(t<=s.lastQuote)return false;
 for(const [n,a] of Object.entries(s.accounts)){
 const p=a.position;
 if(p&&t>=p.entered){let why=t>=p.due?'TIME':ask>=p.stop?'STOP':null;
 if(why){const gross=QTY*(p.entry-ask),net=gross-QTY*FEE*(p.entry+ask),stress=gross-QTY*2*FEE*(p.entry+ask);
 a.equity+=net;a.stressEquity+=stress;a.trades.push({...p,exit:t,exitPrice:ask,why,net,stress,R:net/p.risk,stressR:stress/p.stressRisk,delayMs:why==='TIME'?t-p.due:0});a.position=null;
 a.cool=Math.floor(t/DT)*DT+2*DT;
 }}
 const v=a.position?a.equity+QTY*(a.position.entry-ask-FEE*(a.position.entry+ask)):a.equity;
 a.peak=Math.max(a.peak,v);a.maxDD=Math.max(a.maxDD,1-v/a.peak);a.marks.push({t,equity:v});
 }
 s.lastQuote=t;return true;
}
export function trail(s,boundary,askClose){
 if(!Number.isFinite(askClose)||askClose<=0)return false;
 for(const a of Object.values(s.accounts)){const p=a.position;
 if(!p||boundary<=p.signalBoundary||boundary<=p.lastTrailBoundary||boundary>=p.due)continue;
 p.best=Math.min(p.best,askClose);
 if(p.entry-p.best>=p.dist)p.stop=Math.min(p.stop,p.best+p.dist);
 p.lastTrailBoundary=boundary;}
 return true;
}
export function enter(s,q,tick,now){
 if(q?.boundary<=s.lastBoundary||q?.boundary<=CUTOFF)return [];
 if(!validQuote(tick,now)||tick[0]<q?.boundary||now-q?.boundary>180000)return [];
 if(!q||q.H<12||q.H>16)return [];
 let entered=[];
 for(const n of names){const a=s.accounts[n];if(a.position||q.boundary<a.cool||!eligible(n,q))continue;
 const entry=tick[2],dist=3*q.atr,stop=entry+dist;
 a.position={entry,entered:tick[0],signalBoundary:q.boundary,due:q.boundary+16*DT,stop,dist,best:entry,lastTrailBoundary:q.boundary,risk:QTY*(dist+FEE*(entry+stop)),stressRisk:QTY*(dist+2*FEE*(entry+stop)),features:q};
 entered.push(n);}
 return entered;
}
