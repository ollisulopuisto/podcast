"""Päällekuvat renderöinnissä: jako paloihin, ohitus ``flatten``in ohi, ffmpeg-polku."""

import inspect
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from conftest import needs_ffmpeg

from autoraffkat import render
from autoraffkat.render import Overlay, Shot

FFMPEG = "ffmpeg"
FD = Fraction(1, 25)
W, H = 640, 360


# --- Puhdas jako -------------------------------------------------------------


def test_overlay_splits_the_base_shot_at_its_edges_and_advances_the_file_offset():
    shot = Shot(0, 100, "a.mp4", 10.0, W, H)
    ov = Overlay(20, 50, "x.png", True)
    pieces = render.split_for_overlays([shot], [ov], FD)
    assert [(p.start, p.end, o) for p, o in pieces] == [
        (0, 20, None),
        (20, 50, ov),
        (50, 100, None),
    ]
    assert [p.file_start for p, _ in pieces] == pytest.approx([10.0, 10.8, 12.0])


def test_overlay_spanning_two_shots_covers_both_and_leaves_the_rest_alone():
    shots = [Shot(0, 25, "a.mp4", 0.0, W, H), Shot(25, 50, "b.mp4", 0.0, W, H)]
    ov = Overlay(15, 35, "x.png", True)
    pieces = render.split_for_overlays(shots, [ov], FD)
    covered = [(p.path, p.start, p.end) for p, o in pieces if o is ov]
    assert covered == [("a.mp4", 15, 25), ("b.mp4", 25, 35)]


def test_without_overlays_the_shots_pass_through_unchanged():
    shots = [Shot(0, 25, "a.mp4", 0.0, W, H)]
    assert render.split_for_overlays(shots, [], FD) == [(shots[0], None)]


def test_flatten_never_sees_overlays_and_its_output_is_unchanged_by_them():
    assert list(inspect.signature(render.flatten).parameters) == ["shots", "frame_duration"]
    shots = [
        Shot(0, 50, "a.mp4", 0.0, W, H),
        Shot(10, 20, "r.mp4", 0.0, W, H, lane=1),
    ]
    before = render.flatten(shots, FD)
    render.split_for_overlays(before, [Overlay(5, 30, "x.png", True)], FD)
    assert render.flatten(shots, FD) == before


# --- ffmpeg ------------------------------------------------------------------


def _run(*args):
    subprocess.run([FFMPEG, "-y", "-v", "error", *args], check=True, capture_output=True)


def _base(path, color="blue", seconds=3):
    _run("-f", "lavfi", "-i", f"color=c={color}:s={W}x{H}:r=25:d={seconds}",
         "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p", str(path))


def _png(path, color="red"):
    _run("-f", "lavfi", "-i", f"color=c={color}:s=1920x1080:d=1", "-frames:v", "1", str(path))


def _half_alpha_png(path):
    _run("-f", "lavfi", "-i", f"color=c=red:s={W}x{H}:d=1", "-vf",
         f"format=rgba,geq=r=255:g=0:b=0:a='if(lt(X,{W // 2}),255,0)'",
         "-frames:v", "1", str(path))


def _pixel(video, index, x=W // 4, y=H // 2):
    raw = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(video), "-vf", f"select=eq(n\\,{index})",
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True).stdout
    frame = np.frombuffer(raw, dtype=np.uint8).reshape(H, W, 3)
    return tuple(int(v) for v in frame[y, x])


def _is(pixel, name):
    r, g, b = pixel
    return {
        "red": r > 200 and g < 70 and b < 70,
        "blue": b > 200 and r < 70 and g < 70,
        "green": g > 150 and r < 80 and b < 80,
    }[name]


def _render(tmp_path, shots, overlays, frames=50):
    out = tmp_path / "out.mp4"
    work = tmp_path / "w"
    work.mkdir()
    parts = render.draw_parts(shots, W, H, FD, frames, str(work), overlays=overlays)
    render.join(parts, frames, str(out))
    return out


@needs_ffmpeg
def test_an_image_insert_shows_only_inside_its_span_as_a_hard_cut(tmp_path):
    _base(tmp_path / "b.mp4")
    _png(tmp_path / "x.png")
    out = _render(tmp_path, [Shot(0, 50, str(tmp_path / "b.mp4"), 0.0, W, H)],
                  [Overlay(10, 30, str(tmp_path / "x.png"), True)])
    assert _is(_pixel(out, 5), "blue")
    assert _is(_pixel(out, 10), "red")
    assert _is(_pixel(out, 29), "red")
    assert _is(_pixel(out, 30), "blue")
    assert _is(_pixel(out, 45), "blue")


@needs_ffmpeg
def test_an_insert_across_a_shot_boundary_is_continuous(tmp_path):
    _base(tmp_path / "b.mp4")
    _png(tmp_path / "x.png")
    shots = [Shot(0, 25, str(tmp_path / "b.mp4"), 0.0, W, H),
             Shot(25, 50, str(tmp_path / "b.mp4"), 1.0, W, H)]
    out = _render(tmp_path, shots, [Overlay(15, 35, str(tmp_path / "x.png"), True)])
    for n in (15, 24, 25, 34):
        assert _is(_pixel(out, n), "red"), n
    assert _is(_pixel(out, 36), "blue")


