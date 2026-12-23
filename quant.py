"""Inspectable long-only daily rules and causal OHLC paper backtests.

No model, network, brokerage, or latest fundamental data is used here. Callers
must supply completed daily sessions; partial current-day bars are not signals.
"""
import datetime as dt
import math
import statistics
from zoneinfo import ZoneInfo

CATALOG = {
    'trend_breakout': {
        'name': '20-day breakout',
        'description': 'Trade an upside breakout confirmed by the 50-session trend.',
        'min_bars': 50,
        'rules': ['Enter when the close exceeds the previous 20 session highs and SMA50.',
                  'Exit when the close falls below SMA20, or at the configured holding limit (default 10 completed sessions).',
                  'Entry band: signal close ± 0.25 ATR14; stop: −2 ATR14; target: +4 ATR14.'],
    },
    'mean_reversion': {
        'name': 'RSI mean reversion',
        'description': 'Buy an oversold daily close and exit on a recovery.',
        'min_bars': 20,
        'rules': ['Enter when Wilder RSI14 is at or below 30.',
                  'Exit when RSI14 reaches 55 or the close reaches SMA20, or at the configured holding limit (default 10 completed sessions).',
                  'Entry band: signal close ± 0.25 ATR14; stop: −2 ATR14; target: +4 ATR14.'],
    },
}

DEFAULT_SETTINGS = {'initial_cash': 10000, 'fee_usd': 1, 'slippage_bps': 10,
                    'max_position_pct': 10, 'max_exposure_pct': 60}
DEFAULT_CONFIG = {'strategy': 'trend_breakout', 'max_hold_sessions': 10,
                  'risk_per_trade_pct': 0.5, 'daily_loss_pct': 2,
                  'max_drawdown_pct': 8, 'min_reward_risk': 1.5}


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _session(bar):
    value = bar.get('session')
    if value is None and _finite(bar.get('time')):
        value = dt.datetime.fromtimestamp(bar['time'], ZoneInfo('America/New_York')).date().isoformat()
    if not isinstance(value, str) or dt.date.fromisoformat(value).isoformat() != value:
        raise ValueError('Every daily bar needs a valid session date')
    return value


def validate_bars(bars):
    """Reject ambiguous chronology and malformed OHLC; never silently fabricate data."""
    if not isinstance(bars, (list, tuple)) or len(bars) > 2500:
        raise ValueError('Supply at most 2,500 completed daily bars')
    previous = None
    for bar in bars:
        if not isinstance(bar, dict):
            raise ValueError('Every daily bar must be an object')
        session = _session(bar)
        if previous is not None and session <= previous:
            raise ValueError('Daily bars must have unique, increasing session dates')
        previous = session
        if any(not _finite(bar.get(k)) or bar[k] <= 0 for k in ('open', 'high', 'low', 'close')):
            raise ValueError('Daily OHLC prices must be finite and positive')
        if bar['high'] < max(bar['open'], bar['close'], bar['low']) or bar['low'] > min(bar['open'], bar['close']):
            raise ValueError('Daily high/low values are inconsistent')
        if 'volume' in bar and (not _finite(bar['volume']) or bar['volume'] < 0):
            raise ValueError('Daily volume must be finite and non-negative')
    return bars


def _indicators(bars):
    closes = [b['close'] for b in bars]
    result = {'status': 'ok' if len(bars) >= 50 else ('partial' if bars else 'no_data'),
              'bars': len(bars), 'signal_date': _session(bars[-1]) if bars else None,
              'sma20': None, 'sma50': None, 'rsi14': None, 'atr14': None,
              'realized_vol20_pct': None,
              'lookback': {'sma20': 20, 'sma50': 50, 'rsi14': 15, 'atr14': 14, 'realized_vol20_pct': 21},
              'volatility_definition': 'Sample standard deviation of 20 daily simple returns, in percent; not annualized'}
    for size in (20, 50):
        if len(closes) >= size:
            result['sma' + str(size)] = sum(closes[-size:]) / size
    if len(closes) >= 15:
        changes = [b - a for a, b in zip(closes, closes[1:])]
        gain = sum(max(x, 0) for x in changes[:14]) / 14
        loss = sum(max(-x, 0) for x in changes[:14]) / 14
        for change in changes[14:]:
            gain = (gain * 13 + max(change, 0)) / 14
            loss = (loss * 13 + max(-change, 0)) / 14
        result['rsi14'] = 50.0 if gain == loss == 0 else (100.0 if loss == 0 else 100 - 100 / (1 + gain / loss))
    if len(bars) >= 14:
        ranges = [max(b['high'] - b['low'], abs(b['high'] - closes[i - 1]), abs(b['low'] - closes[i - 1]))
                  if i else b['high'] - b['low'] for i, b in enumerate(bars)]
        atr = sum(ranges[:14]) / 14
        for value in ranges[14:]:
            atr = (atr * 13 + value) / 14
        result['atr14'] = atr
    if len(closes) >= 21:
        returns = [b / a - 1 for a, b in zip(closes[-21:], closes[-20:])]
        if not all(_finite(value) for value in returns):
            raise ValueError('Daily prices exceed the supported numerical range')
        result['realized_vol20_pct'] = statistics.stdev(returns) * 100
    if any(value is not None and not _finite(value) for key, value in result.items()
           if key in ('sma20', 'sma50', 'rsi14', 'atr14', 'realized_vol20_pct')):
        raise ValueError('Daily prices exceed the supported numerical range')
    return result


