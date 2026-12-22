"""Renderöinti AVFoundationilla: kuva näytönohjaimella, kuten Final Cutissa.

ffmpeg-renderöinti (``render.py``) purkaa ja skaalaa suorittimella ja ajaa
jokaisen kuvan omana prosessinaan, joka hakee tiedostosta lähimmästä
avainruudusta. Final Cut ei tee mitään niistä: kehys puretaan laitteistolla
suoraan näytönohjaimen muistiin, skaala, sijainti ja rajaus ovat yksi
geometrinen muunnos jonka näytönohjain tekee piirtäessään, ja laitteisto-
koodain lukee valmiin ruudun samasta muistista. Tämä moduuli tekee saman
AVFoundationilla, jonka päällä Final Cut on:

* kuvat liitetään yhdelle aikajanalle (``AVMutableComposition``) suoraan
  kameratiedostoista, ilman välitiedostoja;
* jokaisella kuvalla on muunnos, mikroliikkeellä alusta loppuun liukuva
  (``setTransformRamp…``) — lineaarinen matriisien välillä on lineaarinen
  skaalassa, sama kuin ffmpeg-polussa;
* ``AVAssetExportSession`` purkaa, muuntaa ja koodaa yhdessä putkessa.

Sama ``Shot``-lista ja sama geometria kuin ``render.py``ssä: vain piirtäjä
vaihtuu. Ääni ja yhdistäminen ovat yhteiset.
"""

from __future__ import annotations

import threading
import time
from fractions import Fraction

from .render import Shot, Stopped, _source_window, base_factor, flatten

# Montako vientiä rinnakkain. Mitattuna M1 Maxilla 60 s:n zoomikuvalla:
# yksi 5,3 s (11× reaaliaika), kaksi 7,6 s (16×), neljä 16,3 s (15×) —
# koneessa on kaksi laitteistokoodainta, eikä kolmas vienti saa omaansa.
HALVES = 2

# Tiedostoaikojen aikaskaala. 90 kHz on videon oma yleinen aikapohja, ja se
# jakautuu tasan kaikille tavallisille kuvanopeuksille.
TIMESCALE = 90000

# Jokainen kehysten nimi, jota tämä moduuli käyttää. pyobjc hakee nimet
# laiskasti ensimmäisellä käytöllä, eikä haku kestä kahta säiettä yhtä
# aikaa: puolikkaat tuoreessa prosessissa kaatuivat ``'CMTimeMake'``-
# virheeseen (käyttäjän M2, 2026-09-25), täällä kerran kuudesta
# ``KeyError('CGAffineTransformMake')``. ``_load`` hakee ne ennen säikeitä;
# testi pitää listan täydellisenä.
_SYMBOLS = {
    "CoreMedia": ("CMTimeMake", "CMTimeRangeMake", "kCMPersistentTrackID_Invalid",
                  "kCMTimeZero"),
    "Quartz": ("CGAffineTransformConcat", "CGAffineTransformMake"),
    "Foundation": ("NSURL",),
    "AVFoundation": (
        "AVAssetExportPresetHighestQuality", "AVAssetExportSession",
        "AVAssetExportSessionStatusCompleted", "AVAssetExportSessionStatusExporting",
        "AVAssetExportSessionStatusUnknown", "AVAssetExportSessionStatusWaiting",
        "AVFileTypeMPEG4", "AVMediaTypeVideo", "AVMutableComposition",
        "AVMutableVideoComposition", "AVMutableVideoCompositionInstruction",
        "AVMutableVideoCompositionLayerInstruction", "AVURLAsset",
        "AVURLAssetPreferPreciseDurationAndTimingKey"),
}
_loading = threading.Lock()


def _load() -> None:
    """Hakee kaikki ``_SYMBOLS``-nimet yhdessä säikeessä kerrallaan."""
    import importlib

    with _loading:
        for module, names in _SYMBOLS.items():
            loaded = importlib.import_module(module)
            for name in names:
                getattr(loaded, name)


def _time(seconds: float):
    import CoreMedia

    return CoreMedia.CMTimeMake(int(round(seconds * TIMESCALE)), TIMESCALE)


def _frames(count: int, frame_duration: Fraction):
    import CoreMedia

    step = Fraction(frame_duration)
    return CoreMedia.CMTimeMake(count * step.numerator, step.denominator)


