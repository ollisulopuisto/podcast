'use strict';

/* Esikatselusoitin (2026-12-18, ensimmäinen versio): laajan kuvan lähdetiedosto
   ohjelman ajassa, ja toistopää josta alku- ja loppumerkit asetetaan.

   Palvelin (`/api/player`) kertoo laajan kuvan palat aikajanan sekunteina ja
   kunkin palan alun tiedoston ajassa. Aikajanan aika `at` on palassa `seg`
   tiedoston kohdassa `seg.file + (at - seg.start)`, ja toisin päin.
   Aikajanan napsautus siirtää toistopäätä; I ja O (sekä Merkitse alku ja
   Merkitse loppu) asettavat merkin toistopäähän. Napsautus asetti ennen merkin
   suoraan, ja 1 h 37 min ohjelmassa se osui sekuntien päähän (käyttäjä
   2026-12-18).

   Käyttää app.js:n globaaleja: `$`, `T`, `latest`, `previewWindow`,
   `setProgramMark`. */

let playerData = null;     // {track, name, segments}
let playerKey = '';        // edellisen vastauksen tunniste: video ladataan uudestaan vain muuttuessa
let playhead = null;       // aikajanan sekunteina
let currentSeg = null;
let playerMedia = '';
let reverseTimer = null;
let forwardRate = 0;

function playerVideo() { return $('player-video'); }

/* Videon kutsut varovasti: testien vale-DOMissa (ja jos elementti puuttuu)
   metodeja ei ole, eikä soittimen puute saa kaataa sivun näppäimiä. */
function pauseVideo(video) {
  if (video && typeof video.pause === 'function') pauseVideo(video);
}

function playVideo(video) {
  if (!video || typeof video.play !== 'function') return;
  const started = video.play();
  if (started && typeof started.catch === 'function') started.catch(() => {});
}

function nextFrame(fn) {
  if (typeof requestAnimationFrame === 'function') requestAnimationFrame(fn);
  else setTimeout(fn, 16);
}

function segmentAt(at) {
  if (!playerData) return null;
  return playerData.segments.find((seg) => seg.start <= at && at < seg.end) || null;
}

function frameSeconds() {
  const fps = Number((typeof state !== 'undefined' && state && state.fps) || 25);
  return 1 / (fps > 0 ? fps : 25);
}

function programSpan() {
  const full = latest && latest.program;
  if (!full) return null;
  return [full.start, full.start + full.duration];
}

