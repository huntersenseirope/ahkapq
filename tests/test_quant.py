# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import copy
import datetime as dt
import math
import unittest

import quant


def bars(closes, width=1):
    result = []
    day = dt.date(2025, 1, 2)
    for close in closes:
        while day.weekday() >= 5:
            day += dt.timedelta(days=1)
        result.append({'session': day.isoformat(), 'time': dt.datetime.combine(day, dt.time(15), dt.timezone.utc).timestamp(),
                       'open': close, 'high': close + width, 'low': close - width, 'close': close, 'volume': 1000})
        day += dt.timedelta(days=1)
    return result


def breakout_history():
    return bars([100] * 49 + [105, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114])


class IndicatorTests(unittest.TestCase):
    def test_flat_wilder_indicators_and_volatility(self):
        result = quant.indicators(bars([100] * 60))
        self.assertEqual(result['sma20'], 100)
        self.assertEqual(result['sma50'], 100)
        self.assertEqual(result['rsi14'], 50)
        self.assertEqual(result['atr14'], 2)
        self.assertEqual(result['realized_vol20_pct'], 0)

    def test_monotone_prices_and_wilder_rsi_known_example(self):
        self.assertEqual(quant.indicators(bars(range(100, 160)))['rsi14'], 100)
        self.assertEqual(quant.indicators(bars(range(160, 100, -1)))['rsi14'], 0)
        closes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28]
        self.assertAlmostEqual(quant.indicators(bars(closes))['rsi14'], 70.464135, places=5)

    def test_insufficient_data_does_not_invent_indicators(self):
        result = quant.indicators(bars([100] * 5))
        self.assertIsNone(result['rsi14'])
        self.assertIsNone(result['sma20'])
        self.assertEqual(quant.evaluate('X', bars([100] * 5))['status'], 'no_data')
        self.assertEqual(quant.evaluate('X', bars([100] * 5))['action'], 'HOLD')

    def test_finite_inputs_cannot_overflow_into_nonfinite_indicators(self):
        history = bars([100] * 55)
        for bar in history:
            bar.update(open=1e308, high=1e308, low=1e308, close=1e308)
        self.assertEqual(quant.evaluate('X', history)['status'], 'invalid')

    def test_rejects_bad_ohlc_dates_duplicates_and_nonfinite(self):
        for field, value in [('low', 102), ('high', 98), ('open', float('nan')), ('close', -1), ('volume', float('inf'))]:
            history = bars([100] * 55)
            history[3][field] = value
            with self.assertRaises(ValueError):
                quant.indicators(history)
            self.assertEqual(quant.evaluate('X', history)['status'], 'invalid')
        history = bars([100] * 55)
        history[3]['session'] = history[2]['session']
        with self.assertRaises(ValueError):
            quant.backtest(history)
        with self.assertRaises(ValueError):
            quant.backtest(list(reversed(bars([100] * 55))))