def indicators(bars):
    validate_bars(bars)
    return _indicators(bars)


def _options(settings, config, strategy=None):
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    config = {**DEFAULT_CONFIG, **(config or {})}
    if strategy is not None:
        config['strategy'] = strategy
    if config['strategy'] not in CATALOG:
        raise ValueError('Unknown daily strategy')
    for key, low, high in [('initial_cash', 100, 10000000), ('fee_usd', 0, 100), ('slippage_bps', 0, 500),
                           ('max_position_pct', 1, 100), ('max_exposure_pct', 1, 100)]:
        if not _finite(settings[key]) or not low <= settings[key] <= high:
            raise ValueError('Invalid backtest setting: ' + key)
    if settings['max_position_pct'] > settings['max_exposure_pct']:
        raise ValueError('Position limit cannot exceed total exposure limit')
    for key, low, high in [('max_hold_sessions', 1, 252), ('risk_per_trade_pct', 0.01, 100),
                           ('daily_loss_pct', 0.01, 100), ('max_drawdown_pct', 0.01, 100), ('min_reward_risk', 0.1, 100)]:
        if not _finite(config[key]) or not low <= config[key] <= high:
            raise ValueError('Invalid backtest risk setting: ' + key)
    if int(config['max_hold_sessions']) != config['max_hold_sessions']:
        raise ValueError('Maximum holding sessions must be an integer')
    return settings, config


def _holding_sessions(position, bars):
    entry = position.get('entry_session')
    if entry is None and position.get('entry_at'):
        try:
            stamp = dt.datetime.fromisoformat(position['entry_at'].replace('Z', '+00:00'))
            if stamp.tzinfo is None:
                return None
            entry = stamp.astimezone(ZoneInfo('America/New_York')).date().isoformat()
        except (ValueError, TypeError):
            return None
    try:
        if dt.date.fromisoformat(entry).isoformat() != entry:
            return None
    except (ValueError, TypeError):
        return None
    # If the history starts after entry, the count is a lower bound, not a fake
    # exact duration. Older positions cannot stay open beyond a visible limit.
    return sum(_session(bar) > entry for bar in bars)


