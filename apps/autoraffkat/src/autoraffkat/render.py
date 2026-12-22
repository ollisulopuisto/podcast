"""Renderöinti: vienti videotiedostoksi ilman Final Cutia.

Käyttäjän työnkulku (2026-09-25): koko jakso pystyvideona, josta erillinen
sovellus poimii lupaavat kohdat shortseiksi ja ne leikataan tästä
tiedostosta — Final Cutia ei tarvitse avata uudestaan. Final Cut jää sitä
varten kun leikkausta muokataan käsin, joten tämän on näytettävä samalta
kuin Final Cutin vienti samasta XML:stä.

Siksi päätöksiä ei tehdä täällä uudestaan. XML:n kirjoittaja antaa
jokaisesta kuvasta ``Shot``in — kameratiedosto, kohta tiedostossa, skaala
ja sijainti, täsmälleen ne luvut jotka se kirjoittaa XML:ään — ja tämä
moduuli piirtää ne ffmpegillä. Ääni summataan samoista käsitellyistä
tiedostoista samoilla vaimennus- ja panorointikäyrillä kuin viennissä.

Geometria on Final Cutin: kuva skaalataan projektin keskipisteen ympäri
(täyttö × skaala) ja siirretään sitten, sijainti prosentteina projektin
korkeudesta, y ylöspäin. Johdettu ``reframe.py``ssä ja varmistettu käyttäjän
omasta pystypohjasta.
"""

from __future__ import annotations

import itertools
import subprocess
from dataclasses import dataclass
from itertools import pairwise


@dataclass
class Shot:
    """Yksi kuva ohjelmassa, ohjelman ruutuina ``[start, end)``.

    ``path`` tyhjä on musta (osien välinen aukko). ``lane`` 1 on reaktiokuva
    joka peittää alla olevan kuvan kestonsa ajan.
    """

    start: int
    end: int
    path: str = ""
    file_start: float = 0.0     # sekuntia tiedoston alusta
    width: int = 0
    height: int = 0
    scale0: float = 1.0         # skaala kuvan alussa (täytön tai sovituksen päälle)
    scale1: float = 1.0         # ja lopussa; eri kuin scale0 = mikroliike
    pos_x: float = 0.0          # Final Cutin yksiköissä: % projektin korkeudesta
    pos_y: float = 0.0
    fill: bool = False          # Spatial Conform «Fill» (pystyvienti), muuten «Fit»
    lane: int = 0
    # Vaakasuora rajaus prosentteina lähteen leveydestä, molemmilta puolilta.
    # Vara-neliöpino (lähteen koko tuntematon): 21.875 % per puoli, jolloin jäljelle jää 1080×1080 natiivi-
    # skaalassa. Sama luku kuin ``finalcut/write.py:SQUARE_CROP``.
    crop: float = 0.0
    # Pinon toinen puolikas samalla ajalla. ``flatten`` asettaa sen kun
    # neliöreaktio (lane 1) tulee neliöpohjan päälle: kumpikin on ruudulla,
    # kumpaakaan ei peitetä. Vain ``path``, ``file_start``, mitat, ``pos_y``
    # ja ``crop`` luetaan; ``start``/``end`` ovat pinon omat.
    partner: "Shot | None" = None
    # Asettelun paneeli ``(x, y, leveys, korkeus)`` projektin pikseleinä: kuva
    # täytetään siihen eikä koko ruutuun, ja ``video_filter`` lasketaan
    # paneelin mitoilla. ``None`` on koko ruutu.
    panel: "tuple[int, int, int, int] | None" = None
    # Gallerian muut paneelit (``gallery.py``): jokainen omana kuvanaan omassa
    # paneelissaan samalla ajalla. Luetaan kuten ``partner``.
    extras: "tuple[Shot, ...]" = ()
    # Gallerian taustakuva (``layout.Stage``): still joka täyttää ruudun
    # paneelien alla. Tyhjä = musta.
    backdrop: str = ""


def base_factor(shot: Shot, pw: int, ph: int) -> float:
    """Lähteen kerroin projektiin ennen skaalaa: täyttö tai sovitus.

    Rajattu neliö (``crop``) on natiivikokoinen: Final Cutin konformi
    ``none``. Sovitus kutistaisi 1920×1080-lähteen 0,5625-kertaiseksi ja
    pino jäisi pieneksi.
    """
    if not shot.width or not shot.height:
        return 1.0
    if shot.crop:
        return 1.0
    fits = (pw / shot.width, ph / shot.height)
    return max(fits) if shot.fill else min(fits)


def window(shot: Shot, pw: int, ph: int, scale: float) -> tuple[float, float, float, float]:
    """Skaalatun kuvan koko ja rajausikkunan vasen yläkulma siinä.

    Palauttaa ``(leveys, korkeus, x, y)`` pikseleinä: kuva skaalataan
    kertoimella ``täyttö × scale`` ja siitä rajataan projektin kokoinen
    ikkuna. Final Cut skaalaa keskipisteen ympäri ja siirtää sitten:
    sijainti ``pos_x`` siirtää kuvaa oikealle, joten ikkuna liikkuu
    vasemmalle; ``pos_y`` ylös, joten ikkuna liikkuu alas.
    """
    factor = base_factor(shot, pw, ph) * scale
    width, height = shot.width * factor, shot.height * factor
    unit = ph / 100.0
    x = width / 2 - pw / 2 - shot.pos_x * unit
    y = height / 2 - ph / 2 + shot.pos_y * unit
    return width, height, x, y


# ------------------------------------------------------------------ kuva

from fractions import Fraction  # noqa: E402  (yllä olevat ovat puhdasta dataa)