def transform(shot: Shot, pw: int, ph: int, scale: float):
    """Lähteen pikselit projektiin: sama geometria kuin ``render.window``.

    Kuva skaalataan projektin keskipisteen ympäri kertoimella täyttö ×
    skaala ja siirretään sijainnin verran (prosentteina projektin
    korkeudesta, y ylöspäin). AVFoundationin koordinaatisto on ylhäältä
    alas, joten y:n merkki kääntyy.
    """
    import Quartz

    k = base_factor(shot, pw, ph) * scale
    unit = ph / 100.0
    tx = pw / 2 + shot.pos_x * unit - k * shot.width / 2
    ty = ph / 2 - shot.pos_y * unit - k * shot.height / 2
    return Quartz.CGAffineTransformMake(k, 0.0, 0.0, k, tx, ty)


def draw_parts(shots: list[Shot], pw: int, ph: int, frame_duration: Fraction,
               total_frames: int, work: str, progress=None, stop=None) -> list[str]:
    """Kuvat AVFoundationilla hakemistoon ``work``; sama rajapinta kuin
    ``render.draw_parts``.

    Ohjelma jaetaan ``HALVES`` osaan kuvan rajalta ja osat viedään
    rinnakkain. ``render.join`` liittää ne kopiona: sama koodain ja samat
    asetukset, joten liitos ei koodaa mitään uudestaan.
    """
    import os
    import threading
    from dataclasses import replace

    _load()
    flat = _with_backdrops(flatten(shots, frame_duration), pw, ph, frame_duration,
                           work, stop)
    # Raja kuvan alkuun lähimpänä puoliväliä: kuvaa ei katkaista. Ei mustan
    # aukon viereen: AVFoundation jättää viennin lopusta tyhjän jakson pois
    # hiljaa, ja liitoksesta puuttui 9 ruutua.
    choices = [i for i in range(1, len(flat)) if flat[i - 1].path and flat[i].path]
    if HALVES < 2 or not choices:
        name = os.path.join(work, "osa0.mp4")
        _render_part(flat, pw, ph, frame_duration, total_frames, name, progress, stop)
        return [name]
    middle = min(choices, key=lambda i: abs(flat[i].start - total_frames / 2))
    split = flat[middle].start
    parts = [(flat[:middle], split),
             ([replace(s, start=s.start - split, end=s.end - split) for s in flat[middle:]],
              total_frames - split)]
    names = [os.path.join(work, f"osa{i}.mp4") for i in range(len(parts))]
    shares = [0.0] * len(parts)
    errors: list = []

    def one(index: int) -> None:
        def report(fraction: float) -> None:
            shares[index] = fraction
            if progress is not None:
                progress(sum(shares) / len(shares))

        try:
            part, frames = parts[index]
            _render_part(part, pw, ph, frame_duration, frames, names[index], report, stop)
        except BaseException as exc:  # välitetään pääsäikeeseen
            errors.append(exc)

    threads = [threading.Thread(target=one, args=(i,)) for i in range(len(parts))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if errors:
        raise next((e for e in errors if isinstance(e, Stopped)), errors[0])
    return names


def _with_backdrops(flat: list[Shot], pw: int, ph: int, frame_duration: Fraction,
                    work: str, stop=None) -> list[Shot]:
    """Taustakuvat paneeleiksi: AVFoundation ei ota stilliä raidalle.

    Kuvasta tehdään kerran ruudun kokoinen elokuva joka on pisimmän
    gallerian mittainen, ja se on kuvan viimeinen ``extras`` eli alin kerros
    (``_render_part`` piirtää ensimmäisen päällimmäisenä).
    """
    import os
    from dataclasses import replace

    from .render import _ffmpeg, _fps, _run, backdrop_filter

    longest: dict[str, int] = {}
    for shot in flat:
        if shot.backdrop:
            longest[shot.backdrop] = max(longest.get(shot.backdrop, 0),
                                         shot.end - shot.start)
    if not longest:
        return flat
    fps = _fps(frame_duration)
    movies = {}
    for i, (path, frames) in enumerate(longest.items()):
        movies[path] = os.path.join(work, f"tausta{i}.mp4")
        _run([_ffmpeg(), "-nostdin", "-v", "error", "-y", "-loop", "1",
              "-framerate", fps, "-i", path, "-vf", backdrop_filter(pw, ph),
              # Yksi ruutu varaa, ettei raita lopu pyöristykseen.
              "-frames:v", str(frames + 1), "-an", "-c:v", "libx264",
              "-preset", "veryfast", "-crf", "12", "-tune", "stillimage",
              "-colorspace", "bt709", "-color_primaries", "bt709",
              "-color_trc", "bt709", movies[path]], stop)
    return [replace(s, backdrop="", extras=(*s.extras, Shot(
                s.start, s.end, movies[s.backdrop], width=pw, height=ph, fill=True,
                panel=(0, 0, pw, ph))))
            if s.backdrop else s for s in flat]


def render_video(shots: list[Shot], pw: int, ph: int, frame_duration: Fraction,
                 total_frames: int, out_path: str, progress=None, stop=None) -> None:
    """Kuvat videoksi AVFoundationilla. Sama rajapinta kuin ``render.render_video``."""
    import shutil
    import tempfile

    from .render import join

    work = tempfile.mkdtemp(prefix="autoraffkat-av-")
    try:
        parts = draw_parts(shots, pw, ph, frame_duration, total_frames, work,
                           progress, stop)
        join(parts, total_frames, out_path, stop)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _picture_layer(shot: Shot, track, at, span, frames: int,
                   frame_duration: Fraction, pw: int, ph: int, assets: dict):
    """Yhden kuvan raidalle: lähde aikajanalle ja sen muunnos kerrosohjeeksi.

    Rajattu neliö (``shot.crop``) saa lisäksi rajausikkunan lähteen
    koordinaateissa; ``transform`` siirtää sen paikalleen natiivikokoisena,
    ja ikkunan ulkopuolinen jää läpinäkyväksi eli mustaksi. Pinon
    puolikkaat piirretään samalla funktiolla eri raidoille.
    """
    import AVFoundation
    import CoreMedia
    import Foundation
    import Quartz

    layer = AVFoundation.AVMutableVideoCompositionLayerInstruction \
        .videoCompositionLayerInstructionWithAssetTrack_(track)
    source = assets.get(shot.path)
    if source is None:
        asset = AVFoundation.AVURLAsset.URLAssetWithURL_options_(
            Foundation.NSURL.fileURLWithPath_(shot.path),
            {AVFoundation.AVURLAssetPreferPreciseDurationAndTimingKey: True})
        videos = asset.tracksWithMediaType_(AVFoundation.AVMediaTypeVideo)
        if not videos:
            raise RuntimeError(f"{shot.path}: ei kuvaraitaa")
        source = videos[0]
        assets[shot.path] = source
    ok, error = track.insertTimeRange_ofTrack_atTime_error_(
        CoreMedia.CMTimeRangeMake(_time(shot.file_start),
                                  _frames(frames, frame_duration)),
        source, at, None)
    if not ok:
        raise RuntimeError(f"{shot.path}: {error}")
    # Liuku päättyy aikavälin loppuun, joka on viimeistä ruutua
    # seuraava hetki: skaala jatketaan sinne, jotta viimeinen ruutu
    # saa ``scale1``n kuten ffmpeg-polussa.
    reach = frames / max(1, frames - 1)
    end = shot.scale0 + (shot.scale1 - shot.scale0) * reach
    pref = source.preferredTransform()
    if shot.panel is not None:
        # Paneeli: lähteen ikkuna (sama jonka ffmpeg-polku rajaa) kuvataan
        # paneelin suorakulmioon, ja ikkunan ulkopuoli leikataan pois
        # rajausikkunalla. Ei mikroliikettä asettelussa, joten alku ja loppu
        # ovat sama muunnos.
        px, py, panel_w, panel_h = shot.panel
        wx, wy, ww, wh = _source_window(shot, panel_w, panel_h, shot.scale0)
        k = panel_w / ww
        placed = Quartz.CGAffineTransformMake(k, 0.0, 0.0, k, px - k * wx, py - k * wy)
        start_t = end_t = Quartz.CGAffineTransformConcat(pref, placed)
        layer.setTransformRampFromStartTransform_toEndTransform_timeRange_(
            start_t, end_t, span)
        layer.setCropRectangle_atTime_(((wx, wy), (ww, wh)), at)
        return layer
    start_t = Quartz.CGAffineTransformConcat(pref, transform(shot, pw, ph, shot.scale0))
    end_t = Quartz.CGAffineTransformConcat(pref, transform(shot, pw, ph, end))
    layer.setTransformRampFromStartTransform_toEndTransform_timeRange_(
        start_t, end_t, span)
    if shot.crop:
        side = shot.width * shot.crop / 100.0
        # Suorakulmio pyobjc:n monikkona: ei uutta kehysnimeä ``_SYMBOLS``iin.
        layer.setCropRectangle_atTime_(
            ((side, 0.0), (shot.width - 2 * side, shot.height)), at)
    return layer


def _render_part(flat: list[Shot], pw: int, ph: int, frame_duration: Fraction,
                 total_frames: int, out_path: str, progress=None, stop=None) -> None:
    """Yksi vienti: kuvat ruudusta 0 alkaen, ``total_frames`` pitkä."""
    import AVFoundation
    import CoreMedia
    import Foundation

    composition = AVFoundation.AVMutableComposition.composition()
    track = composition.addMutableTrackWithMediaType_preferredTrackID_(
        AVFoundation.AVMediaTypeVideo, CoreMedia.kCMPersistentTrackID_Invalid)
    # Pinon toinen puolikas tarvitsee oman raidan: kaksi kuvaa yhtä aikaa ei
    # mahdu yhdelle. Raita luodaan vasta kun ensimmäinen pino tulee vastaan.
    more: list = []
    assets: dict = {}
    instructions = []
    for shot in flat:
        at = _frames(shot.start, frame_duration)
        frames = shot.end - shot.start
        span = CoreMedia.CMTimeRangeMake(at, _frames(frames, frame_duration))
        layers = []
        if shot.path:
            layer = _picture_layer(shot, track, at, span, frames, frame_duration,
                                   pw, ph, assets)
            layers.append(layer)
        else:
            layer = AVFoundation.AVMutableVideoCompositionLayerInstruction \
                .videoCompositionLayerInstructionWithAssetTrack_(track)
            track.insertEmptyTimeRange_(span)
            layer.setOpacity_atTime_(0.0, at)
            layers.append(layer)
        # Pinon toinen puolikas ja gallerian muut paneelit: kukin omalle
        # raidalleen, raidat luodaan tarpeen mukaan ja käytetään uudelleen.
        others = [x for x in (shot.partner, *shot.extras)
                  if x is not None and x.path]
        for k, other in enumerate(others):
            while len(more) <= k:
                more.append(composition.addMutableTrackWithMediaType_preferredTrackID_(
                    AVFoundation.AVMediaTypeVideo,
                    CoreMedia.kCMPersistentTrackID_Invalid))
            layers.append(_picture_layer(other, more[k], at, span, frames,
                                         frame_duration, pw, ph, assets))
        instruction = AVFoundation.AVMutableVideoCompositionInstruction \
            .videoCompositionInstruction()
        instruction.setTimeRange_(span)
        instruction.setLayerInstructions_(layers)
        instructions.append(instruction)

    video = AVFoundation.AVMutableVideoComposition.videoComposition()
    video.setRenderSize_((pw, ph))
    video.setFrameDuration_(_frames(1, frame_duration))
    video.setInstructions_(instructions)

    # AVFoundation ei kirjoita olemassa olevan päälle ("Cannot Save",
    # -11823), toisin kuin ffmpeg -y.
    import os

    if os.path.exists(out_path):
        os.remove(out_path)
    session = AVFoundation.AVAssetExportSession.alloc().initWithAsset_presetName_(
        composition, AVFoundation.AVAssetExportPresetHighestQuality)
    session.setOutputURL_(Foundation.NSURL.fileURLWithPath_(out_path))
    session.setOutputFileType_(AVFoundation.AVFileTypeMPEG4)
    session.setVideoComposition_(video)
    session.setTimeRange_(CoreMedia.CMTimeRangeMake(
        CoreMedia.kCMTimeZero, _frames(total_frames, frame_duration)))
    session.exportAsynchronouslyWithCompletionHandler_(lambda: None)
    waiting = (AVFoundation.AVAssetExportSessionStatusWaiting,
               AVFoundation.AVAssetExportSessionStatusExporting,
               AVFoundation.AVAssetExportSessionStatusUnknown)
    while session.status() in waiting:
        if stop is not None and stop.is_set():
            session.cancelExport()
            raise Stopped()
        if progress is not None:
            progress(float(session.progress()))
        time.sleep(0.2)
    if session.status() != AVFoundation.AVAssetExportSessionStatusCompleted:
        raise RuntimeError(f"AVFoundation-vienti epäonnistui: {session.error()}")
    if progress is not None:
        progress(1.0)
