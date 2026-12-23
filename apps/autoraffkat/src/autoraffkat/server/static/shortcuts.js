'use strict';

/* Jaettu pikanäppäinkoneisto. Sekä pääsivu (app.js, rekisteri SHORTCUTS) että
   trailer-sivu (trailer.js, rekisteri TRAILER_SHORTCUTS) kuvaavat näppäimensä
   samanmuotoisina riveinä ja ajavat jokaisen painalluksen `shortcutKeyIn`:n
   kautta, joten näppäin jota ei ole rekisterissä ei tee mitään, ja rekisterissä
   oleva näkyy vihjeissä (comboText) ja avustaville ohjelmille (ariaKeys).

   Rekisteririvi: `{ id, group, label, combos, scope, control, text, run }`.
   Kentät kuten app.js:n SHORTCUTS-luettelossa; `palette`-tilassa (komentopaletti,
   jonka hakukenttä on kohdistettu) myös yksinäinen näppäin ajetaan kirjoituksesta
   huolimatta; `run` saa painallustapahtuman,
   jotta esim. vaihtonäppäin voi suurentaa askelta. */

/* Mac vai ei. Macissa komennot vaativat ⌘:n, muualla myös Ctrl käy.
   iPad on Mac, koska sen näppäimistössä on ⌘. */
function isMacLike(nav) {
  if (!nav) return false;
  const data = nav.userAgentData && nav.userAgentData.platform;
  const said = data || nav.platform || nav.userAgent || '';
  return /mac|iphone|ipad|ipod/i.test(said);
}

function onMac() {
  return isMacLike(typeof navigator !== 'undefined' ? navigator : null);
}

const COMBO_GLYPHS = { ArrowUp: '↑', ArrowDown: '↓', ArrowLeft: '←', ArrowRight: '→' };

/* Yksi yhdistelmä näytettävänä: «⌘E» Macissa, «Ctrl+E» muualla. */
function comboText(combo, mac) {
  let key = combo.key;
  if (COMBO_GLYPHS[key]) key = COMBO_GLYPHS[key];
  else if (key === ' ') key = T('keys.space');
  else if (key === 'Escape') key = 'Esc';
  else if (key.length === 1) key = key.toUpperCase();
  if (!combo.mod) {
    if (!combo.alt) return key;
    const shift = combo.shift ? (mac ? '\u21e7' : 'Shift+') : '';
    return mac ? `\u2325${shift}${key}` : `Alt+${shift}${key}`;
  }
  if (key === 'Enter') key = mac ? '↩' : 'Enter';
  if (mac) return `${combo.shift ? '⇧' : ''}⌘${key}`;
  return `Ctrl+${combo.shift ? 'Shift+' : ''}${key}`;
}

/* Avustava ohjelma saa vain toimivat muuntimet. */
function ariaKeys(entry) {
  return (entry.combos || []).map((c) => {
    const key = c.key === ' ' ? 'Space' : (c.key.length === 1 ? c.key.toUpperCase() : c.key);
    const shift = c.shift ? 'Shift+' : '';
    const alt = c.alt ? 'Alt+' : '';
    return c.mod ? (onMac() ? `Meta+${shift}${key}` : `Meta+${shift}${key} Control+${shift}${key}`) : `${alt}${shift}${key}`;
  }).join(' ');
}

/* Täsmääkö painallus yhdistelmään. Vaihto ei ratkaise: ? vaatii sen
   useimmilla näppäimistöillä, ja vaihto+⌘E vei ennenkin. Ilman muunninta
   olevaan yhdistelmään ei kelpaa ⌘ eikä Ctrl — ne ovat selaimen. */
