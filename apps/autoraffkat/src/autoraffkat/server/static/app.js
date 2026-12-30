'use strict';

/* Käyttöliittymän koko logiikka. Säätimen liike lähettää asetukset
   palvelimelle, joka ajaa vain päätöskerroksen ja palauttaa leikkauslistan ja
   esikatselun. Pyynnöt niputetaan ja edellinen keskeytetään, jotta nopea
   raahaus ei kasaa jonoa. */

const SPEAKER_COLORS = ['--sp0', '--sp1', '--sp2', '--sp3', '--sp4', '--sp5'];
const WIDE_COLOR = '--wide';
const GROUP_COLORS = ['--grp0', '--grp1', '--grp2'];
const DEBOUNCE_MS = 45;

/* Mikkimerkki peilikuvan päälle. Merkkijonona, koska SVG-solmu vaatisi
   createElementNS:n eikä toisi tähän mitään. */
const MIC_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"'
  + ' stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
  + '<rect x="9" y="2" width="6" height="11" rx="3"/>'
  + '<path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3"/></svg>';

const TRACK_KNOBS = () => [
  { key: 'sensitivity_db', label: T('knob.sensitivity'), min: 0, max: 40, step: 0.5,
    unit: T('knob.sensitivityUnit') },
  { key: 'gain_db', label: T('knob.gain'), min: -24, max: 24, step: 0.5,
    unit: T('unit.db') },
];

const RHYTHM_PRESETS = () => [
  ['broadcast', T('rhythm.broadcast'), T('rhythm.broadcastHint')],
  ['mellow', T('rhythm.mellow'), T('rhythm.mellowHint')],
  ['hectic', T('rhythm.hectic'), T('rhythm.hecticHint')],
  ['custom', T('rhythm.custom'), T('rhythm.customHint')],
];

const PRESET_VALUES = {
  broadcast: { min_shot: 2.5, lead: 0.30, hang: 0.60, wide_every: 14.0, wide_hold: 3.5 },
  mellow: { min_shot: 4.5, lead: 0.15, hang: 1.00, wide_every: 22.0, wide_hold: 4.5 },
  hectic: { min_shot: 1.4, lead: 0.40, hang: 0.25, wide_every: 8.0, wide_hold: 2.0 },
};

const GLOBAL_KNOBS = () => [
  { key: 'min_shot', label: T('knob.minShot'), min: 0.3, max: 12, step: 0.1,
    unit: T('unit.seconds') },
  { key: 'lead', label: T('knob.lead'), min: 0, max: 1.5, step: 0.01,
    unit: T('unit.seconds') },
  { key: 'hang', label: T('knob.hang'), min: 0, max: 2.0, step: 0.02,
    unit: T('unit.seconds') },
  { key: 'confirm', label: T('knob.confirm'), min: 0, max: 2, step: 0.02,
    unit: T('unit.seconds') },
];

const LONGTAKE_KNOBS = () => [
  { key: 'wide_every', label: T('knob.wideEvery'), min: 0, max: 90, step: 1,
    unit: T('unit.seconds'), zero: T('knob.never') },
  { key: 'wide_hold', label: T('knob.wideHold'), min: 0.5, max: 30, step: 0.5,
    unit: T('unit.seconds') },
];

const LONGTAKE_RULES = () => [
  ['return', T('longtake.return'), T('longtake.returnHint')],
  ['stay', T('longtake.stay'), T('longtake.stayHint')],
  ['reaction', T('longtake.reaction'), T('longtake.reactionHint')],
  ['reaction_wide', T('longtake.reactionWide'), T('longtake.reactionWideHint')],
];

const OVERLAP_KNOBS = () => [
  { key: 'min_overlap', label: T('knob.minOverlap'), min: 0, max: 3, step: 0.05,
    unit: T('unit.seconds') },
  { key: 'dominance_db', label: T('knob.dominance'), min: 0, max: 24, step: 0.5,
    unit: T('unit.db') },
];

const AUDIO_KNOBS = () => [
  { key: 'target_lufs', label: T('audio.targetLufs'), min: -32, max: -10, step: 0.5,
    unit: T('unit.lufs') },
  { key: 'high_pass_hz', label: T('audio.highpass'), min: 0, max: 200, step: 5,
    unit: T('unit.hz'), zero: T('audio.highpassOff') },
  { key: 'peak_threshold_db', label: T('audio.peak'), min: -30, max: 0, step: 0.5,
    unit: T('unit.db') },
  { key: 'leveler_threshold_db', label: T('audio.leveler'), min: -36, max: 0, step: 0.5,
    unit: T('unit.db') },
  { key: 'gain_db', label: T('audio.trim'), min: -12, max: 12, step: 0.5,
    unit: T('unit.db') },
];

const DECLICK_KNOBS = () => [
  { key: 'declick_sensitivity', label: T('audio.declickSensitivity'), min: 0, max: 1,
    step: 0.05 },
];

const DUCK_KNOBS = () => [
  { key: 'duck_db', label: T('audio.duckDb'), min: -60, max: 0, step: 1,
    unit: T('unit.db'), zero: T('audio.duckNone') },
  { key: 'duck_lookahead', label: T('audio.duckLookahead'), min: 0, max: 0.5,
    step: 0.01, unit: T('unit.seconds') },
  { key: 'duck_hold', label: T('audio.duckHold'), min: 0, max: 2, step: 0.05,
    unit: T('unit.seconds') },
  { key: 'duck_min_open', label: T('audio.duckMinOpen'), min: 0, max: 1, step: 0.05,
    unit: T('unit.seconds') },
  { key: 'duck_dominance_db', label: T('audio.duckDominance'), min: 0, max: 24,
    step: 0.5, unit: T('unit.db') },
  { key: 'duck_min_closed', label: T('audio.duckMinClosed'), min: 0, max: 3, step: 0.1,
    unit: T('unit.seconds') },
  { key: 'duck_min_gap', label: T('audio.duckMinGap'), min: 0, max: 3, step: 0.1,
    unit: T('unit.seconds') },
  { key: 'duck_fade', label: T('audio.duckFade'), min: 0.02, max: 1, step: 0.01,
    unit: T('unit.seconds') },
  { key: 'duck_release', label: T('audio.duckRelease'), min: 0.02, max: 2, step: 0.02,
    unit: T('unit.seconds') },
];

const SILENCE_KNOBS = () => [
  { key: 'silence_min_gap', label: T('audio.silenceMinGap'), min: 0.5,
    max: 10, step: 0.1, unit: T('unit.seconds') },
  { key: 'silence_db', label: T('audio.silenceDepth'), min: -60,
    max: -6, step: 1, unit: T('unit.db') },
  { key: 'silence_fade', label: T('audio.silenceFade'), min: 0,
    max: 2, step: 0.05, unit: T('unit.seconds') },
];

const ROOM_KNOBS = () => [
  { key: 'room_db', label: T('audio.roomDb'), min: -40, max: 0, step: 1,
    unit: T('audio.roomDbUnit') },
];

const OVERLAP_RULES = () => [
  ['wide', T('overlap.wide'), T('overlap.wideHint')],
  ['hold', T('overlap.hold'), T('overlap.holdHint')],
  ['louder', T('overlap.louder'), T('overlap.louderHint')],
];

/* Pystyviennin asettelu: yksi kuva koko ruudulla, tai laaja ja puhujan
   lähikuva yhtä aikaa (laaja ylhäällä tai alhaalla). */
const VERTICAL_LAYOUTS = () => [
  ['wide_pair', T('layout.pair'), T('layout.pairHint')],
  ['single', T('layout.single'), T('layout.singleHint')],
  ['wide_top', T('layout.wideTop'), T('layout.wideTopHint')],
  ['wide_bottom', T('layout.wideBottom'), T('layout.wideBottomHint')],
  ['auto', T('layout.auto'), T('layout.autoHint')],
];

let state = null;               // /api/state
let mediaImport = null;          // valitut kamerat, mikrofonit ja synkka-arviot
let programRange = [null, null]; // absoluuttiset ohjelman alku- ja loppuajat
let pictureRow = null;           // esikatselun kuvarivin y-alue napautusta varten
let latest = null;              // viimeisin laskettu tulos
let lastInserts = '[]';        // viimeksi piirretty insertlista
let lastSeats = '{}';           // viimeksi piirretyt istujat
let cutRows = [];               // leikkauslistan kuvarivit järjestyksessä
let shown = null;               // ruudulla oleva leikkaus ja historian kohta josta se laskettiin
let followFlash = false;        // seuraava välähdys vieritetään näkyviin (kumous)
const insertNames = new Map();  // insertin tunniste → tiedoston nimi viestejä varten
let leavingInserts = [];        // poistetut rivit joiden nauha on vielä päällä
let pending = null;             // ajastin
let progressTimer = null;
let speechTimer = null;
let mixTimer = null;
/* Seurannan piirto: > 0 kun piirto tulee ajastimelta eikä käyttäjän
   muutoksesta. Katso `renderAudio`. */
let pollRender = 0;
// Onko uudelleenkäsittely varmistettavana. Moduulitasolla, koska painike
// vaihdetaan paikallaan eikä tila saa kadota vaihdon mukana.
let mixConfirm = false;
let pluginList = null;          // haetaan kerran, samat koko koneella
/* Earshot on ohjelma eikä liitännäinen, mutta samassa paikassa ketjua. */
const EARSHOT = 'earshot:route';
let earshotState = null;        // /api/earshot, tai null ennen ensimmäistä vastausta
let earshotWanted = false;      // valittiin, mutta puuttui tai oli vanha: palautetaan asennuksen jälkeen
let pluginParams = {};          // polku -> säätimet, tai 'loading' / 'error'

const $ = (id) => document.getElementById(id);
const css = (name) => getComputedStyle(document.documentElement)
  .getPropertyValue(name).trim();

/* Aika muotoon m:ss.ss tai h:mm:ss.ss. Sekunnin sadasosat ovat mukana, koska
   leikkauskohdan tarkkuus on se mitä listasta halutaan lukea. */
/* innerHTML-mallineeseen menevä aineistosta tullut merkkijono pakotetaan
   tekstiksi. Puhujanimet ovat käyttäjän kirjoittamia, mutta sama kenttä voi
   tulla jaetusta projektitiedostosta, joten niiden ei saa antaa rakentaa
   merkkausta. Käännösmerkkijonot ovat staattisia eivätkä tarvitse tätä. */
function esc(teksti) {
  return String(teksti).replace(/[&<>"']/g, (m) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
}

function fmtTime(seconds) {
  const sign = seconds < 0 ? '-' : '';
  const s = Math.abs(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rest = (s % 60);
  const mm = String(m).padStart(2, '0');
  const ss = rest.toFixed(2).padStart(5, '0');
  return h ? `${sign}${h}:${mm}:${ss}` : `${sign}${m}:${ss}`;
}

/* ------------------------------------------------------------ säätimet */

/* Yksi liukusäädin: nimi, kahva ja lukuarvo. Arvo päivittyy heti ruudulle ja
   onChange niputetaan schedule():ssa, joten raahaus ei lähetä joka pikselistä. */
function knob(spec, value, onChange) {
  const wrap = document.createElement('div');
  wrap.className = 'knob';
  const label = document.createElement('label');
  label.textContent = spec.label;
  const input = document.createElement('input');
  input.type = 'range';
  input.min = spec.min; input.max = spec.max; input.step = spec.step;
  input.value = value;
  const out = document.createElement('output');
  const show = () => {
    const v = Number(input.value);
    out.textContent = (spec.zero && v === 0)
      ? spec.zero
      : `${spec.step < 1 ? v.toFixed(2).replace(/0$/, '') : v}${spec.unit || ''}`;
  };
  show();
  input.addEventListener('input', () => { show(); onChange(Number(input.value)); });
  wrap.append(label, input, out);
  return wrap;
}

/* Tiedostokoko ja kesto lyhyesti. Tarkkuus ei auta: erot ovat suuruusluokkia. */
function fmtSize(bytes) {
  if (!bytes) return '';
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
  if (bytes >= 1e6) return `${Math.round(bytes / 1e6)} MB`;
  return `${Math.round(bytes / 1e3)} kt`;
}

function fmtDuration(seconds) {
  if (!seconds) return '';
  const h = Math.floor(seconds / 3600);
  const m = Math.round((seconds % 3600) / 60);
  return h ? T('unit.hourMin', { h, m }) : T('unit.min', { n: m });
}

/* Raidan tekniset tiedot yhdeksi riviksi. Kuvalle mitat ja bitit, äänelle
   kanavat ja bittisyvyys — eli se mistä huomaa jos jokin on väärin. */
function trackFacts(media) {
  const p = media.probe || {};
  const bits = [];
  if (p.video) {
    const v = p.video;
    bits.push(`${v.width}×${v.height}`);
    if (v.fps) bits.push(`${Math.round(v.fps * 100) / 100} fps`);
    if (v.codec) bits.push(v.codec);
    if (v.bitrate) bits.push(`${Math.round(v.bitrate / 1e6)} Mb/s`);
  }
  if (p.audio) {
    const a = p.audio;
    if (!p.video) {
      if (a.codec) bits.push(a.codec);
      bits.push(T('app.channels', { n: a.channels }));
      if (a.rate) bits.push(`${Math.round(a.rate / 1000)} kHz`);
      if (a.depth) bits.push(`${Math.round(a.depth)} bit`);
      if (!a.depth && a.bitrate) bits.push(`${Math.round(a.bitrate / 1000)} kb/s`);
    } else {
      bits.push(T('app.audioOf', { codec: a.codec, n: a.channels }));
    }
  }
  const span = [fmtDuration(media.total_duration), fmtSize(media.total_size)]
    .filter(Boolean).join(' · ');
  if (span) bits.push(span);
  if (media.angle_name) bits.push(T('app.angle', { name: media.angle_name }));
  if ((media.parts || []).length > 1) bits.push(T('app.parts', { n: media.parts.length }));
  return bits.join(' · ');
}

/* Mediatuonnin synkkatulos raitakortille; tyhjä jos lähde ei tullut tuonnista. */
function trackSyncText(sync) {
  if (!sync) return '';
  if (sync.reference) return T('sync.cardReference');
  let how = T('sync.cardManual');
  if (!sync.manual && Number.isFinite(sync.correlation)) {
    how = `r ${syncDecimal(sync.correlation, 2)}`;
    if (sync.window_expanded) how += ` · ${T('sync.expanded')}`;
  }
  return T('sync.cardShift', {
    shift: syncOffsetLabel(sync.shift_seconds), ref: sync.reference_name, how,
  });
}

/* ------------------------------------------------------------ raidat */

/* Puhujan indeksi väripaletissa. Tulee palvelimen esikatselusta, jotta palkki,
   selite ja leikkauslista käyttävät varmasti samaa väriä. */
function speakerIndex(name) {
  if (!name) return -1;
  if (latest && latest.preview && latest.preview.speakers) {
    const found = latest.preview.speakers.find((s) => s.name === name);
    if (found) return found.index;
  }
  if (!state || !state.tracks) return 0;
  const speakers = [...new Set(state.tracks.filter((t) => t.kind === 'audio')
    .map((t) => t.config.speaker).filter(Boolean))];
  const idx = speakers.indexOf(name);
  return idx >= 0 ? idx : 0;
}

const OPEN_CARDS = new Set();

/* `title` korvaa tiedoston nimen otsikossa (mikin puhujan nimikenttä). */
function trackCard(media, title) {
  const card = document.createElement('div');
  card.className = `card card-${media.kind}`;
  card.dataset.track = media.key;
  card.draggable = false;
  card.tabIndex = -1;
  card.title = (media.parts || []).map((p) => p.path || p.name).join('\n')
    || media.path || media.name;

  const head = document.createElement('div');
  head.className = 'card-head';

  if (media.kind === 'video') {
    const thumb = document.createElement('img');
    thumb.className = 'thumb';
    thumb.loading = 'lazy';
    thumb.alt = '';
    thumb.src = `/api/thumb?track=${encodeURIComponent(media.key)}`;
    thumb.addEventListener('error', () => thumb.classList.add('thumb-missing'));
    head.append(thumb);
  } else {
    const glyph = document.createElement('span');
    glyph.className = 'glyph';
    glyph.innerHTML = MIC_ICON;
    head.append(glyph);
  }

  const meta = document.createElement('div');
  meta.className = 'meta';
  const name = document.createElement('div');
  name.className = 'name';
  name.textContent = media.name;
  const tags = document.createElement('div');
  tags.className = 'tags';
  tags.textContent = trackFacts(media);
  if (title) meta.append(title);
  /* Tiedoston nimi näkyy aina: siitä tietää minkä mikin kortti on. */
  if (title) name.className = 'tags file-name';
  meta.append(name);
  const sync = trackSyncText(media.sync);
  if (sync) {
    const line = document.createElement('div');
    line.className = 'tags sync-result';
    line.textContent = sync;
    meta.append(line);
  }
  head.append(meta);
  card.append(head);

  /* Tekniset tiedot ja mikin säätimet suljettuina: ensinäkymässä kysytään
     vain kuka on kuka. Avattu pysyy auki uudelleenpiirrossa. */
  const details = document.createElement('details');
  details.className = 'card-details';
  details.open = OPEN_CARDS.has(media.key);
  details.addEventListener('toggle', () => {
    if (details.open) OPEN_CARDS.add(media.key);
    else OPEN_CARDS.delete(media.key);
  });
  const summary = Object.assign(document.createElement('summary'),
    { textContent: 'ⓘ', title: T('card.details') });
  summary.setAttribute('aria-label', `${media.name}: ${T('card.details')}`);
  details.append(summary);
  if (title) {
    details.append(Object.assign(document.createElement('div'),
      { className: 'tags', textContent: media.name }));
  }
  details.append(tags);
  card.append(details);

  if (media.config.role === 'mic') {
    const knobs = document.createElement('div');
    knobs.className = 'knobs';
    TRACK_KNOBS().forEach((spec) => {
      knobs.append(knob(spec, media.config[spec.key], (v) => {
        media.config[spec.key] = v;
        schedule();
      }));
    });
    details.append(knobs);
  }

  if (media.missing) {
    const gone = (media.parts || []).filter((p) => p.missing).map((p) => p.path);
    const warnEl = document.createElement('div');
    warnEl.className = 'warn';
    warnEl.textContent = T('app.missingFile', { paths: gone.join(', ') || media.path });
    const relinkBtn = document.createElement('button');
    relinkBtn.type = 'button';
    relinkBtn.className = 'ghost small';
    relinkBtn.style.marginTop = '4px';
    relinkBtn.textContent = T('app.relink');
    relinkBtn.addEventListener('click', (e) => {
      if (e.stopPropagation) e.stopPropagation();
      relinkFiles();
    });
    warnEl.append(document.createElement('br'), relinkBtn);
    card.append(warnEl);
  } else if (media.envelope_error) {
    card.append(Object.assign(document.createElement('div'),
      { className: 'warn', textContent: media.envelope_error }));
  }

  return card;
}

/* Kuka on kuka pystyrajauksessa. Pystyvienti rajaa laajan ja ryhmäkuvan
   puhujan kasvoille, joten väärä nimi on väärä ihminen kuvassa, ja sen näki
   ennen vasta viennistä. Nyt kuvassa näkyy jokainen löydetty kasvo
   numeroituna laatikkona, ja kunkin alla on nimivalikko. Ylimääräinen löytö
   (käsi, televisio) on «ei ihminen». Ennen nimiä siirrettiin klikkaamalla
   vasemmalle, ja käyttäjän sanoin sitä ei löytänyt eikä STATUS CAM 3:a
   saanut oikeaan järjestykseen (pp 61, 2026-12-20). */
function seatLine(media, parts) {
  const box = document.createElement('div');
  box.className = 'seats';
  const manual = (media.config.seats || []).length > 0;
  box.append(Object.assign(document.createElement('span'),
    { className: 'muted small', textContent: T('seats.title') }));
  parts.forEach((part) => {
    const faces = part.faces || [];
    const names = [...new Set([...(media.config.covers || []),
      ...faces.map((f) => f.name).filter(Boolean)])];
    const figure = document.createElement('div');
    figure.className = 'seat-frame';
    figure.append(Object.assign(document.createElement('img'), {
      src: `/api/seats/frame?media=${encodeURIComponent(part.media)}&at=${part.at}`,
      alt: part.part, loading: 'lazy',
    }));
    faces.forEach((face, index) => {
      const mark = document.createElement('span');
      mark.className = 'seat-box';
      mark.textContent = String(index + 1);
      mark.style.left = `${face.x * 100}%`;
      mark.style.top = `${face.y * 100}%`;
      mark.style.width = `${face.w * 100}%`;
      mark.style.height = `${face.h * 100}%`;
      if (face.name) mark.style.setProperty('--tint', colorFor(speakerIndex(face.name)));
      figure.append(mark);
    });
    box.append(figure);
    const row = document.createElement('div');
    row.className = 'seat-row';
    row.title = `${part.part} · ${manual ? T('seats.manual') : T('seats.measured', { margin: part.margin })}`;
    faces.forEach((face, index) => {
      const label = document.createElement('label');
      label.className = 'seat-name';
      label.append(Object.assign(document.createElement('span'),
        { className: 'seat-number', textContent: String(index + 1) }));
      const select = document.createElement('select');
      select.setAttribute('aria-label', T('seats.face', { n: index + 1 }));
      [...names, ''].forEach((name) => {
        const option = Object.assign(document.createElement('option'),
          { value: name, textContent: name || T('seats.none') });
        if (name === (face.name || '')) option.selected = true;
        select.append(option);
      });
      select.value = face.name || '';
      select.addEventListener('click', (e) => { if (e.stopPropagation) e.stopPropagation(); });
      select.addEventListener('change', () => nameFace(media, faces, index, select.value));
      label.append(select);
      row.append(label);
    });
    if (parts.length > 1) {
      row.append(Object.assign(document.createElement('span'),
        { className: 'muted small', textContent: part.part }));
    }
    box.append(row);
  });
  if (manual) {
    const reset = document.createElement('button');
    reset.type = 'button';
    reset.className = 'ghost small';
    reset.textContent = T('seats.reset');
    reset.addEventListener('click', (e) => {
      if (e.stopPropagation) e.stopPropagation();
      media.config.seats = [];
      schedule(0);
    });
    box.append(reset);
  }
  return box;
}

/* Yhden kasvon nimi. Koko rivi tallennetaan käsin annetuksi, kasvo kohtaa
   kohden vasemmalta oikealle; «ei ihminen» on '-' (tyhjä karsittaisiin
   tallennettaessa ja siirtäisi muita). */
function nameFace(media, faces, index, name) {
  const next = faces.map((face) => face.name || '-');
  next[index] = name || '-';
  media.config.seats = next;
  schedule(0);
}

/* Puhujien ja kameraraitojen näkyvyys. Kattavuus tallentuu videoraidan
   covers-listaan; sama checkbox piirtää valinnan sekä puhujan että kameran
   yhteydessä, joten näkymät eivät voi erkaantua toisistaan. */
function shotCoverage(media, speakers) {
  const box = document.createElement('section');
  box.className = 'shot-coverage';
  box.setAttribute('aria-label', T('coverage.people'));
  const covers = media.config.covers || (media.config.covers = []);
  box.append(Object.assign(document.createElement('h4'), {
    className: 'coverage-title', textContent: T('coverage.people'),
  }));
  const summary = document.createElement('p');
  summary.className = 'muted small coverage-summary';
  const updateSummary = () => {
    const selected = media.config.covers || [];
    summary.textContent = T('coverage.selected', {
      names: selected.length ? selected.join(', ') : T('coverage.none'),
    });
    /* Ruudut kertovat jo ketkä ovat kuvassa; rivi on vain sitä varten ettei ole kukaan. */
    summary.hidden = selected.length > 0;
  };
  if (!speakers.length) {
    box.append(Object.assign(document.createElement('p'), {
      className: 'muted small', textContent: T('coverage.noPeople'),
    }));
  }
  speakers.forEach((speaker) => {
    const label = document.createElement('label');
    label.className = 'coverage-person';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.dataset.track = media.key;
    input.dataset.speaker = speaker;
    input.checked = covers.includes(speaker);
    input.addEventListener('change', () => {
      const next = new Set(media.config.covers || []);
      if (input.checked) next.add(speaker); else next.delete(speaker);
      media.config.covers = [...next];
      media.config.role = media.config.covers.length || media.config.context
        ? 'shot' : 'unused';
      updateSummary();
      schedule(0);
    });
    label.append(input, document.createTextNode(speaker));
    box.append(label);
  });
  const addRow = document.createElement('div');
  addRow.className = 'coverage-add-person-row';
  addRow.classList.add('hidden');
  const addPerson = document.createElement('input');
  addPerson.type = 'text';
  addPerson.className = 'coverage-add-person';
  addPerson.dataset.track = media.key;
  addPerson.placeholder = T('coverage.newPerson');
  addPerson.setAttribute('aria-label', `${media.name}: ${T('coverage.newPerson')}`);
  const addButton = document.createElement('button');
  addButton.type = 'button';
  addButton.className = 'ghost small coverage-add-button';
  addButton.dataset.track = media.key;
  addButton.textContent = '+';
  addButton.title = T('coverage.newPerson');
  addButton.setAttribute('aria-label', `${media.name}: ${T('coverage.newPerson')}`);
  const add = () => {
    const name = (addPerson.value || '').trim();
    if (!name) return;
    const next = new Set(media.config.covers || []);
    next.add(name);
    media.config.covers = [...next];
    media.config.role = 'shot';
    schedule(0);
    renderTracks();
  };
  addButton.addEventListener('click', () => {
    if ((addPerson.value || '').trim()) { add(); return; }
    addRow.classList.toggle('hidden');
    if (!addRow.classList.contains('hidden') && addPerson.focus) addPerson.focus();
  });
  addPerson.addEventListener('keydown', (event) => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === 'Enter') add();
  });
  addRow.append(addPerson);
  box.append(addButton, addRow);
  const contextLabel = document.createElement('label');
  contextLabel.className = 'coverage-context';
  const context = document.createElement('input');
  context.type = 'checkbox';
  context.dataset.track = media.key;
  context.dataset.context = 'true';
  context.checked = !!media.config.context;
  context.addEventListener('change', () => {
    media.config.context = context.checked;
    media.config.role = media.config.covers.length || media.config.context
      ? 'shot' : 'unused';
    schedule(0);
  });
  contextLabel.append(context, document.createTextNode(T('coverage.context')));
  box.append(contextLabel);
  updateSummary();
  box.append(summary);
  return box;
}

function micOwnerField(media, speakers) {
  const field = document.createElement('input');
  field.className = 'mic-owner';
  field.type = 'text';
  field.value = media.config.role === 'mic' ? media.config.speaker || '' : '';
  /* Ei muiden nimiä paikkamerkiksi: harmaa «Wancke» tyhjässä näytti arvolta. */
  field.placeholder = T('coverage.ownerPlaceholder');
  field.setAttribute('aria-label', `${media.name}: ${T('coverage.owner')}`);
  field.addEventListener('change', () => {
    const oldSpeaker = (media.config.speaker || '').trim();
    const speaker = field.value.trim();
    media.config.speaker = speaker;
    media.config.role = speaker ? 'mic' : 'unused';
    const stillAssigned = oldSpeaker && (state.tracks || []).some((track) =>
      track !== media && track.kind === 'audio' && track.config.role === 'mic'
      && (track.config.speaker || '').trim() === oldSpeaker);
    if (oldSpeaker && !stillAssigned) {
      (state.tracks || []).filter((track) => track.kind === 'video').forEach((track) => {
        track.config.covers = (track.config.covers || []).map((name) =>
          name === oldSpeaker ? speaker : name).filter(Boolean);
        track.config.role = track.config.covers.length || track.config.context
          ? 'shot' : 'unused';
      });
    }
    schedule(0);
    renderTracks();
  });
  return field;
}

/* Aikajana ja leikkauslista vasta kun yksi mikki on nimetty ja yksi kamera
   merkitty. */
function paintStage() {
  const tracks = state.tracks || [];
  const tagged = tracks.some((t) => t.kind === 'audio' && t.config.role === 'mic'
      && (t.config.speaker || '').trim())
    && tracks.some((t) => t.kind === 'video' && t.config.role !== 'unused'
      && ((t.config.covers || []).length || t.config.context));
  const stage = $('stage');
  const was = stage.classList.contains('untagged');
  stage.classList.toggle('untagged', !tagged);
  /* Piilossa kankaalla ei ollut leveyttä: piirretään uudestaan näkyviin tullessa. */
  if (was && tagged) { drawBar(); renderRuler(); }
}

function renderTracks() {
  paintStage();
  const host = $('patch');
  host.textContent = '';
  const tracks = state.tracks || [];
  const speakers = [...new Set([
    ...tracks.filter((track) => track.kind === 'audio'
    && track.config.role === 'mic').map((track) => (track.config.speaker || '').trim())
      .filter(Boolean),
    ...tracks.filter((track) => track.kind === 'video')
      .flatMap((track) => track.config.covers || []),
  ].filter(Boolean))].sort((a, b) => speakerIndex(a) - speakerIndex(b));
  /* Puhujat ensin: kameroiden «ketkä näkyvät» kysyy nimiä jotka annetaan
     tässä. */
  const audios = tracks.filter((track) => track.kind === 'audio');
  if (audios.length) {
    host.append(Object.assign(document.createElement('h3'), {
      className: 'group coverage-audio-title', textContent: T('coverage.audio'),
    }));
    audios.forEach((media) => {
      const row = document.createElement('article');
      row.className = 'coverage-audio';
      const owner = (media.config.speaker || '').trim();
      if (owner) row.style.setProperty('--tint', colorFor(speakerIndex(owner)));
      row.append(trackCard(media, micOwnerField(media, speakers)));
      host.append(row);
    });
  }

  host.append(Object.assign(document.createElement('h3'), {
    className: 'group', textContent: T('coverage.title'),
  }));

  const videos = tracks.filter((track) => track.kind === 'video');
  if (!videos.length) {
    host.append(Object.assign(document.createElement('p'), {
      className: 'muted small', textContent: T('coverage.noVideo'),
    }));
  }
  videos.forEach((media) => {
    media.config.covers ||= [];
    media.config.context = !!media.config.context;
    const article = document.createElement('article');
    article.className = 'coverage-track';
    article.dataset.track = media.key;
    article.append(trackCard(media), shotCoverage(media, speakers));
    const seated = latest && latest.seats && latest.seats[media.key];
    if (seated && seated.length) article.append(seatLine(media, seated));
    host.append(article);
  });
}

function renderGlobals() {
  const rhythmRules = $('rhythm-rules');
  if (rhythmRules) {
    rhythmRules.textContent = '';
    RHYTHM_PRESETS().forEach(([value, title, hint]) => {
      const label = document.createElement('label');
      const radio = document.createElement('input');
      radio.type = 'radio'; radio.name = 'rhythm'; radio.value = value;
      radio.checked = (state.globals.rhythm || 'broadcast') === value;
      radio.addEventListener('change', () => {
        state.globals.rhythm = value;
        if (PRESET_VALUES[value]) {
          Object.assign(state.globals, PRESET_VALUES[value]);
        }
        renderGlobals();
        schedule(0);
      });
      const text = document.createElement('span');
      text.innerHTML = `${title} <span class="hint">${hint}</span>`;
      label.append(radio, text);
      rhythmRules.append(label);
    });
  }

  /* Esiasetuksen säätimet näkyvät vasta kun «mukautettu» on valittu.
     Esiasetus **on** valinta: sen alla oleva neljä lukua ovat sen määritelmä,
     eivät jotain mitä sen päälle säädetään. Aiemmin ne olivat aina näkyvissä,
     ja niiden liikuttaminen vaihtoi esiasetuksen mukautetuksi ohimennen —
     eli valinta muuttui sivutuotteena eikä valintana. */
  const host = $('global-list');
  host.textContent = '';
  const custom = (state.globals.rhythm || 'broadcast') === 'custom';
  (custom ? GLOBAL_KNOBS() : []).forEach((spec) => {
    host.append(knob(spec, state.globals[spec.key], (v) => {
      state.globals[spec.key] = v;
      if (state.globals.rhythm && PRESET_VALUES[state.globals.rhythm]) {
        if (PRESET_VALUES[state.globals.rhythm][spec.key] !== undefined &&
            Math.abs(PRESET_VALUES[state.globals.rhythm][spec.key] - v) > 1e-4) {
          state.globals.rhythm = 'custom';
          if (rhythmRules) {
            const customRadio = rhythmRules.querySelector('input[value="custom"]');
            if (customRadio) customRadio.checked = true;
          }
        }
      }
      schedule();
    }));
  });


  /* Pitkä puheenvuoro ja päällekkäispuhe riveinä: kumpikin on yksi sääntö
     ja pari ajoitusta, eikä sääntöä tarvitse lukea rivi riviltä nähdäkseen
     mikä on valittuna — se on rivin arvona. */
  const cutHost = $('cut-rows');
  cutHost.textContent = '';
  const rows = moreCard('cut', changedCuts());
  cutHost.append(rows);

  const longChosen = LONGTAKE_RULES()
    .find(([value]) => value === state.globals.long_take_rule);
  rows.append(settingRow({
    key: 'longtake',
    label: T('app.longtake'),
    hint: T('longtake.rowHint'),
    value: state.globals.wide_every
      ? (longChosen ? longChosen[1] : '') : T('audio.off'),
    body: (body) => { longTakeBody(body); },
  }).row);

  /* Puhe kuvasta: puhuja jolla on lähikuva mutta ei mikkiä. Rivi näkyy vain
     jos sellainen on, myös kun asetus on pois, jotta sen saa takaisin päälle. */
  const speech = state.speech || {};
  if ((speech.candidates || []).length) {
    rows.append(settingRow({
      key: 'visual_speech',
      label: T('speech.title'),
      hint: T('speech.hint'),
      value: speechValue(speech),
      toggle: {
        checked: state.globals.visual_speech,
        onChange: (on) => {
          state.globals.visual_speech = on;
          renderGlobals();
          schedule(0);
        },
      },
      body: (body) => { speechBody(body, speech); },
    }).row);
  }

  /* Reaktiokuvat: spekulatiivinen kerros, omalle lanelleen. Oma rivinsä
     leikkauspaneelissa eikä äänessä, koska kyse on kuvasta — ja portin
     luku on ainoa säädin, koska mitattuna järjestys ei ratkaise. */
  const video = state.video || {};
  const reacting = !!(video.progress && video.progress.running);
  rows.append(settingRow({
    key: 'reactions',
    live: 'reaction-value',
    label: T('reactions.title'),
    hint: T('reactions.hint'),
    value: state.globals.reactions
      ? (reacting ? T('reactions.measuring')
                  : (video.placed == null
                      ? T('reactions.notMeasured')
                      : T('reactions.candidates', { n: video.placed })))
      : T('audio.off'),
    keys: ['reaction_turn_max', 'reaction_spacing', 'reaction_length',
           'reaction_lead'],
    toggle: {
      checked: state.globals.reactions,
      onChange: (on) => { state.globals.reactions = on; renderGlobals(); schedule(0); if (on) watchVideoSoon(); },
    },
    body: (body, mark) => { reactionsBody(body, mark, video, reacting); },
  }).row);

  /* Leikkaus liikkeeseen: jo päätetty leikkaus siirretään lähimpään
     mitattuun liikehetkeen, jolloin kuvan vaihto osuu liikkeen sisälle
     eikä pysähdyksiin. Mittaus on osa videomittausta. */
  rows.append(settingRow({
    key: 'cut_on_movement',
    label: T('cutmovement.title'),
    hint: T('cutmovement.hint'),
    value: state.globals.cut_on_movement ? T('panning.on') : T('audio.off'),
    toggle: {
      checked: state.globals.cut_on_movement,
      onChange: (on) => { state.globals.cut_on_movement = on; renderGlobals(); schedule(0); if (on) watchVideoSoon(); },
    },
  }).row);

  /* Tahdinapaisu: kellon sijoittamat leikkaukset (pitkän puheenvuoron
     katkaisu ja vähimmäiskeston lattia) siirretään lähimmälle musiikkipohjan
     tahdille. Merkitystä kantavat leikkaukset eivät siirry — ks. cutrules.py. */
  rows.append(settingRow({
    key: 'beat_snap',
    label: T('cutbeat.title'),
    hint: T('cutbeat.hint'),
    value: state.globals.beat_snap ? T('panning.on') : T('audio.off'),
    toggle: {
      checked: state.globals.beat_snap,
      onChange: (on) => { state.globals.beat_snap = on; schedule(0); },
    },
  }).row);

  /* Panorointi. Sama mittaus kuin reaktiokuvilla — istumajärjestys tulee
     kuvasta — mutta oma rivinsä, koska kyse on äänen paikasta eikä siitä
     mitä ruudulla näkyy. Tiedostoihin ei kosketa: tämä on Final Cutin oma
     `adjust-panner`, ja leikkaaja saa muuttaa sen jälkikäteen. */
  rows.append(settingRow({
    key: 'panning',
    label: T('panning.title'),
    hint: T('panning.hint'),
    value: state.globals.panning
      ? (Object.keys((video && video.pans) || {}).length
          ? T('panning.on') : T('panning.looking'))
      : T('audio.off'),
    toggle: {
      checked: state.globals.panning,
      onChange: (on) => { state.globals.panning = on; renderGlobals(); schedule(0); },
    },
    body: (body, mark) => { panningBody(body, mark, video); },
  }).row);

  /* Mikroliike: valekameraa pystyvientiä varten. Skaalaus kirjoitetaan
     vientiin klippien keyframeineen, joten Final Cut nielee zoomit jo
     tuonnissa. Paikkaa ei kosketeta — se kuuluu Smart Conformille. */
  rows.append(settingRow({
    key: 'movement',
    label: T('movement.title'),
    hint: T('movement.hint'),
    value: state.globals.movement
      ? (state.globals.movement_style === 'shorts' ? T('movement.shorts') : T('movement.calm'))
      : T('audio.off'),
    toggle: {
      checked: state.globals.movement,
      onChange: (on) => { state.globals.movement = on; renderGlobals(); schedule(0); },
    },
    body: (body) => { movementBody(body); },
  }).row);

  /* Pystyvienti: 1080×1920-projekti, jokainen kuva Spatial Conform «Fill»
     ja mitattu kehystys päälle — lähikuvat kasvojen koon mukaan, laajat ja
     ryhmäkuvat puhujan mukaan. */
  rows.append(settingRow({
    key: 'vertical',
    label: T('vertical.title'),
    hint: T('vertical.hint'),
    value: state.globals.vertical
      ? (video && video.measured ? T('panning.on') : T('vertical.unmeasured'))
      : T('audio.off'),
    toggle: {
      checked: state.globals.vertical,
      onChange: (on) => { state.globals.vertical = on; renderGlobals(); renderPackage(); schedule(0); if (on) watchVideoSoon(); },
    },
    body: (body) => { verticalBody(body, video, reacting); },
  }).row);

  /* Asettelu: miten pystykuva jaetaan. Vain pystyviennissä. */
  if (state.globals.vertical) {
    const chosen = VERTICAL_LAYOUTS()
      .find(([value]) => value === state.globals.vertical_layout);
    rows.append(settingRow({
      key: 'vertical_layout',
      label: T('layout.title'),
      hint: T('layout.hint'),
      value: chosen ? chosen[1] : '',
      body: (body) => { layoutBody(body); },
    }).row);
  }

  /* Pystyviennin reaktiot ovat oletuksena pinoja (kaksi neliötä). Laaja
     kuva on valinnainen paluu entiseen. Asettelussa pinoa ei ole: reaktio
     vaihtaa vain lähikuvapaneelin kuvan. */
  if (state.globals.vertical
      && ['single', 'wide_pair'].includes(state.globals.vertical_layout)) {
    rows.append(settingRow({
      key: 'wide_reactions',
      label: T('vertical.wide.title'),
      hint: T('vertical.wide.hint'),
      value: state.globals.wide_reactions ? T('panning.on') : T('audio.off'),
      toggle: {
        checked: state.globals.wide_reactions,
        onChange: (on) => { state.globals.wide_reactions = on; renderGlobals(); schedule(0); },
      },
    }).row);
  }

  const overlapChosen = OVERLAP_RULES()
    .find(([value]) => value === state.globals.overlap_rule);
  rows.append(settingRow({
    key: 'overlap',
    label: T('app.overlap'),
    hint: T('overlap.rowHint'),
    value: overlapChosen ? overlapChosen[1] : '',
    body: (body) => { overlapBody(body); },
  }).row);

  renderAudio();
  renderPackage();

  rows.append(resetButton('globals', T('app.reset')));

  const title = $('project-title');
  title.value = state.globals.project_name;
  title.oninput = () => { state.globals.project_name = title.value; schedule(); };

  /* Säätimet tiedostonimeen. Nimi näkyy heti alla olevalla polkurivillä,
     joten valinnan vaikutus on luettavissa ilman vientiä. Rasti rakennetaan
     tässä eikä HTML:ssä, jotta savutesti pääsee laukaisemaan sen. */
  const tags = $('name-tags');
  tags.textContent = '';
  const tagLabel = document.createElement('label');
  tagLabel.className = 'check';
  const tagBox = document.createElement('input');
  tagBox.type = 'checkbox';
  tagBox.checked = state.globals.name_tags !== false;
  tagBox.addEventListener('change', () => {
    state.globals.name_tags = tagBox.checked;
    schedule(0);
  });
  tagLabel.append(tagBox, Object.assign(document.createElement('span'),
    { textContent: T('app.nameTags') }));
  tags.append(tagLabel);
}

/* Reaktiokuvien runko: mittauspainike, tila ja portin luku.

   Mittaus on painike eikä latauksen yhteydessä tehtävä työ: purku on
   minuutteja, ja useimmiten reaktiokuvia ei haluta. Tulos on levyllä
   välimuistissa, joten toinen ajo maksaa sekunteja. */
function reactionsBody(host, mark, video, running) {
  const note = document.createElement('p');
  note.className = 'why';
  note.id = 'reaction-note';
  note.textContent = running
    ? T('reactions.measuringNote', {
        percent: Math.round((video.progress.fraction || 0) * 100) })
    : (video.measured
        ? T('reactions.measuredNote', {
            files: video.measured,
            frames: (video.frames || 0).toLocaleString('fi-FI'),
            faces: video.frames
              ? Math.round(100 * (video.faces || 0) / video.frames) : 0,
            candidates: video.candidates == null ? '–' : video.candidates,
            placed: video.placed == null ? '–' : video.placed,
            spacing: state.globals.reaction_spacing })
        : T('reactions.needMeasure'));
  host.append(note);

  measureControls(host, video, running);

  (video.errors || []).forEach((text) => {
    host.append(Object.assign(document.createElement('p'),
      { className: 'warn small', textContent: text }));
  });

  whyKnob(host, {
    key: 'reaction_turn_max',
    label: T('reactions.gate'),
    min: 0.02, max: 0.2, step: 0.005,
  }, mark);
  /* Väli on se säädin joka oikeasti päättää määrän. Portti muuttaa
     ehdokkaita satojen verran, mutta harvennus ottaa niistä yhden per
     väli, joten vientiin päätyvä luku tuskin liikkuu. Ilman tätä säädintä
     määrää ei voi säätää lainkaan. */
  whyKnob(host, {
    key: 'reaction_spacing',
    label: T('reactions.spacing'),
    min: 5, max: 180, step: 5, unit: T('unit.seconds'),
  }, mark);
  whyKnob(host, {
    key: 'reaction_length',
    label: T('reactions.length'),
    min: 0.6, max: 6, step: 0.1, unit: T('unit.seconds'),
  }, mark);
  whyKnob(host, {
    key: 'reaction_lead',
    label: T('reactions.lead'),
    min: 0, max: 1.5, step: 0.05, unit: T('unit.seconds'),
  }, mark);
}

/* Puheen mittaus kuvasta: rivin arvo. Mittaus on minuutteja, joten tila on
   nähtävä: mitataan (prosentti), valmis, virhe tai pois. */
function speechValue(speech) {
  if (!state.globals.visual_speech) return T('audio.off');
  if (Object.keys(speech.errors || {}).length) return T('speech.errorShort');
  if (speech.running) {
    return T('speech.measuring', { percent: Math.round((speech.fraction || 0) * 100) });
  }
  return (speech.missing || []).length ? T('speech.waiting') : T('speech.measured');
}

/* Rivin runko: ketä luetaan kuvasta, edistymispalkki, virhe ja uusinta.
   Ei säädintä: kynnys on mitattu (VISUAL_MARGIN_DB), ja herkkyys löytyy
   lähikuvan omalta kortilta niin kuin mikilläkin. */
function speechBody(host, speech) {
  const note = document.createElement('p');
  note.className = 'why';
  note.textContent = T('speech.why');
  host.append(note);
  const who = document.createElement('p');
  who.className = 'why';
  who.textContent = T('speech.speakers', { names: (speech.candidates || []).join(', ') });
  host.append(who);
  if (speech.running) host.append(progressBar(speech.fraction || 0));
  const errors = Object.values(speech.errors || {});
  errors.forEach((text) => {
    const line = document.createElement('p');
    line.className = 'why error';
    line.textContent = T('speech.failed', { error: text });
    host.append(line);
  });
  if (errors.length) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'ghost small';
    button.textContent = T('speech.retry');
    button.addEventListener('click', async () => {
      setBusy(button, true, T('speech.retrying'));
      try {
        const data = await (await fetch('/api/speech', { method: 'POST' })).json();
        noteSpeech(data.speech);
      } catch (err) {
        banner(err.message || T('speech.failedShort'), true);
      } finally {
        setBusy(button, false);
      }
    });
    host.append(button);
  }
}

