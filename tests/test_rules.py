# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import copy, datetime as dt, pathlib, sys, unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import server as s

class RulesTests(unittest.TestCase):
    def setUp(self):
        self.settings=copy.deepcopy(s.DEFAULTS)
        self.settings.update(symbols=['AAA','BBB'],max_position_pct=10,max_exposure_pct=15)
        self.ledger={'initial_cash':10000,'cash':10000,'positions':{},'trades':[],'applied_runs':[]}
        self.quotes={k:{'price':100,'asof':s.now(),'stale':False} for k in ['AAA','BBB']}
        self.run={'id':'test','status':'complete','settings':self.settings,'finished_at':s.now(),'quotes':self.quotes,'decisions':[{'symbol':k,'action':'BUY','target_pct':10} for k in self.quotes]}
    def test_limits_include_fees_and_slippage(self):
        ledger,trades,_=s.simulate(self.run,self.ledger)
        invested=sum(p['shares']*100 for p in ledger['positions'].values());equity=ledger['cash']+invested
        self.assertLessEqual(invested,equity*.15)
        self.assertGreaterEqual(ledger['cash'],0)
        for p in ledger['positions'].values():self.assertLessEqual(p['shares']*100,equity*.1)
        self.assertEqual(len(trades),2);self.assertLess(equity,10000)
    def test_duplicate_run_rejected(self):
        ledger,_,_=s.simulate(self.run,self.ledger)
        with self.assertRaises(ValueError):s.simulate(self.run,ledger)
    def test_stale_quote_rejected(self):
        self.quotes['AAA']['asof']=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(days=6)).isoformat()
        with self.assertRaises(ValueError):s.simulate(self.run,self.ledger)
    def test_old_research_rejected(self):
        self.run['finished_at']=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=2)).isoformat()
        with self.assertRaises(ValueError):s.simulate(self.run,self.ledger)
    def test_failed_research_cannot_trade(self):
        self.run['status']='error'
        with self.assertRaises(ValueError):s.simulate(self.run,self.ledger)
    def test_no_shorting(self):
        self.run['decisions']=[{'symbol':'AAA','action':'SELL','target_pct':0}]
        ledger,trades,_=s.simulate(self.run,self.ledger)
        self.assertEqual(trades,[]);self.assertEqual(ledger['cash'],10000)
    def test_sell_realized_pnl_and_cost_basis(self):
        self.ledger.update(cash=9000,positions={'AAA':{'shares':10,'cost_basis':90}})
        self.run['decisions']=[{'symbol':'AAA','action':'SELL','target_pct':0}]
        ledger,trades,_=s.simulate(self.run,self.ledger)
        self.assertNotIn('AAA',ledger['positions']);self.assertAlmostEqual(trades[0]['realized_pnl'],98);self.assertAlmostEqual(ledger['cash'],9998)
    def test_insufficient_cash(self):
        self.ledger['cash']=.5
        ledger,trades,_=s.simulate(self.run,self.ledger)
        self.assertEqual(trades,[]);self.assertEqual(ledger['cash'],.5)
    def test_nonfinite_parameters_rejected(self):
        for bad in [float('nan'),float('inf'),-1,500]:
            raw=copy.deepcopy(self.settings);raw['max_position_pct']=bad
            with self.assertRaises(ValueError):s.validate_settings(raw)
    def test_conflict_is_hold(self):
        a={'proposals':[{'symbol':k,'action':'BUY','target_pct':20} for k in self.quotes]}
        b={'proposals':[{'symbol':k,'action':'SELL','target_pct':0} for k in self.quotes]}
        out=s.decide(a,b,self.quotes,self.settings,self.ledger)
        self.assertTrue(all(x['action']=='HOLD' for x in out))
    def test_buy_target_is_conservative(self):
        a={'proposals':[{'symbol':k,'action':'BUY','target_pct':20} for k in self.quotes]}
        b={'proposals':[{'symbol':k,'action':'BUY','target_pct':7} for k in self.quotes]}
        out=s.decide(a,b,self.quotes,self.settings,self.ledger)
        self.assertTrue(all(x['target_pct']==7 for x in out))
    def test_missing_held_quote_rejected(self):
        self.ledger['positions']['CCC']={'shares':1,'cost_basis':10}
        with self.assertRaises(ValueError):s.simulate(self.run,self.ledger)

if __name__=='__main__':unittest.main()
