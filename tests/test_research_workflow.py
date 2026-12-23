# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Financial evidence integration uses deterministic local fixtures, never the SEC."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

import paper_engine as paper
import providers
import server as desk


CONTACT = 'private-contact@example.org'


def financial_fixture(symbol):
    return {'symbol': symbol, 'status': 'ok', 'company_name': 'Synthetic Company',
            'cik': '0000000001', 'fetched_at': '2026-10-09T01:00:00+00:00',
            'latest_report': {'form': '10-Q', 'filed': '2026-08-01',
                              'period_end': '2026-06-30', 'url': 'https://www.sec.gov/fixture'},
            'metrics': [{'label': 'Revenue', 'value': 123, 'unit': 'USD',
                         'start': '2026-04-01', 'end': '2026-06-30', 'period_type': 'quarter'}],
            'filings': [{'form': '8-K', 'filed': '2026-09-01',
                         'excerpt': 'Synthetic filing excerpt, not investment evidence.'}],
            'warnings': []}


class ResearchFixture(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix='signaldesk-research-')
        self.addCleanup(self.directory.cleanup)
        folder = Path(self.directory.name)
        self.client = Mock()
        self.client.snapshot.side_effect = lambda symbol, *args, **kwargs: financial_fixture(symbol)
        self.store = providers.Store(folder / 'providers.json')
        settings = copy.deepcopy(desk.DEFAULTS)
        settings.update(symbols=['TEST'], rounds=1)
        engine = paper.state()
        engine['config'].update(universe=['TEST'], candidates=1)
        state = {'settings': settings, 'analysis': {'mode': 'single', 'single_role': 'codex'},
                 'engine': engine, 'connections': {}, 'runs': [],
                 'ledger': {'initial_cash': 10000, 'cash': 10000, 'positions': {},
                            'trades': [], 'applied_runs': []}}
        patches = {'STATE': state, 'STATE_FILE': folder / 'state.json', 'ACTIVE': None,
                   'CANCEL': {}, 'PROVIDERS': self.store, 'FINANCIALS': self.client,
                   'DATA_SOURCES': {'enabled': True, 'contact_email': CONTACT},
                   'DATA_SOURCES_FILE': folder / 'data_sources.json', 'DATA_PREVIEW': False}
        for name, value in patches.items():
            p = patch.object(desk, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.prompts = []
        self.events = []

    def quote(self, symbol):
        self.events.append(('quote', symbol))
        stamp = time.time()
        return {'symbol': symbol, 'price': 100, 'asof': paper.iso(stamp), 'stale': False,
                'regular_start': stamp - 3600, 'regular_end': stamp + 3600,
                'change_20d_pct': 5}

    def make_run(self, automatic=True, mode='single'):
        rid = str(len(desk.STATE['runs']))
        run = {'id': rid, 'mode': 'auto' if automatic else 'manual', 'status': 'queued',
               'analysis': {'mode': mode, 'single_role': 'codex'},
               'settings': copy.deepcopy(desk.STATE['settings']),
               'engine_config': copy.deepcopy(desk.STATE['engine']['config']),
               'messages': [], 'quotes': {}, 'decisions': []}
        desk.STATE['runs'].insert(0, run)
        desk.STATE['engine']['enabled'] = automatic
        desk.ACTIVE = rid
        desk.CANCEL[rid] = threading.Event()
        return run

    def execute(self, run):
        def agent(role, prompt, cancel, *args, **kwargs):
            self.prompts.append(prompt)
            packet = json.JSONDecoder().raw_decode(prompt.split('\nData: ', 1)[1])[0]
            symbols = packet.get('symbols') or packet['settings']['symbols']
            if run['mode'] == 'auto':
                proposals = [{'symbol': s, 'action': 'HOLD', 'target_pct': 0,
                              'entry_low': 0, 'entry_high': 0, 'stop_loss': 0, 'take_profit': 0,
                              'reason': 'Synthetic fixture only', 'risks': []} for s in symbols]
            else:
                proposals = [{'symbol': s, 'action': 'HOLD', 'target_pct': 0,
                              'thesis': 'Synthetic fixture only', 'evidence': [], 'risks': [],
                              'invalidation': '', 'missing_data': []} for s in symbols]
            model = self.store.config[role]['model']
            return {'answer': {'summary': 'Fixture', 'proposals': proposals},
                    'model': model, 'reported_models': [model], 'duration_seconds': 0,
                    'finished_at': desk.now()}
        with patch.object(desk, 'quote', self.quote), patch.object(desk, 'agent', agent):
            (desk.auto_plan if run['mode'] == 'auto' else desk.debate)(run['id'])


class DataSourceConfigurationTests(ResearchFixture):
    def test_contact_persists_separately_from_account_and_defaults_are_safe(self):
        self.assertEqual(desk.load_data_sources(), desk.DEFAULT_DATA_SOURCES)
        value = desk.configure_data_sources({'contact_email': CONTACT, 'enabled': True})
        self.assertTrue(value['data_sources']['configured'])
        self.assertEqual(desk.load_data_sources(), desk.DATA_SOURCES)
        self.assertEqual(desk.DATA_SOURCES_FILE.stat().st_mode & 0o777, 0o600)
        desk.save()
        self.assertNotIn(CONTACT, desk.STATE_FILE.read_text())
        self.assertNotIn('data_sources', desk.STATE)

    def test_invalid_settings_are_rejected_without_overwriting_saved_contact(self):
        desk.configure_data_sources({'contact_email': CONTACT})
        before = desk.DATA_SOURCES_FILE.read_bytes()
        for body in [{}, {'enabled': 'yes'}, {'contact_email': None},
                     {'contact_email': 'bad\r\nInjected: x@example.org'},
                     {'contact_email': 'not-email'}, {'unknown': True}]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                desk.configure_data_sources(body)
            self.assertEqual(desk.DATA_SOURCES_FILE.read_bytes(), before)

    def test_settings_and_preview_block_during_work(self):
        for busy in ('trading', 'research', 'probe', 'preview'):
            with self.subTest(busy=busy):
                desk.STATE['engine']['enabled'] = busy == 'trading'
                desk.ACTIVE = 'run' if busy == 'research' else None
                desk.STATE['connections'] = {'codex': {'status': 'checking'}} if busy == 'probe' else {}
                desk.DATA_PREVIEW = busy == 'preview'
                with self.assertRaises(ValueError):desk.configure_data_sources({'enabled': False})
                with self.assertRaises(ValueError):desk.preview_filings({'symbol': 'TEST'})
        self.client.snapshot.assert_not_called()

    def test_missing_contact_and_disabled_sources_never_call_client(self):
        for config, expected in [({'enabled': True, 'contact_email': ''}, 'not_configured'),
                                 ({'enabled': False, 'contact_email': CONTACT}, 'disabled')]:
            desk.DATA_SOURCES.update(config)
            result = desk.preview_filings({'symbol': 'test'})
            self.assertEqual(result['status'], expected)
            self.assertEqual(result['metrics'], [])
            self.assertEqual(result['filings'], [])
            self.assertTrue(result['warnings'])
        self.client.snapshot.assert_not_called()

    def test_preview_uses_no_account_lock_and_reserves_against_work(self):
        before = copy.deepcopy(desk.STATE)
        def load(symbol, contact, cancel=None):
            self.assertTrue(desk.DATA_PREVIEW)
            acquired = threading.Event()
            def read_state():
                with desk.LOCK:acquired.set()
            worker = threading.Thread(target=read_state)
            worker.start()
            self.assertTrue(acquired.wait(2), 'SEC network call held the state lock')
            worker.join()
            for operation in [lambda: desk.configure_data_sources({'enabled': False}),
                              lambda: desk.configure_analysis({'mode': 'dual'}),
                              lambda: desk.configure_providers({'codex': {}}),
                              lambda: desk.engine_action('/api/engine/start', {}),
                              lambda: desk.connection_check()]:
                with self.assertRaises(ValueError):operation()
            return financial_fixture(symbol)
        self.client.snapshot.side_effect = load
        with patch.object(desk, 'agent') as agent:
            self.assertEqual(desk.preview_filings({'symbol': 'TEST'})['status'], 'ok')
            agent.assert_not_called()
        self.assertFalse(desk.DATA_PREVIEW)
        self.assertEqual(desk.STATE, before)

    def test_preview_validation_and_failure_release_reservation(self):
        for value in [{}, {'symbol': '../state.json'}, {'symbol': ['TEST']}, {'symbol': 'TEST', 'url': 'https://other'}]:
            with self.subTest(body=value), self.assertRaises(ValueError):desk.preview_filings(value)
        self.client.snapshot.side_effect = RuntimeError('Request contact ' + CONTACT)
        result = desk.preview_filings({'symbol': 'TEST'})
        self.assertEqual(result['status'], 'unavailable')
        self.assertNotIn(CONTACT, json.dumps(result))
        self.assertFalse(desk.DATA_PREVIEW)
        self.assertIsNone(result['latest_report'])


class FinancialWorkflowTests(ResearchFixture):
    def test_one_or_four_auto_prompts_share_the_exact_snapshot_without_contact(self):
        for mode, count in [('single', 1), ('dual', 4)]:
            with self.subTest(mode=mode):
                self.prompts.clear()
                self.client.reset_mock()
                run = self.make_run(mode=mode)
                self.execute(run)
                self.assertEqual(run['status'], 'complete', run.get('error'))
                self.assertEqual(len(self.prompts), count)
                self.client.snapshot.assert_called_once()
                for prompt in self.prompts:
                    packet = json.JSONDecoder().raw_decode(prompt.split('\nData: ', 1)[1])[0]
                    self.assertEqual(packet['research_data'], run['research_data'])
                    self.assertNotIn(CONTACT, prompt)
                    self.assertIn('filing date from period end', prompt)
                    self.assertIn('report form and filing date', prompt)
                self.assertNotIn(CONTACT, json.dumps(run))
                self.assertNotIn(CONTACT, desk.STATE_FILE.read_text())
                self.assertEqual(desk.STATE['ledger']['trades'], [])

    def test_manual_research_includes_selected_and_held_with_same_frozen_data(self):
        desk.STATE['ledger']['positions']['HELD'] = {'shares': 1, 'cost_basis': 100}
        original = financial_fixture('TEST')
        self.client.snapshot.side_effect = lambda s, *args, **kwargs: original if s == 'TEST' else financial_fixture(s)
        run = self.make_run(automatic=False, mode='dual')
        self.execute(run)
        self.assertEqual(run['status'], 'complete', run.get('error'))
        self.assertEqual(set(run['research_data']), {'TEST', 'HELD'})
        self.assertEqual(len(self.prompts), 4)
        for prompt in self.prompts:
            packet = json.JSONDecoder().raw_decode(prompt.split('\nData: ', 1)[1])[0]
            self.assertEqual(packet['research_data'], run['research_data'])
        original['metrics'][0]['value'] = 999
        self.assertEqual(run['research_data']['TEST']['metrics'][0]['value'], 123)

    def test_auto_refreshes_prices_after_sec_fetch_and_before_model_work(self):
        def load(symbol, *args, **kwargs):
            self.events.append(('financial', symbol))
            return financial_fixture(symbol)
        self.client.snapshot.side_effect = load
        run = self.make_run()
        self.execute(run)
        self.assertEqual(run['status'], 'complete', run.get('error'))
        self.assertEqual(self.events, [('quote', 'TEST'), ('financial', 'TEST'), ('quote', 'TEST')])

    def test_unavailable_financials_continue_with_explicit_price_only_scope(self):
        self.client.snapshot.side_effect = RuntimeError('Contact ' + CONTACT + ' upstream unavailable')
        for automatic in (True, False):
            with self.subTest(automatic=automatic):
                run = self.make_run(automatic=automatic)
                self.execute(run)
                self.assertEqual(run['status'], 'complete', run.get('error'))
                self.assertTrue(run['data_scope'].startswith('Price data and user notes only'))
                evidence = run['research_data']['TEST']
                self.assertEqual(evidence['status'], 'unavailable')
                self.assertEqual(evidence['metrics'], [])
                self.assertNotIn(CONTACT, json.dumps(run))

    def test_cancel_during_sec_collection_never_calls_model_or_installs_plan(self):
        for automatic in (True, False):
            with self.subTest(automatic=automatic):
                self.prompts.clear()
                run = self.make_run(automatic=automatic)
                def cancel(symbol, contact, cancel=None):
                    desk.CANCEL[run['id']].set()
                    return financial_fixture(symbol)
                self.client.snapshot.side_effect = cancel
                self.execute(run)
                self.assertEqual(run['status'], 'cancelled')
                self.assertEqual(self.prompts, [])
                self.assertEqual(desk.STATE['engine']['orders'], [])

    def test_sec_batch_budget_skips_queued_symbols_without_cancelling_research(self):
        cancellation = threading.Event()
        def slow(symbol, contact, cancel=None):
            cancel.wait(1)
            return financial_fixture(symbol)
        self.client.snapshot.side_effect = slow
        started = time.monotonic()
        with patch.object(desk, 'FINANCIAL_BATCH_SECONDS', .03):
            snapshots = desk.collect_financial_snapshots(['TEST' + str(n) for n in range(10)], cancellation)
        self.assertLess(time.monotonic() - started, 1)
        self.assertLessEqual(self.client.snapshot.call_count, 3)
        self.assertFalse(cancellation.is_set())
        self.assertEqual(len(snapshots), 10)
        self.assertTrue(all(value['status'] == 'unavailable' for value in snapshots.values()))
        self.assertTrue(all('time budget' in value['warnings'][0] for value in snapshots.values()))

    def test_expired_quote_after_sec_fetch_keeps_original_freshness_gate(self):
        run = self.make_run()
        original = self.quote
        calls = []
        def expired(symbol):
            result = original(symbol)
            calls.append(symbol)
            if len(calls) > 1:result['asof'] = paper.iso(time.time() - 3600)
            return result
        self.quote = expired
        self.execute(run)
        self.assertEqual(run['status'], 'error')
        self.assertEqual(self.prompts, [])
        self.assertEqual(desk.STATE['engine']['orders'], [])

    def test_echoed_contact_is_scrubbed_from_snapshot_and_export(self):
        result = financial_fixture('TEST')
        result['warnings'] = ['Echoed: ' + CONTACT.upper()]
        self.client.snapshot.side_effect = lambda *args, **kwargs: result
        run = self.make_run()
        self.execute(run)
        self.assertEqual(run['status'], 'complete', run.get('error'))
        self.assertNotIn(CONTACT.lower(), json.dumps(run).lower())
        self.assertNotIn(CONTACT.lower(), ''.join(self.prompts).lower())


if __name__ == '__main__':
    unittest.main()
