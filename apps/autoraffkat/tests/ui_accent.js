'use strict';

/* Järjestelmän korostusvärin mittari: lataa accent.js:n sellaisenaan ja kertoo
   johdetut arvot JSONina. Väitteet ovat test_selkea.py:ssä.
   Käyttö: node ui_accent.js <static-hakemisto> <teeman arvot JSONina> */

const fs = require('fs');
const path = require('path');
const vm = require('vm');

(async () => {
  const themes = JSON.parse(process.argv[3]);
  const listeners = {};
  const inline = new Map();
  let events = 0;
  let theme = 'light';
  let answer = '#ffcc00';
  const root = {
    dataset: { get theme() { return theme; } },
    style: {
      setProperty: (name, value) => inline.set(name, value),
      removeProperty: (name) => inline.delete(name),
    },
  };
  const window = {
    addEventListener: (name, fn) => { listeners[name] = fn; },
    pywebview: { api: { system_accent: async () => answer } },
  };
  const document = {
    documentElement: root,
    addEventListener: (name, fn) => { listeners[name] = fn; },
    dispatchEvent: (e) => { events += 1; if (listeners[e.type]) listeners[e.type](e); },
  };
  const ctx = vm.createContext({
    window, document, Math, Map, Number, String, Promise, Object,
    Event: class { constructor(type) { this.type = type; } },
    getComputedStyle: () => ({
      getPropertyValue: (name) => inline.get(name) || themes[theme][name] || '',
    }),
  });
  vm.runInContext(fs.readFileSync(path.join(process.argv[2], 'accent.js'), 'utf8')
    + '\nthis.api = { accentTokens };', ctx);
  const { accentTokens } = ctx.api;
  const out = { derived: {} };
  const accents = ['#007aff', '#953d96', '#f74f9e', '#e0383e', '#f7821b', '#ffc600', '#62ba46', '#989898'];
  for (const name of ['light', 'dark']) {
    const read = (token) => themes[name][token];
    out.derived[name] = Object.fromEntries(
      accents.concat(themes[name]['--accent']).map((a) => [a, Object.fromEntries(accentTokens(a, read))]));
  }
  out.garbage = accentTokens('red', (token) => themes.light[token]);

  const settle = () => new Promise((resolve) => { setImmediate(resolve); });
  await settle();
  out.light = Object.fromEntries(inline);
  out.eventsAfterFirst = events;
  listeners.focus(); await settle();
  out.eventsAfterSame = events;
  theme = 'dark';
  document.dispatchEvent({ type: 'selkea-theme' });
  out.dark = Object.fromEntries(inline);
  answer = null;
  listeners.focus(); await settle();
  out.cleared = Object.fromEntries(inline);
  console.log(JSON.stringify(out));
})().catch((err) => { console.error(err && err.stack || err); process.exit(1); });
