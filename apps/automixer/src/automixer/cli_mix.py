"""
Command-line interface and core mixing logic for Automixer.

This module provides the `Mixer` class which orchestrates the loading,
processing, routing, and exporting of audio tracks. It also includes a
command-line entry point for executing mixes from the terminal.
"""

import argparse
import glob
import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor

# numpy, soundfile, psutil, yaml ja speechmix tuodaan siellä missä niitä
# käytetään. kuulas ajaa ``automixer --help`` (10 s aikaraja, myös ssh:n
# yli) ennen jokaista miksausta, ja ylätason tuonnit veivät siitä 0,87 s
# ennen kuin argparse ehti mitään (Linux, lämmin välimuisti, ``-X
# importtime``); ``tests/test_startup.py`` pitää ohjeen kevyenä.

#: Puheraitojen taso ennen masterointia. Kynnykset liukuvat sen mukana
#: kirjastossa; `session.MUSIC_LUFS` sovittaa musiikin tähän samaan.
SPEECH_REFERENCE_LUFS = -23.0


class Mixer:
    """
    Core mixing engine that processes and combines audio tracks based on a configuration.

    Attributes:
        config (dict): The configuration dictionary detailing tracks, buses, and settings.
        sr (int): The target sample rate (defaults to 48000).
    """

    def __init__(self, config):
        """
        Initializes the Mixer.

        Args:
            config (dict or str): Either a parsed dictionary or a path to a YAML configuration file.
        """
        if isinstance(config, str):
            import yaml

            with open(config, "r") as f:
                self.config = yaml.safe_load(f)
        else:
            self.config = config
        self.sr = 48000

    def log_perf(self, msg):
        """
        Logs a performance message with current memory usage and timestamp.

        Args:
            msg (str): The message to log.
        """
        import psutil

        mem = psutil.Process().memory_info().rss / (1024 * 1024)
        timestamp = time.strftime("%H:%M:%S")
        print(f"[{timestamp}] [MEM: {mem:.0f}MB] {msg}")

    def _create_processor(self, p_cfg):
        """
        Creates a processor instance based on configuration dictionary.

        Args:
            p_cfg (dict): The processor configuration dictionary.

        Returns:
            Processor: An instance of a Processor subclass, or None if unknown type.
        """
        from automixer.domain.processor import (
            CompressorProcessor,
            ExternalPluginProcessor,
            GainProcessor,
            HighPassProcessor,
        )

        p_type = p_cfg["type"]
        if p_type == "highpass":
            return HighPassProcessor(cut_freq=p_cfg.get("freq", 100))
        if p_type == "compressor":
            return CompressorProcessor(
                threshold_db=p_cfg.get("threshold", -20),
                ratio=p_cfg.get("ratio", 4.0),
                window_sec=p_cfg.get("window", 0.1),
            )
        if p_type == "gain":
            return GainProcessor(gain_db=p_cfg.get("db", 0.0))
        if p_type == "plugin":
            # `state` on liitännäisen oma läpinäkymätön tila base64:nä, sellaisena
            # kuin sen oma ikkuna sen jätti (`speechmix.editor`). Ilman sitä
            # ajetaan aina liitännäisen oletusmallia: dxRevivella mallin valinta
            # ei ole yksikään sen neljästä parametrista.
            return ExternalPluginProcessor(
                plugin_path=p_cfg["path"],
                parameters=p_cfg.get("params", {}),
                state=p_cfg.get("state"),
            )
        return None

    def run(self, progress_callback=None, preview_start=None, preview_duration=None):
        """
        Executes the mixing process.

        Can run in full mix mode (exporting a file) or preview mode (returning an array).

        Args:
            progress_callback (callable, optional): Callback for progress updates.
            preview_start (float, optional): Start time for a preview segment.
            preview_duration (float, optional): Duration for a preview segment.

        Returns:
            np.ndarray or None: Returns the final mix array in preview mode, None in full mode.
        """

        import mlx.core as mx
        import numpy as np
        import soundfile as sf

        from automixer.domain import room, shared
        from automixer.domain.bus import Bus
        from automixer.domain.processor import (
            CentredProcessor,
            DuckingProcessor,
            GainProcessor,
            MicDuckProcessor,
            SpectralCarverProcessor,
            SpeechChainProcessor,
        )
        from automixer.domain.settings import SpeechSettings
        from automixer.domain.track import Track
        from speechmix import programme

        def update_progress(val, msg):
            self.log_perf(msg)
            if progress_callback:
                progress_callback(val, msg)

        start_time = time.time()
        is_preview = preview_start is not None

        project = self.config.get("project", "My Podcast")
        mode_str = f"PREVIEW @ {preview_start}s" if is_preview else "FULL MIX"
        update_progress(5, f"🚀 STARTING {mode_str}: {project}")

        speech_bus = Bus("speech")
        music_bus = Bus("music")

        buses_cfg = self.config.get("buses", {})
        speech_cfg = buses_cfg.get("speech", {})

        # 1. Parallel Track Loading
        # If previewing, we only load the segment.
        tracks_to_load = []
        for t_cfg in self.config.get("tracks", []):
            # `start_sec` on aikajanan siirtymä, ja se on nyt luettava:
            # puheruudukko ja väylän summaus lukevat saman luvun, ja jos
            # ruudukko ei tietäisi siirtymää, vaimennus osuisi väärään
            # kohtaan juuri niillä raidoilla joilla siirtymä on.
            t = Track(
                t_cfg["name"], t_cfg["path"], t_cfg["type"],
                start_sec=float(t_cfg.get("start_sec", 0.0)),
            )
            tracks_to_load.append(t)

        update_progress(10, f"Loading and profiling {len(tracks_to_load)} tracks...")

        # We need full loudness even for preview?
        # Actually, for auto-gain to work correctly in preview,
        # we ideally need the full track's LUFS.
        # But that's slow. Let's assume the UI might provide it, or we do a quick scan.
        # For now, let's scan the segment and hope it's representative,
        # OR we could have a pre-analysis step.
        # Let's do: if full loudness not in config, do a full load once and cache?
        # For now, just load the segment and use local loudness for the preview.

        load_start = preview_start if is_preview else 0.0
        load_dur = preview_duration if is_preview else -1.0

        # Reading the files parallelises -- it is disk and a loudness
        # measurement.  Building the mlx signal does not: mlx's default
        # stream is thread-local, and an array made on a worker raises
        # `There is no Stream(gpu, 3) in current thread` the first time the
        # mix touches it.  So the pool reads, and this thread converts.
        with ThreadPoolExecutor() as executor:
            list(
                executor.map(
                    lambda t: t.read(start_time=load_start, duration=load_dur),
                    tracks_to_load,
                )
            )

        # Puheruudukko raa'asta äänestä, ennen kuin mikään on käsitellyt sitä.
        # Analyysi ajetaan aina raa'asta: kompressori nostaa pohjakohinaa
        # sanojen välissä ja tasoittaa mikkien keskinäisen eron, ja juuri
        # niihin kahteen herkkyys ja «kovin voittaa» nojaavat.
        speech_files = [t for t in tracks_to_load if t.type == "speech"]
        # Nothing here resamples, so a file at another rate would put every
        # mask at the wrong moment -- silently, because the mix still renders.
        # Same rule as autoraffkat's, which skips the programme trim when the
        # microphones disagree about the rate.
        on_rate = [
            t for t in speech_files if t.samples is not None and t.sr == self.sr
        ]
        for t in speech_files:
            if t.samples is not None and t.sr != self.sr:
                update_progress(
                    11,
                    f"  ! '{t.name}' is {t.sr} Hz, not {self.sr}: left out of "
                    f"the speech grid (no de-bleed, ducking or rider for it)",
                )
        heard = None
        if len(on_rate) > 1:
            heard = room.listen(
                [
                    room.Mic(t.name, t.samples, start_sec=t.start_sec, path=t.path)
                    for t in on_rate
                ],
                self.sr,
            )
            update_progress(
                12, f"Speech grid: {len(heard.grid.speakers)} microphones"
            )

        # Ristivuoto pois **ennen liitännäistä ja ennen mlx:ää**. Järjestys ei
        # ole makuasia: liitännäinen on generatiivinen eikä säilytä raitojen
        # välistä lineaarista suhdetta, ja sen jälkeen vuotoa ei enää voi
        # vähentää millään suotimella.
        if heard is not None and speech_cfg.get("debleed_enabled", True):
            for t in on_rate:
                others = {o.name: o.samples for o in on_rate if o is not t}
                cleaned, notes = heard.debleed(t.name, t.samples, others)
                t.replace_samples(cleaned)
                for note in notes:
                    update_progress(13, f"  ! de-bleed {t.name} <- {note}")

        # Vasta nyt mlx:ään. Muunnos ajetaan **kutsujan säikeellä**: mlx:n
        # oletusvirta on säiekohtainen, ja työntekijällä tehty taulukko
        # kaatuu ensimmäisellä käytöllä täällä.
        for t in tracks_to_load:
            t.to_mlx()

        speech_track_list = []
        for t in tracks_to_load:
            if t.type == "speech":
                speech_track_list.append(t)
                speech_bus.add_track(t)
                update_progress(
                    15,
                    f"  - SPEECH '{t.name}': {t.loudness if t.loudness else 0:.2f} LUFS",
                )
            elif t.type == "music":
                music_bus.add_track(t)
                update_progress(
                    15,
                    f"  - MUSIC '{t.name}': {t.loudness if t.loudness else 0:.2f} LUFS",
                )

        # 2. Channel Strip Config
        update_progress(20, "Auto-configuring dynamics...")
        reference_lufs = SPEECH_REFERENCE_LUFS

        # Vaimennus koko ruudukosta kerralla: se on puhujien **välinen**
        # päätös, ei yhden raidan ominaisuus, ja siksi sitä ei voi laskea
        # raita kerrallaan.
        mic_ducks = {}
        # Oletus pois: vuodonpoisto vie vuodon lineaarisesti, ja kuunneltuna
        # (autoraffkat, pp 55) portti pumppasi.
        if heard is not None and speech_cfg.get("mic_duck_enabled", True):
            # Syvyys on säädin, loput mitattuja oletuksia kirjastosta.
            duck = room.DuckSettings()
            if speech_cfg.get("mic_duck_db") is not None:
                duck.duck_db = float(speech_cfg["mic_duck_db"])
            mic_ducks = heard.duck_envelopes(duck)
            if mic_ducks:
                update_progress(
                    22, f"Microphone ducking: {len(mic_ducks)} of "
                    f"{len(speech_track_list)} microphones close under others"
                )

        # Väylällä kerran kaikille, ketjun ja panoroinnin jälkeen: ks.
        # ``stems_mix._through_bus``. Yhdellä mikillä väylä on se raita.
        on_bus = bool(speech_cfg.get("plugins_on_bus")) and len(speech_track_list) > 1
        if on_bus:
            if self.config.get("track_params") and speech_cfg.get("processors"):
                update_progress(
                    22, "  ! one run for all voices: per-track parameters are not used")
            for p_cfg in speech_cfg.get("processors", []):
                if p_cfg["type"] == "plugin":
                    speech_bus.add_processor(CentredProcessor(self._create_processor(p_cfg)))

        for t in speech_track_list:
            # External plugins first: clean up before you amplify. Same order
            # as the shared chain's own, which runs its plug-in slot ahead of
            # everything else for the same reason.
            for p_cfg in [] if on_bus else speech_cfg.get("processors", []):
                if p_cfg["type"] == "plugin":
                    own = dict(p_cfg, params=track_plugin_params(
                        p_cfg, t.name, self.config.get("track_params", {})))
                    t.add_processor(self._create_processor(own))

            # Then the whole speech chain, from the shared library.
            #
            # This replaced six hand-rolled stages: the de-smacker, the
            # high-pass, the normalising gain and two uncapped compressors --
            # or, in multiband mode, a per-band auto-gain measured to move the
            # tone by 10.72 dB with the programme.  What comes back is the
            # chain autoraffkat and podcast-magic run: a de-clicker that
            # actually fires, a de-esser, three capped stages with a parallel
            # dry/wet mix, a settle loop onto the target, and a true-peak
            # limiter.  See `SPEECHMIX-INVENTORY.md` for what each one
            # measured before and after.
            #
            # Thresholds are not written here.  The library slides them with
            # the target (`offset = target - THRESHOLD_REFERENCE_LUFS`), so
            # this -23 reference gives -15 / -21 / -25 -- and -15 is exactly
            # where automixer's fast stage already sat.
            #
            # Tasonkuljettajan maski tulee **ruudukosta**, ei signaalista.
            # Kahden mikin nauhoituksessa puolet siitä mikä on kovaa raidalla
            # on toinen ihminen: mitattuna heuristiikka kutsui 74 % lohkoista
            # puheeksi kun 53 % oli omaa, ja kuljettaja nosti vuotoa niin että
            # tasonvaihtelu huononi. Ilman ruudukkoa maski on `None` ja
            # kirjasto ohittaa vaiheen sen sijaan että arvaisi.
            speaking = None
            if heard is not None and t.name in heard.tracks:
                speaking = heard.rider_blocks(t.name, len(t.samples))
            t.add_processor(
                SpeechChainProcessor(
                    target_lufs=reference_lufs,
                    settings=SpeechSettings(
                        high_pass_hz=(
                            shared.HIGH_PASS_HZ
                            if speech_cfg.get("hp_enabled", True)
                            else 0.0
                        ),
                        declick=speech_cfg.get("desmack_enabled", True),
                        declick_sensitivity=float(
                            speech_cfg.get("desmack_sensitivity", 0.5)
                        ),
                        rider=speech_cfg.get("rider_enabled", True),
                    ),
                    speaking=speaking,
                )
            )

            # Vaimennus ketjun **jälkeen**: tasopäätökset jotka tulevat ketjun
            # jälkeen voivat olla automaatiota, sitä ennen tulevat on
            # poltettava sisään. autoraffkat kirjoittaa tämän saman käyrän
            # Final Cutin keyframeiksi; automixerilla ei ole mitään mihin
            # automaatio kirjoitettaisiin, joten se menee näytteisiin.
            if mic_ducks and t.name in mic_ducks:
                t.add_processor(
                    MicDuckProcessor(
                        heard.duck_gain(t.name, mic_ducks[t.name], len(t.samples))
                    )
                )

        for t in music_bus.tracks:
            music_cfg = buses_cfg.get("music", {})
            # `None`: taso on jo sovitettu (Hindenburgin istunto, ks.
            # `session.MUSIC_LUFS`), eikä raitaa normalisoida uudestaan.
            level = music_cfg.get("level_lufs", -30.0)
            if level is not None:
                l_val = t.loudness if t.loudness is not None else level
                t.add_processor(GainProcessor(gain_db=level - l_val))
            for p_cfg in music_cfg.get("processors", []):
                if p_cfg["type"] == "plugin":
                    t.add_processor(self._create_processor(p_cfg))

        # 3. Spatial
        update_progress(30, "Applying spatial separation...")
        for t, pan in zip(speech_track_list, speaker_pans(len(speech_track_list)),
                          strict=True):
            t.pan = 0.0 if on_bus else pan

        # 4. Bus Processing
        # Ad spot logic needs to be aware of the preview window
        ad_spot = self.config.get("ad_spot", 0.0)
        ad_duration = self.config.get("ad_duration", 30.0)

        # Adjust ad_spot for preview
        # If we are previewing at 40m, and the ad is at 41m, it's not in the window.
        # If the ad is at 39m, and we preview at 40m, the audio we loaded is ALREADY the post-ad part.
        # This is complex. For preview simplicity, let's disable ad shifting logic
        # unless the ad spot falls INSIDE the preview window.

        effective_ad_spot = 0.0
        if is_preview:
            if ad_spot >= load_start and ad_spot < (load_start + load_dur):
                effective_ad_spot = ad_spot - load_start
        else:
            effective_ad_spot = ad_spot

        def process_bus_parallel(bus, a_spot, a_dur, msg_prefix):
            def p_cb(val, msg):
                # Map 0-1 to a segment of the overall progress
                # Speech bus is 40-55, Music bus is 55-65
                start_p = 40 if msg_prefix == "Speech" else 55
                end_p = 55 if msg_prefix == "Speech" else 65
                overall_p = start_p + val * (end_p - start_p)
                update_progress(overall_p, f"{msg_prefix}: {msg}")

            return bus.process(
                self.sr, ad_spot=a_spot, ad_duration=a_dur, progress_callback=p_cb
            )

        update_progress(40, "Engine: Running Speech Bus...")
        speech_sig = process_bus_parallel(
            speech_bus, effective_ad_spot, ad_duration, "Speech"
        )

        update_progress(55, "Engine: Running Music Bus...")
        music_sig = process_bus_parallel(music_bus, 0, 0, "Music")

        # 5. Dynamic sidechain
        update_progress(65, "Engine: Dynamic sidechaining...")
        speech_mono_trigger = mx.mean(speech_sig, axis=-1)

        if buses_cfg.get("music", {}).get("carve_enabled", True):
            strength = buses_cfg.get("music", {}).get("carve_strength", 0.5)
            carver = SpectralCarverProcessor(
                trigger_signal=speech_mono_trigger, strength=strength
            )
            music_sig = carver.process(music_sig, self.sr)

        duck_cfg = buses_cfg.get("music", {})
        if duck_cfg.get("duck_enabled", True):
            thresh = duck_cfg.get("duck_threshold", -30)
            ducker = DuckingProcessor(
                trigger_signal=speech_mono_trigger, threshold_db=thresh, ratio=8.0
            )
            music_sig = ducker.process(music_sig, self.sr)

        # 6. Master Sum & Normalize
        update_progress(80, "Summing master...")
        max_len = max(speech_sig.shape[0], music_sig.shape[0])
        speech_sig = mx.pad(speech_sig, [(0, max_len - speech_sig.shape[0]), (0, 0)])
        music_sig = mx.pad(music_sig, [(0, max_len - music_sig.shape[0]), (0, 0)])

        final_mix_mx = speech_sig + music_sig

        # Masterointi samasta kirjastosta kuin autoraffkatissa: nosto
        # tavoitteeseen, huippuvaihe ja rajoitin summasta, ja budjetin yli
        # menevä osa otetaan nostosta. Tässä oli staattinen nosto ja pelkkä
        # rajoitin — sama yhdistelmä joka kuulosti säröiseltä tasolla -14,
        # kun huippuvaihe samalla tasolla kuulosti puhtaalta.
        update_progress(85, "Mastering to target LUFS...")
        target_lufs = self.config.get("target_lufs", -16.0)
        mastered, info = programme.master(
            shared.as_channels(final_mix_mx), self.sr, target_lufs
        )
        update_progress(
            90,
            f"Mastered: {info.lufs if info.lufs is not None else 0:.1f} LUFS, "
            f"lift {info.boost_db:+.1f} dB, limiting {info.cost_lu:.1f} LU"
            + ("" if info.reached else f" (short of {target_lufs:.1f})"),
        )
        guarded, _ = shared.peak_guard(mastered, ceiling_db=programme.PROGRAM_PEAK_DB)
        master_np = np.asarray(guarded, dtype=np.float32).T

        if not is_preview:
            update_progress(95, "Exporting 24-bit WAV...")
            output_path = self.config.get("output_path", "final_mix.wav")
            sf.write(output_path, master_np, self.sr, subtype="PCM_24")
            elapsed = time.time() - start_time
            update_progress(100, f"✅ FINISHED in {elapsed / 60:.1f}m: {output_path}")
            return None
        update_progress(100, "✅ Preview Render Ready")
        return master_np