function formatPlayhead(at) {
  const span = programSpan();
  const rel = Math.max(0, at - (span ? span[0] : 0));
  const h = Math.floor(rel / 3600);
  const m = Math.floor((rel % 3600) / 60);
  const s = (rel % 60).toFixed(2).padStart(5, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

/* Toistopään viiva aikajanan päällä: sama näkymäikkuna kuin alue-merkeillä. */
function renderPlayhead() {
  const line = $('playhead');
  const full = latest && latest.program;
  if (!line || !full || playhead == null) { if (line) line.classList.add('hidden'); return; }
  const viewStart = latest.preview && latest.preview.view_start != null
    ? latest.preview.view_start : (previewWindow ? previewWindow[0] : full.start);
  const viewEnd = latest.preview && latest.preview.view_end != null
    ? latest.preview.view_end : (previewWindow ? previewWindow[1] : full.end);
  const pos = (playhead - viewStart) / Math.max(0.001, viewEnd - viewStart);
  line.classList.toggle('hidden', pos < 0 || pos > 1);
  line.style.left = `${pos * 100}%`;
  $('player-time').textContent = formatPlayhead(playhead);
}

function showGap(gap) {
  $('player').classList.toggle('is-gap', gap);
}

function seekPlayer(at) {
  const span = programSpan();
  if (span) at = Math.max(span[0], Math.min(at, span[1]));
  playhead = at;
  renderPlayhead();
  if (!playerData) return;
  const video = playerVideo();
  const seg = segmentAt(at);
  currentSeg = seg;
  if (!seg) { pauseVideo(video); showGap(true); return; }
  showGap(false);
  const target = seg.file + (at - seg.start);
  if (playerMedia !== seg.media) {
    playerMedia = seg.media;
    video.src = `/api/player/media/${encodeURIComponent(seg.media)}`;
  }
  if (video.readyState >= 1) video.currentTime = target;
  else video.addEventListener('loadedmetadata', () => { video.currentTime = target; }, { once: true });
}

/* Toistossa toistopää seuraa videota; palan lopussa jatketaan seuraavaan. */
function followVideo() {
  const video = playerVideo();
  const seg = currentSeg;
  if (!seg) return;
  const at = seg.start + (video.currentTime - seg.file);
  if (at >= seg.end - 1e-3) {
    const playing = !video.paused;
    seekPlayer(seg.end);
    if (playing && currentSeg) playVideo(video);
    return;
  }
  playhead = at;
  renderPlayhead();
}

function tick() {
  const video = playerVideo();
  followVideo();
  if (!video.paused) nextFrame(tick);
}

function stopReverse() {
  if (reverseTimer) { clearInterval(reverseTimer); reverseTimer = null; }
}

function togglePlay() {
  const video = playerVideo();
  stopReverse();
  if (!playerData) return;
  if (playhead == null) seekPlayer(programSpan() ? programSpan()[0] : playerData.segments[0].start);
  if (video.paused) {
    video.playbackRate = 1;
    forwardRate = 1;
    playVideo(video);
  } else {
    pauseVideo(video);
    forwardRate = 0;
  }
}

/* J/K/L: L toistaa (painettuna uudestaan 2× ja 4×), K pysäyttää, J kelaa
   taaksepäin (2 s sekunnissa). WebKit ei toista taaksepäin, joten J siirtää
   toistopäätä ajastimella. */
function shuttle(direction) {
  const video = playerVideo();
  if (!playerData) return;
  if (playhead == null) seekPlayer(programSpan() ? programSpan()[0] : playerData.segments[0].start);
  if (direction === 0) { stopReverse(); pauseVideo(video); forwardRate = 0; return; }
  if (direction > 0) {
    stopReverse();
    forwardRate = forwardRate >= 1 ? Math.min(4, forwardRate * 2) : 1;
    video.playbackRate = forwardRate;
    playVideo(video);
    return;
  }
  pauseVideo(video);
  forwardRate = 0;
  if (reverseTimer) return;
  reverseTimer = setInterval(() => {
    const span = programSpan();
    if (playhead == null || (span && playhead <= span[0])) { stopReverse(); return; }
    seekPlayer(playhead - 0.2);
  }, 100);
}

function stepFrames(n) {
  stopReverse();
  pauseVideo(playerVideo());
  if (playhead != null) seekPlayer(playhead + n * frameSeconds());
}

function stepSeconds(n) {
  stopReverse();
  if (playhead != null) seekPlayer(playhead + n);
}

/* Merkki toistopäähän. Ilman toistopäätä ei ole kohtaa: kehotetaan
   napsauttamaan aikajanaa ensin. */
function markAtPlayhead(which) {
  if (playhead == null) {
    $('player-note').textContent = T('player.clickFirst');
    return;
  }
  setProgramMark(which, playhead);
}

async function refreshPlayer() {
  let data = null;
  let detail = '';
  try {
    const response = await fetch('/api/player');
    const body = await response.json().catch(() => ({}));
    if (response.ok) data = body; else detail = body.detail || '';
  } catch (err) {
    detail = String(err && err.message || err);
  }
  const key = data ? JSON.stringify(data) : '';
  $('player').classList.toggle('is-empty', !data);
  $('player-note').textContent = data ? data.name : detail;
  if (key === playerKey) return;
  playerKey = key;
  playerData = data;
  playerMedia = '';
  const video = playerVideo();
  if (!data) {
    pauseVideo(video);
    video.removeAttribute('src');
    if (typeof video.load === 'function') video.load();
    return;
  }
  const span = programSpan();
  seekPlayer(playhead != null ? playhead : (span ? span[0] : data.segments[0].start));
}

(function wirePlayer() {
  const video = playerVideo();
  if (!video) return;
  video.addEventListener('play', () => nextFrame(tick));
  video.addEventListener('pause', followVideo);
  video.addEventListener('seeked', () => { if (video.paused) followVideo(); });
  $('player-play').addEventListener('click', togglePlay);
  video.addEventListener('click', togglePlay);
})();
