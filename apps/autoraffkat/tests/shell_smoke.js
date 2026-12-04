'use strict';
/* Tarkastimen välilehdet: mikä aukeaa ensin ja mitä valinta näyttää. */
const assert = require('node:assert/strict');
const path = require('node:path');
const Shell = require(path.join(process.argv[2], 'shell.js'));

const track = (role) => ({ config: { role } });
assert.equal(Shell.firstTab({ xml_path: null, tracks: [] }), 'people');
assert.equal(Shell.firstTab({ xml_path: '/a', tracks: [track('mic'), track('unused')] }), 'people');
assert.equal(Shell.firstTab({ xml_path: '/a', tracks: [track('mic'), track('shot')] }), 'cut');

const panel = (tab) => ({
  dataset: { tab }, hidden: false,
  classList: { toggle(name, on) { if (name === 'hidden') this.owner.hidden = on; } },
});
const panels = Shell.TABS.map(panel);
panels.forEach((p) => { p.classList.owner = p; });
const radios = Shell.TABS.map((value) => ({
  value, checked: false, handlers: {},
  addEventListener(type, fn) { this.handlers[type] = fn; },
}));
const doc = { querySelectorAll: (s) => (s === '[data-tab]' ? panels : radios) };
const shown = () => panels.filter((p) => !p.hidden).map((p) => p.dataset.tab);

const shell = Shell.create(doc);
assert.deepEqual(shown(), ['people']);
radios[2].handlers.change();
assert.deepEqual(shown(), ['sound']);
assert.equal(radios[2].checked, true);

const ready = { xml_path: '/a', tracks: [track('mic'), track('shot')] };
shell.project(ready);
assert.deepEqual(shown(), ['cut'], 'a newly opened project picks its tab');
radios[3].handlers.change();
shell.project(ready);
assert.deepEqual(shown(), ['package'], 'a refresh must not move the user');
shell.project({ xml_path: '/b', tracks: [track('unused')] });
assert.deepEqual(shown(), ['people']);
console.log('OK shell');
