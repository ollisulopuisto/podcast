from fractions import Fraction
from pathlib import Path

from autoraffkat.finalcut.read import Timeline
from autoraffkat.model import MediaItem
from autoraffkat.relink import find_search_roots, relink_file, relink_timeline


def test_relink_exact_basename(tmp_path):
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    real_file = media_dir / "wancke a Track1-Combo 1.wav"
    real_file.write_bytes(b"RIFF dummy wav data")

    missing_path = "/Old/Path/To/wancke a Track1-Combo 1.wav"
    found = relink_file(missing_path, search_roots=[tmp_path])
    assert found == str(real_file.resolve())


def test_relink_relative_path_in_subfolder(tmp_path):
    sub = tmp_path / "vertailu" / "B-lufs20"
    sub.mkdir(parents=True)
    real_file = sub / "nyman a Track2-Combo 2 [mix].wav"
    real_file.write_bytes(b"RIFF dummy wav data")

    missing_path = "/Users/dst/Dropbox/podcastit/peter peter/peter peter 53/vertailu/B-lufs20/nyman a Track2-Combo 2 [mix].wav"
    found = relink_file(missing_path, search_roots=[tmp_path])
    assert found == str(real_file.resolve())


def test_relink_variant_mix_tag(tmp_path):
    real_file = tmp_path / "nyman a Track2-Combo 2 [mix].wav"
    real_file.write_bytes(b"RIFF dummy wav data")

    missing_path = "/Old/nyman a Track2-Combo 2.wav"
    found = relink_file(missing_path, search_roots=[tmp_path])
    assert found == str(real_file.resolve())


def test_relink_discriminates_parts_and_speakers(tmp_path):
    file_nyman_a = tmp_path / "nyman a Track2-Combo 2.wav"
    file_nyman_b = tmp_path / "nyman b Track2-Combo 2.wav"
    file_wancke_a = tmp_path / "wancke a Track1-Combo 1.wav"
    file_wancke_b = tmp_path / "wancke b Track1-Combo 1.wav"
    for f in (file_nyman_a, file_nyman_b, file_wancke_a, file_wancke_b):
        f.write_bytes(b"RIFF")

    assert relink_file("/missing/nyman a Track2-Combo 2 [mix].wav", [tmp_path]) == str(file_nyman_a.resolve())
    assert relink_file("/missing/nyman b Track2-Combo 2 [mix].wav", [tmp_path]) == str(file_nyman_b.resolve())
    assert relink_file("/missing/wancke a Track1-Combo 1 [mix].wav", [tmp_path]) == str(file_wancke_a.resolve())
    assert relink_file("/missing/wancke b Track1-Combo 1 [mix].wav", [tmp_path]) == str(file_wancke_b.resolve())


def test_relink_fuzzy_naming(tmp_path):
    real_file = tmp_path / "nyman_a_Track2_Combo_2.wav"
    real_file.write_bytes(b"RIFF")

    missing_path = "/Users/dst/podcast/nyman a Track2-Combo 2.wav"
    found = relink_file(missing_path, search_roots=[tmp_path])
    assert found == str(real_file.resolve())


def test_relink_timeline_repairs_frame_duration(tmp_path, monkeypatch):
    """Puuttuvien tiedostojen löytyminen korjaa myös ruutunopeuden.

    Lukija probaa vain löytyviä tiedostoja: kun media oli poissa ladattaessa,
    nopeus jäi formaatin ilmoitukseen tai 1/25-oletukseen. Uudelleenlinkityksen
    jälkeen sama media-sääntää pätevät kuin media olisi ollut siellä alusta
    asti.
    """
    import autoraffkat.probe as probe

    monkeypatch.setattr(probe, "info", lambda p: {"video": {"fps": 60.0}})

    media_dir = tmp_path / "media"
    media_dir.mkdir()
    real_cam = media_dir / "cam a Track1.mp4"
    real_cam.write_bytes(b"\x00\x00\x00\x18ftypmp42")

    xml_file = tmp_path / "episode.fcpxml"
    xml_file.write_text("<fcpxml/>")

    item = MediaItem(
        key="cam a Track1.mp4",
        name="cam a Track1.mp4",
        path="/old/path/cam a Track1.mp4",
        src="file:///old/path/cam%20a%20Track1.mp4",
        has_video=True,
    )
    tl = Timeline(
        media=[item],
        frame_duration=Fraction(1, 25),
        kind="project",
        name="Test",
        source_path=str(xml_file),
    )

    relinked = relink_timeline(tl, xml_path=str(xml_file))
    assert relinked == {"cam a Track1.mp4": str(real_cam.resolve())}
    assert tl.frame_duration == Fraction(1, 60)