/* Palvelimen puhetila talteen. Piirretään uudestaan vain jos se muuttui:
   kesken raahatun säätimen alta ei vaihdeta paneelia. Mittauksen aikana
   seurataan, ja valmistuttua päätös ajetaan kerran uudestaan. */
function noteSpeech(speech) {
  if (!speech) return;
  const changed = JSON.stringify(speech) !== JSON.stringify(state.speech || {});
  state.speech = speech;
  if (changed) renderGlobals();
  if (speech.running) watchSpeech();
}

function watchSpeech() {
  clearTimeout(speechTimer);
  speechTimer = setTimeout(async () => {
    try {
      const data = await (await fetch('/api/state')).json();
      noteGeneratedAvailability(data);
      const was = state.speech && state.speech.running;
      noteSpeech(data.speech);
      if (data.speech && data.speech.running) {
        $('status').textContent = '';
        const text = document.createElement('span');
        text.textContent = T('speech.measuring', {
          percent: Math.round((data.speech.fraction || 0) * 100) });
        $('status').append(text, progressBar(data.speech.fraction || 0));
      } else {
        $('status').textContent = '';
        if (was !== false) send();
      }
    } catch (err) { /* palvelin poissa: lopetetaan seuranta hiljaa */ }
  }, 1500);
}

/* Panoroinnin säätimet. Yksi luku: kuinka leveälle puhujat levitetään.
   Paikkoja ei säädetä käsin, koska ne mitataan — ja jos mittaus on väärin,
   säädin ei ole se paikka jossa se korjataan. */
function panningBody(host, mark, video) {
  /* Ei säätimiä. Määrä on mittauksesta johdettu vakio, ja «kuinka paljon
     panorointia» on kysymys johon käyttäjällä ei ole vastausta — se on
     juuri se numero jonka tämä työkalu on olemassa päättämään. Kytkin on
     päällä tai pois.

     Sen sijaan näytetään mihin puhujat päätyivät: muuten ominaisuutta ei
     voi arvioida ennen kuin sen on vienyt ja kuunnellut. */
  const note = document.createElement('p');
  note.className = 'why';
  note.textContent = T('why.panning');
  host.append(note);
  const places = (video && video.pans) || {};
  const names = Object.keys(places);
  if (names.length) {
    const list = document.createElement('p');
    list.className = 'why';
    list.textContent = names
      .sort((a, b) => places[a] - places[b])
      .map((name) => T('panning.place', {
        name,
        side: places[name] < 0 ? T('panning.left')
          : (places[name] > 0 ? T('panning.right') : T('panning.centre')),
      }))
      .join(' · ');
    host.append(list);
  }
}


/* Mikroliikkeen runko. Ei säätimiä: rajat ovat «movement.py»ssä mittauksineen
   ja «kuinka paljon liike» on kysymys johon käyttäjällä ei ole vastausta —
   sama rivi kuin panoroinnin leveys. Runko kertoo mitä tehdään, jotta
   kytkimen voi arvioida ennen vientiä. */
function movementBody(host) {
  const note = document.createElement('p');
  note.className = 'why';
  note.textContent = T('why.movement');
  host.append(note);
  /* Tyyli: rauhallinen kameran vaihtelu tai lyhytvideoiden punch-in.
     Valinta eikä säädin — kummankin luvut ovat movement.py:ssä
     perusteluineen, ja kysymys on tyylistä, ei määrästä. */
  const choices = document.createElement('div');
  choices.className = 'choices';
  [['calm', T('movement.calm'), T('movement.calmHint')],
   ['shorts', T('movement.shorts'), T('movement.shortsHint')]].forEach(([value, title, hint]) => {
    const label = document.createElement('label');
    const radio = document.createElement('input');
    radio.type = 'radio'; radio.name = 'movement_style'; radio.value = value;
    radio.checked = (state.globals.movement_style || 'calm') === value;
    radio.addEventListener('change', () => {
      state.globals.movement_style = value;
      renderGlobals();
      schedule(0);
    });
    label.append(radio, Object.assign(document.createElement('b'), { textContent: ` ${title} ` }),
      Object.assign(document.createElement('span'), { className: 'muted small', textContent: hint }));
    choices.append(label);
  });
  host.append(choices);
}


/* Mittauspainike tai käynnissä olevan mittauksen palkki. Sama kummassakin
   sitä tarvitsevassa osiossa: pystyvienti tarvitsee kasvot yhtä lailla kuin
   reaktiokuvat, ja painike vain reaktioiden alla oli piilossa juuri siltä
   joka käytti pystyvientiä. */
