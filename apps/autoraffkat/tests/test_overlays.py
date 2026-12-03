"""Päällekuvien puhdas logiikka: ankkuri, napsautus, alfa, kortit, raportti."""

import pytest

from autoraffkat import overlays as ov

# --- Insert-tietue -----------------------------------------------------------


def test_insert_roundtrips_through_json_and_ignores_unknown_keys():
    ins = ov.Insert(
        id="a1", kind=ov.KIND_IMAGE, path="/x/kuva.png", anchor_file="cam1.mov",
        anchor_time=12.5, hint_time=30.0, duration=4.0, fade_in=10, fade_out=None,
    )
    data = ins.to_json()
    data["tuntematon"] = 1
    assert ov.Insert.from_json(data) == ins


def test_old_project_without_inserts_loads_with_an_empty_list():
    assert ov.inserts_from_json(None) == []
    assert ov.inserts_from_json([]) == []


# --- Ankkuri (päätös 10) -----------------------------------------------------

# Ohjelma: 0-10 s on cam1:n 100-110 s, 10-20 s on cam2:n 5-15 s.
SEGS = [ov.Segment(0.0, 10.0, "cam1.mov", 100.0), ov.Segment(10.0, 20.0, "cam2.mov", 5.0)]


def test_anchor_resolves_to_program_time_in_the_current_cut():
    assert ov.program_time(SEGS, "cam2.mov", 7.0) == pytest.approx(12.0)


def test_anchor_follows_the_content_after_a_re_decide():
    moved = [ov.Segment(0.0, 4.0, "cam2.mov", 5.0), ov.Segment(4.0, 14.0, "cam1.mov", 100.0)]
    assert ov.program_time(moved, "cam2.mov", 7.0) == pytest.approx(2.0)


def test_anchor_cut_out_by_a_re_decide_is_none_never_moved():
    assert ov.program_time(SEGS, "cam2.mov", 50.0) is None
    assert ov.program_time(SEGS, "muu.mov", 7.0) is None


# --- Napsautus (päätös 6, Snap targets) --------------------------------------

CUTS = [0.0, 10.0, 25.0, 40.0]
S = ov.SnapSettings(beat=3.0, end_margin=0.5, tolerance=0.2, max_distance=8.0)


def test_in_point_snaps_to_next_cut_at_or_after_marker_plus_a_beat():
    span = ov.resolve_span(8.0, 4.0, CUTS, S)
    assert span.start == pytest.approx(13.0)


def test_marker_exactly_on_a_cut_uses_that_cut():
    span = ov.resolve_span(10.0, 4.0, CUTS, S)
    assert span.start == pytest.approx(13.0)


def test_end_lands_on_cut_when_natural_end_is_near_it():
    # in 13, natural end 13+12 = 25 -> cut at 25
    span = ov.resolve_span(8.0, 12.0, CUTS, S)
    assert span.end == pytest.approx(25.0)


def test_end_within_tolerance_of_cut_snaps_to_it():
    span = ov.resolve_span(8.0, 11.9, CUTS, S)
    assert span.end == pytest.approx(25.0)


def test_end_cuts_out_slightly_before_a_cut_that_arrives_first():
    # in 13, natural end 33, but the cut at 25 comes first
    span = ov.resolve_span(8.0, 20.0, CUTS, S)
    assert span.end == pytest.approx(24.5)


def test_end_is_natural_when_no_cut_interferes():
    span = ov.resolve_span(8.0, 5.0, CUTS, S)
    assert span.end == pytest.approx(18.0)


def test_no_edit_within_max_distance_places_at_marker_without_beat():
    span = ov.resolve_span(26.0, 3.0, [0.0, 10.0, 40.0], S)
    assert span.start == pytest.approx(26.0)
    assert span.end == pytest.approx(29.0)
    assert span.note == ov.NOTE_NO_EDIT_NEARBY


def test_beat_never_pushes_the_in_point_past_the_following_cut():
    span = ov.resolve_span(9.0, 2.0, [0.0, 10.0, 11.0, 40.0], S)
    assert span.start == pytest.approx(10.0)
    assert span.start < span.end


# --- Alfa (Alpha detection) --------------------------------------------------