def _even(value: float) -> int:
    return max(2, int(round(value / 2)) * 2)


def _source_window(shot: Shot, pw: int, ph: int, scale: float) -> tuple[float, float, float, float]:
    """Rajausikkuna lähteen pikseleinä: ``(x, y, leveys, korkeus)``."""
    k = base_factor(shot, pw, ph) * scale
    width, height = shot.width * k, shot.height * k
    unit = ph / 100.0
    x = min(max(width / 2 - pw / 2 - shot.pos_x * unit, 0), width - pw)
    y = min(max(height / 2 - ph / 2 + shot.pos_y * unit, 0), height - ph)
    return x / k, y / k, pw / k, ph / k


def video_filter(shot: Shot, pw: int, ph: int, frames: int, fps: str) -> str:
    """ffmpeg-suodin yhdelle kuvalle: skaalaus ja rajaus Final Cutin tapaan.

    **Rajaus ensin lähteestä, skaalaus vasta sitten.** Ensimmäinen versio
    skaalasi koko kuvan täyttöön (3413×1920, zoomissa ~3750×2110) ja rajasi
    siitä 1080×1920 — nelinkertainen skaalaustyö, ja koko jakson renderöinti
    kulki reaaliajassa (video files, 46 min jakso ~40 min). Nyt lähteestä
    rajataan kokonaislukuikkuna joka kattaa tarvittavan alueen, skaalataan
    se, ja lopullinen rajaus on muutaman pikselin tarkennus.

    Mikroliike (``scale0 != scale1``): lähteestä rajataan alkuzoomin ja
    loppuzoomin ikkunoiden yhdiste — ikkuna liikkuu zoomin mukana
    yksisuuntaisesti, joten yhdiste kattaa välin. ``perspective`` lukee
    tästä ikkunasta jokaisen ruudun lähdealueen alipikselitarkasti, ja
    kiinteä skaalaus muuttaa sen projektin kokoiseksi. Animoitu skaalaus
    ja erillinen kokonaislukurajaus askeltivat eri tahtiin ja huojuttivat
    kuvaa (synteettisen 125 ruudun viivatestin rms 0,60 px).
    Sovitus joka jää projektia pienemmäksi (ei pystyviennissä) käyttää
    vanhaa polkua: skaalaus, mustat reunat, rajaus.
    """
    factor = base_factor(shot, pw, ph)
    parts = [f"fps={fps}"]
    small = min(shot.scale0, shot.scale1)
    if shot.width * factor * small < pw or shot.height * factor * small < ph:
        return _padded_filter(shot, pw, ph, fps)
    windows = [_source_window(shot, pw, ph, shot.scale0),
               _source_window(shot, pw, ph, shot.scale1)]
    left = max(0, int(min(w[0] for w in windows)))
    top = max(0, int(min(w[1] for w in windows)))
    right = min(shot.width, int(-(-max(w[0] + w[2] for w in windows) // 1)) + 1)
    bottom = min(shot.height, int(-(-max(w[1] + w[3] for w in windows) // 1)) + 1)
    cw, ch = right - left, bottom - top
    parts.append(f"crop=w={cw}:h={ch}:x={left}:y={top}")
    unit = ph / 100.0
    px, py = shot.pos_x * unit, shot.pos_y * unit
    if abs(shot.scale1 - shot.scale0) < 1e-9:
        k = factor * shot.scale0
        sw, sh = _even(cw * k), _even(ch * k)
        x0, y0, _w, _h = windows[0]
        dx = min(max((x0 - left) * sw / cw, 0), sw - pw)
        dy = min(max((y0 - top) * sh / ch, 0), sh - ph)
        parts.append(f"scale={sw}:{sh}:flags=lanczos")
        parts.append(f"crop=w={pw}:h={ph}:x={dx:.3f}:y={dy:.3f}")
    else:
        step = (shot.scale1 - shot.scale0) / max(1, frames - 1)
        k = f"(({shot.scale0}+{step}*clip(in,0,{frames - 1}))*{factor})"
        # Rajaus ja skaala samassa alipikselimuunnoksessa: erilliset
        # kokonaislukupyöristykset saivat hitaan puskun huojumaan.
        wx = (f"(clip({shot.width}*{k}/2-{pw}/2-({px}),0,{shot.width}*{k}-{pw})"
              f"/{k}-{left})")
        wy = (f"(clip({shot.height}*{k}/2-{ph}/2+({py}),0,{shot.height}*{k}-{ph})"
              f"/{k}-{top})")
        right_x = f"({wx}+{pw}/{k})"
        bottom_y = f"({wy}+{ph}/{k})"
        parts[-1] += ":exact=1"
        # Täysi kromaresoluutio pitää myös parittoman lähdeikkunan ja
        # sen alipikseliliikkeen samassa koordinaatistossa kaikilla tasoilla.
        parts.insert(1, "format=yuv444p")
        parts.append(f"perspective=x0='{wx}':y0='{wy}'"
                     f":x1='{right_x}':y1='{wy}':x2='{wx}':y2='{bottom_y}'"
                     f":x3='{right_x}':y3='{bottom_y}'"
                     ":sense=source:eval=frame:interpolation=linear")
        parts.append(f"scale={pw}:{ph}:flags=lanczos")
    parts += ["setsar=1", "format=yuv420p"]
    return ",".join(parts)


def _padded_filter(shot: Shot, pw: int, ph: int, fps: str) -> str:
    """Sovitus joka jää projektia pienemmäksi: skaalaus, mustat reunat keskelle.

    Ei pystyviennissä (täyttö peittää aina) eikä vaakaviennissä (lähde on
    projektin kokoinen ja skaala vähintään 1), joten polku on varaventtiili:
    skaala on kuvan alun, eikä sijaintia sovelleta mustan reunan päälle.
    """
    factor = base_factor(shot, pw, ph) * shot.scale0
    sw = min(_even(shot.width * factor), pw)
    sh = min(_even(shot.height * factor), ph)
    return ",".join([
        f"fps={fps}", f"scale={sw}:{sh}:flags=lanczos",
        f"pad=w={pw}:h={ph}:x=(ow-iw)/2:y=(oh-ih)/2",
        "setsar=1", "format=yuv420p",
    ])


def _fps(frame_duration: Fraction) -> str:
    rate = 1 / Fraction(frame_duration)
    return f"{rate.numerator}/{rate.denominator}"


def flatten(shots: list[Shot], frame_duration: Fraction) -> list[Shot]:
    """Reaktiokuvat (lane 1) peittävät alla olevan: yksi kuvien jono.

    Peitetty kuva pilkotaan, ja pala jatkuu tiedostossa siitä kohdasta johon
    peitto päättyi; mikroliikkeen skaala interpoloidaan palan rajoille.

    **Pino ei peitä.** Kun reaktio on rajattu neliö (``crop``) ja sen alla
    oleva kuva myös, ne ovat saman ruudun kaksi puoliskoa: reaktion palalle
    jää alla oleva kuva ``partner``ina eikä sitä katkaista pois.

    **Paneelit** (``Shot.panel``): reaktio vaihtaa vain oman paneelinsa
    kuvan. Sen laaja on sen oma ``partner``, ja pala kantaa sen mukanaan
    sellaisenaan, joten peitto ei koskaan pyyhi ylhäällä olevaa laajaa.
    """
    base = sorted((s for s in shots if s.lane == 0), key=lambda s: s.start)
    over = sorted((s for s in shots if s.lane != 0), key=lambda s: s.start)
    seconds = float(frame_duration)

    def piece(shot: Shot, a: int, b: int) -> Shot:
        span = max(1, shot.end - shot.start - 1)
        at = lambda k: shot.scale0 + (shot.scale1 - shot.scale0) * (k - shot.start) / span  # noqa: E731
        # Paneelin kumppani leikataan samasta kohdasta: laaja jatkuu
        # tiedostossa siitä mihin pala jää.
        partner = piece(shot.partner, a, b) if shot.partner is not None else None
        return Shot(a, b, shot.path, shot.file_start + (a - shot.start) * seconds,
                    shot.width, shot.height, at(a), at(b - 1) if b - a > 1 else at(a),
                    shot.pos_x, shot.pos_y, shot.fill, shot.lane, shot.crop,
                    partner, shot.panel, tuple(piece(x, a, b) for x in shot.extras),
                    shot.backdrop)

    out: list[Shot] = []
    for shot in base:
        covers = [c for c in over if c.end > shot.start and c.start < shot.end]
        if not covers:
            out.append(piece(shot, shot.start, shot.end))
            continue
        # Peitot ratkaistaan lane-prioriteetilla: suurempi lane näkyy
        # päällimmäisenä kuten FCPXML:ssä (esim. tekstikortti lanella 3
        # reaktiokuvan yläpuolella). Pilkonta jokaisen peiton rajalla,
        # joten päällimmäinen on yksiselitteinen joka atomivälillä.
        # Saman lanen peitoista aikaisemmin alkava voittaa, kuten ennenkin.
        bounds = sorted(
            {shot.start, shot.end}
            | {max(c.start, shot.start) for c in covers}
            | {min(c.end, shot.end) for c in covers}
        )
        atoms: list[list] = []
        for a, b in itertools.pairwise(bounds):
            best = None
            for c in covers:
                if (c.start < b and c.end > a
                        and (best is None or c.lane > best.lane
                             or (c.lane == best.lane and c.start < best.start))):
                    best = c
            if atoms and atoms[-1][2] is best and atoms[-1][1] == a:
                atoms[-1][1] = b
            else:
                atoms.append([a, b, best])
        for a, b, cover in atoms:
            if cover is None:
                out.append(piece(shot, a, b))
                continue
            top = piece(cover, a, b)
            # Pino: kumpikin puolikas on ruudulla. Samalla paneelilla
            # (asettelun alapaneeli) reaktio korvaa pohjan.
            stacked = (cover.panel is not None and shot.panel is not None
                       and cover.panel != shot.panel)
            if (cover.crop and shot.crop) or stacked:
                top.partner = piece(shot, a, b)
            out.append(top)
    return [s for s in out if s.end > s.start]


@dataclass
class Overlay:
    """Päällekuva ohjelman ruutuina ``[start, end)``: kuva tai video (insertti).

    Ei ole ``Shot``: ``flatten`` korvaisi sillä alla olevan kuvan, päällekuva
    sen sijaan sekoitetaan alla olevan päälle (alfa mukana). Kulkee omana
    listanaan, jota ``flatten`` ei näe. Häivytykset ovat ruutuja kuvan
    alussa ja lopussa; 0 on kova leikkaus.
    """

    start: int
    end: int
    path: str
    still: bool = True
    fade_in: int = 0
    fade_out: int = 0


def slice_shot(shot: Shot, a: int, b: int, seconds: float) -> Shot:
    """Kuvan pala ruuduilta ``[a, b)``: tiedostokohta ja mikroliikkeen skaala jatkuvat."""
    span = max(1, shot.end - shot.start - 1)

    def at(k: int) -> float:
        return shot.scale0 + (shot.scale1 - shot.scale0) * (k - shot.start) / span

    return Shot(a, b, shot.path, shot.file_start + (a - shot.start) * seconds,
                shot.width, shot.height, at(a), at(b - 1) if b - a > 1 else at(a),
                shot.pos_x, shot.pos_y, shot.fill, shot.lane, shot.crop,
                shot.partner, shot.panel,
                tuple(slice_shot(x, a, b, seconds) for x in shot.extras),
                shot.backdrop)


def split_for_overlays(shots: list[Shot], overlays: list[Overlay],
                       frame_duration: Fraction) -> list[tuple[Shot, "Overlay | None"]]:
    """Tasoitetut kuvat jaetaan päällekuvien rajoilta: ``(pala, päällekuva | None)``.

    Vain pala jonka päällä päällekuva on, saa ylimääräisen purun. Paneeli- ja
    neliöpinopalat eivät ota päällekuvia (V1 on vain vaakaa).
    """
    seconds = float(frame_duration)
    out: list[tuple[Shot, Overlay | None]] = []
    for shot in shots:
        hits = [o for o in overlays if o.end > shot.start and o.start < shot.end]
        if not hits or shot.panel is not None or shot.crop:
            out.append((shot, None))
            continue
        points = {shot.start, shot.end}
        for o in hits:
            points |= {min(max(o.start, shot.start), shot.end),
                       min(max(o.end, shot.start), shot.end)}
        edges = sorted(points)
        for a, b in pairwise(edges):
            over = next((o for o in hits if o.start <= a and o.end >= b), None)
            whole = (a, b) == (shot.start, shot.end)
            out.append((shot if whole else slice_shot(shot, a, b, seconds), over))
    return out


def _ffmpeg() -> str:
    from speechmix.binaries import get_binary_path

    return get_binary_path("ffmpeg")


class Stopped(Exception):
    """Renderöinti pysäytettiin käyttöliittymästä."""


# Koodain. VideoToolbox (Applen laitteistokoodain) kun se toimii, muuten
# x264. Mitattuna 60 s:n 1080p-kuvalla pystyyn (skaalaus 3414×1920, rajaus):
# x264 veryfast 5,0 s ja 30,6 s suoritinaikaa, VideoToolbox 4,4 s ja 14,9 s,
# laitteistopurku lisäksi 6,1 s ja 12,0 s. Kello liikkuu vähän, koska
# skaalaus on hitain osa, mutta suoritin puolittuu, ja kuvia koodataan
# kolme rinnakkain; laitteistopurku oli hitaampi, joten purku jää
# ohjelmalliseksi. 8 Mb/s on pystyvedokselle väljä.
VIDEOTOOLBOX = ["-c:v", "h264_videotoolbox", "-b:v", "8M", "-allow_sw", "0"]
X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
_ENCODER: tuple[str, list[str]] | None = None


def _trial(args: list[str]) -> bool:
    """Koodaako tämä kone yhden ruudun näillä asetuksilla."""
    done = subprocess.run(
        [_ffmpeg(), "-nostdin", "-v", "error", "-f", "lavfi",
         "-i", "color=black:s=1080x1920:r=25", "-frames:v", "1", *args,
         "-f", "null", "-"],
        capture_output=True, stdin=subprocess.DEVNULL, check=False)
    return done.returncode == 0


def encoder() -> tuple[str, list[str]]:
    """``(nimi, ffmpeg-argumentit)``: laitteisto jos se toimii, kerran kysyttynä.

    Kokeillaan eikä päätellä: koodain voi olla ffmpegin listalla mutta
    puuttua koneesta (virtuaalikone, GitHubin ajurit), ja silloin ensimmäinen
    kuva kaatuisi keskellä ajoa.
    """
    global _ENCODER
    if _ENCODER is None:
        _ENCODER = (("h264_videotoolbox", VIDEOTOOLBOX) if _trial(VIDEOTOOLBOX)
                    else ("libx264", X264))
    return _ENCODER


class ProcessError(subprocess.CalledProcessError):
    """Komentoriviohjelman virhe, jonka viesti kertoo ohjelman oman selityksen.

    Pelkkä «returned non-zero exit status 228» ei kerro mitä tehdä, mutta
    ohjelma kirjoittaa syyn yleensä stderrään — «No space left on device»
    kun levy täyttyy. Käyttöliittymä näyttää vain ``str(virhe)``, joten
    stderr-teksti kuuluu viestiin itseensä.
    """

    def __init__(self, returncode, command, stderr=None):
        super().__init__(returncode, command, stderr=stderr)
        if isinstance(stderr, bytes):
            self.detail = stderr.decode("utf-8", "replace").strip()
        else:
            self.detail = str(stderr or "").strip()

    def __str__(self):
        base = super().__str__()
        return f"{base}: {self.detail}" if self.detail else base


def _run(command: list[str], stop=None) -> None:
    """ffmpeg, joka lopetetaan heti kun ``stop`` asetetaan."""
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    while True:
        try:
            _out, err = child.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            if stop is not None and stop.is_set():
                child.kill()
                child.communicate()
                raise Stopped() from None
    if child.returncode != 0:
        raise ProcessError(child.returncode, command, stderr=err)


#: Julkaisun todellisen huipun raja. 256k AAC nostaa masteroidun
#: -1,5 dBTP:n yli (mitattu +0,3 dBTP RX:llä 2026-11), koska pakkausvirhe
#: osuu näytteiden väliin. Koodauksen jälkeen huippu mitataan, ja liian
#: kuuma raita koodataan uudestaan niin paljon hiljaisempaa että raja pitää.
AAC_TRUE_PEAK_DB = -1.0
AAC_PEAK_MARGIN_DB = 0.1


def measure_true_peak(path: str) -> float | None:
    """Tiedoston todellinen huippu dBTP:nä, ffmpeg:n ebur128-mittauksella.

    ``None`` kun mittausta ei saada: ääntä ei jätetä tekemättä sen takia
    että ylimääräinen mittaus epäonnistuu.
    """
    done = subprocess.run(
        [_ffmpeg(), "-nostdin", "-v", "info", "-i", str(path),
         "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, stdin=subprocess.DEVNULL, check=False)
    if done.returncode != 0:
        return None
    text = done.stderr.decode("utf-8", "replace").split("True peak:")[-1]
    peaks = []
    for line in text.splitlines():
        if "Peak:" in line and "dBFS" in line:
            try:
                peaks.append(float(line.split("Peak:")[1].split("dBFS")[0]))
            except ValueError:
                return None
    return max(peaks) if peaks else None


def encode_audio(wav: str, aac: str, stop=None) -> float | None:
    """Ääniraita AAC:ksi julkaisun huippurajan sisällä.

    Palauttaa mitatun huipun, jotta kutsuja voi kirjata mahdollisen
    pudotuksen. Koodaus tehdään aina lähteestä eikä edellisestä AAC:stä,
    joten uudelleenkoodaus ei kasaa pakkausvirhettä.
    """
    command = [_ffmpeg(), "-nostdin", "-v", "error", "-y", "-i", wav,
               "-c:a", "aac", "-b:a", "256k"]
    _run([*command, aac], stop)
    peak = measure_true_peak(aac)
    if peak is not None and peak > AAC_TRUE_PEAK_DB:
        trim = round(peak - AAC_TRUE_PEAK_DB + AAC_PEAK_MARGIN_DB, 2)
        _run([*command, "-af", f"volume=-{trim}dB", aac], stop)
    return peak


def _tile_geometry(tile: Shot, pw: int, ph: int) -> tuple[int, int, int, int]:
    """Neliön rajaus ja paikka: ``(leveys, vasen reuna lähteessä, x, y)``.

    Leveys on lähteen leveys miinus ``crop`` % kummaltakin puolelta; kuva on
    natiivikokoinen ja sen keskipiste on projektin keskellä siirrettynä
    ``pos_x``/``pos_y``:llä (Final Cutin yksiköt, y ylöspäin). Ulos ruudusta
    jäävä osa leikkautuu, kuten Final Cutissa.
    """
    unit = ph / 100.0
    width = int(round(tile.width * (1 - 2 * tile.crop / 100)))
    left = (tile.width - width) // 2
    x = int(round((pw - width) / 2 + tile.pos_x * unit))
    y = int(round((ph - tile.height) / 2 - tile.pos_y * unit))
    return width, left, x, y


def _stack_graph(shot: Shot, pw: int, ph: int, fps: str) -> tuple[list[str], str]:
    """Pino yhtenä suodinverkkona: ``(syötteet, filter_complex)``.

    Musta pohja, jonka päälle kumpikin puolikas rajattuna ja paikalleen.
    Tyhjä puolikas (``path`` puuttuu) jää mustaksi.
    """
    tiles = [t for t in (shot, shot.partner) if t is not None and t.path]
    inputs: list[str] = []
    graph = [f"color=c=black:s={pw}x{ph}:r={fps}[bg0]"]
    last = "bg0"
    for i, tile in enumerate(tiles):
        inputs += ["-ss", f"{tile.file_start:.6f}", "-i", tile.path]
        width, left, x, y = _tile_geometry(tile, pw, ph)
        graph.append(f"[{i}:v]fps={fps},crop=w={width}:h={tile.height}:x={left}:y=0,"
                     f"format=yuv420p[t{i}]")
        graph.append(f"[{last}][t{i}]overlay=x={x}:y={y}[bg{i + 1}]")
        last = f"bg{i + 1}"
    graph.append(f"[{last}]setsar=1,format=yuv420p[out]")
    return inputs, ";".join(graph)


def backdrop_filter(pw: int, ph: int) -> str:
    """Taustakuva ruudun kokoon: täyttö ja keskirajaus (Final Cutin «fill»).

    Väri muunnetaan BT.709:nä kuten HD-video. ffmpegin oletus RGB-kuvalle on
    BT.601, ja sillä brändiväri siirtyisi eri sävyyn kuin Final Cutissa.
    """
    return (f"scale={pw}:{ph}:force_original_aspect_ratio=increase:flags=lanczos"
            f":out_color_matrix=bt709:out_range=tv,crop={pw}:{ph},"
            "setsar=1,format=yuv420p")


def colour_tags(path: str) -> str:
    """``setparams`` joka merkitsee kuvan tiedoston ``path`` väritiedoilla.

    Vain merkintä, arvoihin ei kosketa. Tyhjä polku tai merkitsemätön
    tiedosto on ``unknown``.
    """
    from . import probe

    colour = (probe.info(path).get("video") or {}).get("colour") or {}
    return "setparams=" + ":".join(
        f"{name}={colour.get(name) or 'unknown'}"
        for name in ("range", "colorspace", "color_primaries", "color_trc"))


def _panel_graph(shot: Shot, pw: int, ph: int, fps: str,
                 frames: int) -> tuple[list[str], str]:
    """Asettelun kuva yhtenä suodinverkkona: ``(syötteet, filter_complex)``.

    Jokainen paneeli kulkee samasta ``video_filter``istä kuin koko ruudun
    kuva, mutta paneelin mitoilla, ja päätyy mustalle pohjalle omaan
    paikkaansa. Tyhjä paneeli (``path`` puuttuu) jää mustaksi.
    """
    tiles = [t for t in (shot, shot.partner, *shot.extras)
             if t is not None and t.panel is not None and t.path]
    inputs: list[str] = []
    graph = [f"color=c=black:s={pw}x{ph}:r={fps}[bg0]"]
    last = "bg0"
    if shot.backdrop:
        graph = [f"[{len(tiles)}:v]{backdrop_filter(pw, ph)},"
                 f"{colour_tags('')}[bg0]"]
    for i, tile in enumerate(tiles):
        x, y, w, h = tile.panel
        inputs += ["-ss", f"{tile.file_start:.6f}", "-i", tile.path]
        graph.append(f"[{i}:v]{video_filter(tile, w, h, frames, fps)}[t{i}]")
        graph.append(f"[{last}][t{i}]overlay=x={x}:y={y}[bg{i + 1}]")
        last = f"bg{i + 1}"
    if shot.backdrop:
        inputs += ["-loop", "1", "-framerate", fps, "-i", shot.backdrop]
    # Pala kantaa saman väritiedon kuin saman kameran koko ruudun kuva.
    # Muuten liitetyn tiedoston merkintä vaihtuu kesken ja purku alustuu
    # uudestaan (75 ruudun testissä ruutu 60 ei löytynyt).
    tags = colour_tags(tiles[0].path if tiles else "")
    graph.append(f"[{last}]setsar=1,format=yuv420p,{tags}[out]")
    return inputs, ";".join(graph)


def overlay_graph(shot: Shot, over: Overlay, pw: int, ph: int, fps: str,
                  frame_duration: Fraction) -> tuple[list[str], str]:
    """Pala ja sen päällä oleva päällekuva yhtenä suodinverkkona.

    Päällekuva täyttää ruudun keskirajauksella (Spatial Conform «fill») ja
    sekoitetaan alfa mukana. Häivytys on kuvan omassa ajassa: pala voi alkaa
    kesken häivytyksen, joten ``st`` saa olla negatiivinen. Ulosmeno päättyy
    kuvan viimeiseen ruutuun eikä koskaan leikkauksen yli.
    """
    frames = shot.end - shot.start
    seconds = float(frame_duration)
    if shot.path:
        inputs = ["-ss", f"{shot.file_start:.6f}", "-i", shot.path]
        base = video_filter(shot, pw, ph, frames, fps)
    else:
        inputs = ["-f", "lavfi", "-i", f"color=black:s={pw}x{ph}:r={fps}"]
        base = "format=yuv420p"
    length = f"{frames * seconds:.6f}"
    if over.still:
        inputs += ["-loop", "1", "-framerate", fps, "-t", length, "-i", over.path]
    else:
        offset = (shot.start - over.start) * seconds
        inputs += ["-ss", f"{offset:.6f}", "-t", length, "-i", over.path]
    chain = [f"fps={fps}", f"scale={pw}:{ph}:force_original_aspect_ratio=increase",
             f"crop={pw}:{ph}", "setsar=1", "format=yuva420p"]
    # Häivytys lasketaan päällekuvan omalla ajalla: pala voi alkaa kesken
    # häivytyksen, ja ``fade`` hylkää negatiivisen ``st``in (löydös
    # FIND-podcast-288-1). Siirretään siis aika eteenpäin palan alun
    # etäisyydellä päällekuvan alusta, häivytetään, ja siirretään takaisin.
    shift = (shot.start - over.start) * seconds
    if shift > 0 and (over.fade_in > 0 or over.fade_out > 0):
        chain.append(f"setpts=PTS+{shift:.6f}/TB")
    if over.fade_in > 0 and shot.start < over.start + over.fade_in:
        chain.append(f"fade=t=in:st=0:d={over.fade_in * seconds:.6f}:alpha=1")
    if over.fade_out > 0 and shot.end > over.end - over.fade_out:
        start = (over.end - over.fade_out - over.start) * seconds
        chain.append(f"fade=t=out:st={start:.6f}:d={over.fade_out * seconds:.6f}:alpha=1")
    if shift > 0 and (over.fade_in > 0 or over.fade_out > 0):
        chain.append(f"setpts=PTS-{shift:.6f}/TB")
    chain.append("setpts=PTS-STARTPTS")
    graph = [f"[0:v]{base}[b]", f"[1:v]{','.join(chain)}[o]",
             "[b][o]overlay=0:0:eof_action=pass:format=auto,setsar=1,format=yuv420p[out]"]
    return inputs, ";".join(graph)


def _encode(shot: Shot, pw: int, ph: int, fps: str, target: str, stop=None,
            over: "Overlay | None" = None, frame_duration: Fraction | None = None) -> None:
    frames = shot.end - shot.start
    if over is not None:
        inputs, graph = overlay_graph(shot, over, pw, ph, fps, frame_duration)
        _run([_ffmpeg(), "-nostdin", "-v", "error", "-y", *inputs,
              "-filter_complex", graph, "-map", "[out]", "-frames:v", str(frames),
              "-an", *encoder()[1], "-r", fps, "-f", "mpegts", target], stop)
        return
    if shot.panel is not None:
        inputs, graph = _panel_graph(shot, pw, ph, fps, frames)
        _run([_ffmpeg(), "-nostdin", "-v", "error", "-y", *inputs,
              "-filter_complex", graph, "-map", "[out]", "-frames:v", str(frames),
              "-an", *encoder()[1], "-r", fps, "-f", "mpegts", target], stop)
        return
    if shot.crop and (shot.partner is not None or shot.path):
        inputs, graph = _stack_graph(shot, pw, ph, fps)
        _run([_ffmpeg(), "-nostdin", "-v", "error", "-y", *inputs,
              "-filter_complex", graph, "-map", "[out]", "-frames:v", str(frames),
              "-an", *encoder()[1], "-r", fps, "-f", "mpegts", target], stop)
        return
    if shot.path:
        inputs = ["-ss", f"{shot.file_start:.6f}", "-i", shot.path,
                  "-vf", video_filter(shot, pw, ph, frames, fps)]
    else:
        inputs = ["-f", "lavfi", "-i", f"color=black:s={pw}x{ph}:r={fps}",
                  "-vf", "format=yuv420p"]
    _run([_ffmpeg(), "-nostdin", "-v", "error", "-y", *inputs, "-frames:v", str(frames),
          "-an", *encoder()[1], "-r", fps, "-f", "mpegts", target], stop)


# ffmpeg 9.1 ei tunnistanut TS-tiedostoa jossa oli 5–10 pakettia (VideoToolbox,
# 2–5 ruutua paikallaan olevaa kuvaa), ja liitos loppui siihen palaan; 4 ja 11
# pakettia luettiin. 64 on reilu vara, 12 kt palaa kohden.
MIN_TS_PACKETS = 64
_TS_NULL = b"\x47\x1f\xff\x10" + b"\xff" * 184


def _pad_ts(path: str) -> None:
    """Täyttää lyhyen palan tyhjillä TS-paketeilla, jotka purkaja ohittaa."""
    import os

    missing = MIN_TS_PACKETS - os.path.getsize(path) // len(_TS_NULL)
    if missing > 0:
        with open(path, "ab") as handle:
            handle.write(_TS_NULL * missing)


def draw_parts(shots: list[Shot], pw: int, ph: int, frame_duration: Fraction,
               _total_frames: int, work: str, progress=None, workers: int = 3,
               stop=None, overlays: "list[Overlay] | None" = None) -> list[str]:
    """Kuvat paloiksi hakemistoon ``work``: jokainen kuva omaksi palakseen.

    ``_total_frames`` on yhteisen rajapinnan vuoksi (AVFoundation tarvitsee
    sen); täällä kesto tulee kuvista ja ``join`` rajaa sen.

    Kuva kerrallaan eikä yhtenä suodinverkkona: satojen kuvien verkko on
    hauras ja yksi virhe kaataa kaiken. Palat koodataan samoilla asetuksilla,
    joten liitos (``join``) on pelkkä kopio. Ruutumäärät tulevat kuvista,
    joten kesto on täsmälleen ohjelman kesto.
    """
    import os
    from concurrent.futures import ThreadPoolExecutor

    flat = split_for_overlays(flatten(shots, frame_duration), overlays or [],
                              frame_duration)
    fps = _fps(frame_duration)
    names = [os.path.join(work, f"{i:05d}.ts") for i in range(len(flat))]
    done = [0]

    def one(index: int) -> None:
        if stop is not None and stop.is_set():
            raise Stopped()
        piece, over = flat[index]
        _encode(piece, pw, ph, fps, names[index], stop, over, frame_duration)
        _pad_ts(names[index])
        done[0] += 1
        if progress is not None:
            progress(done[0] / max(1, len(flat)))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, range(len(flat))))
    return names


def join(parts: list[str], total_frames: int, out_path: str, stop=None,
         audio: str | None = None) -> None:
    """Palat peräkkäin ja ääni mukaan yhdellä kopiolla, koodaamatta.

    Ilman ``+faststart``ia: se kirjoittaa koko tiedoston vielä kerran
    siirtääkseen hakemiston alkuun, mitä tarvitaan vain verkkotoistoon —
    renderöinti menee paikalliselle leikkeenpoimijalle.
    """
    import os

    listing = os.path.join(os.path.dirname(parts[0]), "list.txt")
    with open(listing, "w", encoding="utf-8") as handle:
        handle.writelines(f"file '{name}'\n" for name in parts)
    command = [_ffmpeg(), "-nostdin", "-v", "error", "-y",
               "-f", "concat", "-safe", "0", "-i", listing]
    if audio:
        command += ["-i", audio, "-map", "0:v:0", "-map", "1:a:0"]
    _run([*command, "-frames:v", str(total_frames), "-c", "copy", out_path], stop)


def render_video(shots: list[Shot], pw: int, ph: int, frame_duration: Fraction,
                 total_frames: int, out_path: str, progress=None, workers: int = 3,
                 stop=None) -> None:
    """Kuvat videoksi ``out_path``iin: ``draw_parts`` ja ``join``."""
    import shutil
    import tempfile

    work = tempfile.mkdtemp(prefix="autoraffkat-render-")
    try:
        parts = draw_parts(shots, pw, ph, frame_duration, total_frames, work,
                           progress, workers, stop)
        join(parts, total_frames, out_path, stop)
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ------------------------------------------------------------------ ääni

# Äänilähde ja summa ovat kirjastossa (``speechmix.stems``): automixer
# kirjoittaa koko jakson samalla summalla ilman että se on muistissa.
from speechmix.stems import Source as AudioSource  # noqa: E402
from speechmix.stems import pan_gains as _pan_gains  # noqa: E402,F401


def render_audio(sources: list[AudioSource], program_start: float, seconds: float,
                 out_path: str, rate: int = 48000, block: float = 60.0,
                 progress=None, stop=None) -> None:
    """Äänilähteet stereoksi minuutin paloissa. Kirjastossa:
    ``speechmix.stems.sum_to_file``; keskeytys nostaa tämän moduulin
    ``Stopped``in kuten kuvan piirto."""
    from speechmix import stems

    stems.sum_to_file(sources, program_start, seconds, out_path, rate, block,
                      progress, stop, stopped=Stopped)


# ------------------------------------------------------------------ kokonaisuus


def partial_draw(overlays: "list[Overlay]"):
    """``draw_parts`` päällekuvat kiinnitettynä, samalla rajapinnalla kuin muut."""
    def draw(*args, **kwargs):
        return draw_parts(*args, overlays=overlays, **kwargs)

    return draw


def video_backend():
    """``(nimi, palat)``: AVFoundation macOS:llä, muuten ffmpeg.

    Palat-funktio piirtää kuvan hakemistoon ja palauttaa palatiedostot,
    jotka ``join`` liittää.

    AVFoundation tekee purun, muunnoksen ja koodauksen näytönohjaimella
    kuten Final Cut (``render_av.py``); ffmpeg on varapolku ja Windowsin
    polku. Sama ``Shot``-lista ja sama geometria kummassakin, ja samat
    merkkitestit ajetaan kummallekin.
    """
    import sys

    if sys.platform == "darwin":
        try:
            from . import render_av

            return "avfoundation", render_av.draw_parts
        except ImportError:
            pass
    return f"ffmpeg/{encoder()[0]}", draw_parts


def render_program(shots: list[Shot], sources: list[AudioSource], pw: int, ph: int,
                   frame_duration: Fraction, total_frames: int, program_start: float,
                   out_path: str, progress=None, stop=None,
                   overlays: "list[Overlay] | None" = None) -> None:
    """Kuva, ääni ja yhdistäminen: valmis MP4 ``out_path``iin.

    ``stop`` (``threading.Event``) pysäyttää kesken: käynnissä olevat
    ffmpegit lopetetaan ja ``Stopped`` nostetaan. Puolikasta tiedostoa ei
    jää, koska lopullinen nimi annetaan vasta valmiille.

    Kirjoitetaan ensin viereen väliaikaisena ja nimetään lopuksi, jottei
    kesken jäänyt ajo jätä puolikasta tiedostoa joka näyttää valmiilta.

    Ääni ja sen AAC-koodaus tehdään omassa säikeessään kuvan aikana, ja
    lopuksi kuvan palat ja ääni liitetään yhdellä kopiolla. Mitattuna 46
    minuutin jaksolla M2:lla ennen tätä: kuvan jälkeen vielä 73 s, josta
    suurin osa äänen koodausta ja kaksi koko kuvan kopiota.
    """
    import os
    import shutil
    import tempfile
    import threading
    import time

    def stage(low: float, high: float):
        return (lambda f: progress(low + (high - low) * f)) if progress else None

    def log(message: str) -> None:
        """Kulku terminaaliin, kuten mittauksella ja äänellä: kun ajo on
        hidas, kysymys on mikä vaihe."""
        print(f"[video] {message}", flush=True)

    seconds = float(total_frames * frame_duration)
    began = time.monotonic()
    backend, draw = video_backend()
    if overlays:
        # AVFoundation-polku ei vielä piirrä päällekuvia (suunnitelman vaihe 5,
        # vain Macilla todennettavissa): päällekuvallinen ajo menee ffmpegillä.
        backend, draw = f"ffmpeg/{encoder()[0]}", partial_draw(overlays)
    log(f"alkaa: {len(shots)} kuvaa, {seconds / 60:.1f} min, {pw}×{ph}, "
        f"{backend} -> {out_path}")

    work = tempfile.mkdtemp(prefix="autoraffkat-render-")
    pictures = os.path.join(work, "kuva")
    os.makedirs(pictures)
    wav = os.path.join(work, "audio.wav")
    aac = os.path.join(work, "audio.m4a")
    partial = out_path + ".partial.mp4"
    halt = threading.Event()

    class _Either:
        """Pysäytys käyttöliittymästä tai kuvan kaatuessa."""

        def is_set(self) -> bool:
            return halt.is_set() or (stop is not None and stop.is_set())

    failures: list = []
    audio_time = [0.0]

    def make_audio() -> None:
        try:
            mark = time.monotonic()
            render_audio(sources, program_start, seconds, wav, stop=_Either())
            peak = encode_audio(wav, aac, stop=_Either())
            if peak is not None and peak > AAC_TRUE_PEAK_DB:
                log(f"AAC-huippu {peak:+.2f} dBTP yli rajan "
                    f"{AAC_TRUE_PEAK_DB}: koodattu uudestaan tasoa laskien")
            audio_time[0] = time.monotonic() - mark
        except BaseException as exc:  # välitetään pääsäikeeseen
            failures.append(exc)

    sound = threading.Thread(target=make_audio, name="render-audio", daemon=True)
    try:
        sound.start()
        mark = time.monotonic()
        try:
            parts = draw(shots, pw, ph, frame_duration, total_frames, pictures,
                         progress=stage(0.0, 0.95), stop=stop)
        except BaseException:
            halt.set()
            raise
        finally:
            if halt.is_set():
                sound.join()
        log(f"kuva {time.monotonic() - mark:.0f} s")
        sound.join()
        if failures:
            raise next((e for e in failures if isinstance(e, Stopped)), failures[0])
        log(f"ääni {audio_time[0]:.0f} s (kuvan aikana)")
        mark = time.monotonic()
        join(parts, total_frames, partial, stop, audio=aac)
        os.replace(partial, out_path)
        total = time.monotonic() - began
        log(f"yhdistäminen {time.monotonic() - mark:.0f} s; valmis {total:.0f} s "
            f"({seconds / max(total, 1e-6):.1f}× reaaliaika) -> {out_path}")
        if progress is not None:
            progress(1.0)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if os.path.exists(partial):
            os.remove(partial)
