# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import copy, pathlib, sys, tempfile, threading, time, unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import server as s
import paper_engine as p

class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.e=p.state();self.l={'cash':10000,'initial_cash':10000,'positions':{},'trades':[],'applied_runs':[]};self.s=copy.deepcopy(s.DEFAULTS);self.t=1800000000
        self.d={'symbol':'AAA','action':'ENTER','target_pct':10,'entry_low':99,'entry_high':101,'stop_loss':95,'take_profit':112}
        p.install_plan(self.e,[self.d],'test',self.l,self.t)
    def q(self,price=100,stamp=None):return {'price':price,'asof':p.iso(self.t+1 if stamp is None else stamp),'regular_start':self.t-3600,'regular_end':self.t+3600}
    def tick(self,price=100,delta=1):p.tick(self.e,self.l,{'AAA':self.q(price,self.t+delta)},self.s,self.t+delta)
    def test_no_lookahead(self):
        self.tick(delta=0);self.assertEqual(self.l['trades'],[])
        self.tick(delta=1);self.assertEqual(len(self.l['trades']),1)
    def test_stale_closed_and_missing_never_fill(self):
        for quotes in [{'AAA':self.q(stamp=self.t-500)},{'AAA':{**self.q(),'regular_end':self.t}},{}, {'AAA':self.q(stamp=self.t+500)}]:
            p.tick(self.e,self.l,quotes,self.s,self.t+1)
        self.assertEqual(self.l['trades'],[])
    def test_no_cached_fallback(self):
        self.e['quotes']['AAA']=self.q();p.tick(self.e,self.l,{},self.s,self.t+1);self.assertEqual(self.l['trades'],[])
    def test_entry_range_and_slippage(self):
        self.tick(98);self.tick(101,2);self.assertEqual(self.l['trades'],[])
        self.tick(100,3);self.assertEqual(len(self.l['trades']),1)
    def test_fees_caps_risk_and_idempotence(self):
        self.tick();pos=self.l['positions']['AAA'];equity=self.l['cash']+pos['shares']*100
        self.assertLessEqual(pos['shares']*100,equity*.1)
        self.assertLessEqual(pos['shares']*(100.1-95*.999)+2,50)
        self.assertGreaterEqual(self.l['cash'],0);self.assertGreater(pos['cost_basis'],100.1)
        self.tick();self.assertEqual(len(self.l['trades']),1)
    def test_gap_stop_fills_current_price(self):
        self.tick();self.tick(90,2);self.assertNotIn('AAA',self.l['positions']);self.assertAlmostEqual(self.l['trades'][-1]['fill_price'],89.91)
    def test_take_profit_and_realized(self):
        self.tick();self.tick(113,2);self.assertGreater(self.l['trades'][-1]['realized_pnl'],0)
    def test_new_quote_required_for_exit(self):
        self.tick();self.tick(90,1);self.assertIn('AAA',self.l['positions']);self.tick(90,2);self.assertNotIn('AAA',self.l['positions'])
    def test_order_expiry(self):
        p.tick(self.e,self.l,{},self.s,self.t+3601);self.assertEqual(self.e['orders'][0]['status'],'expired')
    def test_replan_preserves_stops(self):
        self.tick();p.install_plan(self.e,[],'new',self.l,self.t+2);self.tick(90,3);self.assertEqual(len(self.l['trades']),2)
    def test_daily_halt_liquidates_and_blocks_entry(self):
        self.tick();self.e['risk']['day_start_equity']=11000;self.tick(100,2)
        self.assertTrue(self.e['risk']['daily_halt']);self.assertFalse(self.l['positions'])
        p.install_plan(self.e,[self.d],'again',self.l,self.t+3);self.tick(100,4);self.assertFalse(self.l['positions'])
    def test_missing_other_holding_keeps_stops(self):
        self.tick();self.l['positions']['BBB']={'shares':1,'cost_basis':100};self.tick(90,2);self.assertNotIn('AAA',self.l['positions']);self.assertIn('BBB',self.l['positions'])
    def test_consensus_rejects_disjoint_or_bad_rr(self):
        a={'proposals':[self.d]};b={'proposals':[{**self.d,'entry_low':102,'entry_high':103}]}
        self.assertEqual(p.consensus(a,b,['AAA'],self.s,self.e['config'])[0]['action'],'HOLD')
        b={'proposals':[{**self.d,'take_profit':102}]};self.assertEqual(p.consensus(a,b,['AAA'],self.s,self.e['config'])[0]['action'],'HOLD')
    def test_position_limit(self):
        self.e['config']['max_positions']=1;self.l['positions']['BBB']={'shares':1,'cost_basis':100};p.tick(self.e,self.l,{'AAA':self.q(),'BBB':self.q()},self.s,self.t+1);self.assertNotIn('AAA',self.l['positions'])
    def test_holdings_always_reviewed(self):
        quotes={k:{'price':100,'stale':False,'change_20d_pct':v} for k,v in [('AAA',1),('BBB',5),('CCC',3)]}
        self.assertEqual(p.rank_candidates(quotes,1,{'AAA':{}}),['AAA','BBB'])

class AutoWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.saved=copy.deepcopy(s.STATE);self.active=s.ACTIVE;self.temp=tempfile.TemporaryDirectory();self.patch=patch.object(s,'STATE_FILE',pathlib.Path(self.temp.name)/'state.json');self.patch.start()
        e=p.state();e['enabled']=True;e['config']['universe']=['AAA'];e['config']['candidates']=1
        settings=copy.deepcopy(s.DEFAULTS);settings['symbols']=[]
        run={'id':'auto-test','mode':'auto','settings':settings,'engine_config':copy.deepcopy(e['config']),'status':'queued','messages':[],'quotes':{},'decisions':[]}
        s.STATE={'engine':e,'settings':settings,'runs':[run],'connections':{},'ledger':{'cash':10000,'initial_cash':10000,'positions':{},'trades':[],'applied_runs':[]}}
        s.ACTIVE=run['id'];s.CANCEL[run['id']]=threading.Event();self.calls=[]
    def tearDown(self):s.CANCEL.pop('auto-test',None);s.STATE=self.saved;s.ACTIVE=self.active;self.patch.stop();self.temp.cleanup()
    def quote(self,symbol):
        t=time.time();return {'symbol':symbol,'price':100,'asof':p.iso(t),'stale':False,'regular_start':t-3600,'regular_end':t+3600,'change_20d_pct':5}
    def agent(self,name,prompt,cancel,structured=True,schema=None):
        self.calls.append((name,prompt));return {'answer':{'summary':'FIXTURE','proposals':[{'symbol':'AAA','action':'ENTER','target_pct':10,'entry_low':99,'entry_high':101,'stop_loss':95,'take_profit':112,'reason':'FIXTURE','risks':['TEST']}]},'model':p.MODELS[name],'reported_models':[p.MODELS[name]],'duration_seconds':0,'finished_at':s.now()}
    def test_plan_creates_orders_not_immediate_trades(self):
        with patch.object(s,'quote',self.quote),patch.object(s,'agent',self.agent):s.auto_plan('auto-test')
        self.assertEqual(len(self.calls),4);self.assertEqual(s.STATE['runs'][0]['status'],'complete');self.assertEqual(len(s.STATE['engine']['orders']),1);self.assertEqual(s.STATE['ledger']['trades'],[]);self.assertIsNone(s.ACTIVE)
        self.assertTrue(all('Peer previous proposal' not in prompt for _,prompt in self.calls[:2]));self.assertTrue(all('Peer previous proposal' in prompt for _,prompt in self.calls[2:]))
    def test_auto_plan_cannot_use_snapshot_ledger(self):
        with self.assertRaises(ValueError):s.simulate(s.STATE['runs'][0],s.STATE['ledger'])
    def test_peer_failure_does_not_install(self):
        def fail(name,*args,**kwargs):
            if name=='claude':raise ValueError('TEST failure')
            return self.agent(name,*args,**kwargs)
        with patch.object(s,'quote',self.quote),patch.object(s,'agent',fail):s.auto_plan('auto-test')
        self.assertEqual(s.STATE['runs'][0]['status'],'error');self.assertEqual(s.STATE['engine']['orders'],[])
    def test_pause_cancels_pending_and_preserves_account(self):
        s.STATE['engine']['orders']=[{'status':'pending'}];before=copy.deepcopy(s.STATE['ledger']);s.engine_action('/api/engine/stop',{})
        self.assertFalse(s.STATE['engine']['enabled']);self.assertTrue(s.CANCEL['auto-test'].is_set());self.assertEqual(s.STATE['ledger'],before);self.assertEqual(s.STATE['engine']['orders'][0]['status'],'cancelled')
    def test_config_rejects_invalid_limits(self):
        for bad in [0,float('inf'),True]:
            with self.assertRaises(ValueError):s.validate_engine_config({'poll_seconds':bad})
        with self.assertRaises(ValueError):s.validate_engine_config({'universe':'AAPL;bad'})
    def test_engine_requires_pinned_verified_models(self):
        s.ACTIVE=None;s.STATE['engine']['enabled']=False;s.STATE['connections']={'codex':{'status':'ready','model':'wrong'},'claude':{'status':'ready','model':p.MODELS['claude']}}
        with self.assertRaises(ValueError):s.engine_action('/api/engine/start',{})

if __name__=='__main__':unittest.main()