function matchesCombo(combo, e) {
  if (onMac() && e.ctrlKey) return false;
  const mod = !!(e.metaKey || e.ctrlKey);
  if (!!combo.mod !== mod) return false;
  /* Alt ratkaisee ilman päämuunninta: tavalliseen yhdistelmään ei kelpaa
     Alt (se on selaimen), ja alt-rivi vaatii sen (Option-nuolet trailerissa). */
  if (!combo.mod && !!combo.alt !== !!e.altKey) return false;
  /* Vaihto ratkaisee vain kun rivi sanoo sen: `shift: true` vaatii sen, `false` kieltää
     sen (⌘R lataa uudestaan, ⇧⌘R renderöi), ja ilman kenttää se ei ratkaise. */
  if (combo.mod && combo.shift !== undefined && !!combo.shift !== !!e.shiftKey) return false;
  /* Option+numero: Macissa Option muuttaa e.key:n toiseksi merkiksi (⌥2 on «™»),
     joten numero tunnistetaan fyysisestä näppäimestä (e.code). */
  if (!combo.mod && combo.alt && /^[0-9]$/.test(combo.key) && e.code === `Digit${combo.key}`) return true;
  return String(e.key || '').toLowerCase() === combo.key.toLowerCase();
}

/* Kirjoitetaanko kohteeseen. Siellä yksinäinen näppäin on tekstiä, ei
   komento — ? kysymykseen ei saa avata ohjetta. Valintaruutu ja liukusäädin
   eivät ota merkkejä. */
function isTypingTarget(el) {
  if (!el || !el.tagName) return false;
  if (el.isContentEditable) return true;
  const tag = el.tagName.toUpperCase();
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (tag !== 'INPUT') return false;
  const type = String(el.type || (el.getAttribute && el.getAttribute('type')) || 'text')
    .toLowerCase();
  return !['checkbox', 'radio', 'range', 'button', 'submit', 'reset', 'color', 'file']
    .includes(type);
}

/* Kuuluuko näppäin kohdistetulle säätimelle eikä sovellukselle. Nuolet siirtävät
   liukusäädintä ja vaihtavat radion (myös tarkastimen välilehden). Välilyönti painaa
   nappia vain kun siihen on tultu näppäimistöllä: hiirellä painettu nappi jää joissakin
   moottoreissa kohdistetuksi, ja toisto painaisi sitä uudestaan. */
function controlOwnsKey(el, key) {
  if (!el || !el.tagName) return false;
  const tag = el.tagName.toUpperCase();
  const type = tag === 'INPUT' ? String(el.type || '').toLowerCase() : '';
  if (/^Arrow/.test(key)) return type === 'range' || type === 'radio';
  if (key !== ' ') return false;
  const pressable = tag === 'BUTTON' || tag === 'SUMMARY'
    || ['checkbox', 'radio', 'button', 'submit', 'reset', 'file'].includes(type);
  return pressable && typeof el.matches === 'function' && el.matches(':focus-visible');
}

/* Rekisterin rivi tälle painallukselle tässä tilassa, tai null. */
function findShortcutIn(shortcuts, e, scope) {
  const typing = isTypingTarget(e.target);
  return (shortcuts || []).find((s) => (s.scope || []).includes(scope)
    && !(typing && (s.id === 'undo' || s.id === 'redo'))
    && (s.combos || []).some((c) => matchesCombo(c, e)
      && (c.mod || ((!typing || scope === 'palette') && !controlOwnsKey(e.target, e.key))))) || null;
}

/* Kaikki näppäinkäsittely kulkee tästä. Palauttaa osuman, jotta kortin oma
   käsittelijä voi tehdä oman toimintonsa samalla tarkistuksella.
   `onSheetShortcut` (vain pääsivulla): ohjeesta suoraan toimintoon sulkee
   ohjeikkunan ensin, ettei modaali jää sen päälle. */
function shortcutKeyIn(shortcuts, e, scope, onSheetShortcut) {
  const hit = findShortcutIn(shortcuts, e, scope);
  if (!hit) return null;
  if (e.preventDefault) e.preventDefault();
  if (hit.run) {
    if (scope === 'sheet' && hit.id !== 'help' && hit.id !== 'close' && onSheetShortcut) {
      onSheetShortcut();
    }
    hit.run(e);
  }
  return hit;
}
