# free signals: https://194-242-56-10.sslip.io/m/gh
import copy, pathlib, sys, threading, unittest
from unittest.mock import patch, MagicMock
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import server as s
import paper_engine as p

class RecoveryTests(unittest.TestCase):
    def test_sleep_gap_invalidates_reply(self):
        with patch.object(s.time,'time',return_value=1100),patch.object(s.time,'monotonic',return_value=101):
            with self.assertRaises(s.ExecutionInterrupted):s.check_command_deadline(100,100,101,240,threading.Event())

    def test_wall_deadline_even_if_monotonic_pauses(self):
        with patch.object(s.time,'time',return_value=350),patch.object(s.time,'monotonic',return_value=101):
            with self.assertRaises(s.ModelTimeout):s.check_command_deadline(100,100,349,240,threading.Event())

    def test_cancel_takes_precedence(self):
        cancel=threading.Event();cancel.set()
        with self.assertRaisesRegex(RuntimeError,'Run cancelled'):s.check_command_deadline(0,0,0,240,cancel)

    def test_completed_process_reply_after_sleep_is_rejected(self):
        proc=MagicMock();proc.communicate.return_value=('READY','');proc.poll.return_value=0
        with patch.object(s.subprocess,'Popen',return_value=proc),patch.object(s.time,'time',side_effect=[100,100,1100]),patch.object(s.time,'monotonic',return_value=100):
            with self.assertRaises(s.ExecutionInterrupted):s.command_run(['fixture'],'test',threading.Event())
        self.assertNotIn(proc,s.PROCESSES)

    def test_timeout_terminates_process_and_cleans_registry(self):
        proc=MagicMock();proc.poll.return_value=None
        with patch.object(s.subprocess,'Popen',return_value=proc),patch.object(s,'kill') as kill,patch.object(s,'check_command_deadline',side_effect=s.ModelTimeout('timeout')):
            with self.assertRaises(s.ModelTimeout):s.command_run(['fixture'],'test',threading.Event())
        kill.assert_called_once_with(proc);self.assertNotIn(proc,s.PROCESSES)

    def test_retry_is_bounded_and_permanent_failures_use_normal_cadence(self):
        engine=p.state()
        for delay in [60,120,300,1800]:
            s.schedule_plan_failure(engine,s.ModelTimeout('timeout'),1000)
            self.assertEqual(engine['next_plan_at'],1000+delay)
        engine=p.state();s.schedule_plan_failure(engine,RuntimeError('auth failed'),1000)
        self.assertEqual(engine['next_plan_at'],2800)

    def test_market_closed_distinguished_from_stale_feed(self):
        engine=p.state();quote={'price':100,'asof':p.iso(100),'regular_start':0,'regular_end':200}
        s.update_market_state(engine,{'SPY':quote},300);self.assertEqual(engine['market_state'],'closed')
        quote['regular_end']=1000
        s.update_market_state(engine,{'SPY':quote},300);self.assertEqual(engine['market_state'],'stale')
        s.update_market_state(engine,{},300);self.assertEqual(engine['market_state'],'unavailable')

    def test_stale_snapshot_never_installed(self):
        quote={'price':100,'asof':p.iso(100),'regular_start':0,'regular_end':10000}
        with patch.object(s.time,'time',return_value=400):
            with self.assertRaises(s.TransientPlanError):s.require_current_snapshot({'AAA':quote},p.DEFAULT_CONFIG,threading.Event())

    def test_wake_cancels_entries_preserves_exits_and_waits(self):
        engine=p.state();engine['enabled']=True
        engine['orders']=[{'action':'ENTER','status':'pending'},{'action':'EXIT','status':'pending'}]
        with patch.object(s,'ACTIVE',None):s.recover_after_gap(engine,1000)
        self.assertEqual(engine['orders'][0]['status'],'cancelled');self.assertEqual(engine['orders'][1]['status'],'pending')
        self.assertEqual(engine['resume_ready_at'],1030)

if __name__=='__main__':unittest.main()
