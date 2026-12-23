'use strict';

/* Järjestelmän korostusväri Selkeän tokeneiksi (Selkeä, Using the tokens; sama
   laskenta kuin kuulaksen ui/system-accent.js:ssä). Raaka väri ei kelpaa: keltainen
   tai oranssi ei läpäise kontrastia vaalealla pinnalla. Siksi jokainen korostustoken
   pitää oman tealinsa OKLCH-valoisuuden ja saa sävyn ja kylläisyyden järjestelmältä.
   Poikkeus on täytetty nappi: se on väri sellaisenaan, ja teksti on musta tai valkoinen
   sen mukaan kumpi erottuu. Selaimessa ei ole käärettä, joten teal jää. */

const ACCENT_TOKENS = ['--accent', '--accent-text', '--accent-subtle', '--focus-ring',
  '--selection-range', '--surface-lane-current'];
const ACCENT_FILL_TOKENS = ['--accent-fill', '--accent-fill-hover', '--text-on-accent-fill'];

/* Kuinka paljon osoitus siirtää täytön valoisuutta poispäin tekstistä. */
const ACCENT_HOVER_STEP = 0.05;

const accentLinear = (v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
const accentGamma = (v) => (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055);

/* [r, g, b, alfa] 0..1 muodoista #rrggbb ja rgb(r g b / a); muuten null. */
function accentParse(text) {
  const value = String(text === null || text === undefined ? '' : text).trim();
  const hex = value.match(/^#([0-9a-f]{6})$/i);
  if (hex) return [0, 2, 4].map((i) => parseInt(hex[1].slice(i, i + 2), 16) / 255).concat(1);
  const fn = value.match(/^rgb\((\d+) (\d+) (\d+) \/ ([\d.]+)\)$/);
  return fn ? [fn[1] / 255, fn[2] / 255, fn[3] / 255, Number(fn[4])] : null;
}

/* sRGB -> OKLCH [L, C, H] (Björn Ottossonin OKLab). */
function accentToOklch(rgb) {
  const [r, g, b] = rgb.map(accentLinear);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s;
  const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return [L, Math.hypot(A, B), Math.atan2(B, A)];
}

function accentLinearRgb(L, C, H) {
  const a = C * Math.cos(H);
  const b = C * Math.sin(H);
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ];
}

/* OKLCH -> sRGB 0..255: kylläisyys laskee kunnes väri mahtuu, valoisuus ei muutu. */
function accentToSrgb(L, C, H) {
  const fits = (rgb) => rgb.every((v) => v >= -1e-6 && v <= 1 + 1e-6);
  let lo = 0;
  let hi = C;
  if (fits(accentLinearRgb(L, C, H))) lo = C;
  else {
    for (let i = 0; i < 24; i += 1) {
      const mid = (lo + hi) / 2;
      if (fits(accentLinearRgb(L, mid, H))) lo = mid; else hi = mid;
    }
  }
  return accentLinearRgb(L, lo, H)
    .map((v) => Math.round(accentGamma(Math.min(1, Math.max(0, v))) * 255));
}

const accentHex = (rgb) => `#${rgb.map((n) => n.toString(16).padStart(2, '0')).join('')}`;

function accentContrast(a, b) {
  const lum = ([r, g, bl]) => 0.2126 * accentLinear(r) + 0.7152 * accentLinear(g)
    + 0.0722 * accentLinear(bl);
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/* Tokenit väristä `hex`: lista [nimi, väri], tai null kun väriä tai teal-arvoa ei voi
   lukea. `read(nimi)` on tokenin oma teal-arvo tässä teemassa. */
function accentTokens(hex, read) {
  const accent = accentParse(hex);
  const base = accentParse(read('--accent'));
  if (!accent || accent[3] !== 1 || !base) return null;
  const rgb = accent.slice(0, 3);
  const [fillL, fillC, fillH] = accentToOklch(rgb);
  const [, baseC, baseH] = accentToOklch(base.slice(0, 3));
  const out = [];
  for (const name of ACCENT_TOKENS) {
    const teal = accentParse(read(name));
    if (!teal) return null;
    const [L, C, H] = accentToOklch(teal.slice(0, 3));
    // Harmaa sisään, harmaa ulos: grafiitilla ei ole kylläisyyttä.
    const own = accentToSrgb(L, (C * fillC) / baseC, H + fillH - baseH);
    out.push([name, teal[3] === 1 ? accentHex(own) : `rgb(${own.join(' ')} / ${teal[3]})`]);
  }
  const white = accentContrast([1, 1, 1], rgb) >= accentContrast([0, 0, 0], rgb);
  const hoverL = Math.min(1, Math.max(0, fillL + (white ? -ACCENT_HOVER_STEP : ACCENT_HOVER_STEP)));
  out.push(['--accent-fill', accentHex(rgb.map((v) => Math.round(v * 255)))]);
  out.push(['--accent-fill-hover', accentHex(accentToSrgb(hoverL, fillC, fillH))]);
  out.push(['--text-on-accent-fill', accentHex(white ? [255, 255, 255] : [0, 0, 0])]);
  return out;
}

(() => {
  if (typeof window === 'undefined' || typeof document === 'undefined') return;
  const root = document.documentElement;
  let current = null;

  /* Arvot <html>:ään tavallisina väreinä, jotta myös canvas näkee ne. Teal luetaan
     tyylitiedostosta vasta kun omat arvot on poistettu. */
  function paint() {
    ACCENT_TOKENS.concat(ACCENT_FILL_TOKENS).forEach((name) => root.style.removeProperty(name));
    if (!current) return;
    const style = getComputedStyle(root);
    const values = accentTokens(current, (name) => style.getPropertyValue(name));
    (values || []).forEach(([name, value]) => root.style.setProperty(name, value));
  }

  /* Kysytään uudestaan kun ikkuna tulee eteen: väri on voinut vaihtua asetuksissa. */
  async function ask() {
    const api = window.pywebview && window.pywebview.api;
    if (!api || typeof api.system_accent !== 'function') return;
    let answer;
    try { answer = await api.system_accent(); } catch { return; }
    const next = accentParse(answer) ? String(answer).trim().toLowerCase() : null;
    if (next === current) return;
    current = next;
    // theme.js:n tapahtuma maalaa tokenit (alla) ja sivu piirtää canvasin niillä.
    document.dispatchEvent(new Event('selkea-theme'));
  }

  document.addEventListener('selkea-theme', paint);
  window.addEventListener('pywebviewready', ask);
  window.addEventListener('focus', ask);
  ask();
})();