function measureControls(host, video, running) {
  if (running) {
    host.append(progressBar(video.progress.fraction || 0));
    return;
  }
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'ghost small';
  button.textContent = video.measured
    ? T('reactions.again') : T('reactions.measure');
  button.addEventListener('click', async () => {
    setBusy(button, true, T('reactions.measuring'));
    try {
      const response = await fetch('/api/video', { method: 'POST' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || '');
      /* Vastaus on kapea: vain mittauksen tila. Aiemmin tähän sijoitettiin
         koko tila, jolloin juuri liikutettu portti hyppäsi takaisin
         siihen mitä palvelimelle oli ehditty tallentaa. */
      state.video = data.video;
      renderGlobals();
      watchVideo();
      return;
    } catch (err) {
      banner(err.message || T('reactions.failed'), true);
    }
    setBusy(button, false);
  });
  host.append(button);
}

/* Pystyviennin runko. Ei säätimiä: kehyksen numero on mittauksesta
   johdettu, ja «kuinka paljon kehystystä» on kysymys johon käyttäjällä ei
   ole vastausta — sama rivi kuin mikrolikkeelläkin. Mittaus on silti tässä:
   ilman sitä pystyvienti ei rajaa mitään. */
function verticalBody(host, video, running) {
  const note = document.createElement('p');
  note.className = 'why';
  note.textContent = T('why.vertical');
  host.append(note);
  host.append(Object.assign(document.createElement('p'), {
    className: 'why',
    textContent: running
      ? T('vertical.measuring', { percent: Math.round((video.progress.fraction || 0) * 100) })
      : (video.measured ? T('vertical.measured', { files: video.measured })
        : T('vertical.needMeasure')),
  }));
  measureControls(host, video, running);
  (video.errors || []).forEach((text) => {
    host.append(Object.assign(document.createElement('p'),
      { className: 'warn small', textContent: text }));
  });
}


/* Portin luku päivittyy säätimen vieressä.

   Vaikutus on olemassa — esikatselupalkin reaktiorivi muuttuu — mutta se on
   ruudun toisella laidalla, eikä säädintä voi arvioida kohteesta jota ei
   näe samalla. Luku vaihdetaan **paikallaan**: koko paneelin piirtäminen
   veisi raahattavan säätimen käden alta, mikä on sama sääntö kuin
   `swapMixButton`illa. */
function refreshReactionCount() {
  if (!latest) return;
  const shots = latest.reactions;
  if (!shots) return;
  const value = $('reaction-value');
  if (value && state.globals.reactions) {
    value.textContent = T('reactions.candidates', { n: shots.length });
  }
  /* Ehdokasluku tulee palvelimen tuoreimmasta tilasta; se on se joka
     liikkuu portin mukana. Haetaan se erikseen, koska `/api/settings`
     ei sitä palauta. */
  fetch('/api/state').then((r) => r.json()).then((data) => {
    if (data && data.video) { state.video = data.video; paintReactionNote(shots); }
  }).catch(() => paintReactionNote(shots));
  paintReactionNote(shots);
}

function paintReactionNote(shots) {
  const note = $('reaction-note');
  const video = state.video || {};
  if (!note || !video.measured || (video.progress || {}).running) return;
  note.textContent = T('reactions.measuredNote', {
    files: video.measured,
    frames: (video.frames || 0).toLocaleString('fi-FI'),
    faces: video.frames ? Math.round(100 * (video.faces || 0) / video.frames) : 0,
    candidates: video.candidates == null ? '–' : video.candidates,
    placed: shots ? shots.length : (video.placed == null ? '–' : video.placed),
    spacing: state.globals.reaction_spacing,
  });
}

/* Mittauksen seuranta. Sama kuvio kuin äänellä: palkki liikkuu vain jos
   tilaa kysytään, eikä taustasäie voi kertoa siitä itse. */
/* Mittaus voi olla käynnissä ilman että painiketta painettiin: palvelin
   käynnistää sen analyysin jälkeen ja kytkimistä, ja sivun voi ladata
   kesken ajon. Silloin palkki jäisi ensimmäiseen lukemaansa. */
function watchVideoIfRunning() {
  if (state && state.video && state.video.progress && state.video.progress.running) {
    watchVideo();
  }
}

/* Asetuksen muutos voi käynnistää mittauksen palvelimella (kytkimet), eikä
   asetusvastaus kerro siitä. Kysytään tila kerran hetken päästä. */
function watchVideoSoon() {
  setTimeout(async () => {
    try {
      const data = await (await fetch('/api/state')).json();
      if (data && data.video && data.video.progress && data.video.progress.running
          && state && !(state.video && state.video.progress && state.video.progress.running)) {
        state.video = data.video;
        watchVideo();
      }
    } catch (err) { /* seuranta on lisä: ei virhettä */ }
  }, 1200);
}

function watchVideo() {
  const tick = async () => {
    try {
      const data = await (await fetch('/api/state')).json();
      noteGeneratedAvailability(data);
      state.video = data.video;      // samasta syystä: vain edistyminen
      pollRender++;
      try { renderGlobals(); } finally { pollRender--; }
      if (data.video && data.video.progress && data.video.progress.running) {
        setTimeout(tick, 1000);
      }
    } catch (err) { /* palvelin poissa: lopetetaan seuranta hiljaa */ }
  };
  setTimeout(tick, 800);
}

/* «Laajan kesto» koskee vain paluusääntöä, joten se piilotetaan kun laajaan
   jäädään — muuten säädin lupaa vaikutusta jota sillä ei ole. */
function longTakeBody(longtake) {
  LONGTAKE_KNOBS().forEach((spec) => {
    if (spec.key === 'wide_hold' && state.globals.long_take_rule === 'stay') return;
    longtake.append(knob(spec, state.globals[spec.key], (v) => {
      const was = !!state.globals[spec.key];
      state.globals[spec.key] = v;
      // Nollan ylitys kytkee säännön päälle tai pois, joten osa säätimistä
      // vaihtaa tilaa. Kesken raahauksen ei piirretä uudestaan, koska kahva
      // menettäisi kohdistuksen.
      if (spec.key === 'wide_every' && was !== !!v) renderGlobals();
      schedule();
    }));
  });

  const longRules = document.createElement('div');
  longRules.className = 'rules';
  longtake.append(longRules);
  LONGTAKE_RULES().forEach(([value, title, hint]) => {
    const label = document.createElement('label');
    const radio = document.createElement('input');
    radio.type = 'radio'; radio.name = 'longtake'; radio.value = value;
    radio.checked = state.globals.long_take_rule === value;
    radio.disabled = !state.globals.wide_every;
    radio.addEventListener('change', () => {
      state.globals.long_take_rule = value;
      renderGlobals();
      schedule(0);
    });
    const text = document.createElement('span');
    text.innerHTML = `${title} <span class="hint">${hint}</span>`;
    label.append(radio, text);
    longRules.append(label);
  });

}

function layoutBody(host) {
  const rules = document.createElement('div');
  rules.className = 'rules';
  host.append(rules);
  VERTICAL_LAYOUTS().forEach(([value, title, hint]) => {
    const label = document.createElement('label');
    const radio = document.createElement('input');
    radio.type = 'radio'; radio.name = 'vertical_layout'; radio.value = value;
    radio.checked = state.globals.vertical_layout === value;
    radio.addEventListener('change', () => {
      state.globals.vertical_layout = value;
      renderGlobals();
      schedule(0);
    });
    const text = document.createElement('span');
    text.innerHTML = `${title} <span class="hint">${hint}</span>`;
    label.append(radio, text);
    rules.append(label);
  });
}

function overlapBody(host) {
  const rules = document.createElement('div');
  rules.className = 'rules';
  host.append(rules);
  OVERLAP_RULES().forEach(([value, title, hint]) => {
    const label = document.createElement('label');
    const radio = document.createElement('input');
    radio.type = 'radio'; radio.name = 'overlap'; radio.value = value;
    radio.checked = state.globals.overlap_rule === value;
    radio.addEventListener('change', () => {
      state.globals.overlap_rule = value;
      schedule(0);
    });
    const text = document.createElement('span');
    text.innerHTML = `${title} <span class="hint">${hint}</span>`;
    label.append(radio, text);
    rules.append(label);
  });

  OVERLAP_KNOBS().forEach((spec) => {
    host.append(knob(spec, state.globals[spec.key], (v) => {
      state.globals[spec.key] = v;
      schedule();
    }));
  });
}

/* Äänenkäsittely. Käsittely itsessään on hidas ja tapahtuu erillisestä
   painikkeesta: säätimien liikuttelu ei saa käynnistää minuutteja kestävää
   ajoa. Valmiit tiedostot jäävät levylle, joten vienti käyttää niitä. */
/* Avautuva rivi ääni-paneelissa.

   Paneeli näytti 26 liukusäädintä, joista kahdeksan kuului yhdelle
   ominaisuudelle. Melkein jokaisella on mitattu oletus — ja mittaus on
   kirjoitettu koodiin, mutta käyttäjä näki vain säätimen. Sääntö
   ensinäkymälle: jos oletukselle voi kirjoittaa mittauksen, säädin ei kuulu
   sinne. Se erottaa mitatun numeron siitä harvasta jossa maku oikeasti
   vaihtelee — vaimennuksen syvyys, liitännäisen Mix, jakelualustan taso.

   **Poikkeama ei saa kadota sulkemisen taakse.** Jos rivi sulkeutuu ja
   unohtaa että joku on jo siirtänyt sen sisällä olevaa säädintä, säädin
   katoaa eikä sitä löydä mistään. Suljettu rivi kantaa siksi merkin ja
   nimeää mikä on muuttunut. Sama periaate on projektissa jo olemassa:
   `project.name_tag` kirjoittaa vientitiedoston nimeen esiasetuksen ja sen
   perään poikkeavat säätimet.

   Runko täytetään vasta avattaessa, ja avaus ei piirrä koko paneelia
   uudestaan — se vaihtaisi raahattavan säätimen käden alta. Sama syy kuin
   `swapMixButton`illa. */
const OPEN_ROWS = new Set();

function nearDefault(value, base) {
  if (typeof base === 'number' && typeof value === 'number') {
    return Math.abs(value - base) < 1e-6;
  }
  return value === base;
}

function movedKeys(keys) {
  const base = state.audio_defaults || {};
  const audio = state.audio || {};
  return keys.filter((k) => (k in base) && !nearDefault(audio[k], base[k]));
}

/* Suljettu «lisäasetukset»-kortti. Otsikko kertoo montako sen sisällä
   poikkeaa tehdasasetuksesta, jottei piilossa oleva säädin muuta tulosta
   huomaamatta. Avattu pysyy auki uudelleenpiirrossa. */
function moreCard(key, changed) {
  const card = document.createElement('details');
  card.className = 'more';
  const id = `more:${key}`;
  card.open = OPEN_CARDS.has(id);
  card.addEventListener('toggle', () => {
    if (card.open) OPEN_CARDS.add(id);
    else OPEN_CARDS.delete(id);
  });
  card.append(Object.assign(document.createElement('summary'), {
    textContent: T('more.title')
      + (changed ? ` · ${T('more.changed', { n: changed })}` : ''),
  }));
  return card;
}

/* `skip`: näkyvissä olevat asetukset, joita ei lasketa. */
function changedCount(values, base, skip) {
  return Object.keys(base || {}).filter((k) => !skip.has(k) && k in (values || {})
    && JSON.stringify(values[k]) !== JSON.stringify(base[k])).length;
}

function changedCuts() {
  const rhythm = state.globals.rhythm || 'broadcast';
  /* Esiasetuksen luvut verrataan esiasetukseen; mukautetun säätimet ovat
     näkyvissä rytmin alla. */
  const skip = new Set(['rhythm', 'project_name', 'name_tags']);
  if (rhythm === 'custom') {
    GLOBAL_KNOBS().forEach((spec) => skip.add(spec.key));
  }
  return changedCount(state.globals,
    { ...state.global_defaults, ...PRESET_VALUES[rhythm] }, skip);
}

function changedAudio() {
  const skip = new Set(['enabled', 'plugin_state', 'program_target',
                        ...AUDIO_KNOBS().map((k) => k.key)]);
  return changedCount(state.audio, state.audio_defaults, skip);
}

function settingRow(spec) {
  const row = document.createElement('div');
  row.className = 'arow';
  const head = document.createElement('div');
  head.className = 'arow-head';

  /* Kaksi eri tekoa samalla rivillä, ja niiden on näytettävä siltä.

     Ensin ne olivat rivin ääripäissä — rasti vasemmalla, nuoli oikealla — ja
     koko rivi korostui osoittimen alla. Korostus valehteli: se lupasi yhtä
     kohdetta siinä missä niitä oli kaksi, ja rasti vasemmalla luki rivin
     otsikon rastiksi, jolloin klikkaus otsikkoon näytti kytkevän.

     Nyt avaaminen on **painike**, joka sisältää nimen, arvon ja nuolen, ja
     vain se korostuu. Kytkin on painikkeen jälkeen, eli nuolen vieressä:
     kaksi säädintä vierekkäin oikeassa reunassa, otsikko selvästi
     kummankaan ulkopuolella. */
  const opener = document.createElement('button');
  opener.type = 'button';
  opener.className = 'arow-open';

  const name = document.createElement('div');
  name.className = 'arow-name';
  name.append(Object.assign(document.createElement('b'), { textContent: spec.label }));
  if (spec.hint) {
    name.append(Object.assign(document.createElement('small'),
      { textContent: spec.hint }));
  }
  const dev = document.createElement('span');
  dev.className = 'arow-dev';
  name.append(dev);

  const value = document.createElement('div');
  value.className = 'arow-value';
  value.textContent = spec.value || '';
  if (spec.live) value.id = spec.live;

  opener.append(name, value);
  head.append(opener);

  const keys = spec.keys || [];
  const mark = () => {
    const moved = movedKeys(keys);
    row.classList.toggle('deviates', moved.length > 0);
    dev.textContent = moved.length
      ? T('audio.rowChanged', { names: moved.map((k) => T(`knobName.${k}`)).join(', ') })
      : '';
  };
  mark();

  /* Kytkin viimeisenä, nuolen vieressä. Se on oma katkaisijansa eikä avaa
     riviä: päälle laittaminen ja sisään katsominen ovat eri aikomuksia. */
  const addToggle = () => {
    if (!spec.toggle) return;
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.className = 'arow-toggle';
    box.checked = !!spec.toggle.checked;
    box.setAttribute('aria-label', spec.label);
    box.addEventListener('change', () => spec.toggle.onChange(box.checked));
    head.append(box);
  };

  if (!spec.body) {
    addToggle();
    row.append(head);
    return { row, mark };
  }

  const chev = document.createElement('span');
  chev.className = 'arow-chev';
  chev.textContent = '\u276F';
  opener.append(chev);
  addToggle();

  const body = document.createElement('div');
  body.className = 'arow-body';
  let filled = false;
  const open = () => {
    if (!filled) { spec.body(body, mark); filled = true; }
    row.classList.add('open');
    opener.setAttribute('aria-expanded', 'true');
  };
  const toggle = () => {
    if (OPEN_ROWS.has(spec.key)) {
      OPEN_ROWS.delete(spec.key);
      row.classList.remove('open');
      opener.setAttribute('aria-expanded', 'false');
    } else {
      OPEN_ROWS.add(spec.key);
      open();
    }
  };
  /* Painike hoitaa näppäimistön itse — oma keydown vain kaksinkertaistaisi
     välilyönnin ja rikkoisi Enterin. */
  opener.addEventListener('click', toggle);
  opener.setAttribute('aria-expanded', 'false');
  if (OPEN_ROWS.has(spec.key)) open();

  row.append(head, body);
  return { row, mark };
}

/* Säädin perusteluineen. Numero on mitattu, ja mittaus on luettavissa siinä
   missä numerokin — se on koko ero vanhaan paneeliin. */
function whyKnob(host, spec, mark) {
  const audio = state.audio;
  const wrap = document.createElement('div');
  wrap.className = 'why-knob';
  wrap.append(knob(spec, audio[spec.key], (v) => {
    audio[spec.key] = v;
    wrap.classList.toggle('moved', movedKeys([spec.key]).length > 0);
    if (mark) mark();
    schedule();
  }));
  const why = T(`why.${spec.key}`);
  if (why && why !== `why.${spec.key}`) {
    wrap.append(Object.assign(document.createElement('p'),
      { className: 'why', textContent: why }));
  }
  if (movedKeys([spec.key]).length) wrap.classList.add('moved');
  host.append(wrap);
}

/* Palauta tämän rivin mitatut oletukset. Rivikohtainen, koska koko osion
   nollaus on liian iso ele silloin kun yksi säädin on vahingossa siirtynyt.

   Palauttaa painikkeen liittämättä sitä: se kuuluu säätimien perään, mutta
   sen `refresh` tarvitaan jo säätimiä rakennettaessa. */
function rowReset(keys) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'ghost small';
  button.textContent = T('audio.rowReset');
  const refresh = () => { button.disabled = movedKeys(keys).length === 0; };
  refresh();
  button.addEventListener('click', () => {
    const base = state.audio_defaults || {};
    keys.forEach((k) => { if (k in base) state.audio[k] = base[k]; });
    renderAudio();
  renderPackage();
    schedule(0);
  });
  return { button, refresh };
}

/* Tilavastaukset päivittävät vain omia kenttiään, joten Tekstityksen
   saatavuus (generated_available) luetaan niistä erikseen: työkalun voi
   asentaa kesken istunnon, ja paneelin varoituksen pitää väistyä ilman
   sivun latausta (Devin-arvio 2026-11-18). */
function noteGeneratedAvailability(data) {
  if (!data || typeof data.generated_available !== 'boolean') return;
  if (state.generated_available === data.generated_available) return;
  state.generated_available = data.generated_available;
  if ($('package-panel')) renderPackage();
}

/* Insertit: yksinkertainen lista (suunnitelma #285, V1). Lista tulee
   päätöskierroksen vastauksesta (latest.inserts); lisäys ja poisto ovat omia
   kutsujaan, koska ankkuri lasketaan palvelimella leikkausta vasten. */
const insertDraft = { kind: 'image', path: '', token: '', time: 0, duration: 3 };

/* Samassa jonossa asetusten kanssa: muuten ennen lisäystä lähtenyt asetuspyyntö
   voisi vastata sen jälkeen ja pyyhkiä insertin ruudulta. Palauttaa onnistuiko. */
function insertCall(url, options) {
  const call = settingsWrites.catch(() => {}).then(() => insertRequest(url, options));
  settingsWrites = call;
  return call;
}

async function insertRequest(url, options) {
  const projectPath = state.xml_path;
  try {
    const res = await fetch(url, options);
    const data = await res.json();
    if (state.xml_path !== projectPath) return false;
    if (!res.ok) { banner(data.detail || T('app.unknownError'), true); return false; }
    noteInserts(data.inserts || []);
    renderInserts();
    return true;
  } catch (err) {
    banner(T('app.noServer', { error: err.message }), true);
    return false;
  }
}

/* Palvelimen lista on totuus. Muuttunut lista on oma kohtansa historiassa, joten
   lisäyksen ja poiston voi kumota; kumous itse on jo siirtänyt historian. */
function noteInserts(rows) {
  latest = { ...(latest || {}), inserts: rows };
  lastInserts = JSON.stringify(rows);
  rows.forEach((row) => insertNames.set(row.id, row.path.split(/[\\/]/).pop()));
  state.insert_ids = rows.map((row) => row.id);
  const h = currentHistory(), from = h.head;
  h.commit(editSnapshot());
  if (h.head !== from) {
    hideToast();
    if (shown && shown.head === from) shown.head = h.head;
    renderHistory();
  }
}

/* Rivi sanoo heti mitä sille kävi; palvelimen kielto palauttaa sen. */
async function removeInsert(row, line, index) {
  insertNames.set(row.id, row.path.split(/[\\/]/).pop());
  coverLeaving(line, T('inserts.removed'));
  const leaving = { line, index, height: line.getBoundingClientRect().height };
  leavingInserts.push(leaving);
  setTimeout(() => {
    leaving.done = true;
    if (leavingInserts.includes(leaving) && leavingInserts.every((l) => l.done)) finishLeaving();
  }, STRIP_MS + WIPE_MS);
  const from = currentHistory().head;
  const ok = await insertCall(`/api/inserts/${encodeURIComponent(row.id)}`, { method: 'DELETE' });
  if (!ok) { leavingInserts = []; renderInserts(); return; }
  showToast(T('did.removed', { name: insertNames.get(row.id) }),
            { label: T('history.undo'), run: () => moveHistory('goto', from) });
}

/* Aukko sulkeutuu: alemmat rivit liukuvat paikoilleen poistetun tilalle. */
function finishLeaving() {
  const gone = leavingInserts;
  leavingInserts = [];
  renderInserts();
  if (!gone.length || motionStill()) return;
  const gap = gone.reduce((sum, l) => sum + l.height, 0);
  const first = Math.min(...gone.map((l) => l.index));
  [...$('inserts-panel').children].slice(first).forEach((el) => {
    el.style.setProperty('--gap', `${gap}px`);
    el.classList.add('gap-closing');
  });
}

function renderInserts() {
  const host = $('inserts-panel');
  if (!host || leavingInserts.length) return;   // nauha kesken: finishLeaving piirtää
  host.textContent = '';
  const make = (tag, props) => Object.assign(document.createElement(tag), props || {});
  host.append(make('p', { className: 'hint', textContent: T('inserts.intro') }));
  const rows = (latest && latest.inserts) || [];
  if (!rows.length) host.append(make('p', { className: 'hint', textContent: T('inserts.empty') }));
  rows.forEach((row) => {
    const line = make('div', { className: 'insert-row' });
    const chip = make('span', { className: `chip insert-${row.status}`,
                                textContent: T(`inserts.${row.status}`) });
    const span = row.start === null || row.start === undefined ? '' :
      T('inserts.span', { a: Number(row.start).toFixed(1), b: Number(row.end).toFixed(1) });
    const remove = make('button', { type: 'button', className: 'ghost small',
                                    textContent: T('inserts.remove') });
    remove.addEventListener('click', () => {
      if (!line.classList.contains('leaving')) removeInsert(row, line, [...host.children].indexOf(line));
    });
    line.append(
      make('span', { className: 'insert-kind', textContent: T(`inserts.${row.kind}`) }),
      make('span', { className: 'insert-path', textContent: row.path, title: row.path }),
      make('span', { className: 'insert-time', textContent: `${Number(row.time).toFixed(1)} s` }),
      chip, make('span', { className: 'insert-span', textContent: span }), remove);
    host.append(line);
  });

  const form = make('div', { className: 'insert-form' });
  const kind = make('select');
  ['image', 'video'].forEach((k) => kind.append(make('option', { value: k, textContent: T(`inserts.${k}`) })));
  kind.value = insertDraft.kind;
  kind.addEventListener('change', () => { insertDraft.kind = kind.value; renderInserts(); });
  const choose = make('button', { type: 'button', className: 'ghost small',
                                  textContent: insertDraft.path || `${T('inserts.file')}…`,
                                  title: insertDraft.path });
  choose.addEventListener('click', async () => {
    try {
      const res = await fetch('/api/pick-file', { method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: T('inserts.file') }) });
      const data = await res.json();
      if (data.unavailable) { banner(T('app.noPicker'), true); return; }
      if (data.path) {
        insertDraft.path = data.path; insertDraft.token = data.token || '';
        renderInserts();
      }
    } catch (err) {
      banner(T('app.readFailed', { error: err.message }), true);
    }
  });
  const time = make('input', { type: 'number', min: '0', step: '0.5', value: insertDraft.time,
                               title: T('inserts.time') });
  time.addEventListener('change', () => { insertDraft.time = Number(time.value); });
  form.append(kind, choose, time);
  if (insertDraft.kind === 'image') {
    const length = make('input', { type: 'number', min: '0.5', step: '0.5',
                                   value: insertDraft.duration, title: T('inserts.duration') });
    length.addEventListener('change', () => { insertDraft.duration = Number(length.value); });
    form.append(length);
  }
  const add = make('button', { type: 'button', textContent: T('inserts.add') });
  add.addEventListener('click', () => {
    if (!insertDraft.token) { banner(T('inserts.pick'), true); return; }
    insertCall('/api/inserts', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ kind: insertDraft.kind, token: insertDraft.token,
                             time: insertDraft.time, duration: insertDraft.duration }) });
  });
  form.append(add);
  host.append(form);
}

function renderPackage() {
  const host = $('package-panel');
  if (!host) return;
  host.textContent = '';
  if (!state.package) {
    state.package = {
      intro: { mode: 'off', path: '', text: '', duration: 5 },
      outro: { mode: 'off', path: '', text: '', duration: 5 },
      credits: { mode: 'off', placement: 'end', path: '', text: '', duration: 8 },
      beds: { mode: 'intro_outro', intro_path: '', outro_path: '',
              throughout_path: '', keep_music_level: false,
              bpm: 0, first_beat: 0 },
    };
  }
  const pk = state.package;
  if (!pk.stage) pk.stage = { path: '', vertical_path: '', title_room: true };

  const select = (options, current, onChange) => {
    const el = document.createElement('select');
    options.forEach(([value, label]) => {
      const option = document.createElement('option');
      option.value = value; option.textContent = label;
      el.append(option);
    });
    el.value = current;
    el.addEventListener('change', () => { onChange(el.value); renderPackage(); schedule(0); });
    return el;
  };
  const textField = (value, placeholder, onChange) => {
    const el = document.createElement('input');
    el.type = 'text'; el.value = value || ''; el.placeholder = placeholder;
    el.autocomplete = 'off';
    el.addEventListener('change', () => { onChange(el.value); schedule(0); });
    return el;
  };
  /* Tiedostopolku valitaan natiivilla valintaikkunalla, ei kirjoiteta:
     kenttä näyttää valitun polun mutta ei ota tekstiä vastaan. Ikkunan avaa
     palvelin (/api/pick-file), koska selaimen tiedostovalitsin ei anna polkua. */
  const pathField = (value, title, onChange) => {
    const wrap = document.createElement('div');
    wrap.className = 'path-field';
    const shown = document.createElement('input');
    shown.type = 'text'; shown.readOnly = true; shown.value = value || '';
    shown.placeholder = T('package.notChosen');
    shown.title = value || '';
    const choose = document.createElement('button');
    choose.type = 'button'; choose.className = 'ghost small';
    choose.textContent = T('package.choose');
    choose.addEventListener('click', async () => {
      try {
        const res = await fetch('/api/pick-file', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title }),
        });
        const data = await res.json();
        if (data.unavailable) { banner(T('app.noPicker'), true); return; }
        if (!data.path) return;          // käyttäjä perui
        onChange(data.path);
        renderPackage();
        schedule(0);
      } catch (err) {
        banner(T('app.readFailed', { error: err.message }), true);
      }
    });
    wrap.append(shown, choose);
    if (value) {
      const clear = document.createElement('button');
      clear.type = 'button'; clear.className = 'ghost small';
      clear.textContent = T('package.clear');
      clear.addEventListener('click', () => { onChange(''); renderPackage(); schedule(0); });
      wrap.append(clear);
    }
    return wrap;
  };
  const numberField = (value, onChange, min = '1', step = '0.5') => {
    const el = document.createElement('input');
    el.type = 'number'; el.min = min; el.step = step; el.value = value;
    el.addEventListener('change', () => { onChange(el.value); schedule(0); });
    return el;
  };
  const field = (label, control) => {
    const row = document.createElement('label');
    row.className = 'field';
    row.append(Object.assign(document.createElement('span'), { textContent: label }), control);
    return row;
  };

  const cardBlock = (card, titleKey) => {
    const box = document.createElement('div');
    box.append(Object.assign(document.createElement('h3'),
      { textContent: T(titleKey) }));
    box.append(field(T('package.mode'), select([
      ['off', T('package.modeOff')],
      ['file', T('package.modeFile')],
      ['generated', state.generated_available === false
        ? `${T('package.modeGenerated')} (${T('package.unavailableTag')})`
        : T('package.modeGenerated')],
    ], card.mode, (v) => { card.mode = v; })));
    if (card.mode === 'file') {
      box.append(field(T('package.file'),
        pathField(card.path, T('package.file'), (v) => { card.path = v; })));
    } else if (card.mode === 'generated') {
      box.append(field(T('package.text'),
        textField(card.text, T('package.textHint'), (v) => { card.text = v; })));
      box.append(field(T('package.duration'),
        numberField(card.duration, (v) => { card.duration = parseFloat(v) || card.duration; })));
      const note = document.createElement('p');
      note.className = 'muted small';
      note.textContent = state.generated_available === false
        ? T('package.generatedMissing') : T('package.generatedNote');
      if (state.generated_available === false) note.classList.add('warn');
      box.append(note);
    }
    return box;
  };

  host.append(cardBlock(pk.intro, 'package.intro'));
  host.append(cardBlock(pk.outro, 'package.outro'));

  const creditsBox = cardBlock(pk.credits, 'package.credits');
  if (pk.credits.mode !== 'off') {
    creditsBox.append(field(T('package.placement'), select([
      ['end', T('package.placementEnd')],
      ['start', T('package.placementStart')],
      ['both', T('package.placementBoth')],
    ], pk.credits.placement, (v) => { pk.credits.placement = v; })));
  }
  host.append(creditsBox);

  const bedsBox = document.createElement('div');
  bedsBox.append(Object.assign(document.createElement('h3'),
    { textContent: T('package.beds') }));
  bedsBox.append(field(T('package.bedsMode'), select([
    ['off', T('package.modeOff')],
    ['intro_outro', T('package.bedsIntroOutro')],
    ['throughout', T('package.bedsThroughout')],
  ], pk.beds.mode, (v) => { pk.beds.mode = v; })));
  if (pk.beds.mode === 'intro_outro') {
    bedsBox.append(field(T('package.bedIntro'),
      pathField(pk.beds.intro_path, T('package.bedIntro'), (v) => { pk.beds.intro_path = v; })));
    bedsBox.append(field(T('package.bedOutro'),
      pathField(pk.beds.outro_path, T('package.bedOutro'), (v) => { pk.beds.outro_path = v; })));
  } else if (pk.beds.mode === 'throughout') {
    bedsBox.append(field(T('package.bedThroughout'),
      pathField(pk.beds.throughout_path, T('package.bedThroughout'), (v) => { pk.beds.throughout_path = v; })));
    /* Pohjan tahti ja ensimmäinen isku: tahdinapaisu siirtää vain kellon
       sijoittamat leikkaukset, ja ruudukko tulee tästä. Nolla = tahtia ei
       tiedetä, eikä napaisua silloin tehdä. */
    bedsBox.append(field(T('package.bedTempo'),
      numberField(pk.beds.bpm || 0,
        (v) => { pk.beds.bpm = Math.max(0, parseFloat(v) || 0); }, '0', '1')));
    bedsBox.append(field(T('package.bedFirstBeat'),
      numberField(pk.beds.first_beat || 0,
        (v) => { pk.beds.first_beat = Math.max(0, parseFloat(v) || 0); }, '0', '0.01')));
  }
  if (pk.beds.mode !== 'off') {
    const toggle = document.createElement('label');
    toggle.className = 'check';
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.checked = !pk.beds.keep_music_level;
    box.addEventListener('change', () => { pk.beds.keep_music_level = !box.checked; schedule(0); });
    toggle.append(box, Object.assign(document.createElement('span'),
      { textContent: T('package.matchLevel') }));
    bedsBox.append(toggle);
  }
  host.append(bedsBox);

  /* Gallerian tausta: vain nykyisen kuvasuhteen kuva, jotta ei jää epäselväksi
     kumpaa tämä vienti käyttää. */
  const stageBox = document.createElement('div');
  stageBox.append(Object.assign(document.createElement('h3'),
    { textContent: T('package.stage') }));
  const vertical = !!(state.globals && state.globals.vertical);
  const stageKey = vertical ? 'vertical_path' : 'path';
  const stageLabel = T(vertical ? 'package.stageVertical' : 'package.stageWide');
  stageBox.append(field(stageLabel,
    pathField(pk.stage[stageKey], stageLabel, (v) => { pk.stage[stageKey] = v; })));
  if (pk.stage[stageKey]) {
    const toggle = document.createElement('label');
    toggle.className = 'check';
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.checked = pk.stage.title_room !== false;
    box.addEventListener('change', () => { pk.stage.title_room = box.checked; schedule(0); });
    toggle.append(box, Object.assign(document.createElement('span'),
      { textContent: T('package.stageTitleRoom') }));
    stageBox.append(toggle);
  }
  const stageNote = document.createElement('p');
  stageNote.className = 'muted small';
  stageNote.textContent = T(vertical ? 'package.stageNoteVertical' : 'package.stageNote');
  stageBox.append(stageNote);
  host.append(stageBox);
}

