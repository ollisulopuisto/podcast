"""Renderöinti: sama kuva ja ääni kuin Final Cutin vienti samasta XML:stä.

Geometria testataan merkillä: lähteessä valkoinen pystyviiva tunnetussa
kohdassa, ja renderöidyssä kuvassa sen on oltava siellä minne kehys sen
laskee. Leikkaus testataan fixturen väreillä (laaja harmaa, lähikuvat
laivastonsininen ja viininpunainen) ja ääni sen siniäänipurskeilla.
"""

import subprocess
import sys

import numpy as np
import pytest
from conftest import needs_ffmpeg

from autoraffkat import reframe, render
from autoraffkat.render import Shot

FFMPEG = "ffmpeg"


def _bar_source(path, x=1300, seconds=2):
    """1920×1080, musta, valkoinen 20 px pystyviiva keskipisteenä ``x``."""
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-f", "lavfi",
         "-i", f"color=black:s=1920x1080:r=25:d={seconds}",
         "-vf", f"drawbox=x={x - 10}:y=0:w=20:h=1080:color=white:t=fill",
         "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p", str(path)],
        check=True, capture_output=True)


def _frame(path, index, width=1080, height=1920):
    raw = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(path), "-vf", f"select=eq(n\\,{index})",
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(height, width)


def _bar_x(frame):
    columns = frame[frame.shape[0] // 2]
    lit = np.flatnonzero(columns > 128)
    return float(lit.mean()) if len(lit) else None


def _expected(shot, source_x, scale):
    width, _h, x, _y = render.window(shot, 1080, 1920, scale)
    return source_x * width / shot.width - x


def _backend(name):
    """ffmpeg kaikkialla, AVFoundation macOS:llä (CI ajaa macOS:llä, joten
    kumpikin testataan siellä; ohitus on alustan tosiasia, ei puuttuva työkalu)."""
    if name == "ffmpeg":
        return render.render_video
    import sys

    if sys.platform != "darwin":
        pytest.skip("AVFoundation on macOS:n")
    from autoraffkat import render_av

    return render_av.render_video


@needs_ffmpeg
@pytest.mark.parametrize("backend", ["ffmpeg", "av"])
@pytest.mark.parametrize("extra, scale1", [(1.0, 1.0), (1.12, 1.12), (1.0, 1.08)],
                         ids=["kehys", "punch", "pusku"])
def test_the_bar_lands_where_the_framing_puts_it(tmp_path, extra, scale1, backend):
    """Kehys joka keskittää kohdan 1300 px: viiva ruudun keskelle (540 px)
    — ja zoomatessa sinne minne Final Cutin keskipisteskaalaus sen vie."""
    source = tmp_path / "bar.mp4"
    _bar_source(source)
    plan = reframe.plan_shot(1300 / 1920, 0.5, 1920, 1080, zoom=extra)
    shot = Shot(0, 50, str(source), 0.0, 1920, 1080, scale0=plan.scale,
                scale1=plan.scale * scale1 / extra if scale1 != extra else plan.scale,
                pos_x=plan.pos_x, pos_y=plan.pos_y, fill=True)
    out = tmp_path / "out.mp4"
    _backend(backend)([shot], 1080, 1920, render.Fraction(1, 25), 50, str(out))
    first, last = _frame(out, 0), _frame(out, 49)
    assert abs(_bar_x(first) - _expected(shot, 1300, shot.scale0)) < 3
    assert abs(_bar_x(last) - _expected(shot, 1300, shot.scale1)) < 3
    if shot.scale0 == shot.scale1:
        assert abs(_bar_x(first) - 540) < 3


def _tone(path, freq, seconds, rate=48000):
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-f", "lavfi",
         "-i", f"sine=f={freq}:d={seconds}:r={rate}", "-ac", "1", str(path)],
        check=True, capture_output=True)


def _read(path):
    from pedalboard.io import AudioFile

    with AudioFile(str(path)) as f:
        return f.read(f.frames), f.samplerate


def _rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-12)


@needs_ffmpeg
def test_the_audio_mix_places_ducks_and_pans_like_the_export(tmp_path):
    """Ääni samoista tiedostoista samoilla käyrillä kuin vienti.

    Mikki A on tiedostossa kohdassa 2 s, aikajanalla 12 s (ohjelma alkaa
    10 s:sta), panoroitu kokonaan vasemmalle, ja vaimennus -20 dB
    ohjelman sekunnista 3 alkaen. Mikki B keskellä. Pituus on ohjelman.
    """
    from autoraffkat.render import AudioSource, render_audio

    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    _tone(a, 440, 6)
    _tone(b, 880, 6)
    sources = [
        AudioSource(str(a), [(12.0, 15.0, 2.0)], duck=[(12.99, 0.0), (13.0, -20.0)], pan=-100),
        AudioSource(str(b), [(10.0, 11.0, 0.0)]),
    ]
    out = tmp_path / "mix.wav"
    render_audio(sources, 10.0, 6.0, str(out))
    mix, rate = _read(out)
    assert mix.shape == (2, 6 * rate)
    left, right = mix
    second = rate
    assert _rms_db(right[2 * second:3 * second]) < -80          # A vain vasemmalla
    loud = _rms_db(left[int(2.1 * second):int(2.9 * second)])
    ducked = _rms_db(left[int(3.1 * second):int(4.9 * second)])
    assert abs((loud - ducked) - 20) < 0.5
    assert _rms_db(left[:second]) > -30 and abs(_rms_db(left[:second]) - _rms_db(right[:second])) < 0.1
    assert _rms_db(mix[:, int(1.1 * second):int(1.9 * second)]) < -80   # hiljaisuus välissä


