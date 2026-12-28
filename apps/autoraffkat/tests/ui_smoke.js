'use strict';

/* Käyttöliittymän savutesti.
 *
 * `node --check` tarkistaa vain syntaksin, eikä siis huomaa määrittelemätöntä
 * muuttujaa. Sellainen pääsi kerran läpi: renderAudio viittasi poistettuun
 * `busy`-muuttujaan, jolloin koko piirto keskeytyi ja "Lue uudestaan" jäi
 * ikuisesti kehräämään.
 *
 * Tämä lataa i18n.js:n, sync_timeline.js:n ja app.js:n valeselaimeen ja ajaa jokaisen
 * piirtofunktion oikealla palvelimen tuottamalla tilarakenteella. Mikä tahansa
 * ajonaikainen virhe kaataa testin.
 *
 * Käyttö: node ui_smoke.js <static-hakemisto> <state.json> <latest.json>
 */

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const [staticDir, statePath, latestPath] = process.argv.slice(2);

/* Kaikki luodut elementit talteen, jotta niiden käsittelijät voidaan
   laukaista. Renderöinti yksin kattaa vain puolet koodista: klikkaukset ja
   kentät ovat se toinen puoli, ja juuri sieltä löytyy viittaus muuttujaan
   jota ei ole. */
const created = [];

/* Tunnukselliset elementit talteen, jotta $() löytää juuri sen elementin
   jonka koodi loi. Ilman tätä getElementById palautti aina uuden tyhjän
   divin, ja paikallaan vaihtaminen näytti onnistuvan tekemättä mitään. */
const registry = new Map();

function makeElement(tag) {
  const el = {
    _handlers: {},
    tagName: (tag || 'div').toUpperCase(),
    children: [],
    dataset: {},
    /* style on tavallinen olio, mutta app.js asettaa CSS-muuttujia:
       ilman setPropertya piirto kaatuisi tähän. */
    style: { setProperty(name, value) { this[name] = value; },
             removeProperty(name) { delete this[name]; },
             getPropertyValue(name) { return this[name] || ''; } },
    attributes: {},
    _text: '',
    _id: '',
    innerHTML: '',
    get id() { return this._id; },
    set id(value) { this._id = String(value); registry.set(this._id, this); },
    get textContent() { return this._text; },
    set textContent(value) { this._text = String(value); this.children = []; },
    classList: {
      _set: new Set(),
      add(...n) { n.forEach((x) => this._set.add(x)); },
      remove(...n) { n.forEach((x) => this._set.delete(x)); },
      toggle(n, on) { if (on === undefined ? !this._set.has(n) : on) this._set.add(n); else this._set.delete(n); },
      contains(n) { return this._set.has(n); },
    },
    /* Esikatselun <video>: app.js kutsuu play()ta asetettuaan src:n. */
    play() {},
    append(...nodes) {
      nodes.forEach((n) => { if (n && typeof n === 'object') n._parent = this;
                             this.children.push(n); });
    },
    replaceChildren(...nodes) { this.children = nodes; },
    appendChild(node) {
      if (node && typeof node === 'object') node._parent = this;
      this.children.push(node);
      return node;
    },
    /* Paikallaan vaihtaminen on oikea DOM-toiminto ja app.js käyttää sitä,
       jotta säätimiä ei piirretä uudestaan kesken raahauksen. */
    replaceWith(node) {
      const parent = this._parent;
      if (!parent) return;
      const at = parent.children.indexOf(this);
      if (at >= 0) parent.children[at] = node;
      node._parent = parent;
      if (this._id) registry.set(this._id, node);
    },
    remove() {},
    /* Osoittimen kaappaus on oikea DOM-toiminto, ja zoomaus käyttää sitä.
       Ilman näitä vetokäsittelijä kaatuu vain testissä. */
    setPointerCapture() {},
    releasePointerCapture() {},
    setAttribute(name, value) { this.attributes[name] = value; },
    getAttribute(name) { return this.attributes[name]; },
    removeAttribute(name) { delete this.attributes[name]; },
    /* Ohjeikkuna kysyy onko kohdistus sen sisällä. */
    contains(node) {
      for (let n = node; n; n = n._parent) if (n === this) return true;
      return false;
    },
    addEventListener(type, fn) {
      (this._handlers[type] = this._handlers[type] || []).push(fn);
    },
    removeEventListener() {},
    querySelectorAll() { return []; },
    querySelector() { return null; },
    getContext() {
      return new Proxy({}, { get: () => () => {}, set: () => true });
    },
    focus() {},
    click() { this.clicks = (this.clicks || 0) + 1; },
    /* Oikeassa <input>:issä on select(); ilman tätä kentän
       kohdistuskäsittelijä kaatuisi tyngässä eikä oikeassa selaimessa. */
    select() {},
    /* Sijainti ja koko: esikatselupalkki ja viivain laskevat leveydestä,
       joten ilman tätä ne palaisivat heti eivätkä testaisi mitään. */
    getBoundingClientRect() {
      const y = (this._index || 0) * 40;
      return { left: 40, top: y, right: 140, bottom: y + 20,
               width: 100, height: 20, x: 40, y };
    },
    // Canvas-mitat, jotta drawBar laskee jotain järkevää.
    clientWidth: 1200,
    width: 1200,
    height: 120,
  };
  el.classList._set = new Set();
  el._index = created.length;
  created.push(el);
  return el;
}

/* Raahauksen dataTransfer. Kytkentätaulu kirjoittaa siihen raidan avaimen ja
   lukee sen pudotuksessa; ilman tätä koko raahauspolku jäisi ajamatta. */
function transfer() {
  const data = {};
  return {
    effectAllowed: '', dropEffect: '',
    setData(type, value) { data[type] = String(value); },
    getData(type) { return data[type] || ''; },
  };
}

/* Laukaisee kaikki tallennetut käsittelijät. Poikkeukset kerätään, koska yksi
   rikkinäinen käsittelijä ei saa estää muiden testaamista. */
let fired = 0;

function fireAll(report) {
  const snapshot = created.slice();
  for (const el of snapshot) {
    for (const [type, handlers] of Object.entries(el._handlers)) {
      for (const fn of handlers) {
        fired += 1;
        try {
          /* Tapahtuma on se mitä selain antaa, ei vähempää: puuttuva
             `stopPropagation` näkyisi tuotannossa vasta klikkauksena joka
             tekee kaksi asiaa yhtä aikaa, eikä testi kertoisi siitä. */
          /* Osoitin- ja rullatapahtumien kentät mukaan: zoomaus lukee
             `clientX`:n ja `deltaY`:n, ja ilman niitä laskenta tuottaa
             NaN:ia jota mikään ei huomaisi. */
          fn.call(el, { target: el, preventDefault() {}, stopPropagation() {},
                        metaKey: false, ctrlKey: false, key: 'a',
                        clientX: 120, clientY: 40, deltaY: -100, pointerId: 1,
                        dataTransfer: transfer() });
        } catch (err) {
          report(`${el.tagName}.${type}`, err);
        }
      }
    }
  }
  /* Sukupolvi kerrallaan: osa käsittelijöistä piirtää koko raitalistan
     uudestaan, jolloin syntyy uusi joukko elementtejä. Jos irronneiden
     rivien käsittelijät laukaistaan vielä seuraavallakin kierroksella, määrä
     kasvaa kierros kierrokselta eksponentiaalisesti eikä kerro mitään uutta:
     seuraava kierros piirtää saman käyttöliittymän joka tapauksessa. */
  created.length = 0;
}

const document = {
  body: makeElement('body'),
  createElement: (tag) => makeElement(tag),
  createTextNode: (text) => ({ nodeType: 3, textContent: String(text) }),
  getElementById(id) {
    if (!registry.has(id)) registry.set(id, makeElement('div'));
    return registry.get(id);
  },
  querySelector() { return makeElement('div'); },
  querySelectorAll(selector) {
    // renderStatic kysyy [data-t]-elementit; palautetaan muutama.
    if (selector === '[data-t]') {
      return [
        Object.assign(makeElement('h2'), { dataset: { t: 'app.globals' } }),
        Object.assign(makeElement('h3'), { dataset: { t: 'app.audio' } }),
      ];
    }
    return [];
  },
  addEventListener() {},
};

const state = JSON.parse(fs.readFileSync(statePath, 'utf8'));
const latest = JSON.parse(fs.readFileSync(latestPath, 'utf8'));

/* Reititetty fetch: app.js kutsuu boot():ia latautuessaan, joten tyhjä
   vastaus kaataisi piirron ennen kuin testi ehtii tehdä mitään. Samalla myös
   boot() tulee ajetuksi oikeasti. */
const routes = {
  '/api/state': () => state,
  '/api/settings': () => latest,
  '/api/plugins': () => ({ plugins: [{ name: 'Example', path: '/x/Example.vst3' }] }),
  '/api/plugin-params': () => ({
    total: 9,
    params: [
      { name: 'mix', label: 'Mix', type: 'float', min: 0, max: 100, step: 0.1,
        value: 50, units: '%' },
      { name: 'bypass', label: 'Bypass', type: 'bool', value: false },
      { name: 'mode', label: 'Mode', type: 'choice', value: 'Voice',
        choices: ['Voice', 'Music'] },
    ],
  }),
  '/api/defaults': () => ({ globals: state.globals, audio: state.audio }),
  '/api/language': () => ({ language: 'fi', languages: ['fi', 'en'] }),
  '/api/inserts': () => ({ ok: true, inserts: [] }),
  '/api/export': () => ({ ok: true, path: '/x/out.fcpxml', cuts: 3, warnings: [] }),
  '/api/mix': () => ({ ok: true, running: true }),
  /* Mittauksen käynnistys palauttaa koko tilan, kuten palvelin. `running`
     on false, koska true panisi `watchVideo`n kyselemään uudestaan
     loputtomiin — testi ajaa sen kerran ja se riittää. */
  '/api/video': () => state,
  '/api/pick': () => ({ path: '/x/valittu.fcpxml' }),
  '/api/media/estimate': () => ({ accepted: true }),
  '/api/media/import': () => ({ path: '/x/autoraffkat-source.fcpxml' }),
  '/api/media/preview': () => ({ url: '/api/media/preview/abc123.mp4', start: 8.0, duration: 10.0 }),
  '/api/state': () => ({ ...state, video: { progress: { running: false } }, media_sync: { running: false, ready: true, fraction: 1, current: '', error: '', result: { tracks: [{ path: '/x/mic.wav', name: 'Mic', shift_seconds: 0.25, correlation: 0.91 }] } } }),
  '/api/open': () => state,
  '/api/pan-auto': () => state,
  '/api/final-cut': () => ({ ok: true }),
  '/api/reveal': () => ({ ok: true }),
  '/api/reload': () => state,
};

/* Ikkunan kuuntelijat talteen: pikanäppäinten käsittelijä on ikkunassa, ja
   ilman tätä se jäisi kokonaan ajamatta. */
const windowHandlers = {};

