"""Muodosta alkuperäisistä videoista ja mikrofoneista FCPXML-lähdeprojekti."""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from xml.sax.saxutils import quoteattr

from fcpxml.timeline import format_time

from speechmix import binaries
from speechmix.rms import envelope_for

from . import probe
from .audio import cache_dir
from .audio.sync import estimate_offset
from .model import HOP
from .timeline import ZERO

MAX_SYNC_SHIFT_S = 300.0
MIN_SYNC_OVERLAP_S = 5.0
# Koko aineiston haussa viiden sekunnin päällekkäisyys riittää sattumalle:
# simuloidulla 81 min parilla (oikea osuma r=0,3 kohdassa -31,12 s) reunan
# sattuma sai r=0,35-0,48 ja voitti, siirto ~80 min väärin. Laajassa haussa
# vaaditaan neljännes lyhyemmästä tiedostosta, enintään 300 s.
FULL_SEARCH_OVERLAP_FRACTION = 0.25
FULL_SEARCH_MAX_MIN_OVERLAP_S = 300.0
# Tämän alle jäävä korrelaatio on epäilyttävä: "auto"-ikkuna laajentaa
# haun koko aineistoon. BBC:n audio-offset-finder tekee saman luottamus-
# rajalla kiinteän ikkunan sijaan. Haku on vektorointi jälkeen halpaa,
# joten ikkuna on tarkkuuspriori, ei suorituskykykysymys.
SYNC_AUTO_THRESHOLD = 0.4
PREVIEW_ALL_SECONDS = 10.0
PREVIEW_SPEAKER_SECONDS = 5.0


class MediaImportError(ValueError):
    """Lähdemateriaalia ei voi muodostaa aikajanaksi."""


@dataclass(frozen=True)
class MediaSource:
    """Mediatiedoston kesto ja ääni-/kuvaraidat ffprobesta."""

    path: str
    name: str
    duration: Fraction
    has_video: bool
    has_audio: bool
    width: int = 0
    height: int = 0
    frame_duration: Fraction | None = None
    audio_channels: int = 0
    audio_rate: int = 0
    #: Upotetun aikakoodin alku sekunteina (``timecode_seconds``), 0 ilman.
    timecode_start: Fraction = ZERO


def timecode_seconds(timecode: str, frame_duration: Fraction | None) -> Fraction:
    """``HH:MM:SS:FF`` (tai ``;``-erotin) sekunteina; tuntematon muoto on 0.

    Pudotuskehysaikakoodi luetaan kuin ilman pudotusta: autoraffkatin
    kamerat ovat kokonaislukutaajuuksisia, ja virhe olisi alle 0,1 %.
    """
    parts = str(timecode or "").replace(";", ":").split(":")
    if len(parts) != 4 or not all(p.isdigit() for p in parts):
        return ZERO
    h, m, s, f = (int(p) for p in parts)
    frames = Fraction(f) * (frame_duration or ZERO)
    return Fraction(h * 3600 + m * 60 + s) + frames


