"""Käyttäjän kulmavalinnat: ajanjakso → kamera, automatiikan päälle viimeisenä."""

import itertools

import numpy as np
from fastapi.testclient import TestClient

from autoraffkat.decide import (
    WIDE_LABEL,
    Grid,
    Segment,
    ShotLanes,
    SpeakerLanes,
    apply_angles,
    decide,
)
from autoraffkat.model import HOP, Globals
from autoraffkat.project import ProjectSettings
from autoraffkat.server.app import AppState, create_app


def grid():
    n = 3000
    a = np.zeros(n, bool)
    b = np.zeros(n, bool)
    a[:1500] = True
    b[1500:] = True
    return Grid(n, 0, speakers=[
        SpeakerLanes('A', np.full(n, -20), a, None),
        SpeakerLanes('B', np.full(n, -20), b, None),
    ], shots=[
        ShotLanes('wide', 'Wide', (0, 1), context=True),
        ShotLanes('cam-a', 'A', (0,)),
        ShotLanes('cam-b', 'B', (1,)),
    ])


def angle_at(segments, t):
    return next(s.angle for s in segments if s.start <= t < s.end)


def test_a_choice_wins_over_the_rules_and_survives_a_new_cut():
    angles = [(10.0, 12.0, 'cam-b')]
    for g in (Globals(wide_every=0, min_shot=1), Globals(wide_every=8, min_shot=5)):
        segments = decide(grid(), g, angles=angles).segments
        assert angle_at(segments, 10.0) == angle_at(segments, 11.9) == 'cam-b'
        chosen = next(s for s in segments if s.start <= 11 < s.end)
        assert chosen.manual and chosen.label == 'B'
        assert all(x.end == y.start for x, y in itertools.pairwise(segments))


def test_the_preview_shows_the_chosen_camera():
    chosen = decide(grid(), Globals(wide_every=0), angles=[(10.0, 12.0, 'cam-b')]).chosen
    assert chosen[int(11 / HOP)] == 2          # kuvavalikoiman järjestys: cam-b


def test_no_flash_is_left_between_a_choice_and_the_next_cut():
    # Asetusten muutos siirtää leikkauksia; valinnan viereen jäävä 0,1 s
    # automaattinen pala olisi välähdys.
    segments = [Segment('cam-a', 'A', 0, 10.1), Segment('cam-b', 'B', 10.1, 20)]
    out = apply_angles(segments, [(4.0, 10.0, 'wide')], {'wide': 'Wide'})
    assert [(s.angle, s.start, s.end) for s in out] == [
        ('cam-a', 0, 4.0), ('wide', 4.0, 10.1), ('cam-b', 10.1, 20)]


def test_an_unknown_camera_is_ignored():
    segments = [Segment('cam-a', 'A', 0, 20)]
    assert apply_angles(segments, [(4.0, 8.0, 'gone')], {'cam-a': 'A'}) == segments


def test_choices_are_saved_with_the_project_and_newer_wins_an_overlap():
    settings = ProjectSettings.from_json({'angles': [
        [0, 10, 'a'], [4, 6, 'b'], ['x', 1, 'a'], [8, 8, 'a'], [20, 30, '']]})
    assert settings.angles == [(0.0, 4.0, 'a'), (4.0, 6.0, 'b'), (6.0, 10.0, 'a')]
    assert ProjectSettings.from_json(settings.to_json()).angles == settings.angles
    assert 'angles' not in ProjectSettings().to_json()


def test_the_page_can_send_and_read_choices_and_ask_for_frames():
    state = AppState(xml_path='')
    state.apply({'angles': [[1, 2, 'cam']]})
    assert state.settings.angles == [(1.0, 2.0, 'cam')]
    client = TestClient(create_app(state), base_url='http://localhost')
    assert client.get('/api/state').json()['angles'] == [[1.0, 2.0, 'cam']]
    assert client.get('/api/angles/frame', params={'track': 'x', 't': 1}).status_code == 404


def test_choosing_the_context_camera_keeps_its_wide_label():
    # Selaimessa valittu laaja näkyi nimettömänä: kuvavalikoiman oma lappu on tyhjä.
    g = grid()
    g.shots[0] = ShotLanes('wide', '', (), context=True)
    g.wide_key = 'wide'
    segments = decide(g, Globals(wide_every=0, min_shot=1), angles=[(40.0, 45.0, 'wide')]).segments
    assert next(s for s in segments if s.start <= 42 < s.end).label == WIDE_LABEL