def _values(text: str) -> dict:
    """``k=v,k=v`` sanakirjaksi; luku jos se on luku."""
    out = {}
    for kv in text.split(","):
        if "=" in kv:
            key, value = kv.split("=", 1)
            try:
                out[key.strip()] = float(value.strip())
            except ValueError:
                out[key.strip()] = value.strip()
    return out


def parse_plugin_params(text: str) -> dict:
    """``liitännäinen:k=v,k=v; toinen:k=v`` -> ``{liitännäinen: {k: v}}``.

    Liitännäinen tunnistetaan nimen osasta, pienin kirjaimin: ``dxrevive``
    osuu tiedostoon ``Accentize-dxRevive.vst3``.
    """
    out = {}
    for part in (text or "").split(";"):
        if ":" in part:
            name, values = part.split(":", 1)
            out[name.strip().lower()] = _values(values)
    return out


def parse_track_params(text: str) -> dict:
    """``raita/liitännäinen:k=v; …`` -> ``{raita: {liitännäinen: {k: v}}}``.

    Raidan oma asetus voittaa väylän: yhden puhujan huone voi tarvita
    enemmän siivousta kuin muiden (pikis 2026-09-11, Panu).
    """
    out: dict = {}
    for part in (text or "").split(";"):
        if "/" in part and ":" in part:
            track, rest = part.split("/", 1)
            out.setdefault(track.strip().lower(), {}).update(parse_plugin_params(rest))
    return out