def inspect_media(paths: list[str], *, require_both: bool = True) -> list[MediaSource]:
    """Tarkista valitut mediat ja vaaditut tahdistusraidat.

    ``require_both=False`` sallii vajaat valinnat (vain kameroita tai vain
    mikrofoneja), jotta käyttöliittymä voi avata synkkauspaneelin ja
    käyttäjä lisätä puuttuvan lajin toisesta hakemistosta. Arviointi ja
    aikajanan luonti käyttävät oletusta eli vaativat täyden valinnan.
    """
    unique = list(dict.fromkeys(os.path.abspath(os.path.expanduser(p)) for p in paths))
    if require_both and len(unique) < 2:
        raise MediaImportError("Choose at least one camera and one microphone file.")
    if not unique:
        raise MediaImportError("Choose at least one camera and one microphone file.")

    sources: list[MediaSource] = []
    for path in unique:
        if not os.path.isfile(path):
            raise MediaImportError(f"Media file not found: {path}")
        info = probe.info(path)
        duration = info.get("duration")
        if duration is None or not math.isfinite(duration) or duration <= 0:
            raise MediaImportError(f"Could not read media duration: {path}")
        video = info.get("video") or {}
        audio = info.get("audio") or {}
        fps = video.get("fps")
        frame_duration = (
            Fraction(1, 1) / Fraction(str(fps)).limit_denominator(1_000_000)
            if fps and fps > 0
            else None
        )
        if not video and not audio:
            raise MediaImportError(f"Media has no usable audio or video: {path}")
        sources.append(
            MediaSource(
                path=path,
                name=Path(path).stem,
                duration=Fraction(str(duration)).limit_denominator(1_000_000),
                has_video=bool(video),
                has_audio=bool(audio),
                width=int(video.get("width") or 0),
                height=int(video.get("height") or 0),
                frame_duration=frame_duration,
                audio_channels=int(audio.get("channels") or 0),
                audio_rate=int(audio.get("rate") or 0),
                timecode_start=timecode_seconds(info.get("timecode", ""), frame_duration),
            )
        )

    if require_both:
        if not any(source.has_video and source.has_audio for source in sources):
            raise MediaImportError("Choose a camera file with reference audio.")
        # Etätallenne: jokaisen videossa on oma ääni, eikä erillistä mikkiä ole.
        # Yksi kamera yksin on yhä vajaa valinta.
        mics = any(source.has_audio and not source.has_video for source in sources)
        if not mics and sum(s.has_video and s.has_audio for s in sources) < 2:
            raise MediaImportError(
                "Choose a separate microphone recording, or one video per speaker.")
    return sources


def _full_window_seconds(reference: "MediaSource", source: "MediaSource") -> float:
    """Koko aineiston haku: viive voi olla enintään pitemmän tiedoston pituus."""
    return float(max(reference.duration, source.duration))


def _full_min_overlap_seconds(reference: "MediaSource", source: "MediaSource") -> float:
    """Pienin päällekkäisyys, jolla koko aineiston haun osumaan uskotaan."""
    shorter = float(min(reference.duration, source.duration))
    return max(
        MIN_SYNC_OVERLAP_S,
        min(FULL_SEARCH_MAX_MIN_OVERLAP_S, FULL_SEARCH_OVERLAP_FRACTION * shorter),
    )