def test_the_hardware_encoder_is_used_when_it_works(monkeypatch):
    """VideoToolbox kun se toimii, muuten x264 — ja kumpi, se kerrotaan.

    Mitattuna 60 s:n 1080p-kuvalla pystyyn: x264 5,0 s ja 30,6 s
    suoritinaikaa, VideoToolbox 4,4 s ja 14,9 s. Kello liikkuu vähän
    (skaalaus on hitain osa), mutta suoritin puolittuu, ja kolme kuvaa
    koodataan rinnakkain.
    """
    monkeypatch.setattr(render, "_ENCODER", None)
    monkeypatch.setattr(render, "_trial", lambda args: True)
    assert render.encoder()[0] == "h264_videotoolbox"
    monkeypatch.setattr(render, "_ENCODER", None)
    monkeypatch.setattr(render, "_trial", lambda args: False)
    name, args = render.encoder()
    assert name == "libx264" and "libx264" in args


@needs_ffmpeg
def test_a_render_can_be_stopped_and_leaves_no_file(tmp_path):
    """Pysäytys kesken: ffmpegit lopetetaan, eikä puolikasta videota jää.

    Puolikas MP4 joka näyttää valmiilta olisi pahempi kuin ei mitään: se
    menisi shortsien poimijalle ja puuttuva loppu huomattaisiin vasta siellä.
    """
    import threading

    source = tmp_path / "bar.mp4"
    _bar_source(source, seconds=4)
    shots = [Shot(i * 20, (i + 1) * 20, str(source), 0.0, 1920, 1080, fill=True)
             for i in range(5)]
    stop = threading.Event()
    out = tmp_path / "out.mp4"
    with pytest.raises(render.Stopped):
        render.render_program(shots, [], 1080, 1920, render.Fraction(1, 25), 100, 0.0,
                              str(out), progress=lambda f: stop.set(), stop=stop)
    assert not out.exists()
    assert not list(tmp_path.glob("out.mp4*"))


@needs_ffmpeg
def test_a_picture_smaller_than_the_frame_is_letterboxed(tmp_path):
    """Varapolku: kuva joka ei täytä projektia saa mustat reunat eikä kaadu."""
    source = tmp_path / "bar.mp4"
    _bar_source(source)
    shot = Shot(0, 10, str(source), 0.0, 1920, 1080, scale0=0.5, scale1=0.5)
    out = tmp_path / "out.mp4"
    render.render_video([shot], 1920, 1080, render.Fraction(1, 25), 10, str(out))
    frame = _frame(out, 0, width=1920, height=1080)
    assert frame[:200].max() < 30            # yläreuna mustaa
    assert frame[540].max() > 200            # viiva näkyy keskellä


@needs_ffmpeg
def test_a_render_reports_its_timings_in_the_terminal(tmp_path, capsys):
    """Renderöinti kertoo terminaaliin koodaimen, vaiheiden ajat ja kokonaisajan.

    Käyttäjä kysyi ensimmäisen oikean renderöinnin aikana, näkyykö kesto
    lopuksi — ei näkynyt, eikä hidasta ajoa voinut jälkikäteen purkaa
    vaiheiksi.
    """
    source = tmp_path / "bar.mp4"
    _bar_source(source)
    shot = Shot(0, 25, str(source), 0.0, 1920, 1080, fill=True)
    render.render_program([shot], [], 1080, 1920, render.Fraction(1, 25), 25, 0.0,
                          str(tmp_path / "out.mp4"))
    lines = [line for line in capsys.readouterr().out.splitlines()
             if line.startswith("[video]")]
    text = "\n".join(lines)
    assert render.video_backend()[0] in text
    for word in ("kuva", "ääni", "valmis"):
        assert word in text, text


@needs_ffmpeg
def test_the_av_render_cuts_on_the_exact_frame_and_has_the_exact_length(tmp_path):
    """AVFoundation: kaksi kuvaa eri kohdista samaa tiedostoa ja musta aukko
    välissä — leikkaus osuu ruudulleen ja pituus on ruutujen summa."""
    # Vain AVFoundation: ffmpeg-varapolku huojuu yhä (punainen tällä testillä).
    backend = _backend("av")
    source = tmp_path / "bar.mp4"
    _bar_source(source, x=900, seconds=4)      # keskitetty rajaus näyttää 656–1264
    other = tmp_path / "bar2.mp4"
    _bar_source(other, x=1100, seconds=4)
    shots = [Shot(0, 30, str(source), 0.0, 1920, 1080, fill=True),
             Shot(30, 40, ""),
             Shot(40, 75, str(other), 1.0, 1920, 1080, fill=True)]
    out = tmp_path / "out.mp4"
    backend(shots, 1080, 1920, render.Fraction(1, 25), 75, str(out))
    frames = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
         "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(out)],
        check=True, capture_output=True, text=True).stdout.strip()
    assert int(frames) == 75
    assert _frame(out, 29).max() > 200 and _frame(out, 30).max() < 30   # aukko alkaa
    assert _frame(out, 39).max() < 30 and _frame(out, 40).max() > 200