const context = {
  document,
  window: {
    addEventListener(type, fn) { (windowHandlers[type] = windowHandlers[type] || []).push(fn); },
    devicePixelRatio: 2,
    location: { href: '' },
  },
  getComputedStyle: () => ({ getPropertyValue: () => '#123456' }),
  fetch: async (url, opts) => {
    /* Pisin reitti voittaa: '/api/pick' on '/api/pick-media'n etuliite,
       joten ensimmäinen osuma olisi väärä reitti. */
    const key = Object.keys(routes).sort((a, b) => b.length - a.length)
      .find((r) => String(url).startsWith(r));
    if (!key) throw new Error(`savutesti: tuntematon reitti ${url}`);
    const body = opts && opts.body ? JSON.parse(opts.body) : undefined;
    /* Palvelin tekee pyydetyn, luki sivu vastauksen tai ei. */
    const said = routes[key](body);
    return { ok: true, json: async () => said, text: async () => '' };
  },
  setTimeout: () => 0,
  clearTimeout: () => {},
  setInterval: () => 0,
  clearInterval: () => {},
  AbortController: function () { this.abort = () => {}; this.signal = null; },
  routes,
  console,
  JSON,
  Math,
  Object,
  Number,
  String,
  Array,
  Boolean,
  Date,
  encodeURIComponent,
};
context.globalThis = context;
vm.createContext(context);

for (const name of ['i18n.js', 'shortcuts.js', 'sync_timeline.js', 'native_menu.js', 'feedback.js', 'app.js', 'player.js']) {
  vm.runInContext(fs.readFileSync(path.join(staticDir, name), 'utf8'), context,
                  { filename: name });
}

/* Kattavuusmittari: jokainen ylätason funktio kääritään laskuriin. Näin
   testi kertoo suoraan mitä se EI aja — uusi funktio jota kukaan ei kutsu on
   juuri se paikka johon seuraava ajonaikainen virhe piiloutuu. */
const calls = new Map();
const NEVER_CALLED_OK = new Set([
  'boot',        // ajetaan app.js:n latauksessa, ennen käärimistä
  'setLang',     // kutsutaan suoraan testistä ennen käärimistä
  'T',           // sama
]);

for (const name of Object.keys(context)) {
  const value = context[name];
  if (typeof value !== 'function' || !/^[a-z]/.test(name)) continue;
  if (['fetch', 'setTimeout', 'clearTimeout', 'setInterval', 'clearInterval',
       'getComputedStyle', 'encodeURIComponent'].includes(name)) continue;
  calls.set(name, 0);
  context[name] = function wrapped(...args) {
    calls.set(name, calls.get(name) + 1);
    return value.apply(this, args);
  };
}

let failures = 0;
vm.runInContext("pluginList = [{ name: 'Example', path: '/x/Example.vst3' }]", context);
function run(label, fn) {
  try {
    fn();
  } catch (err) {
    failures += 1;
    console.error(`  ${label}: ${err.name}: ${err.message}`);
  }
}

/* Molemmat kielet ja molemmat tilat: käsittely päällä ja pois. */
for (const lang of ['fi', 'en']) {
  for (const audioOn of [false, true]) {
    /* app.js:n `let state` on leksikaalinen sidos eikä globaalin objektin
       ominaisuus, joten sille on sijoitettava skriptin sisältä. */
    const fresh = JSON.parse(JSON.stringify(state));
    fresh.audio.enabled = audioOn;
    fresh.audio.duck = audioOn;
    fresh.audio.declick = audioOn;
    fresh.audio.room_track = audioOn && fresh.tracks.length ? fresh.tracks[0].key : '';
    context.__state = fresh;
    context.__latest = JSON.parse(JSON.stringify(latest));
    vm.runInContext('state = __state; latest = __latest;', context);
    context.setLang(lang);

    const tag = `${lang}/${audioOn ? 'audio' : 'plain'}`;
    run(`${tag} renderStatic`, () => context.renderStatic());
    run(`${tag} renderLanguage`, () => context.renderLanguage());
    run(`${tag} renderHeader`, () => context.renderHeader());
    run(`${tag} plugin name lookup`, () => {
      if (context.pluginPath('Example') !== '/x/Example.vst3') {
        throw new Error('plugin name did not resolve to its path');
      }
    });
    run(`${tag} renderTracks`, () => context.renderTracks());
    run(`${tag} renderGlobals`, () => context.renderGlobals());
    run(`${tag} renderAudio`, () => context.renderAudio());
    run(`${tag} renderLegend`, () => context.renderLegend());
    run(`${tag} renderCuts`, () => context.renderCuts());
    run(`${tag} renderInserts`, () => {
      vm.runInContext(`latest.inserts = [
        { id: 'a', kind: 'image', path: '/x/k.png', time: 2, duration: 3,
          status: 'kept', start: 7, end: 9, note: '' },
        { id: 'b', kind: 'video', path: '/x/v.mov', time: 5, duration: 2,
          status: 'no-longer-matches', start: null, end: null, note: '' }];`, context);
      context.renderInserts();
    });
    run(`${tag} insertCall`, () => context.insertCall('/api/inserts', { method: 'POST' }));
    run(`${tag} canonical preview shot mapping`, () => {
      const preview = {
        speakers: [{ name: 'Alice', index: 0 }, { name: 'Bob', index: 1 }],
        shots: [
          { key: 'A1', label: 'Alice alt', index: 0, covers: ['Alice'], context: false },
          { key: 'B1', label: 'Bob alt', index: 1, covers: ['Bob'], context: false },
          { key: 'AB', label: 'Two shot', index: 2, covers: ['Alice', 'Bob'], context: false },
          { key: 'ROOM', label: 'Room', index: 3, covers: ['Alice', 'Bob'], context: true },
          { key: 'A2', label: 'Alice alt', index: 4, covers: ['Alice'], context: false },
        ],
        groups: [],
      };
      context.__canonicalPreview = preview;
      vm.runInContext('latest.preview = __canonicalPreview;', context);
      context.getComputedStyle = () => ({ getPropertyValue: (name) => name });
      if (context.shotColor(2, preview) !== '--grp0') {
        throw new Error('multi-person shot index did not use its shot color');
      }
      if (context.shotColor(3, preview) !== '--wide') {
        throw new Error('context shot index did not use the context color');
      }
      if (context.labelIndex('Alice alt', 'A2') !== 4
          || context.labelIndex('Two shot', 'AB') !== 2) {
        throw new Error('shot labels did not resolve to canonical shot indices');
      }
      vm.runInContext(`
        latest.segments = [{ angle: 'A2', label: 'Alice alt', start: 0, end: 1, duration: 1 }];
        latest.reactions = [];
        latest.program = { start: 0, duration: 1 };
        latest.counts = {};
        latest.edits = [];
      `, context);
      const originalQuery = context.document.querySelector;
      const body = makeElement('tbody');
      context.document.querySelector = (selector) => selector === '#cut-table tbody'
        ? body : originalQuery.call(context.document, selector);
      let usedTrackKey = '';
      const originalLabelIndex = context.labelIndex;
      context.labelIndex = (label, key) => {
        usedTrackKey = key;
        return originalLabelIndex(label, key);
      };
      context.renderCuts();
      context.labelIndex = originalLabelIndex;
      context.document.querySelector = originalQuery;
      if (usedTrackKey !== 'A2') {
        throw new Error('cut rows did not use their angle key to find a shot');
      }
    });
    run(`${tag} renderRuler`, () => context.renderRuler());
    run(`${tag} drawBar`, () => context.drawBar());
    run(`${tag} silence timeline lane`, () => {
      vm.runInContext(`
        state.audio.silence_pass = true;
        latest.preview.silence = [{
          start: latest.preview.view_start,
          end: latest.preview.view_end,
          fade: 0.4,
        }];
        drawBar();
        renderLegend();
        state.audio.silence_pass = false;
      `, context);
    });
    run(`${tag} payload`, () => {
      const body = context.payload();
      if (!body.tracks || !body.globals || !body.audio) {
        throw new Error('payload puuttuu kenttiä');
      }
    });
    /* Käsittelijät: klikkaukset, valinnat ja kenttien muutokset. Nämä ovat
       koodia jota pelkkä piirto ei aja lainkaan. */
    run(`${tag} käsittelijät`, () => {
      let first = null;
      fireAll((where, err) => { if (!first) first = new Error(`${where}: ${err.message}`); });
      if (first) throw first;
    });

    run(`${tag} track coverage`, () => context.renderTracks());
    run(`${tag} video controls`, () => {
      /* Pystyviennin osiossa on oma mittauspainike: se oli vain
         reaktiokuvien alla, piilossa juuri siltä joka käytti pystyvientiä. */
      const host = context.document.createElement('div');
      context.verticalBody(host, { measured: 0, progress: {} }, false);
      if (!host.children.some((c) => c.tagName === 'BUTTON')) {
        throw new Error('pystyviennin osiosta puuttuu mittauspainike');
      }
      /* Pystyviennin asettelu: kolme valintaa, ja valinta menee asetuksiin
         palvelimelle. */
      const layoutHost = context.document.createElement('div');
      context.layoutBody(layoutHost);
      const layoutRadios = [];
      const findRadios = (el) => { (el.children || []).forEach((c) => {
        if (c.tagName === 'INPUT' && c.type === 'radio') layoutRadios.push(c);
        findRadios(c);
      }); };
      findRadios(layoutHost);
      if (layoutRadios.length !== 5 || layoutRadios[0].value !== 'wide_pair') {
        throw new Error(`asetteluvalintoja ${layoutRadios.length}, ei 5 parin kanssa ensin`);
      }
      vm.runInContext("state.globals.vertical_layout = 'single';", context);
      /* Mikroliikkeen tyyli: rauhallinen tai shorts, ja valinta menee
         asetuksiin palvelimelle. */
      const style = context.document.createElement('div');
      context.movementBody(style);
      const radios = [];
      const walk = (el) => { (el.children || []).forEach((c) => {
        if (c.tagName === 'INPUT' && c.type === 'radio') radios.push(c);
        walk(c);
      }); };
      walk(style);
      if (radios.length !== 2) throw new Error(`tyylivalintoja ${radios.length}, ei 2`);
      /* Tila: shorts-valinta asettaa asetuksen. */
      vm.runInContext("state.globals.movement_style = 'calm';", context);
      /* Käynnissä olevan käsittelyn painikkeessa on pysäytys. */
      const running = context.mixButton({ progress: { running: true, fraction: 0.4 } });
      if (!running.children.some((c) => c.tagName === 'BUTTON'
          && c.textContent === context.T('app.stop'))) {
        throw new Error('käsittelyä ei voi pysäyttää');
      }
      /* Istujat: kasvot nimetään kuvassa yksi kerrallaan, «ei ihminen»
         on '-', ja koko rivi menee asetuksiin palvelimelle. */
      const wide = fresh.tracks.find((t) => t.key === 'WIDE');
      if (wide) {
        const faces = [{ name: 'Host' }, { name: '' }, { name: 'Guest' }];
        context.nameFace(wide, faces, 0, 'Guest');
        if ((wide.config.seats || []).join() !== 'Guest,-,Guest') {
          throw new Error(`kasvon nimeäminen ei asettunut: ${wide.config.seats}`);
        }
        context.nameFace(wide, faces, 2, '');
        if (wide.config.seats.join() !== 'Host,-,-') {
          throw new Error(`«ei ihminen» ei asettunut: ${wide.config.seats}`);
        }
        const card = context.seatLine(wide, [{ part: 'W', media: 'W 01.mp4', at: 3,
          faces: [{ x: 0.1, y: 0.2, w: 0.1, h: 0.2, name: 'Host' }],
          order: ['Host'], margin: 0.1, manual: false }]);
        const srcs = [];
        const walk = (el) => { if (el.src) srcs.push(el.src); (el.children || []).forEach(walk); };
        walk(card);
        if (!srcs.includes('/api/seats/frame?media=W%2001.mp4&at=3')) {
          throw new Error('istujakuva puuttuu');
        }
        wide.config.seats = [];
      }
    });

    /* Käsittelyn ollessa kesken piirto menee eri haaraan. */
    fresh.mix = Object.assign({}, fresh.mix, {
      progress: {
        done: 1, total: 4, current: 'mic.wav', stage: 'plugin',
        fraction: 0.42, eta: 120, running: true,
      },
    });
    vm.runInContext('state = __state;', context);
    run(`${tag} renderAudio (kesken)`, () => context.renderAudio());

    /* Ilman osuutta palkki on määrittelemättömässä tilassa: eri haara, ja
       juuri se johon vanha palvelin tai kesken jäänyt kierros osuu. */
    fresh.mix = Object.assign({}, fresh.mix, {
      progress: { done: 0, total: 4, current: 'mic.wav', running: true },
    });
    vm.runInContext('state = __state;', context);
    run(`${tag} renderAudio (osuus tuntematon)`, () => context.renderAudio());
  }
}