def estimate_sync(
    paths: list[str],
    *,
    reference_path: str | None = None,
    envelope_loader=None,
    progress=None,
    window: str | float = "auto",
) -> dict:
    """Mittaa erilliset mikrofonit valitun kameran ääneen nähden.

    Pisteytys näkyy käyttöliittymässä arviona, ei automaattisena hyväksyntänä.
    ``envelope_loader`` on testiraja; normaalisti verhokäyrä puretaan ffmpegillä
    ja säilötään sovelluksen omaan välimuistiin.

    ``window`` on etsintäikkuna: ``"auto"`` (oletus) hakee ensin
    ±MAX_SYNC_SHIFT_S ja laajentaa koko aineistoon jos osuman korrelaatio
    jää alle SYNC_AUTO_THRESHOLDin, ``"full"`` hakee suoraan koko
    aineistosta, ja lukuarvo on kiinteä ikkuna sekunteina.
    """
    sources = inspect_media(paths)
    references = [source for source in sources if source.has_video and source.has_audio]
    if reference_path:
        ref_path = os.path.abspath(os.path.expanduser(reference_path))
        reference = next((source for source in references if source.path == ref_path), None)
        if reference is None:
            raise MediaImportError("Selected sync reference must be a camera with audio.")
    else:
        reference = max(references, key=lambda source: source.duration)

    tracks_to_measure = [
        source for source in sources
        if source.path != reference.path and source.has_audio
    ]
    inputs = [reference, *tracks_to_measure]
    source_by_path = {source.path: source for source in inputs}
    envelopes = {}
    load_errors: dict[str, str] = {}
    loader = envelope_loader or (
        lambda path, report: envelope_for(
            path,
            progress=lambda elapsed: report(
                elapsed,
                elapsed / float(source_by_path[path].duration),
            ),
            cache_dir=cache_dir(),
        )
    )
    for index, source in enumerate(inputs):
        def report(_done, fraction, *, index=index, source=source):
            if progress:
                progress(
                    source.name,
                    (index + min(1.0, max(0.0, fraction))) / len(inputs),
                )

        try:
            if envelope_loader:
                envelopes[source.path] = loader(source.path)
            else:
                envelopes[source.path] = loader(source.path, report)
        except Exception as exc:
            if source is reference:
                raise
            # Oikea syy talteen: muuten rivin virheeksi jää pelkkä KeyError.
            load_errors[source.path] = f"{type(exc).__name__}: {exc}"
            continue
        report(1, 1.0)
    reference_envelope = envelopes[reference.path]
    tracks = []
    for source in tracks_to_measure:
        if source.path in load_errors:
            tracks.append(
                {"path": source.path, "name": source.name,
                 "shift_seconds": None, "correlation": None,
                 "error": load_errors[source.path], "window_expanded": False}
            )
            continue
        try:
            source_envelope = envelopes[source.path]
            full = _full_window_seconds(reference, source)
            if window == "full":
                max_shift = full
            elif window == "auto":
                max_shift = MAX_SYNC_SHIFT_S
            else:
                max_shift = float(window)
                if max_shift <= 0:
                    raise MediaImportError("Sync window must be positive.")
            estimate = estimate_offset(
                reference_envelope,
                source_envelope,
                hop_seconds=HOP,
                max_shift_seconds=max_shift,
                min_overlap_seconds=(
                    _full_min_overlap_seconds(reference, source)
                    if window == "full"
                    else MIN_SYNC_OVERLAP_S
                ),
            )
            expanded = False
            if window == "auto" and (
                estimate is None or estimate.correlation < SYNC_AUTO_THRESHOLD
            ) and full > max_shift:
                retry = estimate_offset(
                    reference_envelope,
                    source_envelope,
                    hop_seconds=HOP,
                    max_shift_seconds=full,
                    min_overlap_seconds=_full_min_overlap_seconds(reference, source),
                )
                # Laajennus korvaa vain aidosti paremman osuman: heikko
                # osuma kapealla ikkunalla voi olla sattumaa, mutta vielä
                # heikompi täydestä aineistosta ei ole parannus.
                if retry is not None and (
                    estimate is None or retry.correlation > estimate.correlation
                ):
                    estimate = retry
                    expanded = True
        except MediaImportError:
            raise
        except Exception as exc:
            tracks.append(
                {"path": source.path, "name": source.name,
                 "shift_seconds": None, "correlation": None,
                 "error": str(exc), "window_expanded": False}
            )
            continue
        tracks.append(
            {
                "path": source.path,
                "name": source.name,
                "shift_seconds": estimate.shift_seconds if estimate else None,
                "correlation": estimate.correlation if estimate else None,
                "error": "" if estimate else "Not enough matching audio to estimate a shift.",
                "window_expanded": expanded,
            }
        )
    return {"reference": reference.path, "tracks": tracks}


def _role_name(name: str) -> str:
    clean = re.sub(r"[^\w.-]+", "-", name, flags=re.UNICODE).strip("-.")
    return clean or "Microphone"


def _source_path(sources: list[MediaSource], destination: str | None) -> Path:
    folder = Path(destination).expanduser().resolve() if destination else Path(sources[0].path).parent
    folder.mkdir(parents=True, exist_ok=True)
    candidate = folder / "autoraffkat-source.fcpxml"
    suffix = 2
    while candidate.exists():
        candidate = folder / f"autoraffkat-source v{suffix}.fcpxml"
        suffix += 1
    return candidate


