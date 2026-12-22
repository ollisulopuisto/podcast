"""Galleria ja parit: laajan korvike kun laajaa ei ole (2026-12-21).

Etänä tallennettu jakso: kolme tiedostoa, kussakin yksi kasvo ja yksi ääni.
Laajaa ei ole, joten alku, loppu, päällekkäispuhe ja pitkän puheenvuoron
katko jäävät ilman kuvaa. Käyttäjän valinta: kaikki rinnakkain korvaa
laajan, ja kaksi ihmistä rinnakkain näkyy kun he vaihtavat vuoroja
nopeasti tai puhuvat päällekkäin.
"""

import numpy as np
from conftest import needs_ffmpeg

from autoraffkat import gallery
from autoraffkat.decide import Grid, Segment, ShotLanes, SpeakerLanes, decide
from autoraffkat.model import HOP, Globals

SECONDS = 120.0


def _lane(name, spans, n):
    on = np.zeros(n, bool)
    for a, b in spans:
        on[int(a / HOP):int(b / HOP)] = True
    return SpeakerLanes(name, np.where(on, -20.0, -60.0), on, f"cam-{name}")


def _remote(a, b, c, seconds=SECONDS, wide=False):
    n = int(seconds / HOP)
    shots = [ShotLanes(f"cam-{x}", x, (i,)) for i, x in enumerate("ABC")]
    if wide:
        shots.insert(0, ShotLanes("wide", "Wide", (0, 1, 2), context=True))
    return Grid(n, 0.0, speakers=[_lane("A", a, n), _lane("B", b, n), _lane("C", c, n)],
                shots=shots)


# Vuorot: A puhuu pitkään, sitten B, sitten C. Ei päällekkäisyyttä.
TURNS = ([(0, 40)], [(40, 80)], [(80, 120)])


def test_without_a_wide_the_gallery_and_the_pairs_are_added():
    grid = gallery.augment(_remote(*TURNS))
    keys = [s.key for s in grid.shots]
    assert gallery.GALLERY_KEY in keys
    shot = next(s for s in grid.shots if s.key == gallery.GALLERY_KEY)
    assert shot.context and shot.covers == (0, 1, 2)
    pairs = [s for s in grid.shots if s.key.startswith(gallery.PAIR_PREFIX)]
    assert sorted(s.covers for s in pairs) == [(0, 1), (0, 2), (1, 2)]
    assert not any(s.context for s in pairs)


def test_a_real_wide_is_left_alone():
    grid = _remote(*TURNS, wide=True)
    assert gallery.augment(grid) is grid


def test_two_people_get_the_gallery_and_no_pairs():
    n = int(SECONDS / HOP)
    grid = Grid(n, 0.0, speakers=[_lane("A", [(0, 60)], n), _lane("B", [(60, 120)], n)],
                shots=[ShotLanes("cam-A", "A", (0,)), ShotLanes("cam-B", "B", (1,))])
    keys = [s.key for s in gallery.augment(grid).shots]
    assert gallery.GALLERY_KEY in keys
    assert not any(k.startswith(gallery.PAIR_PREFIX) for k in keys)


def test_the_programme_opens_and_closes_on_everyone_side_by_side():
    segments = decide(gallery.augment(_remote(*TURNS)), Globals(wide_every=0)).segments
    first, last = segments[0], segments[-1]
    assert first.gallery == ("A", "B", "C") and last.gallery == ("A", "B", "C")
    # Kuvan kulma on oikea kamera, ei virtuaalinen avain: kaikki viennin
    # jälkeinen koodi lukee raita-avaimia.
    assert all(not s.angle.startswith("@") for s in segments)
    assert first.angle in {"cam-A", "cam-B", "cam-C"}
    middle = [s for s in segments if 5 < s.start < 110]
    assert all(s.gallery == () for s in middle)


def test_crosstalk_shows_the_two_who_talk():
    # B ja C puhuvat päällekkäin 50–58 s.
    grid = gallery.augment(_remote([(0, 40)], [(40, 58)], [(50, 120)]))
    segments = decide(grid, Globals(wide_every=0, overlap_rule="wide")).segments
    at = next(s for s in segments if s.start <= 54 < s.end)
    # C puhuu eniten eli istuu keskellä (A, C, B): pari pitää saman järjestyksen.
    assert at.gallery == ("C", "B")