@needs_ffmpeg
def test_a_video_insert_plays_from_its_start_at_the_span_start(tmp_path):
    _base(tmp_path / "b.mp4")
    _base(tmp_path / "v.mp4", color="lime")
    out = _render(tmp_path, [Shot(0, 50, str(tmp_path / "b.mp4"), 0.0, W, H)],
                  [Overlay(10, 30, str(tmp_path / "v.mp4"), False)])
    assert _is(_pixel(out, 12), "green")
    assert _is(_pixel(out, 40), "blue")


@needs_ffmpeg
def test_fades_ramp_the_alpha_in_and_out_without_riding_past_the_span(tmp_path):
    _base(tmp_path / "b.mp4")
    _png(tmp_path / "x.png")
    out = _render(tmp_path, [Shot(0, 50, str(tmp_path / "b.mp4"), 0.0, W, H)],
                  [Overlay(10, 40, str(tmp_path / "x.png"), True, fade_in=10, fade_out=8)])
    first = _pixel(out, 10)
    middle = _pixel(out, 25)
    last = _pixel(out, 39)
    assert first[2] > 150 and first[0] < 80          # still mostly base at the first frame
    assert _is(middle, "red")
    assert last[2] > 100 and last[0] < 150           # nearly gone at the last frame
    assert _is(_pixel(out, 41), "blue")


@needs_ffmpeg
def test_alpha_in_the_insert_lets_the_base_show_through(tmp_path):
    _base(tmp_path / "b.mp4")
    _half_alpha_png(tmp_path / "x.png")
    out = _render(tmp_path, [Shot(0, 50, str(tmp_path / "b.mp4"), 0.0, W, H)],
                  [Overlay(10, 30, str(tmp_path / "x.png"), True)])
    assert _is(_pixel(out, 15, x=W // 4), "red")
    assert _is(_pixel(out, 15, x=3 * W // 4), "blue")


@needs_ffmpeg
def test_a_fade_that_crosses_a_shot_cut_renders_and_keeps_its_ramp(tmp_path):
    """Löydös FIND-podcast-288-1: pala joka alkaa kesken häivytyksen sai
    negatiivisen ``st``in, ja ffmpeg hylkäsi sen."""
    _base(tmp_path / "b.mp4")
    _png(tmp_path / "x.png")
    shots = [Shot(0, 15, str(tmp_path / "b.mp4"), 0.0, W, H),
             Shot(15, 50, str(tmp_path / "b.mp4"), 0.6, W, H)]
    out = _render(tmp_path, shots,
                  [Overlay(10, 40, str(tmp_path / "x.png"), True, fade_in=10, fade_out=8)])
    assert _pixel(out, 10)[2] > 150                    # start of the fade, mostly base
    early, late = _pixel(out, 12), _pixel(out, 18)     # before and after the cut at 15
    assert late[0] > early[0]                          # the ramp keeps rising across the cut
    assert _is(_pixel(out, 25), "red")
    assert _pixel(out, 39)[2] > 100                    # fade-out finishes on the last frame


@needs_ffmpeg
def test_a_tiny_still_piece_is_padded_so_the_join_can_read_it(tmp_path):
    """ffmpeg ei tunnista 5–10 paketin TS-tiedostoa: liitos loppui siihen.

    Nähty VideoToolboxilla (ffmpeg 9.1), 2–5 ruudun paikallaan oleva pala.
    Koko tarkistetaan, jotta testi koskee myös konetta joka koodaa x264:llä.
    """
    _base(tmp_path / "b.mp4")
    work = tmp_path / "w"
    work.mkdir()
    parts = render.draw_parts([Shot(0, 5, str(tmp_path / "b.mp4"), 0.4, W, H)],
                              W, H, FD, 5, str(work))
    data = Path(parts[0]).read_bytes()
    assert len(data) >= render.MIN_TS_PACKETS * 188
    assert len(data) % 188 == 0
    assert all(data[i] == 0x47 for i in range(0, len(data), 188))
    out = tmp_path / "out.mp4"
    render.join(parts, 5, str(out))
    assert _is(_pixel(out, 4), "blue")


@needs_ffmpeg
def test_a_fade_out_that_starts_in_a_later_shot_still_ends_on_the_last_frame(tmp_path):
    _base(tmp_path / "b.mp4")
    _png(tmp_path / "x.png")
    shots = [Shot(0, 35, str(tmp_path / "b.mp4"), 0.0, W, H),
             Shot(35, 50, str(tmp_path / "b.mp4"), 1.4, W, H)]
    out = _render(tmp_path, shots,
                  [Overlay(10, 40, str(tmp_path / "x.png"), True, fade_in=10, fade_out=8)])
    assert _is(_pixel(out, 25), "red")
    assert _pixel(out, 39)[2] > 100
    assert _is(_pixel(out, 41), "blue")