@needs_ffmpeg
@pytest.mark.skipif(sys.platform != "darwin", reason="AVFoundation exists only on macOS")
def test_the_av_render_in_two_halves_joins_on_the_exact_frame(tmp_path):
    """Kaksi vientiä rinnakkain (M1 Maxissa kaksi koodainta: 11× -> 16×
    reaaliaika, neljä ei enää auta) ja liitos kopiona: pituus ja leikkaukset
    pysyvät ruudun tarkkuudella myös liitoksen yli."""
    from autoraffkat import render_av

    if not hasattr(render_av, "HALVES"):
        pytest.fail("ei jakoa")
    source = tmp_path / "bar.mp4"
    _bar_source(source, x=900, seconds=6)
    other = tmp_path / "bar2.mp4"
    _bar_source(other, x=1100, seconds=6)
    # Jako osuu kahden oikean kuvan väliin (ruutu 90): mustan aukon viereen
    # ei jaeta, koska AVFoundation pudottaa viennin lopun tyhjän jakson.
    shots = [Shot(0, 40, str(source), 0.0, 1920, 1080, fill=True),
             Shot(40, 50, ""),
             Shot(50, 90, str(source), 2.0, 1920, 1080, fill=True),
             Shot(90, 140, str(other), 1.0, 1920, 1080, fill=True)]
    out = tmp_path / "out.mp4"
    render_av.render_video(shots, 1080, 1920, render.Fraction(1, 25), 140, str(out))
    frames = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
         "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(out)],
        check=True, capture_output=True, text=True).stdout.strip()
    assert int(frames) == 140
    assert _frame(out, 39).max() > 200 and _frame(out, 40).max() < 30
    assert _frame(out, 49).max() < 30 and _frame(out, 50).max() > 200
    # Liitos: viiva vaihtaa paikkaa täsmälleen ruudulla 90.
    assert abs(_bar_x(_frame(out, 89)) - _bar_x(_frame(out, 50))) < 3
    assert _bar_x(_frame(out, 90)) - _bar_x(_frame(out, 89)) > 300


@needs_ffmpeg
@pytest.mark.parametrize("backend", ["ffmpeg", "av"])
@pytest.mark.parametrize("reverse", [False, True], ids=["sisään", "ulos"])
def test_a_slow_zoom_moves_smoothly_without_wobble(tmp_path, monkeypatch, backend, reverse):
    """Hidas mikroliike: kuva liukuu tasaisesti eikä nyi pikselin edestakaisin.

    Vanha ffmpeg-polku pyöristi sekä skaalatun koon että rajauksen kokonaisiin
    (rajauksen x parillisiin) pikseleihin, ja kaksi eri tahtiin askeltavaa
    pyöristystä saa kuvan nykimään: mitattuna 125 ruudun zoomissa poikkeama
    tasaisesta rms 0,60 px, enimmillään 1,16 px ja suunnanvaihtoja 82 —
    käyttäjä näki sen Mikon kuvassa sivuttaisena huojuntana. AVFoundation
    siirtää alipikselitarkasti kuten Final Cut: 0,02 px, ei yhtään
    suunnanvaihtoa. Ks. CLAUDE.md, renderöinti.
    """
    draw = _backend(backend)
    if backend == "ffmpeg":
        # Testi mittaa kuvan geometrista liikettä (ks. CLAUDE.md,
        # renderöinti), ei koodaajan tarkkuutta. Tuotannon libx264 crf 18
        # lisää kvantisointikohinaa, joka kääntää 0,03 px:n ruutuaskeleen
        # suunnan 8-bittisessä mittauksessa (Windows-CI: 4 ja 8
        # suunnanvaihtoa, Linuxilla toistettuna 10) — macOS:n VideoToolbox
        # 8 Mb/s on käytännössä häviötön, joten siellä testi on vihreä.
        # Häviötön qp 0 -koodaus jättää mitattavaksi vain suodinketjun oman
        # liikkeen: sama jäännös 0,033 px ja 1 suunnanvaihto ffmpeg 4.4:stä
        # 9.0:aan. Alkuperäinen vika (rms 0,60 px, 82 suunnanvaihtoa)
        # kaataisi tämän testin edelleen.
        monkeypatch.setattr(render, "_ENCODER",
                            ("libx264", ["-c:v", "libx264", "-preset", "veryfast",
                                         "-qp", "0"]))
    source = tmp_path / "bar.mp4"
    _bar_source(source, x=1000, seconds=6)
    plan = reframe.plan_shot(1100 / 1920, 0.5, 1920, 1080, lead=-0.12, face_w=0.1)
    scales = (plan.scale, plan.scale * 1.06)
    if reverse:
        scales = scales[::-1]
    shot = Shot(0, 125, str(source), 1.0, 1920, 1080, scale0=scales[0],
                scale1=scales[1], pos_x=plan.pos_x, fill=True)
    out = tmp_path / "out.mp4"
    draw([shot], 1080, 1920, render.Fraction(1, 25), 125, str(out))
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", str(out), "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    rows = np.frombuffer(raw, np.uint8).reshape(-1, 1920, 1080)[:, 960].astype(float)
    xs = np.array([np.average(np.arange(1080), weights=r + 1e-9) for r in rows])
    assert len(xs) == 125
    assert abs(xs[0] - _expected(shot, 1000, shot.scale0)) < 3
    assert abs(xs[-1] - _expected(shot, 1000, shot.scale1)) < 3
    frames = np.arange(len(xs))
    smooth = np.polyval(np.polyfit(frames, xs, 2), frames)
    assert np.sqrt(np.mean((xs - smooth) ** 2)) < 0.1
    # Takaperin kuljettu matka eikä suunnanvaihtojen määrä: VideoToolboxin
    # kohina kääntää kuormitettuna yksittäisen ruudun askeleen (48 ajoa kuusi
    # rinnakkain 2026-12-23: enintään 4 vaihtoa ja 0,045 px takaperin, rms
    # 0,017-0,023), eikä sitä näe. Pikselipyöristys kulkisi kokonaisia pikseleitä.
    forward = xs * np.sign(xs[-1] - xs[0])
    assert np.max(np.maximum.accumulate(forward) - forward) < 0.15