def stream(**kw):
    base = {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p", "tags": {}}
    base.update(kw)
    return {"streams": [base]}


def test_png_rgba_has_alpha():
    assert ov.alpha_verdict(stream(codec_name="png", pix_fmt="rgba")) == ov.ALPHA


def test_prores_4444_yuva_has_alpha():
    assert ov.alpha_verdict(stream(codec_name="prores", pix_fmt="yuva444p12le")) == ov.ALPHA


def test_vp9_webm_alpha_is_found_from_the_alpha_mode_tag_not_pix_fmt():
    probe = stream(codec_name="vp9", pix_fmt="yuv420p", tags={"alpha_mode": "1"})
    assert ov.alpha_verdict(probe) == ov.ALPHA


def test_plain_h264_is_opaque():
    assert ov.alpha_verdict(stream()) == ov.OPAQUE


def test_hevc_may_carry_apple_alpha_and_needs_a_trial_decode():
    assert ov.alpha_verdict(stream(codec_name="hevc", pix_fmt="yuv420p")) == ov.NEEDS_TRIAL


def test_failed_trial_decode_refuses_with_the_codec_name():
    with pytest.raises(ov.Refused) as err:
        ov.require_decodable(stream(codec_name="hevc"), decoded=False)
    assert "hevc" in str(err.value)
    ov.require_decodable(stream(codec_name="hevc"), decoded=True)


def test_probe_without_a_video_stream_is_refused():
    with pytest.raises(ov.Refused):
        ov.alpha_verdict({"streams": []})


# --- Kortit, päällekkäisyys, alue, pysty -------------------------------------


def test_insert_over_a_title_card_is_shortened_to_end_before_it():
    span = ov.Span(8.0, 14.0)
    out = ov.avoid_cards(span, [(12.0, 20.0)])
    assert (out.start, out.end) == (8.0, 12.0)
    assert out.note == ov.NOTE_SHORTENED_BY_CARD


def test_insert_wholly_inside_a_card_is_skipped():
    assert ov.avoid_cards(ov.Span(13.0, 15.0), [(12.0, 20.0)]) is None


def test_insert_starting_inside_a_card_but_ending_after_is_skipped_not_moved():
    assert ov.avoid_cards(ov.Span(10.0, 22.0), [(8.0, 12.0)]) is None


def test_overlapping_inserts_are_kept_apart_on_one_lane():
    spans = [("a", ov.Span(0.0, 6.0)), ("b", ov.Span(4.0, 9.0))]
    kept = dict(ov.keep_apart(spans))
    assert kept["a"].end == pytest.approx(4.0)
    assert kept["b"].start == pytest.approx(4.0)


def test_spans_are_clamped_to_the_programme_and_outside_ones_dropped():
    assert ov.clamp_to_range(ov.Span(8.0, 14.0), 0.0, 10.0).end == 10.0
    assert ov.clamp_to_range(ov.Span(11.0, 14.0), 0.0, 10.0) is None


@pytest.mark.parametrize("export", ["vertical", "layout"])
def test_vertical_and_layout_exports_refuse_inserts(export):
    with pytest.raises(ov.Refused):
        ov.require_horizontal(export)
    ov.require_horizontal("horizontal")


# --- Tilat ja raportti (päätös 9) --------------------------------------------


def test_title_fade_defaults_are_10_in_8_out_and_inserts_hard_cut():
    assert ov.fade_frames(ov.Insert(id="t", kind=ov.KIND_TITLE_OPENING)) == (10, 8)
    assert ov.fade_frames(ov.Insert(id="i", kind=ov.KIND_IMAGE)) == (0, 0)
    assert ov.fade_frames(ov.Insert(id="i", kind=ov.KIND_IMAGE, fade_in=5, fade_out=5)) == (5, 5)


def test_report_lists_kept_snapped_and_no_longer_matching_inserts():
    ins = [
        ov.Insert(id="a", kind=ov.KIND_IMAGE, path="a.png", anchor_file="cam1.mov",
                  anchor_time=103.0, hint_time=3.0, duration=2.0),
        ov.Insert(id="b", kind=ov.KIND_IMAGE, path="b.png", anchor_file="cam2.mov",
                  anchor_time=99.0, hint_time=15.0, duration=2.0),
    ]
    plan = ov.plan_inserts(ins, SEGS, [0.0, 10.0, 20.0], S, 0.0, 20.0, [], "horizontal")
    by_id = {e.id: e for e in plan.report}
    assert by_id["a"].status == ov.STATUS_KEPT
    assert by_id["b"].status == ov.STATUS_NO_LONGER_MATCHES
    assert [p.id for p in plan.spans] == ["a"]