/* Virhehaarat: puuttuva tiedosto, verhokäyrävirhe, ongelmalista ja tyhjä
   tulos. Nämä piirtyvät eri koodipolkua kuin onnistunut tila. */
{
  const broken = JSON.parse(JSON.stringify(state));
  broken.tracks.forEach((t) => {
    t.missing = true;
    t.envelope_error = 'purku epäonnistui';
    t.parts = (t.parts || []).map((p) => Object.assign({}, p, { missing: true }));
  });
  broken.mix = Object.assign({}, broken.mix, {
    errors: ['jokin meni pieleen'], ready: 0, room: 0, gains: {},
  });
  broken.inherited_from = '/x/edellinen.autoraffkat.json';
  context.__state = broken;
  context.__latest = { ok: false, problems: ['puuttuu jotain'], preview: null };
  vm.runInContext('state = __state; latest = __latest;', context);
  run('virhetila renderTracks', () => context.renderTracks());
  run('virhetila renderAudio', () => context.renderAudio());
  run('virhetila renderHeader', () => context.renderHeader());
  run('virhetila renderCuts', () => context.renderCuts());
  run('virhetila renderLegend', () => context.renderLegend());
  run('virhetila drawBar', () => context.drawBar());
  run('virhetila käsittelijät', () => {
    let first = null;
    fireAll((where, err) => { if (!first) first = new Error(`${where}: ${err.message}`); });
    if (first) throw first;
  });
}

/* Puhe kuvasta: rivi piirtyy vain kun puhujalla on lähikuva mutta ei mikkiä,
   ja sen neljä tilaa ovat eri koodipolkuja: mitataan, odottaa, valmis ja
   virhe (jolloin on uusintapainike). Fixturessa jokaisella puhujalla on
   mikki, joten tila syötetään tässä kuten palvelin sen antaisi. */
for (const lang of ['fi', 'en']) {
  const variants = {
    measuring: { candidates: ['Guest'], missing: ['Guest'], running: true, fraction: 0.42, errors: {} },
    waiting: { candidates: ['Guest'], missing: ['Guest'], running: false, fraction: 0, errors: {} },
    measured: { candidates: ['Guest'], missing: [], running: false, fraction: 1, errors: {} },
    failed: { candidates: ['Guest'], missing: ['Guest'], running: false, fraction: 1,
              errors: { Guest: 'purku epäonnistui' } },
  };
  for (const [name, speech] of Object.entries(variants)) {
    const withSpeech = JSON.parse(JSON.stringify(state));
    withSpeech.speech = speech;
    context.__state = withSpeech;
    vm.runInContext('state = __state;', context);
    context.setLang(lang);
    run(`${lang} puhe kuvasta (${name}) renderGlobals`, () => context.renderGlobals());
    run(`${lang} puhe kuvasta (${name}) käsittelijät`, () => {
      let first = null;
      fireAll((where, err) => { if (!first) first = new Error(`${where}: ${err.message}`); });
      if (first) throw first;
    });
  }
  run(`${lang} puhe kuvasta: noteSpeech`, () => {
    context.noteSpeech(variants.measuring);
    context.noteSpeech(variants.measured);
    context.noteSpeech(null);
  });
  run(`${lang} puhe kuvasta: watchSpeech`, () => context.watchSpeech());
  /* Leikkauslistan yhteenveto kertoo lähteen leikkauksista. */
  const withEdits = JSON.parse(JSON.stringify(latest));
  withEdits.edits = [4646.6];
  context.__latest = withEdits;
  vm.runInContext('latest = __latest;', context);
  run(`${lang} lähteen leikkaukset renderCuts`, () => context.renderCuts());
}

/* Asynkroniset polut: pyyntökierros, vienti ja edistymisen seuranta. Näitä
   piirto ei aja lainkaan, ja juuri ne koskevat palvelinta. */
