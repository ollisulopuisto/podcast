"""Hindenburgin istunto miksaukseksi stemeinä levyllä.

Sama putki kuin autoraffkatissa (``speechmix.stems``): jokainen puheraita
käsitellään kerrallaan omaksi stemikseen levylle, ohjelman katto ja
masterointi virtaavat stemien läpi minuutin paloissa, ja lopullinen
stereotiedosto kootaan paloittain. Koko ohjelma ei ole muistissa
missään vaiheessa.

Syy: muistissa koottu miksaus tarvitsi 47 minuutin jaksolle ~40 GB eikä
mahtunut 32 GB:n koneeseen (vst s13e03, 2026-10-06). Mitattuna synteettisellä
istunnolla 0,6 GB minuutissa; autoraffkat käsittelee 64 minuutin jaksoja
samalla koneella tällä tavalla.

Musiikki ei kulje puheketjun läpi. ``session.load`` on jo sovittanut sen
tason ja kirjoittanut häivytykset, ja se kulkee katon ja masteroinnin läpi
samana stemien joukossa kuin puhe — summa on ohjelma, ja katto on summan.
"""

from __future__ import annotations

import functools
import math
import os
import shutil
import tempfile
import threading
from dataclasses import asdict
from types import SimpleNamespace

from speechmix import (
    blocks,
    chain,
    delivery,
    earshot,
    envelopes,
    masks,
    panning,
    programme,
    stems,
)
from speechmix.messages import t as translate
from speechmix.timeline import Span, Track

from . import events as live
from . import session as hindenburg
from . import stem_cache
from .domain.settings import HIGH_PASS_HZ, SpeechSettings

# Lippujen välit ja tarkistukset asuvat kevyessä moduulissa, jotta ``cli_mix``
# hylkää huonon arvon tuomatta tätä moduulia (ks. ``flag_ranges``). Nimet
# pysyvät tässäkin: ``stems_mix.check_bed_offset`` toimii kuten ennen.
from .flag_ranges import BALANCE_MAX_RANGE as BALANCE_MAX_RANGE
from .flag_ranges import BALANCE_TOLERANCE_RANGE as BALANCE_TOLERANCE_RANGE
from .flag_ranges import BED_OFFSET_RANGE as BED_OFFSET_RANGE
from .flag_ranges import check_balance_max, check_balance_tolerance, check_bed_offset

#: Puhestemien taso ennen masterointia: sama viite kuin muistissa
#: miksatessa (``cli_mix.SPEECH_REFERENCE_LUFS``), jotta kynnykset ja
#: musiikin sovitus (``session.MUSIC_LUFS``) pysyvät samassa suhteessa.
SPEECH_REFERENCE_LUFS = hindenburg.MUSIC_LUFS


def _log(message: str) -> None:
    print(f"[automixer] {message}", flush=True)


def _duration(path: str) -> float:
    import soundfile as sf

    info = sf.info(path)
    return info.frames / info.samplerate


#: Musiikkipohjan kovin hetki (lyhytaikainen äänekkyys, 3 s) näin paljon
#: **käsitellyn** puheen äänekkyyden **yllä**. Käyttäjä 2026-10-09,
#: korvakuulolta: «+1 for now»; hänen oma master on noin +1,2 dB. Aiemmin
#: −1,0 (2026-10-07, «music at most −16 LUFS») ja +7 dB (Hindenburgin
#: istunnosta, käsittelemätöntä puhetta vasten), joka teki valmiissa
#: miksauksessa +7…+10. Tutkimus (Sound On Sound, Transom): selvästi soiva
#: musiikki puheen tasolle, koska musiikin huiput ovat kovemmat.
BED_UNDER_SPEECH_DB = 1.0


def keep_change(processed_level: float, raw_level: float) -> float:
    """Musiikin muutos kun se saa saman kuin puhe: käsitelty miinus raaka, dB.

    Omistajan korvalla tekemä suhde musiikin ja puheen välillä säilyy, kun
    molempia siirretään yhtä paljon. Pyöristys on sama kuin ``bed_change``illa.
    """
    return round(processed_level - raw_level, 2)


def bed_change(spoken_level: float, bed_level: float, offset: float) -> float:
    """Kuinka paljon pohjia muutetaan, dB: kovin hetki ``offset`` puheen yllä."""
    return round(spoken_level + offset - bed_level, 2)


def balance_corrections(
    levels: dict[str, float], max_db: float, tolerance_db: float = 0.0
) -> tuple[dict[str, float], dict[str, float]]:
    """Puhujien tasaus rajattuna: ``(tehty korjaus, jälkivahvistus)`` dB, puhuja kohti.

    ``levels`` on kunkin puhujan tulotaso (LUFS). Ryhmän viite on mediaani, ja
    täysi tasaus veisi jokaisen siihen. Korjaus on viiteeseen päin enintään
    ``max_db``; jos puhujien välinen ero (suurin − pienin) on enintään
    ``tolerance_db``, korjausta ei tehdä lainkaan, koska hyvää käsin tehtyä
    tasapainoa ei kuulu näpertää.

    Ketju on jo nostanut jokaisen samalle tasolle (kynnykset seuraavat
    tavoitetta, joten sitä ei voi ohittaa), joten *jälkivahvistus* palauttaa
    sen osan keskinäisestä erosta jota ei haluttu tasata: ``tulotaso +
    korjaus − viite``. Täydessä tasauksessa se on nolla.
    """
    import statistics

    if len(levels) < 2:
        return dict.fromkeys(levels, 0.0), dict.fromkeys(levels, 0.0)
    reference = statistics.median(levels.values())
    within = max(levels.values()) - min(levels.values()) <= tolerance_db
    applied = {
        name: 0.0 if within else max(-max_db, min(max_db, reference - level))
        for name, level in levels.items()
    }
    after = {name: levels[name] + applied[name] - reference for name in levels}
    return applied, after


def scale_file(path: str, gain_db: float) -> None:
    """Kertoo tiedoston vahvistuksella paikallaan, paloittain, 32-bittisenä.

    Nolla desibeliä ei kirjoita mitään. Kirjoitus väliaikaiseen tiedostoon ja
    vaihto, jottei kesken jäänyt kirjoitus jätä puolikasta puhuja-stemiä.
    """
    if abs(gain_db) < 0.005:
        return
    from pedalboard.io import AudioFile

    factor = 10.0 ** (gain_db / 20.0)
    tmp = path + ".tmp.wav"
    with AudioFile(path) as src:
        rate = int(src.samplerate)
        with AudioFile(tmp, "w", rate, src.num_channels, bit_depth=32) as out:
            position, step = 0, 60 * rate
            while position < src.frames:
                piece = src.read(min(step, src.frames - position))
                out.write(piece * factor)
                position += piece.shape[-1]
    os.replace(tmp, path)