def test_a_quick_back_and_forth_is_one_pair_shot():
    # A ja B vaihtavat vuoroa kolmen sekunnin välein 30–60 s.
    a = [(0, 30)] + [(t, t + 3) for t in range(30, 60, 6)]
    b = [(t, t + 3) for t in range(33, 60, 6)]
    grid = gallery.augment(_remote(a, b, [(60, 120)]))
    segments = decide(grid, Globals(wide_every=0, min_shot=1.4)).segments
    at = next(s for s in segments if s.start <= 45 < s.end)
    assert at.gallery == ("A", "B")
    assert at.start <= 34 and at.end >= 57   # L-leikkaus siirtää rajaa
    # Pitkä yksinpuhe ei ole vaihtoa.
    assert next(s for s in segments if s.start <= 15 < s.end).gallery == ()


def test_the_preview_legend_still_names_the_gallery():
    grid = gallery.augment(_remote(*TURNS))
    decision = decide(grid, Globals(wide_every=0))
    index = [s.key for s in grid.shots].index(gallery.GALLERY_KEY)
    assert decision.chosen[int(1 / HOP)] == index


def test_a_long_monologue_breaks_to_the_gallery():
    segments = decide(gallery.augment(_remote(*TURNS)),
                      Globals(wide_every=10, wide_hold=2, min_shot=1)).segments
    inside = [s for s in segments if 5 < s.start < 35]
    assert any(s.gallery == ("A", "B", "C") for s in inside)


def test_resolving_keeps_the_seams_and_labels():
    grid = gallery.augment(_remote(*TURNS))
    segs = [Segment(gallery.GALLERY_KEY, "A & B & C", 0, 5), Segment("cam-A", "A", 5, 40)]
    out = gallery.resolve(segs, grid)
    assert [(s.start, s.end) for s in out] == [(0, 5), (5, 40)]
    assert out[0].gallery == ("B", "A", "C") and out[0].label == "A & B & C"


def test_the_one_with_most_screen_time_sits_in_the_middle():
    """Leikkaus keskitetystä lähikuvasta galleriaan ei siirrä katsetta, kun
    sama ihminen on molemmissa keskellä. Paikat ovat samat koko jakson."""
    grid = gallery.augment(_remote([(0, 20)], [(20, 40)], [(40, 120)]))
    segments = decide(grid, Globals(wide_every=0)).segments
    shown = {s.gallery for s in segments if s.gallery}
    assert shown == {("A", "C", "B")}
    everyone = next(s for s in segments if s.gallery)
    assert everyone.angle == "cam-A"   # kulma on yhä ensimmäinen paneeli


def test_two_and_four_people_keep_their_order():
    n = int(SECONDS / HOP)
    for names in ("AB", "ABCD"):
        speakers = [_lane(x, [(0, 60)] if x == "B" else [], n) for x in names]
        grid = gallery.augment(Grid(n, 0.0, speakers=speakers, shots=[
            ShotLanes(f"cam-{x}", x, (i,)) for i, x in enumerate(names)]))
        out = gallery.resolve([Segment(gallery.GALLERY_KEY, "", 0, 5),
                               Segment("cam-B", "B", 5, 60)], grid)
        assert out[0].gallery == tuple(names)


# ------------------------------------------------------------------ paneelit


def test_panels_split_the_screen_by_orientation():
    from autoraffkat import layout

    def boxes(count, w, h):
        return [(p.x, p.y, p.w, p.h) for p in layout.gallery_panels(count, w, h)]

    # 16:9: rinnakkain sarakkeina, koko korkeus.
    assert boxes(2, 1920, 1080) == [(0, 0, 960, 1080), (960, 0, 960, 1080)]
    assert boxes(3, 1920, 1080) == [(0, 0, 640, 1080), (640, 0, 640, 1080),
                                    (1280, 0, 640, 1080)]
    # Pysty: päällekkäin riveinä, koko leveys.
    assert boxes(3, 1080, 1920) == [(0, 0, 1080, 640), (0, 640, 1080, 640),
                                    (0, 1280, 1080, 640)]
    # Neljä on 2 × 2 kummassakin.
    assert boxes(4, 1920, 1080) == [(0, 0, 960, 540), (960, 0, 960, 540),
                                    (0, 540, 960, 540), (960, 540, 960, 540)]


