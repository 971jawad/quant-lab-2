import test from 'node:test';
import assert from 'node:assert/strict';
import {reconcileBars,finalizedRows} from './reconcile.mjs';
const t=Date.parse('2026-12-15T14:00:00Z'),DT=900000,old=[t,100,102,99,101,1],fresh=[t,100,103,99,101,2],next=[t+DT,101,104,100,102,2];
const params={id:'xauusd',old:[old],started:t+DT*3};
test('confirmed revision retained with full prior evidence and next candle',async()=>{
 const result=await reconcileBars({...params,incoming:new Map([[t,fresh],[t+DT,next]]),confirm:async()=>new Map([[t,fresh]])});
 assert.deepEqual(result.bars,[fresh,next]);assert.deepEqual(result.audit[0].previous,old);assert.deepEqual(result.audit[0].revised,fresh);
 assert.deepEqual(params.old,[old]);
});
test('unconfirmed revisions fail closed without mutating original bars',async()=>{
 await assert.rejects(reconcileBars({...params,incoming:new Map([[t,fresh]]),confirm:async()=>new Map([[t,old]])}),/Unconfirmed/);
 assert.deepEqual(params.old,[old]);
});
test('unchanged finalized row needs no confirmation',async()=>{
 const result=await reconcileBars({...params,incoming:new Map([[t,old],[t+DT,next]]),confirm:async()=>{throw Error('unexpected confirmation')}});
 assert.equal(result.audit.length,0);assert.deepEqual(result.bars,[old,next]);
});
test('exclude incomplete candles and require source consistency',()=>{
 const check=a=>Array.isArray(a)&&a.length>=5;
 assert.deepEqual([...finalizedRows([], [old,next],t+DT,t+DT,check).values()],[old]);
 assert.throws(()=>finalizedRows([], [old,fresh],t+DT,t+DT,check),/Conflicting/);
});