function renderAudio() {
  const host = $('audio-panel');
  /* Otsikkorivin nappi ei ole paneelissa, joten se piirretään aina: ennen
     alla olevaa ohitusta se jäi lukemaan «2 %» koko ajon ajaksi, kun
     kohdistus oli Sound-välilehdellä (pp 61, 2026-12-18). */
  renderMixButton();
  /* Ajastimelta tuleva piirto ei saa tuhota paneelia jossa on kohdistus:
     liitännäiskentän ehdotusvalikko sulkeutuu uudelleenpiirrossa. Käyttäjän
     oma muutos piirtää aina. */
  if (pollRender > 0 && host.contains(document.activeElement)) return;
  host.textContent = '';
  const audio = state.audio;
  const info = state.mix || {};

  const toggle = document.createElement('label');
  toggle.className = 'check';
  const box = document.createElement('input');
  box.type = 'checkbox';
  box.checked = !!audio.enabled;
  box.addEventListener('change', () => {
    audio.enabled = box.checked;
    renderAudio();
  renderPackage();
    schedule(0);
  });
  toggle.append(box, Object.assign(document.createElement('span'),
    { textContent: T('audio.enable') }));
  host.append(toggle);

  const more = moreCard('audio', changedAudio());

  const silenceKeys = SILENCE_KNOBS().map((k) => k.key);
  more.append(settingRow({
    key: 'silence-pass',
    label: T('audio.silenceRow'),
    hint: T('audio.silenceHint'),
    value: audio.silence_pass
      ? `${audio.silence_db}${T('unit.db')}` : T('audio.off'),
    keys: silenceKeys,
    toggle: {
      checked: audio.silence_pass,
      onChange: (on) => { audio.silence_pass = on; renderAudio(); schedule(0); },
    },
    body: (body, mark) => {
      SILENCE_KNOBS().forEach((spec) => whyKnob(body, spec, mark));
    },
  }).row);

  if (!audio.enabled) {
    host.append(more);
    return;
  }

  /* Rivit. Ensinäkymässä nimi, tila ja se yksi luku joka kertoo mitä rivi
     tekee; loput avautuvat. Ks. `audioRow`. */

  /* Palautusliitännäinen. Ketjun ensimmäinen vaihe ja ainoa paikka josta
     meillä ei ole mielipidettä: kohinanpoistoa ja restaurointia omassa
     ketjussa ei ole, eikä mallia voi toimittaa mukana. */
  more.append(settingRow({
    key: 'plugin',
    label: T('audio.pluginRow'),
    hint: T('audio.pluginRowHint'),
    value: audio.plugin_path ? pluginName(audio.plugin_path) : T('audio.pluginNone'),
    keys: ['plugin_workers'],
    body: (body, mark) => {
      /* Koneella voi olla satoja liitännäisiä, joten kenttä on kirjoitettava
         eikä valikko — datalist ehdottaa nimeltä. */
      const plug = document.createElement('label');
      plug.className = 'field';
      plug.append(Object.assign(document.createElement('span'),
        { textContent: T('audio.plugin') }));
      const plugInput = document.createElement('input');
      plugInput.type = 'text';
      plugInput.placeholder = T('audio.pluginHint');
      plugInput.setAttribute('list', 'plugin-names');
      plugInput.value = pluginName(audio.plugin_path);
      plugInput.addEventListener('change', () => {
        audio.plugin_path = pluginPath(plugInput.value);
        plugInput.value = pluginName(audio.plugin_path);
        /* Säätimet kuuluvat siihen liitännäiseen josta ne luettiin: toisen
           liitännäisen nimet eivät osu mihinkään, ja jos osuvat, ne osuvat
           väärään säätimeen. Palvelin tekee saman tarkistuksen. */
        audio.plugin_params = {};
        renderAudio();
  renderPackage();
        schedule(0);
      });
      plug.append(plugInput);
      body.append(plug);
      loadPlugins();
      earshotLine(body);
      if (!earshotState) loadEarshot();
      if (!audio.plugin_path) return;
      if (audio.plugin_path === EARSHOT) {
        /* Ei säätimiä, ei ikkunaa eikä paloja: se valitsee itse. Kysely
           tehdään silti, koska se kertoo jos ohjelmaa ei ole asennettu. */
        loadPluginParams(EARSHOT);
        body.append(Object.assign(document.createElement('p'),
          { className: 'muted small', textContent: T('audio.earshotHint') }));
        return;
      }
      renderPluginParams(body, audio);
      /* Liitännäinen käyttää yhtä ydintä ja on 97 % käsittelyn ajasta, joten
         palojen määrä on ainoa säädin joka vaikuttaa kestoon. Yläraja on
         koneen ytimet: useampi pala ei ole nopeampi, vain lyhyempi ja
         muistisyöpömpi. Nolla on automaattinen, ykkönen yhtenä palana. */
      whyKnob(body, {
        key: 'plugin_workers',
        label: T('audio.workers'),
        min: 0,
        max: state.cores || 8,
        step: 1,
        zero: T('audio.workersAuto', { n: state.workers_auto || 1 }),
      }, mark);
    },
  }).row);

  /* Ristivuodon vähennys. Ei säätimiä eikä pidä olla: suodin estimoidaan
     aineistosta ja tulos mitataan, ja kelpaamaton hylätään syyn kanssa.
     Säädin olisi tässä pelkkä tapa rikkoa se. */
  const preview = state.audio_preview || {};
  let debleedValue = audio.debleed ? T('audio.on') : T('audio.off');
  if (audio.debleed && preview.debleed && preview.debleed.length) {
    const okItems = preview.debleed.filter((d) => !d.reason && d.reduction_db > 0);
    if (okItems.length) {
      const avg = okItems.reduce((s, d) => s + d.reduction_db, 0) / okItems.length;
      debleedValue = `-${avg.toFixed(1)}${T('unit.db')}`;
    }
  }
  more.append(settingRow({
    key: 'debleed',
    label: T('audio.debleedRow'),
    hint: T('audio.debleedRowHint'),
    value: debleedValue,
    toggle: {
      checked: audio.debleed,
      onChange: (on) => { audio.debleed = on; renderAudio(); schedule(0); },
    },
    body: (body) => {
      body.append(Object.assign(document.createElement('p'),
        { className: 'why', textContent: T('audio.debleedHelp') }));
      if (audio.debleed && preview.debleed && preview.debleed.length) {
        const previewWrap = document.createElement('div');
        previewWrap.className = 'small';
        preview.debleed.forEach((d) => {
          const item = document.createElement('p');
          if (d.reason) {
            item.className = 'warn';
            item.textContent = `${d.target} ← ${d.source}: ` + T(`audio.debleed_${d.reason}`);
          } else {
            item.className = 'muted';
            item.textContent = `${d.target} ← ${d.source}: -${d.reduction_db.toFixed(1)} dB (${T('audio.debleedKeptSpeech')} ${(d.kept * 100).toFixed(1)} %)`;
          }
          previewWrap.append(item);
        });
        body.append(previewWrap);
      }
    },
  }).row);

  /* Vaimennus: kahdeksan säädintä ja yksi ajatus. Yksi niistä on makuasia,
     loput seitsemän ovat mitattuja ajoituksia. Ohjaus tulee samasta
     puheentunnistuksesta kuin esikatselupalkin värit. */
  const duckKeys = DUCK_KNOBS().map((k) => k.key);
  more.append(settingRow({
    key: 'duck',
    label: T('audio.duckRow'),
    hint: T('audio.duckRowHint'),
    value: audio.duck ? `${audio.duck_db}${T('unit.db')}` : T('audio.off'),
    keys: duckKeys,
    toggle: {
      checked: audio.duck,
      onChange: (on) => { audio.duck = on; renderAudio(); schedule(0); },
    },
    body: (body, mark) => {
      const reset = rowReset(duckKeys);
      DUCK_KNOBS().forEach((spec) => whyKnob(body, spec, () => {
        mark(); reset.refresh();
      }));
      body.append(reset.button);
    },
  }).row);

  /* Naksunpoisto. Kynnys on kalibroitu siitä montako löydöstä sekunnissa
     syntyy, ei tuntumasta — ks. audio/chain.py. */
  const declickKeys = DECLICK_KNOBS().map((k) => k.key);
  more.append(settingRow({
    key: 'declick',
    label: T('audio.declickRow'),
    hint: T('audio.declickRowHint'),
    value: audio.declick ? String(audio.declick_sensitivity) : T('audio.off'),
    keys: declickKeys,
    toggle: {
      checked: audio.declick,
      onChange: (on) => { audio.declick = on; renderAudio(); schedule(); },
    },
    body: (body, mark) => {
      DECLICK_KNOBS().forEach((spec) => whyKnob(body, spec, mark));
    },
  }).row);

  /* Äänekkyys. Jakelualustan lukema on määrittely eikä makuasia, ja se on
     ohjelman taso eikä yhden stemin. */
  const targets = state.loudness_targets || {};
  const named = Object.entries(targets)
    .find(([, v]) => Math.abs(v - audio.target_lufs) < 0.05);
  const loudKeys = AUDIO_KNOBS().map((k) => k.key);
  host.append(settingRow({
    key: 'loudness',
    label: T('audio.loudnessRow'),
    hint: T('audio.loudnessRowHint'),
    value: named ? `${T(`audio.target.${named[0]}`)} ${audio.target_lufs}`
                 : `${audio.target_lufs}${T('unit.lufs')}`,
    keys: loudKeys.concat(['program_target']),
    body: (body, mark) => {
      if (Object.keys(targets).length) {
        const field = document.createElement('label');
        field.className = 'field';
        field.append(Object.assign(document.createElement('span'),
          { textContent: T('audio.targetPreset') }));
        const select = document.createElement('select');
        Object.entries(targets).forEach(([name, value]) => {
          const opt = document.createElement('option');
          opt.value = String(value);
          opt.textContent = `${T(`audio.target.${name}`)} (${value} LUFS)`;
          if (Math.abs(value - audio.target_lufs) < 0.05) opt.selected = true;
          select.append(opt);
        });
        const custom = document.createElement('option');
        custom.value = '';
        custom.textContent = T('audio.targetCustom');
        if (!named) custom.selected = true;
        select.append(custom);
        select.addEventListener('change', () => {
          if (!select.value) return;      // «mukautettu» ei muuta mitään
          audio.target_lufs = Number(select.value);
          renderAudio();
  renderPackage();
          schedule(0);
        });
        field.append(select);
        body.append(field);
      }
      const reset = rowReset(loudKeys);
      AUDIO_KNOBS().forEach((spec) => whyKnob(body, spec, () => {
        mark(); reset.refresh();
      }));
      /* Tavoitetaso koskee ohjelmaa eikä yhtä stemiä: kaksi tavoitteeseen
         normalisoitua mikkiä summautuu sen yli. Ruutu on tavoitteen perässä,
         koska se kertoo mitä tavoite tarkoittaa. */
      const program = document.createElement('label');
      program.className = 'check';
      const programBox = document.createElement('input');
      programBox.type = 'checkbox';
      programBox.checked = !!audio.program_target;
      programBox.addEventListener('change', () => {
        audio.program_target = programBox.checked;
        renderAudio();
  renderPackage();
        schedule(0);
      });
      program.append(programBox, Object.assign(document.createElement('span'),
        { textContent: T('audio.programTarget') }));
      body.append(program);
      if (audio.program_target && preview.program_trim) {
        const trimNote = document.createElement('p');
        trimNote.className = 'why muted small';
        trimNote.textContent = T('audio.programTrimPreview', {
          trim: `${preview.program_trim > 0 ? '+' : ''}${preview.program_trim.toFixed(1)}`,
        });
        body.append(trimNote);
      }
      body.append(reset.button);
    },
  }).row);

  /* Tilaääni: kameran oma mikki matalalla omalla roolillaan. Valittavana
     ovat vain raidat joissa on ääntä. */
  const roomTrack = state.tracks.find((t) => t.key === audio.room_track);
  more.append(settingRow({
    key: 'room',
    label: T('audio.room'),
    hint: T('audio.roomRowHint'),
    value: roomTrack ? roomTrack.name : T('audio.roomOff'),
    keys: ['room_db'],
    body: (body, mark) => {
      const field = document.createElement('label');
      field.className = 'field';
      field.append(Object.assign(document.createElement('span'),
        { textContent: T('audio.room') }));
      const select = document.createElement('select');
      const none = document.createElement('option');
      none.value = ''; none.textContent = T('audio.roomOff');
      select.append(none);
      state.tracks.filter((t) => t.has_audio && t.has_video).forEach((t) => {
        const opt = document.createElement('option');
        opt.value = t.key; opt.textContent = t.name;
        if (audio.room_track === t.key) opt.selected = true;
        select.append(opt);
      });
      select.addEventListener('change', () => {
        audio.room_track = select.value;
        renderAudio();
  renderPackage();
        schedule(0);
      });
      field.append(select);
      body.append(field);
      if (audio.room_track) {
        ROOM_KNOBS().forEach((spec) => whyKnob(body, spec, mark));
      }
    },
  }).row);

  /* Kameran ääni ohjelmaraitana: vain kun yksikään raita ei ole mikki.
     Ilman mikkejä vienti riisui kameroilta äänen, ja leikkaus oli äänetön. */
  if (!state.tracks.some((t) => t.config && t.config.role === 'mic')) {
    const cams = state.tracks.filter((t) => t.has_video && t.has_audio);
    const chosen = cams.find((t) => t.key === audio.camera_audio);
    const shown = audio.camera_audio === 'off' ? T('audio.cameraOff')
      : audio.camera_audio === 'mics' ? T('audio.cameraMics')
        : (chosen ? chosen.name : T('audio.cameraAuto'));
    more.append(settingRow({
      key: 'camera',
      label: T('audio.camera'),
      hint: T('audio.cameraHint'),
      value: shown,
      keys: [],
      body: (body) => {
        const field = document.createElement('label');
        field.className = 'field';
        field.append(Object.assign(document.createElement('span'),
          { textContent: T('audio.camera') }));
        const select = document.createElement('select');
        select.id = 'camera-audio';
        /* "mics": jokaisen lähikuvan ääni on puhujansa mikki (etätallenne). */
        [['auto', T('audio.cameraAuto')], ['mics', T('audio.cameraMics')],
          ['off', T('audio.cameraOff')],
          ...cams.map((t) => [t.key, t.name])].forEach(([value, text]) => {
          const opt = document.createElement('option');
          opt.value = value; opt.textContent = text;
          if ((audio.camera_audio || 'auto') === value) opt.selected = true;
          select.append(opt);
        });
        select.addEventListener('change', () => {
          audio.camera_audio = select.value;
          renderAudio();
          schedule(0);
        });
        field.append(select);
        body.append(field);
      },
    }).row);
  }

  more.append(resetButton('audio', T('app.reset.audio')));
  host.append(more);

  const busy = !!(info.progress && info.progress.running);
  const note = document.createElement('p');
  note.className = 'muted small';
  if (busy) {
    const p = info.progress;
    /* Liitännäinen voi olla hidas — dxRevive noin 7x reaaliaika — joten
       pelkkä 2/4 ei riitä kertomaan paljonko vielä menee. Palkki kertoo
       painotetun osuuden, vaiheen nimi sen miksi se liikkuu hitaasti. */
    host.append(progressBar(p.fraction));
    const eta = p.eta ? T('audio.left', { time: fmtLeft(p.eta) }) : '';
    const stage = p.stage ? ' · ' + T(`audio.stage.${p.stage}`) : '';
    note.textContent = `${p.done}/${p.total}`
      + (p.current ? ' · ' + p.current : '') + stage + eta;
  } else if (info.errors && info.errors.length) {
    note.className = 'warn';
    note.textContent = info.errors.join('\n');
  } else if (info.ready) {
    /* Nosto näkyviin: se nostaa myös pohjakohinaa, eikä sitä saa tehdä
       huomaamatta. +26 dB kertoo enemmän kuin "valmis". */
    const gains = Object.values(info.gains || {});
    const lift = gains.length
      ? T('audio.readyGain', { low: Math.min(...gains).toFixed(1),
                               high: Math.max(...gains).toFixed(1) })
      : '';
    /* Mitattu trimmi näkyviin: ilman sitä stemi mittaa tavoitteen alle ja
       se näyttää virheeltä. */
    const trim = info.program_trim
      ? T('audio.readyProgram', { db: info.program_trim.toFixed(1) })
      : '';
    /* Vanhentuneet erikseen: «4 valmiina» ja «4 valmiina, 2 niistä eri
       asetuksilla» ovat eri tilanteita, ja jälkimmäinen on se jossa
       painiketta kannattaa painaa. */
    const stale = Math.max(0, (info.expected || 0) - (info.fresh || 0));
    note.textContent = T('audio.ready', { n: info.ready })
      + (info.room ? T('audio.readyRoom', { n: info.room }) : '') + lift + trim
      + (stale ? T('audio.readyStale', { n: stale }) : T('audio.readyTail'));
  } else {
    note.textContent = T('audio.idle');
  }
  host.append(note);
}

/* Käsittelypainike, joka muistaa mitä on jo tehty.

   Kolme tilaa, jotka näyttivät ennen samalta. Ajossa: palkki ja «Käsitellään».
   Jotain tekemättä: «Käsittele ääni». Kaikki ajan tasalla: painike kertoo sen
   eikä kutsu painamaan — ja jos silti painetaan, se kysyy ensin. Ajo maksaa
   minuutteja, eikä sitä saa aloittaa vahingossa siksi että painike näytti
   samalta kuin ennen työtä.

   Oma funktionsa siksi, että `send()` vaihtaa tämän yksin: koko paneelin
   piirtäminen uudestaan kesken liu'un vaihtaisi raahattavan säätimen alta. */
function mixButton(info) {
  const busy = !!(info.progress && info.progress.running);
  const expected = info.expected || 0;
  const done = expected > 0 && (info.fresh || 0) >= expected;

  const wrap = document.createElement('span');
  wrap.id = 'mix-run';
  wrap.className = 'mix-run';

  const run = document.createElement('button');
  run.className = 'soft';
  if (busy) {
    const p = info.progress || {};
    const percent = Math.round((p.fraction || 0) * 100);
    const label = `${T('audio.running')} ${percent} %`;
    run.textContent = T('audio.run');
    setBusy(run, true, label);
    const stageName = p.stage ? ` · ${T(`audio.stage.${p.stage}`)}` : '';
    run.title = `${p.done}/${p.total}${p.current ? ' · ' + p.current : ''}${stageName}${p.eta ? ' · ' + T('audio.left', { time: fmtLeft(p.eta) }) : ''}`;
    wrap.append(run);

    const bar = progressBar(p.fraction);
    bar.title = run.title;
    wrap.append(bar);
    /* Pysäytys: käsittely on minuutteja, ja väärillä asetuksilla aloitettu
       ajo on voitava keskeyttää. Valmiiksi ehtineet tiedostot jäävät. */
    const stop = document.createElement('button');
    stop.className = 'ghost small';
    stop.textContent = T('app.stop');
    stop.addEventListener('click', () => stopJob('/api/mix/stop', stop));
    wrap.append(stop);
    return wrap;
  }
  if (done && !mixConfirm) {
    run.textContent = T('audio.runDone', { n: expected });
    run.classList.add('done');
    run.addEventListener('click', () => { mixConfirm = true; swapMixButton(); });
    wrap.append(run);
    return wrap;
  }
  if (done && mixConfirm) {
    run.textContent = T('audio.runAgain');
    run.classList.add('warn');
    run.addEventListener('click', () => { mixConfirm = false; runMix(true); });
    const cancel = document.createElement('button');
    cancel.className = 'soft';
    cancel.textContent = T('app.cancel');
    cancel.addEventListener('click', () => { mixConfirm = false; swapMixButton(); });
    wrap.append(run, cancel);
    return wrap;
  }
  /* Vanhentuneiden määrä **nappiin**, ei vain paneelin selitteeseen: nappi
     on nyt otsikkorivillä ja selite paneelissa, ja juuri se luku on syy
     painaa. Ilman sitä nappi näyttäisi samalta riippumatta siitä onko työ
     tekemättä vai tehty eri asetuksilla. */
  const stale = Math.max(0, expected - (info.fresh || 0));
  run.textContent = (stale && (info.fresh || 0) > 0)
    ? T('audio.runStale', { n: stale }) : T('audio.run');
  if (stale && (info.fresh || 0) > 0) run.classList.add('warn');
  run.addEventListener('click', () => runMix(false));
  wrap.append(run);
  return wrap;
}

/* Käsittelynappi otsikkoriville, «Vie XML»:n viereen.

   Se ei ole ääniasetus vaan **toimenpide**, ja toimenpiteet ovat siellä
   missä vientikin: paneelissa päätetään mitä käsittely tekee, otsikossa
   päätetään tehdäänkö se. Sama jako kuin leikkauspaneelin ja «Vie XML»:n
   välillä.

   Painavampi syy on tila. Nappi kertoo montako tiedostoa on tehty eri
   asetuksilla, ja se on juuri se tieto jonka tarvitsee viennin hetkellä.
   Äänipaneelin pohjalla — oikeassa kiskossa, taitteen alla — se oli
   näkymättömissä silloin kun sillä oli väliä, ja vienti raa'alla äänellä
   näyttää onnistuneelta kunnes joku kuuntelee. */
function renderMixButton() {
  const host = $('mix-host');
  if (!host) return;
  host.textContent = '';
  if (!state.audio || !state.audio.enabled) return;
  host.append(mixButton(state.mix || {}));
}

/* Vaihtaa pelkän painikkeen paikallaan. Ks. mixButton: paneelia ei piirretä
   uudestaan, koska säätimiä saatetaan juuri raahata. */
function swapMixButton() {
  const old = $('mix-run');
  if (old && state && state.mix) old.replaceWith(mixButton(state.mix));
}

/* Edistymispalkki. Osuus on painotettu tiedostokoolla ja vaiheella, joten se
   liikkuu myös tunnin mittaisen tiedoston aikana. Ilman osuutta palkki on
   määrittelemättömässä tilassa — silloin liike kertoo vain että jokin käy,
   mikä on silti enemmän kuin liikkumaton palkki. */
function progressBar(fraction) {
  const wrap = document.createElement('div');
  wrap.className = 'progress';
  const fill = document.createElement('div');
  fill.setAttribute('role', 'progressbar');
  fill.setAttribute('aria-label', T('app.progress'));
  fill.setAttribute('aria-valuemin', '0');
  fill.setAttribute('aria-valuemax', '100');
  if (typeof fraction === 'number' && fraction >= 0) {
    const percent = Math.min(100, Math.max(0, Math.round(fraction * 100)));
    fill.className = 'progress-fill';
    fill.setAttribute('aria-valuenow', String(percent));
    fill.style.transform = `translateX(${Math.max(1, percent) - 100}%)`;
  } else {
    fill.className = 'progress-fill indeterminate';
  }
  wrap.append(fill);
  return wrap;
}

/* Paluu tehdasasetuksiin. Säätimiä on kolmisenkymmentä ja ne periytyvät
   seuraavaan jaksoon, joten yhdestä huonosta arvosta ei muuten pääse
   takaisin. Roolit ja puhujat jäävät: ne ovat työtä, eivät säätöä. */
async function resetSection(which) {
  const data = await (await fetch('/api/defaults')).json();
  if (which === 'globals') {
    const name = state.globals.project_name;
    state.globals = data.globals;
    state.globals.project_name = name;
    renderGlobals();
  } else {
    const keep = { room_track: state.audio.room_track,
                   plugin_path: state.audio.plugin_path,
                   plugin_params: state.audio.plugin_params,
                   enabled: state.audio.enabled };
    state.audio = Object.assign(data.audio, keep);
    renderAudio();
  renderPackage();
  }
  schedule(0);
}

function resetButton(which, title) {
  const button = document.createElement('button');
  button.className = 'ghost small';
  button.type = 'button';
  button.textContent = title;
  button.addEventListener('click', () => resetSection(which));
  return button;
}

/* Liitännäisluettelo haetaan kerran; se on sama koko koneella. */
async function loadPlugins() {
  if (pluginList) return;
  try {
    pluginList = (await (await fetch('/api/plugins')).json()).plugins || [];
  } catch (err) {
    pluginList = [];
    return;
  }
  $('plugin-names').innerHTML = pluginList
    .map((p) => `<option value="${p.name.replace(/"/g, '&quot;')}">`).join('');
}

/* Asennus- tai päivitysnappi, kun Earshot puuttuu, on vanhempi kuin sovellus hyväksyy tai
   toimii mutta uudempaa suositellaan. Valmiista ja itse asennetusta ei sanota mitään. */
function earshotLine(host) {
  const now = earshotState;
  if (!now || !['missing', 'old', 'outdated', 'installing'].includes(now.state)) return;
  const make = (tag, props) => Object.assign(document.createElement(tag), props);
  const line = make('div', { className: 'earshot-line' });
  line.append(make('p', { className: 'muted small', textContent: now.running ? T('earshot.installing')
    : T(`earshot.${now.state}`, { version: now.version, needed: now.needed, wanted: now.wanted }) }));
  const button = make('button', { type: 'button', className: 'soft',
    textContent: T(['old', 'outdated'].includes(now.state) ? 'earshot.update' : 'earshot.install') });
  button.addEventListener('click', installEarshot);
  if (now.running) setBusy(button, true, T('earshot.busy'));
  line.append(button);
  if (now.running) {
    const stop = make('button', { type: 'button', className: 'soft', textContent: T('app.cancel') });
    stop.addEventListener('click', cancelEarshot);
    line.append(stop);
  }
  if (now.error) line.append(make('p', { className: 'error small', textContent: now.error }));
  host.append(line);
}

async function loadEarshot() {
  const before = earshotState;
  try {
    const answer = await fetch('/api/earshot');
    if (!answer.ok) return;
    earshotState = await answer.json();
  } catch (err) {
    if (before && before.running) setTimeout(loadEarshot, 2000);   // yksi hukkunut kysely ei ole loppu
    return;
  }
  if (earshotState.running) setTimeout(loadEarshot, 2000);
  if (earshotState.state === 'ready' && before && before.state !== 'ready') {
    pluginList = null; delete pluginParams[EARSHOT];
    if (earshotWanted && !state.audio.plugin_path) {
      state.audio.plugin_path = EARSHOT; schedule(0);
    }
    earshotWanted = false;
    banner('');
    showToast(T('earshot.ready', { version: earshotState.version }));
  }
  if (JSON.stringify(before) !== JSON.stringify(earshotState)) renderAudio();
}

async function installEarshot() {
  try {
    const answer = await fetch('/api/earshot/install', { method: 'POST' });
    if (!answer.ok) { banner((await answer.json()).detail || T('app.unknownError'), true); return; }
  } catch (err) {
    banner(T('app.noServer', { error: err.message }), true);
    return;
  }
  await loadEarshot();
}

async function cancelEarshot() {
  try {
    await fetch('/api/earshot/cancel', { method: 'POST' });
  } catch (err) {
    banner(T('app.noServer', { error: err.message }), true);
    return;
  }
  await loadEarshot();
}

function pluginName(path) {
  if (!path) return '';
  if (path === EARSHOT) return 'Earshot';
  const hit = (pluginList || []).find((p) => p.path === path);
  return hit ? hit.name : path.split('/').pop().replace(/\.(vst3|component)$/, '');
}

function pluginPath(name) {
  const wanted = name.trim();
  if (!wanted) return '';
  const hit = (pluginList || []).find((p) => p.name === wanted);
  return hit ? hit.path : '';
}

/* Liitännäisen omat säätimet. Luettelo tulee palvelimelta, koska se joutuu
   lataamaan liitännäisen — sekunteja, eikä sitä tehdä kaikille 800:lle.
   Vastaus jää polun mukaan talteen: liitännäinen ei muutu ajon aikana. */
async function loadPluginParams(path) {
  if (!path || pluginParams[path]) return;
  pluginParams[path] = 'loading';
  try {
    const response = await fetch('/api/plugin-params?path='
                                 + encodeURIComponent(path));
    const data = await response.json();
    pluginParams[path] = (response.ok && data && data.params) ? data : 'error';
    if (!response.ok) {
      /* Palvelin on jo tyhjentänyt valinnan projektista; sama täällä, ettei
         seuraava tallennus kirjoita sitä takaisin. */
      if (path === EARSHOT) { earshotWanted = true; loadEarshot(); }
      if (state.audio.plugin_path === path) {
        state.audio.plugin_path = '';
        state.audio.plugin_state = '';
        state.audio.plugin_params = {};
      }
      banner((data && data.detail) || T('audio.pluginLoading'), true);
    }
  } catch (err) {
    pluginParams[path] = 'error';
  }
  renderAudio();
  renderPackage();
}

/* Säätimet ruudulle. Arvo on liitännäisen omassa yksikössä — desibeliä,
   prosenttia, hertsiä sen mukaan mitä liitännäinen sanoo — eikä 0–1-raakana,
   koska raaka-arvon ja näkyvän luvun välinen muunnos ei ole aina lineaarinen
   ja pedalboard osaa sen itse.

   Asetuksiin kirjoitetaan vain koskettu säädin. Koskematon jää liitännäisen
   omaan oletukseen, jolloin asetustiedostoon ei jää kymmeniä rivejä
   arvoja jotka ovat oletuksia joka tapauksessa. */
function renderPluginParams(host, audio) {
  const cached = pluginParams[audio.plugin_path];
  if (!cached || cached === 'loading') {
    loadPluginParams(audio.plugin_path);
    host.append(Object.assign(document.createElement('p'),
      { className: 'muted small', textContent: T('audio.pluginLoading') }));
    return;
  }
  /* h3 kuten muutkin osion otsikot: tyyli on jo olemassa eikä tähän
     tarvita uutta. */
  const head = document.createElement('h3');
  head.textContent = T('audio.pluginParams');
  host.append(head);

  /* Liitännäisen oma ikkuna. Tämä ei ole mukavuus vaan ainoa tie osaan
     asetuksista: dxRevive julkaisee neljä parametria, eikä mallin valinta
     ole yksikään niistä. Ilman tätä ajetaan aina oletusmallia. */
  const editor = document.createElement('button');
  editor.type = 'button';
  editor.className = 'ghost';
  editor.textContent = T('audio.pluginEditor');
  editor.addEventListener('click', async () => {
    editor.disabled = true;
    editor.textContent = T('audio.pluginEditorOpen');
    try {
      const response = await fetch('/api/plugin-editor', { method: 'POST' });
      const data = await response.json().catch(() => null);
      if (!response.ok) throw new Error((data && data.detail) || '');
      /* Säätimet ovat voineet muuttua liitännäisen omassa ikkunassa, joten
         koko tila korvataan eikä vain merkitä talletetuksi. Välimuisti
         tyhjennetään samalla: liitännäisen lukemat ovat voineet muuttua. */
      state = data;
      pluginParams = {};
      renderAudio();
  renderPackage();
      return;
    } catch (err) {
      editor.textContent = (err && err.message) || T('audio.pluginEditorFailed');
    }
    editor.disabled = false;
  });
  host.append(editor);
  if (audio.plugin_state) {
    host.append(Object.assign(document.createElement('p'),
      { className: 'muted small', textContent: T('audio.pluginStateSaved') }));
  }
  if (cached === 'error') {
    host.append(Object.assign(document.createElement('p'),
      { className: 'warn', textContent: T('audio.pluginFailed') }));
    return;
  }
  const specs = cached.params || [];
  if (!specs.length) {
    host.append(Object.assign(document.createElement('p'),
      { className: 'muted small', textContent: T('audio.pluginNoParams') }));
    return;
  }
  const values = audio.plugin_params || (audio.plugin_params = {});
  const set = (name, value) => { values[name] = value; schedule(); };
  specs.forEach((spec) => {
    const value = (spec.name in values) ? values[spec.name] : spec.value;
    if (spec.type === 'bool') {
      const label = document.createElement('label');
      label.className = 'check';
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = !!value;
      box.addEventListener('change', () => set(spec.name, box.checked));
      label.append(box, Object.assign(document.createElement('span'),
        { textContent: spec.label }));
      host.append(label);
    } else if (spec.type === 'choice') {
      const field = document.createElement('label');
      field.className = 'field';
      field.append(Object.assign(document.createElement('span'),
        { textContent: spec.label }));
      const select = document.createElement('select');
      (spec.choices || []).forEach((choice) => {
        const opt = document.createElement('option');
        opt.value = choice; opt.textContent = choice;
        if (choice === value) opt.selected = true;
        select.append(opt);
      });
      select.addEventListener('change', () => set(spec.name, select.value));
      field.append(select);
      host.append(field);
    } else {
      host.append(knob({ key: spec.name, label: spec.label, min: spec.min,
                         max: spec.max, step: spec.step,
                         unit: spec.units ? ' ' + spec.units : '' },
                       Number(value), (v) => set(spec.name, v)));
    }
  });
  /* Katkaisu sanotaan ääneen: hiljainen katkaisu näyttäisi siltä ettei
     liitännäisessä ole enempää säädettävää. */
  if (cached.total > specs.length) {
    host.append(Object.assign(document.createElement('p'),
      { className: 'muted small',
        textContent: T('audio.pluginMore', { n: cached.total - specs.length }) }));
  }
  const defaults = document.createElement('button');
  defaults.className = 'ghost small';
  defaults.type = 'button';
  defaults.textContent = T('audio.pluginDefaults');
  defaults.addEventListener('click', () => {
    audio.plugin_params = {};
    renderAudio();
  renderPackage();
    schedule(0);
  });
  host.append(defaults);
}

/* Jäljellä oleva aika lyhyesti: minuutit riittävät, sekunnit eivät auta. */
function fmtLeft(seconds) {
  if (seconds < 90) return T('unit.sec', { n: Math.round(seconds) });
  return T('unit.min', { n: Math.round(seconds / 60) });
}

/* Käsittelyn käynnistys ja edistymisen seuranta. */
async function runMix(force) {
  try {
    clearTimeout(pending);
    await send();
    const response = await fetch('/api/mix', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload(), force: !!force }),
    });
    const data = await response.json();
    if (!response.ok) {
      banner(data.detail || T('audio.startFailed'), true);
      return;
    }
    banner('');
    watchMix(true);
  } catch (err) {
    banner(T('audio.failed', { error: err.message }), true);
  }
}