def write_source_project(
    paths: list[str],
    shifts: dict[str, float] | None = None,
    *,
    destination: str | None = None,
) -> str:
    """Kirjoita uusi FCPXML, jossa jokainen kamera ja mikki on omalla raidallaan.

    ``shifts`` kertoo aikajanalle lisättävän siirron lähdetiedostoittain.
    Kaikkia raitoja siirretään lisäksi samalla alkuosalla, jotta FCPXML:n
    aikajanaan ei kirjoiteta negatiivisia offset-aikoja.
    """
    sources = inspect_media(paths)
    shifts = shifts or {}
    source_by_path = {source.path: source for source in sources}
    normalized_shifts: dict[str, Fraction] = {}
    for path, seconds in shifts.items():
        key = os.path.abspath(os.path.expanduser(path))
        if key not in source_by_path or not math.isfinite(seconds):
            raise MediaImportError(f"Invalid sync shift for media: {path}")
        normalized_shifts[key] = Fraction(str(seconds)).limit_denominator(1_000_000)

    origin = max(ZERO, -min(normalized_shifts.values(), default=ZERO))
    placed = [
        (source, origin + normalized_shifts.get(source.path, ZERO))
        for source in sources
    ]
    duration = max(offset + source.duration for source, offset in placed)
    video_sources = [source for source in sources if source.has_video]
    frame_duration = next(
        (source.frame_duration for source in video_sources if source.frame_duration),
        Fraction(1, 25),
    )
    # Ei nimeä: Final Cut hylkää tuntemattoman muotonimen («Encountered an
    # unexpected value», 2026-12-18) ja sen myötä muotoon viittaavat kamerat.
    format_attrs = (
        'id="r1" '
        f'frameDuration={quoteattr(format_time(frame_duration))} '
        f'width="{next((s.width for s in video_sources if s.width), 1920)}" '
        f'height="{next((s.height for s in video_sources if s.height), 1080)}"'
    )
    # Jokaiselle kameralle oma muotonsa: webkamerat eroavat koosta ja
    # nopeudesta, ja vienti laskee rajaukset muodon koosta.
    main_shape = (next((s.width for s in video_sources if s.width), 1920),
                  next((s.height for s in video_sources if s.height), 1080),
                  frame_duration)
    shape_ids = {main_shape: "r1"}

    def shape_of(source: MediaSource) -> tuple[int, int, Fraction]:
        return (source.width or main_shape[0], source.height or main_shape[1],
                source.frame_duration or frame_duration)

    for source in video_sources:
        shape_ids.setdefault(shape_of(source), f"r{len(sources) + 1 + len(shape_ids)}")

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<!DOCTYPE fcpxml>",
        '<fcpxml version="1.10">',
        "  <resources>",
        f"    <format {format_attrs}/>",
        *(f'    <format id="{rid}" frameDuration={quoteattr(format_time(step))} '
          f'width="{width}" height="{height}"/>'
          for (width, height, step), rid in shape_ids.items() if rid != "r1"),
    ]
    resource_ids: dict[str, str] = {}
    for index, source in enumerate(sources, 2):
        rid = f"r{index}"
        resource_ids[source.path] = rid
        attrs = [
            f'id="{rid}"',
            f"name={quoteattr(source.name)}",
            # Aikakoodillinen kamera alkaa aikakoodistaan, kuten Final Cutissa.
            f"start={quoteattr(format_time(source.timecode_start))}",
            f'duration={quoteattr(format_time(source.duration))}',
        ]
        if source.has_video:
            attrs += [
                'hasVideo="1"',
                'videoSources="1"',
                f'format="{shape_ids[shape_of(source)]}"',
            ]
        if source.has_audio:
            attrs += [
                'hasAudio="1"',
                'audioSources="1"',
                f'audioChannels="{source.audio_channels or 1}"',
                f'audioRate="{source.audio_rate or 48000}"',
            ]
        lines += [
            f"    <asset {' '.join(attrs)}>",
            f'      <media-rep kind="original-media" src={quoteattr(Path(source.path).as_uri())}/>',
            "    </asset>",
        ]

    lines += [
        "  </resources>",
        "  <library>",
        f"    <event name={quoteattr(Path(sources[0].path).parent.name or 'Media')}>",
        f"      <project name={quoteattr(Path(sources[0].path).parent.name or 'Autoraffkat') }>",
        f'        <sequence format="r1" duration={quoteattr(format_time(duration))} '
        'tcStart="0s" tcFormat="NDF">',
        "          <spine>",
        f'            <gap name="Source media" offset="0s" start="0s" '
        f'duration={quoteattr(format_time(duration))}>',
    ]
    video_lane = 0
    audio_lane = 0
    for source, offset in placed:
        if source.has_video:
            video_lane += 1
            lane = video_lane
            source_enable = ' srcEnable="video"' if source.has_audio else ""
            audio_role = ""
        else:
            audio_lane += 1
            lane = -audio_lane
            source_enable = ""
            audio_role = f' audioRole="dialogue.{_role_name(source.name)}"'
        lines.append(
            f'              <asset-clip ref="{resource_ids[source.path]}" lane="{lane}" '
            f"offset={quoteattr(format_time(offset))} name={quoteattr(source.name)} "
            f"start={quoteattr(format_time(source.timecode_start))} "
            f"duration={quoteattr(format_time(source.duration))}"
            f"{audio_role}{source_enable}/>"
        )
    lines += [
        "            </gap>",
        "          </spine>",
        "        </sequence>",
        "      </project>",
        "    </event>",
        "  </library>",
        "</fcpxml>",
    ]

    path = _source_path(sources, destination)
    with path.open("x", encoding="utf-8") as output:
        output.write("\n".join(lines) + "\n")
    return str(path)


