"""Kirjoitus: aikajanalle ei jää aukkoja ja tulos on luettavissa takaisin."""

from fractions import Fraction
from xml.etree import ElementTree as ET

import pytest

from autoraffkat.decide import WIDE_LABEL
from autoraffkat.finalcut.read import read_fcpxml
from autoraffkat.finalcut.write import (
    WriteError,
    build_fcpxml,
    build_multicam_fcpxml,
    sanitize_role,
)
from autoraffkat.model import Segment
from autoraffkat.timeline import parse_time


def _cut(fixture_dir, name="sync.fcpxml", fd=Fraction(1, 25), settings=None):
    tl = read_fcpxml(str(fixture_dir / name))
    by_key = {m.key: m for m in tl.media}
    segments = [
        Segment("WIDE.mp4", "Laaja", 0.0, 3.3),
        Segment("CLOSE_A.mp4", "Host", 3.3, 9.77),
        Segment("CLOSE_B.mp4", "Guest", 9.77, 20.01),
        Segment("WIDE.mp4", "Laaja", 20.01, 35.0),
    ]
    xml = build_fcpxml(
        by_key,
        segments,
        [("MIC_A.wav", "Host"), ("MIC_B.wav", "Guest")],
        tl.frame_duration,
        tl.start,
        tl.start + Fraction(35),
        "Testi",
        settings=settings,
        source="jakso.fcpxml",
    )
    return tl, xml


def test_spine_has_no_gaps(fixture_dir):
    _, xml = _cut(fixture_dir)
    spine = ET.fromstring(xml).find(".//spine")
    cursor = Fraction(0)
    for clip in spine:
        assert parse_time(clip.get("offset")) == cursor
        cursor += parse_time(clip.get("duration"))
    sequence = ET.fromstring(xml).find(".//sequence")
    assert cursor == parse_time(sequence.get("duration"))


def test_cameras_lose_their_own_audio(fixture_dir):
    """Kamerat saavat spinelle puhtaan <video>-elementin ilman hasAudio-attribuuttia."""
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    by_key = {m.key: m for m in tl.media}
    by_key["WIDE.mp4"].has_audio = True
    segments = [Segment("WIDE.mp4", "Laaja", 0.0, 10.0)]
    xml = build_fcpxml(
        by_key,
        segments,
        [("MIC_A.wav", "Host")],
        tl.frame_duration,
        Fraction(0),
        Fraction(10),
        "Testi",
    )
    root = ET.fromstring(xml)
    clip = root.find(".//spine/video")
    assert clip is not None
    wide_asset = root.find(".//resources/asset[@name='WIDE.mp4']")
    assert wide_asset.get("hasAudio") is None


def test_mics_are_connected_with_roles(fixture_dir):
    _, xml = _cut(fixture_dir)
    first = ET.fromstring(xml).find(".//spine/*")
    mics = first.findall("asset-clip")
    assert [m.get("lane") for m in mics] == ["-1", "-2"]
    assert [m.get("audioRole") for m in mics] == ["dialogue.Host", "dialogue.Guest"]
    assert all(parse_time(m.get("duration")) == 35 for m in mics)


def test_output_reads_back(fixture_dir, tmp_path):
    """Vietyä XML:ää on voitava lukea samalla lukijalla."""
    tl, xml = _cut(fixture_dir)
    path = tmp_path / "out.fcpxml"
    path.write_text(xml, encoding="utf-8")
    again = read_fcpxml(str(path))
    assert again.kind == "project"
    assert again.frame_duration == tl.frame_duration
    assert {m.key for m in again.media} == {
        "WIDE.mp4",
        "CLOSE_A.mp4",
        "CLOSE_B.mp4",
        "MIC_A.wav",
        "MIC_B.wav",
    }


def test_subframe_cuts_are_quantized(fixture_dir):
    """Puolikkaan kehyksen kohdalle osuvat leikkaukset eivät saa mennä päällekkäin."""
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    by_key = {m.key: m for m in tl.media}
    segments, t = [], 0.0
    while t < 30.0:
        segments.append(
            Segment(
                "WIDE.mp4" if len(segments) % 2 else "CLOSE_A.mp4", "x", t, t + 0.019
            )
        )
        t += 0.019
    segments[-1].end = 30.0
    xml = build_fcpxml(
        by_key, segments, [], tl.frame_duration, Fraction(0), Fraction(30), "Tiheä"
    )
    spine = ET.fromstring(xml).find(".//spine")
    cursor = Fraction(0)
    for clip in spine:
        assert parse_time(clip.get("offset")) == cursor
        assert parse_time(clip.get("duration")) > 0
        cursor += parse_time(clip.get("duration"))
    assert cursor == 30


def test_cuts_before_program_start_are_dropped(fixture_dir):
    """Ohjelma-alueen alkua edeltävät leikkaukset eivät saa jäädä yhden
    kehyksen kuviksi alueen alkuun.

    pp 60 (2026-12-04): alue 2400 s:sta alkaen kirjoitti 297 yhden kehyksen
    kuvaa, eli 11,9 s välkettä jokaisen ruudun vaihtuessa — yksi jokaista
    alkua edeltänyttä leikkausta kohti.
    """
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    by_key = {m.key: m for m in tl.media}
    segments = [
        Segment("WIDE.mp4", "Laaja", 0.0, 3.3),
        Segment("CLOSE_A.mp4", "Host", 3.3, 9.77),
        Segment("CLOSE_B.mp4", "Guest", 9.77, 20.0),
        Segment("WIDE.mp4", "Laaja", 20.0, 35.0),
    ]
    xml = build_fcpxml(
        by_key, segments, [], tl.frame_duration,
        tl.start + Fraction(15), tl.start + Fraction(30), "Alue",
    )
    spine = ET.fromstring(xml).find(".//spine")
    durations = [parse_time(clip.get("duration")) for clip in spine]
    assert durations == [Fraction(5), Fraction(10)]


def test_empty_segments_refused(fixture_dir):
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    with pytest.raises(WriteError):
        build_fcpxml(
            {m.key: m for m in tl.media},
            [],
            [],
            tl.frame_duration,
            Fraction(0),
            Fraction(10),
            "Tyhjä",
        )


def test_role_sanitizing():
    assert sanitize_role("Host") == "Host"
    assert sanitize_role("Host.S") == "Host S"
    assert sanitize_role("  ") == "Puhuja"


# ------------------------------------------------------------------ multicam


def _multicam_cut(fixture_dir, segments=None, settings=None, pans=None,
                  ducks=None, reframer=None, shots=None):
    """Monikameraleikkaus fixturesta. Kolmas kuva ylittää osien rajan 18 s."""
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    segments = segments or [
        Segment("WIDE", "Laaja", 0.0, 4.0),
        Segment("CLOSE_A", "Host", 4.0, 12.0),
        Segment("CLOSE_B", "Guest", 12.0, 30.0),
        Segment("WIDE", "Laaja", 30.0, 36.0),
    ]
    xml = build_multicam_fcpxml(
        tl,
        segments,
        [("host Track1", "Host"), ("guest Track2", "Guest")],
        Fraction(0),
        Fraction(36),
        "Monikameratesti",
        settings=settings,
        source="multicam.fcpxml",
        pans=pans,
        ducks=ducks,
        reframer=reframer,
        shots=shots,
    )
    return tl, xml


def test_multicam_output_is_mc_clips(fixture_dir):
    _, xml = _multicam_cut(fixture_dir)
    spine = ET.fromstring(xml).find(".//spine")
    assert [c.tag for c in spine] == ["mc-clip"] * 5  # rajaylitys pilkkoutui
    cursor = Fraction(0)
    for clip in spine:
        assert parse_time(clip.get("offset")) == cursor
        cursor += parse_time(clip.get("duration"))
    assert cursor == 36


def test_multicam_shot_splits_at_part_boundary(fixture_dir):
    """Sama kuva osien yli on kaksi klippiä: eri multicam, eri angleID."""
    _, xml = _multicam_cut(fixture_dir)
    clips = ET.fromstring(xml).findall(".//spine/mc-clip")
    crossing = [c for c in clips if c.get("name", "").startswith("Guest")]
    assert len(crossing) == 2
    assert [c.get("ref") for c in crossing] == ["mA", "mB"]
    assert parse_time(crossing[0].get("duration")) == 6  # 12 s -> 18 s
    assert parse_time(crossing[1].get("offset")) == 18
    # Osan B klippi alkaa multicamin omasta ajasta 18 s, ei nollasta.
    assert parse_time(crossing[1].get("start")) == 18
    video = [c.find('mc-source[@srcEnable="video"]').get("angleID") for c in crossing]
    assert video[0] != video[1]


def test_multicam_mic_angles_get_speaker_roles(fixture_dir):
    _, xml = _multicam_cut(fixture_dir)
    clip = ET.fromstring(xml).find(".//spine/mc-clip")
    audio = clip.findall('mc-source[@srcEnable="audio"]')
    assert [a.find("audio-role-source").get("role") for a in audio] == [
        "dialogue.Host",
        "dialogue.Guest",
    ]
    # Kuvakulman oma ääni jää pois päältä, kuten Final Cut sen kirjoittaa.
    video = clip.find('mc-source[@srcEnable="video"]')
    assert video.find("audio-role-source").get("active") == "0"


def test_multicam_output_reads_back(fixture_dir, tmp_path):
    """Vietyä monikameraleikkausta on voitava lukea samalla lukijalla."""
    tl, xml = _multicam_cut(fixture_dir)
    path = tmp_path / "out.fcpxml"
    path.write_text(xml, encoding="utf-8")
    again = read_fcpxml(str(path))
    assert again.kind == "multicam"
    assert again.frame_duration == tl.frame_duration
    assert [t.key for t in again.tracks] == [t.key for t in tl.tracks]


# --------------------------------------------------------- projektin tcStart


_TC_START_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<fcpxml version="1.10">
  <resources>
    <format id="r1" name="FFVideoFormat1080p25" frameDuration="1/25s"
            width="1920" height="1080"/>
    <asset id="r2" name="WIDE" start="0s" duration="40s"
           hasVideo="1" format="r1" videoSources="1"/>
    <media id="m1" name="A-osa">
      <multicam format="r1" tcStart="0s" tcFormat="NDF">
        <mc-angle name="Wide" angleID="a1">
          <asset-clip ref="r2" offset="0s" name="WIDE" start="0s"
                      duration="40s"/>
        </mc-angle>
      </multicam>
    </media>
  </resources>
  <library>
    <event name="Testi">
      <project name="Monikamera">
        <sequence format="r1" duration="40s" tcStart="3600s" tcFormat="NDF"
                   audioLayout="stereo" audioRate="48k">
          <spine>
            <mc-clip ref="m1" offset="3600s" name="A-osa" start="0s"
                     duration="40s">
              <mc-source angleID="a1" srcEnable="video">
                <audio-role-source role="dialogue.dialogue-1" active="0"/>
              </mc-source>
            </mc-clip>
          </spine>
        </sequence>
      </project>
    </event>
  </library>
