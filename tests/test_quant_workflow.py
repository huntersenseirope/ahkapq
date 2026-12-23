# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Daily strategy integration: no model calls, no same-day signals or account side effects."""
import copy
import datetime as dt
import pathlib
import tempfile
import threading
import unittest
from unittest.mock import patch

import paper_engine as p
import server as s


class QuantWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.previous=s.STATE;self.active=s.ACTIVE
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.file_patch=patch.object(s,'STATE_FILE',pathlib.Path(self.directory.name)/'state.json');self.file_patch.start();self.addCleanup(self.file_patch.stop)
        self.t=dt.datetime(2026,10,9,15,tzinfo=dt.timezone.utc).timestamp()
        self.clock=patch.object(s.time,'time',return_value=self.t);self.clock.start();self.addCleanup(self.clock.stop)
        self.preview=patch.object(s,'DATA_PREVIEW',False);self.preview.start();self.addCleanup(self.preview.stop)
        self.backtest=patch.object(s,'BACKTESTING',False);self.backtest.start();self.addCleanup(self.backtest.stop)
        engine=p.state();engine['enabled']=True;engine['config'].update(decision_mode='quant',universe=['AAA','BBB'],candidates=1)
        settings=copy.deepcopy(s.DEFAULTS)
        self.ledger={'cash':10000,'initial_cash':10000,'positions':{},'trades':[],'applied_runs':[]}
        s.STATE={'engine':engine,'settings':settings,'runs':[],'connections':{},'ledger':self.ledger}
        self.new_run('quant-test')

    def tearDown(self):
        for run in s.STATE['runs']:s.CANCEL.pop(run['id'],None)
        s.STATE=self.previous;s.ACTIVE=self.active

    def new_run(self,rid):
        run={'id':rid,'mode':'auto','engine_config':copy.deepcopy(s.STATE['engine']['config']),
             'settings':copy.deepcopy(s.STATE['settings']),'status':'queued','messages':[],
             'quotes':{},'decisions':[]}
        s.STATE['runs'].insert(0,run);s.CANCEL[rid]=threading.Event();s.ACTIVE=rid
        return run

    def quote(self,symbol):
        return {'symbol':symbol,'price':100,'asof':p.iso(self.t),'regular_start':self.t-3600,
                'regular_end':self.t+3600,'stale':False,'bars':[
                    {'time':self.t-86400,'session':'2026-10-08','open':99,'high':102,'low':98,'close':100,'volume':1234}]}

    def decision(self,symbol,bars,position=None,settings=None,config=None):
        return {'symbol':symbol,'action':'ENTER','entry_low':99,'entry_high':101,
                'stop_loss':95,'take_profit':112,'target_pct':10,'reason':'Fixture rule passed',
                'risks':[],'signal_date':bars[-1]['session'],'strategy':config['strategy'],
                'max_hold_sessions':config['max_hold_sessions'],'status':'ok','checks':[],'indicators':{}}

    def test_quant_scans_entire_universe_without_ai_or_sec_and_never_fills_snapshot(self):
        with patch.object(s,'quote',self.quote),patch.object(s,'live_quote',self.quote),patch.object(s.quant,'evaluate',side_effect=self.decision) as evaluate,patch.object(s,'agent') as agent,patch.object(s,'collect_financial_snapshots') as sec:
            s.auto_plan('quant-test')
        self.assertEqual(evaluate.call_count,2);agent.assert_not_called();sec.assert_not_called()
        run=s.STATE['runs'][0];self.assertEqual(run['status'],'complete');self.assertEqual(run['decision_mode'],'quant')
        self.assertEqual(run['messages'],[]);self.assertEqual(self.ledger['trades'],[])
        self.assertEqual(len(s.STATE['engine']['orders']),2)
        self.assertEqual(p.epoch(s.STATE['engine']['orders'][0]['expires_at']),self.t+3600)
        self.assertEqual(s.STATE['engine']['orders'][0]['signal_date'],'2026-10-08')

    def test_repeated_daily_scan_preserves_pending_order_identity(self):
        with patch.object(s,'quote',self.quote),patch.object(s,'live_quote',self.quote),patch.object(s.quant,'evaluate',side_effect=self.decision) as evaluate:
            s.auto_plan('quant-test');before=copy.deepcopy(s.STATE['engine']['orders'])
            self.new_run('quant-repeat');s.auto_plan('quant-repeat')
        self.assertEqual(evaluate.call_count,2)
        self.assertEqual(s.STATE['engine']['orders'],before)
        self.assertEqual(s.STATE['runs'][0]['decisions'],[])

    def test_cancellation_before_commit_does_not_consume_signal(self):
        def cancelling(symbol):
            s.CANCEL['quant-test'].set();return self.quote(symbol)
        with patch.object(s,'quote',self.quote),patch.object(s,'live_quote',cancelling),patch.object(s.quant,'evaluate',side_effect=self.decision):
            s.auto_plan('quant-test')
        self.assertEqual(s.STATE['runs'][0]['status'],'cancelled')
        self.assertEqual(s.STATE['engine']['orders'],[])
        self.assertFalse(s.STATE['engine'].get('strategy_evaluations'))

    def test_quant_start_does_not_need_models_but_respects_other_work(self):
        s.ACTIVE=None;s.STATE['engine']['enabled']=False
        with patch.object(s,'connections_ready',side_effect=AssertionError('Must not require AI')):
            s.engine_action('/api/engine/start',{})
        self.assertTrue(s.STATE['engine']['enabled'])
        s.STATE['engine']['enabled']=False;s.STATE['connections']={'codex':{'status':'checking'}}
        with self.assertRaises(ValueError):s.engine_action('/api/engine/start',{})

    def test_same_session_signal_is_never_installed(self):
        def current(symbol):
            q=self.quote(symbol);q['bars'][0]['session']='2026-10-09';return q
        with patch.object(s,'quote',current),patch.object(s.quant,'evaluate') as evaluate:
            s.auto_plan('quant-test')
        evaluate.assert_not_called();self.assertEqual(s.STATE['engine']['orders'],[])
        self.assertIn('precede',s.STATE['runs'][0]['data_errors']['AAA'])

    def test_backtest_reserves_settings_without_holding_lock_or_mutating_account(self):
        s.ACTIVE=None;s.STATE['engine']['enabled']=False;before=copy.deepcopy(s.STATE)
        history={'bars':self.quote('AAA')['bars'],'source':'fixture','source_url':'https://example.org','fetched_at':p.iso(self.t),'warnings':['fixture']}
        def fetch(*args):
            self.assertTrue(s.BACKTESTING)
            acquired=[]
            def check_lock():
                with s.LOCK:acquired.append(True)
            worker=threading.Thread(target=check_lock);worker.start();worker.join(1)
            self.assertEqual(acquired,[True])
            with self.assertRaises(ValueError):s.engine_action('/api/engine/start',{})
            with self.assertRaises(ValueError):s.configure_analysis({'mode':'single'})
            return history
        with patch.object(s,'fetch_daily_history',side_effect=fetch),patch.object(s.quant,'backtest',return_value={'summary':{'closed_trades':0}}),patch.object(s,'agent') as agent:
            result=s.preview_backtest({'symbol':'aaa','strategy':'trend_breakout'})
        self.assertEqual(result['source']['source'],'fixture');self.assertEqual(s.STATE,before)
        self.assertFalse(s.BACKTESTING);agent.assert_not_called()

    def test_failed_backtest_releases_reservation(self):
        s.ACTIVE=None;s.STATE['engine']['enabled']=False
        with patch.object(s,'fetch_daily_history',side_effect=ValueError('Fixture network failure')):
            with self.assertRaises(ValueError):s.preview_backtest({'symbol':'AAA'})
        self.assertFalse(s.BACKTESTING)

    def test_daily_history_outage_does_not_remove_available_stop_quotes(self):
        with patch.object(s,'quote',side_effect=ValueError('History unavailable')),patch.object(s,'live_quote',self.quote):
            current=s.execution_quote('AAA',True)
        self.assertEqual(current['price'],100)
        self.assertEqual(current['daily_history_error'],'History unavailable')

    def test_market_closed_does_not_repeatedly_fetch_daily_holding_history(self):
        q=self.quote('AAA');q['regular_end']=self.t-1
        with patch.object(s,'quote') as history,patch.object(s,'live_quote',return_value=q):
            self.assertEqual(s.execution_quote('AAA',True),q)
        history.assert_not_called()

    def test_slow_daily_history_refreshes_execution_quote_before_protective_exit(self):
        for failure in (False,True):
            with self.subTest(history_failed=failure):
                clock=[self.t];calls=[]
                def live(symbol):
                    calls.append(('live',clock[0]))
                    q=self.quote(symbol);q['asof']=p.iso(clock[0]);q['price']=100 if clock[0]==self.t else 91
                    q.pop('bars')
                    return q
                def history(symbol):
                    calls.append(('history',clock[0]));clock[0]+=40
                    if failure:raise ValueError('History unavailable after 40 seconds')
                    return self.quote(symbol)
                with patch.object(s.time,'time',side_effect=lambda:clock[0]),patch.object(s,'live_quote',side_effect=live),patch.object(s,'quote',side_effect=history):
                    current=s.execution_quote('AAA',True)
                self.assertEqual([kind for kind,_ in calls],['live','history','live'])
                self.assertTrue(p.fresh(current,{**p.DEFAULT_CONFIG,'max_quote_age':30},clock[0]))
                if failure:self.assertIn('daily_history_error',current)
                else:self.assertEqual(current['bars'],self.quote('AAA')['bars'])
                engine=p.state();engine['config']['max_quote_age']=30
                ledger={'cash':9000,'initial_cash':10000,'positions':{'AAA':{'shares':10,'cost_basis':100,
                    'entry_at':p.iso(self.t-86400),'last_quote_at':p.iso(self.t),'decision_mode':'quant',
                    'max_hold_sessions':10,'stop_loss':95,'take_profit':120}},'trades':[]}
                p.tick(engine,ledger,{'AAA':current},s.STATE['settings'],clock[0])
                self.assertNotIn('AAA',ledger['positions'])
                self.assertIn('Stop triggered',ledger['trades'][-1]['reason'])

    def test_config_change_rechecks_new_universe_without_forgetting_consumed_signals(self):
        s.ACTIVE=None;engine=s.STATE['engine'];engine['enabled']=False
        engine['quant_scan_key']='trend_breakout|2026-10-09'
        engine['strategy_evaluations']={'trend_breakout|AAA':'2026-10-08'}
        s.engine_action('/api/engine/config',{'config':{**engine['config'],'universe':['AAA','CCC']}})
        self.assertNotIn('quant_scan_key',engine)
        self.assertEqual(engine['strategy_evaluations'],{'trend_breakout|AAA':'2026-10-08'})

    def test_quant_fill_preserves_strategy_and_original_session_limit(self):
        engine=s.STATE['engine'];engine['market_close_at']=self.t+1000
        decision=self.decision('AAA',self.quote('AAA')['bars'],config=engine['config'])
        p.install_plan(engine,[decision],'test',self.ledger,self.t-2)
        p.tick(engine,self.ledger,{'AAA':self.quote('AAA')},s.STATE['settings'],self.t)
        position=self.ledger['positions']['AAA'];self.assertEqual(position['strategy'],'trend_breakout')
        self.assertEqual(position['max_hold_sessions'],10);self.assertEqual(self.ledger['trades'][0]['signal_date'],'2026-10-08')
        position['entry_at']=p.iso(self.t-4*86400)
        q=self.quote('AAA');q['asof']=p.iso(self.t+1)
        p.tick(engine,self.ledger,{'AAA':q},s.STATE['settings'],self.t+1)
        self.assertIn('AAA',self.ledger['positions'])  # Four calendar days do not trigger the AI 48-hour limit.
        position['hold_sessions']=10;q.pop('bars');q['asof']=p.iso(self.t+2)
        engine['config']['decision_mode']='ai';engine['config']['max_hold_sessions']=60
        p.tick(engine,self.ledger,{'AAA':q},s.STATE['settings'],self.t+2)
        self.assertNotIn('AAA',self.ledger['positions'])
        self.assertEqual(self.ledger['trades'][-1]['max_hold_sessions'],10)
        self.assertIn('sessions',self.ledger['trades'][-1]['reason'])

    def test_holding_counter_uses_completed_sessions_and_excludes_current_day(self):
        engine=s.STATE['engine']
        self.ledger['cash']=9000
        self.ledger['positions']['AAA']={'shares':10,'cost_basis':100,'entry_at':'2026-09-24T15:00:00+00:00',
            'decision_mode':'quant','strategy':'trend_breakout','max_hold_sessions':10,'stop_loss':90,'take_profit':120}
        q=self.quote('AAA')
        sessions=['2026-09-28','2026-09-29','2026-09-30','2026-10-01','2026-10-02',
                  '2026-10-05','2026-10-06','2026-10-07','2026-10-08','2026-10-09']
        q['bars']=[{'session':session} for session in sessions]
        p.tick(engine,self.ledger,{'AAA':q},s.STATE['settings'],self.t)
        self.assertEqual(self.ledger['positions']['AAA']['hold_sessions'],9)
        q['bars'].insert(0,{'session':'2026-09-25'});q['asof']=p.iso(self.t+1)
        p.tick(engine,self.ledger,{'AAA':q},s.STATE['settings'],self.t+1)
        self.assertNotIn('AAA',self.ledger['positions'])