async function asyncPaths() {
  await context.loadPlugins();
  await step('send', () => context.send());
  await step('exportXml', () => context.exportXml());
  /* Renderöinti: vienti renderöintipyynnöllä ja edistymisen seuranta. */
  await step('renderVideo', () => context.renderVideo());
  await step('watchVideo', () => context.watchVideo());
  await step('watchVideoSoon', () => context.watchVideoSoon());
  await step('openXml', () => context.openXml('/x/test.fcpxml'));
  /* Ilman polkua: selaimen haara, jossa valitsin on palvelimella. */
  await step('openXml (valitsin)', () => context.openXml());
  run('renderMediaSync', () => {
    vm.runInContext(`mediaImport = {
      paths: ['/x/camera.mp4', '/x/mic.wav'],
      sources: [
        { path: '/x/camera.mp4', name: 'Camera', has_video: true, has_audio: true },
        { path: '/x/mic.wav', name: 'Mic', has_video: false, has_audio: true },
      ], references: ['/x/camera.mp4'], reference: '/x/camera.mp4', result: null,
    };`, context);
    context.renderMediaSync();
  });
  /* Kamerat ja mikit eri hakemistoissa: ensimmäinen poiminta on vain
     kameroita, ja paneelin pitää avautua silloinkin, jotta mikrofonit
     voidaan lisätä toisesta hakemistosta. Arviointi on estetty kunnes
     valinta on täysi. */
  await step('openMedia (vajaa valinta)', async () => {
    routes['/api/media/inspect'] = (body) => ({
      sources: body.paths.map((p) => ({
        path: p, name: p,
        has_video: p.includes('camera'), has_audio: true,
      })),
      references: body.paths.filter((p) => p.includes('camera')),
    });
    const listen = () => registry.get('media-sync-sources').children
      .flatMap((row) => row.children).filter((el) => el.tagName === 'BUTTON');
    await context.openMedia(['/x/camera.mp4']);
    for (const id of ['media-sync-estimate', 'media-sync-listen', 'media-sync-import']) {
      if (!registry.get(id).disabled) throw new Error(`yksi kamera yksin ei riitä: ${id}`);
    }
    /* Kaksi äänellistä videota on kelpo valinta: etätallenne ilman mikkejä. */
    await context.openMedia(['/x/camera.mp4', '/x/camera-b.mp4']);
    if (registry.get('media-sync').classList.contains('hidden')) {
      throw new Error('pelkkä kameravalinta ei avannut synkkauspaneelia');
    }
    /* Vale-DOM:in querySelectorAll palauttaa oletuksena tyhjän, joten
       siirtojen talteenotto ja palautus eivät ajauduisi lainkaan (Devin-
       huomio). Tälle listalle tehdään oikea toteutus, jotta säilyvyys
       tulee aidosti testatuksi. */
    const sourcesList = registry.get('media-sync-sources');
    sourcesList.querySelectorAll = (selector) => {
      const found = [];
      const walk = (el) => (el.children || []).forEach((child) => {
        if (selector === 'input[data-media-path]' && child.tagName === 'INPUT'
            && child.dataset && child.dataset.mediaPath) {
          found.push(child);
        }
        walk(child);
      });
      walk(sourcesList);
      return found;
    };
    /* Käsin syötetty siirto: pitää säilyä lisäyksen yli. */
    const offsetInput = sourcesList.querySelectorAll('input[data-media-path]')
      .find((input) => input.dataset.mediaPath === '/x/camera-b.mp4');
    if (!offsetInput) throw new Error('siirtokenttää ei löytynyt raidoilta');
    offsetInput.value = '1.25';
    for (const id of ['media-sync-estimate', 'media-sync-listen', 'media-sync-import']) {
      if (registry.get(id).disabled) throw new Error(`kaksi videota riittää: ${id}`);
    }
    if (!listen().length || listen().some((el) => el.disabled)) {
      throw new Error('raitakuuntelun pitää olla sallittu kahdella videolla');
    }
  });
  await step('addMediaFiles', async () => {
    let inspected = null;
    const inspect = routes['/api/media/inspect'];
    routes['/api/media/inspect'] = (body) => { inspected = body.paths; return inspect(body); };
    routes['/api/pick-media'] = () => ({ paths: ['/y/camera2.mp4', '/x/mic.wav'] });
    await context.addMediaFiles();
    if (!inspected || inspected.length !== 4 || !inspected.includes('/y/camera2.mp4')) {
      throw new Error(`lisäys ei vienyt yhdistettyjä polkuja inspectiin: ${JSON.stringify(inspected)}`);
    }
    const count = vm.runInContext('mediaImport.paths.length', context);
    const reference = vm.runInContext('mediaImport.reference', context);
    if (count !== 4) throw new Error(`mediaImport.paths ei päivittynyt: ${count}`);
    if (reference !== '/x/camera.mp4') throw new Error(`viite vaihtui lisäyksessä: ${reference}`);
    if (registry.get('media-sync-estimate').disabled) {
      throw new Error('arvioinnin pitää olla sallittu täydellä valinnalla');
    }
    if (registry.get('media-sync-listen').disabled) {
      throw new Error('kuuntelun pitää olla sallittu täydellä valinnalla');
    }
    const kept = registry.get('media-sync-sources')
      .querySelectorAll('input[data-media-path]')
      .find((input) => input.dataset.mediaPath === '/x/camera-b.mp4');
    if (!kept || kept.value !== '1.25') {
      throw new Error(`käsin syötetty siirto ei säilynyt lisäyksessä: ${kept && kept.value}`);
    }
  });
  /* Pudotuksen jälkeen ffprobe lukee jokaisen tiedoston, verkkolevyltä
     sekunteja: paneeli ja palkki näkyvät heti, ei vasta vastauksen jälkeen.
     Lukemisen aikana pudotetut lisätään perään, eivätkä korvaa valintaa. */
  await step('openMedia näyttää edistymisen', async () => {
    const original = routes['/api/media/inspect'];
    const waiting = [];
    routes['/api/media/inspect'] = (body) => new Promise((resolve) => {
      waiting.push(() => resolve(original(body)));
    });
    const sheet = registry.get('media-sync');
    const bar = () => registry.get('media-sync-bar').children.length;
    const tick = () => new Promise((resolve) => setImmediate(resolve));
    try {
      registry.get('media-sync-close')._handlers.click[0]();
      context.window.__autoraffkatDropped({ media: ['/x/camera.mp4'] });
      await tick();
      if (sheet.classList.contains('hidden')) throw new Error('paneeli ei auennut heti');
      if (!bar()) throw new Error('edistymispalkki puuttuu lukemisen ajalta');
      if (!registry.get('media-sync-import').disabled) throw new Error('tuonti ei ole estetty');
      context.window.__autoraffkatDropped({ media: ['/x/mic.wav'] });
      while (waiting.length) { waiting.shift()(); await tick(); await tick(); }
      const count = vm.runInContext('mediaImport.paths.length', context);
      if (count !== 2) throw new Error(`lukemisen aikainen pudotus katosi: ${count}`);
      if (bar()) throw new Error('palkki jäi näkyviin');

      /* Sulje kesken lukemisen: myöhästyvä vastaus ei avaa paneelia. */
      registry.get('media-sync-close')._handlers.click[0]();
      const late = context.openMedia(['/x/camera.mp4']);
      await tick();
      registry.get('media-sync-close')._handlers.click[0]();
      while (waiting.length) waiting.shift()();
      await late;
      if (!sheet.classList.contains('hidden')) throw new Error('suljettu paneeli aukesi uudestaan');
    } finally {
      routes['/api/media/inspect'] = original;
    }
  });
  await step('openMedia (täysi valinta takaisin)', async () => {
    await context.openMedia(['/x/camera.mp4', '/x/mic.wav']);
  });
  /* Ilman projektia näkyy vain aloitusnäkymä: tyhjä työtila näytti nollia,
     «kind.»-avaimen ja ikuisen «envelopes 0/0» -palkin. */
  await step('tyhjä aloitusnäkymä', () => {
    const body = context.document.body;
    vm.runInContext("state.xml_path = ''; renderHeader(); watchProgress();", context);
    if (!body.classList.contains('empty')) throw new Error('body.empty puuttuu');
    if (registry.get('status').children.length) throw new Error('edistymisrivi näkyy tyhjänä');
    vm.runInContext("state.xml_path = '/x/a.fcpxml'; renderHeader();", context);
    if (body.classList.contains('empty')) throw new Error('body.empty jäi päälle');
    vm.runInContext('delete state.xml_path;', context);
  });
  /* Sininen nappi on seuraava askel: ennen arviota Arvioi synkka, vasta
     arvion tai käsin annetun siirron jälkeen Jatka. */
  await step('synkan ensisijainen nappi', () => {
    const primary = (id) => registry.get(id).classList.contains('primary');
    const expect = (estimate, when) => {
      if (primary('media-sync-estimate') !== estimate
          || primary('media-sync-import') === estimate) {
        throw new Error(`väärä ensisijainen nappi: ${when}`);
      }
    };
    vm.runInContext('mediaImport.result = null; mediaImport.edited = {}; renderMediaSync();', context);
    expect(true, 'ennen arviota');
    vm.runInContext("mediaImport.edited = { '/x/mic.wav': true }; renderSyncTimeline();", context);
    expect(false, 'käsin annetun siirron jälkeen');
    vm.runInContext(`mediaImport.edited = {}; mediaImport.result = { tracks: [
      { path: '/x/mic.wav', shift_seconds: 0.25, correlation: 0.9 }] }; renderMediaSync();`, context);
    expect(false, 'arvion jälkeen');
    vm.runInContext('mediaImport.result = null; renderMediaSync();', context);
    const mic = registry.get('media-sync-sources').children
      .flatMap((row) => row.children).filter((el) => el.className === 'muted');
    if (mic.some((el) => el.textContent === '/x/mic.wav')) throw new Error('mikin nimi toistuu rivillä');
  });
  /* Nimet ja kuvat annetaan jo tuonnissa, ja ne siirtyvät avattuun
     projektiin. Mikkirivillä on kuuntelu, jos tiedoston nimi ei kerro. */
  await step('nimeäminen tuonnissa', () => {
    const all = (el, found = []) => { found.push(el);
      (el.children || []).forEach((c) => c && typeof c === 'object' && all(c, found));
      return found; };
    vm.runInContext(`mediaImport = { paths: ['/x/camera.mp4', '/x/mic.wav'], sources: [
        { path: '/x/camera.mp4', name: 'Camera', has_video: true, has_audio: true, speaker: '' },
        { path: '/x/mic.wav', name: 'Take 1-Nyman', has_video: false, has_audio: true,
          speaker: 'Nyman' },
      ], references: ['/x/camera.mp4'], reference: '/x/camera.mp4', result: null };
      renderMediaSync();`, context);
    const list = registry.get('media-sync-sources');
    const nodes = all(list);
    const name = nodes.find((el) => el.dataset && el.dataset.speakerPath === '/x/mic.wav');
    if (!name || name.value !== 'Nyman') throw new Error('puhujakenttää ei ole esitäytetty');
    if (!nodes.some((el) => el.tagName === 'BUTTON' && el.className.includes('play'))) {
      throw new Error('mikin kuuntelunappi puuttuu');
    }
    if (!nodes.some((el) => el.tagName === 'IMG'
        && String(el.src).startsWith('/api/media/thumb?path='))) {
      throw new Error('kameran kuva puuttuu');
    }
    name.value = 'Antti';
    name._handlers.input[0]();
    name._handlers.change[0]();
    const tick = all(list).find((el) => el.dataset && el.dataset.cover === 'Antti');
    if (!tick) throw new Error('kameralle ei tullut ruutua uudelle nimelle');
    tick.checked = true;
    tick._handlers.change[0]();
    const out = vm.runInContext(`(() => {
      const tracks = [
        { path: '/x/camera.mp4', parts: [], kind: 'video', config: { role: 'unused' } },
        { path: '', parts: [{ path: '/x/mic.wav' }], kind: 'audio', config: { role: 'unused' } },
      ];
      applyAssignments(tracks, mediaImport.assign);
      return JSON.stringify(tracks.map((t) => t.config));
    })()`, context);
    const [camera, mic] = JSON.parse(out);
    if (mic.speaker !== 'Antti' || mic.role !== 'mic') throw new Error(`mikki: ${out}`);
    if (camera.role !== 'shot' || camera.covers[0] !== 'Antti') throw new Error(`kamera: ${out}`);
    vm.runInContext(`mediaImport.result = { tracks: [
      { path: '/x/mic.wav', shift_seconds: null, error: 'liian lyhyt' }] };
      renderMediaSync();`, context);
    if (!all(list).some((el) => String(el.textContent).includes('liian lyhyt'))) {
      throw new Error('epäonnistuneen arvion syy puuttuu riviltä');
    }
    vm.runInContext(`mediaImport.result = null; renderMediaSync();`, context);
  });
  /* Etätallenne: kolme videota ilman mikkiä. Nimet kysytään videoilta,
     tuonti on heti seuraava askel, ja kukin video on oman puhujansa kuva. */
  await step('kolme etävideota ilman mikkiä', () => {
    const saved = vm.runInContext('mediaImport', context);
    const all = (el, found = []) => { found.push(el);
      (el.children || []).forEach((c) => c && typeof c === 'object' && all(c, found));
      return found; };
    vm.runInContext(`mediaImport = { paths: ['/x/a.mp4', '/x/b.mp4', '/x/c.mp4'],
      sources: ['Olli', 'Maija', ''].map((speaker, i) => ({
        path: '/x/' + 'abc'[i] + '.mp4', name: 'v' + i, has_video: true, has_audio: true,
        duration: 60, speaker })),
      references: ['/x/a.mp4', '/x/b.mp4', '/x/c.mp4'], reference: '/x/a.mp4', result: null };
      renderMediaSync();`, context);
    const button = registry.get('media-sync-import');
    if (button.disabled) throw new Error('tuonti on estetty ilman mikkiä');
    if (!button.classList.contains('primary')) throw new Error('Jatka ei ole ensisijainen');
    const fields = all(registry.get('media-sync-sources'))
      .filter((el) => el.dataset && el.dataset.speakerPath);
    if (fields.map((f) => f.value).join() !== 'Olli,Maija,') {
      throw new Error(`nimikentät: ${fields.map((f) => f.value).join()}`);
    }
    fields[2].value = 'Pekka';
    fields[2]._handlers.input[0]();
    const out = JSON.parse(vm.runInContext(`(() => {
      const tracks = mediaImport.paths.map((path) => ({ path, parts: [], kind: 'video',
        config: { role: 'wide', covers: [], context: true } }));
      applyAssignments(tracks, mediaImport.assign);
      return JSON.stringify(tracks.map((t) => t.config));
    })()`, context));
    if (out.map((c) => c.covers.join()).join() !== 'Olli,Maija,Pekka'
        || out.some((c) => c.role !== 'shot' || c.context)) {
      throw new Error(`kamerat: ${JSON.stringify(out)}`);
    }
    context.savedImport = saved;
    vm.runInContext('mediaImport = savedImport; renderMediaSync();', context);
  });
  await step('estimateMediaSync', async () => {
    const originalTimeout = context.setTimeout;
    context.setTimeout = (fn) => { fn(); return 0; };
    try { await context.estimateMediaSync(); }
    finally { context.setTimeout = originalTimeout; }
  });
  /* Kuunteluesikatselu: yhteinen hetki ja yksi raita, samalla reitillä
     kuin Kuuntele-napit. playSyncPreview nielaisee virheensä tilapalkkiin,
     joten onnistuminen pitää väittää erikseen: soittimeen pitää tulla
     palvelimen osoite eikä tilassa saa olla virhettä. */
  await step('playSyncPreview (yhteinen)', async () => {
    await context.playSyncPreview('all');
    if (registry.get('media-sync-preview').src !== '/api/media/preview/abc123.mp4') {
      throw new Error(`esikatselun osoite puuttuu soittimesta: ${registry.get('media-sync-progress').textContent}`);
    }
  });
  await step('playSyncPreview (raita)', async () => {
    await context.playSyncPreview('speaker', '/x/mic.wav');
    if (registry.get('media-sync-preview').src !== '/api/media/preview/abc123.mp4') {
      throw new Error(`raitakuuntelun osoite puuttuu: ${registry.get('media-sync-progress').textContent}`);
    }
  });
  await step('importSyncedMedia', () => context.importSyncedMedia());
  /* Olli: «file import still bugs out. i have wav and mp4 files in diferet
     directories so i gotta import them twice, and it looks like the second
     import wipes the first one?» Kamerat ja mikit ovat eri hakemistoissa,
     joten Tuo media -nappia painetaan kahdesti; toisen poiminnan pitää
     YHDISTÄÄ auki olevaan synkkausvalintaan kuten Lisää tiedostoja -nappi,
     ei aloittaa alusta. Painike testataan sen oikean klikkikäsittelijän
     kautta, jotta myös kytkentä testaantuu eikä vain funktio. */
  const fireClick = async (id) => {
    const el = registry.get(id);
    for (const fn of (el._handlers.click || [])) {
      await fn.call(el, { target: el, preventDefault() {}, stopPropagation() {} });
    }
  };
  await step('toinen Tuo media -poiminta yhdistää ensimmäiseen', async () => {
    routes['/api/pick-media'] = () => ({ paths: ['/hakemisto-a/kamera.mp4'] });
    await fireClick('open-media');
    let paths = vm.runInContext('mediaImport.paths', context);
    if (!paths || paths.length !== 1) {
      throw new Error(`ensimmäinen poiminta ei avannut valintaa: ${JSON.stringify(paths)}`);
    }
    let inspected = null;
    const inspect = routes['/api/media/inspect'];
    routes['/api/media/inspect'] = (body) => { inspected = body.paths; return inspect(body); };
    /* Toinen hakemisto: pelkkä mikrofoni. Aiemmat kamerat pitää säilyä. */
    routes['/api/pick-media'] = () => ({ paths: ['/hakemisto-b/mikki.wav'] });
    await fireClick('open-media');
    paths = vm.runInContext('mediaImport.paths', context);
    if (!paths || paths.length !== 2
        || !paths.includes('/hakemisto-a/kamera.mp4')
        || !paths.includes('/hakemisto-b/mikki.wav')) {
      throw new Error(`toinen poiminta pyyhki ensimmäisen: ${JSON.stringify(paths)}`);
    }
    if (!inspected || inspected.length !== 2) {
      throw new Error(`inspect ei saanut yhdistettyjä polkuja: ${JSON.stringify(inspected)}`);
    }
    /* Sama tiedosto uudestaan: ei kaksoiskappaletta eikä pyyhintää. */
    routes['/api/pick-media'] = () => ({ paths: ['/hakemisto-b/mikki.wav'] });
    await fireClick('open-media');
    paths = vm.runInContext('mediaImport.paths', context);
    if (!paths || paths.length !== 2) {
      throw new Error(`saman tiedoston uusintapoiminta muutti valintaa: ${JSON.stringify(paths)}`);
    }
  });
  await step('Sulje hylkää tuontivalinnan', async () => {
    await fireClick('media-sync-close');
    const session = vm.runInContext('mediaImport', context);
    if (session !== null) {
      throw new Error('Sulje-painike jätti tuontivalinnan jäljelle');
    }
    if (!registry.get('media-sync').classList.contains('hidden')) {
      throw new Error('paneeli jäi näkyviin sulkemisen jälkeen');
    }
    /* Sulkemisen jälkeen Tuo media aloittaa puhtaalta pöydältä. */
    routes['/api/pick-media'] = () => ({ paths: ['/c/uusi.mp4'] });
    await fireClick('open-media');
    const paths = vm.runInContext('mediaImport.paths', context);
    if (!paths || paths.length !== 1 || paths[0] !== '/c/uusi.mp4') {
      throw new Error(`sulkemisen jälkeinen poiminta ei aloittanut alusta: ${JSON.stringify(paths)}`);
    }
  });
  run('program range fields and marks', () => {
    vm.runInContext(`latest = { program: { start: 100, end: 120, duration: 20,
      range_start: 100, range_end: 120, range_marked: false }, preview: {} };
      programRange = [null, null];`, context);
    registry.get('range-in').value = '2.00';
    registry.get('range-out').value = '17.00';
    context.readProgramRangeFields();
    context.setProgramMark('in', 104);
    context.renderProgramRange();
  });
  await step('runMix', () => context.runMix());
  await step('resetSection(globals)', () => context.resetSection('globals'));
  await step('resetSection(audio)', () => context.resetSection('audio'));
  /* Peruutus palauttaa myös paketin: snapshot ja palautus ohjasivat
     aiemmin vain raidat, yleiset ja äänen, joten korttien ja pohjien
     muokkaukset jäivät historian ulkopuolelle. */
  run('historia palauttaa paketin', () => {
    vm.runInContext(`(() => {
      const original = JSON.stringify(state.package);
      state.package.intro.mode = 'file';
      state.package.intro.path = '/x/alku.mov';
      moveHistory('undo');
      if (JSON.stringify(state.package) !== original) {
        throw new Error('paketin muutos ei palautunut peruutuksessa');
      }
    })()`, context);
  });
  /* Muutos kerrotaan: montako kuvaa muuttui, mitä kumottiin, ja insertin poisto
     kuuluu samaan historiaan. */
  await step('muutos kerrotaan', async () => {
    const toastText = () => (registry.get('toasts').children[0] || { children: [{}] }).children[0].textContent;
    const seg = (start, end, angle) => ({ start, end, duration: end - start, angle, label: angle,
                                          manual: false, gallery: [] });
    const base = JSON.parse(JSON.stringify(latest));
    let server = { ...base, ok: true, segments: [seg(0, 4, 'WIDE'), seg(4, 9, 'WIDE')], inserts: [] };
    routes['/api/settings'] = () => server;
    context.setLang('en');
    await context.send();
    context.hideToast();
    vm.runInContext('state.globals.min_shot += 1; schedule(0);', context);
    server = { ...server, segments: [seg(0, 4, 'WIDE'), seg(4, 9, 'CLOSE_A')] };
    await context.send();
    if (toastText() !== '1 shot changed') throw new Error(`muutos: ${toastText()}`);
    if (!vm.runInContext("cutRows[1].classList.contains('shot-flash') && !cutRows[0].classList.contains('shot-flash')", context)) {
      throw new Error('väärä rivi välähti');
    }
    const settled = context.currentHistory().head;
    context.moveHistory('undo');
    if (toastText() !== 'Undone: Shortest shot') throw new Error(`kumous: ${toastText()}`);
    context.moveHistory('redo');
    if (toastText() !== 'Redone: Shortest shot') throw new Error(`uudestaan: ${toastText()}`);
    if (context.currentHistory().head !== settled) throw new Error('redo ei palannut');
    /* Uusi muokkaus piilottaa vanhan viestin: sen Kumoa osuisi väärään muutokseen. */
    vm.runInContext('state.globals.min_shot += 1; schedule(0);', context);
    if (registry.get('toasts').children.length) throw new Error('vanha viesti jäi');

    vm.runInContext('state.angles = []; schedule(0); setAngle(latest.program.start + 4, latest.program.start + 9, "WIDE");', context);
    context.moveHistory('undo');
    if (toastText() !== 'Undone: camera for 0:04.00–0:09.00') throw new Error(`kamera: ${toastText()}`);

    /* Insertti: lisäys ja poisto ovat historiassa, ja kumous pyytää palvelinta. */
    const row = { id: 'i1', kind: 'image', path: '/x/kuva.png', time: 2, duration: 3, status: 'kept', start: 1, end: 2 };
    let inserts = [row]; let restored = null;
    routes['/api/inserts'] = () => ({ ok: true, inserts });
    routes['/api/inserts/restore'] = (body) => { restored = body.ids; return { ok: true, inserts: [row] }; };
    await context.insertCall('/api/inserts', { method: 'POST' });
    const line = context.document.createElement('div');
    inserts = [];
    await context.removeInsert(row, line, 1);
    if (toastText() !== 'Insert kuva.png removed') throw new Error(`poisto: ${toastText()}`);
    if (!line.classList.contains('leaving')) throw new Error('rivi ei sanonut mitään');
    server = { ...server, inserts: [row] };
    context.moveHistory('undo');
    await vm.runInContext('settingsWrites', context);
    if (JSON.stringify(restored) !== '["i1"]') throw new Error(`palautus: ${JSON.stringify(restored)}`);
    if (JSON.stringify(vm.runInContext('state.insert_ids', context)) !== '["i1"]') throw new Error('tunnisteet');

    /* Kielto: rivi palaa ja virhe näkyy, historia ei kasva. */
    const size = context.currentHistory().nodes.length;
    const fetchBefore = context.fetch;
    context.fetch = async () => ({ ok: false, json: async () => ({ detail: 'ei onnistu' }) });
    await context.removeInsert(row, context.document.createElement('div'), 1);
    context.fetch = fetchBefore;
    if (registry.get('banner').textContent !== 'ei onnistu') throw new Error('kielto ei näkynyt');
    if (context.currentHistory().nodes.length !== size) throw new Error('kielto jäi historiaan');
    if (vm.runInContext('leavingInserts.length', context)) throw new Error('kielletty rivi jäi lähteväksi');
    context.finishLeaving();
    context.endToast();
    routes['/api/settings'] = () => latest;
    context.setLang('fi');
  });
  /* Liitännäisen säätimet piirtyvät vasta kun palvelin on kertonut mitä
     liitännäisessä on, eli asynkronisen kierroksen jälkeen. Ilman tätä
     renderPluginParams ei ajaisi kuin lataushaaransa. */
  const withPlugin = JSON.parse(JSON.stringify(context.__state));
  withPlugin.audio.enabled = true;
  withPlugin.audio.plugin_path = '/x/Example.vst3';
  withPlugin.audio.plugin_params = { mix: 25 };
  withPlugin.mix = { progress: {} };
  context.__state = withPlugin;
  vm.runInContext('state = __state;', context);
  /* Earshotin nappi: puuttuva asennetaan, vanha päivitetään, ja valinta palaa sen jälkeen. */
  await step('Earshotin asennusnappi', async () => {
    let said = { state: 'missing', version: '', wanted: '9.9', command: 'uv tool install x', running: false, error: '' };
    let asked = 0;
    let stopped = 0;
    routes['/api/earshot'] = () => said;
    routes['/api/earshot/cancel'] = () => { stopped += 1; said = { ...said, running: false }; return { ok: true }; };
    routes['/api/earshot/install'] = () => { asked += 1; said = { ...said, running: true }; return { ok: true }; };
    const draw = () => { const host = context.document.createElement('div'); context.earshotLine(host); return host; };
    const buttons = (host) => host.children.flatMap((c) => c.children || []).filter((c) => c.tagName === 'BUTTON');
    const button = (host) => buttons(host)[0];
    context.setLang('en');
    const chosen = vm.runInContext('state.audio.plugin_path', context);
    vm.runInContext("state.audio.enabled = true; state.audio.plugin_path = '';", context);
    await context.loadEarshot();
    if (button(draw()).textContent !== 'Install Earshot') throw new Error('asennusnappi puuttuu');
    said = { ...said, state: 'old', version: '1.0' };
    await context.loadEarshot();
    if (button(draw()).textContent !== 'Update Earshot') throw new Error('päivitysnappi puuttuu');
    vm.runInContext('earshotWanted = true;', context);
    await context.installEarshot();
    if (asked !== 1) throw new Error('asennusta ei pyydetty');
    if (!button(draw()).disabled) throw new Error('nappi ei kerro että asennus on kesken');
    if ((buttons(draw())[1] || {}).textContent !== 'Cancel') throw new Error('asennusta ei voi perua');
    await context.cancelEarshot();
    if (stopped !== 1 || buttons(draw()).length !== 1) throw new Error('peruutus ei mennyt perille');
    vm.runInContext("earshotState = { ...earshotState, state: 'outdated', version: '1.0', needed: '0.9' };", context);
    const line = draw().children[0].children;
    if (!line[0].textContent.includes('9.9') || line[1].textContent !== 'Update Earshot') throw new Error('valinnaista päivitystä ei tarjota');
    said = { ...said, state: 'ready', version: '9.9', running: false };
    await context.loadEarshot();
    if (draw().children.length) throw new Error('valmis Earshot ei tarvitse nappia');
    if (vm.runInContext('state.audio.plugin_path', context) !== 'earshot:route') throw new Error('valinta ei palannut');
    context.__chosen = chosen;
    vm.runInContext('state.audio.plugin_path = __chosen;', context);
    context.setLang('fi');
  });
  await step('loadPluginParams', () => context.loadPluginParams('/x/Example.vst3'));
  step('renderAudio (liitännäisen säätimet)', () => context.renderAudio());
  step('liitännäisen säätimien käsittelijät', () => {
    let first = null;
    fireAll((where, err) => { if (!first) first = new Error(`${where}: ${err.message}`); });
    if (first) throw first;
  });
  /* Valmis käsittely on oma tilansa, ja sen takana on vahvistus. Ilman tätä
     haaraa painikkeen kolmesta tilasta ajettaisiin vain yksi — ja juuri se
     jota käyttäjä ei näe työn jälkeen. */
  const processed = JSON.parse(JSON.stringify(context.__state));
  processed.audio.enabled = true;
  processed.mix = { progress: {}, ready: 4, fresh: 4, expected: 4, gains: {},
                    errors: [], program_trim: -1.8 };
  context.__state = processed;
  vm.runInContext('state = __state;', context);
  step('renderAudio (kaikki ajan tasalla)', () => context.renderAudio());
  step('valmis-painikkeen käsittelijät', () => {
    let first = null;
    fireAll((where, err) => { if (!first) first = new Error(`${where}: ${err.message}`); });
    if (first) throw first;
  });
  step('vahvistus ja peruutus', () => {
    context.mixConfirm = true;
    context.swapMixButton();
    let first = null;
    fireAll((where, err) => { if (!first) first = new Error(`${where}: ${err.message}`); });
    if (first) throw first;
  });
  /* Osa vanhentunut: painike kutsuu taas painamaan ja teksti kertoo miksi. */
  context.__state.mix.fresh = 2;
  vm.runInContext('state = __state;', context);
  step('renderAudio (osa vanhentunut)', () => context.renderAudio());
  step('runMix(force)', () => context.runMix(true));
  step('banner', () => { context.banner('viesti'); context.banner('virhe', true);
                         context.banner(''); });
  step('redrawAll', () => context.redrawAll());
  /* Pikanäppäimet ikkunan käsittelijän kautta: ? avaa ohjeen, Tab kiertää
     sen sisällä, ? sulkee, ja Esc sulkee uudestaan avatun. Toiminnot itse
     mittaa test_shortcuts.py; tämä varmistaa että polku ajetaan. */
  step('pikanäppäimet', () => {
    const press = (init) => (windowHandlers.keydown || []).forEach((fn) => fn(Object.assign({
      target: context.document.getElementById('bar'), preventDefault() {},
      metaKey: false, ctrlKey: false, altKey: false, shiftKey: false,
    }, init)));
    if (!(windowHandlers.keydown || []).length) throw new Error('ikkunalla ei ole näppäinkäsittelijää');
    press({ key: '?' });
    if (!context.shortcutsOpen()) throw new Error('? ei avannut ohjetta');
    press({ key: 'Tab' });
    press({ key: 'Tab', shiftKey: true });
    press({ key: '?' });
    if (context.shortcutsOpen()) throw new Error('? ei sulkenut ohjetta');
    press({ key: '?' });
    press({ key: 'Escape' });
    if (context.shortcutsOpen()) throw new Error('Esc ei sulkenut ohjetta');
  });
  /* Natiivivalikon sillat oikeilla napeilla ja tilalla (Devin-arvio 2026-11-18). */
  step('natiivivalikko', () => {
    const sent = [];
    context.window.pywebview = { api: { set_native_menu: (spec) => { sent.push(spec); return true; } } };
    const env = context.nativeEnv();
    const spec = context.nativeMenuSpec(env);
    const flat = (items) => items.flatMap((i) => (i.items ? flat(i.items) : [i]));
    const items = spec.flatMap((m) => flat(m.items));
    if (context.nativeMenuSpec({ ...env, lang: 'en', T: () => 'select all' })[0].label !== 'Select All') {
      throw new Error('englanninkielinen valikko ei ole Title Casessa');
    }
    if (!items.some((i) => i.id === 'export-dest' && i.checked)) {
      throw new Error('vientikohde ei näy valittuna');
    }
    for (const id of ['open', 'export', 'mix', 'render', 'trailer']) {
      const item = items.find((i) => i.id === id);
      if (!item) throw new Error(`valikosta puuttuu ${id}`);
      if (item.enabled !== context.nativeUsable(id)) throw new Error(`${id}: tila ei vastaa nappia`);
    }
    context.pressNative('open');
    if (!context.runNativeChoice({ id: 'export-dest', arg: 'resolve' }, context.nativeEnv())) {
      throw new Error('vientikohteen valinta ei mennyt läpi');
    }
    context.nativeRun('trailer');
    const last = sent[sent.length - 1];
    /* Ikkunan AppKit-kohdat (window.*) eivät koskaan tarvitse sivun käsittelijää:
       Pienennä/Sulje toimivat trailer-sivullakin. Muut kohdat eivät saa jäädä päälle. */
    if (!last || !last.flatMap((m) => flat(m.items)).every((i) => i.kind !== 'item' || i.id.startsWith('window.') || !i.enabled)) {
      throw new Error('trailer-siirtymä jätti valikon päälle');
    }
    context.nativeButton('mix');
  });
  step('watchMix', () => context.watchMix());
  /* watchProgress haarautuu sen mukaan onko laskenta valmis. */
  for (const ready of [true, false]) {
    context.__state.progress = { done: 1, total: 4, current: 'x', ready };
    vm.runInContext('state = __state;', context);
    step(`watchProgress(ready=${ready})`, () => context.watchProgress());
  }
  /* Tekstityksen saatavuus tulee tilavastauksista: muutos piirtää paketin
     uudelleen, sama arvo ja kentätön vastaus eivät. */
  step('noteGeneratedAvailability', () => {
    for (const value of [false, true, true]) {
      context.noteGeneratedAvailability({ generated_available: value });
    }
    context.noteGeneratedAvailability({});
  });
}