class SignalTests(unittest.TestCase):
    def test_breakout_excludes_current_high_and_has_protective_prices(self):
        history = breakout_history()[:50]
        history[-1]['high'] = 115  # An intraday wick must not move the prior-20 threshold.
        result = quant.evaluate('X', history)
        self.assertEqual(result['action'], 'ENTER')
        self.assertEqual(result['checks'][0]['value'], 101)
        self.assertLess(result['stop_loss'], result['entry_low'])
        self.assertLess(result['entry_high'], result['take_profit'])
        self.assertAlmostEqual(result['reward_risk'], 5 / 3)

    def test_no_trigger_is_wait_and_tighter_risk_is_not_relaxed(self):
        result = quant.evaluate('X', bars([100] * 60))
        self.assertEqual(result['action'], 'HOLD')
        self.assertTrue(result['reason'].startswith('WAIT:'))
        result = quant.evaluate('X', breakout_history()[:50], config={'min_reward_risk': 2})
        self.assertEqual(result['action'], 'HOLD')
        self.assertIn('reward/risk', result['reason'])

    def test_mean_reversion_entries_recoveries_and_trend_exits(self):
        falling = bars(range(140, 100, -1))
        result = quant.evaluate('X', falling, config={'strategy': 'mean_reversion'})
        self.assertEqual(result['action'], 'ENTER')
        position = {'shares': 5, 'entry_session': falling[-2]['session']}
        recovering = bars(list(range(140, 100, -1)) + [135])
        result = quant.evaluate('X', recovering, position=position, config={'strategy': 'mean_reversion'})
        self.assertEqual(result['action'], 'EXIT')
        trend_drop = bars([100] * 50 + [95])
        self.assertEqual(quant.evaluate('X', trend_drop, {'shares': 5, 'entry_session': trend_drop[-2]['session']})['action'], 'EXIT')

    def test_hold_sessions_use_new_york_entry_date_not_elapsed_hours(self):
        history = bars([100] * 70)
        entry = history[-3]['session']
        # 00:30 UTC is the preceding local New York session date.
        stamp = dt.date.fromisoformat(entry) + dt.timedelta(days=1)
        position = {'shares': 5, 'entry_at': stamp.isoformat() + 'T00:30:00+00:00'}
        result = quant.evaluate('X', history, position, config={'max_hold_sessions': 2})
        self.assertEqual(result['hold_sessions'], 2)
        self.assertEqual(result['action'], 'EXIT')
        self.assertEqual(quant.evaluate('X', history[:-1], position, config={'max_hold_sessions': 2})['action'], 'HOLD')

    def test_unknown_holding_date_is_explicit(self):
        result = quant.evaluate('X', bars([100] * 60), {'shares': 5})
        self.assertEqual(result['action'], 'HOLD')
        self.assertIsNone(result['hold_sessions'])
        self.assertIn('Entry date unavailable', result['risks'][0])

    def test_holding_time_exit_survives_insufficient_indicator_history(self):
        history = bars([100] * 15)
        result = quant.evaluate('X', history, {'shares': 5, 'entry_session': history[0]['session']})
        self.assertEqual(result['action'], 'EXIT')
        self.assertEqual(result['hold_sessions'], 14)