def test_panels_on_a_background_leave_margins_and_room_for_the_title():
    from autoraffkat import layout

    for w, h in ((1920, 1080), (1080, 1920), (3840, 2160)):
        for count in (2, 3, 4):
            for title in (True, False):
                panels = layout.stage_panels(count, w, h, title)
                assert len(panels) == count
                for p in panels:
                    assert p.x > 0 and p.y > 0
                    assert p.x + p.w < w and p.y + p.h < h
                    assert not (p.x % 2 or p.y % 2 or p.w % 2 or p.h % 2)
                for i, a in enumerate(panels):
                    for b in panels[i + 1:]:
                        assert (a.x + a.w < b.x or a.y + a.h < b.y
                                or b.x + b.w < a.x), (count, w, h)
                # Vasen ja oikea reuna yhtä leveät: keskimmäinen on keskellä.
                left = min(p.x for p in panels)
                right = w - max(p.x + p.w for p in panels)
                assert abs(left - right) <= 2
                assert (min(p.y for p in panels) >= 0.15 * h) is title
    three = layout.stage_panels(3, 1920, 1080)
    assert abs(three[1].centre[0] - 960) <= 1


# ------------------------------------------------------------------ vienti


def _gallery_export(fixture_dir, settings=None, stage=None):
    from fractions import Fraction

    from test_write import _roles_for, _StubReframer

    from autoraffkat.finalcut.read import read_fcpxml
    from autoraffkat.finalcut.write import build_multicam_fcpxml

    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    both = ("Host", "Guest")
    xml = build_multicam_fcpxml(
        tl,
        [Segment("CLOSE_A", "Host & Guest", 0.0, 6.0, gallery=both),
         Segment("CLOSE_B", "Guest", 6.0, 30.0),
         Segment("CLOSE_A", "Host & Guest", 30.0, 36.0, gallery=both)],
        [("host Track1", "Host"), ("guest Track2", "Guest")],
        Fraction(0), Fraction(36), "Galleriatesti",
        source="multicam.fcpxml", roles=_roles_for(tl), settings=settings,
        reframer=_StubReframer(scale=1.0, pos_x=0.0), stage=stage,
    )
    return tl, xml


def _flat_export(fixture_dir, stage, dialect="fcp", shots=None):
    from fractions import Fraction

    from autoraffkat.finalcut.read import read_fcpxml
    from autoraffkat.finalcut.write import build_fcpxml

    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    both = ("Host", "Guest")
    return build_fcpxml(
        {m.key: m for m in tl.media},
        [Segment("CLOSE_A.mp4", "Host & Guest", 0.0, 6.0, gallery=both),
         Segment("CLOSE_B.mp4", "Guest", 6.0, 20.0)],
        [("MIC_A.wav", "Host"), ("MIC_B.wav", "Guest")],
        tl.frame_duration, Fraction(0), Fraction(20), "Tausta", dialect=dialect,
        gallery_keys={"Host": "CLOSE_A.mp4", "Guest": "CLOSE_B.mp4"},
        stage=stage, shots=shots)


def _video_source(clip):
    return next(s for s in clip.findall("mc-source") if s.get("srcEnable") != "audio")


def test_a_gallery_exports_one_panel_per_person_side_by_side(fixture_dir):
    from xml.etree import ElementTree as ET

    from autoraffkat.timeline import parse_time

    tl, xml = _gallery_export(fixture_dir)
    root = ET.fromstring(xml)
    spine = [c for c in root.find(".//project/sequence/spine") if c.tag == "mc-clip"]
    first = spine[0]
    # Ensimmäinen ihminen spinellä vasemmassa paneelissa: natiivikoko,
    # peittävä skaala max(960/1920, 1080/1080) = 1, keskipiste 480 px
    # vasemmalla = −44,44 % projektin korkeudesta.
    source = _video_source(first)
    assert source.find("adjust-conform").get("type") == "none"
    px, py = (float(v) for v in source.find("adjust-transform").get("position").split())
    assert abs(px - (-480 / 10.8)) < 0.01 and abs(py) < 0.01
    # Toinen ihminen lanella 1: paneelinkokoinen yhdistelmä (rajaa
    # naapurin päältä), oikealle ankkuroituna, oma kulmansa.
    refs = [c for c in first.findall("ref-clip") if c.get("lane") == "1"]
    assert len(refs) == 1
    ax, _ay = (float(v) for v in refs[0].find("adjust-transform").get("position").split())
    assert abs(ax - 480 / 10.8) < 0.01
    media = root.find(f".//resources/media[@id='{refs[0].get('ref')}']")
    fmt = root.find(f".//resources/format[@id='{media.find('sequence').get('format')}']")
    assert (fmt.get("width"), fmt.get("height")) == ("960", "1080")
    guest = {t.key: t for t in tl.tracks}["CLOSE_B"].angle_ids
    inner = media.find(".//mc-source")
    assert inner.get("angleID") in guest and inner.get("srcEnable") == "video"
    # Galleria kestää tasan oman jaksonsa.
    assert abs(float(parse_time(refs[0].get("duration"))) - 6.0) < 0.05
    # Välissä tavallinen koko ruudun kuva ilman paneelilanea.
    middle = next(c for c in spine if 6 <= float(parse_time(c.get("offset"))) < 30)
    assert not middle.findall("ref-clip")


