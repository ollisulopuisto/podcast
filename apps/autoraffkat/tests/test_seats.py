"""Kuka on kukin kasvo laajassa ja ryhmäkuvassa.

Pelkkää numpyä: taulukot ja ruudukko annetaan valmiina, kuten
päätöskerroksessa.
"""

from fractions import Fraction

import numpy as np

from autoraffkat import seats
from autoraffkat.decide import Grid, SpeakerLanes
from autoraffkat.model import HOP, MediaItem, Placement
from autoraffkat.timeline import ZERO

SECONDS = 200


def _grid(talks: dict[str, list[tuple[float, float]]]) -> Grid:
    n = int(SECONDS / HOP)
    lanes = []
    for name, spans in talks.items():
        on = np.zeros(n, dtype=bool)
        for start, end in spans:
            on[int(start / HOP):int(end / HOP)] = True
        lanes.append(SpeakerLanes(name, np.where(on, -30.0, -60.0).astype(np.float32),
                                  on, None))
    return Grid(n=n, program_start=0.0, speakers=lanes, wide_key="W")


def _item(key="CAM 3 01.mp4", start=0, end=SECONDS):
    item = MediaItem(key=key, name=key, path="", src="", width=1920, height=1080)
    item.placements.append(Placement(Fraction(start), Fraction(start), Fraction(end - start)))
    item.asset_start = ZERO
    return item


# Mikko ja vieras vuorotellen kymmenen sekunnin jaksoissa; Tomi ei kuvassa.
ALTERNATE = {
    "Tomi": [],
    "Mikko": [(t, t + 10) for t in range(0, SECONDS, 20)],
    "Vieras": [(t, t + 10) for t in range(10, SECONDS, 20)],
}


