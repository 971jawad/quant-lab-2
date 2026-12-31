"""Local deterministic tests. Nothing in this file opens or writes the paper ledger."""
import unittest
from datetime import date,datetime,timezone
from window import plan
from unittest.mock import patch
from account import MIN,initial,valid,enter,mark,close,digest,ROOT,json
from seed import clock
from model import read,tier
import observer

class Rules(unittest.TestCase):
    def setUp(self):
        self.d=date(2026,12,30)
        self.due=clock(self.d)+MIN
        self.s=initial(self.due-2*MIN)
        self.q=dict(ms=self.due+10,bid=3599.,ask=3600.)
        self.dec=dict(side=1,V12=1.,V13=1.5)

    def start(self):
        enter(self.s,self.d,self.due+20,self.due-100,self.q,self.dec,{})

    def test_model(self):
        self.assertEqual(len(read()['direction']),255)
        self.assertEqual([tier(i) for i in [-1,4,8,16]],[.5,1.,1.5,2.])
        self.assertEqual(len(self.s['volatility']),60)
        self.assertEqual(self.s['fingerprint'],digest())
        if observer.STATE.exists():
            self.assertEqual(json.loads(observer.STATE.read_text())['fingerprint'],digest())

    def test_dst_and_market_inputs(self):
        self.assertEqual((clock(date(2027,3,15))-clock(date(2027,3,12)))//3600000,71)
        self.assertTrue(valid(self.q,self.due+20,self.due))
        for q in [dict(self.q,bid=3601),dict(self.q,ms=self.due-1),dict(self.q,ms=self.due+50),
                  dict(self.q,ask=float('inf')),dict(self.q,bid=0)]:
            self.assertFalse(valid(q,self.due+20,self.due))
        self.assertFalse(valid(self.q,self.due+16000,self.due))

    def test_missed_and_backdated(self):
        for lag in [MIN+1,MIN*3]:
            with self.assertRaises(ValueError):
                enter(self.s,self.d,self.due+lag,self.due-10,dict(self.q,ms=self.due+lag),self.dec,{})
        self.s['registeredMs']=clock(self.d)
        with self.assertRaises(ValueError):self.start()
        self.assertIsNone(self.s['position'])

    def test_pair(self):
        self.start()
        with self.assertRaises(ValueError):self.start()
        with self.assertRaises(ValueError):close(self.s,self.due+100,self.q)
        end=self.due+240*MIN
        self.s['position'].update(exitDue=end,reason='TIME_LIMIT')
        with self.assertRaises(ValueError):close(self.s,end,self.q)
        self.assertIsNotNone(self.s['position'])
        close(self.s,end+70010,dict(ms=end+70000,bid=3630.,ask=3631.))
        for name,capital in [('V12',10000.),('V13',15000.)]:
            b=self.s['books'][name]
            trade=b['trades'][0]
            self.assertAlmostEqual(b['balance'],10000+(30-.723)*capital/3600)
            self.assertEqual(trade['exitDelayMs'],70000)
            self.assertLess(trade['stressPnl'],trade['pnl'])
        with self.assertRaises(ValueError):self.start()

    def test_short_risk_and_exit(self):
        self.dec.update(side=-1,V13=2.)
        self.s['books']['V13']['balance']=9500.
        self.start()
        p=self.s['position']
        self.assertEqual(p['fills']['V13']['notional'],19000.)
        self.assertEqual(p['entryPrice'],3599.)
        with self.assertRaises(ValueError):mark(self.s,self.due+20000,self.q)
        end=self.due+90*MIN
        p.update(exitDue=end,reason='WINNER_RECHECK')
        close(self.s,end,dict(ms=end,bid=3549.,ask=3550.))
        self.assertAlmostEqual(self.s['books']['V13']['balance'],9500+19000*(49-.7149)/3599)

    def test_gap_exit(self):
        self.start()
        end=self.due+90*MIN
        with patch.object(observer,'now',return_value=end+1):
            observer.checkpoint(self.s,read())
        self.assertEqual(self.s['position']['exitDue'],end)
        self.assertEqual(self.s['position']['reason'],'DATA_GAP')

    def test_past_only_threshold(self):
        level=observer.boundary(self.s,self.d)
        self.s['volatility'][str(self.d)]=9999.
        self.assertEqual(level,observer.boundary(self.s,self.d))

    def test_recovery_is_idempotent(self):
        self.s['lastSession']=str(self.d)
        with patch.object(observer,'fetch',side_effect=AssertionError('duplicate')):
            observer.observe(self.s,self.d,False)
        self.assertFalse(self.s['observations'])


    def test_launch_window(self):
        def run(iso):
            return plan(self.s,datetime.fromisoformat(iso).replace(tzinfo=timezone.utc))
        # The December 30 M15 handoff at 11:15 UTC would have staged for one hour.
        self.assertEqual(run('2026-12-30T11:15:00'),(True,3600))
        self.assertEqual(run('2026-07-01T11:15:00'),(True,0))
        self.assertEqual(run('2026-12-30T13:40:00'),(True,0))
        self.assertEqual(run('2026-12-30T19:25:00'),(True,0))
        self.assertEqual(run('2026-12-30T09:10:00'),(True,185*60))
        self.assertFalse(run('2026-12-30T09:09:59')[0])
        self.assertFalse(run('2027-01-02T12:00:00')[0])
        self.s['lastSession']=str(self.d)
        self.assertFalse(run('2026-12-30T13:40:00')[0])
        self.s['position']={'day':str(self.d)}
        self.assertEqual(run('2027-01-02T12:00:00'),(True,0))

    def test_missed_session_is_visible_and_fails(self):
        rows=[[i*MIN,1.,1.,1.,1.] for i in range(120)]
        with (patch.object(observer,'now',return_value=self.due+3600000),
              patch.object(observer,'save') as commit,
              patch.object(observer,'fetch',return_value={'asof':{}}),
              patch.object(observer,'bars',return_value=(rows,rows,{})),
              patch.object(observer,'quote',return_value=self.q),
              patch.object(observer,'enter') as enter_order):
            with self.assertRaisesRegex(RuntimeError,'missed'):
                observer.observe(self.s,self.d,False)
            self.assertEqual(self.s['status'],'MISSED_ENTRY')
            self.assertEqual(self.s['lastSession'],str(self.d))
            self.assertIsNone(self.s['position'])
            commit.assert_called_once()
            enter_order.assert_not_called()

    def test_preflight_does_not_set_the_day_or_feed_the_model(self):
        # Even an unusually volatile preflight cannot trigger a quiet 08:45 entry.
        time_now=[self.due-15*MIN]
        def wait(t):time_now[0]=max(time_now[0],t)
        def log_commit(s):
            if s['status'] in ('ARMED','INPUTS_READY'):
                self.assertFalse(s.get('lastSession'))
                self.assertNotIn(str(self.d),s['volatility'])
        checks=[]
        def candles(t,*args):
            checks.append(t)
            change=0. if t==self.due-MIN else .1
            a=[[t-(120-i)*MIN,1.,1.+change,1.,1.+change*(i%2)] for i in range(120)]
            return a,a,dict(gold=2,silver=2)
        with (patch.object(observer,'now',side_effect=lambda:time_now[0]),
              patch.object(observer,'wait',side_effect=wait),
              patch.object(observer,'save',side_effect=log_commit),
              patch.object(observer,'fetch',return_value={'asof':{},'values':{}}),
              patch.object(observer,'bars',side_effect=candles),
              patch.object(observer,'quote',return_value=self.q),
              patch.object(observer,'enter') as enter_order):
            observer.observe(self.s,self.d,False)
            self.assertEqual(len(checks),2)
            self.assertEqual(checks[-1],self.due-MIN)
            self.assertEqual([a['event'] for a in self.s['observations']],
                             ['ARMED','INPUTS_READY','DECISION','NO_SIGNAL'])
            self.assertEqual(self.s['volatility'][str(self.d)],0.)
            enter_order.assert_not_called()

if __name__=='__main__':unittest.main()
