"""Trailerin pilkkominen ja kohteen paikka: puhtaat osat ja ffmpeg-ajot."""

import subprocess

import numpy as np
import pytest
from conftest import needs_ffmpeg

from autoraffkat import trailer


def test_cut_points_apply_threshold_and_minimum_length():
    table = {"times": np.array([1.0, 1.4, 3.0, 9.8], dtype=np.float32),
             "score": np.array([0.5, 0.9, 0.2, 0.8], dtype=np.float32)}
    # 3.0 jää kynnyksen alle, 9.8 on liian lähellä loppua, ja parista 1.0/1.4
    # jää vahvempi 1.4
    assert trailer.cut_points(table, 0.3, 1.0, 10.0) == [pytest.approx(1.4)]


def test_cut_points_keep_the_stronger_cut_of_a_close_pair():
    table = {"times": np.array([2.0, 2.4], dtype=np.float32),
             "score": np.array([0.4, 0.9], dtype=np.float32)}
    assert trailer.cut_points(table, 0.3, 1.0, 10.0) == [pytest.approx(2.4)]


def test_pieces_cover_the_whole_duration_without_gaps():
    got = trailer.pieces([2.0, 5.0], 8.0)
    assert got == [(0.0, 2.0), (2.0, 5.0), (5.0, 8.0)]
    assert trailer.pieces([], 8.0) == [(0.0, 8.0)]


def test_fixed_pieces_leave_no_short_tail():
    got = trailer.fixed_pieces(10.0, 4.0)
    assert got[0] == (0.0, 4.0)
    assert got[-1][1] == 10.0
    assert all(b - a >= 2.0 for a, b in got)


def test_spectral_saliency_finds_a_lone_bright_blob():
    img = np.zeros((72, 128), dtype=np.float32)
    img[26:46, 96:112] = 255.0  # kohde oikealla, x ~ 0.81
    x, y = trailer.subject_of(img)
    assert x == pytest.approx(0.81, abs=0.12)
    assert y == pytest.approx(0.5, abs=0.2)


def test_subject_x_is_the_median_of_the_samples_inside_a_piece():
    table = {"times": np.array([0.0, 0.5, 1.0, 1.5, 3.0], dtype=np.float32),
             "x": np.array([0.2, 0.3, 0.9, 0.3, 0.7], dtype=np.float32),
             "y": np.full(5, 0.5, dtype=np.float32)}
    assert trailer.piece_x(table, 0.0, 2.0) == pytest.approx(0.3)
    # Ei näytteitä: ei arvausta, vaan keskitys
    assert trailer.piece_x(table, 10.0, 11.0) == 0.5


def test_window_is_the_panel_aspect_and_stays_inside_the_source():
    # 16:9-lähde, puolikaspaneeli 1080x960: leveys = korkeus * 9/8
    wx, wy, ww, wh = trailer.window(1920, 1080, 1080, 960, 0.5)
    assert (wy, wh) == (0, 1080)
    assert ww == pytest.approx(1080 * 1080 / 960)
    assert wx == pytest.approx((1920 - ww) / 2)
    # kohde reunassa: ikkuna ei lähde lähteen ulkopuolelle
    wx, _, ww, _ = trailer.window(1920, 1080, 1080, 960, 0.99)
    assert wx + ww == pytest.approx(1920)
    wx, _, _, _ = trailer.window(1920, 1080, 1080, 960, 0.0)
    assert wx == 0


def test_window_for_the_full_lane_of_a_cinemascope_source_is_a_narrow_crop():
    _, _, ww, wh = trailer.window(2560, 1072, 1080, 1920, 0.5)
    assert wh == 1072
    assert ww == pytest.approx(1072 * 1080 / 1920)
    assert ww / 2560 < 0.25