async function step(label, fn) {
  try {
    await fn();
  } catch (err) {
    failures += 1;
    console.error(`  ${label}: ${err.name}: ${err.message}`);
  }
}

(async () => {
await asyncPaths();

run('komentopaletti', () => {
  vm.runInContext(`openPalette(); renderPalette(); paletteActivate(0); togglePalette();
    togglePalette(); closePalette(); paletteMatches('x'); paletteDigit({ code: 'Digit3' });`,
                  context);
});

run('kulman näppäimet', () => {
  vm.runInContext(`(() => { const saved = { latest, angles: state.angles };
    latest = { ok: true, program: { start: 0, duration: 9 }, counts: {}, segments: [
      { start: 0, end: 5, angle: 'a', label: 'A', duration: 5 },
      { start: 5, end: 9, angle: 'b', label: 'B', duration: 4 }] };
    state.angles = []; selectShot(0);
    if (!stepShot(1) || selected.start !== 5) throw new Error('seuraava kuva');
    setAngle(5, 9, 'a'); setAngle(5, 9, null);
    if (state.angles.length) throw new Error('valinta jäi');
    selected = null; latest = saved.latest; state.angles = saved.angles; })()`, context);
});

run('esikatselusoitin', () => {
  vm.runInContext(`(() => { const saved = latest;
    latest = { ok: true, program: { start: 0, duration: 9, end: 9 }, counts: {}, segments: [] };
    playerData = { track: 'w', name: 'W', segments: [
      { media: 'a', start: 0, end: 5, file: 10 }, { media: 'b', start: 5, end: 9, file: 0 }] };
    seekPlayer(4); if (!currentSeg || currentSeg.media !== 'a') throw new Error('pala a');
    stepFrames(1); stepSeconds(1);
    if (!currentSeg || currentSeg.media !== 'b') throw new Error('pala b');
    followVideo(); tick(); togglePlay(); togglePlay(); shuttle(1); shuttle(1); shuttle(0);
    shuttle(-1); stopReverse(); showGap(false);
    if (!(frameSeconds() > 0)) throw new Error('ruutu');
    markAtPlayhead('in');
    playerData = null; playhead = null; currentSeg = null; latest = saved; })()`, context);
});

run('leikkauslista muistaa tilansa', () => {
  vm.runInContext(`(() => { const store = {};
    globalThis.localStorage = { getItem: (k) => store[k] ?? null,
                                setItem: (k, v) => { store[k] = String(v); } };
    const cuts = document.getElementById('cuts');
    restoreCutList();
    if (cuts.open) throw new Error('oletuksena kiinni');
    cuts.open = true; cuts._handlers.toggle.forEach((fn) => fn());
    if (store['autoraffkat.cuts.open'] !== '1') throw new Error('ei tallentunut');
    cuts._handlers.toggle = []; restoreCutList();
    if (!cuts.open) throw new Error('ei palautunut');
    delete globalThis.localStorage; })()`, context);
});

const never = [...calls.entries()].filter(([n, c]) => c === 0 && !NEVER_CALLED_OK.has(n))
  .map(([n]) => n);
if (never.length) {
  console.error('savutesti ei aja näitä funktioita: ' + never.join(', '));
  console.error('lisää ne testiin tai NEVER_CALLED_OK-listaan perusteluineen');
  process.exit(1);
}

/* Vartio itse vartijalle: jos käsittelijöitä ei laukea, testi ei testaa
   niistä mitään ja menisi läpi tyhjänä. */
const MIN_HANDLERS = 200;
if (fired < MIN_HANDLERS) {
  console.error(`vain ${fired} käsittelijää laukesi, odotettiin ${MIN_HANDLERS}+`);
  process.exit(1);
}

/* Esiasetuksen säätimet näkyvät vasta mukautetussa.

   Esiasetus on valinta, ja sen alla olevat neljä lukua ovat sen määritelmä.
   Jos ne palaavat näkyviin muissa esiasetuksissa, valinta muuttuu taas
   sivutuotteena — mikä on juuri se ero jonka tämä rivitys poisti. */
/* Panoroinnin rivi piirtyy molemmissa tiloissa, eikä siinä ole säätimiä.

   Kytkin on päällä tai pois: määrä on mittauksesta johdettu vakio. Jos
   riville ilmestyy liukusäädin, se on vastuun siirtoa käyttäjälle. */
run('panorointi ilman säätimiä', () => {
  vm.runInContext('state.globals.panning = true; renderTracks(); renderGlobals();',
                  context);
  const knobs = vm.runInContext(
    "TRACK_KNOBS().map((k) => k.key).join(',')", context);
  if (knobs.includes('pan')) {
    throw new Error('panorointi ilmestyi kortin säätimeksi');
  }
  vm.runInContext('state.globals.panning = false; renderTracks(); renderGlobals();',
                  context);
});

/* Ensinäkymä kysyy vain kuka on kuka: tiedoston tekniset tiedot ja mikin
   säätimet ovat kortin Tiedot-osion takana, suljettuna. */
run('kortin tiedot suljettuina', () => {
  const bad = vm.runInContext(`(() => {
    const out = [];
    for (const media of state.tracks) {
      const card = trackCard(media);
      const walk = (el, inside, seen) => {
        const within = inside || el.className === 'card-details';
        const cls = el.className || '';
        if ((cls === 'tags' || cls === 'knobs') && !within) seen.push(cls);
        (el.children || []).forEach((c) => c && typeof c === 'object' && walk(c, within, seen));
        return seen;
      };
      out.push(...walk(card, false, []).map((c) => media.name + ':' + c));
      const details = card.children.find((c) => c.className === 'card-details');
      if (!details) out.push(media.name + ': ei Tiedot-osiota');
      else if (details.open) out.push(media.name + ': Tiedot auki');
    }
    return out.join(', ');
  })()`, context);
  if (bad) throw new Error('kortti näyttää liikaa: ' + bad);
});

/* Mikkikortin otsikko on puhujan nimikenttä; tiedoston nimi ja tiedot ovat
   kuvakkeen takana. Nimettömällä mikillä tiedoston nimi näkyy, muuten
   mikkejä ei erota. */
run('puhujan nimi on kortin otsikko', () => {
  const bad = vm.runInContext(`(() => {
    const out = [];
    const all = (el, found = []) => { found.push(el);
      (el.children || []).forEach((c) => c && typeof c === 'object' && all(c, found));
      return found; };
    const mic = state.tracks.find((t) => t.kind === 'audio');
    const before = { ...mic.config };
    for (const speaker of ['Nyman', '']) {
      Object.assign(mic.config, { role: speaker ? 'mic' : 'unused', speaker });
      renderTracks();
      const card = all($('patch')).find((el) => el.dataset && el.dataset.track === mic.key
        && String(el.className).startsWith('card '));
      const head = all(card.children[0]);
      const input = head.find((el) => el.tagName === 'INPUT');
      if (!input || input.value !== speaker) out.push('nimikenttä ei ole otsikossa');
      if (!head.some((el) => el.textContent === mic.name)) {
        out.push('tiedoston nimi puuttuu kortilta: ' + speaker);
      }
      if (input && input.placeholder !== T('coverage.ownerPlaceholder')) {
        out.push('paikkamerkki näyttää arvolta: ' + input.placeholder);
      }
      const details = card.children.find((c) => c.className === 'card-details');
      const summary = details.children[0];
      if (summary.textContent !== 'ⓘ' || !summary.getAttribute('aria-label')) {
        out.push('tiedot eivät ole nimetty kuvake');
      }
      if (!all(details).some((el) => el.textContent === mic.name)) {
        out.push('tiedoston nimi puuttuu tiedoista');
      }
    }
    Object.assign(mic.config, before);
    renderTracks();
    return out.join(', ');
  })()`, context);
  if (bad) throw new Error(bad);
});

/* Leikkaus ja Ääni: yksi valinta näkyvissä, loput suljetussa kortissa, jonka
   otsikko kertoo jos jokin siellä poikkeaa tehdasasetuksesta. */
run('lisäasetukset suljettuina', () => {
  const bad = vm.runInContext(`(() => {
    const out = [];
    const all = (el, found = []) => { found.push(el);
      (el.children || []).forEach((c) => c && typeof c === 'object' && all(c, found));
      return found; };
    const more = (id) => all($(id)).find((el) => el.className === 'more');
    const title = (id) => more(id).children[0].textContent;
    const savedAudio = { ...state.audio };
    const savedGlobals = { ...state.globals };
    state.audio = { ...state.audio_defaults, enabled: true };
    state.globals = { ...state.global_defaults,
                      project_name: savedGlobals.project_name };
    renderGlobals();
    for (const id of ['cut-rows', 'audio-panel']) {
      if (!more(id)) return 'kortti puuttuu: ' + id;
      if (more(id).open) out.push(id + ' auki');
      if (/[0-9]/.test(title(id))) out.push(id + ' väittää muutoksia: ' + title(id));
    }
    /* Äänekkyysrivi näkyy kortin ulkopuolella. */
    const inside = all(more('audio-panel')).filter((el) => el.tagName === 'B')
      .map((el) => el.textContent);
    if (inside.includes(T('audio.loudnessRow'))) out.push('äänekkyys piilossa');
    if (!inside.includes(T('audio.duckRow'))) out.push('vaimennus näkyvissä');
    /* Esiasetuksen vaihto ei ole piilossa oleva muutos. */
    state.globals.rhythm = 'mellow';
    Object.assign(state.globals, PRESET_VALUES.mellow);
    state.audio.duck = !state.audio.duck;
    state.globals.panning = !state.globals.panning;
    renderGlobals();
    for (const id of ['cut-rows', 'audio-panel']) {
      if (!title(id).includes('1')) out.push(id + ' ei kerro muutosta: ' + title(id));
    }
    state.audio = savedAudio;
    state.globals = savedGlobals;
    renderGlobals();
    return out.join(', ');
  })()`, context);
  if (bad) throw new Error(bad);
});

/* Musiikin tasoruutu kertoo mitä tekee, ja on oletuksena päällä. */
run('musiikin tasoruutu', () => {
  const bad = vm.runInContext(`(() => {
    const all = (el, found = []) => { found.push(el);
      (el.children || []).forEach((c) => c && typeof c === 'object' && all(c, found));
      return found; };
    const saved = JSON.stringify(state.package || null);
    renderPackage();
    state.package.beds.mode = 'intro_outro';
    state.package.beds.keep_music_level = false;
    renderPackage();
    const label = all($('package-panel')).find((el) => el.tagName === 'LABEL'
      && all(el).some((c) => c.textContent === T('package.matchLevel')));
    if (!label) return 'ruutu puuttuu';
    return label.children[0].checked ? '' : 'ei ole oletuksena päällä';
  })()`, context);
  if (bad) throw new Error(bad);
});

/* Esikatselun rivit on nimetty: väri yksin ei kertonut mitä rivi on. */
run('esikatselun rivien nimet', () => {
  vm.runInContext(`(() => { const saved = latest;
    latest = { preview: { columns: 2, wide_value: -1, view_start: 0, view_end: 2,
      speakers: [{ name: 'Nyman', index: 0, active: [0.2, 0] }], chosen: [0, 0] } };
    drawBar(); latest = saved; })()`, context);
  const names = (registry.get('lane-labels').children || []).map((c) => c.textContent);
  if (names.length !== 2 || names[0] !== 'Nyman') {
    throw new Error(`rivien nimet: ${JSON.stringify(names)}`);
  }
  const tag = registry.get('lane-labels').children[0];
  if (tag.className !== 'lane-name' || !tag.style.background.includes('--track-0-label')) {
    throw new Error('puhujan nimi ei ole hänen värisensä lappu');
  }
});

/* Nimilappu kertoo jo kuka on minkä värinen; selite toisti sen. */
run('selite ei toista rivien nimiä', () => {
  const text = vm.runInContext(`(() => { const saved = latest;
    latest = { preview: { columns: 1, chosen: [0], reactions: [], shots: [], groups: [],
      speakers: [{ name: 'Nyman', index: 0, has_close: true, active: [1] },
                 { name: 'Etä', index: 1, has_close: false, active: [0] }] } };
    renderLegend();
    const out = $('legend').children
      .map((c) => c.children.map((n) => n.textContent).join('')).join('|');
    latest = saved; return out; })()`, context);
  if (text.includes('Nyman')) throw new Error(`selite toistaa nimen: ${text}`);
  if (!text.includes('Etä')) throw new Error('puuttuva lähikuva ei näy selitteessä');
});

/* Rajauksen luvut ja tyhjennys vasta kun rajaus on. */
run('rajauksen kentät vain rajauksen kanssa', () => {
  const bad = vm.runInContext(`(() => { const saved = [latest, programRange];
    latest = { program: { start: 0, duration: 10, end: 10 }, preview: null };
    const hidden = () => $('range-fields').classList.contains('hidden');
    programRange = [null, null]; renderProgramRange(); const rest = hidden();
    programRange = [2, null]; renderProgramRange(); const set = hidden();
    [latest, programRange] = saved; return !rest || set; })()`, context);
  if (bad) throw new Error('kentät näkyvät väärään aikaan');
});

/* Aikajana ja leikkauslista näytetään vasta kun yksi mikki on nimetty ja
   yksi kamera merkitty: puolikas merkintä piirsi harhaanjohtavan leikkauksen. */
run('aikajana vasta merkinnän jälkeen', () => {
  const bad = vm.runInContext(`(() => {
    const saved = state.tracks;
    const mic = { kind: 'audio', config: { role: 'mic', speaker: 'A' } };
    const cam = (config) => ({ kind: 'video', config });
    const out = [];
    const hidden = () => $('stage').classList.contains('untagged');
    state.tracks = [mic, cam({ role: 'unused', covers: [] })]; paintStage();
    if (!hidden()) out.push('näkyy ilman kameraa');
    /* Kuvaksi nimetty mutta tyhjä kamera ei ole merkitty. */
    state.tracks = [mic, cam({ role: 'shot', covers: [], context: false })]; paintStage();
    if (!hidden()) out.push('näkyy tyhjällä kameralla');
    state.tracks = [cam({ role: 'shot', covers: ['A'] })]; paintStage();
    if (!hidden()) out.push('näkyy ilman mikkiä');
    state.tracks = [mic, cam({ role: 'shot', covers: ['A'] })]; paintStage();
    if (hidden()) out.push('piilossa merkinnän jälkeen');
    state.tracks = saved; paintStage();
    return out.join(', ');
  })()`, context);
  if (bad) throw new Error(bad);
});

/* Kulman valinta: rivi tai kuvarivin napautus avaa kaikki kamerat samalta
   hetkeltä; valinta lähtee asetuksissa ja on kumottavissa. */
run('kulman valinta', () => {
  const bad = vm.runInContext(`(() => {
    const all = (el, found = []) => { found.push(el);
      (el.children || []).forEach((c) => c && typeof c === 'object' && all(c, found));
      return found; };
    const saved = { latest, tracks: state.tracks, angles: state.angles };
    state.angles = [];
    state.tracks = [
      { key: 'a', name: 'CAM A', kind: 'video', config: { role: 'shot', covers: ['A'] } },
      { key: 'w', name: 'WIDE', kind: 'video', config: { role: 'shot', covers: [], context: true } },
    ];
    latest = { ok: true, program: { start: 100, duration: 20 }, counts: {}, segments: [
      { start: 100, end: 110, angle: 'a', label: 'A', duration: 10 },
      { start: 110, end: 120, angle: 'w', label: 'Wide', duration: 10 }] };
    selectShot(0);
    const picker = $('angle-picker');
    if (picker.classList.contains('hidden')) return 'valitsin ei auennut';
    const cams = () => all(picker).filter((el) => el.tagName === 'BUTTON' && el.dataset.angle);
    if (cams().length !== 2) return 'kameroita ' + cams().length;
    if (!all(cams()[0]).some((el) => el.tagName === 'IMG'
        && el.src.includes('/api/angles/frame?track=a&t=105'))) return 'ruutu samalta hetkeltä puuttuu';
    chooseAngle(1);
    if (JSON.stringify(state.angles) !== '[[100,110,"w"]]') return JSON.stringify(state.angles);
    if (JSON.stringify(payload().angles) !== JSON.stringify(state.angles)) return 'ei payloadissa';
    if (!('angles' in editSnapshot())) return 'ei kumottavissa';
    setAngle(103, 106, 'a');
    if (JSON.stringify(state.angles) !== '[[100,103,"w"],[103,106,"a"],[106,110,"w"]]') {
      return 'päällekkäisyys: ' + JSON.stringify(state.angles);
    }
    setAngle(100, 110, null);
    if (state.angles.length) return 'automaattiseksi ei palaudu';
    closeAnglePicker();
    latest = saved.latest; state.tracks = saved.tracks; state.angles = saved.angles;
    return '';
  })()`, context);
  if (bad) throw new Error(bad);
});

run('esiasetuksen säätimet', () => {
  const count = (rhythm) => {
    let n = 0;
    vm.runInContext(`state.globals.rhythm = '${rhythm}'; renderGlobals();`, context);
    const host = vm.runInContext("document.getElementById('global-list')", context);
    for (const child of host.children || []) {
      if (child.className === 'knob') n += 1;
    }
    return n;
  };
  const preset = count('broadcast');
  const custom = count('custom');
  if (preset !== 0) {
    throw new Error(`esiasetuksessa näkyi ${preset} säädintä, pitäisi olla 0`);
  }
  if (custom < 3) {
    throw new Error(`mukautetussa näkyi ${custom} säädintä, odotettiin 3+`);
  }
});

/* Kuvan kattavuus on ihminen–kameraraita-matriisi. Valinnan pitää näkyä
   kameran kortissa ja kirjoittua saman raidan canonical-asetuksiin. */
/* Uusi henkilö on pieni + ruutujen rivillä: nimikenttä aukeaa vasta siitä,
   jottei nimeä kirjoiteta huomaamatta valmiita ruutuja. */
run('uuden henkilön lisäys on kuvake', () => {
  const bad = vm.runInContext(`(() => {
    const media = { key: 'cam-x', kind: 'video', name: 'Cam', config: { covers: [], role: 'unused' } };
    const box = shotCoverage(media, ['Host']);
    const kids = box.children;
    const person = kids.findIndex((el) => el.className === 'coverage-person');
    const plus = kids.findIndex((el) => String(el.className).includes('coverage-add-button'));
    if (plus !== person + 1) return 'plus ei ole ruutujen perässä';
    const button = kids[plus];
    if (button.textContent !== '+' || !button.getAttribute('aria-label')) return 'ei nimetty kuvake';
    const row = kids.find((el) => String(el.className).includes('coverage-add-person-row'));
    if (!row.classList.contains('hidden') && !row.className.includes('hidden')) return 'kenttä näkyy heti';
    button._handlers.click[0]();
    return row.classList.contains('hidden') ? 'plus ei avaa kenttää' : '';
  })()`, context);
  if (bad) throw new Error(bad);
});

run('puhujan kuvakattavuus', () => {
  created.length = 0;
  vm.runInContext(`
    state.tracks = [
      { key: 'mic-host', kind: 'audio', name: 'Host mic', config: { role: 'mic', speaker: 'Host' } },
      { key: 'mic-guest', kind: 'audio', name: 'Guest mic', config: { role: 'mic', speaker: 'Guest' } },
      { key: 'cam-a', kind: 'video', name: 'Camera A', config: { role: 'shot', covers: ['Host', 'Visual only'], context: false } },
      { key: 'cam-b', kind: 'video', name: 'Camera B', config: { role: 'unused', covers: [], context: false } },
    ];
    renderTracks();
  `, context);
  const boxes = created.filter((el) => el.type === 'checkbox');
  if (boxes.length !== 8) {
    throw new Error(`näkyvyysruutuja ${boxes.length}, odotettiin 8`);
  }
  const hostInA = boxes.find((el) => el.dataset.track === 'cam-a' && el.dataset.speaker === 'Host');
  const guestInB = boxes.find((el) => el.dataset.track === 'cam-b' && el.dataset.speaker === 'Guest');
  const visualOnlyInB = boxes.find((el) => el.dataset.track === 'cam-b'
    && el.dataset.speaker === 'Visual only');
  const contextB = boxes.find((el) => el.dataset.track === 'cam-b' && el.dataset.context === 'true');
  if (!hostInA || !hostInA.checked) throw new Error('Host puuttuu Camera A:n valinnoista');
  if (!guestInB || guestInB.checked) throw new Error('Guestin Camera B -valinnan tila on väärä');
  if (!visualOnlyInB || visualOnlyInB.checked) {
    throw new Error('mikkitön kuvassa näkyvä henkilö ei ollut uudelleenvalittavissa');
  }
  if (!contextB) throw new Error('kontekstikuvan valintaa ei piirretty');
  guestInB.checked = true;
  guestInB._handlers.change[0].call(guestInB, { target: guestInB });
  const result = vm.runInContext("state.tracks.find((t) => t.key === 'cam-b').config", context);
  if (result.role !== 'shot' || !result.covers.includes('Guest')) {
    throw new Error('puhujavalinta ei päivittänyt shot-roolia ja covers-listaa');
  }
  const addPerson = created.find((el) => el.type === 'text'
    && el.className === 'coverage-add-person' && el.dataset.track === 'cam-b');
  const addButton = created.find((el) => el.tagName === 'BUTTON'
    && el.className.includes('coverage-add-button') && el.dataset.track === 'cam-b');
  if (!addPerson || !addButton) {
    throw new Error(`henkilökontrollit puuttuivat (kenttä=${!!addPerson}, painike=${!!addButton})`);
  }
  addPerson.value = 'Remote guest';
  addButton._handlers.click[0].call(addButton, { target: addButton });
  const withVisualOnly = vm.runInContext("state.tracks.find((t) => t.key === 'cam-b').config", context);
  if (!withVisualOnly.covers.includes('Remote guest') || withVisualOnly.role !== 'shot') {
    throw new Error('mikkitön henkilö ei tallentunut kameran kattavuuteen');
  }
  if (vm.runInContext("state.tracks.filter((t) => t.kind === 'audio').length", context) !== 2) {
    throw new Error('mikkitön henkilö lisäsi vahingossa mikrofoniraidan');
  }
  const summary = created.find((el) => el.className === 'muted small coverage-summary'
    && el.textContent.includes('Guest'));
  if (!summary) throw new Error('kameran kattavuusyhteenveto ei päivittynyt valinnan mukana');
  contextB.checked = true;
  contextB._handlers.change[0].call(contextB, { target: contextB });
  if (result.context !== true) throw new Error('kontekstivalinta ei tallentunut');
  const owner = created.find((el) => el.tagName === 'INPUT' && el.type === 'text'
    && el.attributes['aria-label'] === 'Host mic: Puhuja');
  if (!owner) throw new Error('mikrofonin puhujaomistajaa ei näytetty');
  owner.value = 'Presenter';
  owner._handlers.change[0].call(owner, { target: owner });
  const renamed = vm.runInContext("state.tracks.find((t) => t.key === 'cam-a').config", context);
  if (!renamed.covers.includes('Presenter') || renamed.covers.includes('Host')) {
    throw new Error('puhujan nimen vaihto ei päivittynyt kuvakattavuuteen');
  }
});

/* Siirretään yksi säädin pois mitatusta oletuksesta, jotta merkin voi
   todeta. Ilman tätä fixture on identtinen oletusten kanssa eikä testi
   kertoisi merkistä mitään suuntaan tai toiseen. */
run('poikkeamamerkki', () => {
  vm.runInContext(`
    state.audio.enabled = true;
    state.audio.duck = true;
    state.audio.duck_hold = (state.audio_defaults.duck_hold || 0) + 0.5;
    OPEN_ROWS.clear();
    renderAudio();
  `, context);
});

/* Kytkin ei saa olla avauspainikkeen sisällä.

   Sisällä se tarkoittaisi kahta asiaa kerralla: klikkaus kytkimeen avaisi
   myös rivin, ja korostus lupaisi taas yhtä kohdetta kahden sijaan. Se on
   myös kelvotonta HTML:ää — painikkeen sisällä ei ole säätimiä. */
{
  const openers = created.filter((el) => el.className === 'arow-open');
  if (!openers.length) {
    console.error('avauspainikkeita ei löytynyt');
    process.exit(1);
  }
  const nested = openers.filter((el) => (el.children || [])
    .some((c) => c.type === 'checkbox'));
  if (nested.length) {
    console.error(`${nested.length} avauspainiketta sisältää kytkimen`);
    process.exit(1);
  }
}

/* Ääni-paneelin rivit rakenteena, ei vain «ei kaatunut».

   Poikkeamamerkki on koko avautuvan rivin ehto: suljettu rivi ei saa
   piilottaa sitä, että joku on jo siirtänyt sen sisällä olevaa säädintä.
   Se on juuri sellainen ominaisuus joka rapistuu huomaamatta — rivi
   piirtyy, mitään ei kaadu, ja merkki on vain poissa. */
{
  const rows = created.filter((el) => el.className === 'arow'
    || el.classList._set.has('arow'));
  if (rows.length < 4) {
    console.error(`ääni-paneelissa ${rows.length} avautuvaa riviä, odotettiin 4+`);
    process.exit(1);
  }
  const marked = rows.filter((el) => el.classList._set.has('deviates'));
  if (!marked.length) {
    console.error('yksikään rivi ei merkinnyt poikkeamaa, vaikka tila '
                  + 'poikkeaa oletuksista — merkki on rivin koko idea');
    process.exit(1);
  }
  const named = created.filter((el) => el.className === 'arow-dev'
    && String(el.textContent || '').trim().length);
  if (!named.length) {
    console.error('poikkeamamerkki ei nimennyt mitään säädintä');
    process.exit(1);
  }
}

if (failures) {
  console.error(`${failures} virhettä`);
  process.exit(1);
}
console.log(`ui_smoke: ok (${fired} käsittelijää, `
            + `${calls.size} funktiota katettu)`);
})();