# --- Esikatselu (kuuntele synkkaus ennen tuontia) ---


def _activity_mask(envelope) -> object:
    """Ääniaktiivisuus verhokäyrästä: yli keskitason + puoli hajontaa.

    Yksinkertainen energiakynnys riittää tähän: tarkoitus on vain löytää
    kohta, jossa puhutaan, ei tarkkaa puhesegmentointia.
    """
    mean = envelope.mean()
    std = envelope.std()
    return envelope > (mean + 0.5 * std)


def _best_window(cum, length: int, width: int):
    """Leveän ikkunan paras sijainti summataulukosta; palauttaa (summa, alku).

    Summataulukolla ei ole nolla-etuliitettä, joten ensimmäinen ikkuna on
    pelkkä ``cum[width - 1]`` ja vasta sitä seuraavista vähennetään edellinen.
    """
    if length <= width:
        return (float(cum[length - 1] if length else 0), 0)
    sums = cum[width - 1:].copy()
    sums[1:] -= cum[:-width]
    index = int(sums.argmax())
    return (float(sums[index]), index)


def solo_start(own, others: list, width: int) -> int:
    """Ikkunan alku, jossa tämä mikki puhuu ja on muita kovempi.

    Tasot desibeleinä. Pelkkä "yli kynnyksen" osuisi myös vuotoon, jolloin
    näytteestä kuulisi väärän ihmisen.
    """
    import numpy

    own = numpy.asarray(own, dtype=numpy.float64)
    if not own.size:
        return 0
    floor = numpy.percentile(own, 10)
    lead = numpy.full(own.shape, 20.0)
    for other in others:
        other = numpy.asarray(other, dtype=numpy.float64)[: own.size]
        lead[: other.size] = numpy.minimum(lead[: other.size], own[: other.size] - other)
    score = numpy.where(own > floor + 12.0, numpy.clip(lead, 0.0, 20.0), 0.0)
    return _best_window(numpy.cumsum(score), own.size, max(1, width))[1]


