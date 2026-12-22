"""FCPXML:n kirjoitus.

Ulos tulee uusi projekti: yksi leikkausraita, kameroiden oma ääni pois
(``srcEnable="video"``), mikkiraidat yhtenäisinä liitettyinä klippeinä omilla
rooleillaan. Leikkauskohdat kvantisoidaan kehyksiin niin, ettei spineen jää
aukkoja eikä päällekkäisyyksiä.
"""

from __future__ import annotations

import json
import os
import re
from bisect import bisect_right
from dataclasses import replace
from fractions import Fraction
from typing import TYPE_CHECKING
from urllib.request import pathname2url
from xml.sax.saxutils import escape, quoteattr

from .. import __version__, autolayout, movement, reframe
from .. import layout as screen_layout
from ..audio.mix import ROOM_ROLE
from ..decide import WIDE_LABEL
from ..i18n import t
from ..model import DEFAULT_PROJECT_NAME, MediaItem, Segment
from ..timeline import (
    FPS_LABELS,
    ZERO,
    format_name,
    format_time,
    fps_of,
    frames_str,
    parse_time,
    to_frames,
)

if TYPE_CHECKING:  # vain tyypitystä varten: kirjoitus ei riipu asetuksista
    from ..project import ProjectSettings

STANDARD_HEIGHTS = {480, 540, 576, 720, 1080, 1440, 2160, 4320}

# Käsittelemättömän kaksosen tunnus nimessä ja aliroolissa. Ei käännetä:
# roolin nimi on osa vientiä, ja kielen vaihtuminen tekisi samasta jaksosta
# kaksi eri roolia Final Cutin roolilistaan.
RAW_TAG = "raw"


# Vientimurteet. Final Cut saa uusimman FCPXML:n; Resolve-murre kirjoittaa
# 1.9:n, jonka sekä Resolve 17 että uudemmat lukevat.
DIALECT_FCP = "fcp"
DIALECT_RESOLVE = "resolve"
DIALECTS = (DIALECT_FCP, DIALECT_RESOLVE)
RESOLVE_VERSION = "1.9"


class WriteError(Exception):
    """Leikkausta ei voi kirjoittaa."""


def file_url(path: str) -> str:
    """Tiedostopolku file-URLiksi, kun lähde-XML:ssä ei ollut ``src``-arvoa.

    Windowsin polkua ei voi liittää ``file://``-etuliitteeseen sellaisenaan:
    ``C:\\...`` päätyisi URLin netlociin ja polku jäisi tyhjäksi.
    ``pathname2url`` hoitaa aseman ja kenoviivat ja antaa Windowsissa valmiin
    ``///C:/...``-muodon, POSIXissa se on pelkkä ``quote``.
    """
    url = pathname2url(path)
    return "file:" + url if url.startswith("//") else "file://" + url