def track_plugin_params(p_cfg: dict, track_name: str, overrides: dict) -> dict:
    """Väylän parametrit, joiden päälle raidan omat.

    Raita tunnistetaan nimen osasta, joten ``panu`` osuu myös tiedostoon
    ``2026-09-11--guest232006--panu.wav``.
    """
    params = dict(p_cfg.get("params") or {})
    plugin = os.path.basename(p_cfg.get("path", "")).lower()
    name = track_name.lower()
    for track, per_plugin in overrides.items():
        if track and track in name:
            for key, values in per_plugin.items():
                if key in plugin:
                    params.update(values)
    return params


def load_plugin_state(path) -> str:
    """Liitännäisen oma tila base64:nä tiedostosta.

    Kelpaa kolme muotoa: TUI:n tallentama ``{"state": …}``, autoraffkatin
    jakson asetukset (``audio.plugin_state``) ja pelkkä base64-teksti.
    dxRevivella mallin valinta on tilassa eikä yksikään sen parametreista.
    """
    with open(path, encoding="utf-8") as handle:
        text = handle.read().strip()
    try:
        data = json.loads(text)
    except ValueError:
        return text
    if isinstance(data, dict):
        audio = data.get("audio") if isinstance(data.get("audio"), dict) else {}
        return str(data.get("state") or audio.get("plugin_state") or "")
    return ""