def _synthetic(path, size="320x180"):
    """Kolme kohtausta, valkoinen laatikko eri kohdassa: vasen, keski, oikea."""
    w = int(size.split("x")[0])
    scenes = []
    for color, bx in (("black", 20), ("0x707070", w // 2 - 20), ("black", w - 60)):
        scenes.append(
            f"color=c={color}:s={size}:d=2:r=25,"
            f"drawbox=x={bx}:y=60:w=40:h=40:c=white:t=fill")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
    for s in scenes:
        cmd += ["-f", "lavfi", "-i", s]
    cmd += ["-filter_complex", "[0][1][2]concat=n=3:v=1:a=0[v]", "-map", "[v]",
            "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)
    return str(path)


@needs_ffmpeg
def test_scene_table_finds_the_two_hard_cuts(tmp_path):
    path = _synthetic(tmp_path / "t.mp4")
    table = trailer.scene_table(path)
    cuts = trailer.cut_points(table, trailer.SCENE_DEFAULT, 1.0, 6.0)
    assert len(cuts) == 2
    assert cuts[0] == pytest.approx(2.0, abs=0.1)
    assert cuts[1] == pytest.approx(4.0, abs=0.1)


@needs_ffmpeg
def test_saliency_table_follows_the_box_from_left_to_right(tmp_path):
    path = _synthetic(tmp_path / "t.mp4")
    table = trailer.saliency_table(path)
    xs = [trailer.piece_x(table, a, b) for a, b in [(0.0, 2.0), (2.0, 4.0), (4.0, 6.0)]]
    assert xs[0] < 0.35 < 0.4 < xs[1] < 0.6 < 0.65 < xs[2]


def test_a_cut_too_close_to_the_end_does_not_displace_a_usable_one():
    table = {"times": np.array([8.4, 9.2]), "score": np.array([0.5, 0.9])}
    assert trailer.cut_points(table, 0.3, 1.0, 10.0) == [8.4]


@needs_ffmpeg
def test_scene_and_subject_tables_are_found_separately_when_the_media_is_gone(
        tmp_path, monkeypatch):
    from autoraffkat.video import measure
    monkeypatch.setattr(measure, "cache_dir", lambda: tmp_path / "cache")
    (tmp_path / "cache").mkdir()
    path = _synthetic(tmp_path / "t.mp4")
    trailer.scene_table(path)
    trailer.saliency_table(path)
    import os
    os.remove(path)
    assert "score" in trailer.scene_table(path)
    assert "x" in trailer.saliency_table(path)


@needs_ffmpeg
def test_subject_samples_keep_the_time_of_a_video_that_starts_late(tmp_path):
    src = _synthetic(tmp_path / "t.mp4")
    late = str(tmp_path / "late.mkv")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", src, "-f", "lavfi", "-i",
         "sine=d=8", "-vf", "setpts=PTS+2/TB", "-c:v", "libx264", "-c:a", "aac",
         late], check=True)
    table = trailer.saliency_table(late)
    assert float(table["times"][0]) == pytest.approx(2.0, abs=0.3)


@needs_ffmpeg
def test_offline_tables_found_through_an_old_untagged_index_row(tmp_path, monkeypatch):
    import json
    import os

    from autoraffkat.video import measure
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setattr(measure, "cache_dir", lambda: cache)
    path = _synthetic(tmp_path / "t.mp4")
    trailer.scene_table(path)
    trailer.saliency_table(path)
    index = json.loads((cache / measure.INDEX_NAME).read_text("utf-8"))
    tagged = {k: v for k, v in index.items() if "@" in k}
    assert len(tagged) == 2
    plain = measure._index_name(path)
    # vanha rivi: sama polku ilman lajitunnistetta, osoittaa kohtaustauluun
    scenes_key = next(v for k, v in tagged.items() if "scenes" in k)
    subject_key = next(v for k, v in tagged.items() if "subject" in k)
    (cache / measure.INDEX_NAME).write_text(json.dumps({plain: scenes_key}), "utf-8")
    os.remove(path)
    assert "score" in trailer.scene_table(path)
    # sama vanha rivi ei kelpaa kohdetaulun tilalle: sarakkeet eivät täsmää
    (cache / measure.INDEX_NAME).write_text(json.dumps({plain: scenes_key}), "utf-8")
    with pytest.raises((OSError, trailer.TrailerError)):
        trailer.saliency_table(path)
    # kohdetaulu ilman aikaleimamerkkiä (vanha versio) ei kelpaa myöskään
    old = np.load(cache / f"{subject_key}.npz")
    np.savez(cache / "old.npz", times=old["times"], x=old["x"], y=old["y"])
    (cache / measure.INDEX_NAME).write_text(json.dumps({plain: "old"}), "utf-8")
    with pytest.raises((OSError, trailer.TrailerError)):
        trailer.saliency_table(path)


def test_window_stays_inside_the_picture_area_of_a_letterboxed_source():
    area = (0, 140, 1920, 800)
    wx, wy, ww, wh = trailer.window(1920, 1080, 1080, 1920, 0.5, area=area)
    assert (wy, wh) == (140, 800)
    assert ww == pytest.approx(800 * 1080 / 1920)
    assert wx == pytest.approx((1920 - ww) / 2)
    # pillarbox: kohde reunalla, ikkuna pysyy kuva-alan sisällä
    side = (240, 0, 1440, 1080)
    wx, _, ww, _ = trailer.window(1920, 1080, 1080, 960, 0.99, area=side)
    assert wx + ww == pytest.approx(240 + 1440)
    wx, _, _, _ = trailer.window(1920, 1080, 1080, 960, 0.0, area=side)
    assert wx == 240


def test_cropdetect_output_gives_the_union_of_the_picture():
    log = "\n".join([
        "[Parsed_cropdetect_1 @ 0x1] x1:0 x2:1919 y1:140 y2:939 w:1920 h:800 x:0 y:140 "
        "pts:1 t:0.5 limit:0.094 crop=1920:800:0:140",
        "[Parsed_cropdetect_1 @ 0x1] x1:0 x2:1919 y1:138 y2:941 w:1920 h:800 x:0 y:140 "
        "pts:2 t:1.0 limit:0.094 crop=1920:800:0:140",
    ])
    assert trailer.picture_area(log, 1920, 1080) == (0, 140, 1920, 800)
    # ohuet reunat (alle 2 %) eivät ole palkkeja: koko ruutu
    thin = log.replace("crop=1920:800:0:140", "crop=1920:1072:0:4")
    assert trailer.picture_area(thin, 1920, 1080) is None
    assert trailer.picture_area("", 1920, 1080) is None


@needs_ffmpeg
def test_a_letterboxed_video_is_measured_with_its_picture_area(tmp_path):
    path = tmp_path / "lb.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
        "testsrc2=s=320x134:d=3:r=25,pad=320:180:0:23:black",
        "-pix_fmt", "yuv420p", str(path)], check=True)
    area = trailer.active_area(str(path))
    assert area is not None
    x, y, w, h = area
    assert (x, w) == (0, 320)
    assert y == pytest.approx(23, abs=2) and h == pytest.approx(134, abs=4)