def test_a_vertical_gallery_stacks_the_people(fixture_dir):
    from xml.etree import ElementTree as ET

    from test_write import _layout_settings

    _, xml = _gallery_export(fixture_dir, settings=_layout_settings("wide_pair"))
    root = ET.fromstring(xml)
    first = next(c for c in root.find(".//project/sequence/spine") if c.tag == "mc-clip")
    # Kaksi riviä 1080×960: ylempi keskipiste 480 px keskeltä ylös = +25 %.
    _px, py = (float(v) for v in _video_source(first).find(
        "adjust-transform").get("position").split())
    assert abs(py - 25.0) < 0.01
    ref = next(c for c in first.findall("ref-clip") if c.get("lane") == "1")
    _ax, ay = (float(v) for v in ref.find("adjust-transform").get("position").split())
    assert abs(ay - (-25.0)) < 0.01


def test_a_flat_project_gets_the_gallery_too(fixture_dir):
    """Tuo media -toiminto kirjoittaa littanan projektin (klipit laneilla), ei
    monikameraa, joten etätallenteen galleria kulkee littanan viennin kautta."""
    from fractions import Fraction
    from xml.etree import ElementTree as ET

    from autoraffkat.finalcut.read import read_fcpxml
    from autoraffkat.finalcut.write import build_fcpxml

    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    by_key = {m.key: m for m in tl.media}
    both = ("Host", "Guest")
    xml = build_fcpxml(
        by_key,
        [Segment("CLOSE_A.mp4", "Host & Guest", 0.0, 6.0, gallery=both),
         Segment("CLOSE_B.mp4", "Guest", 6.0, 20.0)],
        [("MIC_A.wav", "Host"), ("MIC_B.wav", "Guest")],
        tl.frame_duration, Fraction(0), Fraction(20), "Galleria",
        gallery_keys={"Host": "CLOSE_A.mp4", "Guest": "CLOSE_B.mp4"},
    )
    root = ET.fromstring(xml)
    spine = root.find(".//project/sequence/spine")
    first, second = list(spine)[:2]
    assert first.find("adjust-conform").get("type") == "none"
    px, _py = (float(v) for v in first.find("adjust-transform").get("position").split())
    assert abs(px - (-480 / 10.8)) < 0.01
    ref = next(c for c in first.findall("ref-clip") if c.get("lane") == "1")
    media = root.find(f".//resources/media[@id='{ref.get('ref')}']")
    inner = media.find("sequence/spine")[0]
    asset = root.find(f".//resources/asset[@id='{inner.get('ref')}']")
    assert "CLOSE_B" in asset.get("name", "") + asset.findtext("media-rep", "") + str(
        [m.get("src") for m in asset.iter("media-rep")])
    # Galleriaa seuraava saman kameran kuva ei sulaudu siihen.
    assert second.find("ref-clip") is None


def test_both_gallery_exports_pass_final_cuts_own_dtd(fixture_dir, validate_fcpxml):
    """Final Cut hylkää koko tuonnin väärästä järjestyksestä; oma lukija ei.
    Ohitetaan koneella jolla Final Cutia ei ole (DTD on sen sisällä)."""
    from test_write import _layout_settings

    for settings in (None, _layout_settings("wide_pair")):
        _, xml = _gallery_export(fixture_dir, settings=settings)
        validate_fcpxml(xml, "gallery-multicam.fcpxml")
        _, xml = _gallery_export(fixture_dir, settings=settings, stage=_stage())
        validate_fcpxml(xml, "stage-multicam.fcpxml")
    validate_fcpxml(_flat_export(fixture_dir, _stage()), "stage-flat.fcpxml")


def _stage(title=True):
    from autoraffkat.layout import Stage

    return Stage("/kuvat/jakso 12.png", 1920, 1080, title)