def speaker_pans(count: int) -> list[float]:
    """Puhujien paikat raitojen järjestyksessä, -1…+1.

    Sama leveys kuin autoraffkatissa (`speechmix.panning`). Täällä ei ole
    kuvaa josta istumajärjestyksen voisi mitata, joten järjestys on
    raitojen oma.
    """
    from speechmix import panning

    return [round(p / 100.0, 4) for p in panning.spread(count)]


def detect_tracks(paths):
    """
    Attempts to guess track types based on filenames.

    Args:
        paths (list[str]): List of file paths.

    Returns:
        list[dict]: List of configuration dictionaries for each track.
    """
    music_keywords = [
        "MUSIC",
        "THEME",
        "TUNNARI",
        "MUSA",
        "MUSIIKKI",
        "TUNNUS",
        "JINGLE",
    ]
    tracks = []
    for path in paths:
        name = os.path.basename(path).upper()
        is_music = any(kw in name for kw in music_keywords)
        track_type = "music" if is_music else "speech"
        # Sama sana kuin ``session.MASTERED_WORDS`` (ei tuoda: käynnistys pidetään kevyenä).
        if "MASTERED" in name:
            track_type = "mastered"
        tracks.append(
            {"name": os.path.basename(path), "path": path, "type": track_type}
        )
    return tracks


