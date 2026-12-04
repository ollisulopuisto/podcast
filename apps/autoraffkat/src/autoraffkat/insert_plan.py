"""Insertien sijoittelu nykyiseen leikkaukseen (tynkä)."""

from __future__ import annotations

SEGMENT_FILE = "timeline"


def plan_segments(segments, range_start):
    return []


def anchor_for(segments, program_time, range_start):
    return None


def build_plan(inserts, segments, range_start, range_end, cards, horizontal, settings=None):
    return None


def to_placements(plan, inserts, infos, frame_duration):
    return []


def to_overlays(placements):
    return []
