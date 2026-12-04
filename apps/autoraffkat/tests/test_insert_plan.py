"""Insertit nykyiseen leikkaukseen: ankkuri, suunnitelma, ruudut ja renderin päällekuvat."""

from fractions import Fraction

from autoraffkat import overlays
from autoraffkat.insert_plan import (
    SEGMENT_FILE,
    anchor_for,
    build_plan,
    plan_segments,
    to_overlays,
    to_placements,
)
from autoraffkat.model import Segment

# Päätöksen leikkaus aikajanan sekunneissa; ohjelma alkaa 10 s kohdasta.
CUT = [
    Segment("WIDE", "Laaja", 10.0, 14.0),
    Segment("CLOSE_A", "Host", 14.0, 20.0),
    Segment("WIDE", "Laaja", 20.0, 40.0),
]
START, END = 10.0, 40.0


def test_plan_segments_are_program_time_and_remember_the_timeline_moment():
    segs = plan_segments(CUT, START)

    assert [(s.start, s.end, s.file, s.file_start) for s in segs] == [
        (0.0, 4.0, SEGMENT_FILE, 10.0),
        (4.0, 10.0, SEGMENT_FILE, 14.0),
        (10.0, 30.0, SEGMENT_FILE, 20.0),
    ]


def test_anchor_for_a_program_time_is_the_absolute_timeline_moment():
    segs = plan_segments(CUT, START)

    assert anchor_for(segs, 5.0, START) == (SEGMENT_FILE, 15.0)
    assert anchor_for(segs, 31.0, START) is None  # ohjelman ulkopuolella
    assert anchor_for(segs, -1.0, START) is None


def _image(ident="a", at=2.0, duration=2.0):
    return overlays.Insert(
        id=ident,
        kind=overlays.KIND_IMAGE,
        path="/x/kuva.png",
        anchor_file=SEGMENT_FILE,
        anchor_time=START + at,
        hint_time=at,
        duration=duration,
    )


def test_an_image_snaps_to_the_next_cut_plus_the_beat():
    # Merkki 2 s, seuraava leikkaus 4 s, tahti 3 s: sisään 7 s, kesto 2 s.
    plan = build_plan([_image()], CUT, START, END, [], True)

    (entry,) = plan.report
    assert entry.status == overlays.STATUS_KEPT
    assert (entry.start, entry.end) == (7.0, 9.0)
    assert [(r.id, r.span.start, r.span.end) for r in plan.spans] == [("a", 7.0, 9.0)]


def test_an_insert_over_a_title_card_is_skipped_and_reported():
    plan = build_plan([_image()], CUT, START, END, [(10.0, 30.0)], True)

    assert plan.spans == []
    assert plan.report[0].status == overlays.STATUS_SKIPPED_CARD


def test_a_vertical_project_does_not_render_inserts_and_says_so():
    plan = build_plan([_image()], CUT, START, END, [], False)

    assert plan.spans == []
    assert plan.report[0].status == overlays.STATUS_NOT_RENDERED


def test_placements_are_frames_from_the_programme_start_with_the_files_size():
    plan = build_plan([_image()], CUT, START, END, [], True)
    infos = {"/x/kuva.png": {"video": {"width": 1280, "height": 720}}}

    (p,) = to_placements(plan, [_image()], infos, Fraction(1, 25))

    assert (p.id, p.start, p.end) == ("a", 175, 225)
    assert (p.width, p.height) == (1280, 720)
    assert p.still
    assert (p.fade_in, p.fade_out) == (0, 0)
    assert p.name == "kuva.png"


def test_a_video_placement_carries_the_file_length():
    video = overlays.Insert(
        id="v",
        kind=overlays.KIND_VIDEO,
        path="/x/klippi.mp4",
        anchor_file=SEGMENT_FILE,
        anchor_time=START + 2.0,
        duration=3.0,
    )
    plan = build_plan([video], CUT, START, END, [], True)
    infos = {"/x/klippi.mp4": {"duration": 3.0, "video": {"width": 1920, "height": 1080}}}

    (p,) = to_placements(plan, [video], infos, Fraction(1, 25))

    assert not p.still
    assert p.source_seconds == 3.0


def test_render_overlays_match_the_placements():
    plan = build_plan([_image()], CUT, START, END, [], True)
    placements = to_placements(plan, [_image()], {}, Fraction(1, 25))

    (o,) = to_overlays(placements)

    assert (o.start, o.end, o.path, o.still) == (175, 225, "/x/kuva.png", True)
    assert (o.fade_in, o.fade_out) == (0, 0)