def _evaluate(symbol, bars, position, settings, config):
    strategy = config['strategy']
    values = _indicators(bars)
    decision = {'symbol': symbol, 'action': 'HOLD', 'status': 'ok', 'target_pct': 0,
                'entry_low': 0, 'entry_high': 0, 'stop_loss': 0, 'take_profit': 0,
                'reason': '', 'risks': [], 'signal_date': values['signal_date'],
                'strategy': strategy, 'indicators': values, 'checks': [],
                'max_hold_sessions': config['max_hold_sessions'], 'hold_sessions': None}
    minimum = CATALOG[strategy]['min_bars']
    held = bool(position and position.get('shares', 0) > 0)
    if held:
        duration = _holding_sessions(position, bars)
        decision['hold_sessions'] = duration
        if duration is None:
            decision['risks'].append('Entry date unavailable: holding-session limit cannot be determined')
        decision['checks'].append({'label': 'Maximum holding sessions reached', 'passed': duration is not None and duration >= config['max_hold_sessions'], 'value': duration})
        if duration is not None and duration >= config['max_hold_sessions']:
            decision.update(action='EXIT', reason=f'Maximum holding period reached: {duration} completed sessions after entry')
            return decision
    if len(bars) < minimum:
        decision.update(status='no_data', reason=f'NO_DATA: {minimum} completed sessions required; received {len(bars)}')
        return decision
    close = bars[-1]['close']
    if held:
        if strategy == 'trend_breakout':
            exit_now = close < values['sma20']
            decision['checks'].append({'label': 'Close below SMA20', 'passed': exit_now, 'value': close - values['sma20']})
            reason = 'Daily close fell below SMA20'
        else:
            rsi_exit = values['rsi14'] >= 55
            mean_exit = close >= values['sma20']
            decision['checks'].extend([{'label': 'RSI14 at least 55', 'passed': rsi_exit, 'value': values['rsi14']},
                                       {'label': 'Close at or above SMA20', 'passed': mean_exit, 'value': close - values['sma20']}])
            exit_now = rsi_exit or mean_exit
            reason = 'RSI14 recovery threshold reached' if rsi_exit else 'Daily close recovered to SMA20'
        decision.update(action='EXIT' if exit_now else 'HOLD', reason=reason if exit_now else 'Position held: no strategy exit condition reached; protective levels remain active')
        return decision
    if strategy == 'trend_breakout':
        previous_high = max(b['high'] for b in bars[-21:-1])
        breakout = close > previous_high
        trend = close > values['sma50']
        decision['checks'].extend([{'label': 'Close above previous 20-session high', 'passed': breakout, 'value': previous_high},
                                   {'label': 'Close above SMA50', 'passed': trend, 'value': values['sma50']}])
        entry = breakout and trend
        reason = 'Daily close broke above the previous 20-session high and SMA50'
        wait = 'WAIT: close must exceed the previous 20-session high and SMA50'
    else:
        entry = values['rsi14'] <= 30
        decision['checks'].append({'label': 'RSI14 at or below 30', 'passed': entry, 'value': values['rsi14']})
        reason = 'Daily RSI14 reached the oversold entry threshold'
        wait = 'WAIT: RSI14 must fall to 30 or below'
    if not entry:
        decision['reason'] = wait
        return decision
    atr = values['atr14']
    low, high, stop, target = close - 0.25 * atr, close + 0.25 * atr, close - 2 * atr, close + 4 * atr
    rr = (target - high) / (high - stop) if high > stop else 0
    valid = atr > 0 and 0 < stop < low <= high < target and rr >= config['min_reward_risk']
    decision['checks'].append({'label': 'Protective prices and minimum reward/risk valid', 'passed': valid, 'value': rr})
    if not valid:
        decision['reason'] = 'Signal present, but protective prices or minimum reward/risk prevent entry'
        return decision
    decision.update(action='ENTER', entry_low=low, entry_high=high, stop_loss=stop, take_profit=target,
                    target_pct=settings['max_position_pct'], reward_risk=rr, reason=reason)
    return decision


def evaluate(symbol, bars, position=None, settings=None, config=None):
    settings, config = _options(settings, config)
    try:
        validate_bars(bars)
        return _evaluate(symbol, bars, position, settings, config)
    except (ValueError, TypeError, OverflowError) as exc:
        return {'symbol': symbol, 'action': 'HOLD', 'status': 'invalid', 'target_pct': 0,
                'entry_low': 0, 'entry_high': 0, 'stop_loss': 0, 'take_profit': 0,
                'reason': 'NO_DATA: ' + str(exc), 'risks': ['Invalid daily history'],
                'strategy': config['strategy'], 'signal_date': None, 'indicators': {},
                'checks': [], 'max_hold_sessions': config['max_hold_sessions'], 'hold_sessions': None}


def _size(cash, reference, fill, stop, settings, config):
    fee = settings['fee_usd']
    slip = settings['slippage_bps'] / 10000
    risk = fill - stop * (1 - slip)
    budget = min(cash * settings['max_position_pct'] / 100, cash * settings['max_exposure_pct'] / 100, max(0, cash - fee))
    if risk <= 0:
        return 0
    shares = max(0, min(math.floor(budget / fill), math.floor(max(0, cash * config['risk_per_trade_pct'] / 100 - 2 * fee) / risk)))
    # Solve the post-fee/execution-slippage exposure constraint directly. A
    # per-share decrement loop can become enormous for very low-priced data.
    cap = min(settings['max_position_pct'], settings['max_exposure_pct']) / 100
    cap_shares = math.floor(max(0, cap * (cash - fee)) / (reference + cap * (fill - reference)))
    return min(shares, cap_shares)