def _choose_plugin(spec: str, found: list[dict], installed: list[dict]) -> dict | None:
    """Yksi liitännäinen kun nimi ei yksin riitä: kysy terminaalissa.

    ``found`` on ehdokkaat (tyhjä = ei löytynyt), ``installed`` kaikki
    asennetut. Ilman terminaalia ei arvata: palauttaa ``None``.
    """
    options = found or installed
    if not sys.stdin.isatty() or not options:
        return None
    why = f"'{spec}' matches several" if found else (
        f"No plug-in called '{spec}'" if spec else "Installed plug-ins"
    )
    print(f"{why}:")
    for number, plug in enumerate(options, 1):
        print(f"  {number}. {plug['name']}")
    answer = input("Number (Enter = cancel): ").strip()
    if answer.isdigit() and 1 <= int(answer) <= len(options):
        return options[int(answer) - 1]
    return None


def _resolve_plugin_args(args, parser) -> None:
    """Nimet poluiksi heti alussa, ennen analyysia.

    ``--speech-plugins dxRevive`` kaatui vasta lohkolaskennan jälkeen
    (``Plug-in not found: dxRevive``), minuutteja ajon alusta. Nyt jokainen
    nimi etsitään asennetuista heti: täsmä tai osuma käytetään (ja sanotaan
    mikä), epäselvä kysytään terminaalissa, ja ilman terminaalia ajo
    pysähtyy listaan. Tyhjä valitsin listaa asennetut.
    """
    from speechmix import chain, earshot

    for dest, flag in (("speech_plugins", "--speech-plugins"),
                       ("music_plugins", "--music-plugins")):
        specs = getattr(args, dest)
        if specs is None:
            continue
        installed = chain.plugins()
        if dest == "music_plugins":
            # Earshot pitää kaikkea muuta kuin ääntä vikana, ja veisi musiikin.
            installed = [p for p in installed if p["path"] != earshot.SPEC]
            if any(spec.lower() in ("earshot", earshot.SPEC) for spec in specs):
                parser.error("Earshot restores speech only: use it with --speech-plugins")
        listing = "\n".join(f"  {p['name']}  ({p['path']})" for p in installed) \
            or "  (none found in the standard folders)"
        resolved = []
        for spec in specs or [""]:
            found = chain.find_plugin(spec, installed) if spec else []
            pick = found[0] if len(found) == 1 else _choose_plugin(spec, found, installed)
            if pick is None:
                if not spec:
                    print(f"Installed plug-ins ({flag} NAME):\n{listing}")
                    raise SystemExit(0)
                parser.error(
                    f"{flag}: '{spec}' "
                    + ("matches several plug-ins" if found else "is not an installed plug-in")
                    + f". Installed:\n{listing}"
                )
            if pick["path"] != spec:
                print(f"  {flag}: {pick['name']}  ({pick['path']})")
            resolved.append(pick["path"])
        setattr(args, dest, resolved)
    if getattr(args, "track_plugin", None):
        args.track_plugin = _resolve_track_plugins(args, parser)


def _resolve_track_plugins(args, parser) -> list[dict]:
    """``RAITA=LIITÄNNÄINEN[#AJO]`` -> ``stems_mix.mix``in ``track_plugins``.

    Yksi raita lippua kohti ja jako viimeisestä ``=``:stä, koska raidan nimessä voi
    olla mitä tahansa, myös pilkku tai yhtäsuuruusmerkki.
    """
    from speechmix import chain, earshot

    if args.speech_plugins_on_bus:
        parser.error("--track-plugin and --speech-plugins-on-bus exclude each other")
    installed, paths = chain.plugins(), {}
    asked = parse_plugin_params(args.plugin_params)
    tags = []
    for text in args.track_plugin:
        track, _, wanted = text.rpartition("=")
        name, _, run = wanted.partition("#")
        track, name = track.strip(), name.strip()
        if not track or not name:
            parser.error(f"--track-plugin: '{text}' is not TRACK=PLUGIN or TRACK=PLUGIN#RUN")
        if name not in paths:
            found = chain.find_plugin(name, installed)
            if len(found) != 1:
                parser.error(
                    f"--track-plugin: '{name}' "
                    + ("matches several plug-ins" if found else "is not an installed plug-in"))
            paths[name] = found[0]["path"]
            print(f"  --track-plugin: {found[0]['name']}  ({found[0]['path']})")
        path = paths[name]
        params = next((values for key, values in asked.items()
                       if key in os.path.basename(path).lower()), {})
        tags.append({"track": track, "plugin": path, "run": run.strip(), "params": params})
    used = {tag["plugin"] for tag in tags} | set(args.speech_plugins or [])
    if args.plugin_state and len(used - {earshot.SPEC}) > 1:
        parser.error("--track-plugin: --plugin-state is for one plug-in, and there are several")
    return tags


