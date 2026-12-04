'use strict';

/* Kuori. Se tuntee istunnon, moduulit ja työjonon — ei sitä mitä moduulit
   tekevät. Moduuli rekisteröi itsensä ``PM.registerModule``illa ja saa
   paneelin sekä kahvan istuntoon ja työn käynnistykseen.

   Istunto on kuoressa eikä moduulissa, koska se on sama tiedosto molemmille:
   litterointi kirjoittaa sen, vaimennus lukee sen, ja välilehden vaihtaminen
   kesken työn ei saa hukata valintaa. */

const PM = {
  modules: new Map(),
  order: [],
  active: '',
  state: null,
  session: '',
  lastJobId: 0,
  polling: null,

  registerModule(spec) {
    this.modules.set(spec.key, spec);
  },

  t(key, vars) { return I18N.t(key, vars); },

  // ---- pikku apurit ------------------------------------------------------

  el(tag, attrs, children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs || {})) {
      if (name === 'class') node.className = value;
      else if (name === 'text') node.textContent = value;
      else if (name === 'html') node.innerHTML = value;
      else if (name.startsWith('on')) node.addEventListener(name.slice(2), value);
      else if (value === true) node.setAttribute(name, '');
      else if (value !== false && value != null) node.setAttribute(name, value);
    }
    for (const child of children || []) {
      if (child) node.appendChild(child);
    }
    return node;
  },

  async api(path, body) {
    const options = body === undefined
      ? {}
      : { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body) };
    const response = await fetch(path, options);
    let data = null;
    try { data = await response.json(); } catch { data = null; }
    if (!response.ok) {
      const message = (data && (data.detail || data.error)) || `HTTP ${response.status}`;
      throw new Error(message);
    }
    return data;
  },

  banner(message, isError) {
    const node = document.getElementById('banner');
    node.textContent = message || '';
    node.classList.toggle('hidden', !message);
    node.classList.toggle('error', !!isError);
  },

  // ---- istunto -----------------------------------------------------------

  closeBrowser() {
    const box = typeof document !== 'undefined' && document.getElementById?.('browser');
    if (!box?.classList?.contains || box.classList.contains('hidden')) return;
    box.classList.add('hidden');
    const browse = document.getElementById?.('browse');
    if (browse?.setAttribute) {
      browse.setAttribute('aria-expanded', 'false');
      browse.focus?.();
    }
  },

  setSession(path) {
    this.session = path || '';
    document.getElementById('session').value = this.session;
    this.closeBrowser();
    this.noteSession();
    const module = this.modules.get(this.active);
    if (module && module.onSession) module.onSession(this.session);
  },

  async noteSession() {
    const note = document.getElementById('session-note');
    if (!this.session) { note.textContent = ''; return; }
    try {
      const found = await this.api(`/api/exists?path=${encodeURIComponent(this.session)}`);
      note.textContent = found.file ? '' : this.t('app.notFound');
    } catch {
      note.textContent = '';
    }
  },

  async browse(dir, initial = false) {
    const box = document.getElementById('browser');
    box.classList.remove('hidden');
    let listing;
    try {
      listing = await this.api(`/api/browse?dir=${encodeURIComponent(dir || '')}`);
    } catch (error) {
      this.banner(this.t('app.noServer', { error: error.message }), true);
      return;
    }
    const list = this.el('ul', {}, []);
    let firstEntry = null;
    if (listing.parent) {
      list.appendChild(this.el('li', {}, [
        this.el('button', { class: 'dir', text: this.t('app.up'),
                            onclick: () => this.browse(listing.parent) }),
      ]));
    }
    for (const entry of listing.dirs) {
      const button = this.el('button', { class: 'dir', text: entry.name,
                                         onclick: () => this.browse(entry.path) });
      firstEntry ??= button;
      list.appendChild(this.el('li', {}, [button]));
    }
    for (const entry of listing.files) {
      const when = new Date(entry.mtime * 1000);
      const button = this.el('button', {
        class: `file${entry.derived ? ' derived' : ''}`,
        onclick: () => this.setSession(entry.path),
      }, [
        this.el('span', { class: 'when', text: when.toLocaleDateString() }),
        this.el('span', { text: entry.name }),
      ]);
      firstEntry ??= button;
      list.appendChild(this.el('li', {}, [button]));
    }
    if (!listing.dirs.length && !listing.files.length) {
      list.appendChild(this.el('li', {}, [
        this.el('button', { class: 'muted', text: this.t('app.noSessions'), disabled: true }),
      ]));
    }
    const closeBtn = this.el('button', {
      class: 'ghost', type: 'button', text: this.t('app.close'),
      'aria-label': `${this.t('app.close')} (${this.t('app.browser')})`,
      onclick: () => this.closeBrowser(),
    });
    box.replaceChildren(
      this.el('div', { class: 'here' }, [
        this.el('span', { class: 'path', text: listing.dir }),
        closeBtn,
      ]),
      list,
    );
    // Selain on ei-modaalinen. Vain avaus kohdistaa sulkuun; siirtymisen
    // jälkeen Enter jatkaa sisältöön eikä sulje valitsinta.
    const target = initial ? closeBtn : firstEntry || list.querySelector('.dir') || closeBtn;
    target.focus?.({ focusVisible: true });
  },

  /* Natiivi valintaikkuna, kun ohjelma ajetaan omana sovelluksenaan.
     Selaimessa sitä ei ole — silloin jää oma selain, joka on siksi
     olemassa eikä varasijana. */
  async pick() {
    const bridge = window.pywebview && window.pywebview.api;
    if (bridge && bridge.open_session_dialog) {
      const chosen = await bridge.open_session_dialog();
      if (chosen) { this.setSession(chosen); return; }
      return;
    }
    const box = document.getElementById('browser');
    if (!box.classList.contains('hidden')) { this.closeBrowser(); return; }
    document.getElementById('browse')?.setAttribute('aria-expanded', 'true');
    const here = this.session
      ? this.session.replace(/\/[^/]*$/, '')
      : (this.state && this.state.startDir) || '';
    await this.browse(here, true);
  },

  // ---- työ ---------------------------------------------------------------

  async run(module, path, body, button) {
    if (!this.session) { this.banner(this.t('app.pickFirst'), true); return; }
    this.banner('');
    if (button) { button.classList.add('busy'); button.disabled = true; }
    try {
      const job = await this.api(path, { session: this.session, ...body });
      this.showJob(job);
      this.startPolling();
    } catch (error) {
      this.banner(error.message, true);
    } finally {
      if (button) { button.classList.remove('busy'); button.disabled = false; }
    }
  },

  startPolling() {
    if (this.polling) return;
    this.polling = setInterval(async () => {
      let job;
      try { job = await this.api('/api/job'); } catch { return; }
      this.showJob(job);
      if (!job || !job.running) { clearInterval(this.polling); this.polling = null; }
    }, 500);
  },

  /* Kellonaika ihmiselle. Sekunnit ovat tarkkoja ja hyödyttömiä silloin kun
     ajo kestää tunnin: «74 min» kertoo enemmän kuin «4432 s». */
  clock(seconds) {
    const s = Math.max(0, Math.round(seconds || 0));
    if (s < 90) return `${s} s`;
    const m = Math.round(s / 60);
    if (m < 90) return `${m} min`;
    return `${Math.floor(m / 60)} h ${m % 60} min`;
  },

  showJob(job) {
    const panel = document.getElementById('job');
    if (!job || !job.id) { panel.classList.add('hidden'); return; }
    panel.classList.remove('hidden');

    const step = document.getElementById('job-step');
    const parts = [];
    /* Kesken oleva vaihe on se jota tehdään, ei se joka on valmis: «0/5»
       lukee kuin mitään ei olisi alkanut, vaikka ensimmäinen on työn alla. */
    if (job.stepsTotal) {
      const at = job.running ? Math.min(job.stepsDone + 1, job.stepsTotal) : job.stepsDone;
      parts.push(`${at}/${job.stepsTotal}`);
    }
    if (job.step) parts.push(job.step);
    step.textContent = parts.join(' · ');

    /* Osuus koko työstä: valmiit vaiheet plus nykyisen vaiheen osuus.
       Pelkkä «2/4» seisoo paikallaan minuutteja, ja juuri silloin kysytään
       eteneekö mikään. */
    const fill = document.getElementById('job-fill');
    const total = job.stepsTotal || 0;
    let ratio = null;
    if (total > 0) {
      const inside = typeof job.fraction === 'number' ? job.fraction : 0;
      ratio = Math.min(1, (job.stepsDone + inside) / total);
    } else if (typeof job.fraction === 'number') {
      ratio = job.fraction;
    }
    const unknown = job.running && ratio === null;
    fill.classList.toggle('indeterminate', unknown);
    if (unknown) {
      fill.removeAttribute('aria-valuenow');
      fill.style.width = '';
    } else {
      const percent = Math.round((ratio || (job.running ? 0 : 1)) * 100);
      fill.setAttribute('aria-valuenow', String(percent));
      fill.style.width = `${percent}%`;
    }

    /* Kaksi arviota, erikseen: tämä tiedosto ja koko työ. Odottaja kysyy
       kumpaakin eri hetkinä — «ehdinkö hakea kahvin» on tämä tiedosto,
       «ehdinkö ulos» on koko työ — eikä yksi luku vastaa kumpaankaan.
       Kummallakin on oma kellonsa: tiedostot ovat eri mittaisia, joten koko
       ajon keskinopeus ei kerro tästä tiedostosta mitään.

       Arvio lasketaan vasta muutaman prosentin jälkeen: alussa se olisi
       tuntikausia väärässä ja pahempi kuin ei mitään. */
    const estimate = (fraction, spent) => (
      job.running && typeof fraction === 'number' && fraction > 0.02 && spent > 5
        ? this.t('app.left', { t: this.clock(spent * (1 - fraction) / fraction) })
        : null
    );

    /* Yhden tiedoston työssä molemmat rivit olisivat sama luku kahdesti. */
    const perFile = [];
    if (total > 1 && typeof job.fraction === 'number') {
      perFile.push(this.t('app.fileProgress', { p: Math.round(job.fraction * 100) }));
      const left = estimate(job.fraction, job.stepElapsed);
      if (left) perFile.push(left);
    }
    document.getElementById('job-file').textContent = perFile.join(' · ');

    const overall = [];
    if (ratio !== null) {
      overall.push(total > 1
        ? this.t('app.allProgress', { p: Math.round(ratio * 100) })
        : `${Math.round(ratio * 100)} %`);
    }
    if (job.elapsed) overall.push(this.t('app.spent', { t: this.clock(job.elapsed) }));
    const leftAll = estimate(ratio, job.elapsed);
    if (leftAll) overall.push(leftAll);
    document.getElementById('job-all').textContent = overall.join(' · ');

    const log = document.getElementById('job-log');
    const text = (job.log || []).join('\n');
    if (log.textContent !== text) {
      const atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 24;
      log.textContent = text;
      if (atBottom) log.scrollTop = log.scrollHeight;
    }

    document.getElementById('cancel').classList.toggle('hidden', !job.running);
    this.showResult(job);

    if (job.id !== this.lastJobId && !job.running) {
      this.lastJobId = job.id;
      const module = this.modules.get(job.module);
      if (module && module.onFinished) module.onFinished(job);
    }
  },

  showResult(job) {
    const box = document.getElementById('job-result');
    if (job.running) { box.classList.add('hidden'); return; }

    if (job.cancelled) {
      box.classList.remove('hidden');
      box.replaceChildren(this.el('span', { class: 'muted', text: this.t('app.cancelled') }));
      return;
    }
    if (job.error) {
      box.classList.remove('hidden');
      box.replaceChildren(
        this.el('span', { class: 'said', style: 'color:var(--error)', text: this.t('app.failed') }),
        this.el('span', { text: job.error }),
      );
      return;
    }
    const written = job.result && job.result.written;
    if (!written) { box.classList.add('hidden'); return; }
    box.classList.remove('hidden');
    const field = this.el('input', {
      type: 'text', readonly: true, value: written,
      'aria-label': this.t('app.done'),
      onclick: (event) => event.target.select(),
      onfocus: (event) => event.target.select(),
    });
    const copyBtn = this.el('button', {
      class: 'ghost', type: 'button', text: this.t('app.copy'),
      onclick: async () => {
        let ok = false;
        try {
          if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(written);
            ok = true;
          } else if (document.execCommand) {
            field.select();
            ok = !!document.execCommand('copy');
          }
        } catch {
          ok = false;
        }
        field.select();
        copyBtn.textContent = this.t(ok ? 'app.copied' : 'app.copyFailed');
        setTimeout(() => { copyBtn.textContent = this.t('app.copy'); }, 1500);
      },
    });
    box.replaceChildren(
      this.el('span', { class: 'said', text: this.t('app.done') }),
      field,
      copyBtn,
      this.el('button', { class: 'ghost', text: this.t('app.reveal'),
                          onclick: () => this.api('/api/reveal', { path: written }).catch(() => {}) }),
    );
  },

  // Yksi rekisteri ohjaa näppäimiä ja ohjetta. Ajoa ei käynnistetä
  // globaalilla näppäimellä: sen vaikutus riippuu näkyvän lomakkeen arvoista.
  shortcuts() {
    return [
      { id: 'help', key: '? / F1', aria: '? F1', label: 'app.shortcuts', matches: e => e.key === 'F1' || (e.key === '?' && !e.metaKey && !e.ctrlKey && !e.altKey), run: () => this.showShortcuts() },
      { id: 'pick', key: '⌘ / Ctrl + O', aria: 'Meta+O Control+O', label: 'app.change', matches: e => (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'o', run: () => this.pick() },
      ...(this.state?.modules || []).slice(0, 9).map((spec, index) => ({
        key: `⌘ / Ctrl + ${index + 1}`,
        label: spec.title ? (spec.title[I18N.lang] || spec.title.fi) : spec.key,
        translated: false,
        matches: e => (e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.key === String(index + 1),
        run: () => this.selectModule(spec.key, this.focusIsInTabs()),
      })),
    ];
  },

  // Välilehtiradan nuolinavigointi (roving tabindex). Muokkausnäppäimet
  // ohitetaan kokonaan: Alt+Nuolet on selaimen historia ja muokattu
  // Home/End kuuluu selaimelle, joten emme saa varastaa niitä välilehtiin.
  handleTabKeydown(e) {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const keys = (this.state?.modules || []).map((m) => m.key);
    if (!keys.length) return;
    const idx = keys.indexOf(this.active);
    let next = -1;
    if (e.key === 'ArrowDown' || e.key === 'ArrowRight') {
      next = (idx + 1) % keys.length;
    } else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
      next = (idx - 1 + keys.length) % keys.length;
    } else if (e.key === 'Home') {
      next = 0;
    } else if (e.key === 'End') {
      next = keys.length - 1;
    }
    if (next >= 0) {
      e.preventDefault();
      this.selectModule(keys[next], true);
    }
  },

  handleShortcut(event) {
    if (event.defaultPrevented || event.isComposing || event.repeat) return;
    const target = event.target;
    if (target?.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target?.tagName)) return;
    const dialog = typeof document !== 'undefined' && document.getElementById('shortcuts-dialog');
    if (dialog?.open) return; // Escape ja kohdistus jäävät selaimen dialogille.
    if (event.key === 'Escape') {
      const box = typeof document !== 'undefined' && document.getElementById?.('browser');
      if (box?.classList?.contains && !box.classList.contains('hidden')) {
        event.preventDefault();
        this.closeBrowser();
        return;
      }
    }
    const shortcut = this.shortcuts().find(item => item.matches(event));
    if (!shortcut) return;
    event.preventDefault();
    shortcut.run();
  },

  showShortcuts() {
    const dialog = document.getElementById('shortcuts-dialog');
    const list = document.getElementById('shortcuts-list');
    this.shortcutReturn = document.activeElement || null;
    list.replaceChildren(...this.shortcuts().map(item => this.el('div', { class: 'shortcut-row' }, [
      this.el('span', { text: item.translated === false ? item.label : this.t(item.label) }),
      this.el('kbd', { text: item.key }),
    ])));
    if (!dialog.open) dialog.showModal();
  },

  // ---- kuoren piirto -----------------------------------------------------

  // Onko kohdistus välilehtiraidassa? Välilehden pikanäppäin siirtää
  // kohdistuksen uuteen välilehteen vain silloin; muissa tapauksissa se
  // pysyy missä oli (esim. lomakekentässä).
  focusIsInTabs() {
    if (typeof document === 'undefined') return false;
    const tabs = document.getElementById('tabs');
    return !!(tabs && tabs.contains && tabs.contains(document.activeElement));
  },

  selectModule(key, focus = false) {
    this.active = key;
    try { localStorage.setItem('pm.module', key); } catch { /* yksityinen ikkuna */ }
    document.querySelectorAll('#tabs button').forEach((button) => {
      const isOn = button.dataset.key === key;
      button.classList.toggle('on', isOn);
      button.setAttribute('aria-selected', isOn ? 'true' : 'false');
      button.setAttribute('tabindex', isOn ? '0' : '-1');
      if (isOn && focus) button.focus?.();
    });
    const panels = document.getElementById('panels');
    panels.setAttribute('aria-labelledby', `tab-${key}`);
    panels.replaceChildren();
    const module = this.modules.get(key);
    if (!module) return;
    const root = this.el('section', { class: 'panel' }, []);
    panels.appendChild(root);
    module.render(root, this);
    I18N.apply(root);
  },

  renderTabs() {
    const tabs = document.getElementById('tabs');
    tabs.replaceChildren(...this.state.modules.map((spec) => this.el('button', {
      id: `tab-${spec.key}`,
      role: 'tab',
      'aria-controls': 'panels',
      'aria-selected': spec.key === this.active ? 'true' : 'false',
      tabindex: spec.key === this.active ? '0' : '-1',
      'data-key': spec.key,
      text: spec.title[I18N.lang] || spec.title.fi,
      title: spec.blurb[I18N.lang] || spec.blurb.fi,
      onclick: () => this.selectModule(spec.key),
    })));
  },

  renderLanguages() {
    const box = document.getElementById('language');
    box.replaceChildren(...['fi', 'en'].map((lang) => {
      const isOn = lang === I18N.lang;
      return this.el('button', {
        class: isOn ? 'on' : '',
        text: lang.toUpperCase(),
        'aria-label': this.t(`lang.${lang}`),
        'aria-pressed': isOn ? 'true' : 'false',
        onclick: () => { I18N.set(lang); this.redraw(); },
      });
    }));
  },

  paintShortcutControls() {
    // Painikkeen vihje luetaan rekisteristä: käsin kirjoitettu kopio jäisi
    // näyttämään vanhaa näppäintä kun näppäin vaihtuu.
    const registry = this.shortcuts();
    for (const [element, id] of [['browse', 'pick'], ['shortcuts', 'help']]) {
      const control = document.getElementById(element);
      if (!control) continue;
      const item = registry.find(entry => entry.id === id);
      control.setAttribute('aria-keyshortcuts', item.aria);
      control.title = `${this.t(item.label)} (${item.key})`;
    }
  },

  redraw() {
    I18N.apply(document);
    this.renderLanguages();
    this.renderTabs();
    this.paintShortcutControls();
    this.selectModule(this.active);
    this.noteSession();
  },

  async start() {
    I18N.set(I18N.detect());
    try {
      this.state = await this.api('/api/state');
    } catch (error) {
      this.banner(I18N.t('app.noServer', { error: error.message }), true);
      return;
    }
    document.getElementById('version').textContent = `v${this.state.version}`;
    if (!this.state.ffmpeg) this.banner(I18N.t('app.noFfmpeg'));

    let remembered = null;
    try { remembered = localStorage.getItem('pm.module'); } catch { /* yksityinen ikkuna */ }
    const keys = this.state.modules.map((m) => m.key);
    this.active = keys.includes(remembered) ? remembered : keys[0];

    const tabs = document.getElementById('tabs');
    tabs.addEventListener('keydown', (e) => this.handleTabKeydown(e));

    document.getElementById('browse').addEventListener('click', () => this.pick());
    document.getElementById('session').addEventListener('change', (event) => {
      this.setSession(event.target.value.trim());
    });
    document.getElementById('cancel').addEventListener('click', () => {
      this.api('/api/job/cancel', {}).catch(() => {});
    });
    document.addEventListener('click', (e) => {
      const box = document.getElementById('browser');
      const browse = document.getElementById('browse');
      const contains = (p, c) => p && (p.contains ? p.contains(c) : p === c);
      if (box && !box.classList.contains('hidden') && !contains(box, e.target) && !contains(browse, e.target)) {
        this.closeBrowser();
      }
    });
    /* Loki on kiinni kunnes sitä pyydetään. Se on ajon lokia eikä ajon
       tilaa: tila mahtuu yhdelle riville, ja auki oleva loki vie sen
       tilan jossa kerrotaan mitä tehdään. */
    const jobLogToggle = document.getElementById('job-log-toggle');
    jobLogToggle.addEventListener('click', () => {
      const log = document.getElementById('job-log');
      const willOpen = log.classList.contains('hidden');
      log.classList.toggle('hidden');
      jobLogToggle.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
      if (!log.classList.contains('hidden')) log.scrollTop = log.scrollHeight;
    });

    const shortcutsBtn = document.getElementById('shortcuts');
    shortcutsBtn.addEventListener('click', () => this.showShortcuts());
    const dialog = document.getElementById('shortcuts-dialog');
    dialog.addEventListener('close', () => {
      if (this.shortcutReturn && this.shortcutReturn.focus) {
        this.shortcutReturn.focus();
        this.shortcutReturn = null;
      }
    });
    dialog.addEventListener('click', (e) => {
      if (e.target === dialog) dialog.close();
    });
    document.addEventListener('keydown', event => this.handleShortcut(event));
    this.redraw();
    if (this.state.session) this.setSession(this.state.session);
    if (this.state.job) { this.showJob(this.state.job); if (this.state.job.running) this.startPolling(); }
  },
};
