# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
import copy
import unittest
from unittest.mock import patch

import demo
import server


class DemoTests(unittest.TestCase):
    def test_walkthrough_uses_execution_rules_and_real_costs(self):
        report = demo.run_demo()
        self.assertEqual(report['decisions'][0]['action'], 'ENTER')
        self.assertEqual(report['disagreement'][0]['action'], 'HOLD')
        self.assertEqual([s['trade_count'] for s in report['steps']], [0, 1, 1, 2])
        self.assertEqual([s['held_shares'] for s in report['steps']], [0, 9, 9, 0])
        self.assertEqual([t['fill_price'] for t in report['trades']], [100.1, 89.91])
        self.assertAlmostEqual(report['ending_cash'], 9906.29)
        self.assertAlmostEqual(report['trades'][-1]['realized_pnl'], -93.71)

    def test_demo_is_isolated_and_never_calls_models_market_or_disk(self):
        before = copy.deepcopy(server.STATE)
        with patch.object(server, 'agent') as agent, patch.object(server, 'quote') as quote, \
                patch.object(server, 'save') as save:
            first = demo.run_demo()
            first['steps'][0]['orders'].clear()
            second = demo.run_demo()
        agent.assert_not_called()
        quote.assert_not_called()
        save.assert_not_called()
        self.assertEqual(server.STATE, before)
        self.assertEqual(len(second['steps'][0]['orders']), 1)
        self.assertAlmostEqual(second['ending_cash'], 9906.29)


if __name__ == '__main__':
    unittest.main()
