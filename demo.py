#!/usr/bin/env python3
# free signals: https://194-242-56-10.sslip.io/m/gh
"""Offline, synthetic walkthrough of the actual paper execution engine."""
import copy
import json

import paper_engine as paper


def run_demo():
    engine = paper.state()
    ledger = {'cash': 10000, 'initial_cash': 10000, 'positions': {},
              'trades': [], 'applied_runs': []}
    settings = {'max_position_pct': 10, 'max_exposure_pct': 60,
                'fee_usd': 1, 'slippage_bps': 10}
    start = 1800000000
    proposal = {'symbol': 'DEMO', 'action': 'ENTER', 'target_pct': 10,
                'entry_low': 99, 'entry_high': 101, 'stop_loss': 95,
                'take_profit': 112, 'reason': 'Synthetic demonstration only',
                'risks': ['Synthetic prices and scripted model responses']}
    first = {'summary': 'Scripted analyst A', 'proposals': [proposal]}
    second = copy.deepcopy(first)
    second['summary'] = 'Scripted analyst B'
    second['proposals'][0]['entry_low'] = 99.5
    for answer in [first, second]:
        paper.validate_plan(answer, ['DEMO'])
    decisions = paper.consensus(first, second, ['DEMO'], settings, engine['config'])
    disagreeing = copy.deepcopy(second)
    disagreeing['proposals'][0]['action'] = 'HOLD'
    disagreement = paper.consensus(first, disagreeing, ['DEMO'], settings, engine['config'])
    paper.install_plan(engine, decisions, 'offline-demo', ledger, start)
    steps = []

    def tick(label, explanation, price, quote_time, clock_time):
        quote = {'price': price, 'asof': paper.iso(quote_time),
                 'regular_start': start - 3600, 'regular_end': start + 3600}
        paper.tick(engine, ledger, {'DEMO': quote}, settings, clock_time)
        steps.append({'step': label, 'explanation': explanation,
                      'reference_price': price, 'cash': ledger['cash'],
                      'equity': paper.mark_equity(ledger, {'DEMO': quote}),
                      'orders': copy.deepcopy(engine['orders']),
                      'trades': copy.deepcopy(ledger['trades']),
                      'engine_status': engine['status'],
                      'trade_count': len(ledger['trades']),
                      'held_shares': ledger['positions'].get('DEMO', {}).get('shares', 0)})

    tick('Stale quote rejected',
         'The quote is 501 seconds old, beyond the 180-second limit. The order stays pending and cash is unchanged.',
         100, start - 500, start + 1)
    tick('Fresh quote triggers entry',
         'A new $100 quote falls inside the agreed range. Position and risk limits allow 9 whole shares at $100.10, plus a $1 fee.',
         100, start + 2, start + 2)
    tick('Repeated quote does not fill twice',
         'The exact same quote arrives again. Its timestamp has already been processed, so there is still only one trade.',
         100, start + 2, start + 3)
    tick('Gap below stop triggers exit',
         'The next quote gaps to $90, below the $95 stop. The engine sells at $89.91 after slippage and charges a $1 fee. A stop is not a guaranteed fill price.',
         90, start + 4, start + 4)
    return {'mode': 'OFFLINE SYNTHETIC DEMO — not a backtest or live model output',
            'analysts': [first, second], 'disagreement': disagreement,
            'initial_cash': 10000, 'settings': settings,
            'decisions': decisions, 'steps': steps,
            'trades': [{k: trade[k] for k in ['symbol', 'side', 'shares',
                       'reference_price', 'fill_price', 'fee_usd', 'realized_pnl']}
                       for trade in ledger['trades']],
            'ending_cash': ledger['cash']}


if __name__ == '__main__':
    print(json.dumps(run_demo(), ensure_ascii=False, indent=2))