def test_relink_audio_only_leaves_frame_duration(tmp_path):
    """Pelkkien äänitiedostojen linkitys ei muuta kuvatahtia."""
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    (audio_dir / "mic a Track1.wav").write_bytes(b"RIFF dummy wav data")

    xml_file = tmp_path / "episode.fcpxml"
    xml_file.write_text("<fcpxml/>")

    item = MediaItem(
        key="mic a Track1.wav",
        name="mic a Track1.wav",
        path="/old/path/mic a Track1.wav",
        src="file:///old/path/mic%20a%20Track1.wav",
        has_audio=True,
    )
    tl = Timeline(
        media=[item],
        frame_duration=Fraction(1, 25),
        kind="project",
        name="Test",
        source_path=str(xml_file),
    )

    relink_timeline(tl, xml_path=str(xml_file))
    assert tl.frame_duration == Fraction(1, 25)


def test_relink_timeline(tmp_path):
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    real_nyman = audio_dir / "nyman a Track2-Combo 2.wav"
    real_nyman.write_bytes(b"RIFF")
    real_wancke = audio_dir / "wancke a Track1-Combo 1.wav"
    real_wancke.write_bytes(b"RIFF")

    xml_file = tmp_path / "episode.fcpxml"
    xml_file.write_text("<fcpxml/>")

    item1 = MediaItem(
        key="nyman a Track2-Combo 2.wav",
        name="nyman a Track2-Combo 2.wav",
        path="/old/path/nyman a Track2-Combo 2.wav",
        src="file:///old/path/nyman%20a%20Track2-Combo%202.wav",
        has_audio=True,
    )
    item2 = MediaItem(
        key="wancke a Track1-Combo 1.wav",
        name="wancke a Track1-Combo 1.wav",
        path="/old/path/wancke a Track1-Combo 1.wav",
        src="file:///old/path/wancke%20a%20Track1-Combo%201.wav",
        has_audio=True,
    )

    tl = Timeline(
        media=[item1, item2],
        frame_duration=Fraction(1, 25),
        kind="project",
        name="Test",
        source_path=str(xml_file),
    )

    relinked = relink_timeline(tl, xml_path=str(xml_file))
    assert len(relinked) == 2
    assert item1.path == str(real_nyman.resolve())
    assert item2.path == str(real_wancke.resolve())


def test_find_search_roots(tmp_path):
    sub = tmp_path / "bundle.fcpxmld"
    sub.mkdir()
    xml_file = sub / "Info.fcpxml"
    xml_file.write_text("<fcpxml/>")

    roots = find_search_roots(str(xml_file))
    resolved_roots = [str(r.resolve()) for r in roots]
    assert str(sub.resolve()) in resolved_roots
    assert str(tmp_path.resolve()) in resolved_roots


def test_relink_user_prompt_scenario(tmp_path):
    """Test the exact 8 missing files from user prompt in various moved subfolders."""
    # Suppose files are moved into a new episode structure
    ep_dir = tmp_path / "peter peter 53 usa sota"
    vertailu_dir = ep_dir / "vertailu" / "B-lufs20"
    vertailu_dir.mkdir(parents=True)

    f1 = vertailu_dir / "nyman a Track2-Combo 2 [mix].wav"
    f2 = vertailu_dir / "nyman b Track2-Combo 2 [mix].wav"
    f3 = vertailu_dir / "wancke a Track1-Combo 1 [mix].wav"
    f4 = vertailu_dir / "wancke b Track1-Combo 1 [mix].wav"
    f5 = ep_dir / "nyman a Track2-Combo 2.wav"
    f6 = ep_dir / "nyman b Track2-Combo 2.wav"
    f7 = ep_dir / "wancke a Track1-Combo 1.wav"
    f8 = ep_dir / "wancke b Track1-Combo 1.wav"

    for f in (f1, f2, f3, f4, f5, f6, f7, f8):
        f.write_bytes(b"RIFF dummy wav")

    # Old missing paths pointing to an old Dropbox path
    old_base = "/Users/dst/Dropbox/podcastit/peter peter/peter peter 53 usa sota - 2026-08-18"
    old_paths = [
        f"{old_base}/vertailu/B-lufs20/nyman a Track2-Combo 2 [mix].wav",
        f"{old_base}/vertailu/B-lufs20/nyman b Track2-Combo 2 [mix].wav",
        f"{old_base}/vertailu/B-lufs20/wancke a Track1-Combo 1 [mix].wav",
        f"{old_base}/vertailu/B-lufs20/wancke b Track1-Combo 1 [mix].wav",
        f"{old_base}/nyman a Track2-Combo 2.wav",
        f"{old_base}/nyman b Track2-Combo 2.wav",
        f"{old_base}/wancke a Track1-Combo 1.wav",
        f"{old_base}/wancke b Track1-Combo 1.wav",
    ]

    for old_p, expected_f in zip(old_paths, (f1, f2, f3, f4, f5, f6, f7, f8), strict=True):
        found = relink_file(old_p, search_roots=[ep_dir])
        assert found == str(expected_f.resolve()), f"Failed to match {old_p}"