class BacktestTests(unittest.TestCase):
    def settings(self, **extra):
        return {**quant.DEFAULT_SETTINGS, **extra}

    def test_next_open_only_and_no_future_leakage(self):
        history = breakout_history()
        result = quant.backtest(history, settings=self.settings(fee_usd=0, slippage_bps=0))
        buy = next(t for t in result['trades'] if t['side'] == 'BUY')
        self.assertEqual(buy['signal_date'], history[49]['session'])
        self.assertEqual(buy['date'], history[50]['session'])
        self.assertEqual(buy['fill_price'], history[50]['open'])
        changed = copy.deepcopy(history)
        for b in changed[54:]:
            b.update(open=60, high=61, low=59, close=60)
        other = quant.backtest(changed, settings=self.settings(fee_usd=0, slippage_bps=0))
        self.assertEqual(result['equity_curve'][:4], other['equity_curve'][:4])
        self.assertEqual([t for t in result['trades'] if t['date'] < history[54]['session']],
                         [t for t in other['trades'] if t['date'] < history[54]['session']])
        prefix = quant.backtest(history[:54], settings=self.settings(fee_usd=0, slippage_bps=0))
        self.assertEqual(prefix['equity_curve'], result['equity_curve'][:4])

    def test_entry_gap_outside_band_is_skipped(self):
        history = breakout_history()
        history[50].update(open=112, high=113, low=104, close=105)
        result = quant.backtest(history)
        self.assertGreater(result['skipped_entries']['outside_entry_band'], 0)
        self.assertFalse(any(t['date'] == history[50]['session'] and t['side'] == 'BUY' for t in result['trades']))

    def test_stop_gap_executes_adverse_open_and_round_trip_costs(self):
        history = breakout_history()
        history[51].update(open=90, high=91, low=89, close=90)
        result = quant.backtest(history)
        buy, sell = result['trades'][:2]
        self.assertEqual(sell['date'], history[51]['session'])
        self.assertEqual(sell['reference_price'], 90)
        self.assertAlmostEqual(sell['fill_price'], 89.91)
        self.assertLess(sell['reference_price'], quant.evaluate('X', history[:50])['stop_loss'])
        expected = buy['shares'] * (sell['fill_price'] - buy['fill_price']) - buy['fee'] - sell['fee']
        self.assertAlmostEqual(sell['realized_pnl'], expected)
        self.assertEqual(result['summary']['closed_trades'], len(result['round_trips']))
        self.assertEqual(result['summary']['total_fees'], sum(t['fee'] for t in result['trades']))

    def test_same_bar_stop_and_target_uses_stop_first(self):
        history = breakout_history()
        decision = quant.evaluate('X', history[:50])
        history[50].update(low=decision['stop_loss'] - 1, high=decision['take_profit'] + 1)
        result = quant.backtest(history, settings=self.settings(fee_usd=0, slippage_bps=0))
        buy, sell = result['trades'][:2]
        self.assertEqual(buy['date'], sell['date'])
        self.assertEqual(sell['reference_price'], decision['stop_loss'])
        self.assertIn('both stop and target', sell['reason'])
        self.assertLess(sell['realized_pnl'], 0)

    def test_fees_slippage_reduce_results_and_caps_bound_entry(self):
        history = breakout_history()
        free = quant.backtest(history, settings=self.settings(fee_usd=0, slippage_bps=0))
        paid = quant.backtest(history)
        self.assertLess(paid['summary']['final_equity'], free['summary']['final_equity'])
        buy = paid['trades'][0]
        decision = quant.evaluate('X', history[:50])
        risk = buy['shares'] * (buy['fill_price'] - decision['stop_loss'] * 0.999) + 2
        self.assertLessEqual(risk, 50)
        self.assertLessEqual(buy['shares'] * buy['reference_price'], (10000 - buy['fee'] - buy['shares'] * (buy['fill_price'] - buy['reference_price'])) * 0.1)

    def test_target_requires_sell_slippage_threshold(self):
        history = bars([100] * 49 + [105] * 6)
        decision = quant.evaluate('X', history[:50])
        history[51]['high'] = decision['take_profit']
        history[52]['high'] = decision['take_profit'] / 0.999 + 0.01
        result = quant.backtest(history)
        sell = next(t for t in result['trades'] if t['side'] == 'SELL')
        self.assertEqual(sell['date'], history[52]['session'])
        self.assertAlmostEqual(sell['fill_price'], decision['take_profit'])

    def test_max_sessions_exit_at_next_open(self):
        history = bars([100] * 49 + [105] * 12)
        result = quant.backtest(history, settings=self.settings(fee_usd=0, slippage_bps=0), config={'max_hold_sessions': 2})
        buy, sell = result['trades'][:2]
        self.assertEqual(buy['date'], history[50]['session'])
        self.assertEqual(sell['date'], history[53]['session'])
        self.assertEqual(sell['signal_date'], history[52]['session'])
        self.assertIn('Maximum holding', sell['reason'])

    def test_holdout_resets_capital_positions_and_uses_past_warmup(self):
        history = bars([100] * 49 + [105] * 20)
        result = quant.backtest(history, config={'max_hold_sessions': 252})
        test = result['splits']['out_of_sample']
        self.assertEqual(test['summary']['initial_cash'], 10000)
        self.assertEqual(test['summary']['entry_count'], 0)
        self.assertEqual(test['summary']['final_equity'], 10000)
        self.assertEqual(test['summary']['open_position_value'], 0)
        self.assertLess(result['splits']['in_sample']['end'], test['start'])

    def test_no_trades_win_rate_is_missing_not_zero(self):
        result = quant.backtest(bars([100] * 60))
        self.assertEqual(result['trades'], [])
        self.assertIsNone(result['summary']['win_rate_pct'])
        self.assertEqual(result['summary']['final_equity'], 10000)
        self.assertEqual(result['summary']['exposure_pct'], 0)

    def test_risk_halt_is_permanent_after_drawdown(self):
        history = breakout_history()
        history[51].update(open=80, high=81, low=79, close=80)
        result = quant.backtest(history, config={'max_drawdown_pct': 0.1})
        self.assertTrue(result['summary']['drawdown_halt'])
        self.assertEqual(result['summary']['entry_count'], 1)
        self.assertIn('Account risk limit', result['trades'][1]['reason'])

    def test_minimum_history_and_input_limit(self):
        with self.assertRaises(ValueError):
            quant.backtest(bars([100] * 51))
        with self.assertRaises(ValueError):
            quant.backtest(bars([100] * 2501))
        with self.assertRaises(ValueError):
            quant.backtest(bars([100] * 60), config={'max_hold_sessions': 1.5})


if __name__ == '__main__':
    unittest.main()