/* Käsittely on palvelimen taustasäie, ei selaimen. Sivun lataus tai
   uudelleenluku kesken ajon jättäisi palkin paikalleen, joten seuranta
   käynnistetään myös silloin kun se oli jo käynnissä ennen tuloa. */
function watchMixIfRunning() {
  if (state.mix && state.mix.progress && state.mix.progress.running) watchMix();
}

function watchMix(announce) {
  clearInterval(mixTimer);
  mixTimer = setInterval(async () => {
    const data = await (await fetch('/api/state')).json();
    noteGeneratedAvailability(data);
    state.mix = data.mix;
    /* Otsikon nappi ensin ja erikseen: paneelin piirto voi jäädä väliin, ja
       viimeinen kysely (ajo valmis) on ainoa joka kertoo lopputuloksen. */
    renderMixButton();
    pollRender++;
    try { renderAudio(); } finally { pollRender--; }
  renderPackage();
    if (data.mix.progress.running) return;
    clearInterval(mixTimer);
    /* Ajo jolla ei ollut mitään tehtävää on ohi ennen ensimmäistä kyselyä:
       palkki ei ehdi näkyä eikä teksti muutu. Ilman tätä painike näyttää
       siltä ettei se tee mitään. */
    if (!announce) return;
    if (data.mix.errors && data.mix.errors.length) return;
    /* `processed` on tämän ajon luku: `run_mix` korvaa koko tuloksen. */
    const done = data.mix.processed || 0;
    banner(done > 0 ? T('audio.done', { n: done }) : T('audio.nothingToDo'));
  }, 700);
}

/* ------------------------------------------------------------ esikatselu */

function colorFor(index) {
  return index < 0 ? css(WIDE_COLOR) : css(SPEAKER_COLORS[index % SPEAKER_COLORS.length]);
}

/* Valitun kuvan väri. Palvelin numeroi ryhmäkuvat puhujien perään, joten
   ilman tätä ryhmäkuva saisi jonkun puhujan värin — väärä ihminen palkissa
   eikä mitään virhettä. */
function shotColor(value, preview) {
  const data = preview || (latest && latest.preview) || {};
  const shots = data.shots || [];
  const shot = shots.find((item) => item.index === value);
  if (shot) {
    if (shot.context) return colorFor(-1);
    if ((shot.covers || []).length > 1) {
      const groups = shots.filter((item) => !item.context
        && (item.covers || []).length > 1);
      const groupIndex = groups.findIndex((item) => item.index === value);
      return css(GROUP_COLORS[groupIndex % GROUP_COLORS.length]);
    }
    return shot.covers && shot.covers.length
      ? colorFor(speakerIndex(shot.covers[0])) : colorFor(value);
  }
  const groups = data.groups || [];
  const at = groups.findIndex((g) => g.index === value);
  return at >= 0 ? css(GROUP_COLORS[at % GROUP_COLORS.length]) : colorFor(value);
}

/* Leikkauslistan nimestä palkin arvo: laaja, ryhmäkuva tai puhuja. */
function labelIndex(label, key) {
  if (latest && label === latest.wide_label) return -1;
  const shots = (latest && latest.preview && latest.preview.shots) || [];
  const shot = (key && shots.find((item) => item.key === key))
    || shots.find((item) => item.label === label);
  if (shot) return shot.index;
  const groups = (latest && latest.preview && latest.preview.groups) || [];
  const group = groups.find((g) => g.label === label);
  return group ? group.index : speakerIndex(label);
}

/* Esikatselupalkki: rivi per puhuja (kuka on äänessä) ja alimpana valittu kuva.
   Piirretään devicePixelRatiolla, jotta viivat eivät sumene Retinalla. */
/* Esikatselun zoomaus, pelkkää katselua varten — leikkaaminen tapahtuu
   Final Cutissa.

   Syy on erottelukyky, ei mukavuus. Koko ohjelma 1400 sarakkeessa on 3,3 s
   sarake: mitattuna 791 leikkausta eli 1,8 saraketta kutakin, ja 1,6 s:n
   reaktiokuva on **puoli saraketta**. Yleiskuvana palkki kertoo rytmin,
   mutta sijaintia siitä ei voi lukea, koska sekunti ei ole siinä mitään.

   Ikkuna on palvelimen puolella, koska tiivistys on siellä: sama sarakemäärä
   pienemmän ikkunan yli *on* tarkempi kuva, eikä selaimeen tarvitse lähettää
   koko ruudukkoa. */
let previewWindow = null;   // [alku, loppu] ohjelma-aikaa, tai null = kaikki
let windowTimer = 0;
/* Viimeksi piirretty palkki ja se ikkuna jota se esittää. Zoomatessa se
   venytetään uuteen ikkunaan heti, ja tarkka versio korvaa sen kun
   palvelin vastaa. Ilman tätä palkki seisoo paikallaan koko rullauksen
   ajan ja hyppää vasta lopuksi — mikä on juuri se mikä tuntuu rikkinäiseltä. */
let barCache = null;

const MIN_WINDOW = 4.0;     // lyhin katseltava jakso, s

function renderProgramRange() {
  const inField = $('range-in'), outField = $('range-out');
  const full = latest && latest.program;
  if (!full) return;
  const active = document.activeElement;
  if (active !== inField) {
    inField.value = programRange[0] == null ? '' : Math.max(0, programRange[0] - full.start).toFixed(2);
  }
  if (active !== outField) {
    outField.value = programRange[1] == null ? '' : Math.max(0, programRange[1] - full.start).toFixed(2);
  }
  const overlay = $('range-overlay');
  /* Luvut ja tyhjennys vasta kun rajaus on: levossa ne olivat kolme tyhjää säädintä. */
  const none = programRange[0] == null && programRange[1] == null;
  $('range-fields').classList.toggle('hidden', none);
  if (none) {
    overlay.classList.add('hidden');
    return;
  }
  overlay.classList.remove('hidden');
  const viewStart = latest.preview && latest.preview.view_start != null
    ? latest.preview.view_start : (previewWindow ? previewWindow[0] : full.start);
  const viewEnd = latest.preview && latest.preview.view_end != null
    ? latest.preview.view_end : (previewWindow ? previewWindow[1] : full.end);
  const span = Math.max(0.001, viewEnd - viewStart);
  const left = Math.max(0, Math.min(100, ((programRange[0] ?? full.start) - viewStart) / span * 100));
  const right = Math.max(left, Math.min(100, ((programRange[1] ?? (full.start + full.duration)) - viewStart) / span * 100));
  $('range-shade').style.left = `${left}%`;
  $('range-shade').style.width = `${right - left}%`;
  $('range-in-handle').style.left = `${left}%`;
  $('range-out-handle').style.left = `${right}%`;
  if (typeof renderPlayhead === 'function') renderPlayhead();
}

function setProgramMark(which, at) {
  const full = latest && latest.program;
  if (!full) return;
  if (which === 'in') {
    programRange[0] = Math.max(full.start, Math.min(at, full.start + full.duration));
    if (programRange[1] != null && programRange[0] >= programRange[1]) programRange[1] = null;
  } else {
    programRange[1] = Math.max(full.start, Math.min(at, full.start + full.duration));
    if (programRange[0] != null && programRange[1] <= programRange[0]) programRange[0] = null;
  }
  renderProgramRange();
  schedule(0);
}

function readProgramRangeFields() {
  const full = latest && latest.program;
  if (!full) return;
  const inValue = $('range-in').value.trim();
  const outValue = $('range-out').value.trim();
  programRange = [
    inValue === '' ? null : full.start + Number(inValue),
    outValue === '' ? null : full.start + Number(outValue),
  ];
  renderProgramRange();
  schedule(0);
}

function setPreviewWindow(next) {
  const full = latest && latest.program;
  if (!full) return;
  if (next) {
    const lo = Math.max(full.start, Math.min(next[0], full.start + full.duration));
    const hi = Math.min(full.start + full.duration, Math.max(next[1], lo + MIN_WINDOW));
    previewWindow = (hi - lo >= full.duration - 0.001) ? null : [lo, hi];
  } else {
    previewWindow = null;
  }
  /* Piirretään heti nykyisellä datalla, jotta liike tuntuu välittömältä, ja
     pyydetään tarkempi versio vasta kun liike pysähtyy. Ilman viivettä
     jokainen rullauksen pykälä olisi oma pyyntönsä. */
  nudgeBar();
  renderRuler();
  clearTimeout(windowTimer);
  windowTimer = setTimeout(() => schedule(0), 110);
}

/* Venyttää välimuistissa olevan kuvan uuteen ikkunaan. Sumea lähennettäessä,
   tarkka loitonnettaessa — molemmissa oikeassa kohdassa, mikä on ainoa asia
   jolla on väliä ennen kuin tarkka versio saapuu. */
function nudgeBar() {
  endFlash();                          // kehykset ovat vanhan ikkunan kohdilla
  const canvas = $('bar');
  if (!barCache || !canvas || !latest || !latest.program) return;
  const full = latest.program;
  const view = previewWindow || [full.start, full.start + full.duration];
  const span = barCache.end - barCache.start;
  if (!(span > 0)) return;
  const ctx = canvas.getContext('2d');
  const ratio = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = canvas.height / ratio;
  const left = ((view[0] - barCache.start) / span) * barCache.bitmap.width;
  const right = ((view[1] - barCache.start) / span) * barCache.bitmap.width;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.imageSmoothingEnabled = false;
  try {
    ctx.drawImage(barCache.bitmap, left, 0, Math.max(1, right - left),
                  barCache.bitmap.height, 0, 0, width * ratio, height * ratio);
  } catch (err) { /* tyhjä välimuisti: tarkka versio tulee kohta */ }
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
}

function bindZoom(canvas) {
  if (canvas._zoomed) return;
  canvas._zoomed = true;
  canvas.addEventListener('wheel', (event) => {
    const full = latest && latest.program;
    if (!full) return;
    event.preventDefault();
    const view = previewWindow || [full.start, full.start + full.duration];
    const rect = canvas.getBoundingClientRect();
    const at = view[0] + (view[1] - view[0]) * ((event.clientX - rect.left) / rect.width);
    /* Rullan askel rajataan. Ohjauslevy lähettää suuria deltoja tiheään,
       ja rajaamaton eksponentti hyppäsi koko ohjelmasta sekunteihin
       yhdellä eleellä — se on se «liikaa» jonka käyttäjä näkee. Katolla
       yksi tapahtuma muuttaa mittakaavaa enintään noin kuusi prosenttia,
       jolloin ele on jatkuva eikä hyppy. */
    const stepped = Math.max(-40, Math.min(40, event.deltaY));
    const factor = Math.exp(stepped * 0.0015);
    setPreviewWindow([at - (at - view[0]) * factor, at + (view[1] - at) * factor]);
  }, { passive: false });

  let dragging = null;
  canvas.addEventListener('pointerdown', (event) => {
    if (!previewWindow) return;          // koko ohjelmassa ei ole mitä panoroida
    dragging = { x: event.clientX, view: previewWindow.slice() };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', (event) => {
    if (!dragging) return;
    const rect = canvas.getBoundingClientRect();
    const span = dragging.view[1] - dragging.view[0];
    const shift = -((event.clientX - dragging.x) / rect.width) * span;
    setPreviewWindow([dragging.view[0] + shift, dragging.view[1] + shift]);
  });
  const stop = () => { dragging = null; };
  canvas.addEventListener('pointerup', stop);
  canvas.addEventListener('pointercancel', stop);
  canvas.addEventListener('dblclick', () => setPreviewWindow(null));
}

function drawBar() {
  const canvas = $('bar');
  const preview = latest && latest.preview;
  const ratio = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  /* Reaktiorivi vain jos niitä on: tyhjä kaistale palkin alla lupaisi
     ominaisuutta jota ei ole mitattu. */
  const shots = (preview && preview.reactions) || [];
  /* -1 = tyhjä, -2 = laaja, 0.. = puhuja. Reaktiokuva ei aina näytä sitä
     kasvoa joka mitattiin, joten «negatiivinen» ei enää tarkoita tyhjää. */
  const hasShots = shots.some((v) => v !== -1);
  const hasSilence = !!(preview && state.audio && state.audio.silence_pass);
  const hasPackage = !!(preview && preview.package && preview.package.length);
  const rows = preview ? preview.speakers.length + 1 + (hasShots ? 1 : 0)
    + (hasSilence ? 1 : 0) + (hasPackage ? 1 : 0) : 1;
  const rowHeight = 22, gap = 4, shotHeight = 10;
  const height = (rows - (hasShots ? 1 : 0)) * rowHeight
    + (hasShots ? shotHeight : 0) + (rows - 1) * gap + 8;
  canvas.style.height = height + 'px';
  /* Rivien nimet HTML:nä palkin vieressä: päällä ne peittivät jakson alun. Puhujan
     nimi on täytetty lappu hänen värissään (Selkeä, Names on the content), joten
     selite ei toista sitä. */
  const labels = $('lane-labels');
  labels.textContent = '';
  if (preview) {
    const names = preview.speakers.map((sp) => sp.name)
      .concat(T('lane.picture'), hasSilence ? T('lane.silence') : [],
              hasPackage ? T('lane.package') : [], hasShots ? T('lane.reactions') : []);
    names.forEach((name, row) => {
      const label = document.createElement('span');
      label.textContent = name;
      label.title = name;
      const speaker = preview.speakers[row];
      if (speaker) {
        const n = speaker.index % SPEAKER_COLORS.length;
        label.className = 'lane-name';
        label.style.background = `var(--track-${n}-label)`;
        label.style.color = `var(--track-${n}-body)`;
      }
      label.style.top = `${4 + row * (rowHeight + gap)}px`;
      labels.append(label);
    });
  }
  canvas.width = Math.max(1, Math.round(width * ratio));
  canvas.height = Math.round(height * ratio);
  bindZoom(canvas);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, width, height);
  if (!preview || !width) return;

  const columns = preview.columns;
  const step = width / columns;

  preview.speakers.forEach((sp, row) => {
    const y = 4 + row * (rowHeight + gap);
    ctx.fillStyle = css('--surface-lane');
    ctx.fillRect(0, y, width, rowHeight);
    ctx.fillStyle = colorFor(sp.index);
    for (let i = 0; i < columns; i++) {
      /* Korkeus = kuinka suuren osan sarakkeesta puhuja puhui. */
      const tall = sp.active[i] ? Math.max(2, sp.active[i] * rowHeight) : 0;
      if (tall) ctx.fillRect(i * step, y + rowHeight - tall, Math.max(step, 1), tall);
    }
  });

  const y = 4 + preview.speakers.length * (rowHeight + gap);
  pictureRow = { top: y, bottom: y + rowHeight };
  ctx.fillStyle = css('--surface-lane');
  ctx.fillRect(0, y, width, rowHeight);
  for (let i = 0; i < columns; i++) {
    const value = preview.chosen[i];
    ctx.fillStyle = shotColor(value === preview.wide_value ? -1 : value, preview);
    ctx.fillRect(i * step, y, Math.max(step, 1), rowHeight);
  }
  // Leikkausrajat ohuina viivoina, kun kuvat ovat viivaa selvästi leveämpiä: koko
  // jaksossa viivoja oli 156 ja rivi näytti viivakoodilta. Väri kertoo vaihdon silti.
  ctx.fillStyle = css('--surface-app');
  ctx.globalAlpha = 0.55;
  const cuts = [];
  for (let i = 1; i < columns; i++) {
    if (preview.chosen[i] !== preview.chosen[i - 1]) cuts.push(i);
  }
  if (width / (cuts.length + 1) >= 16) {
    cuts.forEach((i) => ctx.fillRect(i * step, y, 1, rowHeight));
  }
  ctx.globalAlpha = 1;

  let lowerY = y + rowHeight + gap;
  if (hasSilence) {
    ctx.fillStyle = css('--surface-lane');
    ctx.fillRect(0, lowerY, width, rowHeight);
    const viewStart = preview.view_start;
    const viewEnd = preview.view_end;
    const viewDuration = Math.max(0.001, viewEnd - viewStart);
    (preview.silence || []).forEach((span) => {
      const left = Math.max(0, (span.start - viewStart) / viewDuration * width);
      const right = Math.min(width, (span.end - viewStart) / viewDuration * width);
      const fadePx = span.fade / viewDuration * width;
      ctx.fillStyle = css('--warn');
      ctx.globalAlpha = 0.25;
      ctx.fillRect(left, lowerY, Math.min(fadePx, right - left), rowHeight);
      ctx.fillRect(Math.max(left, right - fadePx), lowerY,
        Math.min(fadePx, right - left), rowHeight);
      ctx.globalAlpha = 0.82;
      ctx.fillRect(left + Math.min(fadePx, right - left), lowerY,
        Math.max(0, right - left - 2 * fadePx), rowHeight);
      ctx.globalAlpha = 1;
    });
    lowerY += rowHeight + gap;
  }

  /* Paketin kortit ja pohjat omana rivinään, samassa aikapohjassa kuin
     hiljaisuusjaksot: esikatselu näyttää sijoittelun ennen vientiä. */
  if (hasPackage) {
    ctx.fillStyle = css('--surface-lane');
    ctx.fillRect(0, lowerY, width, rowHeight);
    const viewStart = preview.view_start;
    const viewEnd = preview.view_end;
    const viewDuration = Math.max(0.001, viewEnd - viewStart);
    preview.package.forEach((span) => {
      const left = Math.max(0, (span.start - viewStart) / viewDuration * width);
      const right = Math.min(width, (span.end - viewStart) / viewDuration * width);
      const bed = span.kind.startsWith('bed');
      ctx.fillStyle = css(bed ? '--control-gain' : '--control-pan');
      ctx.globalAlpha = bed ? 0.55 : 0.75;
      ctx.fillRect(left, lowerY, Math.max(1, right - left), rowHeight);
      ctx.globalAlpha = 1;
    });
    lowerY += rowHeight + gap;
  }

  /* Reaktiokuvat matalana rivinä leikkausrivin alla. Matalana, koska ne
     eivät ole yhtä painava kerros kuin leikkaus itse — ja leikkausrivin
     alla, koska ne tulevat sen päälle omalle lanelleen. */
  if (!hasShots) { cacheBar(canvas, preview); return; }
  const shotY = lowerY;
  ctx.fillStyle = css('--surface-lane');
  ctx.fillRect(0, shotY, width, shotHeight);
  ctx.globalAlpha = state.globals.reactions ? 1 : 0.35;
  for (let i = 0; i < columns; i++) {
    if (shots[i] === -1) continue;
    ctx.fillStyle = colorFor(shots[i]);
    ctx.fillRect(i * step, shotY, Math.max(step, 1.5), shotHeight);
  }
  ctx.globalAlpha = 1;
  cacheBar(canvas, preview);
}

function cacheBar(canvas, preview) {
  const full = latest && latest.program;
  if (!full) return;
  const start = preview.view_start != null ? preview.view_start : full.start;
  const end = preview.view_end != null
    ? preview.view_end : full.start + full.duration;
  try {
    const off = document.createElement('canvas');
    off.width = canvas.width;
    off.height = canvas.height;
    off.getContext('2d').drawImage(canvas, 0, 0);
    barCache = { start, end, bitmap: off };
  } catch (err) { barCache = null; }
}

/* Aika-asteikko palkin alle. Väli valitaan luettavista arvoista (1, 2, 5, 10,
   15, 30 s, 1, 2, 5 min …) niin että merkkejä tulee noin kahdeksan. */
function renderRuler() {
  const host = $('ruler');
  host.textContent = '';
  if (!latest || !latest.program) return;
  const full = latest.program;
  /* Viivain piirtää **näkymästä**, ei ohjelman kestosta. Zoomatussa
     palkissa kokonaiskestoon sidottu viivain näyttäisi vääriä aikoja, mikä
     on pahempi kuin ei viivainta lainkaan. */
  const preview = latest.preview || {};
  const from = (preview.view_start != null && previewWindow)
    ? preview.view_start - full.start : (previewWindow ? previewWindow[0] - full.start : 0);
  const to = (preview.view_end != null && previewWindow)
    ? preview.view_end - full.start
    : (previewWindow ? previewWindow[1] - full.start : full.duration);
  const span = Math.max(0.001, to - from);
  const nice = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600]
    .find((v) => v >= span / 8) || 3600;
  for (let t = Math.ceil(from / nice) * nice; t <= to + 0.001; t += nice) {
    const mark = document.createElement('span');
    const at = ((t - from) / span) * 100;
    mark.style.left = `${at}%`;
    /* Reunojen ajat reunan sisään: keskitettynä viimeinen katkesi paneelin reunaan. */
    if (at < 3) mark.style.transform = 'none';
    else if (at > 97) mark.style.transform = 'translateX(-100%)';
    mark.textContent = fmtTime(t);
    host.append(mark);
  }
  /* Vihje ei kuulu viivaimeen: siellä se meni tikkujen päälle ja peitti
     juuri ne ajat joita viivain on varten. Se menee osion otsikkoriville,
     jossa on jo päätöksen kesto. */
  const badge = $('zoom-note');
  if (badge) {
    badge.textContent = previewWindow
      ? T('preview.zoomed', { span: fmtTime(span) }) : '';
    badge.className = previewWindow ? 'zoomed' : 'zoomed hidden';
  }
  renderProgramRange();
}

function renderLegend() {
  const host = $('legend');
  host.textContent = '';
  if (!latest || !latest.preview) return;
  /* Puhujan väri on jo rivin nimilapussa. Tähän vain se mikä poikkeaa: ei lähikuvaa. */
  const entries = latest.preview.speakers.filter((s) => !s.has_close)
    .map((s) => [colorFor(s.index), T('legend.noClose', { name: s.name })]);
  const videoShots = latest.preview.shots || [];
  if (videoShots.length) {
    videoShots.forEach((shot) => {
      if (shot.context) return;
      const covers = shot.covers || [];
      if (covers.length === 1 && shot.label === covers[0]) return;
      entries.push([shotColor(shot.index, latest.preview), shot.label]);
    });
  } else {
    (latest.preview.groups || []).forEach((g) => {
      entries.push([shotColor(g.index), g.label]);
    });
  }
  /* Ilman laajaa sen paikalla on galleria (kaikki rinnakkain). */
  const gallery = videoShots.some((shot) => shot.key === '@gallery');
  entries.push([colorFor(-1), T(gallery ? 'legend.gallery' : 'legend.wide')]);
  /* Reaktiorivi selitteeseen vain kun se on palkissakin: selite jota
     vastaavaa riviä ei ole kertoo väärää. */
  const shots = latest.preview.reactions || [];
  const count = shots.filter((v, i) => v !== -1 && (i === 0 || shots[i - 1] === -1)).length;
  if (count) {
    /* Rivi piirretään myös kun asetus on pois, jotta näkee mitä päälle
       laittaminen toisi. Silloin on sanottava ettei sitä viedä — muuten
       palkki lupaa kuvia joita vienti ei kirjoita, eikä mikään kerro. */
    entries.push([null, state.globals.reactions
      ? T('legend.reactions', { n: count })
      : T('legend.reactionsOff', { n: count })]);
  }
  if (state.audio && state.audio.silence_pass) {
    const silence = latest.preview.silence || [];
    entries.push([css('--warn'), silence.length
      ? T('legend.silence', { n: silence.length, db: state.audio.silence_db })
      : T('legend.silenceNone')]);
  }
  entries.forEach(([color, text]) => {
    const item = document.createElement('span');
    const mark = document.createElement('i');
    if (color) mark.style.background = color; else mark.className = 'thin';
    /* Nimet tekstinä, ks. esc(). */
    item.append(mark, document.createTextNode(text));
    host.append(item);
  });
}

/* Kuvan nimi näytölle. Puhujan nimi on käyttäjän kirjoittama ja kelpaa
   sellaisenaan, mutta laajan tunnus on aineistoa: sama merkkijono menee
   vientiin rooliksi, joten sitä ei käännetä siellä missä se syntyy vaan
   tässä. Palvelin kertoo mikä tunnus on, jottei sitä tarvitse kirjoittaa
   kahteen kertaan. */
function shotLabel(label) {
  return (latest && label === latest.wide_label) ? T('legend.wide') : label;
}

/* ------------------------------------------------------------ kulman valinta */

/* Valittu kuva aikajanan sekunteina. Pysyy samana hetkenä, vaikka leikkaus
   lasketaan uudestaan. */
let selected = null;

function selectedSegment() {
  if (!selected || !latest || !latest.segments) return null;
  const middle = (selected.start + selected.end) / 2;
  return latest.segments.find((s) => s.start <= middle && middle < s.end) || null;
}

function selectShot(index) {
  const seg = latest && latest.segments && latest.segments[index];
  if (!seg) return;
  selected = { start: seg.start, end: seg.end };
  renderCuts();
}

function closeAnglePicker() {
  selected = null;
  renderCuts();
}

function stepShot(step) {
  const seg = selectedSegment();
  if (!seg) return false;
  selectShot(latest.segments.indexOf(seg) + step);
  return true;
}

function angleCameras() {
  return (state.tracks || []).filter((t) => t.kind === 'video' && t.config.role !== 'unused');
}

/* Ajanjakso → kamera. `key` null palauttaa automaattisen. Uusi valinta
   leikkaa aiemmat pois omalta alueeltaan. */
function setAngle(start, end, key) {
  const kept = [];
  (state.angles || []).forEach(([a, b, other]) => {
    if (a < start) kept.push([a, Math.min(b, start), other]);
    if (b > end) kept.push([Math.max(a, end), b, other]);
  });
  if (key) kept.push([start, end, key]);
  state.angles = kept.sort((x, y) => x[0] - y[0]);
  schedule(0);
}

function chooseAngle(index) {
  const camera = angleCameras()[index];
  if (!camera || !selected) return false;
  setAngle(selected.start, selected.end, camera.key);
  renderCuts();
  return true;
}

/* Kaikki kamerat samalta hetkeltä, kuten Final Cutin kulmavalitsin. */
function renderAnglePicker() {
  const box = $('angle-picker');
  const seg = selectedSegment();
  box.classList.toggle('hidden', !seg);
  if (!seg) { box.textContent = ''; return; }
  const middle = (selected.start + selected.end) / 2;
  /* Valinta voi yhdistyä samaa kameraa näyttävään naapuriin, jolloin se
     koskee vain osaa valitusta jaksosta. */
  const choice = (state.angles || []).find(([a, b]) => a < selected.end && b > selected.start);
  const current = seg.angle;
  box.textContent = '';
  const head = document.createElement('div');
  head.className = 'angle-head';
  const origin = latest.program.start;
  head.append(Object.assign(document.createElement('strong'), {
    textContent: `${fmtTime(selected.start - origin)}–${fmtTime(selected.end - origin)} · `
      + `${(selected.end - selected.start).toFixed(1)} s`,
  }));
  if (choice) {
    const auto = Object.assign(document.createElement('button'),
      { type: 'button', className: 'ghost small', textContent: T('angle.auto') });
    auto.addEventListener('click', () => {
      setAngle(selected.start, selected.end, null);
      renderCuts();
    });
    head.append(auto);
  }
  const close = Object.assign(document.createElement('button'),
    { type: 'button', className: 'ghost small quiet', textContent: '✕' });
  close.setAttribute('aria-label', T('angle.close'));
  close.addEventListener('click', closeAnglePicker);
  head.append(close);
  box.append(head);

  const row = document.createElement('div');
  row.className = 'angle-row';
  row.setAttribute('role', 'group');
  row.setAttribute('aria-label', T('angle.title'));
  angleCameras().forEach((camera, index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'angle';
    button.dataset.angle = camera.key;
    button.setAttribute('aria-pressed', String(camera.key === current));
    const image = document.createElement('img');
    image.alt = '';
    image.src = `/api/angles/frame?track=${encodeURIComponent(camera.key)}&t=${Number(middle.toFixed(1))}`;
    button.append(image, Object.assign(document.createElement('span'),
      { textContent: `${index + 1} · ${camera.name}` }));
    button.addEventListener('click', () => chooseAngle(index));
    row.append(button);
  });
  box.append(row);
}