def _areas(boxes, step=0.5):
    """Mittaustaulu, jossa näytteitä puolen sekunnin välein."""
    return {"times": np.arange(len(boxes)) * step, "boxes": np.array(boxes, dtype=np.int32)}


FULL_BOX, BAR_BOX, NONE_BOX = (0, 0, 1920, 1080), (0, 140, 1920, 800), (0, 0, 0, 0)


def test_each_piece_gets_its_own_picture_area():
    """Traileri jossa vain osa kuvista on palkeissa: koko tiedoston yhdiste
    on koko ruutu, ja palkit jäivät näkyviin palkillisiin paloihin."""
    table = _areas([FULL_BOX] * 8 + [BAR_BOX] * 8)
    assert trailer.piece_area(table, 0.0, 4.0, 1920, 1080, None) is None
    assert trailer.piece_area(table, 4.0, 8.0, 1920, 1080, None) == BAR_BOX


def test_a_dark_shot_is_not_taken_for_bars():
    """Pimeän kuvan tunnistus elää sisällön mukana: silloin tiedoston oma ala."""
    lopsided = _areas([(300, 200, 900, 500)] * 8)
    assert trailer.piece_area(lopsided, 0.0, 4.0, 1920, 1080, BAR_BOX) == BAR_BOX
    # Symmetrinen yhdiste, mutta yksikään ruutu ei ole sen kokoinen.
    wobbling = _areas([(0, 140, 1920, 300), (0, 640, 1920, 300)] * 4)
    assert trailer.piece_area(wobbling, 0.0, 4.0, 1920, 1080, None) is None
    # Mustat ruudut eivät kerro mitään, eikä yksi näyte riitä.
    assert trailer.piece_area(_areas([NONE_BOX] * 8), 0.0, 4.0, 1920, 1080, BAR_BOX) == BAR_BOX
    assert trailer.piece_area(_areas([BAR_BOX]), 0.0, 0.4, 1920, 1080, None) is None


@needs_ffmpeg
def test_a_mixed_trailer_is_measured_piece_by_piece(tmp_path):
    path = tmp_path / "mixed.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=s=320x180:d=4:r=25",
        "-f", "lavfi", "-i", "testsrc2=s=320x134:d=4:r=25,pad=320:180:0:23:black",
        "-filter_complex", "[0][1]concat=n=2:v=1", "-pix_fmt", "yuv420p", str(path)],
        check=True)
    assert trailer.active_area(str(path)) is None
    first, second = trailer.piece_areas(str(path), [(0.0, 4.0), (4.0, 8.0)])
    assert first is None
    x, y, w, h = second
    assert (x, w) == (0, 320)
    assert y == pytest.approx(23, abs=2) and h == pytest.approx(134, abs=4)
