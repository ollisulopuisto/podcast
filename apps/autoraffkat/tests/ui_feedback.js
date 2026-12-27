'use strict';
/* feedback.js:n puhtaat osat: mitkä kuvat muuttuivat, ja millä nimellä muutos kerrotaan. */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('node:assert/strict');
const dir = process.argv[2];
const context = vm.createContext({ console });
for (const name of ['i18n.js', 'feedback.js']) {
  vm.runInContext(fs.readFileSync(path.join(dir, name), 'utf8'), context, { filename: name });
}
const plain = (value) => JSON.parse(JSON.stringify(value));
const seg = (start, end, angle, more) => ({ start, end, angle, label: angle, manual: false, gallery: [], ...more });
const cut = [seg(0, 4, 'A'), seg(4, 9, 'B'), seg(9, 12, 'A')];

const changed = (after) => plain(context.changedShots(cut, after));
assert.deepEqual(changed(cut), []);
assert.deepEqual(changed(cut.map((s) => ({ ...s, start: s.start + 1e-9 }))), [], 'rounding is no change');
assert.deepEqual(changed([cut[0], seg(4, 9, 'C'), cut[2]]), [1]);
assert.deepEqual(changed([cut[0], seg(4, 9, 'B', { manual: true }), cut[2]]), [1]);
assert.deepEqual(changed([seg(0, 5, 'A'), seg(5, 9, 'B'), cut[2]]), [0, 1], 'a moved cut changes both sides');
assert.deepEqual(changed([seg(0, 12, 'A')]), [0], 'a joined shot is one changed shot');

assert.deepEqual(plain(context.joinedSpans([{ start: 0, end: 4 }, { start: 4, end: 9 }, { start: 20, end: 21 }])),
  [{ start: 0, end: 9 }, { start: 20, end: 21 }]);

assert.deepEqual(plain(context.angleSpan([[0, 20, 'A']], [[0, 5, 'A'], [5, 9, 'B'], [9, 20, 'A']])), [5, 9],
  'a choice that splits an older one is only as long as itself');
assert.deepEqual(plain(context.angleSpan([], [[5, 9, 'B']])), [5, 9]);

const base = { tracks: { m: { speaker: 'x' }, n: { gain: 0 } }, globals: { min_shot: 1, lead: 0 },
               audio: { duck: false }, package: {}, angles: [], inserts: ['i1'] };
const names = { time: (s) => `${s}s`, track: (k) => `Track ${k}`, insert: () => 'kuva.png',
                setting: (group, key) => (key === 'min_shot' ? 'Shortest shot' : '') };
const what = (over) => context.describeEdit(base, { ...base, ...over }, names);
vm.runInContext("LANG = 'en'", context);
assert.match(what({ angles: [[5, 9, 'B']] }), /5s.*9s/);
assert.match(what({ tracks: { ...base.tracks, m: { speaker: 'y' } } }), /Track m/);
assert.equal(what({ globals: { min_shot: 2, lead: 0 } }), 'Shortest shot');
assert.equal(what({ globals: { min_shot: 1, lead: 1 } }), 'cutting settings');
assert.equal(what({ audio: { duck: true } }), 'sound settings');
assert.match(what({ inserts: [] }), /kuva\.png/);
assert.equal(what({ inserts: [], audio: { duck: true } }), 'several settings');
console.log('feedback ok');