function renderCuts() {
  renderAnglePicker();
  const body = document.querySelector('#cut-table tbody');
  body.textContent = '';
  cutRows = [];
  if (!latest || !latest.ok) { $('cut-summary').textContent = ''; return; }
  const start = latest.program.start;
  /* Reaktiokuvat sekaan aikajärjestyksessä mutta **numeroimatta**: ne eivät
     ole leikkauksia vaan omalla lanellaan olevia päällyksiä, ja numerointi
     on leikkausten juokseva järjestys. Numeroituna ne väittäisivät olevansa
     osa alla olevaa leikkausta, jota ne eivät ole. */
  const shots = (latest.reactions || []).map((r) => ({ shot: true, ...r }));
  const lines = latest.segments
    .map((seg, i) => ({ seg, number: i + 1, start: seg.start }))
    .concat(shots.map((r) => ({ shot: r, start: r.start })))
    .sort((a, b) => a.start - b.start);

  lines.forEach((line) => {
    if (line.shot) {
      const row = document.createElement('tr');
      row.className = state.globals.reactions ? 'reaction' : 'reaction off';
      /* Laaja ei ole puhuja: ilman tätä speakerIndex putoaisi nollaan ja
         laajana näytetty reaktio saisi ensimmäisen puhujan värin. */
      const index = line.shot.speaker === latest.wide_label
        ? -1 : speakerIndex(line.shot.speaker);
      row.innerHTML =
        '<td></td>' +
        `<td>${fmtTime(line.shot.start - start)}</td>` +
        `<td>${fmtTime(line.shot.end - start)}</td>` +
        `<td>${(line.shot.end - line.shot.start).toFixed(2)} s</td>` +
        `<td><span class="swatch thin" style="background:${colorFor(index)}"></span>`
        + `${esc(T('cuts.reaction', { name: shotLabel(line.shot.speaker) }))}</td>`;
      body.append(row);
      return;
    }
    const seg = line.seg, i = line.number - 1;
    const tr = document.createElement('tr');
    /* Laaja ei ole puhuja, joten sitä ei löydy puhujalistasta: ilman tätä
       speakerIndex putoaisi nollaan ja laaja saisi ensimmäisen puhujan
       värin — eri värin kuin sama laaja selitteessä ja palkissa. */
    /* Gallerian kulma on ensimmäisen paneelin lähikuva; väri tulee
       gallerian omasta kuvasta (nimi), ei siitä lähikuvasta. */
    const index = labelIndex(seg.label,
      (seg.gallery || []).length ? '' : seg.angle);
    const middle = selected ? (selected.start + selected.end) / 2 : null;
    tr.className = ['shot', seg.manual ? 'manual' : '',
      middle !== null && seg.start <= middle && middle < seg.end ? 'selected' : '',
    ].filter(Boolean).join(' ');
    tr.tabIndex = 0;
    /* Miksi tämä leikkaus on tässä: kuvan sijoittanut sääntö on rivin
       vihje, jotta kahden säännön erimielisyys on nähtävissä eikä
       arvattavissa. */
    if (seg.rule) tr.title = T(`rule.${seg.rule}`);
    tr.addEventListener('click', () => selectShot(i));
    if (tr.className.includes('selected') && tr.scrollIntoView) {
      setTimeout(() => tr.scrollIntoView({ block: 'nearest' }), 0);
    }
    tr.innerHTML =
      `<td>${i + 1}${seg.manual ? ' ✎' : ''}</td>` +
      `<td>${fmtTime(seg.start - start)}</td>` +
      `<td>${fmtTime(seg.end - start)}</td>` +
      `<td>${seg.duration.toFixed(2)} s</td>` +
      `<td><span class="swatch" style="background:${shotColor(index)}"></span>`
      + `${esc(shotLabel(seg.label))}</td>`;
    body.append(tr);
    cutRows.push(tr);
  });
  const counts = Object.entries(latest.counts)
    .map(([k, v]) => `${shotLabel(k)} ${v}`).join(' · ');
  $('cut-summary').textContent = [
    T('app.shots', { n: latest.segments.length }),
    fmtTime(latest.program.duration),
    counts,
    (state.angles || []).length ? T('angle.changed', { n: state.angles.length }) : '',
    (latest.edits || []).length ? T('cuts.edits', { n: latest.edits.length }) : '',
    shots.length
      ? (state.globals.reactions
          ? T('cuts.reactions', { n: shots.length })
          : T('cuts.reactionsOff', { n: shots.length }))
      : '',
  ].filter(Boolean).join(' · ');
}

/* ------------------------------------------------------------ liikenne */

/* Käyttöliittymän koko tila palvelimelle. Sama rakenne kelpaa sekä säätöön että
   vientiin, joten vienti käyttää varmasti sitä mitä ruudulla näkyy. */
function payload() {
  const tracks = {};
  state.tracks.forEach((m) => { tracks[m.key] = m.config; });
  return { tracks, globals: state.globals, audio: state.audio,
           package: state.package,
           dialect: state.export_dialect || 'fcp',
           preview_window: previewWindow,
           angles: state.angles || [],
           program_range: { start: programRange[0], end: programRange[1] } };
}

/* Session-only tree, one snapshot per accepted settings change. No pruning.
   Server saving remains separate; closing the window discards this history. */
class SessionHistory {
  constructor(value) {
    this.nodes = [{ id: 0, parent: null, value: JSON.stringify(value) }];
    this.head = 0;
    this.preferred = new Map();
  }
  commit(value) {
    const raw = JSON.stringify(value);
    if (raw === this.nodes[this.head].value) return;
    const id = this.nodes.length;
    this.nodes.push({ id, parent: this.head, value: raw });
    this.preferred.set(this.head, id);
    this.head = id;
  }
  undo() {
    const parent = this.nodes[this.head].parent;
    if (parent === null) return;
    this.preferred.set(parent, this.head); this.head = parent;
  }
  redo() { if (this.preferred.has(this.head)) this.head = this.preferred.get(this.head); }
  goto(id) {
    if (!this.nodes[id]) return;
    let node = this.nodes[id];
    while (node.parent !== null) {
      this.preferred.set(node.parent, node.id); node = this.nodes[node.parent];
    }
    this.head = id;
  }
  tips() {
    const parents = new Set(this.nodes.map((node) => node.parent));
    return this.nodes.filter((node) => !parents.has(node.id) || node.id === this.head);
  }
}
const sessionHistories = new Map();
function editSnapshot() {
  const { tracks, globals, audio, package: pkg, angles } = payload();
  return { tracks, globals, audio, package: pkg, angles, inserts: state.insert_ids || [] };
}
function currentHistory() {
  const key = state.xml_path || '';
  if (!sessionHistories.has(key)) sessionHistories.set(key, new SessionHistory(editSnapshot()));
  return sessionHistories.get(key);
}
function renderHistory() {
  if (!state) return;
  const h = currentHistory();
  const undoButton = $('history-undo'), redoButton = $('history-redo'), select = $('history-branches');
  undoButton.textContent = T('history.undo'); redoButton.textContent = T('history.redo');
  undoButton.disabled = h.nodes[h.head].parent === null;
  redoButton.disabled = !h.preferred.has(h.head);
  select.setAttribute('aria-label', T('history.branches'));
  select.title = T('history.hint'); select.textContent = '';
  h.tips().forEach((node) => {
    const option = document.createElement('option'); option.value = node.id;
    option.textContent = T('history.edit', { n: node.id }) + (node.id === h.head ? ' ✓' : '');
    select.append(option);
  });
  select.value = String(h.head);
}
function moveHistory(action, id) {
  if (!state) return;
  const h = currentHistory();
  h.commit(editSnapshot());
  const from = h.head;
  if (action === 'goto') h.goto(Number(id)); else h[action]();
  const restored = JSON.parse(h.nodes[h.head].value);
  const inserts = restored.inserts || [];
  const moveInserts = JSON.stringify(inserts) !== JSON.stringify(state.insert_ids || []);
  state.tracks.forEach((track) => { if (restored.tracks[track.key]) track.config = restored.tracks[track.key]; });
  state.globals = restored.globals; state.audio = restored.audio;
  state.angles = restored.angles || [];
  if (restored.package) state.package = restored.package;
  leavingInserts = [];
  renderHeader(); renderTracks(); renderGlobals(); renderPackage(); renderInserts();
  if (h.head !== from) sayMoved(h, from);
  if (moveInserts) {
    state.insert_ids = inserts;
    insertCall('/api/inserts/restore', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids: inserts }) }).then((ok) => {
      /* Kielto: takaisin siihen mitä palvelimella on. */
      if (!ok && latest) noteInserts(latest.inserts || []);
    });
  }
  followFlash = h.head !== from;
  clearTimeout(pending); send();
}

function editNames() {
  const specs = { globals: [GLOBAL_KNOBS, LONGTAKE_KNOBS, OVERLAP_KNOBS],
                  audio: [AUDIO_KNOBS, DECLICK_KNOBS, DUCK_KNOBS, SILENCE_KNOBS, ROOM_KNOBS] };
  const zero = latest && latest.program ? latest.program.start : 0;
  return {
    time: (seconds) => fmtTime(seconds - zero),
    track: (key) => { const t = state.tracks.find((m) => m.key === key); return (t && t.name) || key; },
    insert: (key) => insertNames.get(key) || '',
    setting: (group, key) => {
      const spec = (specs[group] || []).flatMap((list) => list()).find((s) => s.key === key);
      return spec ? spec.label : '';
    },
  };
}

/* Mitä kumottiin tai palautettiin, ja vastakkainen teko. Haaran vaihto ei ole kumpikaan. */
function sayMoved(h, from) {
  const above = (id, of) => { for (let n = of; n !== null; n = h.nodes[n].parent) if (n === id) return true; return false; };
  const what = describeEdit(JSON.parse(h.nodes[from].value), JSON.parse(h.nodes[h.head].value), editNames());
  const back = () => moveHistory('goto', from);
  if (above(h.head, from)) showToast(T('did.undone', { what }), { label: T('history.redo'), run: back });
  else if (above(from, h.head)) showToast(T('did.redone', { what }), { label: T('history.undo'), run: back });
  else showToast(T('did.moved', { n: h.head }));
}

/* Uusi leikkaus ruudulle: mitkä kuvat muuttuivat muokkauksesta. Mittauksen valmistuminen
   tai näkymän zoomaus ei ole muokkaus, joten siitä ei sanota mitään. */
function noteCut(segments) {
  const head = currentHistory().head, path = state.xml_path, before = shown;
  shown = { path, head, segments };
  const follow = followFlash;
  followFlash = false;
  if (!before || before.path !== path || before.head === head) return;
  const changed = changedShots(before.segments, segments);
  if (!changed.length) return;
  const full = latest.program, preview = latest.preview || {};
  const start = preview.view_start ?? full.start;
  const span = Math.max(0.001, (preview.view_end ?? full.start + full.duration) - start);
  const part = (t) => Math.max(0, Math.min(1, (t - start) / span));
  const spans = joinedSpans(changed.map((i) => segments[i]))
    .map((s) => ({ left: part(s.start), width: part(s.end) - part(s.start) })).filter((s) => s.width > 0);
  flashChanged(changed.map((i) => cutRows[i]), pictureRow ? spans : [], pictureRow);
  if (follow) {
    const row = cutRows[changed[0]];
    if (row.scrollIntoView) setTimeout(() => row.scrollIntoView({ block: 'nearest' }), 0);
    return;                                  // kumouksen viesti on jo ruudulla
  }
  showToast(changed.length === 1 ? T('did.shot') : T('did.shots', { n: changed.length }),
            { label: T('history.undo'), run: () => moveHistory('goto', before.head) });
}

/* Niputus: säätimen liike ei lähetä pyyntöä heti. Roolin vaihto kutsutaan
   viiveellä 0, koska se on kertaklikkaus eikä raahaus. */
function schedule(delay = DEBOUNCE_MS) {
  if (state) {
    const h = currentHistory(), from = h.head;
    h.commit(editSnapshot());
    if (h.head !== from) hideToast();        // vanhan viestin Kumoa osuisi väärään muutokseen
    renderHistory();
  }
  settingsRevision++; // Any older response is already stale, even before the debounce fires.
  clearTimeout(pending);
  pending = setTimeout(send, delay);
}

/* Serialize writes: aborting fetch cannot undo an already accepted server write.
   Debounce only server computation, never the local edit tree. */
let settingsWrites = Promise.resolve();
let settingsRevision = 0;
function send() {
  if (!state) return Promise.resolve();
  const body = JSON.stringify(payload());
  const revision = ++settingsRevision;
  const projectPath = state.xml_path;
  settingsWrites = settingsWrites.catch(() => {}).then(() => sendSettings(body, revision, projectPath));
  return settingsWrites;
}
async function sendSettings(body, revision, projectPath) {
  if (!state || state.xml_path !== projectPath) return;

  try {
    const response = await fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
    });
    const data = await response.json();
    if (revision !== settingsRevision || state.xml_path !== projectPath) return;
    latest = data;
    if (data.program && data.program.range_marked) {
      programRange = [data.program.range_start, data.program.range_end];
    } else {
      programRange = [null, null];
    }
    noteSpeech(data.speech);
    /* Istujat muuttuvat mittauksen valmistuttua tai kun järjestystä
       korjataan; kortit piirretään uudestaan vain silloin, ettei kesken
       kirjoitettu nimi katoa joka kierroksella. */
    const seatsNow = JSON.stringify(data.seats || {});
    if (seatsNow !== lastSeats) {
      lastSeats = seatsNow;
      renderTracks();
    }
    if (data.output_path && data.output_path !== state.output_path) {
      state.output_path = data.output_path;
      renderHeader();
    }
    /* Asetuksen muutos vanhentaa valmiin työn. Vain painike vaihdetaan:
       koko paneelin piirtäminen veisi raahattavan säätimen alta. */
    if (data.mix_fresh && state.mix
        && (state.mix.fresh !== data.mix_fresh.fresh
            || state.mix.expected !== data.mix_fresh.expected)) {
      state.mix.fresh = data.mix_fresh.fresh;
      state.mix.expected = data.mix_fresh.expected;
      mixConfirm = false;
      swapMixButton();
    }
    paintStage();
    if (data.ok) {
      banner((data.notices || []).join('\n'));
      drawBar(); renderRuler(); renderLegend(); renderCuts(); renderProgramRange();
      noteCut(data.segments || []);
      if (typeof refreshPlayer === 'function') refreshPlayer();
      if (JSON.stringify(data.inserts || []) !== lastInserts) { noteInserts(data.inserts || []); renderInserts(); }
      refreshReactionCount();
    } else {
      banner((data.problems || [T('app.unknownError')]).join('\n'));
      latest = { ...data, preview: null };
      drawBar(); renderCuts();
    }
  } catch (err) {
    if (err.name !== 'AbortError') banner(T('app.noServer', { error: err.message }), true);
  }
}

/* Painike työn ajaksi kehruuseen. Alkuperäinen teksti talletetaan elementtiin,
   jotta palautus ei riipu kutsupaikan muistista. */
function setBusy(button, on, label) {
  if (!button) return;
  if (on) {
    if (button.dataset.idleLabel === undefined) {
      button.dataset.idleLabel = button.textContent;
    }
    button.disabled = true;
    button.classList.add('busy');
    if (label) button.textContent = label;
  } else {
    button.disabled = false;
    button.classList.remove('busy');
    if (button.dataset.idleLabel !== undefined) {
      button.textContent = button.dataset.idleLabel;
      delete button.dataset.idleLabel;
    }
    /* Pikanäppäimen painike saa vihjeensä takaisin <kbd>:nä eikä
       tasaisena tekstinä. */
    if (SHORTCUTS.some((s) => s.control && s.control === button.id)) paintShortcutControls();
  }
}

function banner(text, isError) {
  const el = $('banner');
  el.textContent = text;
  el.classList.toggle('hidden', !text);
  el.classList.toggle('error', !!isError);
}

/* Viety tiedosto omalle rivilleen, ei lauseen sisään.

   Polun seuraava lukija on aina jokin toinen ohjelma — Final Cut, Alfred,
   Finder — ja lauseen keskeltä sitä ei saa valituksi kaksoisklikkauksella.
   Kenttä valitsee sisältönsä kohdistuessa, ja Final Cut avataan suoraan
   napista, koska tuonti on viennin ainoa jatko. */
function renderExported(path, said, dialect) {
  const box = $('exported');
  box.textContent = '';
  box.classList.toggle('hidden', !path);
  if (!path) return;
  const label = document.createElement('span');
  label.className = 'said';
  label.textContent = said;
  const field = document.createElement('input');
  field.type = 'text';
  field.readOnly = true;
  field.value = path;
  field.spellcheck = false;
  field.setAttribute('aria-label', T('path.export'));
  field.addEventListener('click', () => field.select());
  field.addEventListener('focus', () => field.select());
  const copyBtn = document.createElement('button');
  copyBtn.className = 'ghost small';
  copyBtn.style.margin = '0';
  copyBtn.type = 'button';
  copyBtn.textContent = T('app.copy');
  copyBtn.addEventListener('click', async () => {
    let ok = false;
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(path);
        ok = true;
      } catch {
        // Leikepöydän rajapinta voi hylätä kirjoituksen (esim. lupa evätty):
        // yritä silloin vanhaa kopiointikomentoa.
      }
    }
    if (!ok && document.execCommand) {
      field.select();
      try {
        ok = !!document.execCommand('copy');
      } catch {
        ok = false;
      }
    }
    field.select();
    copyBtn.textContent = T(ok ? 'app.copied' : 'app.copyFailed');
    setTimeout(() => { copyBtn.textContent = T('app.copy'); }, 1500);
  });
  const fcp = document.createElement('button');
  fcp.className = 'ghost small';
  fcp.style.margin = '0';
  fcp.textContent = T('export.openInFcp');
  fcp.addEventListener('click', () => sendPath('/api/final-cut', path, fcp));
  const show = document.createElement('button');
  show.className = 'ghost small';
  show.style.margin = '0';
  show.textContent = T('export.reveal');
  show.addEventListener('click', () => sendPath('/api/reveal', path, show));
  /* Resolve ei avaudu Final Cutissa: vain tiedoston näyttö. */
  if (dialect === 'resolve') box.append(label, field, copyBtn, show);
  else box.append(label, field, copyBtn, fcp, show);
}

/* Yhteinen lähetys molemmille napeille: virhe kerrotaan, ei niellä.
   Palvelin voi vastata «Final Cutia ei löytynyt», ja hiljainen nappi olisi
   tässä projektissa tuttu vika. */
async function sendPath(url, path, button) {
  setBusy(button, true);
  try {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      banner(data.detail || T('app.exportFailed', { error: '' }), true);
    }
  } catch (err) {
    banner(err.message, true);
  } finally {
    setBusy(button, false);
  }
}

async function exportXml() {
  const button = $('export');
  if (button.disabled) return;
  setBusy(button, true, T('app.exporting'));
  try {
    clearTimeout(pending);
    await send();
    const response = await fetch('/api/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload()),
    });
    const data = await response.json();
    if (response.ok && data.ok) {
      const mixed = data.mixed ? T('app.exportedMix', { n: data.mixed }) : '';
      $('status').textContent = '';
      renderExported(data.path,
                     T('app.exportedCuts', { cuts: data.cuts }) + mixed,
                     state.export_dialect);
      /* Polkurivi näyttää mihin *seuraava* vienti menee: äsken kirjoitettua
         tiedostoa ei enää korvata. */
      if (data.next_path) { state.output_path = data.next_path; renderHeader(); }
      banner((data.warnings || []).join('\n'));
    } else {
      $('status').textContent = '';
      banner((data.problems || [data.detail || T('app.exportFailed', { error: '' })]).join('\n'), true);
    }
  } catch (err) {
    $('status').textContent = '';
    banner(T('app.exportFailed', { error: err.message }), true);
  } finally {
    setBusy(button, false);
  }
}

/* Renderöinti: sama vienti, ja sen viereen MP4 joka näyttää sen. Koko jakso
   pystyvideona, josta erillinen sovellus poimii shortsit — Final Cutia ei
   tarvitse avata. Minuutteja, joten tausta ja edistyminen painikkeessa. */
async function renderVideo() {
  const button = $('render');
  if (button.disabled) return;
  setBusy(button, true, T('app.renderStarting'));
  try {
    clearTimeout(pending);
    await send();
    const response = await fetch('/api/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload(), render: true }),
    });
    const data = await response.json();
    if (!response.ok || !data.ok) {
      banner((data.problems || [data.detail || T('app.renderFailed', { error: '' })]).join('\n'), true);
      setBusy(button, false);
      return;
    }
    renderExported(data.path, T('app.exportedCuts', { cuts: data.cuts }),
                   state.export_dialect);
    if (data.next_path) { state.output_path = data.next_path; renderHeader(); }
    banner((data.warnings || []).join('\n'));
    watchRender(button);
  } catch (err) {
    banner(T('app.renderFailed', { error: err.message }), true);
    setBusy(button, false);
  }
}

/* Pysäytyspyyntö. Sama polku renderöinnille ja äänenkäsittelylle. */
async function stopJob(url, button) {
  if (button) setBusy(button, true, T('app.stopping'));
  try {
    await fetch(url, { method: 'POST' });
  } catch (err) {
    banner(err.message, true);
  }
}

/* Edistyminen tilasta sekunnin välein, kunnes valmis, pysäytetty tai
   virhe. Pysäytyspainike näkyy vain ajon aikana. */
async function watchRender(button) {
  const stop = $('render-stop');
  try {
    const response = await fetch('/api/state');
    const data = await response.json();
    const job = data.render || {};
    if (job.running) {
      button.textContent = T('app.rendering', { percent: Math.round((job.fraction || 0) * 100) });
      button.title = job.encoder || '';
      if (stop) stop.classList.remove('hidden');
      setTimeout(() => watchRender(button), 1000);
      return;
    }
    if (stop) { stop.classList.add('hidden'); setBusy(stop, false); }
    setBusy(button, false);
    if (job.error) banner(T('app.renderFailed', { error: job.error }), true);
    else if (job.stopped) $('status').textContent = T('app.renderStopped');
    else $('status').textContent = T('app.rendered', { path: job.path });
  } catch (err) {
    setBusy(button, false);
    banner(T('app.renderFailed', { error: err.message }), true);
  }
}

/* ------------------------------------------------------------ käynnistys */

/* Palvelin lähettää tyhjän xml_pathin, kun mitään ei ole avattu. */
function noProject() {
  return 'xml_path' in state && !state.xml_path;
}

function renderHeader() {
  document.body.classList.toggle('empty', noProject());
  if (typeof Shell !== 'undefined') Shell.page.project(state);
  renderHistory();
  renderExportDest();
  $('project-name').textContent = state.name || '—';
  const bits = [T(`kind.${state.kind}`), T('meta.fps', { fps: state.fps ?? '?' }),
                T('meta.tracks', { n: state.tracks.length })];
  if (state.parts > 1) bits.push(T('meta.parts', { n: state.parts }));
  $('project-meta').textContent = bits.join(' · ');

  const hasMissing = (state.tracks || []).some((t) => t.missing);
  const relinkBtn = $('relink');
  if (relinkBtn) relinkBtn.classList.toggle('hidden', !hasMissing);

  /* Polut omille riveilleen: yhdellä rivillä ne kietoutuvat toisiinsa eikä
     kumpaakaan pysty lukemaan. */
  const paths = $('paths');
  paths.textContent = '';
  const lines = [[T('path.export'), state.output_path],
                 [T('path.settings'), state.settings_path]];
  if (state.inherited_from) {
    lines.push([T('path.inherited'), state.inherited_from]);
  }
  lines.forEach(([title, value]) => {
    const row = document.createElement('div');
    row.className = 'path';
    row.innerHTML = `<b>${title}</b> `;
    row.append(document.createTextNode(value));
    paths.append(row);
  });
}

/* Verhokäyrien edistyminen. Roolit saa nimetä laskennan aikana; kun se
   valmistuu, ajetaan päätös kerran automaattisesti. */
function watchProgress() {
  clearInterval(progressTimer);
  if (noProject() || (state.progress && state.progress.ready)) {
    $('status').textContent = '';
    setBusy($('reload'), false);
    return;
  }
  progressTimer = setInterval(async () => {
    const data = await (await fetch('/api/state')).json();
    noteGeneratedAvailability(data);
    state.progress = data.progress;
    state.tracks.forEach((m) => {
      const fresh = data.tracks.find((x) => x.key === m.key);
      if (fresh) m.envelope_error = fresh.envelope_error;
    });
    if (state.progress.ready) {
      clearInterval(progressTimer);
      setBusy($('reload'), false);
      $('status').textContent = '';
      send();
    } else {
      $('status').textContent = '';
      const text = document.createElement('span');
      text.textContent = T('app.envelopes', {
        done: state.progress.done, total: state.progress.total,
      });
      const frac = state.progress.total > 0 ? state.progress.done / state.progress.total : 0;
      $('status').append(text, progressBar(frac));
    }
  }, 300);
}

/* Kielen vaihto: otsikon nappi ja natiivivalikon Kieli-kohta kutsuvat tätä.
   Kieli tallentuu asetuksiin ja periytyy jaksosta toiseen, joten se valitaan kerran. */
async function setLanguage(code) {
  const data = await (await fetch('/api/language', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ language: code }),
  })).json();
  state.language = data.language;
  setLang(state.language);
  redrawAll();
}

/* Kielivalitsin otsikkoon. */
function renderLanguage() {
  const host = $('language');
  host.textContent = '';
  (state.languages || ['fi']).forEach((code) => {
    const button = document.createElement('button');
    button.className = 'ghost lang';
    button.type = 'button';
    button.textContent = code.toUpperCase();
    button.disabled = code === state.language;
    button.addEventListener('click', () => setLanguage(code));
    host.append(button);
  });
}

/* Kaikki tekstit uusiksi. Piirto on halpaa eikä kieltä vaihdeta usein. */
function redrawAll() {
  renderStatic();
  renderLanguage();
  renderHeader();
  renderTracks();
  renderGlobals();
  renderLegend();
  renderCuts();
}

/* Sivun kiinteät otsikot, jotka eivät synny piirtofunktioissa. */
function renderStatic() {
  document.querySelectorAll('[data-t]').forEach((el) => {
    el.textContent = T(el.dataset.t);
  });
  renderExportDest();
  $('document-controls').setAttribute('aria-label', T('toolbar.documents'));
  $('mark-in').textContent = T('range.markIn');
  $('mark-out').textContent = T('range.markOut');
  $('range-clear').textContent = T('range.clear');
  $('history-controls').setAttribute('aria-label', T('toolbar.history'));
  $('output-controls').setAttribute('aria-label', T('toolbar.output'));
  $('reload').textContent = T('app.reload');
  $('open-media').textContent = T('app.openMedia');
  const relinkBtn = $('relink');
  if (relinkBtn) relinkBtn.textContent = T('app.relink');
  $('render').textContent = T('app.render');
  $('render-stop').textContent = T('app.stop');
  paintShortcutControls();
  renderShortcutSheet();
  if (paletteOpen()) renderPalette();
}

/* ------------------------------------------------------------ pikanäppäimet */

/* Kaikki näppäimet yhdessä luettelossa. Tästä syntyvät näppäinkäsittelijä
   (`shortcutKey`), painikkeiden <kbd>-vihjeet ja työkaluvihjeet
   (`paintShortcutControls`) sekä ohjeikkuna (`renderShortcutSheet`), joten
   näppäin jota ei ole tässä ei tee mitään, eikä tässä oleva voi jäädä
   kertomatta. test_shortcuts.py painaa jokaista näppäintä ja kaatuu, jos
   jokin reagoi ilman riviä täällä.

   Kentät:
   * `combos`: näppäinyhdistelmät. `mod` on ⌘ Macissa ja Ctrl muualla —
     Macissa Ctrl jää tekstikentälle, muualla molemmat toimivat.
   * `scope`: missä yhdistelmä toimii. `page` = sivu ilman avointa ohjetta,
     `sheet` = ohjeikkuna auki.
   * `control`: painike jonka kylkeen näppäin piirretään, ja `text` sen nimi.
   * `pointer`: hiiren ele näppäimen sijaan. Ne eivät ole näppäimiä, mutta
     esikatselun rulla ja veto kerrottiin vasta lähennetyn tilan rivillä,
     eli vasta kun ne oli jo löydetty. */