def _simulate(bars, start, end, strategy, settings, config, symbol):
    cash = float(settings['initial_cash'])
    position = None
    fills, round_trips, curve = [], [], []
    fee = settings['fee_usd']
    slip = settings['slippage_bps'] / 10000
    peak, previous_equity = cash, cash
    max_drawdown = total_fees = exposure_sessions = entry_count = 0
    drawdown_halt = False
    skipped_entries = {'outside_entry_band': 0, 'risk_or_cash_limit': 0, 'risk_halt': 0}
    pending = _evaluate(symbol, bars[:start], None, settings, config)

    def sell(reference, bar, reason, signal_date=None):
        nonlocal cash, position, total_fees
        fill = reference * (1 - slip)
        shares = position['shares']
        pnl = shares * (fill - position['entry_price']) - fee - position['entry_fee']
        cash += shares * fill - fee
        total_fees += fee
        fills.append({'date': _session(bar), 'side': 'SELL', 'shares': shares, 'fill_price': fill,
                      'reference_price': reference, 'fee': fee, 'reason': reason, 'realized_pnl': pnl,
                      'signal_date': signal_date})
        round_trips.append({'entry_date': position['entry_session'], 'exit_date': _session(bar),
                            'shares': shares, 'entry_price': position['entry_price'], 'exit_price': fill,
                            'realized_pnl': pnl, 'fees': position['entry_fee'] + fee, 'exit_reason': reason})
        position = None

    def risk_state(equity, baseline):
        nonlocal peak, max_drawdown, drawdown_halt
        peak = max(peak, equity)
        drawdown = 100 * (1 - equity / peak)
        max_drawdown = max(max_drawdown, drawdown)
        if drawdown >= config['max_drawdown_pct']:
            drawdown_halt = True
        daily_halt = 100 * (1 - equity / baseline) >= config['daily_loss_pct'] if baseline else False
        return daily_halt or drawdown_halt

    for i in range(start, end):
        bar = bars[i]
        date = _session(bar)
        was_exposed = position is not None
        opening_equity = cash + (position['shares'] * bar['open'] if position else 0)
        blocked = risk_state(opening_equity, previous_equity)
        if position:
            if blocked or pending.get('risk_exit'):
                sell(bar['open'], bar, 'Account risk limit; next available open', pending.get('signal_date'))
            elif bar['open'] <= position['stop_loss']:
                sell(bar['open'], bar, 'Stop gap: executed at adverse opening price')
            elif bar['open'] * (1 - slip) >= position['take_profit']:
                sell(bar['open'], bar, 'Take-profit opening gap')
            elif pending['action'] == 'EXIT':
                sell(bar['open'], bar, pending['reason'], pending['signal_date'])
        elif pending['action'] == 'ENTER':
            fill = bar['open'] * (1 + slip)
            if blocked:
                skipped_entries['risk_halt'] += 1
            elif not pending['entry_low'] <= bar['open'] <= pending['entry_high'] or fill > pending['entry_high']:
                skipped_entries['outside_entry_band'] += 1
            else:
                shares = _size(cash, bar['open'], fill, pending['stop_loss'], settings, config)
                if shares:
                    position = {'shares': shares, 'entry_price': fill, 'entry_fee': fee, 'entry_session': date,
                                'stop_loss': pending['stop_loss'], 'take_profit': pending['take_profit']}
                    cash -= shares * fill + fee
                    total_fees += fee
                    entry_count += 1
                    was_exposed = True
                    fills.append({'date': date, 'side': 'BUY', 'shares': shares, 'fill_price': fill,
                                  'reference_price': bar['open'], 'fee': fee, 'reason': pending['reason'],
                                  'realized_pnl': None, 'signal_date': pending['signal_date']})
                else:
                    skipped_entries['risk_or_cash_limit'] += 1
        if position:
            # Daily bars do not reveal the intraday path: choose the adverse
            # outcome if both levels are crossed, including on an entry day.
            target_reference = position['take_profit'] / (1 - slip)
            if bar['low'] <= position['stop_loss']:
                reason = 'Stop first: both stop and target touched' if bar['high'] >= target_reference else 'Protective stop touched'
                sell(position['stop_loss'], bar, reason)
            elif bar['high'] >= target_reference:
                sell(target_reference, bar, 'Take-profit touched after sell slippage')
        closing_equity = cash + (position['shares'] * bar['close'] if position else 0)
        halted_at_close = risk_state(closing_equity, previous_equity)
        exposure_sessions += int(was_exposed)
        curve.append({'date': date, 'equity': round(closing_equity, 6)})
        pending = _evaluate(symbol, bars[:i + 1], position, settings, config)
        if halted_at_close and position:
            pending.update(action='EXIT', risk_exit=True, reason='Account risk limit detected at close')
        previous_equity = closing_equity
    final_equity = curve[-1]['equity'] if curve else cash
    summary = {'initial_cash': settings['initial_cash'], 'final_equity': final_equity,
               'total_return_pct': 100 * (final_equity / settings['initial_cash'] - 1),
               'max_drawdown_pct': max_drawdown, 'closed_trades': len(round_trips),
               'win_rate_pct': 100 * sum(t['realized_pnl'] > 0 for t in round_trips) / len(round_trips) if round_trips else None,
               'total_fees': total_fees, 'exposure_pct': 100 * exposure_sessions / max(1, end - start),
               'entry_count': entry_count, 'open_position_value': position['shares'] * bars[end - 1]['close'] if position else 0,
               'drawdown_halt': drawdown_halt}
    return {'summary': summary, 'trades': fills, 'round_trips': round_trips, 'equity_curve': curve,
            'open_position': position, 'skipped_entries': skipped_entries}


