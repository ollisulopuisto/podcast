"""Kuka puhuu, opittuna käsin tehdystä alusta (``Voice``).

Keskustelu on rakennettu tasoista, joiden totuus tiedetään: kolme mikkiä eri
vahvistuksilla ja eri vuodoilla, ja jokainen litterointi kuulee myös muita.
"""

from __future__ import annotations

import random

import pytest

import silencelearn as sl
from silencelearn import Region, Track

NAMES = ("a", "b", "c")
# Mikin i kuulema puhuja j, dBFS. Vahvistukset eroavat, joten b:n oma puhe on
# hiljempaa kuin a:n vuoto c:hen: yksi yhteinen desibeliraja ei voi osua.
HEARS = {
    "a": {"a": -20.0, "b": -34.0, "c": -30.0},
    "b": {"a": -36.0, "b": -30.0, "c": -44.0},
    "c": {"a": -24.0, "b": -38.0, "c": -18.0},
}
EDITED = 120.0
END = 400.0


class Talk:
    """Puhuja vaihtuu kahden sekunnin välein; jokainen sana 0,4 s."""

    def __init__(self, seed: int = 1, hears=HEARS, silent: str = ""):
        rng = random.Random(seed)
        self.hears, self.silent = hears, silent
        self.turns = []
        t = 0.0
        while t < END:
            self.turns.append((t, t + 2.0, rng.choice(NAMES)))
            t += 2.0
        self.wobble = [rng.gauss(0, 1.5) for _ in range(int(END * 2) + 4)]

    def speaker(self, t):
        return self.turns[min(int(t // 2), len(self.turns) - 1)][2]

    def words(self, ref):
        return [(t + 0.5 * i, 0.4) for t, _e, _who in self.turns for i in range(4)]

    def level(self, ref, start, end):
        if ref == self.silent:
            return None
        return self.hears[ref][self.speaker(start)] + self.wobble[int(start * 2)]

    def missing(self):
        return bool(self.silent)

    def tracks(self, edited=EDITED, wrong=lambda name, t: False):
        """Käsin tehty alku: raita vaiti aina kun sen puhuja ei puhu."""
        out = []
        for name in NAMES:
            regions = [
                Region(name, s, e - s, s, muted=(who != name) != wrong(name, s))
                for s, e, who in self.turns if s < edited
            ]
            regions.append(Region(name, edited, END - edited, edited))
            out.append(Track(name, regions))
        return out

    def levels(self, t):
        return {n: self.level(n, t, t + 0.4) for n in NAMES}


def _score(talk, voice, name):
    """(omista sanoista pudotetut, vuodosta läpi päässeet) muokkauksen jälkeen."""
    own, leak = [], []
    for start, _length in talk.words(name):
        if start >= EDITED:
            levels = talk.levels(start)
            mine = levels.pop(name)
            (own if talk.speaker(start) == name else leak).append(voice.owns(mine, levels))
    return own.count(False) / len(own), leak.count(True) / len(leak)


def test_it_tells_the_owner_from_the_leak_after_the_edited_part():
    talk = Talk()
    found = sl.calibrate(talk.tracks(), talk)
    for name in NAMES:
        voice = found[name].voice
        assert voice is not None, found[name].voice_note
        lost, leaked = _score(talk, voice, name)
        assert lost < 0.03 and leaked < 0.03, (name, lost, leaked)


def test_one_margin_for_all_microphones_could_not_do_that():
    """Miksi malli: tässä keskustelussa 6 dB:n sääntö erehtyy."""
    talk = Talk()
    wrong = 0
    for name in NAMES:
        for start, _length in talk.words(name):
            levels = talk.levels(start)
            wrong += (levels[name] >= max(levels.values()) - 6) != (talk.speaker(start) == name)
    assert wrong > 100


def test_two_people_at_once_are_both_kept():
    talk = Talk()
    found = sl.calibrate(talk.tracks(), talk)
    both = {"a": -20.0, "b": -30.0, "c": -23.0}
    for name in ("a", "b"):
        others = {k: v for k, v in both.items() if k != name}
        assert found[name].voice.owns(both[name], others), name


def test_the_same_edit_gives_the_same_model():
    talk = Talk()
    assert sl.calibrate(talk.tracks(), talk) == sl.calibrate(talk.tracks(), talk)


def test_a_microphone_that_was_not_measured_does_not_decide():
    """Puuttuva taso on tiedon puute: naapuri jota ei kuultu ei vie sanaa."""
    talk = Talk()
    voice = sl.calibrate(talk.tracks(), talk)["a"].voice
    assert voice.owns(-20.0, {"b": None, "c": None})
    assert voice.owns(-20.0, {})


def test_a_track_whose_audio_is_missing_has_no_model():
    talk = Talk(silent="b")
    found = sl.calibrate(talk.tracks(), talk)
    assert found["b"].voice is None and found["b"].voice_note
    assert found["a"].voice is not None


def test_too_few_examples_teach_nothing():
    talk = Talk()
    found = sl.calibrate(talk.tracks(edited=6.0), talk)
    assert all(c.voice is None and c.voice_note for c in found.values())


def test_muted_silence_alone_teaches_nothing_about_leak():
    """Vaimennetussa on oltava toisen puhetta; muuten malli oppisi vain tason."""
    talk = Talk(hears={n: {m: -20.0 if n == m else -90.0 for m in NAMES} for n in NAMES})

    class Quiet(Talk):
        def level(self, ref, start, end):
            who = self.speaker(start)
            # Kun a:n raita on vaiti, kukaan muukaan ei kuulu.
            return -20.0 if ref == who == "a" else -70.0

    quiet = Quiet()
    assert sl.calibrate(quiet.tracks(), quiet)["a"].voice is None
    assert sl.calibrate(talk.tracks(), talk)["a"].voice is not None


def test_muted_and_kept_that_sound_alike_are_refused():
    """Vaimennettiin sattumanvaraisesti, myös omaa puhetta: ei opetusta."""
    talk = Talk()
    rng = random.Random(3)
    coin = {(n, s): rng.random() < 0.5 for n in NAMES for s, _e, _w in talk.turns}
    found = sl.calibrate(talk.tracks(wrong=lambda n, s: coin[n, s]), talk)
    assert all(c.voice is None and c.voice_note for c in found.values())


def test_a_few_wrong_marks_do_not_spoil_it():
    talk = Talk()
    found = sl.calibrate(talk.tracks(wrong=lambda _n, s: int(s) % 26 == 0), talk)
    for name in NAMES:
        lost, leaked = _score(talk, found[name].voice, name)
        assert lost < 0.05 and leaked < 0.05, (name, lost, leaked)


def test_one_track_has_nobody_to_compare_with():
    talk = Talk()
    found = sl.calibrate(talk.tracks()[:1], talk)["a"]
    assert found.voice is None


@pytest.mark.parametrize("level", [float("-inf"), -300.0, 20.0])
def test_extreme_levels_give_an_answer(level):
    talk = Talk()
    voice = sl.calibrate(talk.tracks(), talk)["a"].voice
    assert 0.0 <= voice.share(level, {"b": level, "c": -20.0}) <= 1.0