def pick_preview_spans(
    envelopes: dict,
    reference_path: str,
    tracks: list,
    *,
    hop_seconds: float = HOP,
    all_seconds: float = PREVIEW_ALL_SECONDS,
    speaker_seconds: float = PREVIEW_SPEAKER_SECONDS,
) -> dict:
    """Valitsee esikatselupätkät viiteaikajanalla.

    ``tracks`` on estimate_sync:in track-rivit (path + shift_seconds).
    Kaikki-puhuvat-pätkä valitaan niin, että mahdollisimman moni raita on
    samaan aikaan aktiivinen; kaiutinraadalle valitaan kohta, jossa juuri
    se raita on aktiivisempi kuin muut. Puutteellisen aineiston tapauksessa
    otetaan paras saatavilla oleva hetki (fallback keskelle).
    """
    import numpy

    spans: dict = {"all_seconds": all_seconds, "speaker_seconds": speaker_seconds}
    reference_envelope = envelopes[reference_path]
    ref_len = len(reference_envelope)
    if ref_len == 0:
        spans["all"] = 0.0
        spans["per_speaker"] = {}
        return spans

    masks = {}
    durations = {}
    for path, envelope in envelopes.items():
        masks[path] = numpy.asarray(_activity_mask(numpy.asarray(envelope)), dtype=numpy.float64)
        durations[path] = len(envelope) * hop_seconds

    def aligned_mask(path: str, shift: float) -> object:
        """Raidan aktiviteettimaski viiteajan ruudukossa (raita + shift = viiteaika)."""
        ref = masks[path]
        offset = int(round(shift / hop_seconds))
        aligned = numpy.zeros(ref_len, dtype=numpy.float64)
        if offset >= 0:
            src_end = min(len(ref), ref_len - offset)
            aligned[offset:offset + src_end] = ref[:src_end]
        else:
            src_start = -offset
            take = min(ref_len, len(ref) - src_start)
            if take > 0:
                aligned[:take] = ref[src_start:src_start + take]
        return aligned

    ref_mask = masks[reference_path]
    shifted = {t["path"]: aligned_mask(t["path"], t["shift_seconds"]) for t in tracks}

    all_width = max(1, int(round(all_seconds / hop_seconds)))
    spk_width = max(1, int(round(speaker_seconds / hop_seconds)))

    # Yhteinen hetki: vain kohdat joissa kaikki raadat ovat läsnä (maski > 0),
    # ja niistä ikkuna jolla suurin samaan-aikainen aktiivisuus.
    presence = numpy.minimum.reduce([ref_mask > 0, *[(m > 0) for m in shifted.values()]]) if shifted else ref_mask > 0
    if not presence.any():
        center = max(0.0, (ref_len * hop_seconds - all_seconds) / 2)
        spans["all"] = center
    else:
        stacked = numpy.minimum.reduce([ref_mask, *shifted.values()])
        cum = numpy.cumsum(stacked)
        _, start = _best_window(cum, ref_len, all_width)
        spans["all"] = start * hop_seconds

    # Kaiutinikkunat lasketaan aina kunkin raidan omasta maskista, myös
    # kun yhteistä hetkeä ei ole: muuten yksin puhuva raita esikatseltaisiin
    # viitteen puolivälistä eikä omalta aktiiviselta kohdaltaan.
    per_speaker = {}
    for path, mask in shifted.items():
        own = mask
        others = ref_mask + sum(m for p, m in shifted.items() if p != path)
        # Pieni ylipaino omalle aktiivisuudelle: tasatilanteessa valitaan
        # kohta, jossa raita edes puhuu, ei täysi hiljaisuus.
        score = own * 1.01 - numpy.minimum(others, 1.0)
        cum = numpy.cumsum(score)
        _, start = _best_window(cum, ref_len, spk_width)
        per_speaker[path] = start * hop_seconds
    spans["per_speaker"] = per_speaker
    return spans


