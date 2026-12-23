# free signals: https://194-242-56-10.sslip.io/m/gh
import copy, pathlib, sys, tempfile, threading, unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import server as s

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.saved=copy.deepcopy(s.STATE);self.old_active=s.ACTIVE
        self.tmp=tempfile.TemporaryDirectory();self.file=patch.object(s,'STATE_FILE',pathlib.Path(self.tmp.name)/'state.json');self.file.start()
        settings=copy.deepcopy(s.DEFAULTS);settings['symbols']=['AAPL'];settings['rounds']=1
        s.STATE={'settings':settings,'runs':[{'id':'fixture','status':'queued','settings':settings,'messages':[],'quotes':{},'decisions':[]}],'ledger':{'initial_cash':10000,'cash':10000,'positions':{},'trades':[],'applied_runs':[]},'connections':{}}
        s.CANCEL['fixture']=threading.Event();s.ACTIVE='fixture';self.calls=[]
    def tearDown(self):
        s.STATE=self.saved;s.ACTIVE=self.old_active;s.CANCEL.pop('fixture',None);self.file.stop();self.tmp.cleanup()
    def quote(self,symbol):return {'symbol':symbol,'price':100,'stale':False,'asof':s.now()}
    def agent(self,name,prompt,cancel,structured=True):
        self.calls.append((name,prompt))
        return {'answer':{'summary':'TEST FIXTURE','proposals':[{'symbol':'AAPL','action':'HOLD','target_pct':0,'thesis':'TEST FIXTURE','evidence':['test'],'risks':['test'],'invalidation':'test','missing_data':['test']}]},'usage':{},'finished_at':s.now()}
    def test_four_call_workflow_preserves_messages(self):
        with patch.object(s,'quote',self.quote),patch.object(s,'agent',self.agent):s.debate('fixture')
        run=s.STATE['runs'][0]
        self.assertEqual(run['status'],'complete');self.assertEqual(len(run['messages']),4)
        self.assertEqual(sorted(m['round'] for m in run['messages']),[0,0,1,1])
        independent=[p for _,p in self.calls if 'Independent analysis phase' in p]
        self.assertEqual(len(independent),2);self.assertTrue(all('TEST FIXTURE' not in p for p in independent))
        cross=[p for _,p in self.calls if 'Cross-review phase' in p]
        self.assertEqual(len(cross),2);self.assertTrue(all('TEST FIXTURE' in p for p in cross))
        self.assertEqual(run['decisions'][0]['action'],'HOLD');self.assertIsNone(s.ACTIVE);self.assertEqual(s.STATE['ledger']['trades'],[])
    def test_failed_peer_cannot_create_consensus(self):
        def fail_claude(name,*a,**kw):
            if name=='claude':raise RuntimeError('OAuth invalid TEST FIXTURE')
            return self.agent(name,*a,**kw)
        with patch.object(s,'quote',self.quote),patch.object(s,'agent',fail_claude):s.debate('fixture')
        run=s.STATE['runs'][0]
        self.assertEqual(run['status'],'error');self.assertEqual(run['decisions'],[]);self.assertEqual(len(run['messages']),1);self.assertIsNone(s.ACTIVE)
    def test_market_failure_never_calls_agents(self):
        with patch.object(s,'quote',side_effect=ValueError('TEST FEED FAILURE')),patch.object(s,'agent') as agent:s.debate('fixture')
        agent.assert_not_called();self.assertEqual(s.STATE['runs'][0]['status'],'error')

if __name__=='__main__':unittest.main()
