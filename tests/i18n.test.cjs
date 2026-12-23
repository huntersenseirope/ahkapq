const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.join(__dirname, '..');

function runtime(saved = null, blocked = false) {
  const store = new Map(saved ? [['signaldesk.language', saved]] : []);
  const label = {dataset: {i18n: 'Trading'}, textContent: 'Trading'};
  const draft = {value: 'My unchanged draft / 原始内容'};
  const toggle = {attributes: {}, setAttribute(key, value) { this.attributes[key] = value; }};
  const doc = {documentElement: {}, querySelectorAll(selector) {
    if (selector === '[data-i18n]') return [label];
    if (selector === '[data-language-toggle]') return [toggle];
    return [];
  }, addEventListener() {}};
  const context = vm.createContext({window: {}, document: doc, localStorage: {
    getItem(key) { if (blocked) throw Error('blocked'); return store.get(key) ?? null; },
    setItem(key, value) { if (blocked) throw Error('blocked'); store.set(key, value); },
  }});
  vm.runInContext(fs.readFileSync(path.join(root, 'dist/i18n.js'), 'utf8'), context);
  return {api: context.window.SDI18n, context, store, label, draft, toggle, doc};
}

test('language persists independently of account data and restores on restart', () => {
  const r = runtime(); r.api.register({Trading: '交易'});
  let notifications = 0; r.api.onChange(() => notifications++);
  r.api.setLanguage('zh');
  assert.equal(r.label.textContent, '交易');
  assert.equal(r.doc.documentElement.lang, 'zh-CN');
  assert.equal(r.toggle.textContent, 'English');
  assert.equal(r.draft.value, 'My unchanged draft / 原始内容');
  assert.equal(runtime(r.store.get('signaldesk.language')).api.language, 'zh');
  r.api.setLanguage('zh'); r.api.setLanguage('xx');
  assert.equal(notifications, 1);
  r.api.setLanguage('en');
  assert.equal(r.label.textContent, 'Trading');
  assert.equal(r.toggle.textContent, '中文');
});

test('blocked or invalid local storage does not prevent toggling', () => {
  assert.equal(runtime('garbage').api.language, 'en');
  const r = runtime(null, true); r.api.setLanguage('zh');
  assert.equal(r.api.language, 'zh');
});

test('interpolation preserves literal dollar syntax and never recursively replaces user text', () => {
  const {api} = runtime('zh'); api.register({'Saved {name}': '已保存 {name}'});
  assert.equal(api.t('Saved {name}', {name: '$& <script> {other}'}), '已保存 $& <script> {other}');
  assert.equal(api.t('Saved {name}'), '已保存 {name}');
});

test('system messages match anchored templates, preserve identifiers and map only known reasons', () => {
  const {api} = runtime('zh'); api.register({Paused: '已暂停', HOLD: '观望'});
  api.registerPatterns([{en: 'Paper SELL {symbol}: {reason}', zh: '模拟卖出 {symbol}：{reason}'}]);
  assert.equal(api.systemText('Paper SELL HOLD: Paused'), '模拟卖出 HOLD：已暂停');
  assert.equal(api.systemText('Paper SELL NVDA: provider says $& <tag>'), '模拟卖出 NVDA：provider says $& <tag>');
  const unknown = 'Quoted text: Paper SELL NVDA: Paused';
  assert.equal(api.systemText(unknown), unknown);
  api.setLanguage('en'); assert.equal(api.systemText('Paper SELL NVDA: Paused'), 'Paper SELL NVDA: Paused');
});

test('pattern punctuation is literal, not regular expression syntax', () => {
  const {api} = runtime('zh'); api.registerPatterns([{en: 'Price (USD) [{symbol}]: {price}.', zh: '{symbol} 价格：{price}。'}]);
  assert.equal(api.systemText('Price (USD) [NVDA]: 12.50.'), 'NVDA 价格：12.50。');
  assert.equal(api.systemText('Price USD [NVDA]: 12.50x'), 'Price USD [NVDA]: 12.50x');
});

test('all marked workspace and demo labels have Chinese translations', () => {
  const r = runtime('zh');
  for (const name of ['workspace','reports','controls','demo']) vm.runInContext(fs.readFileSync(path.join(root, `dist/i18n-${name}.js`), 'utf8'), r.context);
  const decode = text => text.replace(/&quot;/g, '"').replace(/&#x27;|&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
  for (const file of ['index.html', 'demo.html']) {
    const html = fs.readFileSync(path.join(root, 'dist', file), 'utf8');
    for (const match of html.matchAll(/data-i18n(?:-placeholder|-aria-label|-title)?="([^"]+)"/g)) {
      const key = decode(match[1]);
      assert.notEqual(r.api.t(key), key, `${file}: missing translation for ${key}`);
    }
  }
});