#: Musiikin keskikaistan leikkaus kun pohja on täysin (12 dB) puheen alla,
#: dB. Oletus, ei mitattu: käyttäjä halusi tilaa puheelle ja bassoon ja
#: kickiin koskematta; kuunneltava ennen kuin luku on tosi.
CARVE_DB = 3.0

#: Puheen panorointilaki: vakioteho, kuten automixerin oma väylä ennenkin.
#: Keskellä −3 dB kumpaankin, joten stereon äänekkyys on monon, ja musiikki
#: (tasattu puheen monotasoon) pysyy mitatulla etäisyydellään puheesta.
SPEECH_PAN_LAW = "power"


def stereo_layout(members, blocks):
    """Miten stemit soivat ulostulossa: sama laki kuin ``stems.sum_to_file``.

    Mittari mittaa tämän eikä stemien monosummaa, jotta masterointi osuu
    siihen mitä kirjoitetaan.
    """
    import numpy as np

    n = np.atleast_2d(blocks[0]).shape[-1]
    out = np.zeros((2, n), dtype=np.float64)
    for job, block in zip(members, blocks, strict=True):
        block = np.atleast_2d(block)
        left, right = stems.pan_gains(job.get("pan", 0.0), job.get("pan_law", "balance"))
        if job.get("stereo") and block.shape[0] == 2:
            out[0] += block[0] * left
            out[1] += block[1] * right
        else:
            # Both channels are the same mono stem: no pair is built, since
            # copying it into (2, n) was two more full-length arrays per piece.
            # Avoid mean(axis=0) when block has 1 channel (avoids traversal and
            # allocation; ~1.19x speedup on 60 s pieces). For center pan
            # (left == right), scale once rather than duplicating array multiplication.
            first = block[0] if block.shape[0] == 1 else block.mean(axis=0)
            if left == right:
                prod = first * left
                out[0] += prod
                out[1] += prod
            else:
                out[0] += first * left
                out[1] += first * right
    return out


def _loudness(jobs: list[dict], gate=None) -> tuple[float | None, float | None]:
    """``(integroitu, suurin lyhytaikainen)`` LUFS stemien summasta stereona.

    Paloittain levyltä, ``stereo_layout``in kautta: sama mittaus jolla
    masterointi mittaa. ``gate`` on ``stems.anyone_speaking``in tulos;
    sen kanssa integroitu lukema on puheen lukema.
    """
    import numpy as np
    from pedalboard.io import AudioFile

    from speechmix.meter import IntegratedMeter

    handles = [AudioFile(job["target"]) for job in jobs]
    try:
        rate = int(handles[0].samplerate)
        frames = min(h.frames for h in handles)
        spoken = None
        if gate is not None:
            spoken = envelopes.mask_samples(jobs[0]["track"], gate[0], gate[1], rate, frames)
        meter = IntegratedMeter(rate)
        position, step = 0, 60 * rate
        while position < frames:
            count = min(step, frames - position)
            blocks = [np.atleast_2d(h.read(count)) for h in handles]
            meter.add(stereo_layout(jobs, blocks),
                      None if spoken is None else spoken[position:position + count])
            position += count
    finally:
        for handle in handles:
            handle.close()
    keep = meter.speech() > 0.5 if gate is not None else None
    short = meter.short_term()
    loud = float(np.nanmax(short[np.isfinite(short)])) if np.isfinite(short).any() else None
    return meter.value(keep=keep), loud


#: Väli kattoon, dB, jottei katon käyrä koske As Is -raitaan pyöristyksen takia.
AS_IS_PEAK_MARGIN_DB = 0.1


def as_is_change(path: str, clip_gains, target_lufs: float) -> tuple[float, float, float] | None:
    """Valmiin raidan yksi vahvistus: ``(mitattu LUFS, muutos dB, vajaa dB)``.

    Omistajan sääntö (2026-12-28): klippien keskinäiset tasot säilyvät ja koko raita
    tuodaan puheen tasolle, mutta käsin hiljennetty klippi pysyy hiljaisena. Siksi taso
    mitataan niin kuin klippien vahvistukset olisivat nollassa, ja muutos tehdään
    raitaan sellaisena kuin se on. Muutos jää vajaaksi jos huiput osuisivat kattoon:
    rajoitin muuttaisi muutakin kuin tason. ``None``: raita on hiljaa.
    """
    import numpy as np
    from pedalboard.io import AudioFile

    from speechmix.meter import IntegratedMeter

    with AudioFile(path) as handle:
        rate, frames = int(handle.samplerate), handle.frames
        meter, peak = IntegratedMeter(rate), 0.0
        position, step = 0, 60 * rate
        while position < frames:
            block = np.atleast_2d(handle.read(min(step, frames - position)))
            count = block.shape[-1]
            peak = max(peak, chain.true_peak(block))
            undo = np.full(count, np.inf, dtype=np.float32)
            for start, length, gain in clip_gains:
                low, high = max(0, start - position), min(count, start + length - position)
                if low < high:  # päällekkäin: kovempi klippi määrää
                    undo[low:high] = np.minimum(undo[low:high], 10.0 ** (-gain / 20.0))
            undo[np.isinf(undo)] = 1.0
            meter.add(block * undo)
            position += count
    level = meter.value()
    if level is None or not math.isfinite(level) or peak <= 0.0:
        return None
    wanted = target_lufs - level
    room = programme.PROGRAM_PEAK_DB - AS_IS_PEAK_MARGIN_DB - 20.0 * math.log10(peak)
    change = min(wanted, room)
    return level, round(change, 2), round(wanted - change, 2)


def own_voice(lanes) -> dict:
    """Puhuja -> milloin **oma** ääni: aktiivinen ja enintään
    ``masks.DUCK_DOMINANCE_DB`` kovimman alla. Toisen puhujan vuoto on
    raidalla kovaa mutta ei omaa, ja lohkon taso mitattaisiin siitä."""
    import numpy as np

    active = np.stack([lane.on for lane in lanes])
    levels = np.stack([lane.level for lane in lanes])
    loudest = np.where(active, levels, -300.0).max(axis=0)
    keep = active & (levels >= loudest - masks.DUCK_DOMINANCE_DB)
    return {lane.name: keep[i] for i, lane in enumerate(lanes)}