const SHORTCUTS = [
  { id: 'undo', group: 'history', label: 'history.undo',
    combos: [{ mod: true, shift: false, key: 'z' }],
    scope: ['page'], control: 'history-undo', text: 'history.undo', run: () => moveHistory('undo') },
  { id: 'redo', group: 'history', label: 'history.redo', combos: [{ mod: true, shift: true, key: 'z' }],
    scope: ['page'], control: 'history-redo', text: 'history.redo', run: () => moveHistory('redo') },
  { id: 'open', group: 'file', label: 'keys.open', combos: [{ mod: true, key: 'o' }],
    scope: ['page', 'sheet'], control: 'open', text: 'app.open', run: () => openXml() },
  { id: 'export', group: 'file', label: 'keys.export',
    combos: [{ mod: true, shift: false, key: 'e' }],
    scope: ['page', 'sheet'], control: 'export', text: 'app.export',
    run: () => exportXml() },
  { id: 'openMedia', group: 'file', label: 'keys.openMedia',
    combos: [{ mod: true, shift: true, key: 'i' }],
    scope: ['page', 'sheet'], control: 'open-media', text: 'app.openMedia',
    run: () => pressNative('open-media') },
  { id: 'reload', group: 'file', label: 'keys.reload',
    combos: [{ mod: true, shift: false, key: 'r' }],
    scope: ['page', 'sheet'], control: 'reload', text: 'app.reload',
    run: () => pressNative('reload') },
  { id: 'trailer', group: 'file', label: 'keys.trailer',
    combos: [{ mod: true, shift: true, key: 't' }],
    scope: ['page', 'sheet'], run: () => pressNative('trailer') },
  { id: 'mix', group: 'output', label: 'keys.mix', combos: [{ mod: true, key: 'Enter' }],
    scope: ['page'], run: () => pressNative('mix') },
  { id: 'render', group: 'output', label: 'keys.render',
    /* Viennin pari: sama kirjain, vaihto erottaa. Vanha ⇧⌘R toimii toisena. */
    combos: [{ mod: true, shift: true, key: 'e' }, { mod: true, shift: true, key: 'r' }],
    scope: ['page'], control: 'render', text: 'app.render', run: () => pressNative('render') },
  { id: 'renderStop', group: 'output', label: 'keys.renderStop',
    combos: [{ mod: true, key: '.' }],
    scope: ['page'], run: () => pressNative('render-stop') },
  { id: 'angle', group: 'preview', label: 'keys.angle',
    combos: [1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => ({ key: String(n) })),
    scope: ['page'], run: (e) => chooseAngle(Number(e.key) - 1) },
  { id: 'shotPrev', group: 'preview', label: 'keys.shotPrev', combos: [{ key: 'ArrowUp' }, { key: '[' }],
    scope: ['page'], run: () => stepShot(-1) },
  { id: 'shotNext', group: 'preview', label: 'keys.shotNext', combos: [{ key: 'ArrowDown' }, { key: ']' }],
    scope: ['page'], run: () => stepShot(1) },
  /* Esikatselusoitin (player.js): toisto, merkit toistopäähän ja askellus. */
  { id: 'play', group: 'preview', label: 'keys.play', combos: [{ key: ' ' }],
    scope: ['page'], run: () => togglePlay() },
  { id: 'markIn', group: 'preview', label: 'keys.markIn', combos: [{ key: 'i' }],
    scope: ['page'], run: () => markAtPlayhead('in') },
  { id: 'markOut', group: 'preview', label: 'keys.markOut', combos: [{ key: 'o' }],
    scope: ['page'], run: () => markAtPlayhead('out') },
  { id: 'shuttleBack', group: 'preview', label: 'keys.shuttleBack', combos: [{ key: 'j' }],
    scope: ['page'], run: () => shuttle(-1) },
  { id: 'shuttleStop', group: 'preview', label: 'keys.shuttleStop', combos: [{ key: 'k' }],
    scope: ['page'], run: () => shuttle(0) },
  { id: 'shuttleForward', group: 'preview', label: 'keys.shuttleForward', combos: [{ key: 'l' }],
    scope: ['page'], run: () => shuttle(1) },
  /* Vaihto ei ratkaise tavallista yhdistelmää (matchesCombo), joten se luetaan
     tapahtumasta kuten trailer-sivun nuolissa: ⇧ askeltaa sekunnin. */
  { id: 'framePrev', group: 'preview', label: 'keys.framePrev', combos: [{ key: 'ArrowLeft' }],
    scope: ['page'], run: (e) => (e && e.shiftKey ? stepSeconds(-1) : stepFrames(-1)) },
  { id: 'frameNext', group: 'preview', label: 'keys.frameNext', combos: [{ key: 'ArrowRight' }],
    scope: ['page'], run: (e) => (e && e.shiftKey ? stepSeconds(1) : stepFrames(1)) },
  { id: 'zoom', group: 'preview', label: 'keys.zoom', pointer: 'keys.wheel', scope: [] },
  /* Ikkunavalikon näppäimet hoitaa natiivi valikko (AppKit), joten sivun
     käsittelijä ei saa koskea niihin: scope jää tyhjäksi. Rivit ovat
     rekisterissä vain, jotta ohjeikkuna voi kertoa ne. */
  { id: 'windowMinimize', group: 'window', label: 'menu.minimize',
    combos: [{ mod: true, key: 'm' }], scope: [] },
  { id: 'windowClose', group: 'window', label: 'menu.closeWindow',
    combos: [{ mod: true, key: 'w' }], scope: [] },
  { id: 'pan', group: 'preview', label: 'keys.pan', pointer: 'keys.drag', scope: [] },
  { id: 'whole', group: 'preview', label: 'keys.whole', pointer: 'keys.dblclick', scope: [] },
  /* Komentopaletti (#281): ⌘K hakee yllä olevista olemassa olevista toiminnoista.
     `palette`-rivit toimivat vain palettin ollessa auki, ja palettiin ei tule
     toimintoja jotka eivät ole jo tässä luettelossa omalla rivillään. */
  { id: 'palette', group: 'palette', label: 'keys.palette', combos: [{ mod: true, key: 'k' }],
    scope: ['page', 'sheet', 'palette'], run: () => togglePalette() },
  { id: 'paletteRun', group: 'palette', label: 'keys.paletteRun', combos: [{ key: 'Enter' }],
    scope: ['palette'], run: () => paletteActivate(0) },
  { id: 'paletteNth', group: 'palette', label: 'keys.paletteNth',
    combos: [2, 3, 4, 5, 6, 7, 8, 9].map((n) => ({ alt: true, key: String(n) })),
    scope: ['palette'], run: (e) => paletteActivate(paletteDigit(e) - 1) },
  { id: 'paletteClose', group: 'palette', label: 'keys.paletteClose', combos: [{ key: 'Escape' }],
    scope: ['palette'], run: () => closePalette() },
  { id: 'help', group: 'help', label: 'keys.help', combos: [{ key: '?' }],
    scope: ['page', 'sheet'], control: 'shortcuts', text: 'keys.button',
    run: () => toggleShortcuts() },
  { id: 'close', group: 'help', label: 'keys.close', combos: [{ key: 'Escape' }],
    scope: ['sheet'], run: () => closeShortcuts() },
];

/* Ryhmät tehtävän mukaan ja tässä järjestyksessä ohjeikkunaan. */
const SHORTCUT_GROUPS = ['file', 'history', 'output', 'preview', 'window', 'palette', 'help'];

let shortcutReturn = null;      // kohdistus ennen ohjeikkunan avausta

/* Koneisto (isMacLike, comboText, ariaKeys, matchesCombo, isTypingTarget,
   findShortcutIn, shortcutKeyIn) on jaetussa shortcuts.js:ssä, jotta myös
   trailer-sivu ajaa näppäimensä saman rekisterin kautta. Tämän sivun rivit
   ovat yllä SHORTCUTS:ssa. */

/* Kaikki näppäinkäsittely kulkee tästä. Palauttaa osuman, jotta kortin oma
   käsittelijä voi tehdä oman toimintonsa samalla tarkistuksella.
   Ohjeesta suoraan toimintoon: ⌘E ohjeen ollessa auki sulkee sen ja vie,
   eikä jätä modaalia sen päälle. */
function shortcutKey(e, scope) {
  return shortcutKeyIn(SHORTCUTS, e, scope, () => closeShortcuts());
}

/* Ikkunan käsittelijä: sivu tai avoin ohje. Avoimessa ohjeessa Tab kiertää
   ikkunan sisällä — se on kohdistuksen loukku, ei pikanäppäin. */
function onShortcutKey(e) {
  if (paletteOpen()) {
    /* IME:n vahvistus-Enter ei aja toimintoa. */
    if (e.isComposing || e.keyCode === 229) return;
    shortcutKey(e, 'palette');
    return;
  }
  if (shortcutsOpen()) {
    if (e.key === 'Tab') { trapFocus(e); return; }
    shortcutKey(e, 'sheet');
    return;
  }
  shortcutKey(e, 'page');
}

/* ------------------------------------------------------------ komentopaletti */

/* Paletti hakee rekisterin rivejä: ne joilla on toiminto ja jotka toimivat
   sivulla. Näppäimet, nimet ja toiminnot tulevat riveiltä, ei toista luetteloa.
   Järjestys on tämä, loput rekisterin järjestyksessä. Rivejä on yhdeksän:
   ensimmäinen Enterillä, loput Option+2…9:llä. */
const PALETTE_ORDER = ['mix', 'render', 'reload', 'export', 'open', 'openMedia', 'trailer',
  'renderStop', 'undo', 'redo', 'help'];
const PALETTE_SLOTS = 9;
let paletteReturn = null;
let paletteShown = [];          // rivit jotka lista näyttää juuri nyt

function paletteEntries() {
  const rank = (s) => {
    const at = PALETTE_ORDER.indexOf(s.id);
    return at < 0 ? PALETTE_ORDER.length : at;
  };
  return SHORTCUTS
    .filter((s) => s.run && (s.scope || []).includes('page') && !s.id.startsWith('palette'))
    .map((s, i) => ({ s, i }))
    .sort((x, y) => rank(x.s) - rank(y.s) || x.i - y.i)
    .map((x) => x.s);
}

/* Kaikkien hakusanojen on löydyttävä nimestä, kirjainkoolla ei väliä. */
function paletteMatches(query) {
  const words = String(query || '').toLowerCase().split(/\s+/).filter(Boolean);
  return paletteEntries()
    .filter((s) => { const name = T(s.label).toLowerCase(); return words.every((w) => name.includes(w)); })
    .slice(0, PALETTE_SLOTS);
}

/* Option+numero: fyysinen numeronäppäin (Macissa e.key on toinen merkki). */
function paletteDigit(e) {
  const code = /^Digit(\d)$/.exec(String(e.code || ''));
  return Number(code ? code[1] : e.key);
}

function paletteOpen() {
  const box = $('command-palette');
  return !!box && (box.open === true || (box.getAttribute('open') !== null
    && box.getAttribute('open') !== undefined));
}

/* Hakukenttä ja lista luodaan kerran, ettei kenttä menetä kohdistusta eikä
   tekstiä piirrettäessä uudelleen. */
function paletteParts() {
  const box = $('command-palette');
  let input = box.querySelector('input');
  let list = box.querySelector('ul');
  if (!input) {
    input = document.createElement('input');
    input.type = 'text';
    input.className = 'palette-input';
    input.setAttribute('autocomplete', 'off');
    input.setAttribute('spellcheck', 'false');
    input.addEventListener('input', () => renderPalette());
    list = document.createElement('ul');
    list.className = 'palette-list';
    list.setAttribute('role', 'listbox');
    box.append(input, list);
    box.setAttribute('aria-label', T('palette.title'));
  }
  return { box, input, list };
}

function renderPalette() {
  const { box, input, list } = paletteParts();
  const mac = onMac();
  box.setAttribute('aria-label', T('palette.title'));
  input.setAttribute('placeholder', T('palette.placeholder'));
  input.setAttribute('aria-label', T('palette.title'));
  const run = SHORTCUTS.find((s) => s.id === 'paletteRun');
  const nth = SHORTCUTS.find((s) => s.id === 'paletteNth');
  paletteShown = paletteMatches(input.value);
  list.textContent = '';
  if (!paletteShown.length) {
    const none = document.createElement('li');
    none.className = 'palette-empty';
    none.textContent = T('palette.empty');
    list.append(none);
    return;
  }
  paletteShown.forEach((s, i) => {
    const row = document.createElement('li');
    row.className = `palette-row${i === 0 ? ' active' : ''}`;
    row.dataset.command = s.id;
    row.setAttribute('role', 'option');
    row.setAttribute('aria-selected', String(i === 0));
    const name = document.createElement('span');
    name.className = 'palette-name';
    name.textContent = T(s.label);
    const keys = document.createElement('span');
    keys.className = 'palette-keys';
    keys.textContent = (s.combos || []).map((c) => comboText(c, mac)).join(` ${T('keys.or')} `);
    const slot = document.createElement('kbd');
    slot.className = 'palette-slot';
    slot.textContent = comboText(i === 0 ? run.combos[0] : nth.combos[i - 1], mac);
    row.append(name, keys, slot);
    row.addEventListener('click', () => paletteActivate(i));
    list.append(row);
  });
}

function openPalette() {
  const box = $('command-palette');
  if (!box || paletteOpen()) return;
  paletteReturn = document.activeElement || null;
  const { input } = paletteParts();
  input.value = '';
  renderPalette();
  if (typeof box.showModal === 'function') box.showModal();
  else box.setAttribute('open', '');
  input.focus();
}

function closePalette() {
  const box = $('command-palette');
  if (!box || !paletteOpen()) return;
  if (typeof box.close === 'function') box.close();
  else box.removeAttribute('open');
  restorePaletteFocus();
}

function restorePaletteFocus() {
  const back = paletteReturn;
  paletteReturn = null;
  if (back && back.focus) back.focus();
}

function togglePalette() {
  if (paletteOpen()) closePalette(); else openPalette();
}

/* Sulkee paletin ja ajaa rivin; kohdistus palaa ensin, jotta toiminto
   (esim. tiedoston avaus) alkaa samasta tilasta kuin näppäimellä. */
function paletteActivate(index) {
  const hit = paletteShown[index];
  if (!hit) return;
  closePalette();
  hit.run({});
}

function shortcutsOpen() {
  const sheet = $('shortcut-sheet');
  return !!sheet && (sheet.open === true || sheet.getAttribute('open') !== null
    && sheet.getAttribute('open') !== undefined);
}

function openShortcuts() {
  const sheet = $('shortcut-sheet');
  if (!sheet || shortcutsOpen()) return;
  shortcutReturn = document.activeElement || null;
  renderShortcutSheet();
  if (typeof sheet.showModal === 'function') sheet.showModal();
  else sheet.setAttribute('open', '');
  const first = sheetFocusables(sheet)[0];
  if (first && first.focus) first.focus();
}

/* Sulkeminen palauttaa kohdistuksen sinne mistä ohje avattiin. Selaimen oma
   Esc sulkee <dialog>-ikkunan ohi tämän; close-tapahtuma tuo sen tänne. */
function closeShortcuts() {
  const sheet = $('shortcut-sheet');
  if (!sheet || !shortcutsOpen()) return;
  if (typeof sheet.close === 'function') sheet.close();
  else sheet.removeAttribute('open');
  restoreShortcutFocus();
}

function restoreShortcutFocus() {
  const back = shortcutReturn;
  shortcutReturn = null;
  if (back && back.focus) back.focus();
}

/* ---------------------------------------------------------- natiivi valikko */

/* macOS-valikkorivi (native_menu.js): sama toiminto kuin napilla ja näppäimellä.
   Komento on napin id, tai erikoiskomento (`mix`, `trailer`, `export-dest`,
   `history-goto`, `shortcuts`). Käytettävyys luetaan napista itsestään, joten valikko ei
   voi sallia mitä nappi ei salli. */
function nativeButton(cmd) {
  if (cmd === 'mix') {
    const wrap = $('mix-run');
    return wrap && wrap.querySelector ? wrap.querySelector('button') : null;
  }
  return $(cmd);
}

function nativeUsable(cmd, arg) {
  if (cmd === 'trailer') return true;
  if (cmd === 'lang') return !!state && (state.languages || ['fi']).includes(arg);
  if (cmd === 'export-dest') return !!state && (arg === 'fcp' || arg === 'resolve');
  if (cmd === 'history-goto') return !!state;
  const el = nativeButton(cmd);
  return !!el && !el.disabled && !(el.classList && el.classList.contains('hidden'));
}

/* Trailer-sivulla ei ole `__autoraffkatNativeRun`ia, mutta natiivi valikko säilyy
   sivun vaihdossa. Ennen siirtymää valikon kohdat kytketään pois käytöstä, jotta ne
   eivät jää päälle ilman käsittelijää; takaisin tullessa `startNativeMenu` piirtää ne. */
function nativeDisable() {
  const api = typeof window !== 'undefined' && window.pywebview ? window.pywebview.api : null;
  if (!api || typeof api.set_native_menu !== 'function' || typeof nativeMenuSpec !== 'function') {
    return;
  }
  Promise.resolve(api.set_native_menu(nativeMenuSpec({ ...nativeEnv(), usable: () => false })))
    .catch(() => {});
}

function nativeRun(cmd, arg) {
  if (cmd === 'trailer') { nativeDisable(); window.location.href = '/trailer'; }
  else if (cmd === 'lang') setLanguage(arg);
  else if (cmd === 'export-dest') setExportDest(arg);
  else if (cmd === 'history-goto') moveHistory('goto', arg);
  else nativeButton(cmd).click();
}

/* Pikanäppäinrivin `run` käyttää samaa polkua kuin valikko. */
function pressNative(cmd) {
  if (nativeUsable(cmd)) nativeRun(cmd);
}

function nativeEnv() {
  return {
    T,
    lang: LANG,
    keysText: (id) => {
      const row = SHORTCUTS.find((s) => s.id === id);
      return row && row.combos ? comboText(row.combos[0], onMac()) : '';
    },
    usable: nativeUsable,
    checked: (cmd, arg) => cmd === 'export-dest'
      && (state && state.export_dialect === 'resolve' ? 'resolve' : 'fcp') === arg,
    languages: () => ((state && state.languages) || ['fi']).map((code) => ({
      id: code, label: T(`lang.${code}`), current: !!state && code === state.language,
    })),
    history: () => {
      const select = $('history-branches');
      return select ? Array.from(select.options || []).map((option) => ({
        id: option.value,
        label: String(option.textContent).replace(/\s*✓$/, ''),
        current: option.value === select.value,
      })) : [];
    },
    sheetOpen: shortcutsOpen,
    run: nativeRun,
  };
}

/* Käynnistyksessä (boot): native_menu.js on ladattu vasta app.js:n kanssa, ja pienet
   testimittarit lataavat pelkän app.js:n ja leikkaavat boot():n pois. */
function startNativeMenu() {
  if (typeof createNativeMenuSync !== 'function') return;
  const nativeSync = createNativeMenuSync({
    getSpec: () => nativeMenuSpec(nativeEnv()),
    getApi: () => (typeof window !== 'undefined' && window.pywebview
      ? window.pywebview.api : null),
    hasFocus: () => typeof document.hasFocus !== 'function' || document.hasFocus(),
    /* Piirretty valikko (macOS) supistaa työkalurivin; selainvälilehti jää entiselleen. */
    onActive: () => document.body.classList.add('native-menus'),
  });

  /* Valikko tulee Pythonilta takaisin tänne (`gui.py`); ikkuna, joka sai valinnan, ajaa sen. */
  window.__autoraffkatNativeRun = (choice) => runNativeChoice(choice, nativeEnv());

  /* Pidetään valikko ajan tasalla kyselemällä: nappien tila muuttuu monessa paikassa
     (työ alkaa, tiedostot puuttuvat, historia liikkuu), ja kysely lähettää vain muutoksen. */
  setInterval(() => nativeSync.push(false), 750);
  window.addEventListener('focus', () => nativeSync.push(true));
  window.addEventListener('pywebviewready', () => nativeSync.push(true));
}

function toggleShortcuts() {
  if (shortcutsOpen()) closeShortcuts(); else openShortcuts();
}

function sheetFocusables(sheet) {
  return Array.from(sheet.querySelectorAll(
    'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'))
    .filter((el) => !el.disabled);
}

/* Tab ja vaihto+Tab kiertävät ikkunan sisällä, ja ulos karannut kohdistus
   palaa ensimmäiseen. */
function trapFocus(e) {
  const sheet = $('shortcut-sheet');
  const items = sheetFocusables(sheet);
  if (e.preventDefault) e.preventDefault();
  if (!items.length) { if (sheet.focus) sheet.focus(); return; }
  const at = items.indexOf(document.activeElement);
  let next;
  if (at < 0) next = e.shiftKey ? items.length - 1 : 0;
  else next = (at + (e.shiftKey ? -1 : 1) + items.length) % items.length;
  items[next].focus();
}

/* Näppäin näkyviin: <kbd>-vihje sen painikkeen kylkeen jonka se laukaisee,
   työkaluvihje («Vie XML (⌘E)») ja ruudunlukijalle aria-keyshortcuts. */
/* Vientikohteen vaihto: radionappi ja natiivi valikko kutsuvat tätä. */
function setExportDest(value) {
  state.export_dialect = value;
  renderExportDest();
  paintShortcutControls();
  /* Tallennetaan heti: valinta ei saa palata Final Cutiin latauksessa. */
  send().catch((err) => banner(err.message, true));
}

/* Vientikohde: Final Cut (oletus) tai Resolve. Valinta lähtee mukana
   vientipyynnössä ja palvelin muistaa sen projektille. */
function renderExportDest() {
  const host = $('export-dest');
  if (!host) return;
  host.textContent = '';
  host.setAttribute('aria-label', T('export.dest.label'));
  const current = state.export_dialect === 'resolve' ? 'resolve' : 'fcp';
  ['fcp', 'resolve'].forEach((value) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'ghost';
    b.setAttribute('role', 'radio');
    b.setAttribute('aria-checked', String(value === current));
    b.textContent = T(`export.dest.${value}`);
    b.addEventListener('click', () => setExportDest(value));
    host.append(b);
  });
  if (current === 'resolve') {
    const hint = document.createElement('span');
    hint.className = 'export-dest-hint';
    hint.textContent = T('export.dest.resolveHint');
    host.append(hint);
  }
}

function paintShortcutControls() {
  const mac = onMac();
  SHORTCUTS.filter((s) => s.control).forEach((s) => {
    const el = $(s.control);
    if (!el) return;
    const keys = s.combos.map((c) => comboText(c, mac)).join(` ${T('keys.or')} `);
    /* Työn alla olevan painikkeen teksti on «Viedään…», eikä vihjettä
       piirretä sen päälle; setBusy kutsuu tätä kun työ on ohi. */
    if (!(el.classList && el.classList.contains('busy'))) {
      const textKey = (s.control === 'export' && state.export_dialect === 'resolve')
        ? 'app.exportResolve' : s.text;
      el.textContent = T(textKey);
      const kbd = document.createElement('kbd');
      kbd.textContent = keys;
      el.append(' ', kbd);
    }
    el.setAttribute('title', `${T(s.label)} (${keys})`);
    el.setAttribute('aria-keyshortcuts', ariaKeys(s));
  });
}

/* Ohjeikkuna luettelosta, nykyisellä kielellä ja alustan muuntimella.
   Piirretään joka kerta uudestaan: kielen vaihto kutsuu renderStaticia. */
function renderShortcutSheet() {
  const sheet = $('shortcut-sheet');
  if (!sheet) return;
  const mac = onMac();
  const refocus = shortcutsOpen() && sheet.contains(document.activeElement);
  sheet.textContent = '';
  sheet.setAttribute('aria-labelledby', 'shortcut-title');

  const head = document.createElement('div');
  head.className = 'sheet-head';
  const title = document.createElement('h2');
  title.id = 'shortcut-title';
  title.textContent = T('keys.title');
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'ghost sheet-close';
  close.setAttribute('aria-label', T('keys.close.button'));
  const esc = document.createElement('kbd');
  esc.textContent = 'Esc';
  close.append(esc);
  close.addEventListener('click', () => closeShortcuts());
  head.append(title, close);
  sheet.append(head);

  const body = document.createElement('div');
  body.className = 'sheet-body';
  SHORTCUT_GROUPS.forEach((group) => {
    const rows = SHORTCUTS.filter((s) => s.group === group);
    if (!rows.length) return;
    const section = document.createElement('section');
    section.className = 'sheet-group';
    const h3 = document.createElement('h3');
    h3.id = `shortcut-group-${group}`;
    h3.textContent = T(`keys.group.${group}`);
    section.setAttribute('aria-labelledby', h3.id);
    const list = document.createElement('dl');
    rows.forEach((s) => {
      const row = document.createElement('div');
      row.className = 'sheet-row';
      row.dataset.shortcut = s.id;
      const keys = document.createElement('dt');
      if (s.pointer) {
        const gesture = document.createElement('span');
        gesture.className = 'gesture';
        gesture.textContent = T(s.pointer);
        keys.append(gesture);
      } else {
        s.combos.forEach((c, i) => {
          if (i) keys.append(` ${T('keys.or')} `);
          const kbd = document.createElement('kbd');
          kbd.textContent = comboText(c, mac);
          keys.append(kbd);
        });
      }
      const what = document.createElement('dd');
      what.textContent = T(s.label);
      row.append(keys, what);
      list.append(row);
    });
    section.append(h3, list);
    body.append(section);
  });
  sheet.append(body);
  if (refocus) close.focus();
}

/* Tiedoston avaus. Valitsin on kahdessa paikassa, koska selaimessa ei ole
   kolmatta: natiivi-ikkunassa sen antaa pywebview, selaimessa palvelin avaa
   Finderin puolestamme. Ilman jälkimmäistä nappi ei tee selaimessa mitään
   eikä kerro miksi. */
async function openXml(path) {
  if (!path && typeof window !== 'undefined' && window.pywebview && window.pywebview.api) {
    try {
      path = await window.pywebview.api.open_file_dialog();
    } catch (err) {
      console.error(err);
    }
  }
  if (!path) {
    try {
      const res = await fetch('/api/pick', { method: 'POST' });
      const data = await res.json();
      if (data.unavailable) { banner(T('app.noPicker'), true); return; }
      path = data.path || '';
    } catch (err) {
      banner(T('app.readFailed', { error: err.message }), true);
      return;
    }
    if (!path) return;          // käyttäjä perui
  }
  if (!path) return;
  const button = $('open');
  setBusy(button, true, T('app.reloading'));
  try {
    clearTimeout(pending);
    await send();
    const res = await fetch('/api/open', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    });
    const data = await res.json();
    if (!res.ok) {
      setBusy(button, false);
      banner(data.detail || T('app.readFailed', { error: 'Open failed' }), true);
      return;
    }
    state = data;
    programRange = [data.program_range && data.program_range.start,
                    data.program_range && data.program_range.end];
  } catch (err) {
    setBusy(button, false);
    banner(T('app.readFailed', { error: err.message }), true);
    return;
  }
  latest = null;
  setBusy(button, false);
  if (state.error) {
    banner(state.error, true);
    return;
  }
  banner('');
  renderHeader(); renderTracks(); renderGlobals();
  watchProgress();
  watchMixIfRunning();
  watchVideoIfRunning();
  if (state.progress && state.progress.ready) send();
}

/* Median valitsin: natiivi-ikkunassa pywebview, selaimessa palvelimen
   Finder-dialogi. Molemmat palauttavat polkuja tai tyhjän listan. */
async function pickMediaPaths() {
  let paths = null;
  if (window.pywebview && window.pywebview.api) {
    try { paths = await window.pywebview.api.open_media_dialog(); }
    catch (err) { console.error(err); }
  }
  if (!paths || paths.length === 0) {
    try {
      const response = await fetch('/api/pick-media', { method: 'POST' });
      const data = await response.json();
      if (data.unavailable) { banner(T('sync.noPicker'), true); return []; }
      paths = data.paths || [];
    } catch (err) {
      banner(T('app.readFailed', { error: err.message }), true);
      return [];
    }
  }
  return paths || [];
}

/* Tiedostojen lukeminen (ffprobe tiedosto kerrallaan) kestää verkkolevyltä
   sekunteja, joten paneeli ja palkki näkyvät heti. `mediaReading` on kesken
   oleva luku; sulkeminen kasvattaa `mediaEpoch`ia, jolloin myöhästyvä vastaus
   hylätään. */
let mediaDrops = Promise.resolve();   // pudotukset yksi kerrallaan
let mediaEpoch = 0;
let mediaClosed = 0;

function showMediaBar(fraction) {
  const bar = $('media-sync-bar');
  bar.textContent = '';
  if (fraction !== undefined) bar.append(progressBar(fraction));
}

async function inspectMedia(paths) {
  const add = $('media-sync-add');
  const gated = ['media-sync-estimate', 'media-sync-import', 'media-sync-listen']
    .map((id) => $(id));
  const before = gated.map((button) => button.disabled);
  add.disabled = true;
  gated.forEach((button) => { button.disabled = true; });
  $('media-sync-progress').textContent = T('sync.reading', { count: paths.length });
  showMediaBar(null);
  try {
    const response = await fetch('/api/media/inspect', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ paths }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not inspect media.');
    return data;
  } finally {
    add.disabled = false;
    gated.forEach((button, i) => { button.disabled = before[i]; });
    $('media-sync-progress').textContent = '';
    showMediaBar();
  }
}

async function openMedia(paths) {
  if (!paths) paths = await pickMediaPaths();
  if (!paths || paths.length === 0) return;
  const epoch = ++mediaEpoch;
  ['media-sync-reference', 'media-sync-timeline', 'media-sync-sources']
    .forEach((id) => $(id).replaceChildren());
  $('media-sync').classList.remove('hidden');
  try {
    const data = await inspectMedia(paths);
    if (epoch !== mediaEpoch) return;
    mediaImport = { paths, sources: data.sources, references: data.references,
                    reference: data.references[0] || null, result: null };
    $('media-sync').classList.remove('hidden');
    banner('');
    renderMediaSync();
  } catch (err) {
    if (epoch !== mediaEpoch) return;
    $('media-sync').classList.add('hidden');
    banner(err.message || T('app.readFailed', { error: err.message }), true);
  }
}

/* Lisää tiedostoja nykyiseen valintaan: valitsin avautuu uudestaan, koska
   yhdessä Finder-ikkunassa ei voi poimia tiedostoja useasta hakemistosta.
   Käsin syötetyt siirrot säilyvät yli uudelleenpiirron. */