def main():
    """
    Main entry point for the Automixer CLI.

    Parses arguments, configures the Mixer instance, and runs the mix process.
    """
    parser = argparse.ArgumentParser(description="Automixer CLI")
    parser.add_argument(
        "tracks",
        nargs="*",
        help="Audio files to mix (will be auto-detected if --speech/--music not used)",
    )
    parser.add_argument("--speech", nargs="+", help="Explicitly specify speech tracks")
    parser.add_argument("--music", nargs="+", help="Explicitly specify music tracks")
    parser.add_argument(
        "--output", "-o", default=None,
        help="Output filename (default: final_mix.wav, or '<session> automixer.wav' "
        "beside a Hindenburg session)",
    )
    parser.add_argument(
        "--target-lufs", type=float, default=-16.0, help="Target loudness (LUFS)"
    )
    parser.add_argument(
        "--ad-spot", type=float, default=0.0, help="Ad spot time (seconds)"
    )
    parser.add_argument(
        "--ad-duration", type=float, default=30.0, help="Ad duration (seconds)"
    )

    # New options: Speech Bus
    parser.add_argument(
        "--no-speech-hp",
        action="store_false",
        dest="speech_hp",
        help="Disable High-Pass (80Hz) on speech",
    )
    parser.add_argument(
        "--no-speech-peak",
        action="store_false",
        dest="speech_peak",
        help="Disable Peak Tamer on speech",
    )
    parser.add_argument(
        "--no-speech-lev",
        action="store_false",
        dest="speech_lev",
        help="Disable Leveler on speech",
    )
    parser.add_argument(
        "--speech-multiband",
        action="store_true",
        help="Enable Multiband Mode on speech",
    )
    parser.add_argument(
        "--no-speech-desmack",
        action="store_false",
        dest="speech_desmack",
        help="Disable De-Smacker on speech",
    )
    parser.add_argument(
        "--speech-desmack-sensitivity",
        type=float,
        default=0.5,
        help="De-Smacker sensitivity (0.0-1.0)",
    )
    # Three stages that need the speech grid, and could not exist before it.
    parser.add_argument(
        "--no-cache",
        action="store_const",
        const=False,
        default=None,
        dest="cache",
        help="Process every speech track again instead of taking unchanged ones from "
        "the cache (AUTOMIXER_CACHE=0 does the same; AUTOMIXER_CACHE_DIR moves it)",
    )
    parser.add_argument(
        "--no-debleed",
        action="store_false",
        dest="speech_debleed",
        help="Disable cross-bleed removal between microphones",
    )
    parser.add_argument(
        "--no-rider",
        action="store_false",
        dest="speech_rider",
        help="Disable the slow level rider ahead of the compressors",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="Print each processing step and how long it took",
    )
    parser.add_argument(
        "--flags-only",
        action="store_true",
        help="Hindenburg sessions: write only the listening list (blocks that "
        "would be levelled, loud stretches inside blocks), no mix",
    )
    parser.add_argument(
        "--no-block-level",
        action="store_false",
        dest="block_level",
        help="Hindenburg sessions: do not level a speaker's blocks (a hot take, "
        "another day) to their own level before the chain",
    )
    parser.add_argument(
        "--mic-duck",
        action="store_true",
        dest="speech_mic_duck",
        help=argparse.SUPPRESS,   # oletus on päällä; lippu kelpaa vanhoille ajoille
    )
    parser.add_argument(
        "--no-mic-duck",
        action="store_false",
        dest="speech_mic_duck",
        help="Do not close a microphone while its owner is silent (on by "
        "default: -9 dB sounded best against -6 and -15)",
    )
    parser.add_argument(
        "--mic-duck-db",
        type=float,
        default=None,
        help="How far a closed microphone drops, dB (default: the measured -9)",
    )
    parser.add_argument(
        "--bed-under-speech-db",
        type=_bed_db,
        default=None,
        metavar="FLOAT",
        help="Where the loudest 3 s of the music beds sits against the processed "
        "speech, dB, -30..+6; negative is quieter than the speech (default: +1, "
        "just above it)",
    )
    parser.add_argument(
        "--balance-speakers-max-db",
        type=_balance_max_db,
        default=None,
        metavar="FLOAT",
        help="Most the automixer may move a speaker's overall level towards the "
        "group's median, dB, 0..60: 0 leaves your levels, a large value levels "
        "the speakers fully (default: fully)",
    )
    parser.add_argument(
        "--balance-speakers-tolerance-db",
        type=_balance_tolerance_db,
        default=0.0,
        metavar="FLOAT",
        help="Speakers already within this many dB of each other are left as "
        "they are, 0..30 (default: 0)",
    )
    parser.set_defaults(
        speech_hp=True, speech_peak=True, speech_lev=True, speech_desmack=True,
        speech_debleed=True, speech_rider=True, speech_mic_duck=True,
    )

    # New options: Music Bus
    parser.add_argument(
        "--no-music-carve",
        action="store_false",
        dest="music_carve",
        help="Disable Spectral Carve on music",
    )
    parser.add_argument(
        "--music-carve-strength",
        type=float,
        default=0.5,
        help="Spectral Carve strength (0.0-1.0)",
    )
    parser.add_argument(
        "--no-music-duck",
        action="store_false",
        dest="music_duck",
        help="Disable Auto-Ducking on music",
    )
    parser.add_argument(
        "--music-duck-threshold",
        type=float,
        default=-30.0,
        help="Auto-Ducking threshold (dB)",
    )
    parser.set_defaults(music_carve=True, music_duck=True)

    # New options: Plugins
    parser.add_argument(
        "--speech-plugins", nargs="*",
        help="Speech plug-ins: a path, or just a name or part of one "
        "(dxRevive). Without a value, lists the installed plug-ins",
    )
    parser.add_argument(
        "--speech-plugins-on-bus", action="store_true",
        help="Run the speech plug-ins once on all voices together, before the music, "
        "instead of on every track. Faster with several microphones; the voices then "
        "sit in the middle and get one treatment",
    )
    parser.add_argument(
        "--track-plugin", action="append", metavar="TRACK=PLUGIN[#RUN]",
        help="Tag one speech track with a plug-in; repeat for more. Tracks with the same "
        "plug-in are summed and it runs once on them, before the levelling; from there on "
        "they are one voice. Add #2 to give a track a run of its own. For a session or a "
        "kuulas folder. Other tracks get --speech-plugins, if any",
    )
    parser.add_argument(
        "--music-plugins", nargs="*",
        help="Music bus plug-ins, same forms as --speech-plugins",
    )
    parser.add_argument(
        "--plugin-params", help="Plugin parameters (e.g. WavesNS1: threshold=0.5)"
    )
    parser.add_argument(
        "--plugin-state", default="",
        help="The speech plug-in's own state (e.g. dxRevive's model): a file "
        "saved by the TUI, an autoraffkat episode's settings, or base64 text",
    )
    parser.add_argument(
        "--progress", action="store_true",
        help="Print one 'PROGRESS <0-100> <message>' line per step, for a host "
        "that shows a bar",
    )
    parser.add_argument(
        "--keep-music-level", action="store_true",
        help="Do not fit the music beds to the speech: give them the same gain "
        "change the speech got (processed minus raw level), so the balance you "
        "made by ear survives. The track fader (gain_db) is not read: bake it "
        "into the stems if it should count. Not with --bed-under-speech-db",
    )
    parser.add_argument(
        "--events", action="store_true",
        help="Also print live events, one per line: '@@kuulas ' and a JSON object "
        "(progress, track, stage, bed, balance, mastered, delivered, warning, "
        "done). The text lines stay as they are. For a host (kuulas); not for people",
    )
    parser.add_argument(
        "--deliver", action="append", default=[], choices=["mp3", "m4a", "flac"],
        help="Also write the finished file in this format beside the WAV, reopen "
        "it and check it (repeatable). For a kuulas folder or a Hindenburg "
        "session. A file that fails is not left behind; the WAV always is",
    )
    parser.add_argument(
        "--deliver-kbps", type=int, default=None,
        help="Bit rate of the MP3 or M4A, 32-320 kbit/s (default 256)",
    )
    parser.add_argument(
        "--chapters", default=None, metavar="FILE",
        help="Chapters for the delivered files: Podcasting 2.0 JSON, times from "
        "the first sample of the mix. Needs --deliver",
    )
    parser.add_argument(
        "--track-params", default="",
        help="Per-track plugin parameters, winning over --plugin-params "
        "(e.g. 'panu/dxrevive:mix=50; kari/dxrevive:mix=25')",
    )

    parser.add_argument(
        "--minimal",
        action="store_true",
        help="Disable all optional processors (HP, Peak, Leveler, De-Smack, Carve, Duck)",
    )

    args = parser.parse_args()
    if args.keep_music_level and args.bed_under_speech_db is not None:
        parser.error("--keep-music-level and --bed-under-speech-db exclude each other")
    if args.deliver or args.chapters or args.deliver_kbps is not None:
        _check_delivery(args, parser)
    _resolve_plugin_args(args, parser)
    if args.verbose:
        from speechmix import log

        log.enable()

    if args.minimal:
        args.speech_hp = False
        args.speech_peak = False
        args.speech_lev = False
        args.speech_desmack = False
        args.speech_debleed = False
        args.speech_rider = False
        args.block_level = False
        args.speech_mic_duck = False
        args.music_carve = False
        args.music_duck = False

    config_tracks = []
    sessions = [p for p in args.tracks if p.lower().endswith(".nhsx")]
    workdir = None
    from . import stem_folder

    # Kansio ilman luetteloa on virhe, ei raita: muuten sen avaus kaatuu
    # äänitiedoston lukuun ("Format not recognised") kaukana syystä.
    for p in args.tracks:
        if os.path.isdir(p) and stem_folder.manifest_path(p) is None:
            print(f"{p} is a folder without {stem_folder.MANIFEST}: give audio files, "
                  "a .nhsx session, or a kuulas export folder.")
            sys.exit(1)
    folders = [p for p in args.tracks if stem_folder.manifest_path(p) is not None]
    if folders:
        # kuulaksen vienti: stemit levyltä saman putken kautta kuin istunto.
        if len(args.tracks) > 1 or args.speech or args.music or sessions:
            print("A kuulas export is mixed on its own: give one folder "
                  f"(or its {stem_folder.MANIFEST}).")
            sys.exit(1)
        from speechmix.stems import StemError

        try:
            _mix_session(args, folders[0], loader=stem_folder.load)
        except StemError as exc:
            print(exc)
            sys.exit(1)
        return
    if sessions:
        # Hindenburgin istunto: editointi sieltä, miksaus täältä — stemeinä
        # levyllä kuten autoraffkatissa (``stems_mix``), koska muistissa
        # koottu 47 minuutin jakso ei mahtunut 32 GB:n koneeseen.
        if len(args.tracks) > 1 or args.speech or args.music:
            print("A Hindenburg session is mixed on its own: give one .nhsx.")
            return
        _mix_session(args, sessions[0])
        return
    if args.track_plugin:
        parser.error("--track-plugin works with a kuulas folder or a Hindenburg session")
    if args.output is None:
        args.output = "final_mix.wav"

    if args.speech:
        for p in args.speech:
            config_tracks.append(
                {"name": os.path.basename(p), "path": p, "type": "speech"}
            )

    if args.music:
        for p in args.music:
            config_tracks.append(
                {"name": os.path.basename(p), "path": p, "type": "music"}
            )

    if not sessions and not args.speech and not args.music:
        # If no explicit tracks, use positional tracks or all wav files in current dir
        paths = args.tracks
        if not paths:
            paths = glob.glob("*.wav") + glob.glob("*.mp3")

        config_tracks = detect_tracks(paths)

    if not config_tracks:
        print("No tracks found or specified.")
        sys.exit(1)

    mastered = [t["name"] for t in config_tracks if t["type"] == "mastered"]
    if mastered:
        # Muistissa kootulla reitillä ei ole valmiin äänen roolia: ilman tätä
        # raita putoaisi hiljaa pois molemmista väylistä.
        print(
            "A MASTERED track is mixed only from a kuulas folder or a Hindenburg "
            f"session, not from a file list: {', '.join(mastered)}"
        )
        sys.exit(1)

    # Log detected roles
    print("Detected Track Roles:")
    for t in config_tracks:
        icon = "🎤" if t["type"] == "speech" else "🎵"
        print(f"  {icon} {t['type'].upper()}: {t['name']}")

    parsed_params = parse_plugin_params(args.plugin_params)

    def build_proc_list(paths):
        if not paths:
            return []
        procs = []
        for p in paths:
            p_n = os.path.basename(p).lower()
            params = {}
            for key, val in parsed_params.items():
                if key in p_n:
                    params = val
                    break
            procs.append({"type": "plugin", "path": p, "params": params})
        return procs

    state = load_plugin_state(args.plugin_state) if args.plugin_state else ""
    speech_processors = build_proc_list(args.speech_plugins)
    for p_cfg in speech_processors:
        if state:
            p_cfg["state"] = state

    config = {
        "project": "CLI Mix",
        "target_lufs": args.target_lufs,
        "output_path": args.output,
        "ad_spot": args.ad_spot,
        "ad_duration": args.ad_duration,
        "tracks": config_tracks,
        "track_params": parse_track_params(args.track_params),
        "buses": {
            "speech": {
                "hp_enabled": args.speech_hp,
                "peak_enabled": args.speech_peak,
                "lev_enabled": args.speech_lev,
                "multiband_enabled": args.speech_multiband,
                "desmack_enabled": args.speech_desmack,
                "desmack_sensitivity": args.speech_desmack_sensitivity,
                "debleed_enabled": args.speech_debleed,
                "rider_enabled": args.speech_rider,
                "mic_duck_enabled": args.speech_mic_duck,
                "mic_duck_db": args.mic_duck_db,
                "processors": speech_processors,
                "plugins_on_bus": args.speech_plugins_on_bus,
            },
            "music": {
                "level_lufs": None if sessions else -30.0,
                "carve_enabled": args.music_carve,
                "carve_strength": args.music_carve_strength,
                "duck_enabled": args.music_duck,
                "duck_threshold": args.music_duck_threshold,
                "processors": build_proc_list(args.music_plugins),
            },
        },
    }

    try:
        if args.progress:
            Mixer(config).run(progress_callback=_print_progress)
        else:
            Mixer(config).run()
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)


