'use strict';

/* Mitä tapahtui, näytettynä siinä mikä muuttui (Selkeä, Motion, Feedback ja Messages).
   Muuttunut kuva välähtää listassa ja palkissa, viesti sanoo saman sanoin ja tarjoaa
   kumouksen. Ladataan ennen app.js:ää; puhtaat osat testaa tests/ui_feedback.js. */

const FLASH_MS = 600;          // --dur-flash
const STILL_MS = 1200;         // sama ilman liikettä: paikallaan oleva kehys
const STRIP_MS = 540;          // sanat paikallaan
const WIPE_MS = 280;           // nauhan pyyhkäisy
const TOAST_MS = 8000;         // ehtii lukea ja painaa Kumoa; osoitin tai kohdistus pysäyttää
const SAME_TIME = 0.0005;      // alle puoli millisekuntia on pyöristystä, ei siirretty leikkaus

/* ------------------------------------------------------------ mikä muuttui */

/* Uuden leikkauksen kuvat joita ei ollut ennen täsmälleen samoina: järjestysnumerot. */
function changedShots(before, after) {
  const same = (a, b) => Math.abs(a.start - b.start) < SAME_TIME && Math.abs(a.end - b.end) < SAME_TIME
    && a.angle === b.angle && a.label === b.label && !!a.manual === !!b.manual
    && (a.gallery || []).join('\n') === (b.gallery || []).join('\n');
  const changed = [];
  let at = 0;
  after.forEach((shot, i) => {
    while (at < before.length && before[at].start < shot.start - SAME_TIME) at += 1;
    if (!before[at] || !same(before[at], shot)) changed.push(i);
  });
  return changed;
}

/* Peräkkäiset kuvat yhdeksi jaksoksi, jottei palkkiin tule kehystä kehyksen viereen. */
function joinedSpans(shots) {
  const spans = [];
  shots.forEach(({ start, end }) => {
    const last = spans[spans.length - 1];
    if (last && start - last.end < SAME_TIME) last.end = end;
    else spans.push({ start, end });
  });
  return spans;
}

/* Aika jolla omat kameravalinnat eroavat, tai null. */
function angleSpan(before, after) {
  const edges = [...new Set([...before, ...after].flatMap(([a, b]) => [a, b]))].sort((x, y) => x - y);
  const at = (list, t) => (list.find(([a, b]) => a <= t && t < b) || [])[2];
  let span = null;
  for (let i = 1; i < edges.length; i++) {
    const middle = (edges[i - 1] + edges[i]) / 2;
    if (at(before, middle) !== at(after, middle)) {
      span = [span ? span[0] : edges[i - 1], edges[i]];
    }
  }
  return span;
}

function changedKeys(a, b) {
  return [...new Set([...Object.keys(a || {}), ...Object.keys(b || {})])]
    .filter((key) => JSON.stringify((a || {})[key]) !== JSON.stringify((b || {})[key]));
}

/* Kahden historian tilan ero yhtenä nimenä. `names` tuntee ajat, raidat, insertit ja säätimet. */
function describeEdit(before, after, names) {
  const groups = changedKeys(before, after);
  if (groups.length !== 1) return T('did.many');
  const [group] = groups;
  const keys = changedKeys(before[group], after[group]);
  if (group === 'angles') {
    const span = angleSpan(before.angles || [], after.angles || []);
    return span ? T('did.camera', { a: names.time(span[0]), b: names.time(span[1]) }) : T('did.globals');
  }
  if (group === 'tracks') {
    return keys.length === 1 ? T('did.track', { name: names.track(keys[0]) }) : T('did.many');
  }
  if (group === 'inserts') {
    const [a, b] = [before.inserts || [], after.inserts || []];
    const ids = [...a.filter((id) => !b.includes(id)), ...b.filter((id) => !a.includes(id))];
    return ids.length === 1 ? T('did.insert', { name: names.insert(ids[0]) }) : T('did.many');
  }
  return (keys.length === 1 && names.setting(group, keys[0])) || T(`did.${group}`);
}

/* ------------------------------------------------------------ liike */

/* Toiston aikana vain toistopää liikkuu; silloin ja vähennetyllä liikkeellä muutos
   näkyy paikallaan olevana kehyksenä. */
function motionStill() {
  const video = document.getElementById('player-video');
  return !!(video && video.paused === false)
    || !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
}

let flashTimer = null;
let flashed = [];

function endFlash() {
  clearTimeout(flashTimer);
  flashed.forEach((el) => el.classList.remove('shot-flash', 'still'));
  flashed = [];
  document.getElementById('bar-flash').textContent = '';
}

/* `rows` = leikkauslistan rivit, `spans` = samat jaksot palkissa osuuksina 0–1. */
function flashChanged(rows, spans, lane) {
  endFlash();
  const still = motionStill();
  const host = document.getElementById('bar-flash');
  spans.forEach(({ left, width }) => {
    const mark = document.createElement('i');
    mark.style.left = `${left * 100}%`;
    mark.style.width = `${width * 100}%`;
    mark.style.top = `${lane.top}px`;
    mark.style.height = `${lane.bottom - lane.top}px`;
    host.append(mark);
    flashed.push(mark);
  });
  flashed.push(...rows);
  flashed.forEach((el) => { el.classList.add('shot-flash'); if (still) el.classList.add('still'); });
  flashTimer = setTimeout(endFlash, still ? STILL_MS : FLASH_MS);
}

/* ------------------------------------------------------------ viesti */

let toastTimer = null;

function hideToast() {
  clearTimeout(toastTimer);
  document.getElementById('toasts').textContent = '';
}

/* Häipyy ensin, jos liike on päällä. */
function endToast() {
  const toast = document.getElementById('toasts').children[0];
  if (!toast) return;
  toast.classList.add('leaving');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(hideToast, 140);   // --dur-base
}

/* Yksi lause ja korkeintaan yksi teko. Uusi viesti korvaa edellisen. */
function showToast(text, action) {
  hideToast();
  const toast = document.createElement('div');
  toast.className = 'toast';
  const said = document.createElement('span');
  said.textContent = text;
  toast.append(said);
  if (action) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = action.label;
    button.addEventListener('click', () => { hideToast(); action.run(); });
    toast.append(button);
  }
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'quiet';
  close.textContent = '✕';
  close.setAttribute('aria-label', T('toast.close'));
  close.addEventListener('click', endToast);
  toast.append(close);
  const wait = () => { clearTimeout(toastTimer); toastTimer = setTimeout(endToast, TOAST_MS); };
  const hold = () => clearTimeout(toastTimer);
  toast.addEventListener('pointerenter', hold);
  toast.addEventListener('focusin', hold);
  toast.addEventListener('pointerleave', wait);
  toast.addEventListener('focusout', wait);
  document.getElementById('toasts').append(toast);
  wait();
}

/* ------------------------------------------------------------ lähtevä rivi */

/* Punainen nauha rivin päälle: poistettu. Vino reuna = heitetty pois. */
function coverLeaving(row, words) {
  const strip = document.createElement('span');
  strip.className = 'leave-strip';
  const icon = document.createElement('i');
  icon.setAttribute('aria-hidden', 'true');
  const said = document.createElement('b');
  said.textContent = words;
  strip.append(icon, said);
  row.classList.add('leaving');
  row.append(strip);
}
