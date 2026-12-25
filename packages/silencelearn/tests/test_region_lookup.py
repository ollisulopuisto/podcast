"""Point lookups pick the same first matching region as a linear scan."""

from itertools import pairwise
from random import Random

from silencelearn import Region, RegionLookup


def test_region_lookup_matches_first_covering_region():
    rng = Random(741)
    layouts = [
        [],
        [Region('first', 0.0, 5.0, 0.0), Region('second', 1.0, 6.0, 0.0)],
        [Region('invalid', float('nan'), 1.0, 0.0), Region('good', 1.0, 1.0, 0.0)],
        [Region('empty', 1.0, 0.0, 0.0), Region('good', 1.0, 2.0, 0.0)],
    ]
    for _ in range(24):
        start = 0.0
        regions = []
        for i in range(rng.randrange(2, 90)):
            length = rng.randrange(1, 9) / 4
            regions.append(Region(str(i), start, length, 0.0))
            start += length + rng.randrange(5) / 4
        layouts.append(regions)

    for regions in layouts:
        lookup = RegionLookup(regions)
        points = [float('nan'), -float('inf'), float('inf'), -1.0, 0.0, 1.0, 5.0]
        points.extend(rng.uniform(0, 140) for _ in range(120))
        points.extend(point for r in regions for point in (r.start, r.end))
        for point in points:
            expected = next((r for r in regions if r.start <= point < r.end), None)
            assert lookup.at(point) is expected


def test_disjoint_lookup_does_not_scan_and_overlap_still_prefers_first(monkeypatch):
    import silencelearn as sl

    left = Region('left', 0.0, 2.0, 0.0)
    right = Region('right', 2.0, 3.0, 0.0)
    lookup = RegionLookup([left, right])
    overlapping = RegionLookup([left, Region('overlap', 1.0, 4.0, 0.0)])
    assert overlapping.at(1.5) is left

    def unexpected_scan(_regions, _point):
        raise AssertionError('disjoint intervals should use the index')

    monkeypatch.setattr(sl, '_region_at', unexpected_scan)
    assert lookup.at(2.0) is right
    assert lookup.at(5.0) is None


def test_a_cut_track_uses_the_index_though_its_pieces_overlap_by_rounding(monkeypatch):
    """``start + length`` of a piece is often a hair past the next start. The index
    used to give up at the first such pair, so a really cut track was always scanned:
    37 000 lookups over 150 pieces took 7.5 s of a one-hour session."""
    import silencelearn as sl

    edges = [i * 0.1 for i in range(400)]
    regions = [Region(str(i), a, round(b - a, 3), 0.0)
               for i, (a, b) in enumerate(pairwise(edges))]
    assert any(a.end > b.start for a, b in pairwise(regions))
    regions.insert(3, Region('long', regions[2].start, 7.0, 0.0))
    points = [e + d for e in edges for d in (-1e-9, 0.0, 0.05)]
    expected = [sl._region_at(regions, p) for p in points]

    def unexpected_scan(_regions, _point):
        raise AssertionError('sorted intervals should use the index')

    lookup = RegionLookup(regions)
    monkeypatch.setattr(sl, '_region_at', unexpected_scan)
    assert all(lookup.at(p) is e for p, e in zip(points, expected, strict=True))


def test_calibration_matches_scan_including_source_calls(monkeypatch):
    import silencelearn as sl

    class Source:
        def __init__(self):
            self.calls = []

        def words(self, _ref):
            return [(0.1, 0.3), (1.1, 0.2)]

        def level(self, ref, start, end):
            self.calls.append((ref, start, end))
            return -65.0 if ref.endswith(':muted') else -20.0

        def missing(self):
            return False

    tracks = []
    for track in range(3):
        regions = []
        for i in range(18):
            muted = (track + i) % 3 == 0
            ref = f'{track}:{i}' + (':muted' if muted else '')
            regions.append(Region(ref, i * 2.25, 2.25, 0.0, muted))
        tracks.append(sl.Track(str(track), regions))
    tracks[1].regions.append(Region('overlap', 0.5, 3.0, 0.0))

    indexed, scanned = Source(), Source()
    actual = sl.calibrate(tracks, indexed)
    monkeypatch.setattr(RegionLookup, 'at', lambda self, point: sl._region_at(self.regions, point))
    expected = sl.calibrate(tracks, scanned)
    assert indexed.calls
    assert indexed.calls == scanned.calls
    assert actual == expected
