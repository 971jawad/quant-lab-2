"""Local deterministic tests. Nothing in this file opens or writes the paper ledger."""
import unittest
from datetime import date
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

if __name__=='__main__':unittest.main()