async function addMediaFiles(dropped) {
  if (!mediaImport) { await openMedia(dropped); return; }
  const added = dropped || await pickMediaPaths();
  if (!added || added.length === 0) return;
  const merged = [...new Set([...mediaImport.paths, ...added])];
  if (merged.length === mediaImport.paths.length) return;
  const manual = {};
  $('media-sync-sources').querySelectorAll('input[data-media-path]').forEach((input) => {
    manual[input.dataset.mediaPath] = input.value;
  });
  const epoch = mediaEpoch;
  try {
    const data = await inspectMedia(merged);
    if (epoch !== mediaEpoch || !mediaImport) return;
    mediaImport.paths = merged;
    mediaImport.sources = data.sources;
    mediaImport.references = data.references;
    if (!data.references.includes(mediaImport.reference)) {
      mediaImport.reference = data.references[0];
    }
    if (mediaImport.result && mediaImport.result.tracks) {
      mediaImport.result.tracks = mediaImport.result.tracks.filter(
        (item) => merged.includes(item.path));
    }
    renderMediaSync();
    $('media-sync-sources').querySelectorAll('input[data-media-path]').forEach((input) => {
      if (manual[input.dataset.mediaPath] !== undefined) {
        input.value = manual[input.dataset.mediaPath];
      }
    });
    renderSyncTimeline();
  } catch (err) {
    banner(err.message || T('app.readFailed', { error: err.message }), true);
  }
}

/* Vain videoita, kaksi tai useampi äänellinen: etätallenne, jonka alusta on
   jo tahdistanut. Tiedostot alkavat samasta kohdasta ilman arviota. */
function videoOnlyImport() {
  return mediaImport.references.length > 1
    && !mediaImport.sources.some((source) => source.has_audio && !source.has_video);
}

/* Sininen nappi on seuraava askel. Jatkaa saa aina (valmiiksi synkattu
   aineisto), mutta sitä ei tarjota ennen arviota tai käsin annettua siirtoa. */
function paintSyncPrimary() {
  const done = !!(videoOnlyImport() || mediaImport.result
    || Object.keys(mediaImport.edited || {}).length);
  [['media-sync-estimate', !done], ['media-sync-import', done]].forEach(([id, on]) => {
    $(id).classList.toggle('primary', on);
    $(id).classList.toggle('soft', !on);
  });
}

function renderSyncTimeline() {
  const box = $('media-sync-timeline');
  if (!box || !mediaImport) return;
  paintSyncPrimary();
  box.replaceChildren();
  const list = $('media-sync-sources');
  const inputs = list.querySelectorAll ? list.querySelectorAll('input[data-media-path]') : [];
  const values = {};
  inputs.forEach((input) => { values[input.dataset.mediaPath] = Number(input.value); });
  const byPath = (path) => mediaImport.sources.find((item) => item.path === path);
  const reference = byPath(mediaImport.reference);
  if (!reference) return;
  const ready = !!(mediaImport.result && mediaImport.result.tracks);
  const rows = [{ path: reference.path, name: reference.name, duration: reference.duration,
                  shift: 0, reference: true, status: '' }];
  mediaImport.sources.filter((item) => item.has_audio && item.path !== reference.path)
    .forEach((source) => {
      const value = Number.isFinite(values[source.path]) ? values[source.path] : 0;
      const estimate = ready && mediaImport.result.tracks.find((item) => item.path === source.path);
      rows.push({ path: source.path, name: source.name, duration: source.duration,
                  shift: value, reference: false,
                  status: syncRowStatus(estimate, value, ready,
                                        !!(mediaImport.edited && mediaImport.edited[source.path])) });
    });
  const layout = syncTimelineLayout(rows);
  box.setAttribute('aria-label', T('sync.timelineAria', {
    count: rows.length - 1, camera: reference.name,
  }));
  layout.items.forEach((item, index) => {
    const cell = (mediaImport.bars || {})[rows[index].path];
    if (!cell) return;
    const zero = document.createElement('div');
    zero.className = 'sync-tl-zero';
    zero.style.left = `${layout.zero}%`;
    const bar = document.createElement('div');
    bar.className = `sync-tl-bar ${item.reference ? 'tl-ref' : `tl-${item.status}`}`;
    bar.style.left = `${item.left}%`;
    bar.style.width = `${item.width}%`;
    bar.textContent = syncOffsetLabel(item.shift);
    cell.track.replaceChildren(zero, bar);
    cell.status.textContent = item.reference ? '' : T(`sync.status.${item.status}`);
  });
  const scale = document.createElement('p');
  scale.className = 'sync-tl-scale';
  scale.textContent = T('sync.timelineScale', { span: syncDecimal(layout.span, 1) });
  box.append(scale);
}

/* Kameran ruudut: ketkä mikeille annetuista nimistä näkyvät, sekä laaja kuva. */
function paintCovers({ box, given }) {
  const names = [...new Set(Object.values(mediaImport.assign)
    .map((a) => (a.speaker || '').trim()).filter(Boolean))];
  box.textContent = '';
  given.covers = given.covers.filter((name) => names.includes(name));
  const tick = (text, checked, set, cover) => {
    const label = document.createElement('label');
    label.className = 'check';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.checked = checked;
    if (cover) input.dataset.cover = cover;
    input.addEventListener('change', () => { given.touched = true; set(input.checked); });
    label.append(input, Object.assign(document.createElement('span'), { textContent: text }));
    box.append(label);
  };
  names.forEach((name) => tick(name, given.covers.includes(name), (on) => {
    given.covers = given.covers.filter((n) => n !== name).concat(on ? [name] : []);
  }, name));
  tick(T('sync.wide'), given.context, (on) => { given.context = on; });
}

/* Tuonnissa annetut nimet avatun projektin raidoille. Koskematon kamera jää
   oletukseen (tai edellisen jakson perintöön). */
function applyAssignments(tracks, assign) {
  let changed = false;
  tracks.forEach((track) => {
    const path = [(track.parts || [])[0] && track.parts[0].path, track.path]
      .find((p) => p && assign[p]);
    const given = path && assign[path];
    if (!given) return;
    if (track.kind === 'audio') {
      const speaker = (given.speaker || '').trim();
      if (!speaker && !given.edited) return;
      track.config.speaker = speaker;
      track.config.role = speaker ? 'mic' : 'unused';
    } else if (given.own && (given.speaker || '').trim()) {
      /* Etätallenne: videossa on yksi ihminen, ja sen ääni on hänen mikkinsä. */
      track.config.speaker = '';
      track.config.covers = [given.speaker.trim()];
      track.config.context = false;
      track.config.role = 'shot';
    } else {
      if (!given.touched) return;
      track.config.covers = [...given.covers];
      track.config.context = !!given.context;
      track.config.role = given.covers.length || given.context ? 'shot' : 'unused';
    }
    changed = true;
  });
  return changed;
}

async function playMicSample(path, button) {
  const player = $('media-sync-sample');
  button.disabled = true;
  try {
    player.src = `/api/media/sample?path=${encodeURIComponent(path)}`;
    await player.play();
  } catch (err) {
    $('media-sync-progress').textContent = T('sync.previewFailed', { error: err.message });
  } finally {
    button.disabled = false;
  }
}

function renderMediaSync() {
  if (!mediaImport) return;
  const reference = $('media-sync-reference');
  reference.replaceChildren();
  mediaImport.references.forEach((path) => {
    const source = mediaImport.sources.find((item) => item.path === path);
    const option = document.createElement('option');
    option.value = path;
    option.textContent = source.name;
    option.selected = path === mediaImport.reference;
    reference.append(option);
  });
  /* Vajaa valinta (vain kameroita tai vain mikrofoneja) avaa paneelin,
     jotta puuttuva laji lisätään Lisää tiedostoja -napilla. Arviointi,
     tuonti ja kuuntelu sallitaan vasta kun valinnassa on sekä viitekamera
     että erillinen mikrofoni, kuten palvelimen tarkistus vaatii. */
  const hasReference = mediaImport.references.length > 0;
  const hasMicrophone = mediaImport.sources.some(
    (source) => source.has_audio && !source.has_video);
  const videoOnly = videoOnlyImport();
  const complete = hasReference && (hasMicrophone || videoOnly);
  const list = $('media-sync-sources');
  /* Arvion valmistuminen piirtää rivit uudestaan kesken nimen kirjoittamisen:
     kohdistus palautetaan. */
  const active = document.activeElement;
  const typing = active && active.dataset && active.dataset.speakerPath;
  list.replaceChildren();
  mediaImport.assign ||= {};
  mediaImport.bars = {};
  const ticks = [];
  /* Mikit ensin: nimet annetaan niille, ja kamerat kysyvät samoja nimiä. */
  const ordered = [...mediaImport.sources].sort((a, b) => a.has_video - b.has_video);
  ordered.forEach((source) => {
    const reference = source.path === mediaImport.reference;
    const row = document.createElement('div');
    row.className = `sync-source ${source.has_video ? 'is-camera' : 'is-mic'}`;
    const given = mediaImport.assign[source.path] ||= source.has_video
      ? { covers: [], context: false, touched: false }
      : { speaker: source.speaker || '', edited: false };
    /* Mikin lisääminen myöhemmin palauttaa kameralle nimiruudut. */
    if (source.has_video) {
      given.own = videoOnly && source.has_audio;
      if (given.own && given.speaker === undefined) given.speaker = source.speaker || '';
    }

    if (source.has_video) {
      const thumb = document.createElement('img');
      thumb.className = 'thumb';
      thumb.alt = '';
      thumb.loading = 'lazy';
      thumb.src = `/api/media/thumb?path=${encodeURIComponent(source.path)}`;
      row.append(thumb);
    } else {
      const play = document.createElement('button');
      play.type = 'button';
      play.className = 'soft play';
      play.textContent = '▶';
      play.setAttribute('aria-label', T('sync.playMic', { name: source.name }));
      play.title = T('sync.playMic', { name: source.name });
      play.addEventListener('click', () => playMicSample(source.path, play));
      row.append(play);
    }

    const estimate = mediaImport.result && mediaImport.result.tracks
      && mediaImport.result.tracks.find((item) => item.path === source.path);
    const name = document.createElement('div');
    name.className = 'sync-name';
    name.append(Object.assign(document.createElement('strong'), { textContent: source.name }));
    const hint = document.createElement('small');
    if (reference) hint.textContent = T('sync.clock');
    else if (estimate && estimate.shift_seconds !== null) {
      const score = Number(estimate.correlation);
      /* Osuvuusluku on kehittäjän mitta: näkyvissä vain kun rivi pitää tarkistaa. */
      const match = `r=${Number.isFinite(score) ? syncDecimal(score, 2) : '—'}`;
      name.title = match;
      hint.textContent = [
        syncRowStatus(estimate, estimate.shift_seconds, true, false) === 'check' ? match : '',
        estimate.window_expanded ? T('sync.expanded') : '',
      ].filter(Boolean).join(' · ');
    } else if (mediaImport.result) {
      const why = syncRowError(estimate);
      hint.textContent = T('sync.noEstimate') + (why ? ` (${why})` : '');
    }
    name.append(hint);
    row.append(name);

    if (source.has_video && !given.own) {
      const box = document.createElement('div');
      box.className = 'sync-covers';
      ticks.push({ box, given });
      row.append(box);
    } else {
      const field = document.createElement('input');
      field.type = 'text';
      field.className = 'sync-speaker';
      field.value = given.speaker;
      field.dataset.speakerPath = source.path;
      field.placeholder = T('sync.speakerPlaceholder');
      field.setAttribute('aria-label', `${source.name}: ${T('coverage.owner')}`);
      field.addEventListener('input', () => { given.speaker = field.value; given.edited = true; });
      /* Vain ruudut uudestaan: koko listan piirto veisi seuraavan napsautuksen. */
      field.addEventListener('change', () => ticks.forEach(paintCovers));
      row.append(field);
      if (typing === source.path && field.focus) setTimeout(() => field.focus(), 0);
    }

    if (source.has_audio) {
      const track = document.createElement('div');
      track.className = 'sync-tl-track';
      const status = document.createElement('span');
      status.className = 'sync-tl-status';
      mediaImport.bars[source.path] = { track, status };
      row.append(track, status);
    }
    if (source.has_audio && !reference) {
      const shiftLabel = document.createElement('label');
      shiftLabel.className = 'sync-offset hidden';
      shiftLabel.textContent = T('sync.offset');
      const input = document.createElement('input');
      input.type = 'number'; input.step = '0.01'; input.dataset.mediaPath = source.path;
      input.addEventListener('input', () => {
        if (!mediaImport.edited) mediaImport.edited = {};
        mediaImport.edited[source.path] = true;
        renderSyncTimeline();
      });
      input.value = estimate && estimate.shift_seconds !== null
        ? Number(estimate.shift_seconds).toFixed(2) : '0';
      shiftLabel.append(input);
      mediaImport.bars[source.path].track.addEventListener('click', () => {
        shiftLabel.classList.toggle('hidden');
      });
      mediaImport.bars[source.path].track.title = T('sync.editOffset');
      const check = document.createElement('button');
      check.type = 'button';
      check.className = 'soft small';
      check.textContent = T('sync.check');
      check.disabled = !complete;
      check.addEventListener('click', () => playSyncPreview('speaker', source.path));
      row.append(check, shiftLabel);
    }
    list.append(row);
  });
  ticks.forEach(paintCovers);
  renderSyncTimeline();
  $('media-sync-estimate').disabled = !complete;
  $('media-sync-import').disabled = !complete;
  $('media-sync-listen').disabled = !complete;
  $('media-sync-progress').textContent = videoOnly ? T('sync.videoOnly') : complete ? ''
    : !hasReference && !hasMicrophone
      ? `${T('sync.needCamera')} ${T('sync.needMic')}`
      : !hasReference ? T('sync.needCamera') : T('sync.needMic');
}

async function estimateMediaSync() {
  if (!mediaImport || !mediaImport.reference) return;
  const button = $('media-sync-estimate');
  setBusy(button, true, T('sync.estimating'));
  $('media-sync-reference').disabled = true;
  $('media-sync-add').disabled = true;
  /* Päänäkymän Tuo media -nappikin on lisäysnappi (ks. alhaalla), joten se
     on pois käytöstä arvioinnin ajan samasta syystä: polut eivät saa
     vaihtua kesken ajon. */
  $('open-media').disabled = true;
  try {
    const response = await fetch('/api/media/estimate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        paths: mediaImport.paths,
        reference: mediaImport.reference,
        window: $('media-sync-window').value,
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Estimate failed.');
    let pollFailures = 0;
    while (true) {
      await new Promise((resolve) => setTimeout(resolve, 800));
      /* Yksittäinen epäonnistunut kysely ei saa katkaista seurantaa: palvelimen
         työ jatkuu, ja katkaisu jättäisi napin päälle (ja seuraava painallus
         törmäisi käynnissä olevaan arvioon). */
      let job;
      try {
        const pollResponse = await fetch('/api/state');
        const pollData = await pollResponse.json();
        /* HTTP- tai JSON-virhevastaus ilman media_sync-tilaa on yhtä lailla
           epäonnistunut kysely: se kuuluu uudelleenyrityksen piiriin eikä saa
           nollata laskuria (Devin-arvio 2026-11-18). */
        if (!pollResponse.ok || !pollData || !pollData.media_sync) {
          throw new Error(T('sync.pollFailed'));
        }
        job = pollData.media_sync;
      } catch (pollErr) {
        pollFailures += 1;
        if (pollFailures >= 5) throw pollErr;
        continue;
      }
      pollFailures = 0;
      if (job.current) {
        showMediaBar(job.fraction);
        $('media-sync-progress').textContent = T('sync.progress', {
          name: job.current, percent: Math.round(job.fraction * 100),
        });
      }
      if (job.error) throw new Error(job.error);
      if (job.ready) {
        /* Paneelin voi sulkea arvioinnin aikanakin: Sulje hylkää koko
           valinnan, joten myöhästyvää tulosta ei enää liitetä mihinkään. */
        if (mediaImport) {
          mediaImport.result = job.result;
          mediaImport.edited = {};
          renderMediaSync();
        }
        break;
      }
    }
  } catch (err) {
    $('media-sync-progress').textContent = T('sync.estimateFailed', { error: err.message });
  } finally {
    $('media-sync-reference').disabled = false;
    $('media-sync-add').disabled = false;
    $('open-media').disabled = false;
    showMediaBar();
    setBusy(button, false);
  }
}

function collectSyncOffsets() {
  const shifts = {};
  let invalid = false;
  $('media-sync-sources').querySelectorAll('input[data-media-path]').forEach((input) => {
    const value = Number(input.value);
    if (!Number.isFinite(value)) invalid = true;
    else shifts[input.dataset.mediaPath] = value;
  });
  return invalid ? null : shifts;
}

async function playSyncPreview(kind, target) {
  if (!mediaImport) return;
  const shifts = collectSyncOffsets();
  if (!shifts) {
    $('media-sync-progress').textContent = T('sync.importFailed', { error: 'Offsets must be numbers.' });
    return;
  }
  $('media-sync-progress').textContent = T('sync.previewRendering');
  try {
    const response = await fetch('/api/media/preview', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        paths: mediaImport.paths,
        reference: mediaImport.reference,
        shifts,
        kind,
        target,
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Preview failed.');
    const video = $('media-sync-preview');
    video.src = data.url;
    $('media-sync-preview-box').classList.remove('hidden');
    video.play();
    $('media-sync-progress').textContent = '';
  } catch (err) {
    $('media-sync-progress').textContent = T('sync.previewFailed', { error: err.message });
  }
}

/* Arvio tuonnin mukaan, jotta tulos näkyy raitakorteissa myöhemmin:
   käsin muutettu tai arvioimaton siirto merkitään käsin annetuksi. */
function syncRecord() {
  const tracks = {};
  const estimates = (mediaImport.result && mediaImport.result.tracks) || [];
  estimates.forEach((item) => {
    const edited = !!(mediaImport.edited && mediaImport.edited[item.path]);
    const measured = item.shift_seconds !== null && !edited;
    tracks[item.path] = {
      correlation: measured ? item.correlation : null,
      manual: !measured,
      window_expanded: measured && !!item.window_expanded,
    };
  });
  return { reference: mediaImport.reference, tracks };
}

async function importSyncedMedia() {
  if (!mediaImport || !mediaImport.reference) return;
  const button = $('media-sync-import');
  setBusy(button, true, T('sync.importing'));
  const shifts = collectSyncOffsets();
  if (!shifts) {
    $('media-sync-progress').textContent = T('sync.importFailed', { error: 'Offsets must be numbers.' });
    setBusy(button, false);
    return;
  }
  try {
    const response = await fetch('/api/media/import', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ paths: mediaImport.paths, shifts, sync: syncRecord() }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Import failed.');
    $('media-sync').classList.add('hidden');
    const assign = mediaImport.assign || {};
    mediaImport = null;
    await openXml(data.path);
    if (applyAssignments(state.tracks || [], assign)) {
      renderTracks();
      schedule(0);
    }
    if (typeof Shell !== 'undefined') Shell.page.select(Shell.firstTab(state));
  } catch (err) {
    $('media-sync-progress').textContent = T('sync.importFailed', { error: err.message });
  } finally {
    setBusy(button, false);
  }
}

async function relinkFiles(searchDir) {
  const button = $('relink');
  if (!searchDir && typeof window !== 'undefined' && window.pywebview && window.pywebview.api) {
    try {
      searchDir = await window.pywebview.api.open_folder_dialog();
    } catch (err) {
      console.error(err);
    }
  }
  if (!searchDir) {
    try {
      const res = await fetch('/api/pick-folder', { method: 'POST' });
      const data = await res.json();
      if (!data.unavailable && data.path) {
        searchDir = data.path;
      }
    } catch (err) {
      // ignore
    }
  }
  if (button) setBusy(button, true, T('app.relinking'));
  try {
    clearTimeout(pending);
    await send();
    const res = await fetch('/api/relink', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ search_dir: searchDir || '' }),
    });
    const data = await res.json();
    if (!res.ok) {
      banner(data.detail || T('app.relinkNotFound'), true);
      return;
    }
    if (data.relinked > 0) {
      banner(T('app.relinkedCount', { n: data.relinked }), false);
      state = await (await fetch('/api/state')).json();
      renderHeader();
      renderTracks();
      renderGlobals();
      watchProgress();
      if (state.progress && state.progress.ready) send();
    } else {
      banner(T('app.relinkNotFound'), true);
    }
  } catch (err) {
    banner(err.message || T('app.relinkNotFound'), true);
  } finally {
    if (button) setBusy(button, false);
  }
}

// Leikkauslista on oletuksena kiinni: sitä tarvitaan harvoin, ja soitin
// tarvitsee tilan. Avattu tai suljettu tila muistetaan (2026-12-20).
function restoreCutList() {
  const cuts = $('cuts');
  if (!cuts) return;
  try { cuts.open = localStorage.getItem('autoraffkat.cuts.open') === '1'; } catch { /* ei tallennusta */ }
  cuts.addEventListener('toggle', () => {
    try { localStorage.setItem('autoraffkat.cuts.open', cuts.open ? '1' : '0'); } catch { /* ei tallennusta */ }
  });
}

async function boot() {
  restoreCutList();
  state = await (await fetch('/api/state')).json();
  programRange = [state.program_range && state.program_range.start,
                  state.program_range && state.program_range.end];
  setLang(state.language || 'fi');
  renderStatic();
  renderLanguage();
  startNativeMenu();
  if (state.error) { banner(state.error, true); return; }
  renderHeader();
  renderTracks();
  renderGlobals();
  watchProgress();
  watchMixIfRunning();
  watchVideoIfRunning();
  if (state.progress && state.progress.ready) send();
}

/* Merkit asetetaan toistopäähän (player.js); aikajanan napsautus siirtää toistopäätä. */
$('mark-in').addEventListener('click', () => markAtPlayhead('in'));
$('mark-out').addEventListener('click', () => markAtPlayhead('out'));
$('range-in').addEventListener('change', readProgramRangeFields);
$('range-out').addEventListener('change', readProgramRangeFields);
$('range-clear').addEventListener('click', () => {
  programRange = [null, null]; renderProgramRange(); schedule(0);
});
$('bar').addEventListener('click', (event) => {
  if (!latest || !latest.program) return;
  const rect = $('bar').getBoundingClientRect();
  const viewStart = latest.preview && latest.preview.view_start != null
    ? latest.preview.view_start : (previewWindow ? previewWindow[0] : latest.program.start);
  const viewEnd = latest.preview && latest.preview.view_end != null
    ? latest.preview.view_end : (previewWindow ? previewWindow[1] : latest.program.end);
  const at = viewStart + (viewEnd - viewStart) * ((event.clientX - rect.left) / rect.width);
  const y = event.clientY - rect.top;
  if (pictureRow && y >= pictureRow.top && y <= pictureRow.bottom) {
    const index = latest.segments.findIndex((s) => s.start <= at && at < s.end);
    if (index >= 0) { selectShot(index); return; }
  }
  seekPlayer(at);
});
$('open').addEventListener('click', () => openXml());
$('start-import').addEventListener('click', () => openMedia());
$('start-open').addEventListener('click', () => openXml());
/* Aloitusnäkymä piilottaa otsakkeen Trailer-linkin; sama polku kuin valikossa. */
$('start-trailer').addEventListener('click', () => nativeRun('trailer'));
/* Päänäkymän Tuo media -nappi on sama toiminto kuin paneelin Lisää
   tiedostoja -nappi: auki olevaan synkkausvalintaan se YHDISTÄÄ uudet
   tiedostot, ei aloita alusta. Kamerat ja mikrofonit ovat usein eri
   hakemistoissa, ja käyttäjä painelee luontevasti samaa nappia kahdesti —
   jos toinen painallus aloittaisi alusta, ensimmäinen poiminta häviäisi
   äänekkäästi. Aloitus alusta on paneelin Sulje-nappi. */
$('open-media').addEventListener('click', () => addMediaFiles());
$('media-sync-add').addEventListener('click', () => addMediaFiles());
$('media-sync-close').addEventListener('click', () => {
  /* Sulkeminen hylkää koko tuontivalinnan: Tuo media yhdistää auki olevaan
     valintaan, joten aloitus alusta tapahtuu sulkemalla paneeli ensin. */
  mediaImport = null;
  mediaEpoch += 1;
  mediaClosed += 1;
  showMediaBar();
  $('media-sync').classList.add('hidden');
});
$('media-sync-reference').addEventListener('change', (event) => {
  if (mediaImport) {
    mediaImport.reference = event.target.value;
    mediaImport.result = null;
    /* Siirrot ovat suhteessa vertailukameraan, ja renderMediaSync nollaa
       kentät: käsin muokkauksen merkki ei saa jäädä vanhan kameran jäljiltä
       (Devin-arvio 2026-11-18). */
    mediaImport.edited = {};
    renderMediaSync();
  }
});
$('media-sync-estimate').addEventListener('click', estimateMediaSync);
$('media-sync-listen').addEventListener('click', () => playSyncPreview('all'));
$('media-sync-import').addEventListener('click', importSyncedMedia);
$('export').addEventListener('click', exportXml);
$('render').addEventListener('click', renderVideo);
$('render-stop').addEventListener('click', () => stopJob('/api/render/stop', $('render-stop')));
const relinkBtnEl = $('relink');
if (relinkBtnEl) relinkBtnEl.addEventListener('click', () => relinkFiles());
/* Lukeminen jatkuu verhokäyrien laskentana taustalla, joten painike vapautuu
   vasta kun se on ohi — ei kun pyyntö palaa. Muuten nappi näyttäisi
   valmiilta samalla kun tilarivi laskee vielä käyriä, ja uusi klikkaus
   aloittaisi saman työn alusta. */
$('reload').addEventListener('click', async () => {
  const button = $('reload');
  if (button.disabled) return;
  setBusy(button, true, T('app.reloading'));
  try {
    clearTimeout(pending);
    await send();
    state = await (await fetch('/api/reload', { method: 'POST' })).json();
    programRange = [state.program_range && state.program_range.start,
                    state.program_range && state.program_range.end];
  } catch (err) {
    setBusy(button, false);
    banner(T('app.readFailed', { error: err.message }), true);
    return;
  }
  latest = null;
  if (state.error) {
    setBusy(button, false);
    banner(state.error, true);
    return;
  }
  banner('');
  renderHeader(); renderTracks(); renderGlobals();
  watchProgress();
  watchMixIfRunning();
  watchVideoIfRunning();
  if (state.progress && state.progress.ready) setBusy(button, false);
});
window.addEventListener('resize', () => { drawBar(); renderRuler(); });
/* Canvas ei seuraa CSS:ää: kun järjestelmän ulkoasu vaihtuu (theme.js), palkki piirretään uusilla väreillä. */
document.addEventListener('selkea-theme', () => { if (latest) drawBar(); });
window.addEventListener('keydown', (e) => onShortcutKey(e));
$('history-undo').addEventListener('click', () => moveHistory('undo'));
$('history-redo').addEventListener('click', () => moveHistory('redo'));
$('history-branches').addEventListener('change', (event) => moveHistory('goto', event.target.value));
$('shortcuts').addEventListener('click', () => openShortcuts());
$('command-palette').addEventListener('close', () => {
  if (paletteReturn) restorePaletteFocus();
});
$('command-palette').addEventListener('click', (e) => {
  if (e.target === $('command-palette')) closePalette();
});
$('shortcut-sheet').addEventListener('close', () => {
  if (shortcutReturn) restoreShortcutFocus();
});
/* Klikkaus taustaan sulkee: modaalin <dialog>in tausta on ikkuna itse. */
$('shortcut-sheet').addEventListener('click', (e) => {
  if (e.target === $('shortcut-sheet')) closeShortcuts();
});
window.addEventListener('dragover', (e) => e.preventDefault());
window.addEventListener('dragenter', (e) => e.preventDefault());
/* Pudotus: gui.py lajittelee natiivin tapahtuman ja kutsuu tätä oikeilla
   poluilla (pywebviewFullPath). Projekti avataan openXmlillä, kaikki muut
   tiedostot mediana openMediaan; ffprobe päättää, onko tiedosto mediaa. */
window.__autoraffkatDropped = (plan) => {
  if (plan.unsupported && plan.unsupported.length) {
    banner(T('drop.unresolved', { names: plan.unsupported.join(', ') }), true);
  }
  /* Avoimeen tuontipaneeliin pudotetut tiedostot lisätään valintaan kuten
     Lisää tiedostoja -napilla: aiemmin pudotus korvasi valinnan, ja kamerat
     katosivat kun mikit pudotettiin perään. Arvioinnin ajan lisäys on pois
     käytöstä, joten pudotuskin ohitetaan. */
  if (plan.media && plan.media.length) {
    /* Lukemisen aikana pudotetut odottavat vuoroaan ja lisätään perään.
       Paneelin sulkeminen hylkää myös jonossa olevat. */
    const closed = mediaClosed;
    mediaDrops = mediaDrops.then(() => {
      if (closed !== mediaClosed) return null;
      if (mediaImport && !$('media-sync').classList.contains('hidden')) {
        return $('media-sync-add').disabled ? null : addMediaFiles(plan.media);
      }
      return openMedia(plan.media);
    });
  }
  else if (plan.project) openXml(plan.project);
};
/* Natiivi-ikkunan pudotus: Pythonille menee vain tiedostojen nimet tyhjän
   elementin kautta, ja pywebview liittää niihin oikeat polut. Koko
   tapahtuman vieminen kesti sekunteja (ks. gui.register_drop). */
window.addEventListener('drop', (e) => {
  e.preventDefault();
  const files = Array.from((e.dataTransfer && e.dataTransfer.files) || [],
                           (f) => ({ name: f.name }));
  if (!window.pywebview || !files.length) return;
  const forwarded = new Event('drop');
  Object.defineProperty(forwarded, 'dataTransfer', { enumerable: true, value: { files } });
  $('drop-bridge').dispatchEvent(forwarded);
});

boot();