</fcpxml>"""


def _tc_start_timeline(tmp_path):
    path = tmp_path / "tc_start.fcpxml"
    path.write_text(_TC_START_XML, encoding="utf-8")
    return read_fcpxml(str(path))


def test_reader_captures_the_projects_tc_start(tmp_path):
    """Lähdeprojektin ``tcStart`` on luettava talteen, ei vain käytettävä

    kerran offsettien nollaamiseen. Vienti tarvitsee sen, jotta tuloksen
    aikaviiva alkaa samasta aloitus-timecodesta kuin lähde.
    """
    tl = _tc_start_timeline(tmp_path)
    assert tl.tc_start == Fraction(3600)
    # Sisäinen aikajana on silti nollapohjainen: tcStart on jo vähennetty.
    assert tl.media[0].placements[0].offset == 0


def test_multicam_export_respects_the_source_tc_start(tmp_path):
    """Vienti ei saa nollata alkuperäisen projektin aloitus-timecodea.

    Ennen korjausta ``build_multicam_fcpxml`` kirjoitti aina
    ``tcStart="0s"`` riippumatta lähteestä, jolloin tuonti Final Cutiin
    näytti eri aloitusaikakoodin kuin alkuperäinen projekti.
    """
    tl = _tc_start_timeline(tmp_path)
    xml = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 40.0)],
        [],
        Fraction(0),
        Fraction(40),
        "Aikakoodi",
        source="tc_start.fcpxml",
    )
    root = ET.fromstring(xml)
    sequence = root.find(".//sequence")
    assert parse_time(sequence.get("tcStart")) == Fraction(3600)
    clip = root.find(".//spine/mc-clip")
    assert parse_time(clip.get("offset")) == Fraction(3600)

    # Ja tuloksen on luettava takaisin samaksi sisäiseksi aikajanaksi.
    out_path = tmp_path / "out.fcpxml"
    out_path.write_text(xml, encoding="utf-8")
    again = read_fcpxml(str(out_path))
    assert again.tc_start == Fraction(3600)
    assert again.media[0].placements[0].offset == 0


def test_multicam_refuses_a_plain_timeline(fixture_dir):
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    with pytest.raises(WriteError):
        build_multicam_fcpxml(
            tl,
            [Segment("WIDE.mp4", "Laaja", 0.0, 5.0)],
            [],
            Fraction(0),
            Fraction(5),
            "Ei monikameraa",
        )


# --------------------------------------------------- Final Cutin oma mittapuu


def test_multicam_output_passes_the_fcp_dtd(fixture_dir, validate_fcpxml):
    """Oma lukija hyväksyy enemmän kuin tuonti; DTD on se raja joka ratkaisee.

    Tämä testi on olemassa siksi, että ``mc-clip``iin kirjoitettiin kerran
    ``tcFormat``, jota DTD ei tunne. Lukija ei siitä välittänyt, Final Cut
    hylkäsi koko tiedoston.
    """
    _, xml = _multicam_cut(fixture_dir)
    validate_fcpxml(xml, "multicam.fcpxml")


def test_flat_output_passes_the_fcp_dtd(fixture_dir, validate_fcpxml):
    _, xml = _cut(fixture_dir)
    validate_fcpxml(xml, "flat.fcpxml")


def test_multicam_gap_output_passes_the_fcp_dtd(fixture_dir, validate_fcpxml):
    """Osien väliin jäävä aukko on omaa merkintäänsä, ei mc-clip."""
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    # Ohjelma jatkuu multicamien loputtua, joten loppuun tulee <gap>.
    segments = [
        Segment("WIDE", "Laaja", 0.0, 36.0),
        Segment("CLOSE_A", "Host", 36.0, 44.0),
    ]
    xml = build_multicam_fcpxml(
        tl, segments, [("host Track1", "Host")], Fraction(0), Fraction(44), "Aukolla"
    )
    assert "<gap" in xml
    validate_fcpxml(xml, "gap.fcpxml")


# ------------------------------------------------------- käsitelty ääni


def test_replacement_redirects_and_drops_the_bookmark():
    """``<bookmark>`` voittaa ``src``:n, joten sen on lähdettävä.

    Ilman poistoa Final Cut avaisi alkuperäisen käsittelemättömän tiedoston
    eikä kertoisi siitä mitään.
    """
    from autoraffkat.finalcut.write import _redirect_asset

    asset = ET.fromstring(
        '<asset id="r3"><media-rep kind="original-media" src="file:///a/vanha.wav">'
        "<bookmark>Ym9va21hcms=</bookmark></media-rep></asset>"
    )
    _redirect_asset(asset, "/a/uusi [mix].wav")
    rep = asset.find("media-rep")
    assert rep.get("src") == "file:///a/uusi%20%5Bmix%5D.wav"
    assert rep.find("bookmark") is None


def test_multicam_export_uses_the_processed_audio(fixture_dir, validate_fcpxml):
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    replacements = {
        k: f"/mix/{k[:-4]} [mix].wav" for k in tl.media_by_key() if k.endswith(".wav")
    }
    xml = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 36.0)],
        [("host Track1", "Host")],
        Fraction(0),
        Fraction(36),
        "Käsitelty",
        replacements=replacements,
    )
    assert xml.count("%5Bmix%5D.wav") == len(replacements)
    # Kameroihin ei kosketa: kuva tulee yhä alkuperäisistä tiedostoista.
    assert "WIDE 01.mp4" in xml
    validate_fcpxml(xml, "mixed.fcpxml")


def test_multicam_export_keeps_the_raw_audio_as_a_muted_angle(
    fixture_dir, validate_fcpxml
):
    """Käsitelty soi, raaka on rinnalla vaimennettuna.

    Ohjaus vie alkuperäisen viittauksen mennessään, ja liitännäisen jäljen
    kuulee vasta Final Cutissa — jolloin leikkaus on jo tehty. Kaksoiskulma on
    se paluutie, jota uusi vienti ei anna.
    """
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    replacements = {
        k: f"/mix/{k[:-4]} [mix].wav" for k in tl.media_by_key() if k.endswith(".wav")
    }
    xml = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 36.0)],
        [("host Track1", "Host")],
        Fraction(0),
        Fraction(36),
        "Käsitelty",
        replacements=replacements,
    )
    root = ET.fromstring(xml)
    clip = root.find(".//spine/mc-clip")
    live = [
        (a.get("angleID"), a.find("audio-role-source"))
        for a in clip.findall('mc-source[@srcEnable="audio"]')
    ]
    # Mykkä kulma on «none», ei «audio» + active="0". Final Cut ei kirjoita
    # jälkimmäistä koskaan ja ratkaisee ristiriidan srcEnablen hyväksi, eli
    # kulma soi vaikka rooli sanoo toista.
    muted = [
        (a.get("angleID"), a.find("audio-role-source"))
        for a in clip.findall('mc-source[@srcEnable="none"]')
    ]
    assert [r.get("role") for _, r in live] == ["dialogue.Host"]
    assert [r.get("role") for _, r in muted] == ["dialogue.Host raw"]
    assert all(r.get("active") == "0" for _, r in muted)
    assert all(r.get("active") != "0" for _, r in live)
    # Kaksonen on eri kulma, ei sama kahdesti.
    assert live[0][0] != muted[0][0]

    # Käsitelty on siinä kulmassa jota soitetaan, raaka kaksosessa.
    assets = {a.get("id"): a for a in root.iter("asset")}

    def src_of(angle_id):
        angle = next(a for a in root.iter("mc-angle") if a.get("angleID") == angle_id)
        ref = next(c.get("ref") for c in angle.iter() if c.get("ref") in assets)
        return assets[ref].find("media-rep").get("src")

    assert "%5Bmix%5D" in src_of(live[0][0])
    assert "%5Bmix%5D" not in src_of(muted[0][0])
    validate_fcpxml(xml, "raw-twin.fcpxml")


def test_the_angle_carries_the_role_its_mc_source_names(fixture_dir):
    """``mc-source`` nimeää roolin; kulman on kannettava sitä.

    Kulma kopioidaan lähteestä, joten sen ääni jää Final Cutin
    oletusaliroolille ``dialogue.dialogue-1``. Jos ``mc-source`` viittaa
    puhujakohtaiseen aliroolin jota kulmassa ei ole, mitään ei tapahdu: XML
    kelpaa DTD:lle, tuonti onnistuu, eikä ``active="0"`` osu mihinkään.
    Raaka kaksonen soi käsitellyn päällä, ja sen kuulee vasta kuuntelemalla.

    Näin kävi kerran oikeassa jaksossa.
    """
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    replacements = {
        k: f"/mix/{k[:-4]} [mix].wav" for k in tl.media_by_key() if k.endswith(".wav")
    }
    xml = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 36.0)],
        [("host Track1", "Host")],
        Fraction(0),
        Fraction(36),
        "Roolit",
        replacements=replacements,
    )
    root = ET.fromstring(xml)
    by_angle = {a.get("angleID"): a for a in root.iter("mc-angle")}
    named = [
        (src.get("angleID"), src.find("audio-role-source").get("role"))
        for src in root.iter("mc-source")
        if src.get("srcEnable") == "audio" and src.find("audio-role-source") is not None
    ]
    assert named, "mikkikulmia ei löytynyt"
    for angle_id, role in named:
        angle = by_angle[angle_id]
        carried = {c.get("audioRole") for c in angle.iter() if c.get("audioRole")}
        assert carried == {role}, (
            f"kulma {angle.get('name')!r} kantaa roolia {carried} mutta "
            f"mc-source viittaa rooliin {role!r}"
        )


def test_a_redirected_asset_stops_claiming_to_be_the_old_media(fixture_dir):
    """``uid`` voittaa ``src``:n, aivan kuten ``bookmark``.

    Final Cut tunnistaa median tunnuksesta eikä polusta. Jos käsitelty
    tiedosto kantaa alkuperäisen tunnusta, se väittää olevansa sama media —
    ja koska raaka kaksonen kantaa samaa tunnusta ja lisäksi bookmarkin,
    Final Cut yhdistää ne ja valitsee raa'an.

    Vienti kuulosti silloin oikealta mutta mittasi -43 LUFS: jokainen
    «käsitelty» kulma soitti raakaa ääntä, eikä mikään kertonut siitä.
    """
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    replacements = {
        k: f"/mix/{k[:-4]} [mix].wav" for k in tl.media_by_key() if k.endswith(".wav")
    }
    xml = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 36.0)],
        [("host Track1", "Host")],
        Fraction(0),
        Fraction(36),
        "Tunnukset",
        replacements=replacements,
    )
    root = ET.fromstring(xml)
    processed, raw = [], []
    for asset in root.iter("asset"):
        rep = asset.find("media-rep")
        if rep is None or not rep.get("src", "").endswith(".wav"):
            continue
        (processed if "%5Bmix%5D" in rep.get("src") else raw).append(asset)
    assert processed and raw

    for asset in processed:
        assert "uid" not in asset.attrib, (
            f"käsitelty {asset.get('name')!r} väittää yhä olevansa vanha media"
        )
        assert asset.find("media-rep").find("bookmark") is None

    # Kaksonen saa pitää tunnuksensa: se osoittaa oikeasti alkuperäiseen.
    used = {a.get("uid") for a in raw if a.get("uid")}
    assert not (used & {a.get("uid") for a in processed if a.get("uid")})


def test_the_role_is_on_the_channel_source_not_only_the_attribute(
    fixture_dir, validate_fcpxml
):
    """``audioRole`` yksin ei riitä monikameran kulmassa.

    Final Cut ohittaa sen ja jättää kulman oletusaliroolille
    «Dialogue-1» — mitattu tuomalla molemmat versiot sisään. Toimiva tapa on
    ``<audio-channel-source>``, joka nimeää komponentin kanavittain. Ilman
    sitä puhujakohtaisia rooleja ei ole, eikä ``mc-source``in nimeämää
    roolia ole olemassa siinä kulmassa johon se viittaa.
    """
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    replacements = {
        k: f"/mix/{k[:-4]} [mix].wav" for k in tl.media_by_key() if k.endswith(".wav")
    }
    xml = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 36.0)],
        [("host Track1", "Host")],
        Fraction(0),
        Fraction(36),
        "Kanavaroolit",
        replacements=replacements,
    )
    root = ET.fromstring(xml)
    named = {}
    for src in root.iter("mc-source"):
        source = src.find("audio-role-source")
        if source is not None and source.get("role") != "dialogue.dialogue-1":
            named[src.get("angleID")] = source.get("role")
    assert named, "mikkikulmia ei löytynyt"

    for angle in root.iter("mc-angle"):
        role = named.get(angle.get("angleID"))
        if not role:
            continue
        sources = list(angle.iter("audio-channel-source"))
        assert sources, f"kulmalta {angle.get('name')!r} puuttuu audio-channel-source"
        assert {s.get("role") for s in sources} == {role}
        # Kanavat luetellaan assetin mukaan; monosta tulee "1".
        assert all(s.get("srcCh") for s in sources)
    validate_fcpxml(xml, "channel-roles.fcpxml")


def test_raw_twin_only_appears_for_processed_tracks(fixture_dir):
    """Ilman käsittelyä ei ole mitään mistä varmistua: ei kaksosta."""
    _, xml = _multicam_cut(fixture_dir)
    assert "-raw" not in xml
    assert ET.fromstring(xml).find(".//spine/mc-clip") is not None


def test_multicam_room_tone_is_one_lane_with_its_own_role(fixture_dir, validate_fcpxml):
    """Tilaääni ei ole kulma vaan liitetty klippi: kuva vaihtuu, ääni jatkuu."""
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    room = [
        (k, f"/mix/{k[:-4]} [room].wav")
        for k in tl.media_by_key()
        if k.startswith("WIDE")
    ]
    xml = build_multicam_fcpxml(
        tl,
        [
            Segment("CLOSE_A", "Host", 0.0, 18.0),
            Segment("CLOSE_B", "Guest", 18.0, 36.0),
        ],
        [("host Track1", "Host")],
        Fraction(0),
        Fraction(36),
        "Tilaäänellä",
        room=room,
    )
    root = ET.fromstring(xml)
    clips = root.findall(".//mc-clip/asset-clip")
    assert len(clips) == len(room)
    # Osat eivät mene päällekkäin, joten ne kuuluvat samalle lanelle.
    assert {c.get("lane") for c in clips} == {"-1"}
    assert {c.get("audioRole") for c in clips} == {"effects.Tilaääni"}
    # Molemmat liitetään ensimmäiseen klippiin, ei omiinsa.
    hosts = [
        c for c in root.findall(".//spine/mc-clip") if c.find("asset-clip") is not None
    ]
    assert len(hosts) == 1
    validate_fcpxml(xml, "room.fcpxml")


def test_room_asset_has_no_video(fixture_dir):
    """Tilaääni on WAV, joten sen assetissa ei saa luvata kuvaa."""
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    room = [
        (k, f"/mix/{k[:-4]} [room].wav")
        for k in tl.media_by_key()
        if k.startswith("WIDE 01")
    ]
    xml = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 36.0)],
        [],
        Fraction(0),
        Fraction(36),
        "Tilaääni",
        room=room,
    )
    asset = next(
        a
        for a in ET.fromstring(xml).iter("asset")
        if (a.get("name") or "").endswith("tilaääni")
    )
    assert asset.get("hasAudio") == "1"
    assert asset.get("hasVideo") is None and asset.get("format") is None


def test_flat_export_uses_the_processed_audio(fixture_dir, validate_fcpxml):
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    by_key = {m.key: m for m in tl.media}
    xml = build_fcpxml(
        by_key,
        [Segment("WIDE.mp4", "Laaja", 0.0, 20.0)],
        [("MIC_A.wav", "Host")],
        tl.frame_duration,
        Fraction(0),
        Fraction(20),
        "Käsitelty",
        replacements={"MIC_A.wav": "/mix/MIC_A [mix].wav"},
    )
    assert "MIC_A%20%5Bmix%5D.wav" in xml
    assert "WIDE.mp4" in xml
    validate_fcpxml(xml, "flat-mixed.fcpxml")


def test_flat_export_keeps_the_raw_audio_on_a_disabled_lane(
    fixture_dir, validate_fcpxml
):
    """Littanassa kaksonen on lane, ei kulma — muuten sama sääntö.

    Kaksoset menevät alimmille laneille, jotta käsittelyn kytkeminen päälle ei
    siirrä sitä mikkiä jota leikkaaja katsoo lanella −1.
    """
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    by_key = {m.key: m for m in tl.media}
    xml = build_fcpxml(
        by_key,
        [Segment("WIDE.mp4", "Laaja", 0.0, 20.0)],
        [("MIC_A.wav", "Host"), ("MIC_B.wav", "Guest")],
        tl.frame_duration,
        Fraction(0),
        Fraction(20),
        "Käsitelty",
        replacements={"MIC_A.wav": "/mix/MIC_A [mix].wav"},
    )
    root = ET.fromstring(xml)
    attached = root.findall(".//spine/*/asset-clip")
    lanes = {c.get("audioRole"): c.get("lane") for c in attached}
    # Kaksonen on viimeisenä: lomitettuna se olisi lanella −2 ja työntäisi
    # Guestin alas pelkästään siksi että Hostin ääni käsiteltiin.
    assert lanes["dialogue.Host"] == "-1"
    assert lanes["dialogue.Guest"] == "-2"
    assert lanes["dialogue.Host raw"] == "-3"

    raw = next(c for c in attached if c.get("audioRole") == "dialogue.Host raw")
    assert raw.get("enabled") == "0"
    # Vain käsitelty saa kaksosen: MIC_B meni läpi raakana eikä tarvitse sitä.
    assert "dialogue.Guest raw" not in lanes

    # Kaksonen osoittaa alkuperäiseen, käsitelty ei.
    assets = {a.get("id"): a for a in root.iter("asset")}

    def src_of(clip):
        return assets[clip.get("ref")].find("media-rep").get("src")

    live = next(c for c in attached if c.get("audioRole") == "dialogue.Host")
    assert "%5Bmix%5D" in src_of(live)
    assert "%5Bmix%5D" not in src_of(raw)
    assert raw.get("start") == live.get("start")
    assert raw.get("duration") == live.get("duration")
    assert raw.get("offset") == live.get("offset")
    validate_fcpxml(xml, "flat-raw.fcpxml")


def test_flat_raw_twin_only_appears_for_processed_tracks(fixture_dir):
    """Ilman käsittelyä ei ole mitään mistä varmistua: ei kaksosta."""
    _, xml = _cut(fixture_dir)
    assert " raw" not in xml
    assert 'enabled="0"' not in xml


def test_room_asset_declares_mono(fixture_dir):
    """Tilaääni kirjoitetaan monona, joten assetti ei saa luvata stereota."""
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    room = [
        (k, f"/mix/{k[:-4]} [room].wav")
        for k in tl.media_by_key()
        if k.startswith("WIDE 01")
    ]
    xml = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 36.0)],
        [],
        Fraction(0),
        Fraction(36),
        "Mono",
        room=room,
    )
    asset = next(
        a
        for a in ET.fromstring(xml).iter("asset")
        if (a.get("name") or "").endswith("tilaääni")
    )
    assert asset.get("audioChannels") == "1"
    assert asset.get("audioSources") == "1"


# ------------------------------------------------------ säätimet mukaan XML:ään


def _settings():
    from autoraffkat.model import Globals, TrackConfig
    from autoraffkat.project import ProjectSettings

    settings = ProjectSettings(
        tracks={"MIC_A.wav": TrackConfig(role="mic", speaker="Host", gain_db=-3.0)},
        globals=Globals(rhythm="hectic", min_shot=1.4, overlap_rule="louder",
                        movement=True),
    )
    settings.audio.enabled = True
    return settings


def test_sequence_children_stay_in_dtd_order(fixture_dir):
    """DTD: ``sequence (note?, spine, metadata?)``. Järjestys on osa sääntöä."""
    _, xml = _cut(fixture_dir, settings=_settings())
    sequence = ET.fromstring(xml).find(".//sequence")
    assert [c.tag for c in sequence] == ["note", "spine", "metadata"]


def test_note_says_what_the_settings_were(fixture_dir):
    """Notes-kenttä on se paikka jonka Final Cut näyttää ilman kaivamista."""
    _, xml = _cut(fixture_dir, settings=_settings())
    note = ET.fromstring(xml).find(".//sequence/note").text
    assert "autoraffkat" in note
    assert "1.4" in note  # lyhin kuva
    assert "valekamera" in note  # mikroliike päällä


def test_metadata_carries_every_setting_back(fixture_dir):
    """Koko asetusjoukko on luettavissa viennistä, ei vain tiivistelmä."""
    import json

    from autoraffkat.project import ProjectSettings

    settings = _settings()
    _, xml = _cut(fixture_dir, settings=settings)
    md = {
        m.get("key"): m.get("value")
        for m in ET.fromstring(xml).findall(".//sequence/metadata/md")
    }
    assert md["fi.autoraffkat.rhythm"] == "hectic"
    assert md["fi.autoraffkat.min_shot"] == "1.4"
    assert md["fi.autoraffkat.overlap_rule"] == "louder"
    assert md["fi.autoraffkat.movement"] == "1"
    assert md["fi.autoraffkat.audio.enabled"] == "1"
    assert md["fi.autoraffkat.source"] == "jakso.fcpxml"

    again = ProjectSettings.from_json(json.loads(md["fi.autoraffkat.settings"]))
    assert again.to_json() == settings.to_json()


def test_settings_are_optional(fixture_dir):
    """Ilman asetuksia vienti on entisensä."""
    _, xml = _cut(fixture_dir)
    sequence = ET.fromstring(xml).find(".//sequence")
    assert [c.tag for c in sequence] == ["spine"]


def test_multicam_sequence_carries_the_settings(fixture_dir):
    _, xml = _multicam_cut(fixture_dir, settings=_settings())
    sequence = ET.fromstring(xml).find(".//sequence")
    assert [c.tag for c in sequence] == ["note", "spine", "metadata"]
    assert (
        sequence.find("metadata/md[@key='fi.autoraffkat.rhythm']").get("value")
        == "hectic"
    )


def test_settings_output_passes_the_fcp_dtd(fixture_dir, validate_fcpxml):
    _, xml = _multicam_cut(fixture_dir, settings=_settings())
    validate_fcpxml(xml, "settings.fcpxml")


# ---------------------------------------------------------------- reaktiot


def _roles_for(tl):
    from autoraffkat.analysis import resolve_roles
    from autoraffkat.model import ROLE_CLOSE, ROLE_MIC, ROLE_WIDE, TrackConfig

    return resolve_roles(tl, {
        "WIDE": TrackConfig(role=ROLE_WIDE),
        "CLOSE_A": TrackConfig(role=ROLE_CLOSE, speaker="Host"),
        "CLOSE_B": TrackConfig(role=ROLE_CLOSE, speaker="Guest"),
        "host Track1": TrackConfig(role=ROLE_MIC, speaker="Host"),
        "guest Track2": TrackConfig(role=ROLE_MIC, speaker="Guest"),
    })


def _with_reactions(fixture_dir, spans, settings=None, reframer=None):
    from autoraffkat.reactions import Reaction

    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    xml = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 4.0),
         Segment("CLOSE_A", "Host", 4.0, 36.0)],
        [("host Track1", "Host"), ("guest Track2", "Guest")],
        Fraction(0), Fraction(36), "Reaktiotesti",
        source="multicam.fcpxml",
        reactions=[Reaction(*s) for s in spans],
        roles=_roles_for(tl),
        settings=settings,
        reframer=reframer,
    )
    return tl, xml


def test_a_vertical_reaction_shot_is_filled_and_framed(fixture_dir):
    """Pystyviennissä reaktiokuva ei saa jäädä 16:9-kaistaleena keskelle
    ruutua: ilman täyttöä tai rajausta se tuli pystykuvan päälle letterboxina
    (hmh hannes vertical v3, 2026-09-25).

    Kun reaktio ja pohjakuva ovat ruudulla yhtä aikaa, reaktio on pinon
    puolikas: 1080×960 paneeli, johon kuva kehystetään kasvoihin kuten
    asettelun paneelikin. Aiempi vakiorajaus keskeltä jätti kasvot kehyksen
    ulkopuolelle (pp 57, 2026-10-16: pään yläosa ja kasvojen reuna poissa).
    """
    stub = _StubReframer(scale=1.0, pos_x=0.0)
    _, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1)],
                             settings=_vertical_settings(), reframer=stub)
    root = ET.fromstring(xml)
    ref = next(c for c in root.iter("ref-clip") if "reaktio" in (c.get("name") or ""))
    # Paneelin paikka on yhdistelmän ulkoinen sijainti.
    assert abs(abs(_transform_of(ref)[2]) - 25.0) < 0.01
    media = next(m for m in root.iter("media") if m.get("id") == ref.get("ref"))
    source = media.find(".//mc-source")
    assert source.find("adjust-conform").get("type") == "none"
    # Ei rajausta (2026-11-19): 1080×960-paneeli on peittävä tasainen
    # skaala 0,8889 ja ikkuna välittyy sijainnilla.
    assert source.find("adjust-crop") is None
    scale, px, _py = _transform_of(source)
    assert scale == "0.888889 0.888889"
    assert abs(px) < 0.01   # keskitetty ikkuna: ei x-siirtoa
    # Reaktion kuvaa kysytään kehystäjältä paneelin kehyksellä.
    assert (1080, 960) in stub.frames


def test_a_stack_half_follows_the_face_not_the_centre(fixture_dir):
    """Kasvot oikealla (``pos_x`` 20): ikkuna siirtyy lähteessä, rajaus on
    epäsymmetrinen ja kasvot jäävät paneeliin. Ennen jokainen neliö otettiin
    lähteen keskeltä, joten kameran reunaan istuva kasvo leikkautui."""
    from autoraffkat import layout

    stub = _StubReframer(scale=1.5, pos_x=20.0)
    _, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1)],
                             settings=_vertical_settings(), reframer=stub)
    root = ET.fromstring(xml)
    ref = next(c for c in root.iter("ref-clip") if "reaktio" in (c.get("name") or ""))
    media = next(m for m in root.iter("media") if m.get("id") == ref.get("ref"))
    source = media.find(".//mc-source")
    assert source.find("adjust-crop") is None
    window = layout.window_of(1920, 1080, 1080, 960, 1.5, 20.0, 0.0)
    cx = window[0] + window[2] / 2
    scale, px, _py = _transform_of(source)
    # Kehystäjän zoomi kuuluu skaalaan: peittävä × 1,5 (Devin Review
    # 2026-11-20: zoomi putosi viennistä, MP4 säilytti sen). Keskitys on
    # yhdistelmän omassa kehyksessä (960 px = 9,6/%).
    s = 960 / 1080 * 1.5
    assert scale == "1.33333 1.33333"
    assert abs(px - (-(cx - 960) * s / 9.6)) < 0.01
    assert abs(px) > 1.0   # kasvot ohjaavat, ei keskikohta


def test_a_stack_reaction_is_a_panel_sized_compound_that_clips(fixture_dir):
    """Devin Review #252 (2026-11-20): paneeli ei ole Final Cutissa rajaus —
    ilman ``adjust-crop``ia vain projektin reunat leikkaavat, joten zoomattu
    kuva vuotaa naapuripaneeliin. Paneelikuvat ovat nyt paneelinkokoisia
    yhdistelmäklippejä: yhdistelmän oma kehys leikkaa yli menevän osan.
    Rakenne on Final Cutin oma (``<media><sequence>`` + ``<ref-clip>``,
    sama kuin ``_compound_audio``)."""
    from autoraffkat import layout

    stub = _StubReframer(scale=1.5, pos_x=20.0)
    _, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1)],
                             settings=_vertical_settings(), reframer=stub)
    root = ET.fromstring(xml)
    ref = next(c for c in root.iter("ref-clip")
               if "reaktio" in (c.get("name") or ""))
    assert ref.find("mc-source") is None   # kulma on yhdistelmän sisällä
    outer = ref.find("adjust-transform").get("position").split()
    assert abs(abs(float(outer[1])) - 25.0) < 0.01   # paneelin keskipiste
    media = next(m for m in root.iter("media") if m.get("id") == ref.get("ref"))
    seq = media.find("sequence")
    fmt = root.find(f".//format[@id='{seq.get('format')}']")
    assert (fmt.get("width"), fmt.get("height")) == ("1080", "960")
    source = seq.find(".//mc-source")
    assert source.find("adjust-crop") is None
    scale, px, _py = _transform_of(source)
    assert scale == "1.33333 1.33333"   # peittävä × zoomi (sama kuin ulkona)
    # Ikkunan keskitys on nyt paneelin yksiköissä (960 px = 9,6/%).
    window = layout.window_of(1920, 1080, 1080, 960, 1.5, 20.0, 0.0)
    cx = window[0] + window[2] / 2
    assert abs(px - (-(cx - 960) * (960 / 1080 * 1.5) / 9.6)) < 0.01



def test_compound_audio_stays_on_the_base_clip_with_a_stacked_reaction(fixture_dir):
    """Devin Review #252 (2026-11-20): pystyvienti + äänen yhdistelmä +
    pinottu reaktio. Liitos etsi ensimmäisen ``<keyword``-rivin syvyyttä
    katsomatta, ja pinoreaktion ``ref-clip``issä on oma avainsanansa ennen
    pohjan puhuja-avainsanaa — kaista meni reaktion sisään, jonka paikallinen
    aika alkaa nollasta, joten ohjelma ääni alkoi vasta reaktion kohdalta.
    Kaistan on oltava pohjaklipin SUORA lapsi lanella -1 ja ref-clipin
    offset 0s, jotta ääni alkaa ohjelman nollasta."""
    stub = _StubReframer(scale=1.5, pos_x=20.0)
    settings = _vertical_settings()
    settings.globals.compound_audio = True
    _, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1)],
                             settings=settings, reframer=stub)
    root = ET.fromstring(xml)
    spine = root.find(".//project/sequence/spine")
    base = spine.find("mc-clip")
    lane = base.find("spine")
    assert lane is not None and lane.get("lane") == "-1", \
        "äänikaista ei ole pohjaklipin suorana lapsena lanella -1"
    audio_ref = lane.find("ref-clip")
    assert audio_ref is not None
    assert audio_ref.get("offset") == "0s"
    media = next(m for m in root.iter("media")
                 if m.get("id") == audio_ref.get("ref"))
    assert media.get("name").endswith("· ääni")
    for ref in root.iter("ref-clip"):
        if "reaktio" in (ref.get("name") or ""):
            assert ref.find("spine") is None, \
                "äänikaista meni reaktioklipin sisään (sen paikalliseen aikaan)"


def test_a_wrapped_reaction_keyword_starts_at_zero(fixture_dir):
    """Devin Review #252 (2026-11-20): yhdistelmään käärityn reaktion
    ``ref-clip`` kattaa yhdistelmän paikallisen ajan 0..kesto, mutta sen
    avainsana kirjoitettiin monikameran lähdeajalla — avainsana jäi klipin
    ulkopuolelle eikä näkynyt aikajanalla. Käärityn klipin avainsana alkaa
    aina 0s:stä; käärimättömän monikameraklipin lähdeaika säilyy."""
    stub = _StubReframer(scale=1.5, pos_x=20.0)
    _, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1)],
                             settings=_vertical_settings(), reframer=stub)
    root = ET.fromstring(xml)
    ref = next(c for c in root.iter("ref-clip")
               if "reaktio" in (c.get("name") or ""))
    keyword = ref.find("keyword")
    assert keyword is not None
    assert keyword.get("start") == "0s"
    assert keyword.get("duration") == ref.get("duration")


def test_the_base_under_a_stack_is_framed_on_its_face_too(fixture_dir):
    """Pinon alla oleva pohjakuva on pinon toinen puoli, ja se kehystetään
    samalla tavalla: kehystäjältä kysytään sitäkin paneelin kehyksellä."""
    stub = _StubReframer(scale=1.5, pos_x=20.0)
    _, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1)],
                             settings=_vertical_settings(), reframer=stub)
    root = ET.fromstring(xml)
    base = [s for s in root.findall(".//spine/mc-clip/mc-source")
            if s.find("adjust-transform") is not None
            and abs(abs(_stack_y(s)) - 25.0) < 0.01]
    assert base, "pohjakuvaa ei kehystetty pinoa varten"
    assert abs(_transform_of(base[0])[1]) > 1.0   # kasvot ohjaavat x:ää
    # Sekä reaktiolle että pohjalle kysyttiin paneelin kehys.
    assert stub.frames.count((1080, 960)) >= 2


def _stack_y(source) -> float:
    return float(source.find("adjust-transform").get("position").split()[1])


def test_two_videos_on_screen_stack_into_two_squares(fixture_dir):
    """Kaksi kuvaa samaan aikaan ruudussa: pystyssä kaksi 1080×960 paneelia,
    toinen toisen päällä.

    Ruudun korkeus on 1920 px ja paneelin 960 px, joten keskipisteet ovat
    ±480 px = ±25 % (1 % = 19.2 px). Ne eivät mene päällekkäin eivätkä
    jätä väliin rakoa. Kehystäjän ollessa keskellä lähteestä jää näkyviin
    1215 px: 32.639 % pois kummaltakin reunalta.
    """
    spans = [("Guest", 8.0, 9.6, 2.1), ("Guest", 20.0, 21.6, 2.1)]
    _, xml = _with_reactions(fixture_dir, spans,
                             settings=_vertical_settings(),
                             reframer=_StubReframer(scale=1.0, pos_x=0.0))
    root = ET.fromstring(xml)
    reactions = [c for c in root.iter("ref-clip")
                 if "reaktio" in (c.get("name") or "")]
    assert len(reactions) == 2
    ys = []
    for clip in reactions:
        media = next(m for m in root.iter("media") if m.get("id") == clip.get("ref"))
        source = media.find(".//mc-source")
        assert source.find("adjust-crop") is None, "ei rajausta: ikkuna on sijainnissa"
        scale, _px, _py = _transform_of(source)
        assert scale == "0.888889 0.888889"
        y = _transform_of(clip)[2]   # paneelin paikka ulkoisena sijaintina
        assert abs(abs(y) - 25.0) < 0.01
        ys.append(y)
    # Järjestys vaihtuu: A päällä, sitten B päällä.
    assert ys[0] == -ys[1]


def test_the_base_square_takes_the_other_half_of_the_stack(fixture_dir):
    """Pohjakuva on se toinen puoli: kun reaktio on ylhäällä, pohja on
    alhaalla, ja seuraavassa pinossa päinvastoin."""
    spans = [("Guest", 8.0, 9.6, 2.1), ("Guest", 20.0, 21.6, 2.1)]
    _, xml = _with_reactions(fixture_dir, spans,
                             settings=_vertical_settings(),
                             reframer=_StubReframer(scale=1.0, pos_x=0.0))
    root = ET.fromstring(xml)
    reactions = [c for c in root.iter("ref-clip") if "reaktio" in (c.get("name") or "")]
    reaction_ys = [_transform_of(c)[2] for c in reactions]
    base_ys = [_stack_y(s) for s in root.findall(".//project/sequence/spine/mc-clip/mc-source")
               if s.find("adjust-transform") is not None
               and abs(abs(_stack_y(s)) - 25.0) < 0.01]
    assert len(base_ys) >= 2, "pohjakuvaa ei kehystetty pinoa varten"
    for reaction_y, base_y in zip(reaction_ys, base_ys, strict=False):
        assert abs(reaction_y + base_y) < 0.01


def test_reactions_go_on_their_own_lane_not_into_the_multicam(fixture_dir):
    """Spekulatiivinen kuva ei kuulu peruleikkaukseen.

    Kulmanvaihtona sen poistaminen vaatisi uuden viennin, ja siihen mennessä
    edellinen on yleensä jo tuotu Final Cutiin ja leikattu käsin. Omalta
    lanelta sen poistaa yhdellä valinnalla, ja alla oleva leikkaus on
    koskematon.
    """
    _, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1)])
    root = ET.fromstring(xml)
    clips = [c for c in root.iter("mc-clip") if "reaktio" in (c.get("name") or "")]
    assert len(clips) == 1, "reaktiokuvaa ei kirjoitettu"
    assert int(clips[0].get("lane")) > 0, "reaktio ei ole omalla lanellaan"
    # Sisäkkäinen mc-clip, ei asset-clip: rakenne on Final Cutin oma.
    assert clips[0].find("mc-source") is not None
    assert clips[0].find("mc-source").get("angleID")


def test_a_reaction_clip_carries_no_audio(fixture_dir):
    """Lähikuvan liitetty klippi kantaisi sen kameran äänen, joka summautuisi
    käsiteltyjen mikkien päälle.

    Sama perhe kuin ``uid``in romahdus ja ``srcEnable``in voitto
    ``active``ista: kelvollinen XML, siisti tuonti, väärä ääni — ja sen
    huomaa vasta kuuntelemalla.
    """
    _, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1)])
    clip = next(c for c in ET.fromstring(xml).iter("mc-clip")
                if "reaktio" in (c.get("name") or ""))
    source = clip.find("mc-source")
    # Verrokissa Final Cut kirjoittaa "all"; meille se toisi kameramikin
    # käsiteltyjen mikkien päälle.
    assert source.get("srcEnable") == "video"
    assert clip.get("audioRole") is None


def test_reactions_are_clipped_to_the_programme(fixture_dir):
    """Ohjelman ulkopuolelle jäävästä ei kirjoiteta mitään: siitä ei ole
    tietoa eikä vienti käytä sitä."""
    _, xml = _with_reactions(fixture_dir, [("Guest", 35.0, 40.0, 2.0),
                                           ("Guest", -5.0, -1.0, 2.0)])
    clips = [c for c in ET.fromstring(xml).iter("mc-clip")
             if "reaktio" in (c.get("name") or "")]
    assert len(clips) == 1
    assert parse_time(clips[0].get("duration")) <= Fraction(1)


def test_no_reactions_writes_nothing_new(fixture_dir):
    """Oletus ei saa muuttaa vientiä millään tavalla."""
    _, plain = _multicam_cut(fixture_dir)
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    same = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 4.0),
         Segment("CLOSE_A", "Host", 4.0, 12.0),
         Segment("CLOSE_B", "Guest", 12.0, 30.0),
         Segment("WIDE", "Laaja", 30.0, 36.0)],
        [("host Track1", "Host"), ("guest Track2", "Guest")],
        Fraction(0), Fraction(36), "Monikameratesti",
        source="multicam.fcpxml", reactions=[], roles=_roles_for(tl),
    )
    assert same == plain


def test_a_reaction_export_validates_against_final_cut(fixture_dir, validate_fcpxml):
    """Oma lukijamme hyväksyy paljon enemmän kuin tuoja."""
    _, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1),
                                           ("Host", 20.0, 21.6, 1.8)])
    validate_fcpxml(xml)


def test_a_reaction_matches_final_cuts_own_structure(fixture_dir):
    """Verrattuna siihen mitä Final Cut itse kirjoittaa.

    Ensimmäinen yritys oli ``asset-clip`` joka viittasi kulman assettiin:
    kelvollista DTD:tä, ja aikajanalla ei näkynyt mitään. Käsin tehty
    verrokki paljasti oikean muodon — sisäkkäinen ``mc-clip``, jonka
    ``mc-source`` valitsee kulman ``angleID``:llä, samalla ``ref``illä kuin
    isäntä. Tämä testi pitää sen muodon.
    """
    _tl, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1)])
    root = ET.fromstring(xml)
    host = root.find(".//spine/mc-clip")
    clip = next(c for c in root.iter("mc-clip")
                if "reaktio" in (c.get("name") or ""))
    assert clip.get("ref") == host.get("ref"), "eri media kuin isäntä"
    assert clip.find("mc-source").get("angleID"), "kulmaa ei valittu"
    # Synkroninen sijoitus: offset ja start ovat median omaa aikaa, joten
    # ne ovat sama luku. Verrokissa ne eroavat vain käsin raahaamisen takia.
    assert clip.get("offset") == clip.get("start")


def test_a_reaction_is_skipped_when_the_angle_is_not_in_this_part(fixture_dir):
    """Kulma voi puuttua osasta kokonaan.

    Silloin siihen leikkaaminen tuottaisi kuvan jota ei ole. Kirjoittamatta
    jättäminen on oikea vastaus — mutta vain siksi että kulma puuttuu, ei
    hiljaisena epäonnistumisena muusta syystä.
    """
    from autoraffkat.reactions import Reaction

    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    roles = _roles_for(tl)
    roles.closes["Guest"] = "EI_OLE_TALLAISTA_RAITAA"
    xml = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 4.0), Segment("CLOSE_A", "Host", 4.0, 36.0)],
        [("host Track1", "Host"), ("guest Track2", "Guest")],
        Fraction(0), Fraction(36), "Reaktiotesti", source="multicam.fcpxml",
        reactions=[Reaction("Guest", 8.0, 9.6, 2.1)], roles=roles,
    )
    assert not [c for c in ET.fromstring(xml).iter("mc-clip")
                if "reaktio" in (c.get("name") or "")]


def test_clips_carry_the_speaker_as_a_keyword(fixture_dir, validate_fcpxml):
    """Selaimessa monikameraklipin nimi on median oma, ei meidän antamamme.

    Kaikki kuvat näyttivät siksi samalta — «A-osa», «B-osa» — ja
    hakemiston Tags-välilehti oli tyhjä. Avainsana on se paikka jossa
    Final Cut oikeasti erottaa ne, ja DTD vaatii sen **lanejen jälkeen**:
    mc-source, sisäkkäiset klipit, vasta sitten avainsanat.
    """
    _, xml = _with_reactions(fixture_dir, [("Guest", 8.0, 9.6, 2.1)])
    root = ET.fromstring(xml)
    host = root.find(".//spine/mc-clip")
    tags = [k.get("value") for k in host.findall("keyword")]
    assert tags, "puhujaa ei merkitty avainsanaksi"
    kids = [c.tag for c in host]
    assert kids.index("keyword") > kids.index("mc-clip"), kids
    reaction = next(c for c in root.iter("mc-clip")
                    if "reaktio" in (c.get("name") or ""))
    assert any("Reaktio" in (k.get("value") or "")
               for k in reaction.findall("keyword"))
    validate_fcpxml(xml)


def test_panning_goes_on_the_angle_not_on_the_clip(fixture_dir):
    """Kulmakohtainen panorointi, ``audio-role-source``in sisään.

    Koko ``mc-clip``in panorointi siirtäisi kaikki kulmat yhdessä, mikä ei
    ole panorointi vaan miksauspöydän kääntäminen: kaksi puhujaa päätyisi
    samaan paikkaan. Rakenne on luettu Final Cutin itsensä kirjoittamasta
    tiedostosta — DTD sallii senkin mitä sovellus ei koskaan kirjoita, ja
    tässä projektissa se ero on jo kerran maksanut kolme vientiä.
    """
    _, xml = _multicam_cut(fixture_dir, pans={"Host": -3.0, "Guest": 3.0})
    clip = ET.fromstring(xml).find(".//spine/mc-clip")
    assert clip.find("adjust-panner") is None, "koko klipin panorointi"
    found = {}
    for source in clip.findall('mc-source[@srcEnable="audio"]'):
        role = source.find("audio-role-source")
        panner = role.find("adjust-panner")
        assert panner is not None, role.get("role")
        # Tilan nimi on Final Cutin oma merkkijono, ei numero eikä nimi.
        assert panner.get("mode") == "1 (Stereo Left/Right)"
        found[role.get("role")] = float(panner.get("amount"))
    assert found == {"dialogue.Host": -3.0, "dialogue.Guest": 3.0}


def test_no_panning_leaves_the_angle_exactly_as_before(fixture_dir):
    """Nolla ei ole panorointi keskelle vaan panoroinnin puuttuminen.

    Mittaamattomasta jaksosta ei saa tulla erilaista tiedostoa kuin ennen:
    tyhjä ``adjust-panner`` olisi Final Cutille asetus siinä missä muutkin.
    """
    _, ilman = _multicam_cut(fixture_dir)
    _, nollilla = _multicam_cut(fixture_dir, pans={"Host": 0.0, "Guest": 0.0})
    assert ilman == nollilla
    assert "adjust-panner" not in ilman


def test_panned_multicam_passes_the_fcp_dtd(fixture_dir, validate_fcpxml):
    """Oma lukija hyväksyy enemmän kuin tuonti; DTD on se raja joka ratkaisee."""
    _, xml = _multicam_cut(fixture_dir, pans={"Host": -3.0, "Guest": 3.0})
    validate_fcpxml(xml)


def _volume_of(clip, role):
    """Yhden kulman keyframet ``(aika, dB)``, tai None."""
    for source in clip.findall('mc-source[@srcEnable="audio"]'):
        found = source.find("audio-role-source")
        if found.get("role") != role:
            continue
        volume = found.find("adjust-volume")
        if volume is None:
            return None
        return [(k.get("time"), k.get("value"))
                for k in volume.iter("keyframe")]
    return None


def test_ducking_is_an_envelope_on_the_angle_not_baked_into_the_file(fixture_dir):
    """Vaimennus on tasopäätös, ja tasopäätökset kuuluvat vientiin.

    Tiedostoon poltettuna se oli ketjun ainoa peruuttamaton säätö: liian
    syvä vaimennus vaati minuuttien ajon. Käyränä se on yhden liu'un veto.

    Kulmalle eikä klipille: koko klipin äänenvoimakkuus vaimentaisi
    molemmat puhujat, mikä on päinvastoin kuin vaimennuksen tarkoitus.
    """
    # Vaimennetaan Host 6…10 s, aikajanan aikaa.
    ducks = {"Host": [(6.0, 0.0), (6.25, -9.0), (9.75, -9.0), (10.0, 0.0)]}
    _, xml = _multicam_cut(fixture_dir, ducks=ducks)
    root = ET.fromstring(xml)
    clips = root.findall(".//spine/mc-clip")
    # Klipin oma äänenvoimakkuus vaimentaisi kaikki kulmat kerralla.
    assert all(c.find("adjust-volume") is None for c in clips)

    values = []
    for clip in clips:
        points = _volume_of(clip, "dialogue.Host")
        if points:
            values += [v for _, v in points]
        # Toista puhujaa ei vaimenneta lainkaan.
        assert _volume_of(clip, "dialogue.Guest") is None
    assert "-9dB" in values, values
    assert "0dB" in values


def test_a_shot_the_envelope_does_not_touch_gets_no_volume(fixture_dir):
    """Nolla ei ole «vaimennus nollaan» vaan vaimennuksen puuttuminen.

    Tyhjä ``adjust-volume`` on Final Cutille asetus siinä missä muutkin, ja
    sellainen jokaisessa kuvassa tekisi tiedostosta moninkertaisen ilman
    että mikään muuttuu.
    """
    ducks = {"Host": [(6.0, 0.0), (6.25, -9.0), (9.75, -9.0), (10.0, 0.0)]}
    _, xml = _multicam_cut(fixture_dir, ducks=ducks)
    clips = ET.fromstring(xml).findall(".//spine/mc-clip")
    koskematon = [c for c in clips if _volume_of(c, "dialogue.Host") is None]
    assert koskematon, "jokainen kuva sai käyrän"

    # Ilman käyrää tiedosto on tavulleen sama kuin ennen ominaisuutta.
    _, ilman = _multicam_cut(fixture_dir)
    assert "adjust-volume" not in ilman


def test_the_envelope_crossing_a_shot_boundary_keeps_its_value(fixture_dir):
    """Kuvan reunalle on kirjoitettava piste, tai arvo alkaa nollasta.

    Vaimennusjakso on tyypillisesti pidempi kuin yksi kuva. Ilman reunan
    pistettä Final Cut interpoloi kuvan alusta ensimmäiseen pisteeseen, ja
    vaimennus lähtisi joka leikkauksessa nollasta — kuuluva pumppaus, jota
    mikään ei kerro.
    """
    # Jakso kattaa kokonaan toisen kuvan (4…12 s) ja ylittää sen molemmat
    # reunat.
    ducks = {"Host": [(2.0, 0.0), (2.5, -9.0), (29.5, -9.0), (30.0, 0.0)]}
    _, xml = _multicam_cut(fixture_dir, ducks=ducks)
    clips = ET.fromstring(xml).findall(".//spine/mc-clip")
    keskella = [c for c in clips if _volume_of(c, "dialogue.Host")]
    assert len(keskella) >= 2
    for clip in keskella:
        points = _volume_of(clip, "dialogue.Host")
        # Kuvan sisällä pysyvä vaimennus alkaa vaimennettuna, ei nollasta.
        if all(v == "-9dB" for _, v in points):
            break
    else:
        raise AssertionError("yksikään kuva ei jatkanut vaimennettuna")


def test_ducked_multicam_passes_the_fcp_dtd(fixture_dir, validate_fcpxml):
    """Oma lukija hyväksyy enemmän kuin tuonti; DTD on se raja joka ratkaisee."""
    ducks = {"Host": [(6.0, 0.0), (6.25, -9.0), (9.75, -9.0), (10.0, 0.0)]}
    _, xml = _multicam_cut(fixture_dir, ducks=ducks,
                           pans={"Host": -3.0, "Guest": 3.0})
    validate_fcpxml(xml)


def _compound_xml(scratch_xml, **globals_kw):
    """Vienti, jossa ääni on omassa yhdistelmäklipissään."""
    from test_endtoend import _multicam_tracks

    from autoraffkat.analysis import analyze, build_grid, resolve_roles
    from autoraffkat.decide import decide
    from autoraffkat.project import ProjectSettings

    timeline = read_fcpxml(str(scratch_xml("multicam.fcpxml")))
    settings = ProjectSettings(tracks=_multicam_tracks())
    for k, v in globals_kw.items():
        setattr(settings.globals, k, v)
    analysis = analyze(timeline)
    roles = resolve_roles(timeline, settings.tracks)
    grid, program_start, program_end = build_grid(analysis, settings.tracks, roles)
    decision = decide(grid, settings.globals, roles)
    mics = [(k, s) for s, keys in roles.mics.items() for k in keys]
    return build_multicam_fcpxml(
        timeline, decision.segments, mics, program_start, program_end,
        settings=settings, roles=roles,
    )


@pytest.mark.usefixtures()
def test_the_audio_can_live_in_one_compound_clip(scratch_xml, validate_fcpxml):
    """Ääni omaan yhdistelmäklippiin, kuva jää monikameraksi.

    Rakenne on luettu Final Cutin itsensä kirjoittamasta tiedostosta, ei
    DTD:stä: käyttäjä irrotti äänen ja yhdisti sen käsin, ja vienti matkii
    sitä. Kuvan `mc-clip`it jäävät spinelle `srcEnable="video"`, äänen kopiot
    menevät `<media>`n sisään `srcEnable="audio"`, ja `<ref-clip>` liitetään
    ensimmäiseen kuvaklippiin lanelle -1.

    `useAudioSubroles="1"` on se mikä tekee tästä käyttökelpoisen: puhujien
    aliroolit näkyvät lanena myös yhdistelmän **ulkopuolella**, joten
    yleissäädin ja puhujakohtainen säätö ovat samassa ikkunassa.
    """
    xml = _compound_xml(scratch_xml, compound_audio=True, master_db=-8.0)
    root = ET.fromstring(xml)

    media = [m for m in root.iter("media") if m.find("sequence") is not None]
    assert media, "yhdistelmäklipin <media> puuttuu"
    inner = media[0].find("sequence/spine")
    assert inner is not None and list(inner), "yhdistelmässä ei ole sisältöä"
    assert all(c.get("srcEnable") == "audio" for c in inner.findall("mc-clip"))

    (ref,) = list(root.iter("ref-clip"))
    assert ref.get("useAudioSubroles") == "1"
    assert ref.get("ref") == media[0].get("id")
    assert ref.find("adjust-volume").get("amount") == "-8dB"

    spine = root.find(".//project/sequence/spine")
    outer = spine.findall("mc-clip")
    assert outer and all(c.get("srcEnable") == "video" for c in outer)
    lane = outer[0].find("spine")
    assert lane is not None and lane.get("lane") == "-1", "ref-clip ei ole lanella -1"
    assert lane.find("ref-clip") is ref

    # Muoto on Final Cutin oma: äänetön formaatti yhdistelmän sekvenssille.
    fmts = {f.get("id"): f.get("name") for f in root.iter("format")}
    assert "FFVideoFormatRateUndefined" in fmts.values()

    # Ja DTD:tä vasten, koska järjestys on siellä pakotettu: liitetty spine
    # kuuluu `mc-source`ien jälkeen mutta ennen avainsanoja. Väärässä
    # järjestyksessä tiedosto näyttää oikealta ja tuonti hylkää sen.
    validate_fcpxml(xml, "compound.fcpxml")


@pytest.mark.usefixtures()
def test_without_the_setting_the_audio_stays_on_the_multicam(scratch_xml):
    """Oletus ei muutu: ääni on kuvan mukana kuten ennenkin."""
    xml = _compound_xml(scratch_xml)
    root = ET.fromstring(xml)
    assert not list(root.iter("ref-clip"))
    assert all(c.get("srcEnable") is None
               for c in root.findall(".//project/sequence/spine/mc-clip"))


def test_multicam_merges_adjacent_clips_from_same_video_source(fixture_dir):
    """Peräkkäiset samasta videolähteestä/kulmasta tulevat klipit yhdistetään."""
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    segments = [
        Segment("WIDE", "Laaja", 0.0, 4.0),
        Segment("CLOSE_A", "Host 1", 4.0, 8.0),
        Segment("CLOSE_A", "Host 2", 8.0, 12.0),
        Segment("CLOSE_B", "Guest", 12.0, 20.0),
    ]
    xml = build_multicam_fcpxml(
        tl,
        segments,
        [("host Track1", "Host"), ("guest Track2", "Guest")],
        Fraction(0),
        Fraction(20),
        "MergeTest",
    )
    clips = ET.fromstring(xml).findall(".//spine/mc-clip")
    assert len(clips) == 4  # WIDE, CLOSE_A (yhdistetty 4-12 s), CLOSE_B (12-18 s osassa A, 18-20 s osassa B)
    host_clips = [c for c in clips if c.get("name", "").startswith("Host")]
    assert len(host_clips) == 1
    assert parse_time(host_clips[0].get("offset")) == 4
    assert parse_time(host_clips[0].get("duration")) == 8


def test_flat_merges_adjacent_clips_from_same_video_source(fixture_dir):
    """Littanassa peräkkäiset samasta videolähteestä tulevat klipit yhdistetään."""
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    by_key = {m.key: m for m in tl.media}
    segments = [
        Segment("WIDE.mp4", "Laaja", 0.0, 3.0),
        Segment("CLOSE_A.mp4", "Host 1", 3.0, 6.0),
        Segment("CLOSE_A.mp4", "Host 2", 6.0, 10.0),
    ]
    xml = build_fcpxml(
        by_key,
        segments,
        [],
        tl.frame_duration,
        Fraction(0),
        Fraction(10),
        "MergeTestFlat",
    )
    clips = list(ET.fromstring(xml).find(".//spine"))
    assert len(clips) == 2  # WIDE (0-3 s), CLOSE_A (yhdistetty 3-10 s)
    assert parse_time(clips[1].get("offset")) == 3
    assert parse_time(clips[1].get("duration")) == 7


def test_export_from_compound_source_preserves_video_format(scratch_xml, tmp_path, validate_fcpxml):
    """Jos lähde-XML on aiempi yhdistelmä-äänen vienti, uusi vienti ei saa periä
    äänen määrittelemätöntä formaattia pääsekvenssilleen."""
    from test_endtoend import _multicam_tracks

    from autoraffkat.analysis import analyze, build_grid, resolve_roles
    from autoraffkat.decide import decide
    from autoraffkat.project import ProjectSettings

    xml1 = _compound_xml(scratch_xml, compound_audio=True, master_db=-8.0)
    source_path = tmp_path / "first_cut.fcpxml"
    source_path.write_text(xml1, encoding="utf-8")

    tl = read_fcpxml(str(source_path))
    settings = ProjectSettings(tracks=_multicam_tracks())
    roles = resolve_roles(tl, settings.tracks)
    analysis = analyze(tl)
    grid, p_start, p_end = build_grid(analysis, settings.tracks, roles)
    decision = decide(grid, settings.globals, roles)
    mics = [(k, s) for s, keys in roles.mics.items() for k in keys]

    xml2 = build_multicam_fcpxml(
        tl, decision.segments, mics, p_start, p_end,
        settings=settings, roles=roles,
    )
    root = ET.fromstring(xml2)
    seq = root.find(".//project/sequence")
    assert seq is not None
    seq_fmt_id = seq.get("format")

    formats = {f.get("id"): f for f in root.iter("format")}
    seq_fmt = formats.get(seq_fmt_id)
    assert seq_fmt is not None
    assert seq_fmt.get("name") != "FFVideoFormatRateUndefined"
    assert seq_fmt.get("frameDuration") is not None
    validate_fcpxml(xml2)


def test_multicam_export_matches_timeline_frame_duration(fixture_dir):
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    tl.frame_duration = Fraction(1, 60)
    segments = [Segment("WIDE", "Laaja", 0.0, 4.0)]
    xml = build_multicam_fcpxml(
        tl,
        segments,
        [("host Track1", "Host")],
        Fraction(0),
        Fraction(4),
        "FpsTest",
    )
    root = ET.fromstring(xml)
    seq = root.find(".//project/sequence")
    assert seq is not None
    seq_fmt_id = seq.get("format")
    formats = {f.get("id"): f for f in root.iter("format")}
    seq_fmt = formats[seq_fmt_id]
    assert seq_fmt.get("frameDuration") in ("1/60s", "100/6000s")





# ------------------------------------------------------------------ liike


def _moved_settings():
    from autoraffkat.model import Globals
    from autoraffkat.project import ProjectSettings

    return ProjectSettings(globals=Globals(movement=True))


def _spine_mc_clips(xml):
    return ET.fromstring(xml).findall(".//spine/mc-clip")


def _plan_for(segments, frame_duration):
    from autoraffkat import movement
    from autoraffkat.decide import WIDE_LABEL

    return movement.plan(
        [seg.duration for seg in segments],
        [seg.label == WIDE_LABEL for seg in segments],
    )


# Viisi kuvaa, eikä yksikään ylitä osien rajaa 18 s — rajan ylittävä kuva
# pilkotaan kahdeksi klipiksi, ja silloin vientiä ei voi laskea näistä
# segmenteistä vaan kirjoittajansa omista spaneista.
_MOVEMENT_SPANS = [
    Segment("WIDE", "Laaja", 0.0, 4.0),
    Segment("CLOSE_A", "Host", 4.0, 12.0),
    Segment("CLOSE_B", "Guest", 12.0, 18.0),
    Segment("WIDE", "Laaja", 18.0, 30.0),
    Segment("CLOSE_A", "Host", 30.0, 36.0),
]


def test_movement_scales_the_video_angle_not_the_clip(fixture_dir):
    """Liike on kulman muoto, ei koko monikameraklipin.

    DTD: ``mc-clip`` ei salli ``adjust-transform``ia lainkaan — sen
    kirjoittaminen sinne tappaisi koko tuonnin, kuten kerran ``tcFormat``.
    Kulman ``mc-source`` sen sijaan sallii sen, ja kulma on se mikä näkyy.
    """
    tl, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                            settings=_moved_settings())
    clips = _spine_mc_clips(xml)
    plan = _plan_for(_MOVEMENT_SPANS, tl.frame_duration)
    checked = False
    for clip, move in zip(clips, plan, strict=True):
        assert clip.find("adjust-transform") is None, "koko klipin skaalaus"
        if move.identity:
            continue
        source = clip.find('mc-source[@srcEnable="video"]')
        # DTD: ``mc-source (audio-role-source*, %intrinsic-params-video;…)``
        # — muunnos roolin jälkeen, ei ennen sitä.
        kids = [c.tag for c in source]
        assert "adjust-transform" in kids
        assert kids.index("adjust-transform") > kids.index("audio-role-source")
        checked = True
    assert checked, "yksikään kuva ei saanut muunnosta"


def test_movement_without_the_setting_writes_nothing(fixture_dir):
    """Oletus on pois päältä, ja silloin liike ei muuta vientiä —
    tyhjä asetus olisi Final Cutille asetus siinä missä mikä tahansa."""
    from autoraffkat.model import Globals
    from autoraffkat.project import ProjectSettings

    _, off = _multicam_cut(
        fixture_dir, segments=_MOVEMENT_SPANS,
        settings=ProjectSettings(globals=Globals(movement=False)),
    )
    _, on = _multicam_cut(
        fixture_dir, segments=_MOVEMENT_SPANS,
        settings=ProjectSettings(globals=Globals(movement=True)),
    )
    assert on != off
    assert "adjust-transform" not in off


def test_wide_shots_get_no_transform_but_closes_do(fixture_dir):
    """Laaja kertoo missä ollaan eikä kaipaa valekameraa — ja sillä on jo
    avainsanansa (»Laaja»), jolla sen saa Final Cutin hakemistosta valittua."""
    tl, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                            settings=_moved_settings())
    clips = _spine_mc_clips(xml)
    plan = _plan_for(_MOVEMENT_SPANS, tl.frame_duration)
    for clip, move in zip(clips, plan, strict=True):
        source = clip.find('mc-source[@srcEnable="video"]')
        if move.identity:
            assert source.find("adjust-transform") is None
        else:
            assert source.find("adjust-transform") is not None


def test_static_framing_is_an_attribute_and_a_push_is_keyframes(fixture_dir):
    """Paikallaan pysyvä kehys on attribuutti; liike on keyframeineen.

    Keyframen aika on **isännän paikallisessa aikapohjassa** — samassa kuin
    ``mc-clip``in ``start`` — eikä nollasta: sama sääntö jonka Final Cut
    itse kirjoitti ``adjust-volume``lle ja ``adjust-panner``ille, ja jonka
    mukaan tämän viennin äänenvoimakkuuskin kirjoitetaan. Nollasta alkaen
    molemmat keyframet osuivat klipin alun eteen ja liike jäi paikalleen
    (video files -istunnon havainto, 2026-09-25)."""
    tl, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                            settings=_moved_settings())
    clips = _spine_mc_clips(xml)
    plan = _plan_for(_MOVEMENT_SPANS, tl.frame_duration)
    checked = 0
    for clip, move in zip(clips, plan, strict=True):
        if move.identity:
            continue
        source = clip.find('mc-source[@srcEnable="video"]')
        transform = source.find("adjust-transform")
        checked += 1
        if move.animated:
            param = transform.find('param[@name="scale"]')
            keyframes = param.findall("keyframeAnimation/keyframe")
            assert len(keyframes) == 2
            start = parse_time(clip.get("start"))
            assert parse_time(keyframes[0].get("time")) == start
            # Keyframet ulottuvat klipin kestoon — ei yli eikä alle,
            # sillä loppuun jäävä nousu olisi hyppäys seuraavaan kuvaan.
            assert parse_time(keyframes[1].get("time")) == start + parse_time(
                clip.get("duration"))
            first = keyframes[0].get("value").split()
            assert abs(float(first[0]) - move.start_scale) < 1e-6
            last = keyframes[1].get("value").split()
            assert abs(float(last[0]) - move.end_scale) < 1e-6
        else:
            assert transform.find("param") is None
            scale = transform.get("scale").split()
            assert abs(float(scale[0]) - move.start_scale) < 1e-6
    assert checked, "yksikään kuva ei saanut käsittelyä"


def test_moved_multicam_passes_the_fcp_dtd(fixture_dir, validate_fcpxml):
    """Oma lukija hyväksyy enemmän kuin tuoja; DTD on se raja joka ratkaisee."""
    _tl, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                             settings=_moved_settings())
    validate_fcpxml(xml)


def test_flat_export_moves_the_clip_itself(fixture_dir):
    """Tasaviedossa kuva on ``asset-clip`` ja muunnos menee suoraan siihen —
    ennen kiinnitettyjä mikkejä, koska DTD vaatii järjestyksen."""
    tl, xml = _cut(fixture_dir, settings=_moved_settings())
    clips = list(ET.fromstring(xml).find(".//spine"))
    assert clips
    for clip in clips:
        kids = [c.tag for c in clip]
        if "adjust-transform" in kids:
            assert kids.index("adjust-transform") == 0, kids
    _ = tl


# --------------------------------------------------------------- pystyvienti


def _vertical_settings(movement=False):
    from autoraffkat.model import Globals
    from autoraffkat.project import ProjectSettings

    return ProjectSettings(
        globals=Globals(vertical=True, movement=movement))


class _StubReframer:
    """Kirjoittajan eristys: vastaa aina saman kehyksen, mutta muistaa
    keneen ja mille ajalle sitä kysyttiin."""

    def __init__(self, ok=True, scale=3.1605, pos_x=20.0):
        self.calls = []
        self.ok = ok
        self.scale = scale
        self.pos_x = pos_x

    def from_item(self, item, t0, t1, focus="", headroom=1.0, extra=1.0, off_axis=False,
                  own=False, frame=None):
        from autoraffkat import reframe

        self.calls.append((item.key, round(t0, 3), round(t1, 3)))
        self.frames = [*getattr(self, "frames", []), frame]
        self.focus = [*getattr(self, "focus", []), focus]
        self.asked = [*getattr(self, "asked", []), (round(extra, 4), off_axis)]
        self.own = [*getattr(self, "own", []), own]
        if not self.ok:
            return None
        return reframe.Reframe(scale=self.scale * extra, pos_x=self.pos_x)


def test_vertical_export_has_a_vertical_sequence(fixture_dir):
    """Pystyvienti kirjoittaa projektin valmiiksi 1080×1920 — tuonti on
    lopputulos eikä välietappi, eikä Smart Conformia tarvita."""
    _, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                           settings=_vertical_settings())
    root = ET.fromstring(xml)
    seq = root.find(".//sequence")
    fmt = next(f for f in root.iter("format")
               if f.get("id") == seq.get("format"))
    assert fmt.get("width") == "1080"
    assert fmt.get("height") == "1920"


def test_vertical_close_up_is_reframed_on_the_angle(fixture_dir):
    """Lähikuva saa mitatun kehystksen kulmalleen: skaala täyttää korkeuden
    ja siirto vie kasvot keskiviivalle. Laaja saa letterboxin — huoneen
    rajaus ei ole mittaus eikä mielipide, joten sitä ei arvata."""
    stub = _StubReframer()
    _, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                           settings=_vertical_settings(), reframer=stub)
    clips = _spine_mc_clips(xml)
    # Laajakin kysytään: kehystäjä päättää (mittaamaton laaja -> ei kehystä,
    # mitattu -> näkyvin istuja tai puhuja). Kirjoittajan oma kielto jätti
    # päätykuvan keskelle, jossa kahden kuva leikkasi molemmat kasvot.
    for clip, _seg in zip(clips, _MOVEMENT_SPANS, strict=True):
        source = clip.find('mc-source[@srcEnable="video"]')
        transform = source.find("adjust-transform")
        assert transform is not None
        assert transform.get("position") == "20 0"
        scale = float(transform.get("scale").split()[0])
        assert abs(scale - 3.1605) < 0.001
    assert stub.calls, "kehyystä ei kysytty kertaakaan"


def test_reframe_composes_with_movement(fixture_dir):
    """Liike on kerroin kehystyksen päällä — Final Cutissa on vain yksi
    ``adjust-transform``, joten kaksi kerrosta sulautuu yhdeksi, ja
    keyframien arvot kantavat kehystyksen mukanaan."""

    stub = _StubReframer(scale=2.0)
    tl, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                            settings=_vertical_settings(movement=True),
                            reframer=stub)
    clips = _spine_mc_clips(xml)
    plan = _plan_for(_MOVEMENT_SPANS, tl.frame_duration)
    checked = 0
    for clip, seg, move in zip(clips, _MOVEMENT_SPANS, plan, strict=True):
        if seg.label == WIDE_LABEL or move.identity:
            continue
        source = clip.find('mc-source[@srcEnable="video"]')
        transform = source.find("adjust-transform")
        checked += 1
        if move.animated:
            values = [float(k.get("value").split()[0])
                      for k in transform.iter("keyframe")]
            assert len(values) == 2
            assert abs(values[0] - 2.0 * move.start_scale) < 1e-6
            assert abs(values[1] - 2.0 * move.end_scale) < 1e-6
        else:
            scale = float(transform.get("scale").split()[0])
            assert abs(scale - 2.0 * move.start_scale) < 1e-6
    assert checked


def test_vertical_without_measurements_letterboxes(fixture_dir):
    """Mittaamaton jakso saa pystyprojektin jossa mitään ei kehyksetä:
    kuva jää täytön keskelle, eikä paikkaa arvata."""
    stub = _StubReframer(ok=False)
    _, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                           settings=_vertical_settings(), reframer=stub)
    root = ET.fromstring(xml)
    assert not root.findall(".//spine//adjust-transform")
    seq = root.find(".//sequence")
    fmt = next(f for f in root.iter("format")
               if f.get("id") == seq.get("format"))
    assert fmt.get("height") == "1920"


def test_vertical_sets_spatial_conform_fill_on_every_picture(fixture_dir):
    """Pystyviennissä jokainen kuva on Spatial Conform «Fill», myös laaja.

    Final Cutin oma pystypohja (hmh hannes vertical base) kirjoittaa sen
    kulmalle ennen ``adjust-transform``ia, ja kehystyksen skaala on
    suhteessa siihen. Ilman sitä mittaamaton kuva jäi letterboxiin ja
    mitattu tarvitsi 3,16-kertaisen skaalan sovitetusta koosta.
    """
    stub = _StubReframer()
    _, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                           settings=_vertical_settings(), reframer=stub)
    for clip in _spine_mc_clips(xml):
        source = clip.find('mc-source[@srcEnable="video"]')
        kids = [child.tag for child in source]
        assert "adjust-conform" in kids, kids
        assert source.find("adjust-conform").get("type") == "fill"
        if "adjust-transform" in kids:
            assert kids.index("adjust-conform") < kids.index("adjust-transform")

    _, flat = _cut(fixture_dir, settings=_vertical_settings())
    conforms = ET.fromstring(flat).findall(".//spine/*/adjust-conform")
    assert conforms and all(c.get("type") == "fill" for c in conforms)

    _, off = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS)
    assert "adjust-conform" not in off


def test_a_wide_split_by_speaker_stays_split_and_is_framed(fixture_dir):
    """Pystyviennissä laaja pilkotaan puhujan mukaan ja rajataan hänen
    kasvoilleen: peräkkäiset palat samasta kulmasta ovat eri kuvia.

    Vientiin oli rakennettu päinvastainen sääntö — peräkkäiset samaan
    kulmaan osuvat välit yhdistetään, jottei Smart Conform rajaisi samaa
    kameraa kahdesti eri tavalla. Rajauksen tehdessämme itse se on juuri
    se mitä halutaan.
    """
    stub = _StubReframer()
    segments = [
        Segment("WIDE", "Laaja", 0.0, 6.0, focus="Host"),
        Segment("WIDE", "Laaja", 6.0, 14.0, focus="Guest"),
        Segment("CLOSE_A", "Host", 14.0, 36.0),
    ]
    _, xml = _multicam_cut(fixture_dir, segments=segments,
                           settings=_vertical_settings(), reframer=stub)
    clips = _spine_mc_clips(xml)
    assert len(clips) >= 3, [c.get("name") for c in clips]
    for clip in clips[:2]:
        assert clip.find('mc-source[@srcEnable="video"]/adjust-transform') is not None
    assert stub.focus[:2] == ["Host", "Guest"]


def test_vertical_off_keeps_the_source_geometry(fixture_dir):
    """Kytkin pois: projektin muoto tulee lähteestä eikä asetuksesta."""
    from autoraffkat.model import Globals
    from autoraffkat.project import ProjectSettings

    _, xml = _multicam_cut(
        fixture_dir, segments=_MOVEMENT_SPANS,
        settings=ProjectSettings(globals=Globals(vertical=False)),
    )
    root = ET.fromstring(xml)
    seq = root.find(".//sequence")
    fmt = next(f for f in root.iter("format")
               if f.get("id") == seq.get("format"))
    assert fmt.get("width") != "1080" or fmt.get("height") != "1920"


def test_vertical_multicam_passes_the_fcp_dtd(fixture_dir, validate_fcpxml):
    """Oma lukija hyväksyy enemmän kuin tuoja; DTD on se raja joka ratkaisee."""
    _, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                           settings=_vertical_settings(movement=True),
                           reframer=_StubReframer())
    validate_fcpxml(xml)


def test_vertical_flat_export_has_a_vertical_sequence(fixture_dir):
    """Tasaviedokin on pysty projekti — sama kytkin, sama muoto."""
    _, xml = _cut(fixture_dir, settings=_vertical_settings())
    root = ET.fromstring(xml)
    seq = root.find(".//sequence")
    fmt = next(f for f in root.iter("format")
               if f.get("id") == seq.get("format"))
    assert fmt.get("height") == "1920"


def _synced(tmp_path):
    import make_fixture

    path = tmp_path / "synced.fcpxml"
    make_fixture.write_synced_multicam_xml(str(path), str(tmp_path))
    return read_fcpxml(str(path))


SYNCED_MICS = [("Tomi", "Tomi"), ("Mikko", "Mikko"), ("Vieras", "Vieras")]
SYNCED_CUT = [
    Segment("FOCUS CAM 1", "Tomi", 0.0, 9.0),
    Segment("FOCUS CAM 3", "Mikko", 9.0, 18.0),
    Segment("FOCUS CAM 2", "Laaja", 18.0, 27.0),
    Segment("FOCUS CAM 3", "Mikko", 27.0, 36.0),
]


def test_a_mic_synced_with_the_picture_is_heard_once(tmp_path):
    """Tahdistetussa kulmassa kuva ja mikki ovat samassa kulmassa.

    Kuvakulman ääni kytkettiin aina pois (``srcEnable="video"``), ja mikki
    ohitettiin koska sen kulma oli kuvan kulma: kuvassa oleva puhuja ei
    kuulunut lainkaan. Ja mikki joka on osassa kahdessa kulmassa — Mikko
    osassa 2 — ei saa soida kahdesti.
    """
    tl = _synced(tmp_path)
    xml = build_multicam_fcpxml(tl, SYNCED_CUT, SYNCED_MICS, Fraction(0),
                                Fraction(36), "Tahdistettu", source="synced.fcpxml")
    root = ET.fromstring(xml)
    heard = []
    for clip in root.findall(".//spine/mc-clip"):
        sources = {s.get("angleID"): s.get("srcEnable") for s in clip.findall("mc-source")}
        heard.append({a: e for a, e in sources.items() if e in ("all", "audio")})
    assert heard == [
        {"P1A1": "all", "P1A3": "audio", "P1A2": "audio"},
        {"P1A3": "all", "P1A1": "audio", "P1A2": "audio"},
        {"P2A2": "all", "P2A1": "audio"},
        {"P2A3": "all", "P2A1": "audio"},
    ]
    first = root.find(".//spine/mc-clip/mc-source")
    roles = {r.get("role"): r.get("active") for r in first.findall("audio-role-source")}
    assert roles == {"dialogue.dialogue-1": "0", "dialogue.Tomi": None}


def test_a_synced_mic_gets_its_role_and_the_camera_keeps_its_own(tmp_path):
    """Aliroolit leimataan mikin klippiin, ei koko kulmaan.

    Kulman kamera on vaiennettu joko -96 dB:llä tai roolilla
    ``dialogue.dialogue-1``. Jos kameran klippi saisi mikin roolin, rooliin
    perustuva vaiennus ei enää osuisi siihen ja kameran oma ääni soisi.
    """
    tl = _synced(tmp_path)
    xml = build_multicam_fcpxml(tl, SYNCED_CUT, SYNCED_MICS, Fraction(0),
                                Fraction(36), "Tahdistettu", source="synced.fcpxml")
    root = ET.fromstring(xml)
    names = {a.get("id"): a.get("name") for a in root.iter("asset")}
    for angle in root.iter("mc-angle"):
        for clip in angle.iter("asset-clip"):
            name = names[clip.get("ref")]
            if name.startswith("FOCUS"):
                assert clip.get("audioRole") == "dialogue", name
            else:
                assert clip.get("audioRole") == f"dialogue.{name.split('_')[0]}", name


def test_several_mics_synced_into_one_angle_all_play_once(tmp_path):
    """Kamera tahdistettuna moniraitatallentimeen: kulmassa kaksi mikkiä.

    Kuvan kulmasta soi vain yksi mikki ja toinen katosi; kuvan
    ulkopuolinen kulma kirjoitettiin kahdesti, kerran kummallekin
    mikille. Nyt kulma on yksi ``mc-source`` jossa kaikki sen mikit, ja
    mikki joka on myös toisessa kulmassa soi vain yhdestä: sen rooli on
    pois päältä siellä mistä sitä ei kuunnella.
    """
    import make_fixture

    layout = (
        ("1", "close_a", (("Tomi", "Mikko"), ("Tomi", "Mikko")), "volume"),
        ("2", "wide", ("Vieras", "Vieras"), "role"),
        ("3", "close_b", ("Mikko", "Mikko"), "volume"),
    )
    path = tmp_path / "multi.fcpxml"
    make_fixture.write_synced_multicam_xml(str(path), str(tmp_path), layout)
    tl = read_fcpxml(str(path))
    cut = [Segment("FOCUS CAM 1", "Tomi", 0.0, 9.0),
           Segment("FOCUS CAM 3", "Mikko", 9.0, 18.0),
           Segment("FOCUS CAM 2", "Laaja", 18.0, 36.0)]
    xml = build_multicam_fcpxml(tl, cut, SYNCED_MICS, Fraction(0), Fraction(36),
                                "Moniraita", source="multi.fcpxml")
    root = ET.fromstring(xml)
    plays = []
    for clip in root.findall(".//spine/mc-clip"):
        sources = clip.findall("mc-source")
        ids = [x.get("angleID") for x in sources]
        assert len(ids) == len(set(ids)), ids
        plays.append({
            x.get("angleID"): (x.get("srcEnable"), sorted(
                r.get("role").split(".")[1] for r in x.findall("audio-role-source")
                if r.get("active") != "0"))
            for x in sources if x.get("srcEnable") in ("all", "audio")})
    assert plays == [
        {"P1A1": ("all", ["Mikko", "Tomi"]), "P1A2": ("audio", ["Vieras"])},
        {"P1A3": ("all", ["Mikko"]), "P1A1": ("audio", ["Tomi"]),
         "P1A2": ("audio", ["Vieras"])},
        {"P2A2": ("all", ["Vieras"]), "P2A1": ("audio", ["Mikko", "Tomi"])},
    ]
    # Kuvan ulkopuolisessa kulmassa Mikko on nimenomaan pois, ei vain
    # mainitsematta: rooli jota ei luetella voi soida.
    second = root.findall(".//spine/mc-clip")[1]
    off = [r.get("role") for x in second.findall("mc-source")
           if x.get("angleID") == "P1A1"
           for r in x.findall("audio-role-source") if r.get("active") == "0"]
    assert "dialogue.Mikko" in off


def test_flat_export_keeps_speaker_pieces_apart(fixture_dir):
    """Tasaviennissäkin puhujan mukaan pilkotut palat ovat eri kuvia."""
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    by_key = {m.key: m for m in tl.media}
    segments = [
        Segment("WIDE.mp4", "Laaja", 0.0, 10.0, focus="Host"),
        Segment("WIDE.mp4", "Laaja", 10.0, 20.0, focus="Guest"),
        Segment("CLOSE_A.mp4", "Host", 20.0, 35.0),
    ]
    xml = build_fcpxml(by_key, segments, [], tl.frame_duration, tl.start,
                       tl.start + Fraction(35), "Palat", settings=_vertical_settings())
    assert len(ET.fromstring(xml).find(".//sequence/spine")) == 3


def test_shorts_style_punches_in_centred_and_frames_the_base_off_axis(fixture_dir):
    """Shorts: punch-pala zoomataan 112 %:iin ja kehystetään keskelle, perus-
    pala sivuun. Paikallaan pysyvä zoomi on kehyksessä mukana (ei kerrota
    toiseen kertaan), ja saman kameran punch-palat pysyvät erillisinä."""
    from autoraffkat import movement
    from autoraffkat.model import Globals
    from autoraffkat.project import ProjectSettings

    settings = ProjectSettings(globals=Globals(
        vertical=True, movement=True, movement_style="shorts"))
    segments = [
        Segment("WIDE", "Laaja", 0.0, 4.0),
        Segment("CLOSE_A", "Host", 4.0, 9.0),
        Segment("CLOSE_A", "Host", 9.0, 13.0, punch=True),
        Segment("CLOSE_A", "Host", 13.0, 18.0),
        Segment("WIDE", "Laaja", 18.0, 36.0),
    ]
    stub = _StubReframer(scale=1.0)
    _, xml = _multicam_cut(fixture_dir, segments=segments, settings=settings,
                           reframer=stub)
    clips = _spine_mc_clips(xml)
    assert len(clips) == 5, [c.get("name") for c in clips]
    assert stub.asked[1:4] == [(1.0, True), (movement.PUNCH, False), (1.0, True)]
    # Punchin palat kehystetään omien kasvojensa mukaan, laaja ei.
    assert stub.own == [False, True, True, True, False]
    punched = clips[2].find('mc-source[@srcEnable="video"]/adjust-transform')
    assert abs(float(punched.get("scale").split()[0]) - movement.PUNCH) < 1e-9


def test_the_writer_hands_over_a_shot_list_matching_the_xml(fixture_dir):
    """Renderöinti piirtää saman kuin Final Cut: kirjoittaja antaa jokaisesta
    spinen klipistä kameratiedoston, kohdan tiedostossa ja muunnoksen —
    samat luvut jotka se kirjoittaa XML:ään, jottei kaksi päätöstä ajaudu
    erilleen."""
    from autoraffkat.render import Shot

    shots: list = []
    stub = _StubReframer(scale=1.1, pos_x=12.5)
    tl, xml = _multicam_cut(fixture_dir, segments=_MOVEMENT_SPANS,
                            settings=_vertical_settings(), reframer=stub, shots=shots)
    clips = _spine_mc_clips(xml)
    base = [s for s in shots if s.lane == 0]
    assert len(base) == len(clips)
    assert all(isinstance(s, Shot) for s in shots)
    fd = tl.frame_duration
    for shot, clip in zip(base, clips, strict=True):
        assert shot.start * fd == parse_time(clip.get("offset"))
        assert (shot.end - shot.start) * fd == parse_time(clip.get("duration"))
        transform = clip.find('mc-source[@srcEnable="video"]/adjust-transform')
        assert abs(shot.scale0 - float(transform.get("scale").split()[0])) < 1e-9
        assert abs(shot.pos_x - float(transform.get("position").split()[0])) < 1e-9
        assert shot.fill
        # Kamera ja kohta tiedostossa: monikamerassa aikajanan hetki on
        # fixturessa tiedoston hetki, ja osa 2 on oma tiedostonsa.
        at = float(parse_time(clip.get("offset")))
        assert abs(shot.file_start - at) < 1e-6
        part = "01" if at < 18 else "02"
        assert shot.path.endswith(f"{part}.mp4"), (shot.path, at)


def test_a_single_speaker_keeps_the_nine_sixteen_fill(fixture_dir):
    """Yksi puhuja ruudussa: pystykrop ennallaan, ei neliöitä eikä pinoa."""
    _, xml = _multicam_cut(fixture_dir, settings=_vertical_settings())
    root = ET.fromstring(xml)
    assert root.iter("adjust-crop") is not None
    assert not list(root.iter("adjust-crop"))
    assert not any("reaktio" in (c.get("name") or "") for c in root.iter("mc-clip"))


# ---------------------------------------------------------------- asettelu


def _layout_settings(layout="wide_top"):
    from autoraffkat.model import Globals
    from autoraffkat.project import ProjectSettings

    return ProjectSettings(globals=Globals(vertical=True, vertical_layout=layout))


def _layout_cut(fixture_dir, layout="wide_top", reactions=(), reframer=None, shots=None,
                segments=None):
    from autoraffkat.reactions import Reaction

    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    xml = build_multicam_fcpxml(
        tl,
        segments or [Segment("WIDE", "Laaja", 0.0, 4.0),
                     Segment("CLOSE_A", "Host", 4.0, 12.0),
                     Segment("CLOSE_B", "Guest", 12.0, 30.0),
                     Segment("WIDE", "Laaja", 30.0, 36.0)],
        [("host Track1", "Host"), ("guest Track2", "Guest")],
        Fraction(0), Fraction(36), "Asettelutesti",
        source="multicam.fcpxml", roles=_roles_for(tl),
        reactions=[Reaction(*r) for r in reactions],
        settings=_layout_settings(layout),
        reframer=reframer if reframer is not None else _StubReframer(scale=1.0, pos_x=0.0),
        shots=shots,
    )
    return tl, xml


def _transform_of(source):
    """Palauttaa (scale-attribuutti, pos_x, pos_y): skaala on akselipari."""
    node = source.find("adjust-transform")
    px, py = (float(v) for v in node.get("position").split())
    return node.get("scale"), px, py


def test_layout_wide_top_puts_the_closeup_in_the_lower_panel(fixture_dir):
    """Spinen kuva on lähikuva alapaneelissa: natiivikokoinen (konformi
    ``none``), rajattu paneelin kuvasuhteeseen ja siirretty paneelin kohdalle.

    Lähde 1920×1080 → 1080×1312: peittävä tasainen skaala 1,21481, ei
    rajausta, ja paneelin keskipiste 304 px projektin keskeltä alas =
    −15,83 %.
    """
    _, xml = _layout_cut(fixture_dir)
    source = next(s for s in ET.fromstring(xml).findall(".//spine/mc-clip/mc-source")
                  if s.get("srcEnable") != "audio")
    assert source.find("adjust-conform").get("type") == "none"
    assert source.find("adjust-crop") is None
    scale, px, py = _transform_of(source)
    assert scale == "1.21481 1.21481"
    assert abs(px) < 0.01
    assert abs(py - (-304 / 19.2)) < 0.01


def test_layout_wide_top_writes_the_wide_on_lane_one_above_the_spine(fixture_dir):
    """Laaja on omalla lanellaan, ylhäällä, ja se jatkuu yli leikkausten:
    yksi liitetty klippi osaa kohden, ei yksi per leikkaus."""
    _, xml = _layout_cut(fixture_dir)
    root = ET.fromstring(xml)
    wides = [c for c in root.iter("mc-clip")
             if c.get("lane") == "1" and "laaja" in (c.get("name") or "").lower()]
    assert len(wides) == 2   # fixturessa kaksi osaa
    for clip in wides:
        source = clip.find("mc-source")
        assert source.get("srcEnable") == "video"   # ääni tulee käsitellyistä mikeistä
        assert source.find("adjust-conform").get("type") == "none"
        scale, _px, py = _transform_of(source)
        assert scale == "0.562963 0.562963"   # laaja 1080×608: peittävä skaala
        assert abs(py - (656 / 19.2)) < 0.01     # paneelin keskipiste 656 px ylös


def test_layout_children_follow_the_dtd_order(fixture_dir):
    """DTD: ``adjust-crop`` ennen ``adjust-conform``ia ennen
    ``adjust-transform``ia. Final Cut hylkää väärän järjestyksen koko tuonnin."""
    _, xml = _layout_cut(fixture_dir)
    for source in ET.fromstring(xml).iter("mc-source"):
        tags = [c.tag for c in source if c.tag.startswith("adjust-")]
        if "adjust-crop" in tags:
            assert tags == ["adjust-crop", "adjust-conform", "adjust-transform"]


def test_layout_wide_bottom_swaps_the_panels(fixture_dir):
    _, top = _layout_cut(fixture_dir, "wide_top")
    _, bottom = _layout_cut(fixture_dir, "wide_bottom")
    top_y = _transform_of(next(s for s in ET.fromstring(top).findall(".//spine/mc-clip/mc-source")
                               if s.find("adjust-transform") is not None))[2]
    bottom_y = _transform_of(next(s for s in ET.fromstring(bottom).findall(".//spine/mc-clip/mc-source")
                                  if s.find("adjust-transform") is not None))[2]
    assert abs(top_y + bottom_y) < 0.01 and top_y < 0 < bottom_y


def test_layout_single_is_the_old_export(fixture_dir):
    """Oletus ei saa muuttaa vientiä: ``single`` on tavallinen pystyvienti."""
    _, single = _layout_cut(fixture_dir, "single")
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    old = build_multicam_fcpxml(
        tl,
        [Segment("WIDE", "Laaja", 0.0, 4.0), Segment("CLOSE_A", "Host", 4.0, 12.0),
         Segment("CLOSE_B", "Guest", 12.0, 30.0), Segment("WIDE", "Laaja", 30.0, 36.0)],
        [("host Track1", "Host"), ("guest Track2", "Guest")],
        Fraction(0), Fraction(36), "Asettelutesti",
        source="multicam.fcpxml", roles=_roles_for(tl),
        settings=_layout_settings("single"),
        reframer=_StubReframer(scale=1.0, pos_x=0.0),
    )
    assert single == old
    assert 'type="none"' not in single


def test_layout_asks_the_reframer_for_closeups_only_once_per_cut(fixture_dir):
    """Lähikuva kehystetään yhden kerran leikkausta kohden, kuten ennenkin."""
    stub = _StubReframer(scale=1.0, pos_x=0.0)
    _layout_cut(fixture_dir, reframer=stub)
    assert any(name.startswith("CLOSE_A") for name, _a, _b in stub.calls)


def test_layout_records_both_panels_for_the_render(fixture_dir):
    """Renderöinti saa saman geometrian: lähikuva paneelinaan ja laaja sen
    kumppanina."""
    shots = []
    _layout_cut(fixture_dir, shots=shots)
    close = [s for s in shots if s.lane == 0 and s.path]
    assert close
    for shot in close:
        assert shot.panel == (0, 608, 1080, 1312)
        assert shot.partner is not None
        assert shot.partner.panel == (0, 0, 1080, 608)
        assert "WIDE" in shot.partner.path


def test_layout_reactions_replace_the_closeup_panel_not_the_wide(fixture_dir):
    """Reaktio tulee alapaneeliin lanelle 2 (lane 1 on laaja), eikä
    neliöpinoa synny: laaja pysyy ylhäällä koko ajan."""
    _, xml = _layout_cut(fixture_dir, reactions=[("Guest", 8.0, 9.6, 2.1)])
    root = ET.fromstring(xml)
    reaction = next(c for c in root.iter("ref-clip") if "reaktio" in (c.get("name") or ""))
    assert reaction.get("lane") == "2"
    # Paneelin keskipisteen paikka on yhdistelmän ulkoinen sijainti.
    assert abs(_transform_of(reaction)[2] - (-304 / 19.2)) < 0.01
    media = next(m for m in root.iter("media") if m.get("id") == reaction.get("ref"))
    assert media.find(".//mc-source").find("adjust-crop") is None
    # Ei rajausta enää lainkaan (2026-11-19).
    assert len(list(root.iter("crop-rect"))) == 0


# ------------------------------------------------------- automaattinen asettelu


@pytest.fixture
def auto_numbers(monkeypatch):
    """Automaattisen asettelun makuarvot testin omiksi: pito 10 s, jakso
    vähintään 10 s. Kuvat 6 + 6 s ovat vuorottelua ja 24 s on pito."""
    from autoraffkat import autolayout

    monkeypatch.setattr(autolayout, "HOLD", 10.0)
    monkeypatch.setattr(autolayout, "MIN_RUN", 10.0)


_AUTO_SEGMENTS = [Segment("CLOSE_B", "Guest", 0.0, 6.0),
                  Segment("CLOSE_A", "Host", 6.0, 12.0),
                  Segment("CLOSE_A", "Host", 12.0, 36.0)]


def test_auto_layout_changes_with_the_situation(fixture_dir, auto_numbers):
    """Vuorottelu 0–12 s: paneelit (``none``-konformi, rajaus). Pito 12–36 s:
    kuva täyttää ruudun (``fill``). Spine katkeaa asettelun rajalla vaikka
    kulma on sama molemmin puolin: yhdistäminen söisi vaihdon."""
    _, xml = _layout_cut(fixture_dir, "auto", segments=_AUTO_SEGMENTS)
    clips = ET.fromstring(xml).findall(".//spine/mc-clip")
    kinds = []
    for clip in clips:
        source = next(s for s in clip.findall("mc-source") if s.get("srcEnable") != "audio")
        conform = source.find("adjust-conform")
        kinds.append((float(parse_time(clip.get("offset"))),
                      conform.get("type") if conform is not None else None))
    early = [t for off, t in kinds if off < 12]
    late = [t for off, t in kinds if off >= 12]
    assert early and set(early) == {"none"}
    assert late and set(late) == {"fill"}
    # Sama kulma (CLOSE_A) 6–12 s ja 12–36 s: kaksi eri klippiä, ei yhtä.
    assert any(off == 12 for off, _t in kinds)


def test_auto_layout_writes_the_wide_only_for_the_exchange(fixture_dir, auto_numbers):
    """Laaja on lanella 1 vain vuorottelun ajan: 12 sekuntia, ei koko jaksoa."""
    _, xml = _layout_cut(fixture_dir, "auto", segments=_AUTO_SEGMENTS)
    wides = [c for c in ET.fromstring(xml).iter("mc-clip")
             if c.get("lane") == "1" and "laaja" in (c.get("name") or "").lower()]
    assert len(wides) == 1
    assert parse_time(wides[0].get("duration")) == Fraction(12)


def test_auto_layout_asks_the_reframer_with_the_right_frame(fixture_dir, auto_numbers):
    """Paneelijaksolla paneelin kehys, pitoon koko ruudun (``None`` = oletus)."""
    stub = _StubReframer(scale=1.0, pos_x=0.0)
    _layout_cut(fixture_dir, "auto", segments=_AUTO_SEGMENTS, reframer=stub)
    assert (1080, 1312) in stub.frames
    assert None in stub.frames
    for (_key, t0, _t1), frame in zip(stub.calls, stub.frames, strict=True):
        assert (frame == (1080, 1312)) == (t0 < 12.0)


def test_auto_layout_reactions_follow_their_host(fixture_dir, auto_numbers):
    """Vuorottelun keskellä reaktio vaihtaa alapaneelin (lane 2); pidon
    aikana se on pinon puolikas (lane 1, 1080×960 paneeli)."""
    _, xml = _layout_cut(fixture_dir, "auto", segments=_AUTO_SEGMENTS,
                         reactions=[("Guest", 8.0, 9.6, 2.1), ("Guest", 20.0, 21.6, 2.1)])
    root = ET.fromstring(xml)
    reactions = sorted(
        (c for c in root.iter("ref-clip") if "reaktio" in (c.get("name") or "")),
        key=lambda c: parse_time(c.get("offset")))
    assert [c.get("lane") for c in reactions] == ["2", "1"]
    exchange, hold = (
        next(m for m in root.iter("media") if m.get("id") == c.get("ref"))
        .find(".//mc-source")
        for c in reactions)
    assert _transform_of(exchange)[0] == "1.21481 1.21481"   # 1080×1312 -paneeli
    assert _transform_of(hold)[0] == "0.888889 0.888889"     # pinon 1080×960 -paneeli


def test_auto_layout_records_panels_only_where_they_are_drawn(fixture_dir, auto_numbers):
    shots = []
    _layout_cut(fixture_dir, "auto", segments=_AUTO_SEGMENTS, shots=shots)
    base = [s for s in shots if s.lane == 0 and s.path]
    assert base
    for shot in base:
        assert (shot.panel is not None) == (shot.start < 12 * 25)
        assert (shot.partner is not None) == (shot.panel is not None)


def test_auto_layout_needs_a_named_wide(fixture_dir, auto_numbers):
    """Ilman laajaa ei ole mitä näyttää ylhäällä: kaikki jää yhdeksi kuvaksi."""
    from autoraffkat.model import ROLE_CLOSE, ROLE_MIC, TrackConfig

    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    from autoraffkat.analysis import resolve_roles

    roles = resolve_roles(tl, {
        "CLOSE_A": TrackConfig(role=ROLE_CLOSE, speaker="Host"),
        "CLOSE_B": TrackConfig(role=ROLE_CLOSE, speaker="Guest"),
        "host Track1": TrackConfig(role=ROLE_MIC, speaker="Host"),
        "guest Track2": TrackConfig(role=ROLE_MIC, speaker="Guest"),
    })
    xml = build_multicam_fcpxml(
        tl, _AUTO_SEGMENTS, [("host Track1", "Host"), ("guest Track2", "Guest")],
        Fraction(0), Fraction(36), "Ilman laajaa", source="multicam.fcpxml", roles=roles,
        settings=_layout_settings("auto"), reframer=_StubReframer(scale=1.0, pos_x=0.0))
    assert 'type="none"' not in xml


def test_audio_of_a_project_without_mic_roles_plays_on(fixture_dir):
    """Puhe luettiin kuvasta eikä mikkejä ole: lähteen ääni (miksaus) ei saa
    pudota viennistä. pp 57:n vienti tuli FCP:hen ilman ääntä, koska ainoa
    ääniraita oli «käyttämätön» ja jokaisen klipin ``mc-source`` oli ``video``."""
    tl = read_fcpxml(str(fixture_dir / "multicam.fcpxml"))
    segments = [Segment("WIDE", "Laaja", 0.0, 4.0), Segment("CLOSE_A", "Host", 4.0, 12.0)]
    xml = build_multicam_fcpxml(
        tl, segments, [], Fraction(0), Fraction(12), "Ilman mikkejä",
        source="multicam.fcpxml", passthrough=["host Track1"],
    )
    clips = ET.fromstring(xml).findall(".//spine/mc-clip")
    assert clips
    for clip in clips:
        audio = clip.findall('mc-source[@srcEnable="audio"]')
        assert len(audio) == 1, ET.tostring(clip)[:300]
    # eikä mitään ilman pyyntöä
    plain = build_multicam_fcpxml(
        tl, segments, [], Fraction(0), Fraction(12), "Ilman mikkejä", source="multicam.fcpxml",
    )
    assert not ET.fromstring(plain).findall('.//spine/mc-clip/mc-source[@srcEnable="audio"]')


def test_neighbouring_spans_of_different_shots_with_the_same_label_stay_apart():
    """Kuvan identiteetti on raidan avain, ei nimike.

    Kaksi lähikuvaa voi kattaa saman puhujan, jolloin molempien nimike on
    ``Host``. Jos peräkkäiset spänit yhdistettäisiin nimikkeen perusteella,
    toisen kuvan jakso katoaisi ensimmäisen sisään ja vientiin jäisi väärä
    kamera.
    """
    from autoraffkat.finalcut.write import _merge_spans
    from autoraffkat.model import Segment

    a = Segment(angle="CLOSE_A.mp4", label="Host", start=0.0, end=2.0)
    b = Segment(angle="CLOSE_B.mp4", label="Host", start=2.0, end=4.0)
    c = Segment(angle="CLOSE_B.mp4", label="Host", start=4.0, end=6.0)
    merged = _merge_spans([(a, 0, 48), (b, 48, 96), (c, 96, 144)])
    assert [(s.angle, x, y) for s, x, y in merged] == [
        ("CLOSE_A.mp4", 0, 48),
        ("CLOSE_B.mp4", 48, 144),
    ]


# ------------------------------------------------------------ Resolve-murre


def _flat(fixture_dir, **kw):
    tl = read_fcpxml(str(fixture_dir / "sync.fcpxml"))
    segments = [
        Segment("WIDE.mp4", "Laaja", 0.0, 3.3),
        Segment("CLOSE_A.mp4", "Host", 3.3, 20.0),
    ]
    return build_fcpxml(
        {m.key: m for m in tl.media}, segments,
        [("MIC_A.wav", "Host"), ("MIC_B.wav", "Guest")],
        tl.frame_duration, tl.start, tl.start + Fraction(20), "Testi", **kw)


def test_resolve_dialect_writes_version_1_9(fixture_dir):
    xml = _flat(fixture_dir, dialect="resolve")
    assert ET.fromstring(xml).get("version") == "1.9"


def test_resolve_dialect_puts_the_path_on_the_asset(fixture_dir):
    """1.9:ssä lähde on assetin ``src``-attribuutti, ei ``<media-rep>``."""
    root = ET.fromstring(_flat(fixture_dir, dialect="resolve"))
    assets = root.findall("./resources/asset")
    assert assets
    for asset in assets:
        assert asset.find("media-rep") is None
        assert asset.get("src", "").startswith("file://")


def test_default_dialect_still_writes_media_rep(fixture_dir):
    root = ET.fromstring(_flat(fixture_dir))
    assert root.get("version") == "1.10"
    assert all(a.find("media-rep") is not None
               for a in root.findall("./resources/asset"))


def test_unknown_dialect_is_an_error(fixture_dir):
    with pytest.raises(WriteError):
        _flat(fixture_dir, dialect="premiere")


def test_resolve_output_reads_back(fixture_dir, tmp_path):
    """Round-trip: our own reader accepts the 1.9 shape (assetin ``src``)."""
    xml = _flat(fixture_dir, dialect="resolve")
    path = tmp_path / "resolve.fcpxml"
    path.write_text(xml, encoding="utf-8")
    again = read_fcpxml(str(path))
    assert {m.key for m in again.media} >= {"WIDE.mp4", "CLOSE_A.mp4", "MIC_A.wav"}
    assert all(m.path for m in again.media)


def test_square_fallback_has_no_crop():
    """Vara-neliö: ei rajausta enää (2026-11-19) — Final Cutin
    akselikohtainen täyttö venyttäisi rajatun alueen. Paneeli näyttää
    lähteen keskeltä 1080 px viipaleen, mikä on neliö itsessään."""
    from autoraffkat.finalcut import write as fw

    text = "\n".join(fw._square_lines(1, ""))
    assert "adjust-crop" not in text


def test_square_fallback_needs_no_scale_either():
    """Skaalaa ei ole (1): kehys on lähde sellaisenaan ja paneeli
    leikkaa siitä keskiviipaleen."""
    from autoraffkat.finalcut import write as fw

    text = "\n".join(fw._square_lines(1, ""))
    assert '<adjust-transform position="0 28.125"/>' in text


class _Item:
    def __init__(self, width, height):
        self.width, self.height = width, height
        self.path = "wide.mp4"


class _Mc:
    media_id = "r1"


def _wide_clip_xml(item, panels, next_free=100):
    """Kirjoittaa laajan paneelin ja palauttaa (rivit, resurssit)."""
    from fractions import Fraction

    from autoraffkat.finalcut import write as w

    counter = [next_free]

    def next_id():
        counter[0] += 1
        return f"r{counter[0]}"

    return w._wide_clip(_Mc(), "angle-wide", item, panels, 0, 48,
                        Fraction(1, 24), next_id)


def test_a_wide_source_taller_than_its_panel_is_a_clipping_compound():
    """Issue #253: ilman rajausta laajan paneelin pysty- tai neliölähde peittäisi
    lähikuvan paneelia. Paneelinkokoinen yhdistelmä leikkaa sen."""
    from autoraffkat import layout

    panels = layout.panels(layout.LAYOUT_WIDE_TOP)
    assert layout.overflows_vertically(1080, 1080, panels.wide)
    lines, resources = _wide_clip_xml(_Item(1080, 1080), panels)
    text = "\n".join(lines)
    assert "<ref-clip" in text and "<mc-source" not in text
    xml = "<r>" + "\n".join(resources) + "</r>"
    root = ET.fromstring(xml)
    seq = root.find("media/sequence")
    fmt = root.find(f"format[@id='{seq.get('format')}']")
    assert (fmt.get("width"), fmt.get("height")) == (
        str(panels.wide.w), str(panels.wide.h))
    assert seq.find(".//mc-source/adjust-crop") is None


def test_a_wide_source_that_fits_its_panel_is_written_as_before():
    from autoraffkat import layout

    panels = layout.panels(layout.LAYOUT_WIDE_TOP)
    assert not layout.overflows_vertically(1920, 1080, panels.wide)
    lines, resources = _wide_clip_xml(_Item(1920, 1080), panels)
    assert resources == []
    assert "<mc-clip" in "\n".join(lines) and "<ref-clip" not in "\n".join(lines)


def test_layout_pair_puts_the_wide_on_top_only_where_the_cut_pairs_it(fixture_dir):
    """Oletusasettelu: lähikuvat koko ruudulla, ja laaja ylhäällä vain siinä
    kohdassa jossa leikkaus valitsi laajan (``Segment.paired``); alla
    puhujan lähikuva paneelissaan."""
    _, xml = _layout_cut(fixture_dir, "wide_pair", segments=[
        Segment("CLOSE_A", "Host", 0.0, 12.0),
        Segment("CLOSE_B", "Guest", 12.0, 20.0, focus="Guest", paired=True),
        Segment("CLOSE_A", "Host", 20.0, 36.0),
    ])
    root = ET.fromstring(xml)
    wides = [c for c in root.iter("mc-clip")
             if c.get("lane") == "1" and "laaja" in (c.get("name") or "").lower()]
    assert wides, "laaja puuttuu parin kohdalta"
    starts = sorted(float(parse_time(c.get("offset"))) for c in wides)
    ends = sorted(float(parse_time(c.get("offset")) + parse_time(c.get("duration")))
                  for c in wides)
    assert abs(starts[0] - 12.0) < 0.05 and abs(ends[-1] - 20.0) < 0.05
    # Parin lähikuva on alapaneelissa (konformi none), muut täyttävät ruudun.
    spine = [c for c in root.find(".//sequence/spine") if c.tag == "mc-clip"]
    kinds = {}
    for clip in spine:
        source = next((s for s in clip.findall("mc-source")
                       if s.get("srcEnable") != "audio"), None)
        conform = source.find("adjust-conform") if source is not None else None
        kinds[round(float(parse_time(clip.get("offset"))), 1)] = (
            conform.get("type") if conform is not None else "")
    assert any(v == "none" for k, v in kinds.items() if 12 <= k < 20)
    assert all(v != "none" for k, v in kinds.items() if k < 12 or k >= 20)
