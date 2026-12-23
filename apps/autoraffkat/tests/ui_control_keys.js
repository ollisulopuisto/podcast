'use strict';

/* Kenen näppäin: kohdistetun säätimen vai sovelluksen. Lataa shortcuts.js:n
   sellaisenaan. Väitteet ovat test_control_keys.py:ssä. */

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ctx = vm.createContext({ navigator: { platform: 'MacIntel' }, T: (k) => k });
vm.runInContext(fs.readFileSync(path.join(process.argv[2], 'shortcuts.js'), 'utf8')
  + '\nthis.api = { findShortcutIn };', ctx);
const app = fs.readFileSync(path.join(process.argv[2], 'app.js'), 'utf8');
const start = app.indexOf('const SHORTCUTS = [');
vm.runInContext(app.slice(start, app.indexOf('\n];', start) + 3) + '\nthis.rows = SHORTCUTS;', ctx);

const el = (tagName, type, visible = true) => ({ tagName, type, matches: (s) => s === ':focus-visible' && visible });
const press = (key, target, extra = {}) => {
  const hit = ctx.api.findShortcutIn(ctx.rows, { key, target, ...extra }, 'page');
  return hit && hit.id;
};
const body = el('BODY');
const slider = el('INPUT', 'range', false);
const tab = el('INPUT', 'radio', false);
console.log(JSON.stringify({
  page: ['ArrowUp', 'ArrowDown', '[', ']', 'ArrowLeft', ' '].map((k) => press(k, body)),
  slider: ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].map((k) => press(k, slider)),
  sliderShift: press('ArrowLeft', slider, { shiftKey: true }),
  tab: ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].map((k) => press(k, tab)),
  others: [press(' ', slider), press('i', slider), press('e', slider, { metaKey: true })],
  spaceKeyboard: [press(' ', el('BUTTON')), press(' ', el('SUMMARY')), press(' ', el('INPUT', 'checkbox'))],
  spaceAfterClick: press(' ', el('BUTTON', '', false)),
  buttonArrow: press('ArrowLeft', el('BUTTON')),
  shotCombos: ['shotPrev', 'shotNext'].map((id) => ctx.rows.find((r) => r.id === id).combos.map((c) => c.key)),
  bare: ctx.rows.filter((r) => (r.scope || []).length).map((r) => [r.id, (r.combos || []).map((c) => c.key)]),
}));