def _benchmark(bars, start, end, settings):
    initial = settings['initial_cash']
    fill = bars[start]['open'] * (1 + settings['slippage_bps'] / 10000)
    shares = max(0, math.floor((initial - settings['fee_usd']) / fill))
    fee = settings['fee_usd'] if shares else 0
    cash = initial - shares * fill - fee
    curve = [{'date': _session(b), 'equity': round(cash + shares * b['close'], 6)} for b in bars[start:end]]
    final = curve[-1]['equity']
    return {'total_return_pct': 100 * (final / initial - 1), 'final_equity': final,
            'equity_curve': curve, 'total_fees': fee, 'shares': shares,
            'description': 'Buy and hold with all available cash at the first tested open, same entry fee/slippage; marked at final close. Exposure differs from the capped strategy.'}


def backtest(bars, strategy='trend_breakout', settings=None, config=None, symbol='SYMBOL'):
    """Fixed rules; signal at prior close, one eligible next-open entry attempt.

    Chronological 70/30 segments restart cash and positions independently. All
    earlier bars may warm indicators; no parameter fitting occurs in either.
    """
    validate_bars(bars)
    settings, config = _options(settings, config, strategy)
    start = CATALOG[strategy]['min_bars']
    if len(bars) < start + 2:
        raise ValueError(f'At least {start + 2} completed daily bars are required for this backtest')
    end = len(bars)
    split = max(start + 1, min(end - 1, start + int((end - start) * 0.7)))
    result = _simulate(bars, start, end, strategy, settings, config, symbol)
    result.update(symbol=symbol, strategy=strategy, strategy_name=CATALOG[strategy]['name'],
                  benchmark=_benchmark(bars, start, end, settings),
                  data={'start': _session(bars[0]), 'end': _session(bars[-1]), 'bars': len(bars),
                        'first_trade_session': _session(bars[start]), 'last_session': _session(bars[-1])},
                  splits={name: {'start': _session(bars[a]), 'end': _session(bars[b - 1]),
                                  'summary': _simulate(bars, a, b, strategy, settings, config, symbol)['summary']}
                          for name, a, b in [('in_sample', start, split), ('out_of_sample', split, end)]},
                  settings={k: settings[k] for k in DEFAULT_SETTINGS},
                  config={k: config[k] for k in DEFAULT_CONFIG},
                  assumptions=[
                      'Experimental fixed rules, not a profitability claim. No parameter optimization or model calls.',
                      'Only supplied completed daily sessions are used. Signals use data available at the preceding close and execute no earlier than the next session open.',
                      'A new entry receives one next-open attempt within signal close ±0.25 ATR14; opening gaps outside the band or slippage above its upper edge are skipped. Live quote monitoring can enter later in its order window, so fills will differ.',
                      'Long-only, whole shares, no pyramiding; cash, position, exposure and per-trade stop-risk caps include commissions and entry/exit slippage.',
                      'Stops are 2 ATR14 and targets 4 ATR14 from the signal close. Opening gaps execute at the opening price; targets require the sell fill after slippage to reach the target. A bar touching both protective levels exits at the stop first.',
                      'Maximum holding sessions count completed sessions after the entry date; a close-based exit fills at the following open.',
                      'Account daily loss and peak drawdown are checked at opens and closes. A close breach exits at the next open; intraday portfolio risk and price paths cannot be reconstructed from daily bars.',
                      'Open positions remain marked at the final close; no invented final liquidation. Win rate uses only fully closed round trips and includes both fees.',
                      'Buy-and-hold uses the same tested dates, whole shares and entry costs, but invests all available cash; exposure differs from the risk-capped strategy.',
                      'The chronological 70/30 summaries restart cash and positions separately; previous prices warm indicators. The fixed strategy is unchanged in the later holdout.',
                      'No dividends, interest, taxes, borrow costs, SEC data or AI opinions. Corporate-action treatment follows the supplied vendor bars and is not independently reconstructed.',
                  ])
    return result