def test_every_framework_name_the_av_render_uses_is_preloaded():
    """pyobjc hakee kehysten nimet laiskasti ensimmäisellä käytöllä, eikä
    haku kestä kahta säiettä yhtä aikaa: kaksi puolikasta ensimmäistä kertaa
    tuoreessa prosessissa kaatui käyttäjällä ``'CMTimeMake'``-virheeseen ja
    toistui täällä kerran kuudesta (``KeyError('CGAffineTransformMake')``).
    Jokainen käytetty nimi on siksi ``_SYMBOLS``-listassa."""
    import re
    from pathlib import Path

    from autoraffkat import render_av

    source = Path(render_av.__file__).read_text(encoding="utf-8")
    used = set(re.findall(r"\b(AVFoundation|CoreMedia|Quartz|Foundation)\.(\w+)", source))
    listed = {(module, name) for module, names in render_av._SYMBOLS.items()
              for name in names}
    assert used <= listed


def test_the_av_render_resolves_framework_names_before_its_threads_start(tmp_path):
    """Tuoreessa prosessissa: kun puolikkaiden säikeet käynnistyvät, kaikki
    nimet on jo haettu pääsäikeessä."""
    import sys

    if sys.platform != "darwin":
        pytest.skip("AVFoundation on macOS:n")
    source = tmp_path / "bar.mp4"
    _bar_source(source, x=900, seconds=4)
    script = f"""
import importlib, threading
from fractions import Fraction
from autoraffkat import render_av
from autoraffkat.render import Shot
missing = []
start = threading.Thread.start
def check(self):
    for module, names in render_av._SYMBOLS.items():
        loaded = vars(importlib.import_module(module))
        missing.extend(f"{{module}}.{{n}}" for n in names if n not in loaded)
    start(self)
threading.Thread.start = check
shots = [Shot(0, 40, {str(source)!r}, 0.0, 1920, 1080, fill=True),
         Shot(40, 80, {str(source)!r}, 1.0, 1920, 1080, fill=True)]
render_av.render_video(shots, 1080, 1920, Fraction(1, 25), 80, {str(tmp_path / "out.mp4")!r})
print(sorted(set(missing)))
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True,
                            text=True, check=True)
    assert result.stdout.strip().splitlines()[-1] == "[]"


@needs_ffmpeg
def test_the_audio_is_made_while_the_picture_is_drawn(tmp_path, monkeypatch):
    """Ääni ja sen AAC-koodaus eivät odota kuvaa: 46 minuutin jaksossa
    yhdistäminen vei 73 s kuvan jälkeen (M2, 2026-09-25), ja siitä suurin
    osa oli äänen koodausta, jonka voi tehdä kuvan aikana."""
    import threading

    started = threading.Event()
    waited = []
    real_audio = render.render_audio

    def audio(*args, **kwargs):
        started.set()
        return real_audio(*args, **kwargs)

    name, real_draw = render.video_backend()

    def draw(*args, **kwargs):
        waited.append(started.wait(timeout=5))
        return real_draw(*args, **kwargs)

    monkeypatch.setattr(render, "render_audio", audio)
    monkeypatch.setattr(render, "video_backend", lambda: (name, draw))
    source = tmp_path / "bar.mp4"
    _bar_source(source)
    shot = Shot(0, 25, str(source), 0.0, 1920, 1080, fill=True)
    render.render_program([shot], [], 1080, 1920, render.Fraction(1, 25), 25, 0.0,
                          str(tmp_path / "out.mp4"))
    assert waited == [True]


@needs_ffmpeg
def test_the_picture_is_copied_once_after_it_is_drawn(tmp_path, monkeypatch):
    """Osat liitetään ja ääni lisätään samalla kopiolla. Ennen osat
    liitettiin ensin yhdeksi tiedostoksi ja se kopioitiin vielä kerran
    äänen kanssa (ja ``+faststart`` kirjoitti sen kolmannen kerran):
    tunnin pystyvideo on gigatavuja, ja levy oli 98 % täynnä."""
    commands = []
    real_run = render._run

    def run(command, stop=None):
        commands.append(command)
        return real_run(command, stop)

    monkeypatch.setattr(render, "_run", run)
    source = tmp_path / "bar.mp4"
    _bar_source(source, seconds=4)
    shots = [Shot(0, 40, str(source), 0.0, 1920, 1080, fill=True),
             Shot(40, 80, str(source), 1.0, 1920, 1080, fill=True)]
    out = tmp_path / "out.mp4"
    render.render_program(shots, [], 1080, 1920, render.Fraction(1, 25), 80, 0.0, str(out))
    copies = [c for c in commands
              if "copy" in c and c[c.index("copy") - 1] in ("-c", "-c:v")]
    assert len(copies) == 1, copies
    assert "+faststart" not in copies[0]
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-show_entries",
         "stream=codec_type,nb_read_frames", "-of", "csv=p=0", str(out)],
        check=True, capture_output=True, text=True).stdout.split()
    assert "video,80" in probe and any(p.startswith("audio") for p in probe)


# ------------------------------------------------------------------ pino

SQUARE_CROP = 21.875
SQUARE_Y = 28.125


def _tile(path, sign, *, start=0, end=50, lane=0, crop=SQUARE_CROP):
    """Pinon puolikas: natiivikokoinen neliö, ``sign`` × 28,125 % ylös."""
    return Shot(start, end, str(path), 0.0, 1920, 1080, pos_y=sign * SQUARE_Y,
                fill=False, lane=lane, crop=crop)


def test_a_square_tile_is_drawn_at_native_size_not_fitted():
    """Neliö on 1920×1080-lähde ilman skaalausta (konformi ``none``): sovitus
    kutistaisi sen 0,5625-kertaiseksi ja pino jäisi pieneksi."""
    tile = _tile("a.mp4", 1)
    assert render.base_factor(tile, 1080, 1920) == 1.0
    assert render.base_factor(Shot(0, 1, "a.mp4", 0.0, 1920, 1080), 1080, 1920) \
        == pytest.approx(0.5625)


def test_a_higher_lane_wins_over_a_lower_cover():
    """Laneprioriteetti: tekstikortti (lane 3) näkyy reaktiokuvan (lane 1)
    päällä kuten FCPXML:n pinossa — aiemmin aikaisemmin alkava peitto vei
    välin riippumatta lanesta, joten kortti katosi reaktion alle."""
    base = _tile("base.mp4", 1, start=0, end=100)
    reaction = _tile("reaction.mp4", 1, start=10, end=50, lane=1)
    title = _tile("title.mp4", 1, start=30, end=70, lane=3)
    flat = render.flatten([base, reaction, title], render.Fraction(1, 25))
    spans = [(s.start, s.end, s.path) for s in flat]
    assert spans == [
        (0, 10, "base.mp4"),
        (10, 30, "reaction.mp4"),
        (30, 70, "title.mp4"),
        (70, 100, "base.mp4"),
    ]


def test_a_square_reaction_keeps_the_base_under_it_as_its_other_half():
    """Reaktio (lane 1) ei korvaa pohjakuvaa vaan jättää sen pinon toiseksi
    puoliskoksi, ja rajaus säilyy paloissa."""
    base = _tile("base.mp4", -1)
    reaction = _tile("reaction.mp4", 1, start=10, end=30, lane=1)
    flat = render.flatten([base, reaction], render.Fraction(1, 25))
    assert [(s.start, s.end) for s in flat] == [(0, 10), (10, 30), (30, 50)]
    stacked = flat[1]
    assert stacked.partner is not None
    assert stacked.path == "reaction.mp4" and stacked.partner.path == "base.mp4"
    assert stacked.partner.file_start == pytest.approx(10 / 25)
    assert all(s.crop == SQUARE_CROP for s in flat)
    assert flat[0].partner is None and flat[2].partner is None


@needs_ffmpeg
def test_two_squares_stack_with_each_picture_in_its_own_half(tmp_path):
    """Merkki: kummassakin lähteessä viiva eri kohdassa. Ylhäällä pitää
    näkyä ylemmän neliön viiva ja alhaalla alemman — rajattuna 420 px
    kummaltakin reunalta, eli viiva siirtyy 420 px vasemmalle."""
    top, bottom = tmp_path / "top.mp4", tmp_path / "bottom.mp4"
    _bar_source(top, x=1300)
    _bar_source(bottom, x=700)
    shots = [_tile(bottom, -1), _tile(top, 1, lane=1)]
    out = tmp_path / "out.mp4"
    render.render_video(shots, 1080, 1920, render.Fraction(1, 25), 50, str(out))
    frame = _frame(out, 25)
    upper = np.flatnonzero(frame[300] > 128)
    lower = np.flatnonzero(frame[1600] > 128)
    assert len(upper) and len(lower)
    assert abs(upper.mean() - (1300 - 420)) < 3
    assert abs(lower.mean() - (700 - 420)) < 3
    # Neliöt kohtaavat 960 px:n kohdalla eikä väliin jää mustaa juovaa.
    assert np.flatnonzero(frame[955] > 128).size and np.flatnonzero(frame[965] > 128).size


# ------------------------------------------------------------------ asettelu

CLOSE_PANEL = (0, 608, 1080, 1312)
WIDE_PANEL = (0, 0, 1080, 608)


def _panel_shot(path, panel, *, start=0, end=50, lane=0, partner=None, file_start=0.0):
    return Shot(start, end, str(path), file_start, 1920, 1080, fill=True, lane=lane,
                panel=panel, partner=partner)


def test_a_panel_reaction_replaces_the_closeup_but_keeps_its_wide():
    """Reaktio vaihtaa alapaneelin kuvan; ylhäällä on koko ajan laaja.
    Palat ja niiden kumppanit leikataan samoista kohdista."""
    wide = _panel_shot("wide.mp4", WIDE_PANEL)
    base = _panel_shot("close.mp4", CLOSE_PANEL, partner=wide)
    reaction = _panel_shot("other.mp4", CLOSE_PANEL, start=10, end=30, lane=1,
                           partner=_panel_shot("wide.mp4", WIDE_PANEL, start=10, end=30,
                                               file_start=0.4))
    flat = render.flatten([base, reaction], render.Fraction(1, 25))
    assert [(s.start, s.end, s.path) for s in flat] == [
        (0, 10, "close.mp4"), (10, 30, "other.mp4"), (30, 50, "close.mp4")]
    assert all(s.partner is not None and s.partner.path == "wide.mp4" for s in flat)
    assert all(s.panel == CLOSE_PANEL for s in flat)
    # Kumppani jatkuu tiedostossa samasta kohdasta kuin pala.
    assert [round(s.partner.file_start, 3) for s in flat] == [0.0, 0.4, 1.2]


STACK_TOP = (0, 0, 1080, 960)
STACK_BOTTOM = (0, 960, 1080, 960)


def test_a_stack_half_over_the_other_half_keeps_it_as_its_partner():
    """Pinon puolikkaat ovat eri paneeleita: reaktio (ylhäällä) ei peitä
    pohjaa (alhaalla) vaan pohja jää sen kumppaniksi, kuten ennen neliöillä.
    Samalla paneelilla (asettelu) reaktio edelleen korvaa."""
    base = _panel_shot("base.mp4", STACK_BOTTOM)
    reaction = _panel_shot("reaction.mp4", STACK_TOP, start=10, end=30, lane=1)
    flat = render.flatten([base, reaction], render.Fraction(1, 25))
    assert [(s.start, s.end) for s in flat] == [(0, 10), (10, 30), (30, 50)]
    stacked = flat[1]
    assert stacked.path == "reaction.mp4" and stacked.panel == STACK_TOP
    assert stacked.partner is not None
    assert stacked.partner.path == "base.mp4" and stacked.partner.panel == STACK_BOTTOM
    assert stacked.partner.file_start == pytest.approx(10 / 25)
    assert flat[0].partner is None and flat[2].partner is None


@needs_ffmpeg
def test_wide_on_top_and_closeup_below_each_land_in_their_panel(tmp_path):
    """Merkki: laajassa viiva 1300 px:ssä, lähikuvassa 960 px:ssä (keskellä).
    Ylhäällä viiva on 1300 × 1080/1918,4 ≈ 732 px:ssä; alhaalla lähikuva
    täyttää paneelin korkeuden (889 px:n ikkuna → ×1,2148), joten keskellä
    oleva viiva on 540 px:ssä. Paneelien rajalla ei ole mustaa."""
    wide, close = tmp_path / "wide.mp4", tmp_path / "close.mp4"
    _bar_source(wide, x=1300)
    _bar_source(close, x=960)
    shot = _panel_shot(close, CLOSE_PANEL, partner=_panel_shot(wide, WIDE_PANEL))
    out = tmp_path / "out.mp4"
    render.render_video([shot], 1080, 1920, render.Fraction(1, 25), 50, str(out))
    frame = _frame(out, 25)
    top = np.flatnonzero(frame[300] > 128)
    bottom = np.flatnonzero(frame[1200] > 128)
    assert len(top) and len(bottom)
    assert abs(top.mean() - 1300 * 1080 / 1918.4) < 3
    assert abs(bottom.mean() - 540) < 3
    # Rajan molemmin puolin on kuvaa: 607 ja 608 ovat eri paneelien rivit.
    assert np.flatnonzero(frame[600] > 128).size and np.flatnonzero(frame[615] > 128).size
    # Lähikuva täyttää paneelinsa loppuun asti, ei vain alkua: viimeinen rivi
    # (paneelin alareuna) on yhä kuvaa, ja viiva on yhä keskellä.
    last = np.flatnonzero(frame[1915] > 128)
    assert len(last) and abs(last.mean() - 540) < 3


@needs_ffmpeg
def test_the_wide_panel_can_be_below(tmp_path):
    """Laaja alhaalla: sama merkki, paneelit vaihtavat paikkaa."""
    wide, close = tmp_path / "wide.mp4", tmp_path / "close.mp4"
    _bar_source(wide, x=1300)
    _bar_source(close, x=960)
    shot = _panel_shot(close, (0, 0, 1080, 1312),
                       partner=_panel_shot(wide, (0, 1312, 1080, 608)))
    out = tmp_path / "out.mp4"
    render.render_video([shot], 1080, 1920, render.Fraction(1, 25), 50, str(out))
    frame = _frame(out, 25)
    assert abs(np.flatnonzero(frame[300] > 128).mean() - 540) < 3
    assert abs(np.flatnonzero(frame[1600] > 128).mean() - 1300 * 1080 / 1918.4) < 3


@needs_ffmpeg
def test_a_programme_can_switch_between_a_full_screen_picture_and_panels(tmp_path):
    """Automaattinen asettelu: ensin kuva täyttää ruudun, sitten paneelit.
    Sama kuvajono, kaksi eri rakennetta; leikkauskohta on tarkka ja kumpikin
    kuva on omassa asemassaan."""
    wide, close = tmp_path / "wide.mp4", tmp_path / "close.mp4"
    _bar_source(wide, x=1300, seconds=4)
    _bar_source(close, x=960, seconds=4)
    full = Shot(0, 25, str(close), 0.0, 1920, 1080, fill=True)
    panels = _panel_shot(close, CLOSE_PANEL, start=25, end=50,
                         partner=_panel_shot(wide, WIDE_PANEL, start=25, end=50,
                                             file_start=1.0), file_start=1.0)
    out = tmp_path / "out.mp4"
    render.render_video([full, panels], 1080, 1920, render.Fraction(1, 25), 50, str(out))
    first, second = _frame(out, 10), _frame(out, 40)
    # Täysi kuva: viiva keskellä koko korkeudelta, myös ruudun yläreunassa.
    assert abs(np.flatnonzero(first[100] > 128).mean() - 540) < 3
    assert abs(np.flatnonzero(first[1800] > 128).mean() - 540) < 3
    # Paneelit: ylhäällä laajan viiva, alhaalla lähikuvan.
    assert abs(np.flatnonzero(second[300] > 128).mean() - 1300 * 1080 / 1918.4) < 3
    assert abs(np.flatnonzero(second[1200] > 128).mean() - 540) < 3


def test_a_failed_command_shows_its_own_error_text_not_just_the_status():
    """Levy täynnä: ffmpeg sanoo «No space left on device», eikä 228.

    Virheen numero yksinään ei kerro käyttäjälle mitä tehdä; ohjelman
    oma stderr-teksti kertoo. Käyttöliittymä näyttää vain ``str(exc)``,
    joten tekstin on oltava siinä.
    """
    with pytest.raises(subprocess.CalledProcessError) as raised:
        # Osissa, ettei merkkijono ole jo komennossa itsessään.
        render._run([sys.executable, "-c",
                     "import sys; sys.stderr.write('levy' ' on ' 'taynna'); sys.exit(28)"])
    assert raised.value.returncode == 28
    assert "levy on taynna" in str(raised.value)


EBUR128_SUMMARY = """[Parsed_ebur128_0 @ 0x55cb071d7400] Summary:

  Integrated loudness:
    I:          -3.5 LUFS
    Threshold: -13.5 LUFS

  Loudness range:
    LRA:         0.0 LU
    Threshold:   0.0 LUFS
    LRA low:     0.0 LUFS
    LRA high:    0.0 LUFS

  True peak:
    Peak:       -0.4 dBFS
