"""Insertit FCPXML:ssä: lane 4, vain kuva, isännän paikallinen aika, häivytys."""

from fractions import Fraction
from xml.etree import ElementTree as ET

from conftest import needs_dtd

from autoraffkat.finalcut.read import read_fcpxml
from autoraffkat.finalcut.write import build_multicam_fcpxml
from autoraffkat.model import Segment
from autoraffkat.overlays import KIND_IMAGE, KIND_VIDEO, Placement
from autoraffkat.timeline import parse_time

SEGMENTS = [
    Segment("WIDE", "Laaja", 0.0, 4.0),
    Segment("CLOSE_A", "Host", 4.0, 12.0),
    Segment("CLOSE_B", "Guest", 12.0, 30.0),
    Segment("WIDE", "Laaja", 30.0, 36.0),
]


def _build(fixture_dir, inserts=None, settings=None):
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    kwargs = {} if inserts is None else {"inserts": inserts}
    xml = build_multicam_fcpxml(
        tl, SEGMENTS, [("host Track1", "Host"), ("guest Track2", "Guest")],
        Fraction(0), Fraction(36), "Monikameratesti", settings=settings,
        source="multicam.fcpxml", **kwargs)
    return tl, xml


def _image(start, end, **kw):
    return Placement(id=kw.pop("id", "i1"), kind=KIND_IMAGE, path="/tmp/kuva.png",
                     start=start, end=end, width=1920, height=1080, **kw)


def _lane4(xml, root=None):
    root = ET.fromstring(xml) if root is None else root
    return [e for e in root.iter() if e.get("lane") == "4"]


def test_without_inserts_the_output_is_unchanged(fixture_dir):
    _, plain = _build(fixture_dir)
    _, empty = _build(fixture_dir, inserts=[])
    assert plain == empty
    assert not _lane4(plain)


def test_an_image_insert_is_a_lane_4_connected_clip_in_the_hosts_local_time(fixture_dir):
    # 125-175 = 5.0-7.0 s, inside the Host shot that starts at 4 s.
    _, xml = _build(fixture_dir, [_image(125, 175)])
    root = ET.fromstring(xml)
    (clip,) = _lane4(xml, root)
    host = next(m for m in root.findall(".//spine/mc-clip") if clip in list(m))
    assert parse_time(host.get("offset")) == 4
    assert parse_time(clip.get("offset")) == parse_time(host.get("start")) + 1
    assert parse_time(clip.get("duration")) == 2
    assert parse_time(clip.get("start")) == 0
    assert clip.tag == "video"  # a still, as Final Cut writes one


def test_a_video_insert_is_video_only(fixture_dir):
    ins = Placement(id="v", kind=KIND_VIDEO, path="/tmp/b-roll.mov", start=125, end=175,
                    width=1920, height=1080, source_seconds=9.0)
    _, xml = _build(fixture_dir, [ins])
    (clip,) = _lane4(xml)
    assert clip.tag == "asset-clip"
    assert clip.get("srcEnable") == "video"


def test_the_insert_asset_points_at_its_file_and_the_clip_at_the_asset(fixture_dir):
    _, xml = _build(fixture_dir, [_image(125, 175)])
    root = ET.fromstring(xml)
    (clip,) = _lane4(xml, root)
    asset = next(a for a in root.iter("asset") if a.get("id") == clip.get("ref"))
    assert asset.find("media-rep").get("src").endswith("/tmp/kuva.png")
    assert asset.get("hasVideo") == "1"
    assert asset.get("hasAudio") is None


def test_two_inserts_both_use_lane_4(fixture_dir):
    _, xml = _build(fixture_dir, [_image(125, 175), _image(300, 350, id="i2")])
    assert [e.get("lane") for e in _lane4(xml)] == ["4", "4"]


def test_fades_are_opacity_keyframes_inside_the_clip(fixture_dir):
    _, xml = _build(fixture_dir, [_image(125, 175, fade_in=10, fade_out=8)])
    (clip,) = _lane4(xml)
    keys = [(parse_time(k.get("time")), float(k.get("value")))
            for k in clip.findall("adjust-blend/param/keyframeAnimation/keyframe")]
    assert keys == [(0, 0.0), (Fraction(10, 25), 1.0), (Fraction(42, 25), 1.0), (2, 0.0)]


def test_a_hard_cut_insert_has_no_opacity_element(fixture_dir):
    _, xml = _build(fixture_dir, [_image(125, 175)])
    (clip,) = _lane4(xml)
    assert clip.find("adjust-blend") is None


def test_an_insert_past_the_end_of_the_programme_is_dropped(fixture_dir):
    _, xml = _build(fixture_dir, [_image(5000, 5050)])
    assert not _lane4(xml)


def test_the_output_still_reads_back(fixture_dir, tmp_path):
    _, xml = _build(fixture_dir, [_image(125, 175, fade_in=10)])
    path = tmp_path / "ulos.fcpxml"
    path.write_text(xml, encoding="utf-8")
    assert read_fcpxml(str(path)).multicams


@needs_dtd
def test_the_output_validates_against_the_final_cut_dtd(fixture_dir, validate_fcpxml):
    _, xml = _build(fixture_dir, [_image(125, 175, fade_in=10, fade_out=8)])
    validate_fcpxml(xml)


def test_compound_audio_keeps_inserts_out_of_the_audio_copy(fixture_dir):
    from autoraffkat.project import ProjectSettings

    settings = ProjectSettings()
    settings.globals.compound_audio = True
    _, xml = _build(fixture_dir, [_image(125, 175)], settings=settings)
    root = ET.fromstring(xml)
    outside = [e for e in _lane4(xml, root)
               if e in list(root.find(".//project/sequence/spine/mc-clip[@name='Host 02']"))]
    assert len(outside) == 1
    for media in root.iter("media"):
        assert not _lane4(xml, media), "the video-only insert leaked into the audio copy"