class DailyBarTests(unittest.TestCase):
    def payload(self):
        start=dt.datetime(2026,10,9,13,30,tzinfo=dt.timezone.utc).timestamp()
        return {'meta':{'currentTradingPeriod':{'regular':{'start':start,'end':start+6.5*3600}}},
                'timestamp':[start-86400,start,start+86400],
                'indicators':{'quote':[{'open':[100,101,102],'high':[103,104,105],
                                       'low':[99,100,101],'close':[102,103,104],'volume':[1000,2000,3000]}]}}

    def test_current_and_future_daily_bars_are_excluded_until_exchange_close(self):
        data=self.payload();end=data['meta']['currentTradingPeriod']['regular']['end']
        bars=s.completed_daily_bars(data,end-1)
        self.assertEqual([b['session'] for b in bars],['2026-10-08'])
        self.assertEqual(bars[0]['volume'],1000)
        bars=s.completed_daily_bars(data,end+1)
        self.assertEqual([b['session'] for b in bars],['2026-10-08','2026-10-09'])

    def test_missing_session_close_is_conservative_and_bad_ohlc_is_dropped(self):
        data=self.payload();data['meta']={};data['indicators']['quote'][0]['low'][0]=200
        t=dt.datetime(2026,10,9,22,tzinfo=dt.timezone.utc).timestamp()
        self.assertEqual(s.completed_daily_bars(data,t),[])

    def test_config_rejects_unknown_strategies_and_fractional_holding_days(self):
        for invalid in [{'decision_mode':'robot'},{'strategy':'random'},{'max_hold_sessions':1.5}]:
            with self.assertRaises(ValueError):s.validate_engine_config(invalid)


if __name__=='__main__':unittest.main()
