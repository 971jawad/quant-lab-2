import {strict as assert} from 'node:assert';
import {test} from 'node:test';
import {complete,fromTicks} from './candles.mjs';
const end = 180000;
const ticks = [[119999,11,10],[120000,12,10],[132000,13,9],[145000,11,10],[159000,11,8],[172000,9,8],[179999,12,11],[180000,1e6,1]];
test('OHLC uses side-specific extrema and excludes both bounds outside the minute',()=>{
  const out=fromTicks(ticks,end);
  assert.deepEqual(out,{row:[120000,11,12,8.5,11.5],count:6});
  assert.deepEqual(fromTicks([[119999,0,0],...ticks.slice(1,-1),[180123,-1,-1]],end),out);
});
test('a gap, crossed tick, invalid price or bad ordering cannot become a candle',()=>{
  for (const rows of [ticks.slice(1),ticks.slice(0,-1),ticks.filter(t=>t[0]!==145000),
       [...ticks.slice(0,3),[133000,5,6],...ticks.slice(3)],
       [...ticks.slice(0,3),[133000,NaN,7],...ticks.slice(3)],
       [...ticks.slice(0,3),[129000,9,8],...ticks.slice(3)]])
    assert.throws(()=>fromTicks(rows,end));
});
test('only one missing final minute can be supplied by ticks',async()=>{
  const rows=[[60000,11,11,11,11]];
  const expected=await complete(rows,end,end+1000,async()=>ticks);
  assert.equal(expected.rows.length,2);
  assert.equal(expected.count,6);
  assert.equal(rows.length,1);
  const forbidden=()=>assert.fail('unexpected tick lookup');
  for(const [r,now] of [[rows,end-1],[rows,end+61000],[expected.rows,end+1000],[[[0,11,11,11,11]],end+1000]]){
    assert.deepEqual(await complete(r,end,now,forbidden),{rows:r,count:0});
  }
});