def test_api_relink_endpoint(tmp_path):
    import tempfile

    from fastapi.testclient import TestClient

    from autoraffkat.server.app import AppState, create_app

    with tempfile.TemporaryDirectory() as outside_tmp:
        outside_dir = Path(outside_tmp)
        real_file = outside_dir / "wancke a Track1-Combo 1.wav"
        real_file.write_bytes(b"RIFF")

        xml_file = tmp_path / "test.fcpxml"
        xml_file.write_text("""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.10">
  <resources>
    <format id="r1" frameDuration="1/25s" width="1920" height="1080"/>
    <asset id="r2" name="wancke a Track1-Combo 1.wav" src="file:///some/distant/missing/wancke%20a%20Track1-Combo%201.wav" hasAudio="1" format="r1"/>
  </resources>
  <library>
    <event name="Event">
      <project name="Project">
        <sequence format="r1" duration="10s">
          <spine>
            <asset-clip ref="r2" offset="0s" duration="10s" format="r1"/>
          </spine>
        </sequence>
      </project>
    </event>
  </library>
</fcpxml>
""")

        state = AppState(xml_path=str(xml_file))
        state.load()
        app = create_app(state)
        client = TestClient(app)

        # First verify track is reported as missing
        state_res = client.get("/api/state").json()
        assert state_res["tracks"][0]["missing"] is True

        # Relink with explicit search dir
        res = client.post("/api/relink", json={"search_dir": str(outside_dir)})
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert data["relinked"] >= 1

        # After relink, path points to real_file
        assert state.timeline.media[0].path == str(real_file.resolve())


def _indexed(stem, ext=".wav", folder="media"):
    from autoraffkat.relink import (
        IndexedFile,
        extract_tokens_and_discriminators,
        normalize_stem,
    )

    tokens, disc = extract_tokens_and_discriminators(stem)
    return IndexedFile(
        path=Path("/") / folder / f"{stem}{ext}",
        name=f"{stem}{ext}",
        stem=stem,
        ext=ext,
        norm_stem=normalize_stem(stem),
        tokens=tokens,
        discriminators=disc,
    )


def _reference_score(cand, target_name, target_stem, target_ext,
                     target_norm, target_tokens, target_disc, target_rel_parts):
    """Vanha score_candidate sellaisenaan: karsinnan on palautettava samat luvut."""
    import difflib

    from autoraffkat.relink import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS

    if target_disc:
        for disc in target_disc:
            if disc not in cand.discriminators and disc not in cand.tokens:
                return 0.0
        for disc in cand.discriminators:
            if len(disc) == 1 and disc.isalpha() and disc not in target_disc:
                return 0.0
    if cand.name.casefold() == target_name.casefold():
        score = 1.0
    elif cand.stem.casefold() == target_stem.casefold():
        score = 0.95
    elif cand.norm_stem == target_norm:
        score = 0.90
    else:
        if not target_tokens:
            return 0.0
        common = target_tokens & cand.tokens
        if not common:
            return 0.0
        jaccard = len(common) / len(target_tokens | cand.tokens)
        seq_ratio = difflib.SequenceMatcher(None, target_norm, cand.norm_stem).ratio()
        fuzzy = 0.5 * jaccard + 0.5 * seq_ratio
        if fuzzy < 0.65:
            return 0.0
        score = 0.80 * fuzzy
    if cand.ext == target_ext:
        score += 0.05
    elif (cand.ext in AUDIO_EXTENSIONS and target_ext in AUDIO_EXTENSIONS) or (
        cand.ext in VIDEO_EXTENSIONS and target_ext in VIDEO_EXTENSIONS
    ):
        score += 0.02
    cand_parts = [p.casefold() for p in cand.path.parts]
    for rel_p in target_rel_parts:
        if rel_p.casefold() in cand_parts:
            score += 0.03
    return score


