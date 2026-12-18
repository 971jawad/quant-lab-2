from shadow import update
def test_shadow():
    stamp=1800000000000
    from datetime import datetime,timezone
    stamp=int(datetime(2027,1,5,12,tzinfo=timezone.utc).timestamp()*1000)
    b=[[stamp-(1801-i)*900000,99,100,98,99] for i in range(1801)]
    b[-1][2]=b[-1][4]=101
    a=dict(balance=10000,events=[],checks=0,bad_quotes=0,eligible=0,late=0)
    def tick(j,bid,delay=0):
        now=stamp/1000+j
        iso=datetime.fromtimestamp(now,timezone.utc).isoformat()
        s=dict(bars=dict(xauusd=b),observations=[dict(at=iso,quoteAt=iso,bid=bid,ask=bid+.1)])
        update(s,a,dict(bias=1,coef=[0]*7,threshold=0),now+delay)
    tick(1,101,300)
    assert a['bad_quotes']==1
    tick(2,101)
    tick(2,101)
    assert len(a['events'])==1
    tick(3,112)
    assert a['position']['stop']>101.1
    tick(4,103)
    assert a['balance']>10000 and not a['position']
    tick(5,105)
    assert len(a['events'])==2
if __name__=='__main__':test_shadow()