def _two_shot(mikko_x=0.65, vieras_x=0.15, seconds=SECONDS):
    """Kaksi kasvoa joka sekunti; puhujan suu auki joka toisella ruudulla."""
    rows = []
    for t in range(seconds):
        mikko_talks = (t // 10) % 2 == 0
        for x, talking in ((mikko_x, mikko_talks), (vieras_x, not mikko_talks)):
            rows.append((t, x, 0.4 * talking * (t % 2)))
    return {
        "times": np.arange(seconds, dtype=np.float32),
        "frame": np.array([r[0] for r in rows], dtype=np.int32),
        "x": np.array([r[1] for r in rows], dtype=np.float32),
        "w": np.full(len(rows), 0.1, dtype=np.float32),
        "y": np.full(len(rows), 0.5, dtype=np.float32),
        "h": np.full(len(rows), 0.2, dtype=np.float32),
        "mouth": np.array([r[2] for r in rows], dtype=np.float32),
    }


def test_faces_are_matched_to_mics_by_mouth_movement():
    """Kumpi kasvo on Mikko: se jonka suu aukeaa kun Mikon mikki puhuu.

    Järjestys vasemmalta ei kerro sitä — tässä Mikko istuu oikealla — joten
    testi kaatuisi jos yhdistäminen tehtäisiin paikan mukaan.
    """
    grid = _grid(ALTERNATE)
    found = seats.seat_file(_two_shot(), _item(), grid, [0, 1, 2])
    assert found is not None and not found.manual
    assert abs(found.seats[1].x - 0.70) < 1e-6   # Mikko, laatikon keskellä
    assert abs(found.seats[2].x - 0.20) < 1e-6   # vieras
    assert 0 not in found.seats                  # Tomi ei puhu tässä kuvassa
    assert found.margin > 0


def test_one_face_and_one_talker_needs_no_evidence():
    """Osa jossa vieras on jo lähtenyt: sama kamera, yksi kasvo, yksi puhuja."""
    grid = _grid({"Tomi": [], "Mikko": [(0, SECONDS)], "Vieras": []})
    table = _two_shot()
    keep = table["x"] > 0.5
    single = {k: (v[keep] if k != "times" else v) for k, v in table.items()}
    found = seats.seat_file(single, _item(), grid, [0, 1, 2])
    assert list(found.seats) == [1]


def test_a_manual_order_wins():
    """Käsin annettu järjestys vasemmalta oikealle ohittaa mittauksen."""
    grid = _grid(ALTERNATE)
    found = seats.seat_file(_two_shot(), _item(), grid, [0, 1, 2], order=[1, 2])
    assert found.manual
    assert abs(found.seats[1].x - 0.20) < 1e-6   # Mikko vasemmalla, koska niin sanottiin
    assert abs(found.seats[2].x - 0.70) < 1e-6


def test_small_background_faces_are_not_seats():
    """Taustalla näkyvä pieni kasvo ei ole kolmas puhuja."""
    grid = _grid(ALTERNATE)
    table = _two_shot()
    extra = len(table["times"])
    for name, value in (("x", 0.45), ("w", 0.02), ("y", 0.8), ("h", 0.03), ("mouth", 0.0)):
        table[name] = np.concatenate([table[name], np.full(extra, value, np.float32)])
    table["frame"] = np.concatenate([table["frame"], np.arange(extra, dtype=np.int32)])
    found = seats.seat_file(table, _item(), grid, [0, 1, 2])
    assert sorted(found.seats) == [1, 2]
    assert all(abs(s.x - 0.46) > 0.1 for s in found.seats.values())


# --- kasvojen nimeäminen kuvassa (2026-12-20) ---------------------------------
# Käyttäjä ei saanut STATUS CAM 3:n järjestystä vaihdettua: käsin annettu
# järjestys otettiin käyttöön vain jos nimiä oli yhtä monta kuin mitattuja
# kasvoryhmiä, muuten se ohitettiin hiljaa. Nyt kasvot nimetään kuvassa
# yksi kerrallaan, ja kasvo voi olla «ei ihminen» (käsi, televisio).


def _three_faces():
    """Kaksi istujaa ja kolmas löytö (käsi) joka ruudussa oikealla."""
    table = _two_shot()
    extra = len(table["frame"])
    frames = np.arange(SECONDS, dtype=np.int32)
    out = {"times": table["times"]}
    for key in ("frame", "x", "w", "y", "h", "mouth"):
        add = {"frame": frames, "x": np.full(SECONDS, 0.88, dtype=np.float32),
               "w": np.full(SECONDS, 0.1, dtype=np.float32),
               "y": np.full(SECONDS, 0.5, dtype=np.float32),
               "h": np.full(SECONDS, 0.2, dtype=np.float32),
               "mouth": np.zeros(SECONDS, dtype=np.float32)}[key]
        out[key] = np.concatenate([table[key], add])
    assert len(out["frame"]) == extra + SECONDS
    return out


def test_every_found_face_is_shown_with_its_box_left_to_right():
    grid = _grid(ALTERNATE)
    found = seats.seat_file(_three_faces(), _item(), grid, [0, 1, 2])
    xs = [round(b.x, 2) for b in found.boxes]
    assert xs == [0.15, 0.65, 0.88]          # vasen reuna, ei keskipiste
    assert [b.speaker for b in found.boxes][:2] == [2, 1]
    # Kolmas löytö ei ole kenenkään paikka: kaksi puhujaa, kaksi istujaa.
    assert found.boxes[2].speaker is None and set(found.seats) == {1, 2}
    assert 0 <= found.frame_at < SECONDS


def test_naming_faces_by_hand_works_whatever_was_measured():
    """Kolme kasvoa, kaksi puhujaa: kolmen kohdan nimeäminen otetaan käyttöön,
    ja «ei ihminen» (None) ei ole kenenkään paikka."""
    grid = _grid(ALTERNATE)
    found = seats.seat_file(_three_faces(), _item(), grid, [0, 1, 2],
                            order=[1, None, 2])
    assert found.manual
    assert abs(found.seats[1].x - 0.20) < 1e-6
    assert abs(found.seats[2].x - 0.93) < 1e-6
    assert [b.speaker for b in found.boxes] == [1, None, 2]


def test_a_hand_order_longer_than_the_faces_ever_seen_falls_back():
    grid = _grid(ALTERNATE)
    found = seats.seat_file(_two_shot(), _item(), grid, [0, 1, 2], order=[0, 1, 2])
    assert not found.manual


def test_an_empty_group_is_not_a_seat():
    """Yksi kasvo, kaksi pyydettyä paikkaa: tyhjä ryhmä antaisi NaN-paikan,
    ja NaN sotki järjestyksen."""
    grid = _grid(ALTERNATE)
    table = _two_shot()
    keep = table["x"] > 0.5
    single = {k: (v[keep] if k != "times" else v) for k, v in table.items()}
    found = seats.seat_file(single, _item(), grid, [0, 1, 2])
    assert all(np.isfinite(s.x) for s in found.seats.values())
    assert all(np.isfinite(b.x) for b in found.boxes)


def test_a_box_sits_on_the_face_with_its_top_measured_from_the_top():
    """Visionin y on alareunasta, laatikon y yläreunasta (2026-12-20).

    Kasvo kuvan yläosassa (Visionin y 0.6, h 0.2: yläreuna 0.2 ylhäältä).
    Kaksinkertainen kääntö piirsi laatikot polvien korkeudelle, ja
    y=0.5-kiinnike peitti sen, koska 0.5 on oma peilikuvansa.
    """
    table = _two_shot()
    table["y"] = np.full(len(table["x"]), 0.6, dtype=np.float32)
    found = seats.seat_file(table, _item(), _grid(ALTERNATE), [0, 1, 2])
    assert found is not None
    for box in found.boxes:
        assert abs(box.y - 0.2) < 1e-6
        assert abs(box.h - 0.2) < 1e-6