def own_copy(path: str, workdir: str, number: int) -> str:
    """Polku jonka päälle masterointi saa kirjoittaa: ``path`` jos se on jo
    työhakemistossa, muuten linkki siihen työhakemistossa.

    Ohjelman vaiheet kirjoittavat stemin ``target``-polun uudestaan. Hindenburgin
    istunnon stemit ovat työhakemistossa valmiiksi, mutta kuulaksen kansion
    musiikki ja MASTERED ovat käyttäjän omia tiedostoja, ja ne kirjoitettiin yli.
    Linkki riittää kopion sijaan (90 min stereoa on 1,5 GB): jokainen vaihe
    kirjoittaa viereen ja vaihtaa ``os.replace``lla, joka vaihtaa linkin eikä
    tiedostoa sen takana.
    """
    if os.path.dirname(os.path.abspath(path)) == os.path.abspath(workdir):
        return path
    # Vakionimi eikä raidan nimi: nimessä saa olla kauttaviiva.
    target = os.path.join(workdir, f"own {number:02d}{os.path.splitext(path)[1]}")
    try:
        os.symlink(os.path.abspath(path), target)
    except OSError:  # Windows ilman oikeutta linkkeihin, tai levy ilman niitä
        shutil.copyfile(path, target)
    return target


def level_blocks(source: str, target: str, found: list) -> None:
    """Kirjoittaa ``source``n ``target``iin lohkojen vahvistuksella, paloittain."""
    from pedalboard.io import AudioFile

    with AudioFile(source) as src:
        rate = int(src.samplerate)
        with AudioFile(target, "w", rate, src.num_channels, bit_depth=32) as out:
            position, step = 0, 60 * rate
            while position < src.frames:
                piece = src.read(min(step, src.frames - position))
                end = position + piece.shape[-1]
                out.write(piece * blocks.gain_block(found, position, end, rate))
                position = end