def test_score_candidate_matches_reference_on_generated_names():
    """Karsinta (jaccard-/pituus-/quick-raja) ei saa muuttaa yhtään pistettä."""
    import random

    from autoraffkat.relink import (
        extract_tokens_and_discriminators,
        normalize_stem,
        score_candidate,
    )

    words = [
        "haastattelu", "keskustelu", "jakso", "nyman", "wancke", "studio",
        "nauhoitus", "vieras", "tarina", "historia", "tiede", "kulttuuri",
        "musiikki", "aihe", "juontaja", "combo", "track", "osa", "mix",
        "a", "b", "1", "2", "53",
    ]
    rng = random.Random(20261213)
    stems = [
        " ".join(rng.choice(words) for _ in range(rng.randint(1, 7)))
        for _ in range(300)
    ]
    # Rajatapaukset käsin: jaccard tasan 3/10, tarkka nimi/kanta/normalisoitu,
    # erotinristiriita, tyhjät tokenit.
    stems += [
        "yksi kaksi kolme nelja viisi kuusi seitseman",
        "nyman a Track2-Combo 2",
        "nyman b Track2-Combo 2",
        "---",
        "haastattelu nyman studio",
    ]
    targets = [
        " ".join(rng.choice(words) for _ in range(rng.randint(1, 7)))
        for _ in range(40)
    ]
    targets += [
        "yksi kaksi kolme kahdeksan yhdeksan kymmenen",
        "nyman a Track2-Combo 2 [mix]",
        "haastattelu nyman studio",
        "---",
    ]
    checked = 0
    for target_stem in targets:
        target_norm = normalize_stem(target_stem)
        target_tokens, target_disc = extract_tokens_and_discriminators(target_stem)
        for stem in stems:
            cand = _indexed(stem, ext=rng.choice([".wav", ".mp3", ".mov"]))
            args = (
                cand,
                f"{target_stem}.wav",
                target_stem,
                ".wav",
                target_norm,
                target_tokens,
                target_disc,
                ["media", "vertailu"],
            )
            assert score_candidate(*args) == _reference_score(*args), args
            checked += 1
    assert checked == len(targets) * len(stems)


def test_score_candidate_prunes_hopeless_fuzzy_candidates(monkeypatch):
    """Toivottomat ehdokkaat eivät saa maksaa SequenceMatcher.ratio()-kutsua.

    fuzzy = 0.5*jaccard + 0.5*seq_ratio ja seq_ratio <= 1, joten jaccard
    alle 0.3 ei voi ylittää 0.65:n kynnystä; pituusraja ja quick_ratio
    rajaavat seq_ration ylhäältä samoin. Ennen karsintaa jokainen yhteisen
    tokenin jakava ehdokas maksoi täyden ratio()-laskennan.
    """
    import difflib

    import autoraffkat.relink as relink
    from autoraffkat.relink import (
        extract_tokens_and_discriminators,
        normalize_stem,
        score_candidate,
    )

    ratio_calls = 0
    real_matcher = difflib.SequenceMatcher

    class CountingMatcher(real_matcher):
        def ratio(self):
            nonlocal ratio_calls
            ratio_calls += 1
            return super().ratio()

    monkeypatch.setattr(relink.difflib, "SequenceMatcher", CountingMatcher)

    target_stem = "haastattelu nyman studio nauhoitus vieras"
    target_norm = normalize_stem(target_stem)
    target_tokens, target_disc = extract_tokens_and_discriminators(target_stem)

    def score(stem):
        return score_candidate(
            _indexed(stem),
            f"{target_stem}.wav",
            target_stem,
            ".wav",
            target_norm,
            target_tokens,
            target_disc,
            [],
        )

    # Yksi yhteinen token viidestä: jaccard 1/9, toivoton.
    for i in range(200):
        assert score(f"haastattelu aihe{i} tarina{i} historia{i} tiede{i}") == 0.0
    # Kolme yhteistä tokenia mutta moninkertainen pituus: pituusraja karsii.
    for _i in range(50):
        long_stem = "haastattelu nyman studio " + " ".join(
            f"sana{j}" for j in range(40)
        )
        assert score(long_stem) == 0.0
    assert ratio_calls == 0

    # Lähellä oleva ehdokas pisteytetään yhä oikein (ja saa maksaa ratio()n).
    assert score("haastattelu nyman studio nauhoitus vieras2") > 0.0
