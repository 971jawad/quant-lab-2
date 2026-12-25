import test from 'node:test';
import assert from 'node:assert/strict';
import {DT,CUTOFF,names,signal,eligible,initial,enter,mark,trail,validQuote} from './policy.mjs';
const t=Date.parse('2026-12-28T13:00:00Z');
const q=(over={})=>({boundary:t,H:13,admit:true,trend:1,active:1.1,z:1.1,atr:4,...over});
test('exact selective admissions, no permanent AND gate',()=>{
 assert.deepEqual(names.filter(n=>eligible(n,q())),names.slice(0,2));
 assert.deepEqual(names.filter(n=>eligible(n,q({H:14,z:1.5}))),[names[0],names[2]]);
 assert.deepEqual(names.filter(n=>eligible(n,q({active:.7,trend:0}))),names);
 assert.deepEqual(names.filter(n=>eligible(n,q({admit:false}))),[]);
});
test('only fresh observed quotes enter at bid and one position per book',()=>{
 let s=initial('fixture',new Date(t).toISOString());assert.deepEqual(enter(s,q(),[t-1,4001,4000],t),[]);
 assert.deepEqual(enter(s,q(),[t,4001,4000],t+180001),[]);
 assert.deepEqual(enter(s,q({boundary:CUTOFF,H:13}),[t,4001,4000],t),[]);
 assert.deepEqual(enter(s,q(),[t,4001,4000],t+1000),names.slice(0,2));
 assert.equal(s.accounts[names[0]].position.entry,4000);assert.equal(s.accounts[names[0]].position.stop,4012);
 s.lastBoundary=t;assert.deepEqual(enter(s,q(),[t+1000,4002,4001],t+1000),[]);
});
test('trailing only completed close, never loosens, no same boundary',()=>{
 let s=initial('fixture','fixture');enter(s,q(),[t,4001,4000],t);
 trail(s,t,3980);assert.equal(s.accounts[names[0]].position.stop,4012);
 trail(s,t+DT,3980);assert.equal(s.accounts[names[0]].position.stop,3992);
 trail(s,t+DT,3970);assert.equal(s.accounts[names[0]].position.stop,3992);
 trail(s,t+2*DT,3990);assert.equal(s.accounts[names[0]].position.stop,3992);
});
test('observed ask stop gap and both costs; duplicate quotes are ignored',()=>{
 let s=initial('fixture','fixture');enter(s,q(),[t,4001,4000],t);
 mark(s,[t+1000,4015,4014]);let a=s.accounts[names[0]],z=a.trades[0];
 assert.equal(z.exitPrice,4015);assert.equal(z.why,'STOP');assert.equal(a.position,null);
 assert.ok(Math.abs(z.net-3*(-15-.0004*8015))<1e-9);assert.ok(Math.abs(z.stress-3*(-15-.0008*8015))<1e-9);
 assert.equal(mark(s,[t+1000,4015,4014]),false);assert.equal(a.trades.length,1);
});
test('time exit uses actual fresh ask after due, not historical close',()=>{
 let s=initial('fixture','fixture');enter(s,q(),[t,4001,4000],t);
 mark(s,[t+16*DT+30000,3975,3974]);let z=s.accounts[names[0]].trades[0];assert.equal(z.why,'TIME');assert.equal(z.exitPrice,3975);assert.equal(z.delayMs,30000);
});
test('freshness validation and insufficient/gapped synchronized history',()=>{
 assert.equal(validQuote([t-90001,4001,4000],t),false);assert.equal(validQuote([t+1,4001,4000],t),false);assert.equal(signal([],t),null);
});