"""


def test_true_peak_comes_from_the_ebur128_summary(monkeypatch):
    """Koodatun tiedoston huippu luetaan ffmpeg:n ebur128-yhteenvedosta."""

    class _Done:
        returncode = 0
        stderr = EBUR128_SUMMARY.encode()

    monkeypatch.setattr(render.subprocess, "run", lambda *a, **k: _Done())
    assert render.measure_true_peak("audio.m4a") == pytest.approx(-0.4)


def test_aac_over_the_true_peak_target_is_reencoded_quieter(monkeypatch):
    """256k AAC nostaa todellista huippua: mitattuna RX:llä +0,3 dBTP kun
    ohjelma oli masteroitu -1,5 dBTP:n kattoon. Liian kuuma koodataan
    uudestaan pienemmällä tasolla eikä julkaista tavoitteen yli."""
    calls = []
    monkeypatch.setattr(render, "_run", lambda cmd, stop=None: calls.append(cmd))
    monkeypatch.setattr(render, "measure_true_peak", lambda path: 0.3)
    render.encode_audio("audio.wav", "audio.m4a")
    assert len(calls) == 2
    assert "volume=-1.4dB" in " ".join(calls[1])
    assert "-c:a" in calls[1] and "aac" in calls[1]


def test_aac_within_the_true_peak_target_is_kept(monkeypatch):
    calls = []
    monkeypatch.setattr(render, "_run", lambda cmd, stop=None: calls.append(cmd))
    monkeypatch.setattr(render, "measure_true_peak", lambda path: -1.4)
    render.encode_audio("audio.wav", "audio.m4a")
    assert len(calls) == 1


def test_a_missing_peak_measurement_does_not_stop_the_render(monkeypatch):
    """Mittarin epäonnistuminen ei saa kaataa renderöintiä."""
    calls = []
    monkeypatch.setattr(render, "_run", lambda cmd, stop=None: calls.append(cmd))
    monkeypatch.setattr(render, "measure_true_peak", lambda path: None)
    render.encode_audio("audio.wav", "audio.m4a")
    assert len(calls) == 1


@needs_ffmpeg
def test_a_gallery_draws_every_panel_side_by_side(tmp_path):
    """Galleria (``Shot.extras``) ffmpeg-polulla: kolme 640 px:n saraketta,
    kussakin oma lähde jonka viiva on keskellä → viivat 320, 960 ja 1600
    px:ssä. Ennen ``extras``ia vain ensimmäinen piirtyi ja loput olivat
    mustaa."""
    paths = [tmp_path / f"{i}.mp4" for i in range(3)]
    for path in paths:
        _bar_source(path, x=960)
    tiles = [_panel_shot(p, (640 * i, 0, 640, 1080)) for i, p in enumerate(paths)]
    shot = tiles[0]
    shot.extras = tuple(tiles[1:])
    out = tmp_path / "out.mp4"
    render.render_video([shot], 1920, 1080, render.Fraction(1, 25), 50, str(out))
    frame = _frame(out, 25, width=1920, height=1080)
    lit = np.flatnonzero(frame[540] > 128)
    groups = np.split(lit, np.flatnonzero(np.diff(lit) > 1) + 1)
    assert [round(g.mean()) for g in groups] == pytest.approx([320, 960, 1600], abs=3)


def test_gallery_panels_are_cut_with_the_picture():
    """Peitto pilkkoo kuvan: gallerian paneelit jatkuvat samasta kohdasta."""
    extra = _panel_shot("b.mp4", (960, 0, 960, 1080))
    base = _panel_shot("a.mp4", (0, 0, 960, 1080))
    base.extras = (extra,)
    card = Shot(10, 20, "", lane=3)
    flat = render.flatten([base, card], render.Fraction(1, 25))
    after = next(s for s in flat if s.start == 20)
    assert after.extras and after.extras[0].file_start == pytest.approx(20 / 25)


@needs_ffmpeg
@pytest.mark.parametrize("tagged", [False, True])
@pytest.mark.parametrize("backend", ["ffmpeg", "av"])
def test_a_gallery_is_drawn_on_the_background(tmp_path, backend, tagged):
    """Taustakuva näkyy marginaaleissa omana värinään ja paneelit sen päällä;
    seuraava kuva on ilman taustaa. Väri mitataan: PNG:n RGB muuttuu
    videoksi BT.709:nä, ei ffmpegin oletuksella (BT.601), jolla brändiväri
    siirtyisi."""
    draw = _backend(backend)
    source, still = tmp_path / "a.mp4", tmp_path / "tausta.png"
    _bar_source(source, x=960, seconds=4)
    if tagged:       # kamera joka merkitsee värinsä, kuten useimmat
        bare, source = source, tmp_path / "merkitty.mp4"
        subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(bare), "-vf",
                        "setparams=range=tv:colorspace=bt709"
                        ":color_primaries=bt709:color_trc=bt709",
                        "-c:v", "libx264", str(source)], check=True)
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi",
                    "-i", "color=0xC83214:s=960x540", "-frames:v", "1", str(still)],
                   check=True)
    shot = _panel_shot(source, (100, 200, 800, 800))
    shot.extras = (_panel_shot(source, (1020, 200, 800, 800)),)
    shot.backdrop = str(still)
    plain = _panel_shot(source, (0, 0, 1920, 1080))
    plain.start, plain.end = 50, 75
    out = tmp_path / "out.mp4"
    draw([shot, plain], 1920, 1080, render.Fraction(1, 25), 75, str(out))

    def rgb(index):
        raw = subprocess.run(
            [FFMPEG, "-v", "error", "-i", str(out), "-vf",
             f"select=eq(n\\,{index}),scale=in_color_matrix=bt709,format=rgb24",
             "-frames:v", "1", "-f", "rawvideo", "-"],
            check=True, capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(1080, 1920, 3).astype(int)

    for index in (1, 48):
        image = rgb(index)
        for y, x in ((60, 960), (1060, 960), (600, 40), (600, 960), (600, 1880)):
            assert np.abs(image[y, x] - (0xC8, 0x32, 0x14)).max() < 12, (index, y, x, image[y, x])
        assert image[600, 300].max() < 30 and image[600, 1200].max() < 30
        assert image[600, 500].min() > 200 and image[600, 1420].min() > 200
    assert rgb(60)[60, 100].max() < 30


def test_the_background_stays_when_a_card_cuts_the_gallery():
    base = _panel_shot("a.mp4", (0, 0, 960, 1080))
    base.backdrop = "tausta.png"
    flat = render.flatten([base, Shot(10, 20, "", lane=3)], render.Fraction(1, 25))
    assert [s.backdrop for s in flat] == ["tausta.png", "", "tausta.png"]
    assert render.slice_shot(base, 5, 9, 0.04).backdrop == "tausta.png"
