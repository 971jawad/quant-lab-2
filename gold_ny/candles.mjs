// Closing a minute requires a timestamp on the other side. Never use its price.
export const minute = 60_000;
export function fromTicks(ticks, end) {
  const start = end - minute;
  if (!Number.isSafeInteger(end) || end % minute) throw Error('Invalid cutoff');
  let previous = -Infinity, seenBefore = false, seenAfter = false;
  const bid = [], ask = [];
  for (const [ms, a, b] of ticks) {
    if (!Number.isSafeInteger(ms) || ms < previous) throw Error('Invalid tick chronology');
    if (ms >= end) {
      seenAfter = true;
      break;
    }
    if (ms < start) {
      seenBefore = true;
    } else {
      if (!(Number.isFinite(a) && a >= b && b > 0)) throw Error('Invalid tick');
      if (ms - previous > 15000) throw Error('Tick gap');
      bid.push(b);
      ask.push(a);
    }
    previous = ms;
  }
  if (!seenBefore || !seenAfter || !bid.length || end - previous > 15000)
    throw Error('Incomplete minute');
  // Match the historical adapter: average side-specific OHLC, including extrema.
  const ohlc = x => [x[0], Math.max(...x), Math.min(...x), x.at(-1)];
  const A = ohlc(ask), B = ohlc(bid);
  return {row:[start, ...A.map((v,i)=>(v+B[i])/2)],count:bid.length};
}

export async function complete(rows,end,now,readTicks) {
  // Only bridge publication lag at the live edge. Historical gaps stay missing.
  if (rows.at(-1)?.[0] !== end-2*minute || now<end || now-end>minute)
    return {rows,count:0};
  const {row,count}=fromTicks(await readTicks(),end);
  return {rows:[...rows,row],count};
}
