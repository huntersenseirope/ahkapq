// free signals: https://194-242-56-10.sslip.io/m/gh
'use strict';
const $ = id => document.getElementById(id);
const i18n = window.SDI18n;
const t = (key, values) => i18n.t(key, values);
const money = value => new Intl.NumberFormat(i18n.locale, {style: 'currency', currency: 'USD'}).format(value);
const number = (value, digits = 0) => new Intl.NumberFormat(i18n.locale, {minimumFractionDigits: digits, maximumFractionDigits: digits}).format(value);
let demo, current = 0, loadError = '';

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function renderStep() {
  if (!demo) return;
  const step = demo.steps[current];
  $('demo-counter').textContent = t('STEP {current} OF {total}', {current: number(current + 1), total: number(demo.steps.length)});
  $('demo-title').textContent = t(step.step);
  $('demo-explanation').textContent = t(step.explanation);
  $('demo-engine').textContent = t('Reference price: {price} · {status}', {price: money(step.reference_price), status: i18n.systemText(step.engine_status)});
  $('demo-back').disabled = current === 0;
  $('demo-next').disabled = current === demo.steps.length - 1;
  $('demo-reset').disabled = false;
  $('demo-steps').querySelectorAll('button').forEach((button, index) => {
    button.setAttribute('aria-current', index === current ? 'step' : 'false');
  });
  $('demo-metrics').replaceChildren(...[
    ['Paper equity', money(step.equity)],
    ['Paper cash', money(step.cash)],
    ['Shares held / fills', `${number(step.held_shares)} / ${number(step.trade_count)}`],
  ].map(([label, value]) => {
    const card = element('article');
    card.append(element('span', t(label)), element('strong', value));
    return card;
  }));
  const container = $('demo-trades');
  container.replaceChildren();
  if (!step.trades.length) {
    container.append(element('p', t('No fills yet. The entry order remains pending.'), 'muted'));
    return;
  }
  const table = element('table'), header = element('tr');
  for (const label of ['Side', 'Symbol', 'Shares', 'Reference', 'Fill', 'Fee', 'Reason']) {
    const cell = element('th', t(label)); cell.scope = 'col'; header.append(cell);
  }
  const head = element('thead'); head.append(header); table.append(head);
  const body = element('tbody');
  for (const trade of step.trades) {
    const row = element('tr');
    for (const value of [t(trade.side), trade.symbol, number(trade.shares), money(trade.reference_price), money(trade.fill_price), money(trade.fee_usd), i18n.systemText(trade.reason || '')]) row.append(element('td', value));
    body.append(row);
  }
  table.append(body);
  const wrap = element('div', undefined, 'table-wrap'); wrap.append(table); container.append(wrap);
  if (current === demo.steps.length - 1) container.append(element('p', t('Ending cash: {cash}. Realized P&L including both fees: {pnl}. This scripted loss illustrates gap risk.', {cash: money(demo.ending_cash), pnl: money(demo.ending_cash - demo.initial_cash)}), 'hint'));
}

function renderDemo() {
  i18n.applyStatic();
  if (!demo) {
    $('demo-title').textContent = t(loadError ? 'Demo unavailable' : 'Loading the offline engine…');
    $('demo-error').textContent = i18n.systemText(loadError);
    $('demo-error').hidden = !loadError;
    return;
  }
  $('demo-analysts').replaceChildren(...demo.analysts.map((answer, index) => {
    const card = element('article', undefined, 'card');
    const p = answer.proposals[0];
    card.append(element('h3', t('Scripted analyst {analyst}', {analyst: index === 0 ? 'A' : 'B'})),
      element('p', t('ENTER DEMO · {allocation}% target allocation', {allocation: number(p.target_pct)})),
      element('p', t('Entry {low}–{high}', {low: money(p.entry_low), high: money(p.entry_high)})),
      element('small', t('Stop {stop} · Target {target}', {stop: money(p.stop_loss), target: money(p.take_profit)})));
    return card;
  }));
  const decision = demo.decisions[0];
  $('demo-consensus').textContent = t('ENTER · Overlap {low}–{high} · Planned reward/risk {ratio} · Subject to position and risk limits.', {low: money(decision.entry_low), high: money(decision.entry_high), ratio: number(decision.reward_risk, 2)});
  $('demo-disagreement').textContent = t('A proposes ENTER and B proposes HOLD → {action}. {reason}. No order is installed for a HOLD decision.', {action: t(demo.disagreement[0].action), reason: i18n.systemText(demo.disagreement[0].reason)});
  $('demo-steps').replaceChildren(...demo.steps.map((step, index) => {
    const item = element('li'), button = element('button', `${number(index + 1)}. ${t(step.step)}`);
    button.onclick = () => { current = index; renderStep(); };
    item.append(button); return item;
  }));
  renderStep();
}

$('demo-back').onclick = () => { current = Math.max(0, current - 1); renderStep(); };
$('demo-next').onclick = () => { if (demo) { current = Math.min(demo.steps.length - 1, current + 1); renderStep(); } };
$('demo-reset').onclick = () => { current = 0; renderStep(); };
// A language switch only renders the existing fixture and selected step again.
// It neither calls the endpoint again nor advances or resets the demonstration.
i18n.onChange(renderDemo);
renderDemo();

async function load() {
  try {
    const response = await fetch('/api/demo');
    if (!response.ok) throw Error('The offline demo could not load. Refresh the page to try again.');
    demo = await response.json();
  } catch {
    loadError = 'The offline demo could not load. Refresh the page to try again.';
  }
  renderDemo();
}
load();