def render_preview_clip(
    paths: list,
    reference_path: str,
    shifts: dict,
    start_seconds: float,
    duration_seconds: float,
    output_path: str,
    *,
    runner=None,
) -> str:
    """Rendaa yhden esikatselupätkän: kaikki raadat samaan videoon viiteaikana.

    ``shifts`` on polku -> sekuntiviive (viiteaika = raidan aika + viive).
    Jokainen raita leikataan kohdasta start - shift; jos raita alkaa vasta
    esikatseluikkunan jälkeen (shift > start), ääntä viivästetään adelaylla
    ja kuvaa tpad-pehmityksellä yhtä paljon, jotta kamera ei näy ennen
    alkuaan.
    """
    import subprocess

    if runner is None:
        def runner(cmd, **kw):
            return subprocess.run(cmd, check=True, capture_output=True, **kw)

    ordered = [reference_path, *[p for p in paths if p != reference_path]]
    inputs = []
    filters = []
    mix_inputs = []
    vid_labels = []
    for i, path in enumerate(ordered):
        shift = float(shifts.get(path, 0.0))
        seek = max(0.0, start_seconds - shift)
        delay_s = max(0.0, shift - start_seconds)
        delay_ms = int(round(delay_s * 1000))
        inputs += ["-ss", f"{seek:.3f}", "-t", f"{duration_seconds:.3f}", "-i", path]
        filters.append(f"[{i}:a]aresample=48000,adelay={delay_ms}:all=1[a{i}]")
        mix_inputs.append(f"[a{i}]")
        try:
            has_video = bool(probe.info(path).get("video"))
        except Exception:
            has_video = False
        if has_video:
            # Myöhemmin alkavan kameran kuva viivästetään kuten ääni:
            # tpad lisää tumman alkupätkän, jotta kamera ei näy ennen
            # aineistossa todellista alkuaan.
            vpad = (
                f"tpad=start_mode=add:start_duration={delay_s:.3f}:color=0x202020,"
                if delay_s > 0 else ""
            )
            # Sarakkeiden pitää olla samankokoisia tai hstack hylkää graafin:
            # 16:9-kamera skaalautuisi 320x180:ksi kun ääniraidan paikkake
            # on 320x240. Sovita ja pehmennä (pad) yhteiseen ruutuun.
            filters.append(
                f"[{i}:v]{vpad}scale=320:240:force_original_aspect_ratio=decrease"
                f":force_divisible_by=2,pad=320:240:(320-iw)/2:(240-ih)/2,"
                f"setsar=1[v{i}]"
            )
        else:
            # Pelkkä ääniraita: piirrä tumma ruutu, jotta pinotussa kuvassa
            # jokainen raita näkyy omassa sarakkeessaan.
            filters.append(
                f"color=c=0x202020:s=320x240:d={duration_seconds:.3f}[v{i}]"
            )
        vid_labels.append(f"[v{i}]")
    n = len(mix_inputs)
    filters.append(f"{''.join(mix_inputs)}amix=inputs={n}:normalize=0,alimiter[aout]")
    filters.append(f"{''.join(vid_labels)}hstack=inputs={n}[vout]")

    cmd = [
        binaries.get_binary_path("ffmpeg"), "-y", *inputs,
        "-filter_complex", ";".join(filters),
        "-map", "[vout]", "-map", "[aout]",
        "-t", f"{duration_seconds:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-movflags", "+faststart",
        output_path,
    ]
    try:
        runner(cmd)
    except Exception:
        # Laatikossa/libx264-puutteessa putoa mpeg4:ään; esikatselulle riittää.
        fallback = [c if c != "libx264" else "mpeg4" for c in cmd]
        runner(fallback)
    return output_path


def preview_cache_key(
    ordered_paths: list,
    reference_path: str,
    shifts: dict,
    kind: str,
    target: str,
    start: float,
    duration: float,
    *,
    stamps: dict | None = None,
) -> str:
    """Vakaa avain esikatseluvälimuistiin parametreista.

    Järjestys ja viite kuuluvat avaimeen, koska renderöinti asettaa viitteen
    ensimmäiseksi sarakkeeksi. ``stamps`` (polku -> [koko, mtime_ns])
    erottaa saman polun alle korvatun tiedoston, kuten verhovälimuistissakin.
    """
    import hashlib
    import json
    payload = json.dumps(
        {"paths": list(ordered_paths), "reference": reference_path,
         "shifts": {k: round(float(v), 3) for k, v in sorted(shifts.items())},
         "kind": kind, "target": target, "start": round(start, 2),
         "duration": round(duration, 2),
         "stamps": {k: stamps.get(k) for k in ordered_paths} if stamps else None},
        sort_keys=True,
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()
