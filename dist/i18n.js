'use strict';
// Interface-only localization: never rewrite form values, saved reports or API data.
(() => {
  const storageKey = 'signaldesk.language';
  const dictionary = Object.create(null), patterns = [], listeners = new Set();
  let language = 'en';
  try { if (localStorage.getItem(storageKey) === 'zh') language = 'zh'; } catch (_) { /* Private storage may be unavailable. */ }
  const interpolate = (text, values = {}) => String(text).replace(/\{(\w+)\}/g, (token, key) => Object.hasOwn(values, key) ? String(values[key]) : token);
  const t = (key, values) => interpolate(language === 'zh' && Object.hasOwn(dictionary, key) ? dictionary[key] : key, values);
  const regexEscape = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  function registerPatterns(entries) {
    for (const entry of entries) {
      const names = [], chunks = []; let end = 0;
      for (const match of entry.en.matchAll(/\{(\w+)\}/g)) {
        chunks.push(regexEscape(entry.en.slice(end, match.index)), '(.*?)');
        names.push(match[1]); end = match.index + match[0].length;
      }
      chunks.push(regexEscape(entry.en.slice(end)));
      patterns.push({match: new RegExp('^' + chunks.join('') + '$', 's'), names, translation: entry.zh});
    }
  }
  function systemText(value) {
    const text = String(value ?? '');
    if (language !== 'zh') return text;
    if (Object.hasOwn(dictionary, text)) return dictionary[text];
    for (const pattern of patterns) {
      const match = pattern.match.exec(text);
      if (match) return interpolate(pattern.translation, Object.fromEntries(pattern.names.map((name, index) => [name, ['reason','error','detail','stage','status'].includes(name) && Object.hasOwn(dictionary, match[index + 1]) ? dictionary[match[index + 1]] : match[index + 1]])));
    }
    return text; // Unknown provider errors and source text retain their original meaning.
  }
  function applyStatic(root = document) {
    for (const node of root.querySelectorAll('[data-i18n]')) node.textContent = t(node.dataset.i18n);
    for (const attribute of ['placeholder', 'title', 'aria-label']) {
      for (const node of root.querySelectorAll('[data-i18n-' + attribute + ']')) node.setAttribute(attribute, t(node.getAttribute('data-i18n-' + attribute)));
    }
    document.documentElement.lang = language === 'zh' ? 'zh-CN' : 'en-AU';
    for (const button of document.querySelectorAll('[data-language-toggle]')) {
      button.textContent = language === 'zh' ? 'English' : '中文';
      button.lang = language === 'zh' ? 'en' : 'zh-CN';
      button.setAttribute('aria-label', language === 'zh' ? 'Switch interface to English' : '切换界面为中文');
      button.title = language === 'zh' ? 'Switch interface to English' : '切换界面为中文';
    }
  }
  function setLanguage(next) {
    if (!['en', 'zh'].includes(next) || next === language) return;
    language = next;
    try { localStorage.setItem(storageKey, language); } catch (_) { /* Still works for this window. */ }
    applyStatic();
    for (const listener of listeners) listener(language);
  }
  window.SDI18n = {
    get language() { return language; },
    get locale() { return language === 'zh' ? 'zh-CN' : 'en-AU'; },
    t, systemText, applyStatic, setLanguage, registerPatterns,
    register: entries => Object.assign(dictionary, entries),
    onChange: listener => { listeners.add(listener); return () => listeners.delete(listener); },
  };
  document.addEventListener('click', event => {
    if (event.target.closest('[data-language-toggle]')) setLanguage(language === 'en' ? 'zh' : 'en');
  });
})();