def _exit_on_sigterm() -> None:
    """``SIGTERM`` lopettaa ajon poistumalla, jolloin ``finally`` siivoaa.

    Ilman tätä käyttöjärjestelmä tappaa prosessin heti, ja istunnon tai
    kansion työhakemisto (``automixer-*`` tulostiedoston vieressä, käsitellyt
    stemit, jakson kokoiset) jää levylle. kuulas peruuttaa näin.
    """
    import signal

    def stop(signum, _frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)


def _print_progress(percent, message) -> None:
    """``PROGRESS <0-100> <viesti>``: yksi rivi, jonka isäntä voi jäsentää."""
    text = " ".join(str(message).split()) or "-"
    print(f"PROGRESS {int(percent)} {text}", flush=True)


def _check_delivery(args, parser) -> None:
    """Valmiin tiedoston liput ennen työtä: virhe nyt, ei puolen tunnin päästä."""
    from speechmix import delivery

    from . import stem_folder

    if not args.deliver:
        parser.error("--chapters and --deliver-kbps need --deliver")
    if not any(p.lower().endswith(".nhsx") or stem_folder.manifest_path(p) for p in args.tracks):
        parser.error("--deliver works with a kuulas folder or a Hindenburg session")
    try:
        if args.deliver_kbps is not None:
            delivery.check_kbps(args.deliver_kbps)
        if args.output:
            for kind in args.deliver:
                delivery.check_target(args.output, f"{os.path.splitext(args.output)[0]}.{kind}")
        args.chapter_list = delivery.read_chapters(args.chapters) if args.chapters else ()
    except ValueError as exc:
        parser.error(str(exc))