def test_a_background_puts_the_whole_gallery_in_one_compound(fixture_dir):
    """Tausta ja kaikki paneelit yhtenä yhdistelmänä lanella 1. Spinen kuva
    vuotaisi paneelistaan taustan päälle, joten se jää tavalliseksi kuvaksi
    taustan alle; lanet 2–4 jäävät reaktioille, korteille ja inserteille."""
    from xml.etree import ElementTree as ET

    from autoraffkat import layout

    exports = (_gallery_export(fixture_dir, stage=_stage())[1],
               _flat_export(fixture_dir, _stage()))
    want = [layout.panel_anchor(p, 1920, 1080) for p in layout.stage_panels(2, 1920, 1080)]
    for xml in exports:
        root = ET.fromstring(xml)
        ids = [e.get("id") for e in root.find("resources")]
        assert len(ids) == len(set(ids))
        first, second = list(root.find(".//project/sequence/spine"))[:2]
        refs = [c for c in first.findall("ref-clip") if c.get("lane") == "1"]
        assert len(refs) == 1 and refs[0].get("duration") == first.get("duration")
        assert refs[0].get("offset") == first.get("start")
        stage = root.find(f".//resources/media[@id='{refs[0].get('ref')}']/sequence")
        still, = list(stage.find("spine"))
        assert still.tag == "video" and still.get("duration") == first.get("duration")
        asset = root.find(f".//resources/asset[@id='{still.get('ref')}']")
        assert "jakso%2012.png" in ET.tostring(asset, encoding="unicode")
        assert still.find("adjust-conform").get("type") == "fill"
        panels = still.findall("ref-clip")
        assert [p.get("lane") for p in panels] == ["1", "2"]
        for panel, (x, y) in zip(panels, want, strict=True):
            px, py = map(float, panel.find("adjust-transform").get("position").split())
            assert abs(px - x) < 0.01 and abs(py - y) < 0.01
            assert root.find(f".//resources/media[@id='{panel.get('ref')}']") is not None
        # Kuva asetettu kerran resursseihin, ja lähikuva on ilman taustaa.
        assert xml.count("jakso%2012.png") == 1
        assert second.find("ref-clip") is None


def test_the_background_for_resolve_uses_its_own_asset_form(fixture_dir):
    from xml.etree import ElementTree as ET

    root = ET.fromstring(_flat_export(fixture_dir, _stage(), dialect="resolve"))
    asset = next(a for a in root.iter("asset") if "jakso" in (a.get("src") or ""))
    assert asset.find("media-rep") is None


def test_the_renderer_gets_the_background_and_every_panel(fixture_dir):
    from autoraffkat import layout

    shots = []
    _flat_export(fixture_dir, _stage(), shots=shots)
    first, second = shots[:2]
    want = [(p.x, p.y, p.w, p.h) for p in layout.stage_panels(2, 1920, 1080)]
    assert first.backdrop == "/kuvat/jakso 12.png"
    assert [first.panel, *(x.panel for x in first.extras)] == want
    assert second.backdrop == "" and second.panel is None


def test_the_background_is_saved_with_the_episode():
    from autoraffkat.package import PackageSettings

    pk = PackageSettings()
    pk.stage.path, pk.stage.vertical_path, pk.stage.title_room = "a.png", "b.png", False
    again = PackageSettings.from_json(pk.to_json())
    assert again.stage == pk.stage
    assert PackageSettings.from_json({"intro": {}}).stage.path == ""


@needs_ffmpeg
def test_a_picture_that_cannot_be_a_background_says_why(tmp_path):
    import subprocess

    from autoraffkat import stage

    def image(name, source, *extra):
        path = tmp_path / name
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", source,
                        "-frames:v", "1", *extra, str(path)], check=True)
        return str(path)

    good = image("tausta.png", "color=red:s=640x360")
    found, problem = stage.load(good, True)
    assert problem == "" and (found.width, found.height) == (640, 360)
    # Alfakanava joka on täysin peittävä kelpaa (Canva ja moni muu vie näin).
    opaque = image("alfa.png", "color=red:s=640x360", "-pix_fmt", "rgba")
    assert stage.load(opaque, True)[1] == ""
    clear = image("reikä.png", "color=red@0.3:s=640x360,format=rgba")
    assert stage.load(clear, True) == (None, "transparent")
    movie = image("video.mp4", "color=red:s=640x360", "-pix_fmt", "yuv420p")
    assert stage.load(movie, True) == (None, "format")
    assert stage.load(str(tmp_path / "puuttuu.png"), True) == (None, "missing")
