"""Puhujarivin osuus esikatselussa ja leikkauksen tehdasasetukset."""

import numpy as np

from autoraffkat.decide import Decision
from autoraffkat.model import Globals
from autoraffkat.preview import build
from autoraffkat.server.app import AppState, _state_json


def test_speaker_lane_tells_how_much_of_a_column_was_speech():
    # Kaksi sekuntia puhetta kymmenen sekunnin sarakkeessa on 0,2 eikä "päällä":
    # täytenä rivi näytti koko jakson yhtenäiseltä.
    class Lane:
        name, close_key = "A", "cam"
        on = np.zeros(1000, dtype=bool)

    class Grid:
        n = 1000
        duration = 1000.0
        program_start = 0.0
        speakers = [Lane()]

    Lane.on[500:502] = True
    Lane.on[600:610] = True
    decision = Decision(segments=[], active=np.zeros((1, 1000), dtype=bool),
                        chosen=np.zeros(1000, dtype=np.int32))
    active = build(Grid(), decision, columns=100)["speakers"][0]["active"]
    assert active[50] == 0.2
    assert active[60] == 1.0
    assert active[0] == 0


def test_state_carries_the_cut_defaults():
    assert _state_json(AppState(xml_path=""))["global_defaults"] == Globals().to_json()


def test_speaker_lane_drops_the_other_voice_leaking_into_a_microphone():
    # Sama vuotosääntö kuin leikkauksessa: ilman sitä molemmat näyttivät
    # puhuvan koko ajan.
    class Loud:
        name, close_key = "A", "a"
        on = np.ones(100, dtype=bool)
        level = np.full(100, -20.0, dtype=np.float32)

    class Leak:
        name, close_key = "B", "b"
        on = np.ones(100, dtype=bool)
        level = np.full(100, -50.0, dtype=np.float32)

    class Grid:
        n = 100
        duration = 100.0
        program_start = 0.0
        speakers = [Loud(), Leak()]

    decision = Decision(segments=[], active=np.zeros((2, 100), dtype=bool),
                        chosen=np.zeros(100, dtype=np.int32))
    a, b = build(Grid(), decision, columns=10)["speakers"]
    assert a["active"] == [1.0] * 10
    assert b["active"] == [0.0] * 10
