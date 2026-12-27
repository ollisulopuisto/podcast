'use strict';

/* Reaktiokuvien mittauksen palkki liikkuu vain jos tilaa kysytään. Mittaus
   alkaa myös ilman painikkeen painallusta (automaattikäynnistys, kytkin,
   sivun uudelleenlataus kesken ajon), ja silloin seuranta puuttui: palkki
   jäi 0 %:iin. Äänellä sama on `watchMixIfRunning`; videolle tarvitaan
   vastaava ja se kutsutaan samoista paikoista.
 *
 * Käyttö: node ui_video_poll.js <app.js:n polku>
 */

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('node:assert/strict');

const appPath = process.argv[2];
const src = fs.readFileSync(appPath, 'utf8');

function makeElement(tag) {
  return {
    tagName: (tag || 'div').toUpperCase(),
    children: [], dataset: {}, style: {}, className: '', innerHTML: '', textContent: '',
    append() {}, appendChild(c) { return c; }, addEventListener() {}, setAttribute() {},
    classList: { add() {}, remove() {}, toggle() {} },
  };
}
const timeouts = [];
const context = {
  document: {
    createElement: (tag) => makeElement(tag),
    createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
    getElementById: () => makeElement('div'),
    querySelector: () => makeElement('div'),
    querySelectorAll: () => [],
    addEventListener() {},
  },
  window: { addEventListener() {}, devicePixelRatio: 2 },
  getComputedStyle: () => ({ getPropertyValue: () => '#123456' }),
  fetch: async () => { throw new Error('ei verkkopyyntöjä'); },
  setTimeout: (fn, ms) => { timeouts.push(ms); return 0; },
  clearTimeout() {}, setInterval: () => 0, clearInterval() {},
  AbortController: function () { this.abort = () => {}; this.signal = null; },
  console, JSON, Math, Object, Number, String, Array, Boolean, Date, encodeURIComponent,
};
context.globalThis = context;
vm.createContext(context);
for (const file of ['i18n.js', 'shortcuts.js', 'feedback.js']) {
  vm.runInContext(fs.readFileSync(path.join(path.dirname(appPath), file), 'utf8'),
                  context, { filename: file });
}
vm.runInContext(src.replace(/\bboot\(\);\s*$/, ''), context, { filename: 'app.js' });

assert.equal(vm.runInContext('typeof watchVideoIfRunning', context), 'function',
             'watchVideoIfRunning puuttuu: käynnissä oleva mittaus jää ilman seurantaa');

const run = (video) => {
  timeouts.length = 0;
  vm.runInContext(`state = { video: ${JSON.stringify(video)} }; watchVideoIfRunning();`, context);
  return timeouts.length;
};
assert.ok(run({ progress: { running: true } }) >= 1,
          'käynnissä oleva mittaus ei käynnistänyt seurantaa');
// Verrokki: ei käynnissä, ei seurantaa.
assert.equal(run({ progress: { running: false } }), 0, 'seuranta käynnistyi turhaan');
assert.equal(run(undefined), 0, 'seuranta käynnistyi ilman videotilaa');

// Jokaisen paikan, joka jatkaa äänen seurantaa, on jatkettava myös videon.
const calls = (name) => (src.match(new RegExp(`\\b${name}\\(\\);`, 'g')) || []).length;
assert.equal(calls('watchVideoIfRunning'), calls('watchMixIfRunning'),
             'watchVideoIfRunning kutsutaan eri paikoista kuin watchMixIfRunning');
console.log('video poll ok');
