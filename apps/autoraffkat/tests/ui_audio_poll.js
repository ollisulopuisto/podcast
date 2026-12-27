'use strict';

/* Liitännäisen valintakenttä (datalist) sulkeutui itsestään: mittauksen ja
   miksauksen seuranta piirsi äänipaneelin uudestaan sekunnin välein, ja
   uudelleenpiirto tuhoaa selaimen ehdotusvalikon. Seurannan piirto ei saa
   koskea paneeliin, jossa on kohdistus. Verrokki: ilman kohdistusta paneeli
   piirretään kuten ennenkin, ja käyttäjän oma muutos piirtää aina.
 *
 * Käyttö: node ui_audio_poll.js <app.js:n polku>
 */

const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('node:assert/strict');

const appPath = process.argv[2];
const src = fs.readFileSync(appPath, 'utf8');

function makeElement(tag) {
  const el = {
    tagName: (tag || 'div').toUpperCase(),
    children: [], dataset: {}, style: {}, className: '', innerHTML: '', textContent: '',
    append(...cs) { this.children.push(...cs); },
    appendChild(c) { this.children.push(c); return c; },
    addEventListener() {}, setAttribute() {},
    classList: { add() {}, remove() {}, toggle() {} },
    contains(other) { return other === this || this.children.includes(other); },
  };
  return el;
}
const registry = new Map();
const documentStub = {
  activeElement: null,
  createElement: (tag) => makeElement(tag),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
  getElementById(id) {
    if (!registry.has(id)) registry.set(id, makeElement('div'));
    return registry.get(id);
  },
  querySelector: () => makeElement('div'),
  querySelectorAll: () => [],
  addEventListener() {},
};
const intervals = [];
const timeouts = [];
const context = {
  document: documentStub,
  window: { addEventListener() {}, devicePixelRatio: 2 },
  getComputedStyle: () => ({ getPropertyValue: () => '#123456' }),
  fetch: async () => ({
    ok: true,
    json: async () => ({
      tracks: [], mix: { progress: { running: false } },
      video: { progress: { running: false } },
    }),
  }),
  setTimeout: (fn) => { timeouts.push(fn); return 0; },
  clearTimeout() {},
  setInterval: (fn) => { intervals.push(fn); return 0; }, clearInterval() {},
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
vm.runInContext(
  `state = { audio: { enabled: false }, mix: {}, video: {}, globals: {}, tracks: [] };
   renderMixButton = () => {}; renderPackage = () => {};
   noteGeneratedAvailability = () => {};`,
  context);

const host = documentStub.getElementById('audio-panel');
const input = makeElement('input');
host.children.push(input);   // paneelin sisällä oleva kenttä (plugin-input)
const outside = makeElement('input');

async function pollMix(focus) {
  intervals.length = 0;
  host.textContent = 'KEEP';
  documentStub.activeElement = focus;
  vm.runInContext('watchMix(false)', context);
  await intervals[0]();
}
async function pollVideo(focus) {
  timeouts.length = 0;
  host.textContent = 'KEEP';
  documentStub.activeElement = focus;
  // renderGlobals päättyy renderAudio():on (app.js), joten korvike tekee saman.
  vm.runInContext('renderGlobals = () => { renderAudio(); };', context);
  vm.runInContext('watchVideo()', context);
  await timeouts[0]();
}

(async () => {
  await pollMix(input);
  assert.equal(host.textContent, 'KEEP',
               'miksauksen seuranta piirsi paneelin kesken kenttään kirjoittamisen');
  await pollVideo(input);
  assert.equal(host.textContent, 'KEEP',
               'mittauksen seuranta piirsi paneelin kesken kenttään kirjoittamisen');
  // Verrokki: kohdistus muualla, seuranta piirtää kuten ennen.
  await pollMix(outside);
  assert.equal(host.textContent, '', 'seuranta ei piirtänyt paneelia ilman kohdistusta');
  await pollVideo(outside);
  assert.equal(host.textContent, '', 'mittauksen seuranta ei piirtänyt ilman kohdistusta');
  // Käyttäjän oma muutos piirtää aina, kohdistuksesta riippumatta.
  host.textContent = 'KEEP';
  documentStub.activeElement = input;
  vm.runInContext('renderAudio()', context);
  assert.equal(host.textContent, '', 'oma muutos ei piirtänyt paneelia');
  console.log('audio poll ok');
})().catch((err) => { console.error(err.message); process.exit(1); });
