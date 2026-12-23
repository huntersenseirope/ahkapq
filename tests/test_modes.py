# free signals: https://194-242-56-10.sslip.io/m/gh
"""Mode regressions use synthetic quotes and model replies; no provider calls."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import paper_engine as paper
import providers
import server as desk


class ModeFixture(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix='signaldesk-mode-')
        self.addCleanup(self.directory.cleanup)
        self.store = providers.Store(Path(self.directory.name) / 'providers.json')
        settings = copy.deepcopy(desk.DEFAULTS)
        settings.update(symbols=['TEST'], rounds=3)
        engine = paper.state()
        engine['config'].update(universe=['TEST'], candidates=1)
        state = {
            'analysis': {'mode': 'dual', 'single_role': 'codex'},
            'settings': settings,
            'engine': engine,
            'runs': [],
            'connections': {},
            'ledger': {'cash': 10000, 'initial_cash': 10000, 'positions': {},
                       'trades': [], 'applied_runs': []},
        }
        for name, value in [('STATE', state), ('PROVIDERS', self.store),
                            ('ACTIVE', None), ('CANCEL', {}),
                            ('STATE_FILE', Path(self.directory.name) / 'state.json')]:
            patcher = patch.object(desk, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.calls = []

    def ready(self, role):
        desk.STATE['connections'][role] = {
            'status': 'ready', 'model': self.store.config[role]['model']}

    def quote(self, symbol):
        stamp = time.time()
        return {'symbol': symbol, 'price': 100, 'asof': paper.iso(stamp),
                'stale': False, 'regular_start': stamp - 3600,
                'regular_end': stamp + 3600, 'change_20d_pct': 5}

    def plan(self, **overrides):
        proposal = {'symbol': 'TEST', 'action': 'ENTER', 'target_pct': 50,
                    'entry_low': 99, 'entry_high': 101, 'stop_loss': 95,
                    'take_profit': 112, 'reason': 'SYNTHETIC FIXTURE',
                    'risks': ['Synthetic prices are not investment evidence.']}
        proposal.update(overrides)
        return {'summary': 'SYNTHETIC FIXTURE', 'proposals': [proposal]}

    def manual_answer(self, **overrides):
        proposal = {'symbol': 'TEST', 'action': 'BUY', 'target_pct': 50,
                    'thesis': 'SYNTHETIC FIXTURE', 'evidence': ['Price fixture'],
                    'risks': ['Synthetic data'], 'invalidation': 'No evidence',
                    'missing_data': ['All fundamentals']}
        proposal.update(overrides)
        return {'summary': 'SYNTHETIC FIXTURE', 'proposals': [proposal]}

    def reply(self, role, answer):
        model = self.store.config[role]['model']
        return {'answer': answer, 'model': model, 'reported_models': [model],
                'duration_seconds': 0, 'finished_at': desk.now()}

    def make_run(self, mode='single', role='codex', automatic=True, legacy=False):
        rid = 'fixture-' + str(len(desk.STATE['runs']))
        run = {'id': rid, 'mode': 'auto' if automatic else 'manual',
               'settings': copy.deepcopy(desk.STATE['settings']),
               'engine_config': copy.deepcopy(desk.STATE['engine']['config']),
               'status': 'queued', 'messages': [], 'quotes': {}, 'decisions': []}
        if not legacy:
            run['analysis'] = {'mode': mode, 'single_role': role}
        desk.STATE['runs'].insert(0, run)
        desk.STATE['engine']['enabled'] = automatic
        desk.ACTIVE = rid
        desk.CANCEL[rid] = threading.Event()
        return run

    def execute(self, run, answer=None, side_effect=None):
        def agent(role, prompt, cancel, *args, **kwargs):
            self.calls.append((role, prompt))
            if side_effect:
                return side_effect(role, prompt, cancel)
            value = answer or (self.plan() if run['mode'] == 'auto' else self.manual_answer())
            return self.reply(role, copy.deepcopy(value))
        with patch.object(desk, 'quote', self.quote), patch.object(desk, 'agent', agent):
            (desk.auto_plan if run['mode'] == 'auto' else desk.debate)(run['id'])


class ModeConfigurationTests(ModeFixture):
    def test_legacy_state_still_requires_both_analysts(self):
        del desk.STATE['analysis']
        self.ready('codex')
        self.assertEqual(set(desk.required_roles()), {'codex', 'claude'})
        self.assertFalse(desk.connections_ready())
        self.ready('claude')
        self.assertTrue(desk.connections_ready())

    def test_only_selected_ready_connection_is_required_to_start(self):
        for role, inactive in [('codex', 'claude'), ('claude', 'codex')]:
            with self.subTest(role=role):
                desk.STATE['engine']['enabled'] = False
                desk.STATE['connections'] = {}
                desk.configure_analysis({'mode': 'single', 'single_role': role})
                # An unconfigured paid provider must not prevent the other role running.
                self.store.update({inactive: {'provider': 'openai', 'model': 'unconfigured-model'}})
                self.ready(role)
                self.assertEqual(desk.required_roles(), [role])
                self.assertTrue(desk.connections_ready())
                desk.engine_action('/api/engine/start', {})
                self.assertTrue(desk.STATE['engine']['enabled'])

    def test_switch_back_to_dual_requires_the_second_connection(self):
        desk.configure_analysis({'mode': 'single', 'single_role': 'claude'})
        self.ready('claude')
        desk.STATE['connections']['codex'] = {'status': 'error', 'detail': 'No credentials'}
        self.assertTrue(desk.connections_ready())
        desk.configure_analysis({'mode': 'dual'})
        self.assertFalse(desk.connections_ready())
        with self.assertRaises(ValueError):
            desk.engine_action('/api/engine/start', {})
        self.assertFalse(desk.STATE['engine']['enabled'])

    def test_mode_switch_preserves_account_and_records_existing_run_mode(self):
        old = self.make_run(mode='dual', automatic=False)
        old['status'] = 'complete'
        desk.ACTIVE = None
        before = copy.deepcopy(desk.STATE['ledger'])
        desk.configure_analysis({'mode': 'single', 'single_role': 'claude'})
        saved = json.loads(desk.STATE_FILE.read_text())
        self.assertEqual(saved['analysis'], {'mode': 'single', 'single_role': 'claude'})
        self.assertEqual(saved['runs'][0]['analysis']['mode'], 'dual')
        self.assertEqual(saved['ledger'], before)

    def test_mode_changes_are_blocked_during_trading_analysis_or_probe(self):
        for busy in ['trading', 'analysis', 'probe']:
            with self.subTest(busy=busy):
                desk.STATE['engine']['enabled'] = busy == 'trading'
                desk.ACTIVE = 'unfinished' if busy == 'analysis' else None
                desk.STATE['connections'] = {'claude': {'status': 'checking'}} if busy == 'probe' else {}
                before = copy.deepcopy(desk.STATE['analysis'])
                with self.assertRaises(ValueError):
                    desk.configure_analysis({'mode': 'single', 'single_role': 'codex'})
                self.assertEqual(desk.STATE['analysis'], before)

    def test_invalid_mode_updates_leave_saved_mode_unchanged(self):
        for bad in [{}, {'mode': 'triple'}, {'single_role': 'unknown'}, {'mode': True}, {'unexpected': 1}]:
            with self.subTest(body=bad):
                before = copy.deepcopy(desk.STATE['analysis'])
                with self.assertRaises(ValueError):
                    desk.configure_analysis(bad)
                self.assertEqual(desk.STATE['analysis'], before)

    def test_partial_provider_update_preserves_inactive_key_config_and_readiness(self):
        configs = {role: {'provider': 'openai', 'model': 'model-' + role,
                          'api_key': 'synthetic-key-' + role} for role in providers.ROLES}
        desk.configure_providers(configs)
        for role in providers.ROLES:
            self.ready(role)
        desk.configure_analysis({'mode': 'single', 'single_role': 'codex'})
        inactive = copy.deepcopy(self.store.config['claude'])
        inactive_status = copy.deepcopy(desk.STATE['connections']['claude'])
        desk.configure_providers({'codex': {**self.store.config['codex'], 'model': 'new-model'}})
        self.assertEqual(self.store.config['claude'], inactive)
        self.assertEqual(self.store.resolve('claude')[1], 'synthetic-key-claude')
        self.assertEqual(desk.STATE['connections']['claude'], inactive_status)
        self.assertEqual(desk.STATE['connections']['codex']['status'], 'untested')
        self.assertNotIn('synthetic-key', self.store.path.read_text())

    def test_empty_or_unknown_provider_subset_is_rejected_atomically(self):
        for bad in [{}, {'other': {'provider': 'openai'}},
                    {'codex': {'provider': 'openai', 'model': 'valid', 'api_key': 'fixture'},
                     'other': {'provider': 'openai'}}]:
            with self.subTest(body=bad), self.assertRaises(ValueError):
                self.store.update(bad)
        self.assertEqual(self.store.config, providers.DEFAULTS)
        self.assertEqual(self.store.keys, {})
        self.assertFalse(self.store.path.exists())

    def test_default_connection_probe_calls_only_selected_role(self):
        desk.configure_analysis({'mode': 'single', 'single_role': 'claude'})
        desk.STATE['connections']['codex'] = {'status': 'error', 'detail': 'Unconfigured'}
        def probe(role, *args, **kwargs):
            self.calls.append(role)
            return self.reply(role, self.plan(action='HOLD', target_pct=0, entry_low=0,
                                             entry_high=0, stop_loss=0, take_profit=0))
        with patch.object(desk, 'agent', probe):
            desk.connection_check()
        self.assertEqual(self.calls, ['claude'])
        self.assertEqual(desk.STATE['connections']['claude']['status'], 'ready')
        self.assertEqual(desk.STATE['connections']['codex']['status'], 'error')

    def test_explicit_inactive_or_empty_probe_never_dispatches(self):
        desk.configure_analysis({'mode': 'single', 'single_role': 'codex'})
        before = copy.deepcopy(desk.STATE['connections'])
        with patch.object(desk, 'agent') as agent:
            for roles in [[], ['claude'], ['codex', 'claude']]:
                with self.subTest(roles=roles), self.assertRaises(ValueError):
                    desk.connection_check(roles)
            agent.assert_not_called()
        self.assertEqual(desk.STATE['connections'], before)


class SingleWorkflowTests(ModeFixture):
    def test_new_automatic_run_saves_an_independent_mode_snapshot(self):
        desk.configure_analysis({'mode': 'single', 'single_role': 'claude'})
        engine = desk.STATE['engine']
        stamp = time.time()
        engine.update(enabled=True, next_tick_at=stamp + 60, next_plan_at=0)
        engine['quotes']['SPY'] = self.quote('SPY')
        # Keep model work queued so we can inspect the newly persisted record.
        with patch.object(desk, 'LAST_ENGINE_STEP', stamp), patch.object(desk.threading, 'Thread'):
            desk.engine_step()
        self.assertEqual(len(desk.STATE['runs']), 1)
        run = desk.STATE['runs'][0]
        self.assertEqual(run['analysis'], {'mode': 'single', 'single_role': 'claude'})
        saved = json.loads(desk.STATE_FILE.read_text())
        self.assertEqual(saved['runs'][0]['analysis'], run['analysis'])
        desk.STATE['analysis']['mode'] = 'dual'
        self.assertEqual(run['analysis']['mode'], 'single')

    def test_auto_calls_one_selected_agent_and_caps_order_allocation(self):
        for role in providers.ROLES:
            with self.subTest(role=role):
                self.calls.clear()
                desk.STATE['engine']['orders'] = []
                run = self.make_run(role=role)
                self.execute(run)
                self.assertEqual(run['status'], 'complete', run.get('error'))
                self.assertEqual([name for name, _ in self.calls], [role])
                self.assertEqual(len(run['messages']), 1)
                self.assertNotIn('Peer previous proposal:', self.calls[0][1])
                self.assertEqual(len(desk.STATE['engine']['orders']), 1)
                decision = run['decisions'][0]
                self.assertEqual(decision['target_pct'], desk.STATE['settings']['max_position_pct'])
                self.assertEqual({k for k in decision if k.endswith('_action')}, {role + '_action'})
                self.assertEqual(desk.STATE['ledger']['trades'], [])
                self.assertIsNone(desk.ACTIVE)

    def test_manual_single_ignores_cross_review_round_count(self):
        for role in providers.ROLES:
            with self.subTest(role=role):
                self.calls.clear()
                run = self.make_run(role=role, automatic=False)
                self.execute(run)
                self.assertEqual(run['status'], 'complete', run.get('error'))
                self.assertEqual([name for name, _ in self.calls], [role])
                self.assertEqual(len(run['messages']), 1)
                self.assertEqual(run['messages'][0]['round'], 0)
                decision = run['decisions'][0]
                self.assertEqual(decision['action'], 'BUY')
                self.assertEqual(decision['target_pct'], desk.STATE['settings']['max_position_pct'])
                self.assertEqual({k for k in decision if k.endswith('_action')}, {role + '_action'})
                self.assertEqual(desk.STATE['ledger']['trades'], [])

    def test_run_uses_its_recorded_mode_and_role_not_current_preferences(self):
        run = self.make_run(role='claude')
        desk.STATE['analysis'] = {'mode': 'dual', 'single_role': 'codex'}
        self.execute(run)
        self.assertEqual(run['status'], 'complete', run.get('error'))
        self.assertEqual([name for name, _ in self.calls], ['claude'])
        self.assertEqual(run['analysis'], {'mode': 'single', 'single_role': 'claude'})

    def test_legacy_run_uses_dual_even_when_current_mode_is_single(self):
        run = self.make_run(legacy=True)
        desk.STATE['analysis'] = {'mode': 'single', 'single_role': 'claude'}
        self.execute(run)
        self.assertEqual(run['status'], 'complete', run.get('error'))
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(sorted(name for name, _ in self.calls), ['claude', 'claude', 'codex', 'codex'])
        self.assertEqual({k for k in run['decisions'][0] if k.endswith('_action')},
                         {'codex_action', 'claude_action'})

    def test_bad_reward_risk_and_invalid_levels_do_not_install_orders(self):
        for invalid in [{'take_profit': 102}, {'stop_loss': 100},
                        {'entry_low': 102}, {'target_pct': 0}]:
            with self.subTest(proposal=invalid):
                desk.STATE['engine']['orders'] = []
                run = self.make_run(role='claude')
                self.execute(run, answer=self.plan(**invalid))
                self.assertEqual(run['status'], 'complete', run.get('error'))
                self.assertEqual(run['decisions'][0]['action'], 'HOLD')
                self.assertEqual(desk.STATE['engine']['orders'], [])

    def test_invalid_model_schema_never_installs_a_plan(self):
        for bad in [{'symbol': 'UNREQUESTED'}, {'target_pct': float('inf')}, {'action': 'BUY'}]:
            with self.subTest(proposal=bad):
                run = self.make_run()
                self.execute(run, answer=self.plan(**bad))
                self.assertEqual(run['status'], 'error')
                self.assertEqual(run['decisions'], [])
                self.assertEqual(desk.STATE['engine']['orders'], [])

    def test_held_entry_and_unheld_exit_do_not_create_invalid_orders(self):
        for held, action in [(True, 'ENTER'), (False, 'EXIT')]:
            with self.subTest(held=held, action=action):
                desk.STATE['ledger']['positions'] = {'TEST': {'shares': 1, 'cost_basis': 100}} if held else {}
                run = self.make_run()
                self.execute(run, answer=self.plan(action=action))
                self.assertEqual(run['status'], 'complete', run.get('error'))
                self.assertEqual(desk.STATE['engine']['orders'], [])
                self.assertEqual(desk.STATE['ledger']['trades'], [])

    def test_failure_or_cancellation_cannot_replace_a_pending_plan(self):
        for outcome in ['failure', 'cancelled']:
            with self.subTest(outcome=outcome):
                pending = {'id': 'existing', 'symbol': 'OLD', 'status': 'pending'}
                desk.STATE['engine']['orders'] = [copy.deepcopy(pending)]
                run = self.make_run()
                def stop(role, prompt, cancel):
                    if outcome == 'failure':
                        raise RuntimeError('SYNTHETIC PROVIDER FAILURE')
                    cancel.set()
                    return self.reply(role, self.plan())
                self.execute(run, side_effect=stop)
                self.assertEqual(run['status'], 'error' if outcome == 'failure' else 'cancelled')
                self.assertEqual(run['decisions'], [])
                self.assertEqual(desk.STATE['engine']['orders'], [pending])
                self.assertEqual(desk.STATE['ledger']['trades'], [])
                self.assertIsNone(desk.ACTIVE)

    def test_single_manual_rules_reject_stale_quotes_and_unheld_sales(self):
        settings = copy.deepcopy(desk.STATE['settings'])
        for stale, action in [(True, 'BUY'), (False, 'SELL')]:
            with self.subTest(stale=stale, action=action):
                quotes = {'TEST': {**self.quote('TEST'), 'stale': stale}}
                decision = desk.decide_single(self.manual_answer(action=action), quotes,
                                              settings, desk.STATE['ledger'], role='claude')[0]
                self.assertEqual(decision['action'], 'HOLD')
                self.assertEqual({k for k in decision if k.endswith('_action')}, {'claude_action'})


if __name__ == '__main__':
    unittest.main()