def _mix_session(args, path: str, loader=None) -> None:
    """Istunto tai kuulaksen kansio ``stems_mix``in kautta, CLI:n asetuksilla."""
    from . import stem_folder, stems_mix

    _exit_on_sigterm()
    if loader is None:
        output = args.output or os.path.splitext(path)[0] + " automixer.wav"
    else:
        output = args.output or stem_folder.default_output(path)
    if args.flags_only:
        stems_mix.flags(path, os.path.splitext(output)[0] + " flags.txt", loader=loader)
        return
    plugins = list(args.speech_plugins or [])
    if len(plugins) > 1:
        print(f"  ! one speech plug-in per session: using {os.path.basename(plugins[0])}")
    if args.ad_spot:
        print("  ! --ad-spot is not used for a Hindenburg session: edit the gap there")
    params: dict = {}
    if plugins:
        name = os.path.basename(plugins[0]).lower()
        for key, val in parse_plugin_params(args.plugin_params).items():
            if key in name:
                params = val
                break
    stems_mix.mix(
        path,
        output,
        target_lufs=args.target_lufs,
        plugin_path=plugins[0] if plugins else "",
        plugin_params=params,
        plugin_state=load_plugin_state(args.plugin_state) if args.plugin_state else "",
        track_params=parse_track_params(args.track_params),
        speech_plugins_on_bus=args.speech_plugins_on_bus,
        track_plugins=args.track_plugin or (),
        high_pass=args.speech_hp,
        declick=args.speech_desmack,
        declick_sensitivity=args.speech_desmack_sensitivity,
        rider=args.speech_rider,
        debleed=args.speech_debleed,
        mic_duck=args.speech_mic_duck,
        mic_duck_db=args.mic_duck_db,
        block_level=args.block_level,
        bed_under_speech_db=args.bed_under_speech_db,
        balance_speakers_max_db=args.balance_speakers_max_db,
        balance_speakers_tolerance_db=args.balance_speakers_tolerance_db,
        loader=loader,
        progress=_print_progress if args.progress else None,
        events=args.events,
        keep_music_level=args.keep_music_level,
        cache=args.cache,
        formats=args.deliver,
        kbps=args.deliver_kbps,
        chapters=getattr(args, "chapter_list", ()),
    )


def _balance_max_db(text: str) -> float:
    """argparse-tyyppi lipulle ``--balance-speakers-max-db``: luku väliltä 0..60."""
    from . import flag_ranges

    try:
        return flag_ranges.check_balance_max(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _balance_tolerance_db(text: str) -> float:
    """argparse-tyyppi lipulle ``--balance-speakers-tolerance-db``: luku väliltä 0..30."""
    from . import flag_ranges

    try:
        return flag_ranges.check_balance_tolerance(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _bed_db(text: str) -> float:
    """argparse-tyyppi lipulle ``--bed-under-speech-db``: luku väliltä -30..+6."""
    from . import flag_ranges

    try:
        return flag_ranges.check_bed_offset(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


if __name__ == "__main__":
    main()