def _mmss(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def review(speech: list[dict], lanes) -> tuple[dict, dict]:
    """Puhuja -> lohkot (``blocks.block_gains``) ja kovat jaksot (``loud_spans``).

    Lohkot korjataan, kovat jaksot vain merkitään: lohkon sisäinen kova
    jakso oli s13e03:ssa painotusta, ja käyttäjä jätti sen ennalleen.
    """
    found, loud = {}, {}
    if lanes is None:
        return found, loud
    own = own_voice(lanes.speakers)
    for t in speech:
        lane = next(x for x in lanes.speakers if x.name == t["name"])
        found[t["name"]] = blocks.block_gains(lane.level, own[t["name"]])
        loud[t["name"]] = blocks.loud_spans(lane.level, own[t["name"]], found[t["name"]])
    return found, loud


def write_flags(path: str, found: dict, loud: dict, block_level: bool = True) -> int:
    """Kuuntelulista: mitä muutettiin ja mitä vain merkittiin, ajassa."""
    rows = []
    for name, items in found.items():
        for b in items:
            if b.gain_db and block_level:
                rows.append((b.start, f"{_mmss(b.start)}–{_mmss(b.end)}  {name}  block "
                             f"{b.deviation_db:+.1f} dB off its level, gain {b.gain_db:+.1f} dB"))
    for name, items in loud.items():
        for x in items:
            rows.append((x.start, f"{_mmss(x.start)}–{_mmss(x.end)}  {name}  loud "
                         f"{x.excess_db:+.1f} dB over its block (not changed)"))
    rows.sort()
    with open(path, "w", encoding="utf-8") as handle:
        for _, line in rows:
            handle.write(line + "\n")
    return len(rows)


def flags(session_path: str, path: str, loader=None) -> int:
    """Pelkkä kuuntelulista ilman miksausta: lohkot ja kovat jaksot."""
    workdir = tempfile.mkdtemp(
        prefix="automixer-", dir=os.path.dirname(os.path.abspath(path)) or None
    )
    try:
        loaded = (loader or hindenburg.load)(session_path, workdir)
        speech = [t for t in loaded.tracks if t["type"] == "speech"]
        lanes = stems.grid_from_files({t["name"]: t["path"] for t in speech}) if speech else None
        count = write_flags(path, *review(speech, lanes))
        _log(f"{count} places to listen to → {path}")
        return count
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _deliver(output: str, target: str, chapters, kbps: int | None) -> None:
    """Yksi valmis tiedosto miksauksesta, ja mitä siitä tarkistettiin."""
    made = delivery.deliver(output, target, chapters, kbps)
    if made.ok:
        _log(f"delivered and checked → {made.path}")
    else:
        why = [made.error] if made.error else [
            f"{c.name}: {c.detail}" for c in made.checks if not c.ok
        ]
        _log(f"! {os.path.basename(target)} was not delivered: {'; '.join(why)}. "
             f"The mix is fine: {output}")
    live.emit("delivered", path=made.path, format=made.format, ok=made.ok,
              checks=[asdict(c) for c in made.checks],
              **({"error": made.error} if made.error else {}))


def _sum_to_mono(jobs: list[dict], target: str, ducks: dict) -> None:
    """Käsitellyt puheraidat yhteen, vaimennuksineen, monona ja minuutti kerrallaan."""
    import numpy as np
    from pedalboard.io import AudioFile

    handles = [AudioFile(job["target"]) for job in jobs]
    try:
        rates = {int(h.samplerate) for h in handles}
        if len(rates) > 1:
            raise stems.StemError(
                f"the speech tracks have different sample rates ({sorted(rates)}): "
                "one run for all voices needs one rate"
            )
        rate, frames = rates.pop(), max(h.frames for h in handles)
        with AudioFile(target, "w", rate, 1, bit_depth=32) as out:
            for low in range(0, frames, 60 * rate):
                high = min(frames, low + 60 * rate)
                total = np.zeros(high - low, dtype=np.float32)
                for job, handle in zip(jobs, handles, strict=True):
                    count = min(high, handle.frames) - low
                    if count <= 0:
                        continue
                    block = np.atleast_2d(handle.read(count)).mean(axis=0)
                    gain = stems.envelope_block(job, ducks, low, low + count, rate)
                    total[:count] += (block * gain).astype(np.float32)
                out.write(total[None, :])
    finally:
        for handle in handles:
            handle.close()


def plugin_buses(tags, names: list[str]) -> list[tuple[dict, list[str]]]:
    """Merkinnät väyliksi: ``(merkintä, raitojen nimet)``, järjestyksessä.

    Raita on koko nimi, tai osa joka sopii yhteen puheraitaan. Virhe pysäyttää
    ennen työtä: väärä nimi jättäisi raidan hiljaa ilman liitännäistä.
    """
    buses: dict = {}
    taken = set()
    for tag in tags:
        wanted = tag["track"].strip().lower()
        found = [n for n in names if n.lower() == wanted] or [
            n for n in names if wanted and wanted in n.lower()]
        if len(found) != 1:
            raise stems.StemError(
                f"--track-plugin: '{tag['track']}' matches "
                + ("several speech tracks: " if found else "no speech track. There are: ")
                + ", ".join(found or names))
        if found[0] in taken:
            raise stems.StemError(f"--track-plugin: '{found[0]}' is given twice")
        taken.add(found[0])
        key = (tag["plugin"], tag.get("run", ""))
        buses.setdefault(key, (tag, []))[1].append(found[0])
    return list(buses.values())


def _plugin_label(path: str) -> str:
    return earshot.NAME if path == earshot.SPEC else os.path.splitext(os.path.basename(path))[0]


def _shared_run(members, microphones, path: str, tag: dict, state: str, caching: bool,
                settings, solos, speaking, ducks, balance_max: float,
                balance_tolerance: float, result, workdir: str, progress) -> None:
    """Merkityt mikit yhdeksi tiedostoksi ja liitännäinen kerran sille, ennen ketjua.

    Vuoto pois ensin, kuten yhdellä raidalla: liitännäinen rikkoo sen lineaarisen
    suhteen johon poisto perustuu. Sitten puhujat samalle tasolle tasauksen omalla
    säännöllä, koska ketju näkee tämän jälkeen vain yhden äänen, ja hiljaiset mikit
    kiinni, ettei jokaisen huone kerry summaan.
    """
    import numpy as np
    from pedalboard.io import AudioFile

    parts = []
    for job in members:
        with AudioFile(job["source"]) as handle:
            rate, audio = int(handle.samplerate), handle.read(handle.frames)
        audio = audio.mean(axis=0, keepdims=True)
        others = [m for m in microphones if m is not job]
        if settings.debleed:
            stems.debleed(job, audio, rate, 0.0, solos, others, result)
        part = dict(job, target=os.path.join(
            workdir, f"{hindenburg.file_part(job['name'])} [bus].wav"), pan=0.0)
        with AudioFile(part["target"], "w", rate, 1, bit_depth=32) as out:
            out.write(np.ascontiguousarray(audio, dtype=np.float32))
        del audio
        parts.append(part)
    levels = {p["name"]: _loudness([p], (speaking[p["speaker"]], 0.0))[0] for p in parts}
    levels = {name: level for name, level in levels.items() if level is not None}
    applied, _ = balance_corrections(levels, balance_max, balance_tolerance)
    for part in parts:
        gain = applied.get(part["name"], 0.0)
        scale_file(part["target"], gain)
        if part["name"] in levels:
            _log(f"  {part['name']}: {levels[part['name']]:.1f} LUFS → {gain + 0.0:+.1f} dB")
            live.emit("balance", track=part["name"], lufs=levels[part["name"]],
                      applied_db=gain + 0.0, limit_db=balance_max)
    _sum_to_mono(parts, path, ducks)
    for part in parts:
        os.remove(part["target"])
    _through_bus(path, tag["plugin"], dict(tag.get("params") or {}), state, caching, progress)


def _through_bus(path: str, plugin_path: str, params: dict, state: str,
                 caching: bool, progress) -> None:
    """Liitännäinen kerran summalle, tiedosto paikallaan.

    ``speech_plugins_on_bus`` ajaa tämän ketjun **jälkeen**: raidat on tasattu ja
    hiljaiset mikit kiinni, mutta liitännäinen kuulee kompressoidun puheen.
    ``_shared_run`` ajaa sen ennen ketjua. Kummassakin äänet jäävät keskelle, eikä
    kumpaakaan ole kuunneltu raidoittain ajettua vasten (2026-12-28).

    Tulos on välimuistissa kuten raidatkin: tunnin jakso on Earshotille 1–4 tuntia.
    """
    import numpy as np
    from pedalboard.io import AudioFile

    entry = stem_cache.key({
        "bus": stem_cache.audio_digest(path), "id": stem_cache.plugin_digest(plugin_path),
        "params": params, "state": stem_cache.key({"s": state}) if state else "",
    }) if caching else ""
    if entry and stem_cache.has(entry) and stem_cache.fetch(entry, path) is not None:
        _log("  speech bus: from the cache, plug-in not run")
        progress(1.0)
        return
    with AudioFile(path) as handle:
        rate, before = int(handle.samplerate), handle.read(handle.frames)
    progress(0.0)
    pool = chain.load_pool(plugin_path, params, chain.worker_count(0), state or None)
    try:
        if hasattr(pool, "progress"):
            pool.progress = progress
        after = chain.apply_plugin(pool, before, rate)
    finally:
        if hasattr(pool, "close"):
            pool.close()
    if plugin_path != earshot.SPEC:  # Earshot mittaa siirtymänsä itse, omalla rajallaan
        lag = chain.lag_samples(before[0], after[0], rate)
        if abs(lag) > int(rate * stems.MAX_LAG_MS / 1000):
            raise stems.StemError(translate(
                "audio.plugin_shifted", samples=lag, ms=lag / rate * 1000, name="speech bus"))
    with AudioFile(path, "w", rate, 1, bit_depth=32) as out:
        out.write(np.ascontiguousarray(after[:1], dtype=np.float32))
    if entry:
        stem_cache.store(entry, path, {"gain_db": 0.0})
    progress(1.0)


def mix(
    session_path: str,
    output: str,
    target_lufs: float = -16.0,
    plugin_path: str = "",
    plugin_params: dict | None = None,
    plugin_state: str = "",
    track_params: dict | None = None,
    speech_plugins_on_bus: bool = False,
    track_plugins=(),
    high_pass: bool = True,
    declick: bool = True,
    declick_sensitivity: float = 0.5,
    rider: bool = True,
    debleed: bool = True,
    mic_duck: bool = True,
    mic_duck_db: float | None = None,
    block_level: bool = True,
    bed_under_speech_db: float | None = None,
    balance_speakers_max_db: float | None = None,
    balance_speakers_tolerance_db: float = 0.0,
    keep_music_level: bool = False,
    cache: bool | None = None,
    loader=None,
    progress=None,
    events: bool = False,
    formats=(),
    kbps: int | None = None,
    chapters=(),
) -> stems.StemResult:
    """Miksaa istunnon ``output``iin. Palauttaa ohjelman tason tulokset.

    ``loader(path, workdir)`` antaa raidat ``session.Loaded``ina; oletus lukee
    Hindenburgin istunnon. ``mix_folder`` antaa kuulaksen kansion.

    ``progress(prosentti, viesti)`` saa kokonaisluvun 0–100 ja lyhyen viestin;
    prosentit nousevat eivätkä laske. Keskeytys: nosta poikkeus takaisinkutsusta,
    työhakemisto siivotaan.

    ``speech_plugins_on_bus``: liitännäinen ajetaan kerran kaikkien puheraitojen
    summalle (``_through_bus``) eikä joka raidalle. Yhdellä mikillä ei eroa.

    ``track_plugins``: ``{"track", "plugin", "run", "params"}`` merkittyä raitaa kohti.
    Raidat joilla on sama liitännäinen ja sama ``run`` ovat yksi väylä: ne summataan
    ennen ketjua, liitännäinen ajetaan kerran, ja siitä eteenpäin väylä on yksi ääni
    (``_shared_run``). Yksin merkitty raita kulkee kuten ennen. Muut raidat saavat
    ``plugin_path``in, jos se on annettu.

    ``bed_under_speech_db``: musiikkipohjan kovin hetki näin monta dB käsitellyn
    puheen **suhteen** (negatiivinen = hiljempaa); ``None`` on
    ``BED_UNDER_SPEECH_DB``. Virheellinen arvo pysäyttää ennen työtä.

    ``keep_music_level``: pohjia ei soviteta puheeseen vaan ne saavat saman
    muutoksen kuin puhe sai (käsitelty miinus raaka taso), jolloin käyttäjän
    korvalla tekemä suhde säilyy. Raidan fader (``gain_db``) ei ole mukana:
    kuulas päättää, onko se stemeissä. Ei yhdessä ``bed_under_speech_db``n kanssa.

    ``balance_speakers_max_db``: enintään näin monta dB automaatio saa siirtää
    puhujan tasoa ryhmän mediaaniin päin (0 = käyttäjän tasot jäävät); ``None``
    on täysi tasaus kuten ennen. ``balance_speakers_tolerance_db``: jos puhujat
    ovat enintään näin lähellä toisiaan, heitä ei koske.

    ``cache``: käsitellyt puheraidat otetaan välimuistista, kun raidan syöte ja
    ketjun asetukset ovat samat (``stem_cache``). ``None`` on
    ``AUTOMIXER_CACHE`` (oletus päällä), ``False`` ohittaa välimuistin.

    ``formats``: valmiista miksauksesta tehtävät tiedostot (``mp3``, ``m4a``,
    ``flac``) ``output``in viereen, bittinopeutena ``kbps`` ja mukana
    ``chapters`` (``delivery.Chapter``, sekunteja miksauksen alusta). Jokainen
    avataan ja tarkistetaan (``speechmix.delivery``). Epäonnistunut toimitus
    kerrotaan (``delivered``, ``ok: false``) mutta ei kaada miksausta: WAV on
    valmis ja hyvä.
    """
    targets = [f"{os.path.splitext(output)[0]}.{kind}" for kind in dict.fromkeys(formats)]
    for target in targets:
        delivery.check_target(output, target)
    if kbps is not None:
        kbps = delivery.check_kbps(kbps)
    if keep_music_level and bed_under_speech_db is not None:
        raise ValueError(
            "keep_music_level and bed_under_speech_db exclude each other "
            "(--keep-music-level, --bed-under-speech-db)"
        )
    if track_plugins and speech_plugins_on_bus:
        raise ValueError("track_plugins and speech_plugins_on_bus exclude each other")
    bed_offset = (
        BED_UNDER_SPEECH_DB
        if bed_under_speech_db is None
        else check_bed_offset(bed_under_speech_db)
    )
    balance_max = (
        float("inf")
        if balance_speakers_max_db is None
        else check_balance_max(balance_speakers_max_db)
    )
    balance_tolerance = check_balance_tolerance(balance_speakers_tolerance_db)

    def tick(percent, message):
        live.emit(
            "progress", percent=int(percent), message=" ".join(str(message).split()) or "-"
        )
        if progress is not None:
            progress(int(percent), message)

    live.enable(events)

    result = stems.StemResult()
    workdir = tempfile.mkdtemp(
        prefix="automixer-", dir=os.path.dirname(os.path.abspath(output)) or None
    )
    try:
        loaded = (loader or hindenburg.load)(session_path, workdir)
        for note in loaded.notes:
            _log(f"! {note}")
            live.emit("warning", message=note)
        tick(5, "loaded the tracks")
        speech = [t for t in loaded.tracks if t["type"] == "speech"]
        music = [t for t in loaded.tracks if t["type"] == "music"]
        buses = plugin_buses(track_plugins, [t["name"] for t in speech])
        for spec in {tag["plugin"] for tag, _ in buses}:
            chain.require_installed(spec)
        mastered = [t for t in loaded.tracks if t["type"] == "mastered"]
        if not speech and not music and not mastered:
            raise stems.StemError("no audio tracks in the session")
        seconds = loaded.duration
        late = [c.title for c in chapters if c.start >= seconds] if targets else []
        if late:
            raise stems.StemError(
                f"chapters start after the end of the session ({_mmss(seconds)}): "
                + ", ".join(late)
            )

        def placed(path: str, name: str) -> Track:
            # Kaikki stemit ovat aikajanan mittaisia ja alkavat nollasta:
            # ``session.load`` kokosi ne niin.
            return Track(path=path, speaker=name, spans=[Span(0.0, _duration(path), 0.0)])

        settings = SimpleNamespace(
            **asdict(SpeechSettings(
                high_pass_hz=HIGH_PASS_HZ if high_pass else 0.0,
                declick=declick,
                declick_sensitivity=declick_sensitivity,
                rider=rider,
            )),
            debleed=debleed,
        )

        # Puheruudukko raa'oista stemeistä, verhokäyristä — ei näytteinä.
        grid = None
        lanes = stems.grid_from_files({t["name"]: t["path"] for t in speech}) if speech else None
        if len(speech) > 1:
            grid = lanes
            _log(f"speech grid: {len(grid.speakers)} microphones")

        # Lohkotaso ennen ketjua: eri otto, eri päivä, eri etäisyys —
        # vakio vahvistus koko lohkolle, kuten käyttäjä tekee Hindenburgissa.
        # Kovat jaksot lohkojen sisällä vain merkitään kuuntelulistaan.
        found_all, loud_all = review(speech, lanes)
        listing = os.path.splitext(output)[0] + " flags.txt"
        count = write_flags(listing, found_all, loud_all, block_level)
        _log(f"{count} places to listen to → {listing}")
        tick(15, "checked the levels")
        for name, items in loud_all.items():
            for x in items:
                _log(f"loud {name} {_mmss(x.start)}–{_mmss(x.end)}: "
                     f"{x.excess_db:+.1f} dB over its block (not changed)")
                live.emit("loud", track=name, start_s=x.start, end_s=x.end,
                          excess_db=x.excess_db)
        if block_level and lanes is not None:
            for number, t in enumerate(speech):
                found = found_all[t["name"]]
                fixed = [b for b in found if b.gain_db]
                for b in fixed:
                    _log(f"block {t['name']} {_mmss(b.start)}–{_mmss(b.end)}: "
                         f"{b.deviation_db:+.1f} dB off, gain {b.gain_db:+.1f} dB")
                    live.emit("block", track=t["name"], start_s=b.start, end_s=b.end,
                              deviation_db=b.deviation_db, gain_db=b.gain_db)
                if fixed:
                    leveled = os.path.join(workdir, f"{number:02d} {hindenburg.file_part(t['name'])} [level].wav")
                    level_blocks(t["path"], leveled, found)
                    t["path"] = leveled
        solos = masks.solo_masks(grid) if (grid is not None and debleed) else {}
        speaking = masks.speech_masks(grid) if grid is not None else None

        on_bus = bool(plugin_path) and speech_plugins_on_bus and len(speech) > 1
        each_plugin = "" if on_bus else plugin_path  # mitä ajetaan joka raidalle
        if on_bus:
            chain.require_installed(plugin_path)  # nyt eikä raitojen jälkeen
            if track_params:
                note = "one run for all voices: per-track parameters are not used"
                _log(f"! {note}")
                live.emit("warning", message=note)
        shared = [(tag, names) for tag, names in buses if len(names) > 1]
        own = {names[0]: tag for tag, names in buses if len(names) == 1}
        # Liitännäinen on pisin vaihe: palkki kulkee siellä missä se ajetaan.
        tracks_start = 60 if shared else 15
        tracks_end = 30 if on_bus else 75

        pans = panning.spread(len(speech))
        jobs = []
        for number, t in enumerate(speech):
            target = os.path.join(workdir, f"{number:02d} {hindenburg.file_part(t['name'])} [mix].wav")
            jobs.append({
                "key": t["name"], "name": t["name"], "speaker": t["name"],
                "track": placed(t["path"], t["name"]),
                "source": t["path"], "target": target,
                "target_lufs": SPEECH_REFERENCE_LUFS, "gain_db": 0.0,
                "speech": True, "mono": True, "pan": pans[number],
                "pan_law": SPEECH_PAN_LAW,
            })

        ducks = {}
        if mic_duck and grid is not None:
            duck = SimpleNamespace(**{
                name: getattr(masks, f"DUCK_{name.upper()}")
                for name in ("db", "fade", "release", "hold", "lookahead",
                             "min_open", "min_closed", "dominance_db")
            }, duck=True)
            if mic_duck_db is not None:
                duck.db = float(mic_duck_db)
            duck.duck_db = duck.db
            for name in ("fade", "release", "hold", "lookahead", "min_open",
                         "min_closed", "dominance_db"):
                setattr(duck, f"duck_{name}", getattr(duck, name))
            ducks = envelopes.duck_envelopes(grid, duck, 0.0)

        caching = stem_cache.enabled(cache)
        microphones = list(jobs)  # mikit; ``jobs`` on se mikä soi
        merged: set[str] = set()  # väylien nimet: vuoto on jo poistettu
        for number, (tag, names) in enumerate(shared):
            members = [j for j in microphones if j["name"] in names]
            name = " + ".join(j["name"] for j in members)
            path = os.path.join(workdir, f"bus {number:02d}.wav")
            low = 15 + 45 * number / len(shared)
            _log(f"{name}: one run of {_plugin_label(tag['plugin'])} for {len(members)} tracks")
            if track_params:
                live.emit("warning", message=f"{name}: per-track parameters are not used")
                _log(f"! {name}: per-track parameters are not used")
            _shared_run(
                members, microphones, path, tag, plugin_state, caching, settings, solos,
                speaking, ducks, balance_max, balance_tolerance, result, workdir,
                lambda share, low=low, name=name: tick(
                    low + 45 / len(shared) * share, f"{name}: plug-in"),
            )
            merged.add(name)
            heard = [speaking[j["speaker"]] for j in members]
            speaking[name] = functools.reduce(lambda a, b: a | b, heard)
            voice = dict(members[0], key=name, name=name, speaker=name, source=path,
                         track=placed(path, name),
                         target=os.path.join(workdir, f"bus {number:02d} [mix].wav"))
            jobs = [voice if j is members[0] else j for j in jobs if j is members[0] or j not in members]
        for job, pan in zip(jobs, panning.spread(len(jobs)), strict=True):
            job["pan"] = pan

        def partners_of(job) -> list[dict]:
            """Mikit joiden vuoto raidasta poistetaan. Väylästä se on jo poistettu."""
            return [] if job["name"] in merged else [m for m in microphones if m is not job]

        pools: dict = {}

        def plugin_of(name: str) -> str:
            if name in merged:
                return ""
            return own[name]["plugin"] if name in own else each_plugin

        def params_for(name: str) -> dict:
            params = dict((own[name]["params"] if name in own else plugin_params) or {})
            for track, per_plugin in (track_params or {}).items():
                if track and track in name.lower():
                    for key, values in per_plugin.items():
                        if key in os.path.basename(plugin_of(name)).lower():
                            params.update(values)
            return params

        pools_lock = threading.Lock()
        shares: dict[str, float] = {}  # raidan osuus valmiina, 1 = valmis

        def plugin_for(name: str):
            spec = plugin_of(name)
            if not spec:
                return None
            params = params_for(name)
            key = (spec, *sorted(params.items()))
            with pools_lock:
                if key not in pools:
                    pools[key] = chain.load_pool(
                        spec, params, chain.worker_count(0), plugin_state or None
                    )
                return pools[key]

        speech_names = [j["name"] for j in jobs if j.get("speech")]

        inputs = {
            j["key"]: stem_cache.audio_digest(j["source"])
            for j in {j["key"]: j for j in (*microphones, *jobs)}.values()
        } if caching else {}
        plugin_ids = {
            spec: stem_cache.plugin_digest(spec) for spec in {plugin_of(j["name"]) for j in jobs}
        } if caching else {}

        def cache_key(job) -> str:
            # Ks. ``stem_cache``: vain se mistä tämän raidan ketjun tulos riippuu.
            partners = partners_of(job)
            mixing_in = bool(settings.debleed) and bool(partners)
            spec = plugin_of(job["name"])
            return stem_cache.key({
                "source": inputs[job["key"]],
                "job": {k: job.get(k) for k in
                        ("target_lufs", "gain_db", "speech", "mono", "bit_depth")},
                "settings": vars(settings),
                "own": stem_cache.mask_digest((speaking or {}).get(job["speaker"])),
                "others": sorted(
                    (o["name"], inputs[o["key"]],
                     stem_cache.mask_digest(solos.get(o["speaker"])))
                    for o in partners
                ) if mixing_in else None,
                "solo": stem_cache.mask_digest(solos.get(job["speaker"])) if mixing_in else None,
                "plugin": {
                    "id": plugin_ids[spec],
                    "params": params_for(job["name"]) if spec else None,
                    "state": stem_cache.key({"s": plugin_state}) if plugin_state and spec else "",
                },
            })

        # Avaimet pääsäikeessä: liitännäistä ei ladata raidoille, jotka tulevat
        # välimuistista (dxRevive-varanto vie sekunteja).
        entries = {j["key"]: cache_key(j) for j in jobs} if caching else {}
        ready = {k for k, entry in entries.items() if stem_cache.has(entry)}

        def cached(job, trail):
            entry = entries[job["key"]]
            meta = stem_cache.fetch(entry, job["target"]) if job["key"] in ready else None
            if meta is None:
                return entry, None
            if meta.get("notes"):
                result.notes[job["key"]] = list(meta["notes"])
            if meta.get("backoff") is not None:
                result.backoffs[job["key"]] = meta["backoff"]
            for stage in trail.order:
                if stage not in trail.skipped:
                    trail.reached(stage)
            _log(f"  {job['name']}: from the cache, chain not run")
            return entry, float(meta["gain_db"])

        def work(job):
            _log(f"{job['name']}: processing")
            partners = partners_of(job)
            if job.get("speech"):
                live.emit("track", index=speech_names.index(job["name"]) + 1,
                          total=len(speech_names), name=job["name"])
            # The library reports a stage when it is done; the order is fixed,
            # so the trail can say which one starts next. De-bleeding is the
            # one stage that is switched off per track (``stems.process_stem``).
            trail = live.StageTrail(
                job["name"],
                ["read", "debleed", *(chain.STAGES_PLUGIN if plugin_of(job["name"]) else chain.STAGES_PLAIN),
                 "duck", "write"],
                skipped=set() if (debleed and job.get("speech") and partners) else {"debleed"},
            )
            trail.begin()

            def stage_done(name, share, who=job["name"]):
                if name == "restoring":  # prosentti Earshotin sisältä, ei valmis vaihe
                    with pools_lock:
                        shares[who] = share
                        tick(tracks_start + (tracks_end - tracks_start) * sum(shares.values()) / len(jobs),
                             f"{who} restoring")
                    return
                _log(f"  {who}: {name}")
                trail.reached(name)

            entry = None
            if caching:
                entry, gain = cached(job, trail)
                if gain is not None:
                    return gain
            # Lukon takana: välimuistin raita voi kadota avainten laskun jälkeen,
            # ja silloin varanto ladataan tässä säikeessä.
            plugin = plugin_for(job["name"])
            gain = stems.process_stem(
                job, settings, plugin, 0.0, stage_done, 0.0, solos, partners, result,
                speaking,
            )
            if entry is not None:
                stem_cache.store(entry, job["target"], {
                    "gain_db": gain,
                    "notes": list(result.notes.get(job["key"], [])),
                    "backoff": result.backoffs.get(job["key"]),
                })
            return gain

        # Liitännäisvarannot luodaan pääsäikeessä ennen rinnakkaisia ajoja:
        # ``plugin_for`` täyttää sanakirjaa, eikä kahden säikeen pidä luoda
        # samaa varantoa kahdesti.
        for job in jobs:
            if job["key"] not in ready:
                plugin_for(job["name"])
        workers = stems.parallel_count(
            [stems.stem_size(j["source"]) for j in jobs], report=_log
        )
        try:
            for job, gain, error in stems.run_parallel(jobs, work, workers):
                if error is not None:
                    raise error
                result.gains[job["key"]] = gain
                with pools_lock:
                    shares[job["name"]] = 1.0
                    tick(tracks_start + (tracks_end - tracks_start) * sum(shares.values()) / len(jobs),
                         f"{job['name']} processed")
        finally:
            for pool in pools.values():
                if hasattr(pool, "close"):
                    pool.close()

        # Puhujien keskinäinen taso. Ketju nosti jokaisen samalle tasolle; raja
        # palauttaa osan erosta, jonka käyttäjä halusi jättää.
        levels = {
            job["name"]: SPEECH_REFERENCE_LUFS - result.gains[job["key"]]
            for job in jobs
            if result.gains.get(job["key"]) is not None
        }
        if len(levels) >= 2:
            applied, after = balance_corrections(levels, balance_max, balance_tolerance)
            for job in jobs:
                if job["name"] in after:
                    scale_file(job["target"], after[job["name"]])
            for name, level in levels.items():
                live.emit("balance", track=name, lufs=level, applied_db=applied[name] + 0.0,
                          limit_db=balance_max)
            limit = "no limit" if math.isinf(balance_max) else f"limit {balance_max:.1f} dB"
            _log(
                "balance: "
                + ", ".join(
                    f"{name} {level:.1f} LUFS → {applied[name] + 0.0:+.1f} dB"
                    for name, level in levels.items()
                )
                + f" ({limit}, tolerance {balance_tolerance:.1f} dB)"
            )

        extra = programme.shared_backoff(result.backoffs)
        if on_bus:
            bus = os.path.join(workdir, "speech bus.wav")
            _sum_to_mono(jobs, bus, ducks)
            _through_bus(
                bus, plugin_path, dict(plugin_params or {}), plugin_state, caching,
                lambda share: tick(tracks_end + (75 - tracks_end) * share, "speech bus: plug-in"),
            )
            # Vaimennus on jo summassa, ja peruutus on kaikilla sama.
            extra = {"speech bus": min(extra.values(), default=0.0)}
            ducks = {}
            jobs = [{
                "key": "speech bus", "name": "speech bus", "speaker": "",
                "track": placed(bus, "speech bus"), "source": bus, "target": bus,
                "speech": True, "mono": True, "pan": 0.0, "pan_law": SPEECH_PAN_LAW,
                "bit_depth": 32,
            }]
        voices = len(jobs)
        if caching:
            stem_cache.prune()

        ducked_by = {t["name"]: t.get("ducked") for t in music}
        for number, t in enumerate(music):
            # Musiikki on jo tasollaan ja häivytetty (``session.load``); se
            # kulkee katon ja masteroinnin läpi summan osana.
            jobs.append({
                "key": t["name"], "name": t["name"], "speaker": "",
                "track": placed(t["path"], t["name"]),
                "source": t["path"], "target": own_copy(t["path"], workdir, number),
                "speech": False, "programme": True, "stereo": True,
                "bit_depth": 32,
            })

        for number, t in enumerate(mastered, start=len(music)):
            # Valmis ääni: kulkee summaan yhdellä vahvistuksella (``as_is_change``). Ei
            # puheketjua, ei sovitusta puheeseen, ei vaimennusta eikä
            # keskikaistan leikkausta (``ducked``/``carve_db`` jätetään pois).
            # Mukana ``programme``, joten loppumiksauksen mittaus ja katto
            # näkevät sen summassa. ``finished``: ei ohjelman nostoa eikä
            # vetoa, mutta katon käyrä koskee sitä (``stems._lift``).
            jobs.append({
                "key": t["name"], "name": t["name"], "speaker": "",
                "track": placed(t["path"], t["name"]),
                "source": t["path"], "target": own_copy(t["path"], workdir, number),
                "speech": False, "programme": True, "stereo": True,
                "finished": True, "bit_depth": 32,
            })

            if not voices:
                continue  # ei puhetta johon tasata
            if "clip_gains" not in t:
                _log(f"as is {t['name']}: level not changed, tracks.json has no clip_gains")
                continue
            found = as_is_change(t["path"], t["clip_gains"], target_lufs)
            if found is None:
                continue
            level, change, short = found
            extra[t["name"]] = change
            _log(f"as is {t['name']}: {level:.1f} LUFS → {change:+.1f} dB, one gain")
            live.emit("as_is", track=t["name"], lufs=level, change_db=change, short_db=short)
            if short:
                note = f"{t['name']}: {short:.1f} dB under the speech, its peaks leave no more room"
                _log(f"! {note}")
                live.emit("warning", message=note)

        deliver = SimpleNamespace(
            target_lufs=target_lufs,
            program_peak_db=programme.PROGRAM_PEAK_DB,
            program_limit_budget_db=programme.PROGRAM_LIMIT_BUDGET_LU,
        )

        # Pohjat käsitellyn puheen tasolle: kovin hetki ``BED_UNDER_SPEECH_DB``
        # puheen alla. Mitataan ketjun jälkeen, koska vain se pysyy
        # masteroinnin läpi — molemmat nostetaan samalla.
        speech_jobs = jobs[:voices]
        music_jobs = jobs[voices:voices + len(music)]
        if speech_jobs and music_jobs:
            gate = stems.anyone_speaking(grid, 0.0)
            spoken_level, _ = _loudness(speech_jobs, gate)
            if keep_music_level:
                # Sama mittaus raakana: stemit sellaisina kuin ne tulivat.
                raw_level, _ = _loudness(
                    [dict(job, target=job["source"]) for job in microphones], gate
                )
                if spoken_level is not None and raw_level is not None:
                    change = keep_change(spoken_level, raw_level)
                    for job in music_jobs:
                        extra[job["key"]] = extra.get(job["key"], 0.0) + change
                    _log(f"beds: kept your levels: speech {raw_level:.1f} → "
                         f"{spoken_level:.1f} LUFS → beds {change:+.1f} dB "
                         f"(the same as the speech)")
                    live.emit("bed", mode="keep", speech_lufs=spoken_level,
                              speech_raw_lufs=raw_level, change_db=change)
            else:
                _, bed_level = _loudness(music_jobs)
                if spoken_level is not None and bed_level is not None:
                    change = bed_change(spoken_level, bed_level, bed_offset)
                    for job in music_jobs:
                        extra[job["key"]] = extra.get(job["key"], 0.0) + change
                    _log(f"beds: loudest {bed_level:.1f} LUFS, speech {spoken_level:.1f} "
                         f"→ beds {change:+.1f} dB "
                         f"(loudest moment {bed_offset:+.1f} dB from the speech)")
                    live.emit("bed", mode="fit", loudest_lufs=bed_level,
                              speech_lufs=spoken_level, change_db=change,
                              offset_db=bed_offset)
        tick(80, "mastering")
        stems.program_deliver(jobs, result, ducks, extra, deliver,
                              stems.anyone_speaking(grid, 0.0),
                              layout=stereo_layout)

        sources = [
            stems.Source(job["target"], [(0.0, seconds, 0.0)],
                         duck=ducks.get(job["speaker"]), pan=job["pan"],
                         pan_law=job["pan_law"])
            for job in jobs[:voices]
        ] + [
            stems.Source(job["target"], [(0.0, seconds, 0.0)], stereo=True,
                         ducked=ducked_by.get(job["key"]), carve_db=CARVE_DB)
            for job in jobs[voices:voices + len(music)]
        ] + [
            stems.Source(job["target"], [(0.0, seconds, 0.0)], stereo=True)
            for job in jobs[voices + len(music):]
        ]
        tick(92, "writing the mix")
        _log("writing the mix")
        stems.sum_to_file(sources, 0.0, seconds, output)
        _log(f"mastered: {result.program_lufs:.1f} LUFS, "
             f"lift {result.program_boost:+.1f} dB, "
             f"limiting {result.program_limit_cost:.1f} LU → {output}")
        live.emit("mastered", lufs=result.program_lufs, lift_db=result.program_boost,
                  limiting_lu=result.program_limit_cost)
        for target in targets:
            tick(96, f"writing {os.path.basename(target)}")
            _deliver(output, target, chapters, kbps)
        tick(100, "done")
        live.emit("done", path=output)
        return result
    finally:
        live.enable(False)
        shutil.rmtree(workdir, ignore_errors=True)


def mix_folder(folder: str, output: str, **options) -> stems.StemResult:
    """Kuulaksen kansio (``tracks.json`` ja stemit) miksaukseksi levyltä.

    Sama putki kuin ``mix``: ``stem_folder.load`` korvaa vain istunnon luvun.
    """
    from . import stem_folder

    return mix(folder, output, loader=stem_folder.load, **options)