def sanitize_role(name: str) -> str:
    """Final Cutin alirooli ei siedä pistettä eikä tyhjää nimeä."""
    cleaned = re.sub(r"[.\x00-\x1f]", " ", name or "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or "Puhuja"


def _format_name(width: int, height: int,  # noqa: ARG001
                 frame_duration: Fraction) -> str | None:
    """Final Cutin nimetty formaatti, tai ``None`` jos mitat ovat epästandardit.

    Väärä nimi on pahempi kuin puuttuva nimi: Final Cut lukee formaatin
    mitoista ja ``frameDuration``ista, mutta virheellinen nimi voi ohjata sen
    väärään tulkintaan.
    """
    label = FPS_LABELS.get(fps_of(frame_duration))
    if label is None or height not in STANDARD_HEIGHTS:
        return None
    return f"FFVideoFormat{height}p{label}"


class _Formats:
    """Kokoaa tarvittavat ``<format>``-resurssit ja jakaa niille id:t.

    Sama formaatti jaetaan kaikille saman kokoisille ja saman ruutunopeuden
    asseteille, jotta resursseihin ei synny kymmentä identtistä riviä.
    """

    def __init__(self) -> None:
        self._by_key: dict[tuple[int, int, Fraction], str] = {}
        self.lines: list[str] = []

    def get(self, width: int, height: int, frame_duration: Fraction, next_id) -> str:
        """Formaatin id, luoden resurssin ensimmäisellä kysymisellä."""
        key = (width, height, frame_duration)
        if key in self._by_key:
            return self._by_key[key]
        fid = next_id()
        self._by_key[key] = fid
        attrs = [f'id="{fid}"']
        name = _format_name(width, height, frame_duration)
        if name:
            attrs.append(f"name={quoteattr(name)}")
        attrs.append(f'frameDuration="{format_time(frame_duration)}"')
        if width and height:
            attrs.append(f'width="{width}" height="{height}"')
        attrs.append('colorSpace="1-1-1 (Rec. 709)"')
        self.lines.append("    <format " + " ".join(attrs) + "/>")
        return fid


def _asset_lines(
    item: MediaItem, res_id: str, format_id: str | None, path: str = "",
    name: str = "", dialect: str = DIALECT_FCP,
) -> list[str]:
    """Yhden median ``<asset>``-resurssi ``<media-rep>``-lapsineen.

    Assetin ``start`` ja ``duration`` ovat lähdemateriaalin omat, eivät
    käytetyn palan: leikkaus rajataan vasta ``<asset-clip>``-tasolla.

    ``path`` korvaa lähdetiedoston. Käsitelty ääni on näytteelleen saman
    pituinen kuin alkuperäinen, joten ajat kelpaavat sellaisenaan.
    """
    attrs = [
        f'id="{res_id}"',
        f"name={quoteattr(name or item.name or os.path.basename(item.path))}",
        f'start="{format_time(item.asset_start)}"',
        f'duration="{format_time(item.asset_duration)}"',
    ]
    if item.has_audio:
        attrs += [
            'hasAudio="1"',
            f'audioSources="{max(1, item.audio_sources)}"',
            f'audioChannels="{max(1, item.audio_channels)}"',
            f'audioRate="{item.audio_rate}"',
        ]
    if item.has_video:
        attrs += ['hasVideo="1"', f'videoSources="{max(1, item.video_sources)}"']
        if format_id:
            attrs.append(f'format="{format_id}"')
    src = file_url(path) if path else (item.src or file_url(item.path))
    if dialect == DIALECT_RESOLVE:
        # FCPXML 1.9: lähde on assetin oma ``src``, ``<media-rep>`` on
        # vasta 1.10:ssä (Resolve 17 ei lue 1.10:tä lainkaan).
        if src:
            attrs.append(f"src={quoteattr(src)}")
        return ["    <asset " + " ".join(attrs) + "/>"]
    lines = ["    <asset " + " ".join(attrs) + ">"]
    if src:
        lines.append(f'      <media-rep kind="original-media" src={quoteattr(src)}/>')
    lines.append("    </asset>")
    return lines


def _quantize(
    segments: list[Segment],
    program_start: Fraction,
    program_frames: int,
    frame_duration: Fraction,
) -> list[tuple[Segment, int, int]]:
    """Leikkauskohdat kehyksiksi: tiiviisti, aidosti kasvavasti, ilman aukkoja.

    Jokainen kuva vie vähintään yhden kehyksen. Jos leikkauksia on enemmän kuin
    kehyksiä — mitä päätöskerros ei tuota, mutta mitä ei saa myöskään kirjoittaa
    rikkinäisenä — loput pudotetaan ja edellinen kuva jatkuu niiden yli.
    """
    wants = [
        to_frames(
            Fraction(segment.start).limit_denominator(1_000_000) - program_start,
            frame_duration,
        )
        for segment in segments
    ]
    # Ohjelma-alueen alkua edeltävistä kuvista vain viimeinen jatkuu alueelle;
    # muut pudotetaan. Muuten jokainen saisi oman kehyksensä alueen alkuun
    # (pp 60, alue 2400 s:sta: 297 yhden kehyksen kuvaa, 11,9 s välkettä).
    first = max((i for i, want in enumerate(wants) if want <= 0), default=0)
    kept: list[tuple[Segment, int]] = []
    cursor = 0
    for segment, want in zip(segments[first:], wants[first:], strict=True):
        start = max(cursor, want, 0)
        if not kept:
            start = 0
        if start >= program_frames:
            break
        kept.append((segment, start))
        cursor = start + 1

    spans: list[tuple[Segment, int, int]] = []
    for index, (segment, start) in enumerate(kept):
        end = kept[index + 1][1] if index + 1 < len(kept) else program_frames
        if end > start:
            spans.append((segment, start, end))
    return spans


def _merge_spans(
    spans: list[tuple[Segment, int, int]],
) -> list[tuple[Segment, int, int]]:
    """Yhdistää peräkkäiset samasta kulmasta/lähteestä tulevat kehysvälit."""
    merged: list[tuple[Segment, int, int]] = []
    for seg, a, b in spans:
        if b <= a:
            continue
        if (merged and merged[-1][0].angle == seg.angle and merged[-1][2] == a
                and (merged[-1][0].focus, merged[-1][0].punch, merged[-1][0].gallery)
                == (seg.focus, seg.punch, seg.gallery)):
            prev_seg, prev_a, _ = merged[-1]
            merged[-1] = (prev_seg, prev_a, b)
        else:
            merged.append((seg, a, b))
    return merged



# ------------------------------------------------------- säätimet ulos XML:ään

# Metatiedon avainten etuliite. Käänteinen nimiavaruus on Applen tapa
# (`com.apple.proapps.*`), ja se on ainoa mikä takaa ettei avain törmää
# Final Cutin omiin.
MD_PREFIX = "fi.autoraffkat."


def _number(value: float) -> str:
    """Luku ilman liukulukuroskaa: ``1.4``, ei ``1.4000000000000001``."""
    return f"{float(value):g}"


def _md(key: str, value: str, md_type: str = "string") -> str:
    return (
        f"            <md key={quoteattr(MD_PREFIX + key)} "
        f'value={quoteattr(value)} type="{md_type}"/>'
    )


def settings_note(settings: "ProjectSettings", source: str = "") -> str:
    """Yhden rivin tiivistelmä säätimistä, käyttäjän kielellä.

    Tämä menee ``<sequence>``in ``<note>``-kenttään, joka on Final Cutissa
    projektin muistiinpano: se näkyy selaimen Notes-sarakkeessa ilman että
    tiedostoa tarvitsee avata tekstieditorissa. Koko asetusjoukko on
    ``<metadata>``ssa; tämä on se mikä luetaan silmäyksellä.
    """
    g = settings.globals
    return t(
        "export.note",
        version=__version__,
        rhythm=t(f"rhythm.{g.rhythm}"),
        min_shot=_number(g.min_shot),
        lead=_number(g.lead),
        hang=_number(g.hang),
        overlap=t(f"overlap.{g.overlap_rule}"),
        longtake=t(f"longtake.{g.long_take_rule}"),
        audio=t("export.audio_on" if settings.audio.enabled else "export.audio_off"),
        movement=t("export.movement_on" if g.movement else "export.movement_off"),
        vertical=t("export.vertical_on" if g.vertical else "export.vertical_off"),
        source=os.path.basename(source),
    )


def settings_metadata(settings: "ProjectSettings", source: str = "") -> list[str]:
    """``<metadata>``-lohko: jokainen säädin omana ``<md>``-rivinään.

    Erilliset avaimet ovat luettavuutta varten, ja koko asetusjoukko on lisäksi
    yhtenä JSONina: siitä leikkauksen saa toistettua sellaisenaan, myös
    raitakohtaiset roolit ja herkkyydet, joita yksittäisinä avaimina olisi
    kymmeniä. Tiedosto kulkee koneelta toiselle, asetustiedosto ei
    välttämättä kulje sen mukana.
    """
    g = settings.globals
    lines = [
        _md("version", __version__),
        _md("source", os.path.basename(source)),
        _md("rhythm", g.rhythm),
        _md("min_shot", _number(g.min_shot), "float"),
        _md("lead", _number(g.lead), "float"),
        _md("hang", _number(g.hang), "float"),
        _md("confirm", _number(g.confirm), "float"),
        _md("overlap_rule", g.overlap_rule),
        _md("dominance_db", _number(g.dominance_db), "float"),
        _md("min_overlap", _number(g.min_overlap), "float"),
        _md("wide_every", _number(g.wide_every), "float"),
        _md("wide_hold", _number(g.wide_hold), "float"),
        _md("long_take_rule", g.long_take_rule),
        _md("movement", "1" if g.movement else "0", "boolean"),
        _md("vertical", "1" if g.vertical else "0", "boolean"),
        _md("vertical_layout", g.vertical_layout),
        _md("audio.enabled", "1" if settings.audio.enabled else "0", "boolean"),
        _md(
            "settings",
            json.dumps(settings.to_json(), ensure_ascii=False, sort_keys=True),
        ),
    ]
    return ["          <metadata>", *lines, "          </metadata>"]


def _free_id(resources: str) -> int:
    """Ensimmäinen vapaa ``rN``. Kopioidussa lohkossa on jo omat id:nsä."""
    used = {int(m) for m in re.findall(r'id="r(\d+)"', resources)}
    return max(used, default=0) + 1


def _with_resources(resources: str, extra: list[str]) -> str:
    """Lisää uudet resurssit kopioidun ``<resources>``-lohkon loppuun."""
    text = resources.strip()
    if not extra:
        return text
    at = text.rindex("</resources>")
    return text[:at] + "\n" + "\n".join(extra) + "\n  " + text[at:]


def _srcenable(line: str, what: str) -> str:
    """Merkitsee ``mc-clip``in kuvaksi tai ääneksi. Muut rivit sellaisenaan."""
    if not line.lstrip().startswith("<mc-clip "):
        return line
    line = re.sub(r'\s+srcEnable="[^"]*"', "", line)
    return re.sub(r"(<mc-clip\b.*?)(/?>)$", rf'\1 srcEnable="{what}"\2', line, count=1)


def _attach(body: list[str], index: int, lines: list[str]) -> list[str]:
    """Liittää rivit ``mc-clip``in sisään. Itsesulkeva klippi avataan ensin.

    Paikka on ``mc-source``ien jälkeen mutta **ennen avainsanoja**, koska
    DTD vaatii sen järjestyksen — sama syy kuin puhujan avainsanalla, ks.
    ``build_multicam_fcpxml``. Väärässä järjestyksessä tiedosto näyttää
    oikealta ja Final Cut hylkää sen tuonnissa.

    Vain pohjaklipin **suorat** lapset kelpaavat liitoskohdaksi: lanella
    olevissa reaktio- ja pakettiklipeissä on omat avainsanansa, ja niiden
    sisään liitetty kaista jää klipin paikalliseen aikaan — ohjelma ääni
    alkoi vasta reaktion kohdalta (Devin Review #252, 2026-11-20).
    """
    out = list(body)
    line = out[index]
    if line.rstrip().endswith("/>"):
        out[index] = line.rstrip()[:-2].rstrip() + ">"
        out[index + 1 : index + 1] = [*lines, "            </mc-clip>"]
        return out
    depth = 0
    at = None
    close = None
    for i in range(index, len(out)):
        s = out[i].strip()
        if s.startswith("</"):
            depth -= 1
            if depth == 0:
                close = i
                break
        elif depth == 1 and s.startswith("<keyword "):
            at = i
            break
        elif (s.startswith("<") and not s.startswith(("<!", "<?"))
              and not s.endswith("/>")):
            depth += 1
    if at is None:
        if close is None:
            raise ValueError("mc-clipin lopputagia ei löytynyt")
        at = close
    out[at:at] = lines
    return out


def _drop_clips(lines: list[str], refs: set[str]) -> list[str]:
    """Poistaa annettuihin resursseihin viittaavat asset-klipit.

    Pohjalla voi olla lapsia (keyframe-käyrä), joten poisto ulottuu
    sulkevaan tagiin asti. Itsesulkeva klippi on yksi rivi.
    """
    out: list[str] = []
    closing = ""
    for line in lines:
        if closing:
            if line.strip() == closing:
                closing = ""
            continue
        m = re.search(r'<(asset-clip|video) ref="([^"]+)"', line)
        if m and m.group(2) in refs:
            closing = "" if line.rstrip().endswith("/>") else f"</{m.group(1)}>"
            continue
        out.append(line)
    return out


def _compound_audio(
    body: list[str],
    resources: str,
    program_frames: int,
    frame_duration,
    project_name: str,
    master_db: float,
    video_only: set[str] | None = None,
    audio_only: set[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Ääni yhdistelmäklipiksi, kuva jää monikameraksi.

    Sama spine kahdesti: ulos ``srcEnable="video"``, yhdistelmän sisään
    ``srcEnable="audio"``. Ääni on siis olemassa **kerran** — ilman tätä
    kumpikin soisi ja ohjelma tulisi kahteen kertaan.

    Yhdistelmän sekvenssi tarvitsee oman formaattinsa, ja se on Final Cutin
    oma ``FFVideoFormatRateUndefined``: äänellä ei ole kuvakokoa eikä
    ruutunopeutta, mutta sekvenssin ``format`` on silti pakollinen.

    Tämä on ainoa tapa saada ohjelmalle **yksi säädin**. Monikameraklipin
    oma äänenvoimakkuus ei ole sellainen: mitattuna se kirjoittui yhden
    kulman ``audio-role-source``en eikä koskenut toiseen lainkaan.
    """
    audio_body = [_srcenable(line, "audio") for line in body]
    video_body = [_srcenable(line, "video") for line in body]
    # Paketin klipit ovat liitettyjä, eivät isännän omaa ainetta, joten
    # ``srcEnable`` ei ulotu niihin: ilman tätä pohja soisi kahdesti ja
    # äänetön kortti seisoisi turhana yhdistelmän sekvenssissä.
    if video_only:
        audio_body = _drop_clips(audio_body, video_only)
    if audio_only:
        video_body = _drop_clips(video_body, audio_only)

    next_id = _free_id(resources)
    format_id, media_id = f"r{next_id}", f"r{next_id + 1}"
    name = f"{project_name} · ääni"
    span = frames_str(program_frames, frame_duration)
    extra = [
        f'    <format id="{format_id}" name="FFVideoFormatRateUndefined"/>',
        f"    <media id={quoteattr(media_id)} name={quoteattr(name)}>",
        f'      <sequence format="{format_id}" duration="{span}" '
        'tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">',
        "        <spine>",
        *audio_body,
        "        </spine>",
        "      </sequence>",
        "    </media>",
    ]

    # Liitos ensimmäiseen kuvaklippiin, sen paikallisessa aikapohjassa —
    # sama sääntö kuin tilaäänellä, ks. `_room_lines`.
    first = next((i for i, ln in enumerate(video_body)
                  if ln.lstrip().startswith("<mc-clip ")), None)
    if first is None:
        return body, []
    at = re.search(r'start="([^"]+)"', video_body[first])
    lane = [
        f'              <spine lane="-1" offset="{at.group(1) if at else "0s"}">',
        f"                <ref-clip ref={quoteattr(media_id)} offset=\"0s\" "
        f"name={quoteattr(name)} duration=\"{span}\" useAudioSubroles=\"1\">",
        f'                  <adjust-volume amount="{master_db:g}dB"/>',
        "                </ref-clip>",
        "              </spine>",
    ]
    return _attach(video_body, first, lane), extra


def _sequence_extras(
    settings: "ProjectSettings | None", source: str
) -> tuple[list[str], list[str]]:
    """``<sequence>``in lapset säätimistä: (ennen spineä, spinen jälkeen).

    DTD sanoo ``sequence (note?, spine, metadata?)``, eli järjestys ei ole
    makuasia: väärässä järjestyksessä Final Cut hylkää koko tiedoston.
    """
    if settings is None:
        return [], []
    note = settings_note(settings, source)
    return (
        [f"          <note>{escape(note)}</note>"],
        settings_metadata(settings, source),
    )


def build_fcpxml(
    media_by_key: dict[str, MediaItem],
    segments: list[Segment],
    mic_tracks: list[tuple[str, str]],
    frame_duration: Fraction,
    program_start: Fraction,
    program_end: Fraction,
    project_name: str = DEFAULT_PROJECT_NAME,
    version: str = "1.10",
    replacements: dict[str, str] | None = None,
    room: list[tuple[str, str]] | None = None,
    settings: "ProjectSettings | None" = None,
    source: str = "",
    reframer=None,
    tc_start: Fraction = ZERO,
    shots: list | None = None,
    package: tuple[list, list] | None = None,
    dialect: str = DIALECT_FCP,
    gallery_keys: dict[str, str] | None = None,
    stage: "screen_layout.Stage | None" = None,
) -> str:
    """Rakentaa FCPXML-merkkijonon.

    ``gallery_keys``: puhuja → lähikuvan avain gallerian paneeleille
    (``Segment.gallery``, ``gallery.py``). Ilman sitä galleria on pelkkä
    ensimmäinen paneeli.

    ``stage`` on gallerian taustakuva (``_stage_clip``).

    ``dialect`` valitsee kohdeohjelman: ``resolve`` kirjoittaa FCPXML 1.9:n
    (assetin ``src``, ei ``<media-rep>``) DaVinci Resolvea varten.

    ``package`` on `package.py`:n suunnitelman pari (kuvaklipit, ääniklipit):
    kortit lanen 3 ja pohjat käyröineen lanen -4 kirjoitetaan samoin kuin
    monikameraviennissä.

    ``mic_tracks`` on lista pareja (median key, puhujan nimi) siinä
    järjestyksessä, jossa mikit halutaan laneille -1, -2, ...

    ``replacements`` ohjaa median käsiteltyyn tiedostoon, ``room`` liittää
    tilaäänen omalle lanelleen. Molemmat ovat saman pituisia kuin lähteensä,
    joten aikoihin ei kosketa.

    ``settings`` ja ``source`` kirjoitetaan sekvenssin muistiinpanoon ja
    metatietoon, jotta leikkauksen säätimet kulkevat tiedoston mukana.

    ``tc_start`` on lähdeprojektin ``tcStart`` (``Timeline.tc_start``).
    Spinen suorat lapset ovat sen aikapohjassa, joten se lisätään takaisin
    niiden ``offset``iin — sama sääntö kuin ``build_multicam_fcpxml``issa.
    """
    if dialect not in DIALECTS:
        raise WriteError(f"unknown export dialect: {dialect}")
    if dialect == DIALECT_RESOLVE:
        version = RESOLVE_VERSION
    replacements = replacements or {}
    room = room or []
    if not segments:
        raise WriteError(t("write.empty_cut"))

    program_frames = to_frames(program_end - program_start, frame_duration)
    if program_frames <= 0:
        raise WriteError(t("write.zero_duration"))
    tc_frames = to_frames(tc_start, frame_duration)

    spans = _quantize(segments, program_start, program_frames, frame_duration)
    spans = _merge_spans(spans)
    if not spans:
        raise WriteError(t("write.cuts_collapsed"))
    used_segments = [segment for segment, _, _ in spans]

    counter = [0]

    def next_id() -> str:
        counter[0] += 1
        return f"r{counter[0]}"

    formats = _Formats()
    # Sekvenssin formaatti ensin, jotta se saa id:n r1.
    reference = next(
        (
            media_by_key[s.angle]
            for s in used_segments
            if s.angle in media_by_key and media_by_key[s.angle].has_video
        ),
        None,
    )
    # Pystyvienti: projektin muoto on 1080×1920 eikä lähteen oma. Formaatin
    # nimeä (FFVideoFormat…) tälle korkeudelle ei ole eikä keksitä: attribuutit
    # kantavat totuuden, ja Final Cut hyväksyy nimettömän formaatin.
    if settings is not None and settings.globals.vertical:
        seq_width, seq_height = reframe.PROJECT_W, reframe.PROJECT_H
    else:
        seq_width = reference.width if reference else 1920
        seq_height = reference.height if reference else 1080
    seq_format = formats.get(seq_width, seq_height, frame_duration, next_id)

    needed: list[str] = []
    for seg in used_segments:
        if seg.angle and seg.angle not in needed:
            needed.append(seg.angle)
    for key, _ in mic_tracks:
        if key not in needed:
            needed.append(key)
    gallery_keys = gallery_keys or {}
    for seg in used_segments:
        for name in seg.gallery[1:]:
            key = gallery_keys.get(name, "")
            if key in media_by_key and key not in needed:
                needed.append(key)

    res_ids: dict[str, str] = {}
    fmt_ids: dict[str, str | None] = {}
    asset_lines: list[str] = []

    def asset_for(*args):
        return _asset_lines(*args, dialect=dialect)

    # Kamera puhujan mikkinä (etätallenne, ``analysis._camera_mics``): kuva
    # ja ääni ovat samassa tiedostossa, mutta vienti tarvitsee ne erikseen.
    # Kuva spinelle ilman ääntä, ääni lanelle omana assettinaan ilman kuvaa —
    # yhteinen assetti ohjaisi käsitellyn WAVin kuvaankin, ja lanen kuva
    # näkyisi gallerian paneelien takaa.
    camera_mics = {k for k, _ in mic_tracks
                   if k in media_by_key and media_by_key[k].has_video}
    mic_keys = {k for k, _ in mic_tracks} - camera_mics
    for key in needed:
        item = media_by_key.get(key)
        if item is None:
            raise WriteError(t("write.media_missing", key=key))
        fmt_id = None
        if item.has_video:
            fd = item.frame_duration or frame_duration
            fmt_id = formats.get(
                item.width or seq_width, item.height or seq_height, fd, next_id
            )
        fmt_ids[key] = fmt_id
        res_ids[key] = next_id()
        asset_item = (
            _video_only(item) if (key not in mic_keys and item.has_video) else item
        )
        asset_lines += asset_for(
            asset_item, res_ids[key], fmt_id,
            "" if key in camera_mics else replacements.get(key, ""),
        )

    # Käsitellyn mikin raaka kaksonen: sama media, oma assettinsa, joka
    # osoittaa alkuperäiseen tiedostoon. ``_asset_lines`` ilman polkua ottaa
    # median oman ``src``:n, joten ohjauksen ohi ei tarvitse päätellä mitään.
    #
    # Assetti on muuten identtinen käsitellyn kanssa — sama media, sama
    # formaatti — koska kyse on samasta tiedostosta. Tilaäänen tapaan sitä ei
    # riisuta pelkäksi ääneksi: siellä lähde on kamera ja tulos WAV, tässä
    # molemmat ovat sama tiedosto ja assetin pitää kertoa siitä sama totuus.
    raw_ids: dict[str, str] = {}
    lane_media = dict(media_by_key)
    lane_ids = dict(res_ids)
    for key, _ in mic_tracks:
        item = media_by_key.get(key)
        if item is None or key not in replacements or key in camera_mics:
            continue
        raw_ids[key] = next_id()
        asset_lines += asset_for(
            item, raw_ids[key], fmt_ids.get(key), "", f"{item.name} {RAW_TAG}"
        )
    for key in dict.fromkeys(k for k, _ in mic_tracks if k in camera_mics):
        item = media_by_key[key]
        sound = _audio_only(item)
        path = replacements.get(key, "")
        lane_ids[key] = next_id()
        if path:
            lane_media[key] = _wav_item(sound)
            asset_lines += asset_for(lane_media[key], lane_ids[key], None, path,
                                     item.name)
            # Raaka kaksonen kameran omasta tiedostosta ja aikapohjasta.
            twin = (key, RAW_TAG)
            raw_ids[twin] = next_id()
            lane_media[twin] = sound
            asset_lines += asset_for(sound, raw_ids[twin], None, "",
                                     f"{item.name} {RAW_TAG}")
        else:
            asset_lines += asset_for(sound, lane_ids[key], None, "", item.name)

    # Tilaääni on oma assettinsa, vaikka lähde olisi sama kamera jota
    # käytetään kuvaan: eri tiedosto, eri rooli, eri lane.
    # Tilaääni ja ohjelmaraita: ``(key, polku)`` tai ``(key, polku, rooli)``.
    # Polku "" on kameran oma ääni (ohjelmaraita ilman käsittelyä).
    # Käsitelty WAV alkaa nollasta eikä peri kameran aikakoodia, joten sen
    # assetille ja klipeille annetaan tiedoston oma aikapohja (``_wav_item``).
    room_ids: dict[str, str] = {}
    room_roles: dict[str, str] = {}
    for entry in room:
        key, path = entry[0], entry[1]
        role = entry[2] if len(entry) > 2 else ROOM_ROLE
        item = media_by_key.get(key)
        if item is None:
            continue
        room_ids[key] = next_id()
        room_roles[key] = role
        audio_item = _audio_only(item)
        if path:
            audio_item = _wav_item(audio_item)
            lane_media[key] = _wav_item(item)
        label = "tilaääni" if role == ROOM_ROLE else "ohjelma"
        asset_lines += asset_for(
            audio_item, room_ids[key], None, path, f"{item.name} {label}"
        )

    # Paketin tiedostot ovat ulkoisia, eivät lähde-XML:n medioita: ne
    # rakennetaan MediaItemeinä, jotta sama ``_asset_lines`` kirjoittaa ne
    # kuin muutkin assetit. Kortti on pelkkää kuvaa, pohja pelkkää ääntä.
    package_ids: dict[str, str] = {}
    if package is not None:
        for clip in package[0]:
            # Kortin formaatti seuraa kortin omaa ruutunopeutta kuten
            # monikameraviennissä: 30 fps kortti 25 fps projektissa ei saa
            # periä projektin frameDurationia. Mittaamaton käyttää projektin.
            own_fps = getattr(clip, "fps", 0.0)
            step = (
                Fraction(1, 1) / Fraction(own_fps).limit_denominator(100_000)
                if own_fps > 0
                else frame_duration
            )
            fmt_id = formats.get(
                clip.width or seq_width, clip.height or seq_height,
                step, next_id,
            )
            package_ids[clip.kind] = next_id()
            item = MediaItem(
                key=clip.kind, name=clip.name, path=clip.path, src="",
                asset_duration=clip.duration, has_video=True,
                width=clip.width, height=clip.height, video_sources=1,
            )
            asset_lines += asset_for(
                item, package_ids[clip.kind], fmt_id, clip.path, clip.name
            )
        for clip in package[1]:
            package_ids[clip.kind] = next_id()
            item = MediaItem(
                key=clip.kind, name=clip.name, path=clip.path, src="",
                asset_duration=clip.duration, has_audio=True,
                audio_channels=clip.channels, audio_rate=clip.rate,
            )
            asset_lines += asset_for(
                item, package_ids[clip.kind], None, clip.path, clip.name
            )

    # ---------------------------------------------------------- spine
    body: list[str] = []
    first_clip_start_frames = 0
    moves = _movement_plan(spans, frame_duration, settings)
    pieces = _pieces(spans)
    stage_id = ""
    if stage is not None and any(len(s.gallery) >= 2 for s in used_segments):
        lines, stage_id = _stage_asset(stage, next_id, dialect)
        asset_lines += lines
    for index, (seg, a, b) in enumerate(spans):
        item = media_by_key[seg.angle]
        seg_start_tl = program_start + frame_duration * a
        placement = item.placement_at(seg_start_tl) or (
            item.placements[0] if item.placements else None
        )
        if placement is None:
            raise WriteError(t("write.no_placement", key=seg.angle))
        src_start = placement.source_at(seg_start_tl)
        src_frames = to_frames(src_start, frame_duration)
        if index == 0:
            first_clip_start_frames = src_frames
        is_video_only = item.has_video and seg.angle not in mic_keys
        tag = "video" if is_video_only else "asset-clip"

        attrs = [
            f'ref="{res_ids[seg.angle]}"',
            f'offset="{frames_str(a + tc_frames, frame_duration)}"',
            f"name={quoteattr(f'{seg.label} {index + 1:02d}')}",
            f'start="{frames_str(src_frames, frame_duration)}"',
            f'duration="{frames_str(b - a, frame_duration)}"',
        ]
        if not is_video_only:
            attrs += [
                f'format="{seq_format}"',
                'tcFormat="NDF"',
            ]
            if item.has_video:
                attrs.append('srcEnable="video"')
        clip = f"            <{tag} " + " ".join(attrs)
        # Kehystys ja liike menevät suoraan kuvalle, ennen kiinnitettyjä
        # mikkejä: DTD asettaa intrinsic-params-sisällön ennen ankkuroituja
        # klippejä.
        move = moves[index] if moves else _NO_MOVE
        tiles = (_gallery_tiles(len(seg.gallery), seq_width, seq_height, stage)
                 if len(seg.gallery) >= 2 and item.width and item.height else None)
        # Taustan kanssa kaikki paneelit ovat yhdistelmässä ja spinen kuva
        # on tavallinen lähikuva sen alla.
        staged = tiles is not None and stage is not None
        seg_end_tl = program_start + frame_duration * b
        if staged:
            move = _NO_MOVE
            shot = _span_reframe(
                reframer, item, seg, seg_start_tl, seg_end_tl,
                **_framing_request(move, seg, settings, False))
        elif tiles is not None:
            move = _NO_MOVE
            shot = (reframer.from_item(item, float(seg_start_tl), float(seg_end_tl),
                                       frame=(tiles[0].w, tiles[0].h))
                    if reframer is not None else None)
        else:
            shot = _span_reframe(
                reframer, item, seg, seg_start_tl, seg_end_tl,
                **_framing_request(move, seg, settings, pieces[index]))
        gallery_lines: list[str] = []
        gallery_extras: list = []
        skip = 0 if staged else 1
        for lane, (name, tile) in enumerate(
                zip(seg.gallery[skip:], tiles[skip:] if tiles else [], strict=False),
                start=1):
            # Ensimmäinen paneeli on spinen oma kamera.
            key = seg.angle if name == seg.gallery[0] else gallery_keys.get(name, "")
            other = media_by_key.get(key)
            place = other.placement_at(seg_start_tl) if other is not None else None
            if (place is None or key not in res_ids or not other.width
                    or not other.height):
                continue
            other_shot = (reframer.from_item(other, float(seg_start_tl), float(seg_end_tl),
                                             frame=(tile.w, tile.h))
                          if reframer is not None else None)
            other_start = to_frames(place.source_at(seg_start_tl), frame_duration)
            lines, more = _flat_gallery_clip(
                res_ids[key], key in mic_keys, seq_format, other, other_shot, tile,
                lane, name, 0 if staged else src_frames, other_start, b - a,
                frame_duration, next_id,
                seq_width, seq_height)
            gallery_lines += lines
            asset_lines += more
            gallery_extras.append(_record_panel(other, other_shot, tile, a, b, seg_start_tl))
        if staged:
            _record_stage(shots, stage, gallery_extras)
            lines, more = _stage_clip(stage, stage_id, seg.label, gallery_lines,
                                      src_frames, b - a, frame_duration, next_id,
                                      seq_width, seq_height)
            asset_lines += more
            transform = [*_transform_lines(
                shot, _NO_MOVE, b - a, frame_duration, "              ",
                conform=settings is not None and settings.globals.vertical,
                origin=src_frames), *lines]
        elif tiles is not None:
            _record(shots, a, b, item, src_start - item.asset_start, shot, _NO_MOVE,
                    settings, panel=tiles[0], extras=gallery_extras)
            transform = [*_panel_lines(
                _panel_of(item, shot, tiles[0], seq_width, seq_height),
                "              "), *gallery_lines]
        else:
            _record(shots, a, b, item, src_start - item.asset_start, shot,
                    _move_after(shot, move), settings)
            transform = _transform_lines(
                shot, _move_after(shot, move), b - a, frame_duration, "              ",
                conform=settings is not None and settings.globals.vertical,
                origin=src_frames)

        if index == 0 and (mic_tracks or room_ids or package_ids):
            body.append(clip + ">")
            body += transform
            attached = [
                (k, f"dialogue.{sanitize_role(name)}", lane_ids, False)
                for k, name in mic_tracks
            ]
            attached += [
                (k, room_roles[k], room_ids, False)
                for k in dict.fromkeys(entry[0] for entry in room) if k in room_ids
            ]
            # Kaksoset viimeisenä, jotta työstettävien lanet eivät siirry:
            # -1 on yhä ensimmäinen mikki, olipa käsittely päällä tai ei.
            attached += [
                (twin, f"dialogue.{sanitize_role(f'{name} {RAW_TAG}')}", raw_ids, True)
                for k, name in mic_tracks
                for twin in ((k, RAW_TAG) if k in camera_mics else k,)
                if twin in raw_ids
            ]
            body += _mic_lines(
                lane_media,
                attached,
                frame_duration,
                program_start,
                program_end,
                first_clip_start_frames,
            )
            if package_ids:
                body += _package_lines(
                    package[0], package[1], package_ids,
                    frame_duration, program_start, first_clip_start_frames,
                )
                if shots is not None:
                    from ..render import Shot as _Shot

                    for clip in package[0]:
                        a2 = to_frames(clip.start - program_start, frame_duration)
                        b2 = to_frames(clip.end - program_start, frame_duration)
                        if b2 > a2:
                            shots.append(_Shot(
                                a2, b2, path=clip.path, file_start=0.0,
                                width=clip.width, height=clip.height,
                                scale0=1.0, scale1=1.0, lane=clip.lane,
                            ))
            body.append(f"            </{tag}>")
        elif transform:
            body.append(clip + ">")
            body += transform
            body.append(f"            </{tag}>")
        else:
            body.append(clip + "/>")

    note, metadata = _sequence_extras(settings, source)
    out: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<!DOCTYPE fcpxml>",
        f'<fcpxml version="{version}">',
        "  <resources>",
        *formats.lines,
        *asset_lines,
        "  </resources>",
        "  <library>",
        f"    <event name={quoteattr(project_name)}>",
        f"      <project name={quoteattr(project_name)}>",
        f'        <sequence format="{seq_format}" '
        f'duration="{frames_str(program_frames, frame_duration)}" '
        f'tcStart="{format_time(tc_start)}" tcFormat="NDF" '
        'audioLayout="stereo" audioRate="48k">',
        *note,
        "          <spine>",
        *body,
        "          </spine>",
        *metadata,
        "        </sequence>",
        "      </project>",
        "    </event>",
        "  </library>",
        "</fcpxml>",
    ]
    return "\n".join(out) + "\n"


def _wav_item(item: MediaItem) -> MediaItem:
    """Käsitelty WAV kameran sijaan: aika tiedoston alusta, ei aikakoodista.

    Kameran asset alkaa aikakoodistaan (pp 61: ``1506921/25s``), mutta
    käsitelty WAV nollasta. Peritty alku osoittaisi tiedoston ohi, ja Final
    Cut hylkäisi klipit kuten kameratkin («no respective media»).
    """
    shift = item.asset_start
    if not shift:
        return item
    return replace(
        item,
        asset_start=ZERO,
        placements=[replace(p, start=p.start - shift) for p in item.placements],
    )


def _lane_source_time(item: MediaItem, placement, clip_start, processed: bool):
    """Liitetyn klipin ``start``: kameran aika raakana, tiedoston aika käsiteltynä."""
    at = placement.source_at(clip_start)
    return at - item.asset_start if processed else at


def _audio_only(item: MediaItem) -> MediaItem:
    """Kopio mediasta pelkkänä äänenä.

    Tilaääni irrotetaan kameratiedostosta omaksi WAViksi, joten sen assetissa
    ei saa olla kuvaa eikä formaattia — muuten Final Cut etsii kuvaraitaa
    jota tiedostossa ei ole.
    """
    return replace(
        item,
        has_video=False,
        video_sources=0,
        format_id="",
        width=0,
        height=0,
        frame_duration=None,
        audio_channels=max(1, item.audio_channels),
        placements=item.placements,
    )


def _video_only(item: MediaItem) -> MediaItem:
    """Kopio mediasta pelkkänä kuvana ilman ääntä.

    Spinen kuvaleikkaukset eivät saa soittaa kameran upotettua ääntä.
    Final Cutin asset-clip luo ja soittaa äänikomponentit, jos assetissa
    on hasAudio="1", vaikka leikkauksella olisi srcEnable="video".
    Riisumalla hasAudio kameran assetista Final Cut kohtelee sitä
    puhtaasti kuvalähteenä, ja ainoat soivat äänet tulevat liitetyiltä
    mikkiraidoilta.
    """
    return replace(
        item,
        has_audio=False,
        audio_sources=0,
        audio_channels=0,
        audio_rate=0,
    )


def _mic_lines(
    media_by_key,
    attached,
    frame_duration,
    program_start,
    program_end,
    parent_start_frames,
) -> list[str]:
    """Liitetyt ääniklipit ensimmäiseen spine-klippiin.

    ``attached`` on lista nelikoita (median key, rooli, resurssi-id-taulukko,
    raaka). Raaka kaksonen kirjoitetaan ``enabled="0"``: se on varakopio
    käsitellylle, ei toinen mikki.

    Liitetyn klipin ``offset`` on isännän paikallisessa aikapohjassa, jonka
    nollakohta on isännän ``start``. Siksi ohjelman alkuun osuva mikki saa
    offsetiksi juuri isännän ``start``-arvon.
    """
    lines: list[str] = []
    lane = 0
    for key, role, res_ids, raw in attached:
        item = media_by_key.get(key)
        if item is None or not item.has_audio or key not in res_ids:
            continue
        lane -= 1
        src_enable = ' enabled="0"' if raw else ""
        name = f"{item.name} {RAW_TAG}" if raw else item.name
        for placement in item.placements:
            clip_start = max(placement.offset, program_start)
            clip_end = min(placement.end, program_end)
            if clip_end <= clip_start:
                continue
            off_frames = to_frames(clip_start - program_start, frame_duration)
            dur_frames = to_frames(clip_end - clip_start, frame_duration)
            if dur_frames <= 0:
                continue
            src_frames = to_frames(placement.source_at(clip_start), frame_duration)
            lines.append(
                "              <asset-clip "
                f'ref="{res_ids[key]}" lane="{lane}" '
                f'offset="{frames_str(parent_start_frames + off_frames, frame_duration)}" '
                f"name={quoteattr(name)} "
                f'start="{frames_str(src_frames, frame_duration)}" '
                f'duration="{frames_str(dur_frames, frame_duration)}" '
                f"audioRole={quoteattr(role)}{src_enable}/>"
            )
    return lines


def write_fcpxml(path: str, xml: str) -> str:
    """Kirjoittaa XML:n. Palauttaa absoluuttisen polun."""
    path = os.path.abspath(path)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(xml)
    return path


# ------------------------------------------------------------------ multicam


def _boundaries(
    timeline, program_start: Fraction, frame_duration: Fraction, program_frames: int
) -> list[int]:
    """Osien rajat kehyksinä ohjelman alusta.

    Kuva ei saa jatkua osasta toiseen: seuraava osa on eri ``<mc-clip>`` eri
    angleID:illä, joten leikkaus on pakko katkaista rajalle.
    """
    marks = set()
    for mc in timeline.multicams:
        for edge in (mc.offset, mc.end):
            frame = to_frames(edge - program_start, frame_duration)
            if 0 < frame < program_frames:
                marks.add(frame)
    return sorted(marks)


def _split_spans(spans, marks: list[int]):
    """Pilkkoo kehysvälit osien rajoilla."""
    out = []
    for segment, a, b in spans:
        cursor = a
        for mark in marks:
            if a < mark < b:
                out.append((segment, cursor, mark))
                cursor = mark
        out.append((segment, cursor, b))
    return [(s, x, y) for s, x, y in out if y > x]


def _merge_multicam_spans(
    spans: list[tuple[Segment, int, int]],
    timeline,
    angles_of: dict[str, list[str]],
    program_start: Fraction,
    frame_duration: Fraction,
    keep_apart: frozenset = frozenset(),
) -> list[tuple[Segment, int, int]]:
    """Yhdistää peräkkäiset samasta videolähteestä/kulmasta tulevat kehysvälit.

    ``keep_apart``: rajat, joita ei yhdistetä vaikka lähde olisi sama. Pinon
    reunassa kuva vaihtuu puolikkaan verran, vaikka lähde pysyy samana.

    Jos kaksi peräkkäistä jaksoa viittaavat samaan multicamiin ja sen samaan
    videokulmaan, ne yhdistetään yhdeksi klipiksi ennen FCPXML-vientiä. Tämä
    estää turhat leikkaukset, jotka 9:16 Smart Conform -muunnoksessa voisivat
    aiheuttaa eri rajauksen samalle kameralle.
    """
    merged: list[tuple[Segment, int, int]] = []
    for seg, a, b in spans:
        if b <= a:
            continue
        at = program_start + frame_duration * a
        mc = timeline.multicam_at(at)
        video_angle = ""
        mc_id = None
        if mc is not None:
            mc_id = mc.media_id
            own = set(mc.angle_ids)
            video_angle = next((x for x in angles_of.get(seg.angle, []) if x in own), "")

        if merged and merged[-1][2] == a and a not in keep_apart:
            prev_seg, prev_a, _ = merged[-1]
            prev_at = program_start + frame_duration * prev_a
            prev_mc = timeline.multicam_at(prev_at)
            prev_video_angle = ""
            prev_mc_id = None
            if prev_mc is not None:
                prev_mc_id = prev_mc.media_id
                prev_own = set(prev_mc.angle_ids)
                prev_video_angle = next(
                    (x for x in angles_of.get(prev_seg.angle, []) if x in prev_own), ""
                )

            # Pystyviennin puhujapalat ovat samaa kulmaa mutta eri rajaus:
            # ne ovat eri kuvia eikä niitä yhdistetä.
            if (seg.focus, seg.punch) == (prev_seg.focus, prev_seg.punch) and (
                    (mc is None and prev_mc is None) or (
                mc is not None
                and prev_mc is not None
                and mc_id == prev_mc_id
                and video_angle == prev_video_angle
            )):
                merged[-1] = (prev_seg, prev_a, b)
                continue

        merged.append((seg, a, b))
    return merged



def _pan_line(indent: str, amount: float) -> list[str]:
    """``<adjust-panner>`` yhdelle kulmalle.

    Muoto on Final Cutin oma, luettu sen itsensä kirjoittamasta
    tiedostosta: tilan nimi on merkkijono ``"1 (Stereo Left/Right)"``, ei
    numero eikä pelkkä nimi, eikä sitä olisi arvannut.
    """
    if not amount:
        return []
    return [f'{indent}<adjust-panner mode="1 (Stereo Left/Right)" '
            f'amount="{amount:g}"/>']


def _volume_lines(indent: str, points: list, low, high, mc,
                  frame_duration) -> list[str]:
    """``<adjust-volume>`` keyframeineen yhdelle kulmalle yhdessä kuvassa.

    Ajat ovat **isännän paikallisessa aikapohjassa**, samassa jossa
    ``mc-clip``in ``start`` on — ei aikajanan. Tämä on luettu Final Cutin
    itsensä kirjoittamasta tiedostosta eikä pääteltävissä: aikajanan aikoina
    jokainen piste osuisi väärään kohtaan, tiedosto kelpaisi tuontiin, ja
    vaimennus olisi jossain muualla kuin missä sen pitäisi.

    Kuvan reunoille kirjoitetaan pisteet aina kun käyrä ei ole niissä
    nollassa: ilman niitä Final Cut interpoloi kuvan alusta ensimmäiseen
    pisteeseen ja vaimennus alkaisi väärästä arvosta. Kuva joka on kokonaan
    nollassa ei saa ``adjust-volume``ia lainkaan.
    """
    from ..audio.mix import envelope_at

    if not points:
        return []
    a, b = float(low), float(high)
    inside = [(t, v) for t, v in points if a < t < b]
    edge_low = envelope_at(points, a)
    edge_high = envelope_at(points, b)
    if not inside and not edge_low and not edge_high:
        return []
    marks = [(a, edge_low), *inside, (b, edge_high)]
    lines = [f"{indent}<adjust-volume>",
             f'{indent}  <param name="amount">',
             f"{indent}    <keyframeAnimation>"]
    for when, value in marks:
        local = to_frames(mc.source_at(Fraction(when).limit_denominator(48000)),
                          frame_duration)
        lines.append(
            f'{indent}      <keyframe time="{frames_str(local, frame_duration)}" '
            f'value="{value:g}dB"/>'
        )
    lines += [f"{indent}    </keyframeAnimation>",
              f"{indent}  </param>",
              f"{indent}</adjust-volume>"]
    return lines


def _movement_plan(
    spans: list, frame_duration: Fraction, settings: "ProjectSettings | None",
) -> list[movement.Move]:
    """Mikroliikkeen suunnitelma kuville, tai tyhjä lista jos kytkin on pois.

    Kestot ovat kvantisoitujen spanien kestot sekunteina — sama luku joka
    klippiin kirjoitetaan — ja laajuus luetaan segmentin nimestä, samasta
    josta esikatselu ja avainsanakin: ``WIDE_LABEL``.
    """
    if settings is None or not settings.globals.movement:
        return []
    segs = [seg for seg, _a, _b in spans]
    split = _pieces(spans)
    return movement.plan(
        [float(frame_duration * (b - _a)) for _seg, _a, b in spans],
        [seg.label == WIDE_LABEL for seg in segs],
        style=settings.globals.movement_style,
        punches=[seg.punch for seg in segs],
        split=split,
    )


def _pieces(spans: list) -> list[bool]:
    """Pilkotun kuvan palat: punch ja sen naapurit samasta kamerasta.

    Shorts-tyylissä ne eivät pusku (koko ei saa hypätä punchin väliin), ja
    ne kehystetään omien kasvojensa mukaan eikä kameran vakaan paikan.
    """
    segs = [seg for seg, _a, _b in spans]
    return [
        seg.punch
        or (i > 0 and segs[i - 1].angle == seg.angle and segs[i - 1].punch)
        or (i + 1 < len(segs) and segs[i + 1].angle == seg.angle and segs[i + 1].punch)
        for i, seg in enumerate(segs)
    ]


def _framing_request(move: movement.Move, seg, settings, piece: bool = False) -> dict:
    """Mitä kehystäjältä kysytään tälle kuvalle mikroliikkeen kanssa.

    Paikallaan pysyvä zoomi (``extra``) lasketaan kehykseen, jotta kasvot
    pysyvät keskiviivalla; liikkuvalle kuvalle vain sen suurin zoomi
    (``headroom``) pidettävien kasvojen varaksi. Shorts-tyylissä perus-
    pala sivuun ja punch keskelle (``off_axis``).
    """
    static = not move.animated and not move.identity
    shorts = (settings is not None and settings.globals.movement
              and settings.globals.movement_style == movement.STYLE_SHORTS)
    return {
        "headroom": max(move.start_scale, move.end_scale) if move.animated else 1.0,
        "extra": move.start_scale if static else 1.0,
        "off_axis": bool(shorts and not seg.punch),
        "own": bool(shorts and piece),
    }


def _record(shots, a: int, b: int, item, file_start, shot, move: movement.Move,
            settings, lane: int = 0, square: int = 0, panel=None, partner=None,
            extras=()) -> None:
    """Kuva renderöinnin listaan: samat luvut jotka ``_transform_lines``
    kirjoittaa XML:ään, ks. ``render.py``. ``square`` on pinon merkki
    (``_square_lines``): silloin kuva on natiivikokoinen neliö. ``panel``
    on asettelun paneeli (``layout.Panel``): kuva täytetään paneeliin ja
    ``partner`` on toinen paneeli samalla ajalla."""
    if shots is None:
        return
    from ..render import Shot

    if item is None:
        shots.append(Shot(a, b, lane=lane))
        return
    if panel is not None:
        shots.append(Shot(
            start=a, end=b, path=item.path or "", file_start=float(file_start),
            width=item.width, height=item.height,
            scale0=shot.scale if shot else 1.0, scale1=shot.scale if shot else 1.0,
            pos_x=shot.pos_x if shot else 0.0, pos_y=shot.pos_y if shot else 0.0,
            fill=True, lane=lane, panel=(panel.x, panel.y, panel.w, panel.h),
            partner=partner, extras=tuple(extras),
        ))
        return
    if square:
        shots.append(Shot(
            start=a, end=b, path=item.path or "", file_start=float(file_start),
            width=item.width, height=item.height,
            scale0=1.0, scale1=1.0, pos_x=0.0, pos_y=square * SQUARE_Y,
            fill=False, lane=lane, crop=SQUARE_CROP,
        ))
        return
    base = shot.scale if shot else 1.0
    shots.append(Shot(
        start=a, end=b, path=item.path or "", file_start=float(file_start),
        width=item.width, height=item.height,
        scale0=base * move.start_scale, scale1=base * move.end_scale,
        pos_x=shot.pos_x if shot else 0.0, pos_y=shot.pos_y if shot else 0.0,
        fill=settings is not None and settings.globals.vertical, lane=lane,
    ))


def _flat_gallery_clip(res_id: str, has_audio: bool, seq_format: str, item, shot,
                       panel, lane: int, name: str, host_start: int, source: int,
                       dur: int, frame_duration: Fraction, next_id,
                       project_w: int, project_h: int) -> tuple[list[str], list[str]]:
    """Gallerian paneeli littanassa viennissä: ``(rivit, resurssit)``.

    Sama paneelinkokoinen yhdistelmä kuin monikamerassa (``_gallery_clip``),
    mutta sisällä on assetin klippi. Liitetyn klipin ``offset`` on isännän
    paikallisessa ajassa, jonka nolla on isännän ``start``.
    """
    inner = _panel_inner_of(item, shot, panel)
    if inner is None:
        return [], []
    start = frames_str(source, frame_duration)
    span = frames_str(dur, frame_duration)
    formats = _Formats()
    media_id = next_id()
    fmt_id = formats.get(panel.w, panel.h, frame_duration, next_id)
    label = f"{name} paneeli"
    if has_audio:
        opening = (f'          <asset-clip ref="{res_id}" name={quoteattr(label)} '
                   f'offset="0s" start="{start}" duration="{span}" '
                   f'format="{seq_format}" tcFormat="NDF" srcEnable="video">')
        closing = "          </asset-clip>"
    else:
        opening = (f'          <video ref="{res_id}" name={quoteattr(label)} '
                   f'offset="0s" start="{start}" duration="{span}">')
        closing = "          </video>"
    resources = [*formats.lines, *_panel_compound(
        media_id, label, fmt_id, span,
        [opening, *_panel_lines(inner, "            "), closing])]
    ax, ay = screen_layout.panel_anchor(panel, project_w, project_h)
    return [
        f'              <ref-clip lane="{lane}" ref={quoteattr(media_id)} '
        f'name={quoteattr(label)} offset="{frames_str(host_start, frame_duration)}" '
        f'duration="{span}">',
        '                <adjust-conform type="none"/>',
        f'                <adjust-transform position="{_number(ax)} {_number(ay)}"/>',
        f'                <keyword start="0s" duration="{span}" value={quoteattr(name)}/>',
        "              </ref-clip>",
    ], resources


def _gallery_tiles(count: int, project_w: int, project_h: int, stage):
    """Gallerian paneelit: koko ruudulla, tai taustan päällä reunoineen."""
    if stage is None:
        return screen_layout.gallery_panels(count, project_w, project_h)
    return screen_layout.stage_panels(count, project_w, project_h, stage.title_room)


def _stage_asset(stage, next_id, dialect: str = DIALECT_FCP) -> tuple[list[str], str]:
    """Taustakuvan ``<format>`` ja ``<asset>``: ``(rivit, assetin id)``.

    Stillillä ei ole kestoa (``0s``) eikä ruutunopeutta; formaatin nimi on se
    jonka Final Cut itse kirjoittaa kuvalle.
    """
    fmt_id, res_id = next_id(), next_id()
    item = MediaItem(
        key="stage", name=os.path.basename(stage.path), path=stage.path, src="",
        asset_duration=ZERO, has_video=True, width=stage.width,
        height=stage.height, video_sources=1)
    return [
        f'    <format id="{fmt_id}" name="FFVideoFormatRateUndefined" '
        f'width="{stage.width}" height="{stage.height}"/>',
        *_asset_lines(item, res_id, fmt_id, stage.path, dialect=dialect),
    ], res_id


def _stage_clip(stage, asset_id: str, label: str, panels: list[str], host_start: int,
                dur: int, frame_duration: Fraction, next_id,
                project_w: int, project_h: int) -> tuple[list[str], list[str]]:
    """Galleria taustakuvan päällä yhtenä klippinä lanella 1.

    Projektin kokoinen yhdistelmä: spinellä taustakuva, paneelit sen päällä
    laneilla 1–4. Ohjelman spinen kuva ei kelpaa paneeliksi, koska sen yli
    menevä osa peittäisi taustan (ilman taustaa naapuripaneelit peittävät
    sen). Yhtenä klippinä se ei myöskään vie laneja 2–4 reaktioilta,
    korteilta ja inserteiltä, ja sen voi Final Cutissa siirtää tai poistaa
    kerralla: alla on tavallinen lähikuva.
    """
    span = frames_str(dur, frame_duration)
    formats = _Formats()
    media_id = next_id()
    fmt_id = formats.get(project_w, project_h, frame_duration, next_id)
    name = f"{label} tausta"
    resources = [*formats.lines, *_panel_compound(media_id, name, fmt_id, span, [
        f'          <video ref="{asset_id}" '
        f'name={quoteattr(os.path.basename(stage.path))} '
        f'offset="0s" start="0s" duration="{span}">',
        '            <adjust-conform type="fill"/>',
        *panels,
        "          </video>"])]
    return [
        f'              <ref-clip lane="1" ref={quoteattr(media_id)} '
        f'name={quoteattr(name)} offset="{frames_str(host_start, frame_duration)}" '
        f'duration="{span}">',
        f'                <keyword start="0s" duration="{span}" value={quoteattr(label)}/>',
        "              </ref-clip>",
    ], resources


def _record_stage(shots, stage, panels: list) -> None:
    """Taustallinen galleria renderöintiin: ensimmäinen paneeli kantaa muut."""
    if shots is None or not panels:
        return
    shots.append(replace(panels[0], extras=tuple(panels[1:]), backdrop=stage.path))


def _record_panel(item, shot, panel, a: int, b: int, at):
    """Gallerian paneeli renderöintiä varten (``render.Shot.extras``)."""
    from ..render import Shot

    return Shot(start=a, end=b, path=item.path or "",
                file_start=float(item.file_time_at(at)),
                width=item.width, height=item.height,
                scale0=shot.scale if shot else 1.0, scale1=shot.scale if shot else 1.0,
                pos_x=shot.pos_x if shot else 0.0, pos_y=shot.pos_y if shot else 0.0,
                fill=True, panel=(panel.x, panel.y, panel.w, panel.h))


def _move_after(shot, move: movement.Move) -> movement.Move:
    """Paikallaan pysyvä zoomi on jo kehyksessä; sitä ei kerrota toiseen kertaan."""
    if shot is not None and not move.animated:
        return _NO_MOVE
    return move


def _transform_lines(
    shot: "reframe.Reframe | None",
    move: movement.Move,
    frames: int,
    frame_duration: Fraction,
    indent: str,
    conform: bool = False,
    origin: int = 0,
) -> list[str]:
    """``<adjust-transform>`` yhdelle kuvalle: kehystys ja liike samassa.

    ``conform`` on pystyvienti: kuvalle kirjoitetaan ensin
    ``<adjust-conform type="fill"/>`` (Spatial Conform «Fill»), kuten Final
    Cutin oma pystypohja sen kirjoittaa, ja kehystyksen skaala on suhteessa
    täytettyyn kokoon. Se kirjoitetaan jokaiselle kuvalle, myös laajalle ja
    mittaamattomalle: ilman sitä kuva jäisi letterboxiin.

    Final Cutissa on vain yksi ``adjust-transform``, joten pystyviennin
    kehystys ja mikroliike sulautetaan yhdeksi muodoksi: kehystys on
    perusluku ja liike kerrotaan sen päälle. Staattinen kohde on
    attribuutti, liike on ``<param name="scale">`` keyframeineen, ja
    siirto pysyy attribuuttina keyframien rinnalla koska se ei liiku —
    Apple esittää saman muodon omassa esimerkissään: keyframen arvo
    ohittaa attribuutin, arvo on x-y-pari murto-osana (1 = 100 %), ja
    ajat ovat klipin omaa aikaa nollasta kestoon, sama paikallinen
    aikakanta kuin ``adjust-volume``n keyframeilla. Interpolaatio jätetään
    DTD:n oletukseen (``curve="smooth"``): pehmeä käyrä on juuri se mikä
    erottaa valekameran lineaarisesta zoomista.

    Mitään ei kirjoiteta, kun kehystystä ei ole ja liike on identtinen:
    tyhjä asetus olisi Final Cutille asetus siinä missä mikä tahansa,
    samasta syystä kuin panoroinnissa.
    """
    base = shot.scale if shot else 1.0
    fill = [f'{indent}<adjust-conform type="fill"/>'] if conform else []
    if not move.animated and shot is None and move.identity:
        return fill

    def _pair(value: float) -> str:
        return f"{_number(value)} {_number(value)}"

    pos = f' position="{_number(shot.pos_x)} {_number(shot.pos_y)}"' if shot else ""
    start = base * move.start_scale
    if not move.animated:
        return [*fill, f'{indent}<adjust-transform scale="{_pair(start)}"{pos}/>']
    end = base * move.end_scale
    return [
        *fill,
        f"{indent}<adjust-transform{pos}>",
        f'{indent}  <param name="scale">',
        f"{indent}    <keyframeAnimation>",
        f'{indent}      <keyframe time="{frames_str(origin, frame_duration)}" '
        f'value="{_pair(start)}"/>',
        f'{indent}      <keyframe time="{frames_str(origin + frames, frame_duration)}" '
        f'value="{_pair(end)}"/>',
        f"{indent}    </keyframeAnimation>",
        f"{indent}  </param>",
        f"{indent}</adjust-transform>",
    ]


def _span_reframe(reframer, item, seg, t0: Fraction, t1: Fraction,
                  headroom: float = 1.0, extra: float = 1.0, off_axis: bool = False,
                  own: bool = False):
    """Pystyviennin kehystys yhdelle spanille, tai ``None``.

    Laajat jätetään kehyksittä: huoneen rajaus ei ole mittaus eikä
    mielipide, joten sitä ei arvata — ne saavat letterboxin. Mittaamaton
    lähikuva saa saman kohtelun, ja viennin varoitukset kertovat montako
    jäi ilman (sama sääntö kuin reaktiokuvissa: hiljaisuus on tämän
    projektin toistuvin vika).
    """
    if reframer is None or item is None:
        return None
    return reframer.from_item(item, float(t0), float(t1), focus=seg.focus,
                              headroom=headroom, extra=extra, off_axis=off_axis,
                              own=own)


# Liikkeen identtisyys, kun kytkin on pois päältä: kehystys kysytään
# silti, ja sulautettu muoto palauttaa pelkän kehystyksen.
_NO_MOVE = movement.Move(1.0, 1.0)


def _mc_sources(
    video_angle: str,
    audio_angles: list[tuple],
    roles: dict[str, str],
    raw_angles: dict[str, str] | None = None,
    pans: dict[str, float] | None = None,
    ducks: dict[str, list] | None = None,
    span: tuple | None = None,
    mc=None,
    frame_duration=None,
    transform: list[str] | None = None,
    video_speakers: list[str] | None = None,
    video_silent: list[str] | None = None,
    passthrough: list[str] | None = None,
) -> list[str]:
    """``<mc-source>``-rivit: yksi kuva, loput ääntä omilla rooleillaan.

    ``passthrough`` ovat kulmat jotka soivat sellaisenaan (``srcEnable="audio"``,
    ei rooleja): lähteen oma ääni kun yksikään mikki ei ole roolitettu.

    Kuvakulman oma ääni kytketään pois samalla tavalla kuin Final Cut sen
    kirjoittaa: rooli jää näkyviin mutta ``active="0"``.

    ``video_speakers`` ovat puhujat joiden mikki on **samassa kulmassa**
    kuin kuva ja soi siitä — tahdistettu monikamera, jossa kulma on kamera
    ja mikki (tai useampi) yhdessä. Silloin kulma on ``srcEnable="all"``:
    kameran rooli pois, mikkien roolit päälle omine panorointeineen ja
    vaimennuksineen. Ilman tätä kuvassa oleva puhuja ei kuulunut lainkaan.

    ``audio_angles`` on ``(kulma, puhujat, hiljaiset)``: kulma kerran,
    kaikki siitä soivat mikit sen sisällä. ``hiljaiset`` (ja
    ``video_silent``) ovat kulman mikit jotka soivat toisesta kulmasta;
    niiden rooli kirjoitetaan pois päältä eikä jätetä mainitsematta, sillä
    mainitsematon rooli voi soida. Pelkkä puhujan nimi merkkijonona käy
    yhä yhden mikin kulmaksi.

    ``raw_angles`` lisää jokaisen käsitellyn mikin viereen saman kulman
    raakana ja vaimennettuna. Oma aliroolinsa siksi, että jos sen kytkee
    päälle, sitä pitää voida säätää erikseen — muuten se summautuisi
    käsitellyn kanssa samaan liukuun.

    ``transform`` on kuvakulman ``adjust-transform`` (mikroliike). Se tulee
    roolin jälkeen, koska DTD vaatii järjestyksen: ``mc-source
    (audio-role-source*, %intrinsic-params-video;, …)``. Koko ``mc-clip``in
    muunnos ei ole vaihtoehto — se ei mahdu DTD:hen lainkaan.
    """

    def mic_role(speaker: str) -> list[str]:
        role = f"dialogue.{sanitize_role(speaker)}"
        # Panorointi kulmakohtaisesti, ``audio-role-source``in sisään.
        # Koko ``mc-clip``in panorointi siirtäisi kaikki kulmat yhdessä,
        # mikä ei ole panorointi vaan miksauspöydän kääntäminen. Rakenne on
        # tarkistettu Final Cutin itsensä kirjoittamasta tiedostosta, ei
        # DTD:stä: DTD sallii senkin mitä sovellus ei koskaan kirjoita.
        pan = float((pans or {}).get(speaker, 0.0))
        inner = _pan_line("                  ", pan)
        # Vaimennus samaan paikkaan kuin panorointi: kulmakohtaisesti.
        # Koko klipin äänenvoimakkuus vaimentaisi molemmat puhujat, mikä on
        # päinvastoin kuin vaimennuksen tarkoitus.
        if span is not None and mc is not None:
            inner = _volume_lines("                  ",
                                  (ducks or {}).get(speaker, []),
                                  span[0], span[1], mc, frame_duration) + inner
        if not inner:
            return [f"                <audio-role-source role={quoteattr(role)}/>"]
        return [
            f"                <audio-role-source role={quoteattr(role)}>",
            *inner,
            "                </audio-role-source>",
        ]

    def off_roles(speakers) -> list[str]:
        return [
            "                <audio-role-source "
            f'role={quoteattr(f"dialogue.{sanitize_role(x)}")} active="0"/>'
            for x in speakers
        ]

    def twin_lines(angle_id: str, speakers) -> list[str]:
        twin = (raw_angles or {}).get(angle_id)
        if not twin:
            return []
        # ``srcEnable="none"``, ei ``"audio"`` + ``active="0"``.
        #
        # Final Cut ei kirjoita jälkimmäistä yhdistelmää koskaan: sen
        # omassa monikamerassa mykkä kulma on ``none`` tai ``video`` ja
        # ``active="0"``, äänessä oleva ``audio`` ja ``active="1"``.
        # Meidän ``audio`` + ``active="0"`` on ristiriita jonka Final Cut
        # ratkaisee ``srcEnable``in hyväksi — kulma soi, vaikka rooli
        # sanoo toista. Se ei näy virheenä eikä tuonnissa, vaan siinä
        # että raaka kaksonen summautuu käsitellyn päälle.
        #
        # ``none`` jättää kulman silti näkyviin Audio Configurationiin,
        # rastittamattomana: sieltä sen saa päälle kun sitä tarvitsee.
        return [
            f'              <mc-source angleID={quoteattr(twin)} srcEnable="none">',
            *off_roles(f"{x} {RAW_TAG}" for x in speakers),
            "              </mc-source>",
        ]

    lines: list[str] = []
    speakers = list(video_speakers or [])
    if video_angle:
        role = roles.get(video_angle, "dialogue.dialogue-1")
        mic_roles = {f"dialogue.{sanitize_role(x)}" for x in speakers}
        lines += [
            f"              <mc-source angleID={quoteattr(video_angle)} "
            f'srcEnable="{"all" if speakers else "video"}">',
            *([f'                <audio-role-source role={quoteattr(role)} active="0"/>']
              if role not in mic_roles else []),
            *(line for x in speakers for line in mic_role(x)),
            *off_roles(video_silent or []),
            *(transform or []),
            "              </mc-source>",
        ]
        if speakers:
            lines += twin_lines(video_angle, speakers)
    for entry in audio_angles:
        angle_id, playing = entry[0], entry[1]
        playing = [playing] if isinstance(playing, str) else list(playing)
        quiet = list(entry[2]) if len(entry) > 2 else []
        lines += [
            f'              <mc-source angleID={quoteattr(angle_id)} '
            'srcEnable="audio">',
            *(line for x in playing for line in mic_role(x)),
            *off_roles(quiet),
            "              </mc-source>",
            *twin_lines(angle_id, playing),
        ]
    for angle_id in passthrough or []:
        lines.append(f'              <mc-source angleID={quoteattr(angle_id)} srcEnable="audio"/>')
    return lines


def _redirect_asset(asset, path: str) -> None:
    """Ohjaa assetin toiseen tiedostoon.

    Kaksi asiaa on poistettava, ja molemmat voittavat ``src``:n hiljaa.

    ``<bookmark>`` on macOS:n tiedostoviite, joka osoittaa alkuperäiseen
    tiedostoon riippumatta siitä mitä ``src`` sanoo.

    ``uid`` on median **tunnus**. Final Cut tunnistaa median siitä eikä
    polusta: jos kirjastossa on jo media samalla tunnuksella, se käyttää
    sitä eikä katso ``src``:ää lainkaan. Redirect jättää tunnuksen ennalleen,
    jolloin käsitelty tiedosto väittää olevansa sama media kuin
    käsittelemätön — ja koska kaksonen kantaa samaa tunnusta ja lisäksi
    bookmarkin, Final Cut yhdistää ne yhdeksi ja valitsee raa'an.

    Näin kävi: vienti kuulosti oikealta ja mittasi -43 LUFS, koska jokainen
    «käsitelty» kulma soitti raakaa ääntä. Ristikorrelaatio valmiiseen
    videoon oli raakaan +0,958 ja käsiteltyyn +0,883.

    Tunnus poistetaan, jolloin Final Cut laskee sen uudesta tiedostosta.
    Kaksosen tunnus jää — se osoittaa oikeasti alkuperäiseen mediaan.
    """
    rep = asset.find("media-rep")
    if rep is None:
        return
    rep.set("src", file_url(path))
    for bookmark in rep.findall("bookmark"):
        rep.remove(bookmark)
    if "uid" in asset.attrib:
        del asset.attrib["uid"]


def _room_asset(source, res_id: str, path: str, label: str = "tilaääni"):
    """Tilaäänestä oma ``<asset>`` kameran assetin pohjalta.

    Ajat peritään lähteestä, koska käsitelty tiedosto on näytteelleen saman
    pituinen. Kuvaan liittyvät tiedot jätetään pois: tilaääni on WAV.
    """
    from xml.etree import ElementTree as ET  # paikallinen: vain tämä tarvitsee

    asset = ET.Element("asset")
    asset.set("id", res_id)
    asset.set("name", (source.get("name", "") or "Tilaääni") + f" {label}")
    for name in ("start", "duration", "audioSources", "audioChannels", "audioRate"):
        if source.get(name):
            asset.set(name, source.get(name))
    asset.set("hasAudio", "1")
    asset.set("audioSources", "1")
    if not path:
        # Kameran oma ääni (ohjelmaraita ilman käsittelyä): sama tiedosto ja
        # aikakoodi kuin kuvalla, vain ääni.
        rep = source.find("media-rep")
        src = rep.get("src") if rep is not None else source.get("src", "")
        ET.SubElement(asset, "media-rep", {"kind": "original-media", "src": src})
        return asset
    # Käsitelty WAV alkaa nollasta eikä peri kameran aikakoodia (``_wav_item``).
    asset.set("start", "0s")
    # Kirjoitetaan monona, joten kanavamäärä ei peri kameran arvoa.
    asset.set("audioChannels", "1")
    ET.SubElement(asset, "media-rep", {"kind": "original-media", "src": file_url(path)})
    return asset


def _raw_twins(resources, redirects: dict[str, str]) -> dict[str, str]:
    """Käsittelemätön ääni omaksi, vaimennetuksi kulmakseen.

    Käsitelty ääni ohjataan assetin ``src``:llä, jolloin alkuperäiseen ei jää
    viittausta. Se on peruuttamatonta silloin kun leikkaus on jo tehty Final
    Cutissa: liitännäisen jälki kuullaan vasta kuuntelemalla, eikä raakaa
    ääntä saa siinä vaiheessa enää takaisin ilman uutta vientiä, joka ei tuo
    tehtyä työtä mukanaan. Siksi rinnalle kirjoitetaan sama kulma raakana.

    Kulma **kopioidaan** ennen ohjausta eikä rakenneta uudestaan: kopio perii
    ajat ja ``<bookmark>``in sellaisenaan, joten se osoittaa alkuperäiseen
    tiedostoon ja on synkassa näytteen tarkkuudella. Vain ``angleID``,
    näkyvä nimi ja assettiviittaukset muuttuvat.

    Kaksonen on ``active="0"``: se on varakopio, ei toinen mikki. Palauttaa
    ``alkuperäinen angleID -> raa'an angleID``.
    """
    from copy import deepcopy

    if not redirects:
        return {}
    by_id = {a.get("id", ""): a for a in resources.iter("asset")}
    twins: dict[str, str] = {}
    for asset_id in redirects:
        asset = by_id.get(asset_id)
        if asset is None:
            continue
        copy = deepcopy(asset)
        res_id = _next_resource_id(resources)
        copy.set("id", res_id)
        copy.set("name", f"{asset.get('name', '')} {RAW_TAG}".strip())
        resources.append(copy)
        twins[asset_id] = res_id

    angles: dict[str, str] = {}
    for multicam in resources.iter("multicam"):
        used = {a.get("angleID", "") for a in multicam.findall("mc-angle")}
        for angle in list(multicam.findall("mc-angle")):
            refs = {
                clip.get("ref", "") for clip in angle.iter() if clip.get("ref") in twins
            }
            if not refs:
                continue
            angle_id = angle.get("angleID", "")
            twin = f"{angle_id}-{RAW_TAG}"
            index = 2
            while twin in used:
                twin = f"{angle_id}-{RAW_TAG}{index}"
                index += 1
            used.add(twin)
            copy = deepcopy(angle)
            copy.set("angleID", twin)
            copy.set("name", f"{angle.get('name', '')} {RAW_TAG}".strip())
            for clip in copy.iter():
                ref = clip.get("ref")
                if ref in twins:
                    clip.set("ref", twins[ref])
            multicam.append(copy)
            angles[angle_id] = twin
    return angles


def _stamp_angle_roles(resources, mic_assets: dict[str, str], raw_angles: dict) -> None:
    """Antaa mikkikulmalle sen oman aliroolin.

    Kaksi tapaa, ja vain toinen toimii. ``asset-clip``in ``audioRole`` on
    se ilmeinen, ja monikameran kulmassa Final Cut **ohittaa sen**: kulman
    ääni jää oletusaliroolille ``dialogue.dialogue-1``, jolle se sijoittaa
    kaikki dialogit. Silloin ``mc-source``in ``audio-role-source`` osoittaa
    rooliin jota kulmassa ei ole, eikä ``active="0"`` osu mihinkään.

    Toimiva tapa on ``<audio-channel-source>``, joka nimeää komponentin
    kanavittain. Mitattu tuomalla molemmat Final Cutiin: ``audioRole``
    yksin näyttää «Dialogue-1», ``audio-channel-source`` näyttää «Nyman».
    Molemmat kirjoitetaan silti, koska niin se testattiin eikä
    ``audioRole``ista ole haittaa.

    Roolin nimi rakennetaan tässä samalla tavalla kuin ``_mc_sources``issa,
    muuten ne eroavat taas.

    Leima menee **mikin klippiin**, ei koko kulmaan: ``mic_assets`` on
    assetin id -> puhuja. Tahdistetussa kulmassa (kamera + mikki) kameran
    ääni on vaiennettu joko -96 dB:llä tai roolilla ``dialogue.dialogue-1``;
    jos kamerakin saisi mikin roolin, rooliin perustuva vaiennus ei enää
    osuisi siihen ja kameran oma ääni soisi mikin päällä. Raaka kaksonen
    on kopio kulmasta, joten sen klipit vastaavat alkuperäisen klippejä
    järjestyksessä, ja puhuja luetaan alkuperäisestä.
    """
    if not mic_assets:
        return

    from xml.etree import ElementTree as ET  # paikallinen: vain tämä tarvitsee

    channels = {
        a.get("id", ""): a.get("audioChannels") or "1" for a in resources.iter("asset")
    }
    by_angle = {a.get("angleID", ""): a
                for multicam in resources.iter("multicam")
                for a in multicam.findall("mc-angle")}
    twin_of = {twin: origin for origin, twin in (raw_angles or {}).items()}

    def speaker_of(clip) -> str:
        """Klipin puhuja; viitteetön kääre saa sisältämänsä mikin puhujan."""
        if clip.get("ref"):
            return mic_assets.get(clip.get("ref", ""), "")
        return next((mic_assets[c.get("ref")] for c in clip.iter()
                     if c.get("ref") in mic_assets), "")

    for multicam in resources.iter("multicam"):
        for angle in multicam.findall("mc-angle"):
            angle_id = angle.get("angleID", "")
            origin = by_angle.get(twin_of.get(angle_id, angle_id), angle)
            for clip, source in zip(angle.iter(), origin.iter(), strict=True):
                if clip.tag not in ("asset-clip", "audio", "clip"):
                    continue
                speaker = speaker_of(source)
                if not speaker:
                    continue
                if angle_id in twin_of:
                    speaker = f"{speaker} {RAW_TAG}"
                role = f"dialogue.{sanitize_role(speaker)}"
                clip.set("audioRole", role)
                sources = clip.findall("audio-channel-source")
                if sources:
                    for source in sources:
                        source.set("role", role)
                    continue
                try:
                    count = max(1, int(channels.get(clip.get("ref", ""), "1")))
                except ValueError:
                    count = 1
                source = ET.Element("audio-channel-source")
                source.set("srcCh", ", ".join(str(i + 1) for i in range(count)))
                source.set("role", role)
                # Sisältömallin järjestys: audio-channel-source tulee
                # markkereiden jälkeen ja suodattimien edelle. Kulman klipissä
                # ei ole kumpiakaan, joten loppuun lisääminen riittää.
                clip.append(source)


def _next_resource_id(resources) -> str:
    """Vapaa resurssi-id kopioidusta lohkosta."""
    used = {child.get("id", "") for child in resources.iter()}
    index = 1
    while f"a{index}" in used:
        index += 1
    return f"a{index}"


def _find_seq_format(
    root,
    resources,
    frame_duration: Fraction | None = None,
    width: int = 1920,
    height: int = 1080,
) -> str:
    """Etsii sekvenssille kelvollisen kuvaformaatin id:n.

    Projektin sekvenssi voittaa jos sen ruutunopeus **ja mitat** täsmäävät —
    pelkkä ruutunopeus palautti 16:9-formaatin pystyprojektiin, mikä olisi
    vaientanut projektin geometrian hiljaa. Jos mikään formaatti ei täsmää,
    luodaan resources-lohkoon uusi pyydetymittojen formaatti.
    """
    formats = {f.get("id"): f for f in resources.findall("format")}

    def is_valid_video_format(fmt_id: str) -> bool:
        if not fmt_id or fmt_id not in formats:
            return False
        fmt = formats[fmt_id]
        if fmt.get("name") == "FFVideoFormatRateUndefined":
            return False
        if frame_duration is not None:
            fd = parse_time(fmt.get("frameDuration"), ZERO)
            if fd != frame_duration:
                return False
        if width and height and (
            fmt.get("width") != str(width) or fmt.get("height") != str(height)
        ):
            return False
        return bool(fmt.get("frameDuration"))

    # 1. Projekti ensin
    for project in root.iter("project"):
        seq = project.find("sequence")
        if seq is not None and is_valid_video_format(seq.get("format", "")):
            return seq.get("format", "")

    # 2. Event-tason sekvenssit (ei resources-lohkon sisäiset)
    for event in root.iter("event"):
        for seq in event.iter("sequence"):
            if is_valid_video_format(seq.get("format", "")):
                return seq.get("format", "")

    # 3. Multicam-elementit
    for mc in root.iter("multicam"):
        if is_valid_video_format(mc.get("format", "")):
            return mc.get("format", "")

    # 4. Video-assetit
    for asset in resources.findall("asset"):
        if asset.get("hasVideo") == "1" and is_valid_video_format(asset.get("format", "")):
            return asset.get("format", "")

    # 5. Mikä tahansa kelvollinen kuvaformaatti resources-lohkossa
    for fmt_id in formats:
        if fmt_id and is_valid_video_format(fmt_id):
            return fmt_id

    # Jos frame_duration on annettu mutta mikään formaatti ei täsmännyt, luodaan uusi
    if frame_duration is not None:
        from xml.etree import ElementTree as ET

        fmt_id = _next_resource_id(resources)
        attrs = {
            "id": fmt_id,
            "frameDuration": format_time(frame_duration),
            "width": str(width or 1920),
            "height": str(height or 1080),
            "colorSpace": "1-1-1 (Rec. 709)",
        }
        name = format_name(width or 1920, height or 1080, frame_duration)
        if name and name != "FFVideoFormatRateUndefined":
            attrs["name"] = name
        fmt_elem = ET.Element("format", attrs)
        resources.append(fmt_elem)
        return fmt_id

    # Viimeinen oljenkorsi
    seq = root.find(".//project/sequence") or root.find(".//sequence")
    return seq.get("format", "") if seq is not None else ""


def _source_resources(
    path: str,
    redirects: dict[str, str] | None = None,
    room: list[tuple[str, str]] | None = None,
    mic_assets: dict[str, str] | None = None,
    frame_duration: Fraction | None = None,
    width: int = 1920,
    height: int = 1080,
    package: tuple[list, list] | None = None,
) -> tuple[str, str, str, dict[str, str], dict[str, str], dict[str, str]]:
    """Lähde-XML:n ``<resources>``, versio, sekvenssin formaatti ja tilaääni-id:t.

    Multicam-määrittelyä ei rakenneta uudestaan vaan se kopioidaan: kulmien
    angleID:t ja assettien synkkaus ovat juuri se osa, jota ei saa muuttaa.
    Käsitelty ääni ohjataan paikalleen tätä kopiota muokkaamalla, jolloin
    kaikki muu säilyy koskemattomana.
    """
    from xml.etree import ElementTree as ET  # paikallinen: vain tämä tarvitsee

    tree = ET.parse(path)
    root = tree.getroot()
    resources = root.find("resources")
    if resources is None:
        raise WriteError(t("write.no_resources"))
    seq_format = _find_seq_format(
        root, resources, frame_duration=frame_duration, width=width, height=height
    )

    # Raakakulmat ennen ohjausta: kopio perii alkuperäisen ``src``:n ja
    # ``<bookmark>``in, eikä ohjattua tiedostoa tarvitse arvata takaisin.
    raw_angles = _raw_twins(resources, redirects or {})
    _stamp_angle_roles(resources, mic_assets or {}, raw_angles)

    by_id = {a.get("id", ""): a for a in resources.iter("asset")}
    for asset_id, target in (redirects or {}).items():
        asset = by_id.get(asset_id)
        if asset is not None:
            _redirect_asset(asset, target)

    room_ids: dict[str, str] = {}
    for entry in room or []:
        asset_id, target = entry[0], entry[1]
        role = entry[2] if len(entry) > 2 else ROOM_ROLE
        source = by_id.get(asset_id)
        if source is None:
            continue
        res_id = _next_resource_id(resources)
        label = "tilaääni" if role == ROOM_ROLE else "ohjelma"
        resources.append(_room_asset(source, res_id, target, label))
        room_ids[asset_id] = res_id

    package_ids: dict[str, str] = {}
    if package is not None:
        package_ids = _package_assets(
            package[0], package[1], resources, frame_duration or Fraction(1, 25)
        )

    body = ET.tostring(resources, encoding="unicode")
    return body, root.get("version", "1.10"), seq_format, room_ids, raw_angles, package_ids


def _room_lines(
    timeline,
    room,
    room_ids,
    frame_duration,
    program_start,
    program_end,
    parent_start_frames,
) -> list[str]:
    """Tilaääni liitettynä klippinä. Sama aikasääntö kuin littanan mikeillä.

    Tilaääni ei ole kulma vaan oma tiedostonsa: kuvakulma vaihtuu joka
    leikkauksessa, tilaäänen on jatkuttava yli niiden.
    """
    lines: list[str] = []
    by_key = timeline.media_by_key()
    for entry in room:
        key, path = entry[0], entry[1]
        role = entry[2] if len(entry) > 2 else ROOM_ROLE
        label = "tilaääni" if role == ROOM_ROLE else "ohjelma"
        item = by_key.get(key)
        if item is None or item.asset_id not in room_ids:
            continue
        # Kaikki osat ovat samaa tilaääntä eivätkä mene päällekkäin, joten ne
        # kuuluvat samalle lanelle. Oma lane per osa näyttäisi Final Cutissa
        # monelta eri raidalta.
        lane = -1
        res_id = room_ids[item.asset_id]
        for placement in item.placements:
            clip_start = max(placement.offset, program_start)
            clip_end = min(placement.end, program_end)
            if clip_end <= clip_start:
                continue
            off = to_frames(clip_start - program_start, frame_duration)
            dur = to_frames(clip_end - clip_start, frame_duration)
            if dur <= 0:
                continue
            src = to_frames(
                _lane_source_time(item, placement, clip_start, processed=bool(path)),
                frame_duration)
            lines.append(
                f'              <asset-clip ref="{res_id}" lane="{lane}" '
                f'offset="{frames_str(parent_start_frames + off, frame_duration)}" '
                f"name={quoteattr(item.name + ' ' + label)} "
                f'start="{frames_str(src, frame_duration)}" '
                f'duration="{frames_str(dur, frame_duration)}" '
                f"audioRole={quoteattr(role)}/>"
            )
    return lines


def _package_asset(clip, res_id: str, fmt_id: str | None):
    """Paketin ulkoisesta tiedostosta oma ``<asset>``-resurssi.

    Toisin kuin tilaääni, paketin tiedostot eivät johdu lähteen assetista,
    joten resurssi rakennetaan tyhjästä. Kortit ovat pelkkää kuvaa (alfa-
    elokuvan mahdollinen ääni jätetään pois, ks. `_video_only`), pohjat
    pelkkää ääntä.
    """
    from xml.etree import ElementTree as ET  # paikallinen: vain tämä tarvitsee

    asset = ET.Element("asset")
    asset.set("id", res_id)
    asset.set("name", clip.name)
    asset.set("start", "0s")
    asset.set("duration", format_time(clip.duration))
    if fmt_id is not None:
        asset.set("hasVideo", "1")
        asset.set("videoSources", "1")
        asset.set("format", fmt_id)
    else:
        asset.set("hasAudio", "1")
        asset.set("audioSources", "1")
        asset.set("audioChannels", str(max(1, clip.channels)))
        asset.set("audioRate", str(clip.rate))
    ET.SubElement(asset, "media-rep", {"kind": "original-media", "src": file_url(clip.path)})
    return asset


def _package_assets(video, audio, resources, frame_duration) -> dict[str, str]:
    """Paketin klippien resurssit kopioidun lohkon perään; palauttaa kind -> id."""
    from xml.etree import ElementTree as ET  # paikallinen: vain tämä tarvitsee

    ids: dict[str, str] = {}
    for clip in video:
        fmt = ET.SubElement(resources, "format")
        fmt_id = _next_resource_id(resources)
        fmt.set("id", fmt_id)
        fmt.set("width", str(clip.width))
        fmt.set("height", str(clip.height))
        # Kortin formaatti seuraa kortin omaa ruutunopeutta: 30 fps kortti
        # 25 fps projektissa saisi projektin frameDurationin, ja Final Cut
        # venyttäisi kortin keston. Mittaamaton (0) käyttää projektin.
        own_fps = getattr(clip, "fps", 0.0)
        step = (
            Fraction(1, 1) / Fraction(own_fps).limit_denominator(100_000)
            if own_fps > 0
            else frame_duration
        )
        fmt.set("frameDuration", frames_str(1, step))
        res_id = _next_resource_id(resources)
        resources.append(_package_asset(clip, res_id, fmt_id))
        ids[clip.kind] = res_id
    for clip in audio:
        res_id = _next_resource_id(resources)
        resources.append(_package_asset(clip, res_id, None))
        ids[clip.kind] = res_id
    return ids


def _package_lines(
    video,
    audio,
    res_ids: dict[str, str],
    frame_duration,
    program_start,
    parent_start_frames: int,
) -> list[str]:
    """Paketin kortit ja pohjat liitettyinä klippeinä. Sama aikasääntö kuin
    tilaäänellä: offset on isäntäklipin paikallisessa aikapohjassa, ja
    pohjan ``adjust-volume``-keyframet klipin omassa aikapohjassa."""
    lines: list[str] = []

    def placement(clip):
        off = to_frames(clip.start - program_start, frame_duration)
        dur = to_frames(clip.duration, frame_duration)
        return off, dur

    for clip in video:
        if clip.kind not in res_ids:
            continue
        off, dur = placement(clip)
        if dur <= 0:
            continue
        lines.append(
            f'              <asset-clip ref="{res_ids[clip.kind]}" lane="{clip.lane}" '
            f'offset="{frames_str(parent_start_frames + off, frame_duration)}" '
            f"name={quoteattr(clip.name)} "
            f'start="{frames_str(0, frame_duration)}" '
            f'duration="{frames_str(dur, frame_duration)}"/>'
        )
    for clip in audio:
        if clip.kind not in res_ids:
            continue
        off, dur = placement(clip)
        if dur <= 0:
            continue
        attrs = (
            f'              <asset-clip ref="{res_ids[clip.kind]}" lane="{clip.lane}" '
            f'offset="{frames_str(parent_start_frames + off, frame_duration)}" '
            f"name={quoteattr(clip.name)} "
            f'start="{frames_str(0, frame_duration)}" '
            f'duration="{frames_str(dur, frame_duration)}" '
            f"audioRole={quoteattr(clip.role)}"
        )
        if not clip.curve:
            lines.append(attrs + "/>")
            continue
        indent = "              "
        lines.append(attrs + ">")
        lines.append(f"{indent}  <adjust-volume>")
        lines.append(f'{indent}    <param name="amount">')
        lines.append(f"{indent}      <keyframeAnimation>")
        for when, db in clip.curve:
            local = to_frames(
                Fraction(when).limit_denominator(48000) - clip.start, frame_duration
            )
            lines.append(
                f'{indent}        <keyframe time="{frames_str(local, frame_duration)}" '
                f'value="{clip.base_gain_db + db:g}dB"/>'
            )
        lines.append(f"{indent}      </keyframeAnimation>")
        lines.append(f"{indent}    </param>")
        lines.append(f"{indent}  </adjust-volume>")
        lines.append(f"{indent}</asset-clip>")
    return lines


# Reaktiokuvien lane. Mikit ja kaksoset ovat negatiivisilla, joten
# positiivinen on vapaa — ja kuva peittää spinen vain ylempänä.
REACTION_LANE = 1

# Vara-neliö pinolle kun lähteen kokoa ei tiedetä (muuten pinon puolikas on
# ``layout.stack_panel`` ja kehystetään kasvoihin): kaksi 1080 px neliötä
# 1920 px korkean kuvan päällä. Lähde on 1920×1080, joten neliö jättää 420 px
# = 21.875 % leveydestä (``Shot.crop``, renderöinti) pois kummaltakin reunalta.
# Final Cutissa rajaus jätetään pois (``layout.fcp_panel``): paneeli näyttää
# keskeltä 1080 px viipaleen. Keskipisteet ovat ±540 px = ±28.125 % (1 % =
# 19.2 px).
SQUARE_CROP = 21.875
SQUARE_Y = 28.125


def _reaction_span(reaction, program_start, program_end, frame_duration):
    """Reaktion osuus ohjelmasta: (alku, loppu, kesto kehyksinä), tai None
    kun siitä ei jää mitään näytettäväksi."""
    start = max(reaction.start, program_start)
    end = min(reaction.end, program_end)
    if end <= start:
        return None
    dur = to_frames(end - start, frame_duration)
    if dur <= 0:
        return None
    return start, end, dur


def _stack_plan(reactions, roles, timeline, angles_of, program_start, program_end,
                frame_duration, settings,
                panels_at=None) -> dict[int, tuple[int, int, int]]:
    """Mitkä reaktiot ovat pinoja: ``{reaktion indeksi: (a, b, merkki)}``,
    ``a`` ja ``b`` kehyksinä ohjelman alusta.

    Pino on kaksi kuvaa yhtä aikaa ruudussa, joten joka reaktio, joka
    piirretään lanelle 1, on pino. Laaja kuva jää vain jos ``wide_reactions``
    on päällä. Merkki vuorottelee: ensimmäinen reaktio on ylhäällä (+1),
    seuraava alhaalla (−1). Ilman pystyvientiä pinoja ei ole.

    ``panels_at``: reaktio jonka isäntäkuva on paneeliasettelussa ei ole
    pino vaan vaihtaa alapaneelin kuvan, joten se jää pois.

    Ehdot ovat samat kuin ``_reaction_clips``in, koska pino joka ei piirry
    jättäisi pohjakuvan puolikkaan tyhjäksi.
    """
    if settings is None or not settings.globals.vertical or roles is None:
        return {}
    plan: dict[int, tuple[int, int, int]] = {}
    for index, reaction in enumerate(reactions or []):
        shot_key = getattr(reaction, "shot", "")
        if settings.globals.wide_reactions and shot_key == roles.wide_key:
            continue
        key = shot_key or roles.closes.get(reaction.speaker)
        span = _reaction_span(reaction, program_start, program_end, frame_duration)
        if not key or span is None:
            continue
        start, _end, dur = span
        mc = timeline.multicam_at(start)
        own = set(mc.angle_ids) if mc is not None else set()
        if not any(x in own for x in angles_of.get(key, [])):
            continue
        a = to_frames(start - program_start, frame_duration)
        if panels_at is not None and panels_at(a) is not None:
            continue
        sign = 1 if len(plan) % 2 == 0 else -1
        plan[index] = (a, a + dur, sign)
    return plan


def _square_of(stacks, a: int, b: int) -> int:
    """Pohjakuvan merkki spanille ``[a, b)``: vastakkainen puoli pinon
    reaktiolle, jonka päälle span osuu. 0 kun span ei ole pinon alla."""
    for sa, sb, sign in stacks.values():
        if sa <= a and b <= sb:
            return -sign
    return 0


def _square_lines(sign: int, indent: str) -> list[str]:
    """Neliö yhdelle kuvalle pinossa: lähde natiivikokoisena (``none``, ei
    täyttöä eikä rajausta) ja kuva ``sign`` × ``SQUARE_Y`` ylös tai alas.

    Neliö syntyy ilman rajausta: skaalaa ei ole (1), joten paneeli näyttää
    lähteen keskeltä 1080 px leveän viipaleen — sama kuin aiempi
    38,889 %:n rajaus, mutta ilman Final Cutin akselikohtaisen täytön
    venytysriskia (ks. ``layout.fcp_panel``).
    """
    return [
        f'{indent}<adjust-conform type="none"/>',
        f'{indent}<adjust-transform position="0 {_number(sign * SQUARE_Y)}"/>',
    ]


def _panel_lines(fcp: "screen_layout.FcpPanel", indent: str) -> list[str]:
    """Kuva paneeliin: natiivikoko (``none``), tasainen skaala ja siirto.

    Ei ``adjust-crop``ia: Final Cut skaalaa rajatun alueen täyttämään
    kehyksen, joten rajaus käyttäisi ikkunan kahteen kertaan. Ikkuna
    välittyy pelkällä sijainnilla (``layout.fcp_panel``, malli varmistettu
    Final Cutissa 2026-11-19). **Järjestys on DTD:n**: ``adjust-conform``
    ennen ``adjust-transform``ia; Final Cut hylkää väärän järjestyksen
    koko tuonnin kuten ``tcFormat``in.
    """
    return [
        f'{indent}<adjust-conform type="none"/>',
        f'{indent}<adjust-transform scale="{_number(fcp.scale)} {_number(fcp.scale)}" '
        f'position="{_number(fcp.pos_x)} {_number(fcp.pos_y)}"/>',
    ]


def _panel_of(item, shot, panel: "screen_layout.Panel",
              project_w: int = screen_layout.PROJECT_W,
              project_h: int = screen_layout.PROJECT_H):
    """Kuvan paneelin Final Cut -muoto, tai ``None`` kun lähteen mitat puuttuvat."""
    if item is None or not item.width or not item.height:
        return None
    window = screen_layout.window_of(
        item.width, item.height, panel.w, panel.h,
        shot.scale if shot else 1.0, shot.pos_x if shot else 0.0,
        shot.pos_y if shot else 0.0)
    # Zoomi kuuluu myös skaalaan: ikkuna on jo zoomin pienentämä, joten
    # pelkkä peittävä skaala näyttäisi liikaa (MP4-renderöinti zoomaa).
    return screen_layout.fcp_panel(panel, window, item.width, item.height,
                                   project_w=project_w, project_h=project_h,
                                   zoom=shot.scale if shot else 1.0)


def _panel_inner_of(item, shot, panel: "screen_layout.Panel"):
    """Kuvan Final Cut -muoto paneelin OMAAN kehykseen (yhdistelmän sisään).

    Sama laskenta kuin ``_panel_of``, mutta projektina on itse paneeli:
    yhdistelmäklipin sekvenssi on paneelinkokoinen, joten sijainnin
    yksikkö on prosenttia paneelin korkeudesta."""
    if item is None or not item.width or not item.height:
        return None
    window = screen_layout.window_of(
        item.width, item.height, panel.w, panel.h,
        shot.scale if shot else 1.0, shot.pos_x if shot else 0.0,
        shot.pos_y if shot else 0.0)
    return screen_layout.fcp_panel(
        screen_layout.Panel(0, 0, panel.w, panel.h), window,
        item.width, item.height, project_w=panel.w, project_h=panel.h,
        zoom=shot.scale if shot else 1.0)


def _panel_compound(media_id: str, name: str, format_id: str, span: str,
                    inner: list[str]) -> list[str]:
    """Paneelinkokoinen yhdistelmäklippi: sen oma kehys leikkaa kuvan.

    Rakenne on Final Cutin oma (kuten ``_compound_audio``): ``<media>``,
    jonka ``<sequence>`` on paneelinkokoinen, ja aikajanalla ``<ref-clip>``.
    Ilman tätä vain projektin reunat leikkaavat, ja zoomattu tai pysty
    kuva vuotaa naapuripaneeliin (Devin Review #252, 2026-11-20)."""
    return [
        f"    <media id={quoteattr(media_id)} name={quoteattr(name)}>",
        f'      <sequence format="{format_id}" duration="{span}" '
        'tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">',
        "        <spine>",
        *inner,
        "        </spine>",
        "      </sequence>",
        "    </media>",
    ]


def _layout_plan(settings, roles, spans, frame_duration: Fraction):
    """Asettelun paneelit hetkittäin: ``(panels_at, marks)``.

    ``panels_at(frame)`` palauttaa kehyksen asettelun paneelit tai ``None``
    kun kuva täyttää ruudun. Kiinteässä asettelussa vastaus on sama joka
    kohdassa; ``auto`` jakaa jakson kuvien kestoista (``autolayout.plan``).
    ``marks`` ovat kehykset joissa asettelu vaihtuu: niissä spine on
    katkaistava vaikka kulma pysyisi samana, ja yhdistäminen pitää
    ne erillään. Ei pystyvientiä tai laajaa ei ole nimetty: ei paneeleita
    (ylhäälle ei ole mitä laittaa).
    """
    none = (lambda _frame: None), frozenset()
    if settings is None or not settings.globals.vertical or roles is None:
        return none
    if not getattr(roles, "wide_key", ""):
        return none
    layout = settings.globals.vertical_layout
    if layout == screen_layout.LAYOUT_PAIR:
        # Paneelit vain pareilla (``Segment.paired``): leikkaus valitsi
        # laajan, ja se on ylhäällä puhujan lähikuvan päällä.
        panels = screen_layout.panels(screen_layout.LAYOUT_WIDE_TOP)
        starts = [a for _s, a, _b in spans]
        flags = [bool(getattr(s, "paired", False)) for s, _a, _b in spans]
        marks = frozenset(starts[i] for i in range(1, len(flags))
                          if flags[i] != flags[i - 1])

        def paired_at(frame: int):
            index = max(0, bisect_right(starts, frame) - 1)
            return panels if flags[index] else None

        return paired_at, marks
    if layout == screen_layout.LAYOUT_AUTO:
        panels = screen_layout.panels(screen_layout.LAYOUT_WIDE_TOP)
        plan = autolayout.plan([float(frame_duration * (b - a)) for _s, a, b in spans])
        starts = [a for _s, a, _b in spans]
        marks = frozenset(starts[i] for i in autolayout.changes(plan))

        def at(frame: int):
            index = max(0, bisect_right(starts, frame) - 1)
            return panels if plan[index] == screen_layout.LAYOUT_WIDE_TOP else None

        return at, marks
    fixed = screen_layout.panels(layout)
    return (lambda _frame: fixed), frozenset()


# Asettelussa laaja on lanella 1 ja reaktiot sen päällä lanella 2: kaksi
# liitettyä klippiä samalla lanella ei saa olla yhtä aikaa.
WIDE_LANE = 1
LAYOUT_REACTION_LANE = 2


def _wide_item(timeline, roles, at):
    """Laajan raidan media-alkio joka kattaa hetken ``at``, tai ``None``."""
    return next((i for i in timeline.track_media(roles.wide_key)
                 if i.placement_at(at)), None)


def _wide_shot(timeline, roles, panels, a: int, b: int, at):
    """Laaja paneelinaan renderöintiä varten, tai ``None``."""
    item = _wide_item(timeline, roles, at)
    if item is None or not item.width or not item.height:
        return None
    from ..render import Shot

    p = panels.wide
    return Shot(start=a, end=b, path=item.path or "", file_start=float(item.file_time_at(at)),
                width=item.width, height=item.height, fill=True,
                panel=(p.x, p.y, p.w, p.h))


def _wide_clip(mc, wide_angle: str, item, panels, source: int, dur: int,
               frame_duration: Fraction, next_id=None) -> tuple[list[str], list[str]]:
    """Laaja omalle lanelleen ylhäällä: yksi liitetty klippi osaa kohden.

    Rakenne on reaktioklipin: sisäkkäinen ``mc-clip`` joka valitsee kulman
    ``angleID``:llä ja jonka ääni on pois (``srcEnable="video"``).
    Sama klippi jatkuu yli leikkausten, joten aikajanalla ei ole turhia
    leikkauskohtia laajan päällä.

    Palauttaa ``(rivit, resurssit)``. Kun lähde on paneelia korkeampi
    (pysty tai neliö), klippi kääritään paneelinkokoiseen yhdistelmään, jonka
    oma kehys leikkaa yli menevän osan lähikuvan päältä (issue #253, kuten
    reaktiot, Devin Review #252). Muuten rivit ovat ennallaan ja resursseja ei ole.
    """
    fcp = _panel_of(item, None, panels.wide)
    keyword_start = frames_str(source, frame_duration)
    span = frames_str(dur, frame_duration)
    if (next_id is not None and item is not None
            and screen_layout.overflows_vertically(item.width, item.height, panels.wide)):
        inner = _panel_inner_of(item, None, panels.wide)
        panel = panels.wide
        formats = _Formats()
        media_id = next_id()
        fmt_id = formats.get(panel.w, panel.h, frame_duration, next_id)
        resources = [*formats.lines, *_panel_compound(
            media_id, "Laaja paneeli", fmt_id, span,
            [f'          <mc-clip ref={quoteattr(mc.media_id)} '
             f'name="Laaja paneeli" offset="0s" start="{keyword_start}" '
             f'duration="{span}">',
             f'            <mc-source angleID={quoteattr(wide_angle)} '
             'srcEnable="video">',
             *_panel_lines(inner, "              "),
             "            </mc-source>",
             "          </mc-clip>"])]
        ax, ay = screen_layout.panel_anchor(panel)
        return [
            f'              <ref-clip lane="{WIDE_LANE}" ref={quoteattr(media_id)} '
            f'name="Laaja paneeli" offset="{keyword_start}" duration="{span}">',
            '                <adjust-conform type="none"/>',
            f'                <adjust-transform position="{_number(ax)} {_number(ay)}"/>',
            f'                <keyword start="0s" duration="{span}" value="Laaja paneeli"/>',
            "              </ref-clip>",
        ], resources
    return [
        f'              <mc-clip lane="{WIDE_LANE}" ref={quoteattr(mc.media_id)} '
        f'name="Laaja paneeli" '
        f'offset="{keyword_start}" '
        f'start="{keyword_start}" '
        f'duration="{span}">',
        f'                <mc-source angleID={quoteattr(wide_angle)} srcEnable="video">',
        *_panel_lines(fcp, "                  "),
        "                </mc-source>",
        f'                <keyword start="{keyword_start}" '
        f'duration="{span}" value="Laaja paneeli"/>',
        "              </mc-clip>",
    ], []


# Galleriassa (``gallery.py``) ensimmäinen ihminen on spinellä ja muut
# laneilla 1–3, jokainen omassa paneelinkokoisessa yhdistelmässään: rajaus
# estää vuotamasta naapurin päälle, ja spinen oma yli menevä osa jää lanejen
# alle. Reaktiot pudotetaan gallerian ajalta (ks. ``build_multicam_fcpxml``).


def _gallery_clip(mc, angle: str, item, shot, panel, lane: int, name: str,
                  source: int, dur: int, frame_duration: Fraction, next_id,
                  project_w: int, project_h: int,
                  host_start: int | None = None) -> tuple[list[str], list[str]]:
    """Yksi gallerian paneeli lanelle: ``(rivit, resurssit)``.

    ``host_start`` on isännän ``start`` kun isäntä ei ole monikameraklippi
    (taustakuva, ``_stage_clip``)."""
    inner = _panel_inner_of(item, shot, panel)
    if inner is None:
        return [], []
    start = frames_str(source, frame_duration)
    span = frames_str(dur, frame_duration)
    formats = _Formats()
    media_id = next_id()
    fmt_id = formats.get(panel.w, panel.h, frame_duration, next_id)
    label = f"{name} paneeli"
    resources = [*formats.lines, *_panel_compound(
        media_id, label, fmt_id, span,
        [f'          <mc-clip ref={quoteattr(mc.media_id)} '
         f'name={quoteattr(label)} offset="0s" start="{start}" duration="{span}">',
         f'            <mc-source angleID={quoteattr(angle)} srcEnable="video">',
         *_panel_lines(inner, "              "),
         "            </mc-source>",
         "          </mc-clip>"])]
    at = start if host_start is None else frames_str(host_start, frame_duration)
    ax, ay = screen_layout.panel_anchor(panel, project_w, project_h)
    return [
        f'              <ref-clip lane="{lane}" ref={quoteattr(media_id)} '
        f'name={quoteattr(label)} offset="{at}" duration="{span}">',
        '                <adjust-conform type="none"/>',
        f'                <adjust-transform position="{_number(ax)} {_number(ay)}"/>',
        f'                <keyword start="0s" duration="{span}" value={quoteattr(name)}/>',
        "              </ref-clip>",
    ], resources


def _reaction_clips(
    reactions, roles, angles_of, mc, frame_duration, program_start, program_end,
    timeline=None, reframer=None, vertical: bool = False, settings=None, shots=None,
    stacks=None, panels=None, next_id=None,
):
    """Reaktiokuvat sisäkkäisinä ``mc-clip``einä omalle lanelleen.

    **Rakenne on Final Cutin oma, ei arvattu.** Ensimmäinen yritys oli
    ``asset-clip`` joka viittasi kulman assettiin suoraan: kelvollista
    DTD:tä, mutta rakenne jota Final Cut ei koskaan kirjoita, eikä se
    näkynyt aikajanalla lainkaan. Käsin tehty verrokki näyttää mitä se
    tekee — sisäkkäinen ``mc-clip``, jonka ``mc-source`` valitsee kulman
    ``angleID``:llä::

        <mc-clip lane="1" ref="r8" name="B-osa 8"
                 offset="20804/25s" duration="41900/2500s" start="1991/5s">
          <mc-source angleID="dQGA…" srcEnable="all"/>
        </mc-clip>

    Monikameraklippinä se pysyy myös synkassa: kulma on saman median sisällä
    eikä erillinen tiedostoviittaus, joka voisi valua ripple-editissä.

    **Ajat isännän paikallisessa ajassa.** ``offset`` lasketaan isännän
    ``start``ista, ei aikajanasta — sama sääntö kuin lukijan ``_walk``issa.
    Synkronisella sijoituksella ``offset`` ja ``start`` ovat sama luku,
    koska kummankin nollakohta on median oma aika; verrokissa ne eroavat
    vain siksi että klippi on raahattu käsin toisesta kohdasta.

    **Ääni pois.** Verrokissa on ``srcEnable="all"``, koska Final Cut
    tekee niin oletuksena. Meille se toisi lähikuvan kameramikin
    käsiteltyjen mikkien päälle, joten tässä on ``video``.

    **Pystyviennissä täyttö ja kehys**, kuten muillakin kuvilla. Ilman niitä
    omalla lanellaan oleva 16:9-kuva tuli pystykuvan päälle letterboxina,
    vaakasuorana kaistaleena keskelle ruutua. Laajana näytetty reaktio
    rajataan kuuntelijaan, jonka takia se on reaktio.
    """
    lines: list[str] = []
    resources: list[str] = []
    formats = _Formats()
    own = set(mc.angle_ids)
    # ``panels`` on kiinteä asettelu tai funktio kehys → paneelit (``auto``).
    panels_for = panels if callable(panels) else (lambda _frame, p=panels: p)
    for index, reaction in enumerate(reactions):
        # ``shot`` on se raita joka näytetään, ``speaker`` se jonka kasvot
        # mitattiin. Ne eroavat kun sama kasvo osuisi kahdesti peräkkäin,
        # ks. ``reactions._vary``.
        key = getattr(reaction, "shot", "") or roles.closes.get(reaction.speaker)
        shown = (WIDE_LABEL if getattr(reaction, "shot", "") == roles.wide_key
                 else reaction.speaker)
        if not key:
            continue
        angle_id = next((x for x in angles_of.get(key, []) if x in own), "")
        if not angle_id:
            continue          # kulmaa ei ole tässä osassa: ei kirjoiteta mitään
        start = max(reaction.start, program_start)
        end = min(reaction.end, program_end)
        if end <= start:
            continue
        source = to_frames(mc.source_at(start), frame_duration)
        dur = to_frames(end - start, frame_duration)
        if dur <= 0:
            continue
        # Asettelussa reaktio vaihtaa alapaneelin kuvan ja laaja pysyy
        # ylhäällä lanella 1, joten reaktio on lanella 2.
        first = to_frames(start - program_start, frame_duration)
        here = panels_for(first)
        lane = LAYOUT_REACTION_LANE if here is not None else REACTION_LANE
        name = f'{shown} reaktio {index + 1:02d}'
        span = frames_str(dur, frame_duration)
        start_str = frames_str(source, frame_duration)
        transform: list[str] = []
        wrapped: tuple | None = None
        shot = None
        sign = stacks[index][2] if stacks and index in stacks else 0
        stack_panel = None
        if sign:
            # Pinon puolikas on 1080×960 paneeli ja kehystetään kasvoihin kuten
            # asettelun paneeli. Jos lähteen kokoa ei tiedetä, jää vanha
            # keskeltä rajattu neliö.
            stack = screen_layout.stack_panel(sign)
            part = next((i for i in (timeline.track_media(key) if timeline else [])
                         if i.placement_at(start)), None)
            if reframer is not None and part is not None:
                focus = reaction.speaker if key == roles.wide_key else ""
                shot = reframer.from_item(part, float(start), float(end), focus=focus,
                                          frame=(stack.w, stack.h))
            fcp = _panel_inner_of(part, shot, stack)
            if fcp:
                stack_panel = stack
                wrapped = (stack, fcp)
            else:
                transform = _square_lines(sign, "                  ")
        elif here is not None:
            part = next((i for i in (timeline.track_media(key) if timeline else [])
                         if i.placement_at(start)), None)
            if reframer is not None and part is not None:
                focus = reaction.speaker if key == roles.wide_key else ""
                shot = reframer.from_item(part, float(start), float(end), focus=focus,
                                          frame=(here.close.w, here.close.h))
            fcp = _panel_inner_of(part, shot, here.close)
            if fcp:
                wrapped = (here.close, fcp)
        elif vertical:
            part = next((i for i in (timeline.track_media(key) if timeline else [])
                         if i.placement_at(start)), None)
            if reframer is not None and part is not None:
                focus = reaction.speaker if key == roles.wide_key else ""
                shot = reframer.from_item(part, float(start), float(end), focus=focus)
            transform = _transform_lines(shot, _NO_MOVE, dur, frame_duration,
                                         "                  ", conform=True,
                                         origin=source)
        if shots is not None:
            part = next((i for i in (timeline.track_media(key) if timeline else [])
                         if i.placement_at(start)), None)
            if part is not None:
                _record(shots, first, first + dur, part, part.file_time_at(start),
                        shot if vertical else None, _NO_MOVE, settings, lane=lane,
                        square=0 if stack_panel else sign,
                        panel=(here.close if here is not None else stack_panel),
                        partner=(_wide_shot(timeline, roles, here, first,
                                            first + dur, start)
                                 if here is not None else None))
        # Avainsana, jotta reaktiokuvat löytyvät Final Cutin hakemistosta.
        # Nimi ei riitä: monikameraklipin nimenä selain näyttää median oman
        # nimen, ja hakemiston Tags-välilehti oli tyhjä. Avainsana on se
        # paikka jossa Final Cut oikeasti näyttää tämän.
        keyword = (
            f'                <keyword start="{start_str}" '
            f'duration="{span}" '
            f"value={quoteattr(f'Reaktio · {shown}')}/>"
        )
        if wrapped is not None:
            # Paneeli on Final Cutissa vain laskennan suorakulmio: ilman
            # yhdistelmää vain projektin reunat leikkaavat, ja zoomattu tai
            # pysty kuva vuotaa naapuripaneeliin (Devin Review #252,
            # 2026-11-20). Yhdistelmän oma paneelinkokoinen kehys leikkaa;
            # ulkoinen sijainti asettaa paneelin paikalleen.
            # Käärityn ``ref-clip``in aika on yhdistelmän paikallinen
            # 0..kesto, joten sen avainsana alkaa 0s:stä — lähdeajalla
            # kirjoitettu avainsana jäisi klipin ulkopuolelle eikä näkyisi
            # aikajanalla (Devin Review #252, 2026-11-20).
            keyword = (
                f'                <keyword start="0s" '
                f'duration="{span}" '
                f"value={quoteattr(f'Reaktio · {shown}')}/>"
            )
            panel, fcp_inner = wrapped
            media_id = next_id()
            fmt_id = formats.get(panel.w, panel.h, frame_duration, next_id)
            resources += _panel_compound(
                media_id, name, fmt_id, span,
                [f'          <mc-clip ref={quoteattr(mc.media_id)} '
                 f"name={quoteattr(name)} "
                 f'offset="0s" start="{start_str}" duration="{span}">',
                 f'            <mc-source angleID={quoteattr(angle_id)} '
                 'srcEnable="video">',
                 *_panel_lines(fcp_inner, "              "),
                 "            </mc-source>",
                 "          </mc-clip>"])
            ax, ay = screen_layout.panel_anchor(panel)
            lines += [
                f'              <ref-clip lane="{lane}" '
                f"ref={quoteattr(media_id)} name={quoteattr(name)} "
                f'offset="{start_str}" duration="{span}">',
                '                <adjust-conform type="none"/>',
                '                <adjust-transform '
                f'position="{_number(ax)} {_number(ay)}"/>',
                keyword,
                "              </ref-clip>",
            ]
            continue
        lines.append(
            f'              <mc-clip lane="{lane}" '
            f"ref={quoteattr(mc.media_id)} "
            f"name={quoteattr(name)} "
            f'offset="{start_str}" '
            f'start="{start_str}" '
            f'duration="{span}">'
        )
        if transform:
            lines += [
                f'                <mc-source angleID={quoteattr(angle_id)} '
                f'srcEnable="video">',
                *transform,
                "                </mc-source>",
            ]
        else:
            lines.append(
                f'                <mc-source angleID={quoteattr(angle_id)} '
                f'srcEnable="video"/>'
            )
        lines.append(keyword)
        lines.append("              </mc-clip>")
    return lines, [*formats.lines, *resources]


# Insertien lane (suunnitelma, päätös: lane 4, yhtenäinen). Alempana ovat
# reaktiot (1-2), tekstikortit (3) ja negatiiviset äänilanet.
INSERT_LANE = 4


def _insert_resources(inserts, next_id, frame_duration) -> tuple[list[str], dict[str, str]]:
    """Insertien ``<format>``- ja ``<asset>``-resurssit; palauttaa rivit ja id -> asset-id.

    Still-kuvalla ei ole ruutunopeutta eikä kestoa (``0s``), videolla on:
    Final Cut tulkitsee kuvan niin että sen voi venyttää mihin pituuteen tahansa.
    """
    lines: list[str] = []
    ids: dict[str, str] = {}
    for ins in inserts:
        fmt_id, res_id = next_id(), next_id()
        size = f'width="{ins.width}" height="{ins.height}"'
        if ins.still:
            lines.append(f'    <format id="{fmt_id}" name="FFVideoFormatRGB" {size}/>')
            duration = "0s"
        else:
            lines.append(
                f'    <format id="{fmt_id}" '
                f'frameDuration="{frames_str(1, frame_duration)}" {size}/>')
            length = to_frames(Fraction(ins.source_seconds).limit_denominator(48000),
                               frame_duration)
            duration = frames_str(max(1, length), frame_duration)
        name = ins.name or os.path.basename(ins.path)
        lines += [
            f'    <asset id="{res_id}" name={quoteattr(name)} start="0s" '
            f'duration="{duration}" hasVideo="1" videoSources="1" format="{fmt_id}">',
            f'      <media-rep kind="original-media" src={quoteattr(file_url(ins.path))}/>',
            "    </asset>",
        ]
        ids[ins.id] = res_id
    return lines, ids


def _insert_lines(inserts, res_ids, a: int, b: int, host_start: int,
                  frame_duration) -> list[str]:
    """Insertit joiden alku osuu isäntäklipin ruutuihin ``[a, b)``.

    Liitetty klippi on isäntänsä paikallisessa ajassa: offset on isännän
    ``start`` plus matka isännän alusta. Insertti liitetään siihen klippiin
    jonka alla sen alku on, kuten reaktiot, ja sama ajautumisriski ripple-
    muokkauksessa on (suunnitelma, Attach point). Vain kuva (``srcEnable``),
    koska V1:n insertit ovat äänettömiä.
    """
    indent = "              "
    lines: list[str] = []
    for ins in inserts:
        if not (a <= ins.start < b) or ins.end <= ins.start or ins.id not in res_ids:
            continue
        dur = ins.end - ins.start
        name = ins.name or os.path.basename(ins.path)
        attrs = (
            f'ref="{res_ids[ins.id]}" lane="{INSERT_LANE}" '
            f'offset="{frames_str(host_start + ins.start - a, frame_duration)}" '
            f"name={quoteattr(name)} "
            f'start="0s" duration="{frames_str(dur, frame_duration)}"'
        )
        tag = "video" if ins.still else "asset-clip"
        if not ins.still:
            attrs += ' srcEnable="video"'
        keys: list[tuple[int, float]] = []
        if ins.fade_in > 0:
            keys += [(0, 0.0), (ins.fade_in, 1.0)]
        if ins.fade_out > 0:
            keys += [(max(0, dur - ins.fade_out), 1.0), (dur, 0.0)]
        if not keys:
            lines.append(f"{indent}<{tag} {attrs}/>")
            continue
        lines.append(f"{indent}<{tag} {attrs}>")
        lines.append(f"{indent}  <adjust-blend>")
        lines.append(f'{indent}    <param name="amount">')
        lines.append(f"{indent}      <keyframeAnimation>")
        for frame, value in keys:
            lines.append(
                f'{indent}        <keyframe time="{frames_str(frame, frame_duration)}" '
                f'value="{value:g}"/>')
        lines.append(f"{indent}      </keyframeAnimation>")
        lines.append(f"{indent}    </param>")
        lines.append(f"{indent}  </adjust-blend>")
        lines.append(f"{indent}</{tag}>")
    return lines


def build_multicam_fcpxml(
    timeline,
    segments: list[Segment],
    mic_tracks: list[tuple[str, str]],
    program_start: Fraction,
    program_end: Fraction,
    project_name: str = DEFAULT_PROJECT_NAME,
    replacements: dict[str, str] | None = None,
    room: list[tuple[str, str]] | None = None,
    settings: "ProjectSettings | None" = None,
    source: str = "",
    reactions: list | None = None,
    roles=None,
    pans: dict[str, float] | None = None,
    ducks: dict[str, list] | None = None,
    reframer=None,
    shots: list | None = None,
    passthrough: list[str] | None = None,
    package: tuple[list, list] | None = None,
    inserts: list | None = None,
    stage: "screen_layout.Stage | None" = None,
) -> str:
    """Rakentaa monikameraleikkauksen: yksi ``<mc-clip>`` per kuva.

    ``package`` on pari (kuvaklipit, ääniklipit) `package.py`:n suunnitel-
    masta: tekstikortit kirjoitetaan reaktioiden yläpuolelle lanen 3 ja
    musiikkipohjat vaimennuskäyröineen lanelle -4. Molemmat liitetään
    ensimmäiseen kuvaklippiin, kuten tilaääni.

    ``inserts``: ``overlays.Placement``-lista (ruutuina) lanelle 4, vain kuva.
    Tyhjä tai puuttuva ei muuta tulosta tavuakaan.

    ``stage`` on gallerian taustakuva (``_stage_clip``).

    ``passthrough``: raitojen avaimet joiden ääni soi lähteen tavoin vaikka
    niille ei ole mikkirooleja (``roles``-vapaa miksaus). Ilman tätä
    jokaisen klipin ``mc-source`` on ``video`` eikä viennissä kuulu mitään.

    Tulos on natiivi monikameraleikkaus, ei littana: kuvakulman voi vaihtaa
    Final Cutissa jälkikäteen kulmanäkymästä. Resurssit tulevat lähde-XML:stä
    sellaisenaan, joten multicamin sisäinen synkkaus säilyy bittiä myöten.

    ``settings`` ja ``source`` kirjoitetaan sekvenssin muistiinpanoon ja
    metatietoon, jotta leikkauksen säätimet kulkevat tiedoston mukana.
    """
    if not segments:
        raise WriteError(t("write.empty_cut"))
    if not timeline.multicams:
        raise WriteError(t("write.not_multicam"))

    frame_duration = timeline.frame_duration
    program_frames = to_frames(program_end - program_start, frame_duration)
    if program_frames <= 0:
        raise WriteError(t("write.zero_duration"))
    # Spinen suorat lapset ovat sekvenssin omassa aikapohjassa, jonka
    # nollakohta on ``tcStart`` — sama sääntö kuin kaikkialla muualla, ks.
    # CLAUDE.md. Lukija vähensi tämän jo kerran; vienti lisää sen takaisin,
    # tai tuonti Final Cutiin näyttää eri aloitus-timecodea kuin lähde.
    tc_frames = to_frames(timeline.tc_start, frame_duration)

    spans = _quantize(segments, program_start, program_frames, frame_duration)
    angles_of = {t.key: t.angle_ids for t in timeline.tracks}
    # Reaktio vaihtaisi yhden gallerian paneeleista muiden ollessa ennallaan:
    # gallerian ajalta niitä ei ole. Ennen pinosuunnitelmaa, joka indeksoi
    # reaktiot järjestysnumerolla.
    gallery_spans = [(a, b) for s, a, b in spans if len(s.gallery) >= 2]
    if reactions and gallery_spans:
        def _over_gallery(r) -> bool:
            span = _reaction_span(r, program_start, program_end, frame_duration)
            if span is None:
                return False
            ra = to_frames(span[0] - program_start, frame_duration)
            return any(ga < ra + span[2] and ra < gb for ga, gb in gallery_spans)

        reactions = [r for r in reactions if not _over_gallery(r)]
    # Pinottu pari: spinen kuva pitää katkaista reaktion alussa ja lopussa,
    # koska sen ruutu vaihtuu pinon toiseen puoliskoon. Katkaisukohdat ovat
    # samat kuin ``_merge``ssä, joten yhdistäminen ei kumoa niitä.
    vertical = settings is not None and settings.globals.vertical
    # Asettelu (laaja + lähikuva yhtä aikaa) ja reaktioiden neliöpino ovat
    # kaksi eri tapaa näyttää kaksi kuvaa: paneeliasettelun kuvassa pinoa ei
    # ole, ja ``auto`` valitsee kummankin kohta kohdalta.
    panels_at, layout_marks = _layout_plan(settings, roles, spans, frame_duration)
    stacks = _stack_plan(reactions, roles, timeline, angles_of, program_start,
                         program_end, frame_duration, settings, panels_at=panels_at)
    stack_marks = sorted({
        x for a, b, _ in stacks.values() for x in (a, b) if 0 < x < program_frames
    })
    spans = _split_spans(
        spans,
        sorted(set(_boundaries(timeline, program_start, frame_duration,
                               program_frames)) | set(stack_marks)),
    )
    # Gallerian raja on leikkaus vaikka spinen kamera pysyisi samana.
    gallery_marks = frozenset(
        a for i, (s, a, _b) in enumerate(spans)
        if i and s.gallery != spans[i - 1][0].gallery)
    spans = _merge_multicam_spans(
        spans, timeline, angles_of, program_start, frame_duration,
        keep_apart=frozenset(stack_marks) | layout_marks | gallery_marks,
    )
    if not spans:
        raise WriteError(t("write.cuts_collapsed"))

    # Käsitelty ääni ohjataan resurssitasolla: kulmat ja mc-sourcet viittaavat
    # assettiin, joten yksi src riittää eikä leikkauslistaan tarvitse koskea.
    by_key = timeline.media_by_key()
    redirects = {
        by_key[k].asset_id: path
        for k, path in (replacements or {}).items()
        if k in by_key
    }
    room_jobs = [(by_key[entry[0]].asset_id, *entry[1:])
                 for entry in (room or []) if entry[0] in by_key]
    # Mikkien alirooli on tiedettävä jo resursseja rakennettaessa: se
    # kirjoitetaan kulman sisään mikin klippiin, ja ``mc-source`` viittaa
    # juuri siihen.
    mic_assets = {
        item.asset_id: speaker
        for key, speaker in mic_tracks
        for item in timeline.track_media(key)
    }
    reference = next((m for m in timeline.media if m.has_video), None)
    # Pystyvienti vaihtaa projektin muodon lähteestä riippumatta, sama
    # sääntö kuin tasaviedossa.
    if settings is not None and settings.globals.vertical:
        seq_width, seq_height = reframe.PROJECT_W, reframe.PROJECT_H
    else:
        seq_width = reference.width if reference and reference.width else 1920
        seq_height = reference.height if reference and reference.height else 1080
    resources, version, seq_format, room_ids, raw_angles, package_ids = _source_resources(
        timeline.source_path,
        redirects,
        room_jobs,
        mic_assets,
        frame_duration=frame_duration,
        width=seq_width,
        height=seq_height,
        package=package,
    )


    body: list[str] = []
    extra_resources: list[str] = []
    next_free = [_free_id(resources)]

    def next_id() -> str:
        fid = f"r{next_free[0]}"
        next_free[0] += 1
        return fid

    inserts = [i for i in (inserts or []) if 0 <= i.start < program_frames]
    insert_lines, insert_ids = _insert_resources(inserts, next_id, frame_duration)
    extra_resources += insert_lines
    stage_id = ""
    if stage is not None and any(len(s.gallery) >= 2 for s, _a, _b in spans):
        lines, stage_id = _stage_asset(stage, next_id)
        extra_resources += lines
    attached_room = False
    attached_package = False
    attached_reactions = False
    # Monikamerassa kulmien assetit ovat jo kopioidussa <resources>-lohkossa,
    # joten reaktioklippi viittaa niihin sellaisenaan eikä uutta resurssia
    # tarvita. Tunnetut id:t poimitaan sieltä, jotta viittaus tuntemattomaan
    # assettiin jää tekemättä sen sijaan että se rikkoisi tuonnin.
    # Mikroliike on koko ruudun punch-in; paneelissa zoomin muutos veisi
    # paneelin kuvasuhteen mukanaan, joten paneelikuvilla sitä ei ole.
    moves = _movement_plan(spans, frame_duration, settings)
    pieces = _pieces(spans)
    # Mitkä spanit saavat paneelit: laaja ja lähikuva löytyvät osasta ja
    # lähteen mitat tunnetaan. Muut jäävät koko ruudun kuviksi, ettei
    # ylhäälle jää mustaa. Peräkkäiset spanit samasta osasta jakavat yhden
    # laajan klipin, joka kiinnitetään ensimmäiseen.
    wide_of: dict[int, tuple[str, object]] = {}
    group_end: dict[int, int] = {}
    if any(panels_at(a_i) is not None for _s, a_i, _b in spans):
        run_first, run_media = None, None
        for i, (seg_i, a_i, b_i) in enumerate(spans):
            if panels_at(a_i) is None:
                run_first, run_media = None, None
                continue
            at_i = program_start + frame_duration * a_i
            mc_i = timeline.multicam_at(at_i)
            wide_i = _wide_item(timeline, roles, at_i) if mc_i is not None else None
            angle_i = (next((x for x in angles_of.get(roles.wide_key, [])
                             if x in set(mc_i.angle_ids)), "")
                       if mc_i is not None else "")
            part_i = next((p for p in timeline.track_media(seg_i.angle)
                           if p.placement_at(at_i)), None)
            if not (angle_i and wide_i and part_i and part_i.width and part_i.height):
                run_first, run_media = None, None
                continue
            wide_of[i] = (angle_i, wide_i)
            if run_first is not None and run_media == mc_i.media_id:
                group_end[run_first] = b_i
            else:
                run_first, run_media = i, mc_i.media_id
                group_end[i] = b_i
    for index, (seg, a, b) in enumerate(spans):
        at = program_start + frame_duration * a
        mc = timeline.multicam_at(at)
        if mc is None:
            # Osien välinen aukko: sisältöä ei ole, mutta spine ei saa katketa.
            _record(shots, a, b, None, 0, None, _NO_MOVE, settings)
            gap = (f'            <gap name="Gap" '
                   f'offset="{frames_str(a + tc_frames, frame_duration)}" start="0s" '
                   f'duration="{frames_str(b - a, frame_duration)}"')
            over = _insert_lines(inserts, insert_ids, a, b, 0, frame_duration)
            if over:
                body += [gap + ">", *over, "            </gap>"]
            else:
                body.append(gap + "/>")
            continue

        # Kehystys: spanin osa se media-alkio jonka sijoitus kattaa alun —
        # _split_spans on jo rajannut spanin yhteen osaan.
        shot = None
        part = next(
            (i for i in timeline.track_media(seg.angle) if i.placement_at(at)),
            None,
        )
        # Paneelikuvalla ei ole mikroliikettä eikä koko ruudun kehystä:
        # kehys on alapaneelin, ja liike jää pois.
        span_panels = panels_at(a) if index in wide_of else None
        # Galleria: ihmiset rinnakkain, ensimmäinen spinellä omassa paneelissaan.
        tiles = (_gallery_tiles(len(seg.gallery), seq_width, seq_height, stage)
                 if len(seg.gallery) >= 2 and part is not None and part.width
                 and part.height else None)
        # Taustan kanssa kaikki paneelit ovat yhdistelmässä (``_stage_clip``)
        # ja spinen kuva on tavallinen lähikuva sen alla.
        staged = tiles is not None and stage is not None
        if tiles is not None:
            span_panels = None
        # Pinon alla oleva kuva on pinon puolikas: oma paneeli, ei liikettä.
        square = _square_of(stacks, a, b) if vertical and tiles is None else 0
        stack = screen_layout.stack_panel(square) if square else None
        span_move = (_NO_MOVE if span_panels is not None or stack is not None
                     or tiles is not None
                     else (moves[index] if moves else _NO_MOVE))
        if reframer is not None and part is not None:
            frame_kw = ({"frame": (span_panels.close.w, span_panels.close.h)}
                        if span_panels is not None else
                        {} if staged else
                        {"frame": (tiles[0].w, tiles[0].h)} if tiles is not None else
                        {"frame": (stack.w, stack.h)} if stack is not None else {})
            shot = reframer.from_item(
                part, float(at), float(program_start + frame_duration * b),
                focus=seg.focus, **_framing_request(span_move, seg, settings,
                                                    pieces[index]), **frame_kw)

        own = set(mc.angle_ids)
        video_angle = next((x for x in angles_of.get(seg.angle, []) if x in own), "")
        # Kulma -> puhujat jotka soivat siitä, ja kulma -> kaikki sen mikit.
        # Tahdistetussa kulmassa voi olla useampi mikki (kamera ja
        # moniraitatallennin), ja mikki voi olla osassa kahdessa kulmassa
        # (mikkejä kameroita vähemmän). Mikki soi yhdestä kulmasta: kuvan
        # kulmasta jos se on siellä, muuten kulmasta joka soi jo toisen
        # mikin takia, muuten ensimmäisestä. Muissa kulmissa sen rooli on
        # pois päältä.
        heard: dict[str, list[str]] = {}
        present: dict[str, list[str]] = {}
        for key, speaker in mic_tracks:
            mine = [x for x in angles_of.get(key, []) if x in own]
            if not mine:
                continue
            for x in mine:
                present.setdefault(x, []).append(speaker)
            pick = (video_angle if video_angle in mine
                    else next((x for x in mine if x in heard), mine[0]))
            heard.setdefault(pick, []).append(speaker)

        def silent(angle: str, playing: list[str], present=present) -> list[str]:
            return [x for x in present.get(angle, []) if x not in playing]

        video_speakers = heard.pop(video_angle, []) if video_angle else []
        audio_angles = [(x, speakers, silent(x, speakers))
                        for x, speakers in heard.items()]

        start_frames = to_frames(mc.source_at(at), frame_duration)
        attrs = [
            f"ref={quoteattr(mc.media_id)}",
            f'offset="{frames_str(a + tc_frames, frame_duration)}"',
            f"name={quoteattr(f'{seg.label} {index + 1:02d}')}",
            f'start="{frames_str(start_frames, frame_duration)}"',
            f'duration="{frames_str(b - a, frame_duration)}"',
        ]
        gallery_lines: list[str] = []
        gallery_extras: list = []
        if tiles is not None:
            closes = getattr(roles, "closes", {}) if roles is not None else {}
            end_at = float(program_start + frame_duration * b)
            skip = 0 if staged else 1
            for lane, (name, tile) in enumerate(
                    zip(seg.gallery[skip:], tiles[skip:], strict=False), start=1):
                # Ensimmäinen paneeli on spinen oma kamera.
                key = seg.angle if name == seg.gallery[0] else closes.get(name, "")
                angle = next((x for x in angles_of.get(key, []) if x in own), "")
                item = next((i for i in timeline.track_media(key)
                             if i.placement_at(at)), None) if key else None
                if not angle or item is None or not item.width or not item.height:
                    continue
                tile_shot = (reframer.from_item(item, float(at), end_at,
                                                frame=(tile.w, tile.h))
                             if reframer is not None else None)
                lines, more = _gallery_clip(
                    mc, angle, item, tile_shot, tile, lane, name, start_frames,
                    b - a, frame_duration, next_id, seq_width, seq_height,
                    host_start=0 if staged else None)
                gallery_lines += lines
                extra_resources += more
                gallery_extras.append(_record_panel(item, tile_shot, tile, a, b, at))
        if staged:
            gallery_lines, more = _stage_clip(
                stage, stage_id, seg.label, gallery_lines, start_frames, b - a,
                frame_duration, next_id, seq_width, seq_height)
            extra_resources += more
        # Pinon alla oleva kuva saa pinon toisen puoliskon. Spinen palat on
        # katkaistu pinon rajoista, joten palanen on kokonaan pinon sisällä
        # tai kokonaan sen ulkopuolella.
        paneled = span_panels is not None
        stack_fcp = _panel_of(part, shot, stack) if stack is not None else None
        if staged:
            _record_stage(shots, stage, gallery_extras)
        else:
            _record(shots, a, b, part, part.file_time_at(at) if part else 0, shot,
                    _move_after(shot, span_move), settings,
                    square=0 if stack_fcp else square,
                    panel=(span_panels.close if paneled
                           else tiles[0] if tiles is not None
                           else stack if stack_fcp else None),
                    partner=(_wide_shot(timeline, roles, span_panels, a, b, at)
                             if paneled else None),
                    extras=[x for x in gallery_extras if x is not None])
        if tiles is not None and not staged:
            base_transform = _panel_lines(
                _panel_of(part, shot, tiles[0], seq_width, seq_height),
                "                ")
        elif paneled:
            base_transform = _panel_lines(_panel_of(part, shot, span_panels.close),
                                          "                ")
        elif stack_fcp:
            base_transform = _panel_lines(stack_fcp, "                ")
        elif square:
            base_transform = _square_lines(square, "                ")
        else:
            base_transform = _transform_lines(
                shot, _move_after(shot, span_move),
                b - a, frame_duration, "                ",
                conform=vertical, origin=start_frames)
        sources = _mc_sources(
            video_angle, audio_angles, mc.angle_roles, raw_angles, pans,
            ducks, (at, program_start + frame_duration * b), mc, frame_duration,
            transform=base_transform,
            video_speakers=video_speakers,
            video_silent=silent(video_angle, video_speakers) if video_angle else [],
            passthrough=[x for k in (passthrough or [])
                         for x in angles_of.get(k, []) if x in own],
        )
        sources = sources + gallery_lines
        if index in group_end:
            wide_angle, wide_item = wide_of[index]
            wide_lines, wide_resources = _wide_clip(
                mc, wide_angle, wide_item, panels_at(a), start_frames,
                group_end[index] - a, frame_duration, next_id)
            sources = sources + wide_lines
            extra_resources += wide_resources
        # Puhujan nimi avainsanaksi. Selaimessa monikameraklipin nimi on
        # median oma («A-osa»), joten kaikki kuvat näyttävät samalta;
        # avainsana on se paikka jossa Final Cut erottaa ne. Lisätään
        # vasta lanejen jälkeen, koska DTD vaatii sen järjestyksen:
        # `mc-source*`, sitten sisäkkäiset klipit, vasta sitten avainsanat.
        speaker_keyword = [
            f'              <keyword '
            f'start="{frames_str(start_frames, frame_duration)}" '
            f'duration="{frames_str(b - a, frame_duration)}" '
            f"value={quoteattr(seg.label)}/>"
        ]
        # Reaktiokuvat ensimmäiseen klippiin kuten tilaäänikin: liitetyt
        # klipit ovat isäntänsä paikallisessa ajassa, joten yksi isäntä
        # riittää koko ohjelmalle ja jakaminen klippien kesken tekisi
        # ajoista klippikohtaisia turhaan.
        if not attached_reactions and reactions and roles is not None:
            attached_reactions = True
            reaction_lines, reaction_resources = _reaction_clips(
                reactions, roles, angles_of, mc,
                frame_duration, program_start, program_end,
                timeline=timeline, reframer=reframer,
                vertical=vertical, settings=settings, shots=shots,
                stacks=stacks, panels=panels_at, next_id=next_id,
            )
            sources = sources + reaction_lines
            extra_resources += reaction_resources
        if not attached_room and room_ids:
            attached_room = True
            sources = sources + _room_lines(
                timeline,
                room or [],
                room_ids,
                frame_duration,
                program_start,
                program_end,
                to_frames(mc.source_at(at), frame_duration),
            )
        if not attached_package and package_ids:
            attached_package = True
            sources = sources + _package_lines(
                package[0],
                package[1],
                package_ids,
                frame_duration,
                program_start,
                to_frames(mc.source_at(at), frame_duration),
            )
            if shots is not None:
                from ..render import Shot as _Shot

                # Sama klippilista kuin XML:ssä: Render ei päätä mitään itse.
                # HUOM: flatten korvaa kortin ajalta alla olevan kuvan, eli
                # alfapinottu päällekkäiskuva (lower third) ei vielä toimi —
                # koko ruudun kortit toimivat.
                for clip in package[0]:
                    a = to_frames(clip.start - program_start, frame_duration)
                    b = to_frames(clip.end - program_start, frame_duration)
                    if b > a:
                        shots.append(_Shot(
                            a, b, path=clip.path, file_start=0.0,
                            width=clip.width, height=clip.height,
                            scale0=1.0, scale1=1.0, lane=clip.lane,
                        ))
        sources = sources + _insert_lines(
            inserts, insert_ids, a, b, start_frames, frame_duration)
        sources = sources + speaker_keyword
        if sources:
            body.append("            <mc-clip " + " ".join(attrs) + ">")
            body += sources
            body.append("            </mc-clip>")
        else:
            body.append("            <mc-clip " + " ".join(attrs) + "/>")

    # Ääni omaan yhdistelmäklippiin, jos niin on pyydetty. Rakenne on Final
    # Cutin oma: kuvan `mc-clip`it jäävät spinelle `srcEnable="video"`, äänen
    # kopiot menevät `<media>`n sisään `srcEnable="audio"`, ja `<ref-clip>`
    # liitetään ensimmäiseen kuvaklippiin lanelle -1. `useAudioSubroles="1"`
    # tuo puhujien aliroolit näkyviin yhdistelmän ulkopuolelle, joten
    # yleissäädin ja puhujakohtainen säätö ovat samassa ikkunassa.
    if settings is not None and settings.globals.compound_audio:
        video_only = audio_only = None
        if insert_ids:
            video_only = set(insert_ids.values())
        if package_ids and package is not None:
            video_only = (video_only or set()) | {
                package_ids[c.kind] for c in package[0] if c.kind in package_ids}
            audio_only = {package_ids[c.kind] for c in package[1]
                          if c.kind in package_ids}
        # Vapaat id:t lasketaan laajennetusta lohkosta, jotta
        # reaktiopaneelien yhdistelmien id:t eivät törmää äänen omaan.
        body, more = _compound_audio(
            body,
            _with_resources(resources, extra_resources)
            if extra_resources else resources,
            program_frames, frame_duration, project_name,
            float(settings.globals.master_db),
            video_only=video_only, audio_only=audio_only,
        )
        extra_resources += more

    note, metadata = _sequence_extras(settings, source)
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<!DOCTYPE fcpxml>",
        f'<fcpxml version="{version}">',
        "  " + _with_resources(resources, extra_resources),
        "  <library>",
        f"    <event name={quoteattr(project_name)}>",
        f"      <project name={quoteattr(project_name)}>",
        f'        <sequence format="{seq_format}" '
        f'duration="{frames_str(program_frames, frame_duration)}" '
        f'tcStart="{format_time(timeline.tc_start)}" tcFormat="NDF" '
        'audioLayout="stereo" audioRate="48k">',
        *note,
        "          <spine>",
        *body,
        "          </spine>",
        *metadata,
        "        </sequence>",
        "      </project>",
        "    </event>",
        "  </library>",
        "</fcpxml>",
    ]
    return "\n".join(out) + "\n"
