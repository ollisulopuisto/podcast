"""Galleria ja parit: laajan korvike kun laajaa ei ole (2026-12-21).

Etänä tallennettu jakso: kolme tiedostoa, kussakin yksi kasvo ja yksi ääni.
Laajaa ei ole, joten alku, loppu, päällekkäispuhe ja pitkän puheenvuoron
katko jäävät ilman kuvaa. Käyttäjän valinta: kaikki rinnakkain korvaa
laajan, ja kaksi ihmistä rinnakkain näkyy kun he vaihtavat vuoroja
nopeasti tai puhuvat päällekkäin.
"""

import numpy as np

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
    assert at.gallery == ("B", "C")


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
    assert out[0].gallery == ("A", "B", "C") and out[0].label == "A & B & C"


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


# ------------------------------------------------------------------ vienti


def _gallery_export(fixture_dir, settings=None):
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
        reframer=_StubReframer(scale=1.0, pos_x=0.0),
    )
    return tl, xml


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
