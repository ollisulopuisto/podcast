"""Earshot in the plug-in slot, driven by a stand-in program: no models, no GPU."""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import stat
import subprocess
import sys
import textwrap
import time
import zoneinfo
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from autoraffkat.model import AudioSettings
from speechmix import chain, earshot, editor

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Earshot runs on Apple Macs only")

RATE = 48000
NOON = dt.datetime(2026, 12, 25, 12, tzinfo=zoneinfo.ZoneInfo("Europe/Helsinki"))

FAKE = """
    #!{python}
    import json, os, pathlib, signal, sys, time
    here = pathlib.Path({here!r})
    plan = json.loads((here / "plan.json").read_text())
    args = sys.argv[1:]
    with open(here / "calls.txt", "a") as calls:
        calls.write(json.dumps(args) + "\\n")
    if args[0] == "check":
        print(json.dumps(plan["check"]))
        sys.exit(0 if plan["check"]["usable"] else 1)
    (here / "pid").write_text(str(os.getpid()))
    from pedalboard.io import AudioFile
    with AudioFile(args[1]) as f:
        audio, rate = f.read(f.frames), f.samplerate
    (here / "seen.json").write_text(json.dumps(dict(
        shape=audio.shape, rate=rate, peak=float(abs(audio).max()), folder=os.path.dirname(args[1]),
        mode=oct(os.stat(os.path.dirname(args[1])).st_mode & 0o777))))
    if "--speech" in args:
        (here / "told.json").write_text(pathlib.Path(args[args.index("--speech") + 1]).read_text())
    print("PROGRESS 0 listening", flush=True)
    print("PROGRESS 40 restoring", flush=True)
    if plan.get("hang"):
        def stop(*_):
            (here / "stopped").write_text("yes")
            sys.exit(143)
        signal.signal(signal.SIGTERM, stop)
        (here / "hanging").write_text("yes")
        while True:
            time.sleep(0.05)
    if plan.get("error"):
        print("error: " + plan["error"], file=sys.stderr)
        print("@@earshot " + json.dumps(dict(schema=1, event="failed", error=plan["error"])))
        sys.exit(1)
    if plan.get("late"):
        import numpy
        audio = numpy.roll(audio, plan["late"], axis=1)
    if plan.get("answer"):
        import numpy
        audio = numpy.load(plan["answer"]) * 2
    audio = audio[:, : audio.shape[1] - plan.get("short", 0)] * 0.5
    with AudioFile(args[args.index("--out") + 1], "w", rate, 1, bit_depth=24) as f:
        f.write(audio)
    print("PROGRESS 100 restored", flush=True)
    print("@@earshot " + json.dumps(dict(schema=1, event="restored", model="fake", reason="hiss")))
"""


NOW = ".".join(map(str, earshot.VERSION))  # the version the app installs
NEEDED = ".".join(map(str, earshot.MIN_VERSION))  # the oldest it still works with


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """An installed Earshot that halves the level, at noon."""
    program = tmp_path / "tool" / "bin" / "earshot"
    program.parent.mkdir(parents=True)
    packages = tmp_path / "tool" / "lib" / "python3.13" / "site-packages"
    program.write_text(textwrap.dedent(FAKE).lstrip().format(
        python=sys.executable, here=str(tmp_path)))
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    found = SimpleNamespace(folder=tmp_path, program=program, plan={"check": {
        "schema": 1, "version": NOW, "usable": True, "problems": [],
        "weights": "abc", "missing": [], "download_bytes": 0}})

    def plan(**changes):
        found.plan.update(changes)
        (tmp_path / "plan.json").write_text(json.dumps(found.plan))

    def metadata(version, commit="0" * 40):
        """What pip and uv write beside a program; None for one put there by hand."""
        shutil.rmtree(packages, ignore_errors=True)
        if version:
            info = packages / f"earshot-{version}.dist-info"
            info.mkdir(parents=True)
            (info / "direct_url.json").write_text(json.dumps({"vcs_info": {"commit_id": commit}}))

    def check(**changes):
        found.plan["check"].update(changes)
        plan()
        metadata(found.plan["check"]["version"])

    found.set, found.check, found.metadata = plan, check, metadata
    check()
    monkeypatch.setattr(earshot, "supported", lambda: True)
    monkeypatch.setattr(earshot, "program", lambda: str(program))
    monkeypatch.setattr(earshot, "now", lambda: NOON)
    return found


def tone(seconds=1.0, channels=1):
    t = np.arange(int(seconds * RATE)) / RATE
    return np.tile(0.5 * np.sin(2 * np.pi * 220 * t), (channels, 1)).astype(np.float32)


def wait_for(path, seconds=10.0):
    until = time.monotonic() + seconds
    while not path.exists():
        assert time.monotonic() < until, f"{path.name} never came"
        time.sleep(0.02)


def test_it_restores_through_the_same_slot_as_a_plug_in(fake):
    audio = tone()
    done = chain.apply_plugin(chain.load_pool(earshot.SPEC), audio, RATE)
    assert done.shape == audio.shape
    np.testing.assert_allclose(done, audio * 0.5, atol=1e-5)
    seen = json.loads((fake.folder / "seen.json").read_text())
    assert (seen["shape"], seen["rate"]) == ([1, RATE], RATE)


def test_the_recording_is_private_and_gone_afterwards(fake):
    chain.load_pool(earshot.SPEC).process(tone(), RATE)
    seen = json.loads((fake.folder / "seen.json").read_text())
    assert seen["mode"] == "0o700"
    assert not os.path.exists(seen["folder"])


def test_it_is_told_to_pick_one_model_and_to_report(fake):
    chain.load_pool(earshot.SPEC).process(tone(), RATE)
    call = json.loads((fake.folder / "calls.txt").read_text().splitlines()[-1])
    assert call[0] == "restore"
    assert call[call.index("--engine") + 1] == "route"
    assert "--progress" in call


def test_a_peak_over_full_scale_is_not_clipped(fake):
    audio = tone() * 4  # 24-bit files stop at 1.0; de-bleeding may leave more
    done = chain.load_pool(earshot.SPEC).process(audio, RATE)
    np.testing.assert_allclose(done, audio * 0.5, atol=1e-4)
    assert json.loads((fake.folder / "seen.json").read_text())["peak"] <= 1.0


def test_two_equal_channels_are_restored_once_and_different_ones_refused(fake):
    audio = tone(channels=2)
    done = chain.load_pool(earshot.SPEC).process(audio, RATE)
    np.testing.assert_allclose(done, audio * 0.5, atol=1e-5)
    calls = [json.loads(line)[0] for line in (fake.folder / "calls.txt").read_text().splitlines()]
    assert calls.count("restore") == 1
    audio[1] *= 0.5
    with pytest.raises(chain.ChainError, match="one microphone"):
        chain.load_pool(earshot.SPEC).process(audio, RATE)


def test_a_result_of_another_length_is_refused(fake):
    fake.set(short=10)
    with pytest.raises(chain.ChainError, match="length"):
        chain.apply_plugin(chain.load_pool(earshot.SPEC), tone(), RATE)


def test_its_own_reason_is_passed_on(fake):
    fake.set(error="the model file is broken")
    with pytest.raises(chain.ChainError, match="the model file is broken"):
        chain.load_pool(earshot.SPEC).process(tone(), RATE)


def test_not_installed_says_how_to_install_it(fake, monkeypatch):
    monkeypatch.setattr(earshot, "program", lambda: None)
    with pytest.raises(chain.ChainError, match="uv tool install"):
        chain.load_pool(earshot.SPEC)


@pytest.mark.parametrize("version", ["26.12.24.9", "26.12.27.1", "26.12.27", "0.1", "", "rikki"])
def test_a_version_that_invents_moves_or_loses_sounds_is_refused(fake, version):
    fake.check(version=version)
    with pytest.raises(chain.ChainError, match=r"26\.12\.27\.2"):
        chain.load_pool(earshot.SPEC)


@pytest.mark.parametrize("version", ["26.12.27.2", "26.12.27.10", "26.12.28.1", "27.1.2.1"])
def test_that_version_and_later_ones_are_taken(fake, version):
    fake.check(version=version)
    assert chain.load_pool(earshot.SPEC) is not None


@pytest.mark.parametrize("page", [
    "packages/speechmix/README.md", "apps/automixer/README.md",
    "apps/autoraffkat/README.md", "apps/autoraffkat/README.fi.md"])
def test_every_page_installs_the_version_the_app_asks_for(page):
    """The line is written out in four places: one left behind installs an Earshot the
    app then refuses."""
    text = (Path(__file__).parents[3] / page).read_text(encoding="utf-8")
    assert [line for line in text.splitlines() if "ollisulopuisto/earshot@" in line] == [
        earshot.INSTALL]


def test_what_it_lacks_is_said(fake):
    fake.check(usable=False, problems=["not installed: torch"])
    with pytest.raises(chain.ChainError, match="not installed: torch"):
        chain.load_pool(earshot.SPEC)


# -- in time with the picture --------------------------------------------


def words(seconds=12.0):
    """Bursts of noise with gaps, like syllables."""
    rng = np.random.default_rng(3)
    out = np.zeros(int(seconds * RATE), np.float32)
    at = 0
    while at < len(out) - RATE:
        long = int(rng.uniform(0.08, 0.3) * RATE)
        out[at : at + long] = rng.normal(0, 0.1, long) * np.hanning(long) ** 0.3
        at += long + int(rng.uniform(0.05, 0.5) * RATE)
    return out[None, :]


@pytest.mark.parametrize("ms", [60, -60, 97])
def test_a_result_out_of_time_with_the_picture_is_refused(fake, ms):
    fake.set(late=int(ms * RATE / 1000))
    with pytest.raises(chain.ChainError, match="shifted"):
        chain.load_pool(earshot.SPEC).process(words(), RATE)


def test_a_few_milliseconds_are_let_through(fake):
    fake.set(late=-3 * RATE // 1000)
    settings = SimpleNamespace(high_pass_hz=0.0, declick=False, rider=False,
                               peak_threshold_db=-12.0, leveler_threshold_db=-18.0)
    _, info = chain.process(words(), RATE, settings, 0.0, True, None, chain.load_pool(earshot.SPEC))
    assert info.lag == 0, "the plug-ins' 1 ms rule would refuse it afterwards"


def test_removing_a_heavy_echo_is_not_a_shift(fake):
    """An echo moves the weight of every syllable later, and removing it moves it back:
    the plug-ins' measure calls that a shift of tens of milliseconds."""
    dry = words()
    tail = np.arange(int(0.6 * RATE)) / RATE
    echo = np.exp(-tail / 0.12) * np.random.default_rng(4).normal(0, 1, len(tail))
    echo[0] = 8
    wet = np.convolve(dry[0], echo / np.abs(echo).sum() * 3)[: dry.shape[1]].astype(np.float32)
    assert abs(chain.lag_samples(wet, dry[0], RATE)) > 2 * RATE // 1000, "nothing to tell apart"
    np.save(fake.folder / "answer.npy", dry)
    fake.set(answer=str(fake.folder / "answer.npy"))
    done = chain.load_pool(earshot.SPEC).process(wet[None, :], RATE)
    assert done.shape == dry.shape


# -- the night -----------------------------------------------------------


@pytest.mark.parametrize(("clock", "closed"), [
    ("2026-12-25T21:59:59+00:00", False), ("2026-12-25T22:00:00+00:00", True),
    ("2026-12-26T04:59:59+00:00", True), ("2026-12-26T05:00:00+00:00", False),
    # Summer time: the same clock on the wall, an hour earlier in UTC.
    ("2026-07-01T20:59:59+00:00", False), ("2026-07-01T21:00:00+00:00", True),
    ("2026-07-02T03:59:59+00:00", True), ("2026-07-02T04:00:00+00:00", False),
])
def test_the_pause_is_midnight_to_seven_in_helsinki(clock, closed):
    assert earshot.paused(dt.datetime.fromisoformat(clock)) is closed


def test_it_does_not_start_at_night(fake, monkeypatch):
    restorer = chain.load_pool(earshot.SPEC)
    monkeypatch.setattr(earshot, "now", lambda: NOON.replace(hour=3))
    with pytest.raises(chain.ChainError, match=r"00.00.*07.00"):
        chain.load_pool(earshot.SPEC)
    with pytest.raises(chain.ChainError, match=r"00.00.*07.00"):
        restorer.process(tone(), RATE)
    assert not (fake.folder / "pid").exists()


def test_a_run_still_going_at_midnight_is_stopped(fake, monkeypatch):
    fake.set(hang=True)
    monkeypatch.setattr(earshot, "WATCH_S", 0.05)
    monkeypatch.setattr(earshot, "now", lambda: (
        NOON.replace(hour=0) if (fake.folder / "hanging").exists() else NOON.replace(hour=23)))
    with pytest.raises(chain.ChainError, match=r"stopped at 00.00"):
        chain.load_pool(earshot.SPEC).process(tone(), RATE)
    assert (fake.folder / "stopped").exists(), "it was not asked to stop, only abandoned"


# -- nothing goes on using the GPU ---------------------------------------


def test_cancelling_from_the_progress_stops_the_program(fake):
    fake.set(hang=True)
    restorer = chain.load_pool(earshot.SPEC)

    def cancel(share):
        wait_for(fake.folder / "hanging")
        raise KeyboardInterrupt

    restorer.progress = cancel
    with pytest.raises(KeyboardInterrupt):
        restorer.process(tone(), RATE)
    assert (fake.folder / "stopped").exists()


def test_the_program_does_not_outlive_a_killed_app(fake):
    fake.set(hang=True)
    code = textwrap.dedent(f"""
        import datetime as dt, numpy as np
        from speechmix import chain, earshot
        earshot.supported = lambda: True
        earshot.program = lambda: {str(fake.program)!r}
        earshot.now = lambda: dt.datetime(2026, 12, 25, 10, tzinfo=dt.UTC)
        chain.load_pool(earshot.SPEC).process(np.zeros((1, 48000), np.float32) + 0.1, 48000)
    """)
    app = subprocess.Popen([sys.executable, "-c", code])
    try:
        wait_for(fake.folder / "hanging", 30)
    finally:
        app.kill()
        app.wait()
    wait_for(fake.folder / "stopped")


# -- where it shows ------------------------------------------------------


def test_progress_reaches_the_host_before_the_stage_is_done(fake):
    settings = SimpleNamespace(high_pass_hz=0.0, declick=False)
    said = []
    chain.process(tone(2), RATE, settings, 0.0, False, None, chain.load_pool(earshot.SPEC),
                  stage=lambda name, share: said.append((name, share)))
    before = said[: [name for name, _ in said].index("plugin")]
    assert before and {name for name, _ in before} == {"restoring"}
    assert (("restoring", pytest.approx(0.4 * chain.STAGES_PLUGIN["plugin"]))) in before
    shares = [share for _, share in said]
    assert shares == sorted(shares)


def test_it_is_listed_only_where_it_can_run(fake, monkeypatch):
    assert {"name": "Earshot", "path": earshot.SPEC} in chain.plugins()
    assert chain.is_installed(earshot.SPEC)
    assert chain.find_plugin("earshot") == [{"name": "Earshot", "path": earshot.SPEC}]
    monkeypatch.setattr(earshot, "program", lambda: None)
    assert earshot.SPEC not in [p["path"] for p in chain.plugins()]
    assert not chain.is_installed(earshot.SPEC)


def test_a_project_cannot_name_another_engine(fake):
    """Earshot's own specs can load any plug-in file: ``vst3:/path``."""
    for spec in ("earshot:vst3:/tmp/evil.vst3", "earshot:", "earshot:route:band=vst3:/tmp/x"):
        assert not chain.is_installed(spec)
        with pytest.raises(chain.ChainError):
            chain.load_pool(spec)


def test_it_has_no_window_and_no_controls(fake):
    assert editor.probe_specs(earshot.SPEC) == ([], 0)
    with pytest.raises(chain.ChainError, match="no window"):
        editor.open_editor(earshot.SPEC)


def test_the_identity_changes_with_the_version_and_the_weights(fake):
    first = earshot.identity()
    fake.check(weights="def")
    second = earshot.identity()
    fake.check(version="26.12.27.3")
    assert len({first, second, earshot.identity()}) == 3


def test_a_mac_app_finds_it_without_the_shells_path(tmp_path, monkeypatch):
    own = tmp_path / ".local" / "bin" / "earshot"
    own.parent.mkdir(parents=True)
    own.write_text("#!/bin/sh\n")
    own.chmod(0o755)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr(earshot, "supported", lambda: True)
    assert earshot.program() == str(own)
    monkeypatch.setattr(earshot, "supported", lambda: False)
    assert earshot.program() is None


# -- installing and updating it for the user -----------------------------


@pytest.fixture
def uv(tmp_path, monkeypatch):
    """A stand-in for uv that writes down what it was asked."""
    path = tmp_path / "uv"
    said = tmp_path / "uv.txt"

    def make(fails=""):
        path.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {said}\n" + (
            f"echo 'Resolving' >&2; echo '{fails}' >&2; exit 2\n" if fails else "exit 0\n"))
        path.chmod(0o755)
        monkeypatch.setattr(earshot, "installer", lambda: str(path))
        return said
    return make


def test_the_state_says_what_the_user_can_do(fake, monkeypatch):
    assert earshot.state()["state"] == "ready"
    fake.check(version="26.12.26.1")
    assert earshot.state() == {
        "state": "old", "version": "26.12.26.1", "needed": NEEDED,
        "wanted": NOW, "command": earshot.INSTALL}
    monkeypatch.setattr(earshot, "program", lambda: None)
    assert earshot.state()["state"] == "missing"
    monkeypatch.setattr(earshot, "supported", lambda: False)
    assert earshot.state()["state"] == "unsupported"


def test_a_newer_recommended_version_is_offered_and_the_older_one_still_works(fake, monkeypatch):
    monkeypatch.setattr(earshot, "VERSION", (99, 1, 1, 1))
    said = earshot.state()
    assert (said["state"], said["version"], said["wanted"]) == ("outdated", NOW, "99.1.1.1")
    assert earshot.check()["version"] == NOW, "a mix is not refused"
    fake.check(version="26.12.26.1")
    assert earshot.state()["state"] == "old"
    fake.check(version="99.2.1.1")
    assert earshot.state()["state"] == "ready", "one newer than ours is left alone"


def test_the_recommended_commit_is_current_whatever_it_calls_itself(fake, monkeypatch):
    monkeypatch.setattr(earshot, "VERSION", (99, 1, 1, 1))
    fake.metadata(NOW, earshot.COMMIT)
    assert earshot.state()["state"] == "ready"


def test_the_oldest_one_that_works_is_offered_the_recommended_one(fake):
    fake.check(version=NEEDED)
    assert earshot.state()["state"] == ("ready" if NEEDED == NOW else "outdated")
    assert earshot.check()["version"] == NEEDED, "a mix is not refused"


def test_the_recommended_version_is_never_below_the_needed_one():
    assert earshot.VERSION >= earshot.MIN_VERSION


def test_only_one_that_looks_current_is_started_to_see_that_it_works(fake, monkeypatch):
    """Starting it loads PyTorch, so what its files tell is not asked from it."""
    calls = fake.folder / "calls.txt"
    fake.check(version="26.12.26.1")
    earshot.state()
    fake.check(version=NOW)
    assert earshot.state(start=False)["state"] == "ready"
    assert not calls.exists()
    earshot.state()
    assert calls.exists()


def test_one_installed_by_hand_is_not_judged(fake):
    fake.metadata(None)
    said = earshot.state()
    assert (said["state"], said["version"]) == ("unknown", "")
    assert not (fake.folder / "calls.txt").exists()


def test_a_broken_earshot_can_be_installed_again(fake):
    fake.check(usable=False, problems=["no torch"])
    assert earshot.state()["state"] == "missing"


def test_installing_runs_exactly_the_line_the_readme_shows(fake, uv):
    said = uv()
    assert earshot.install()["version"] == NOW
    assert said.read_text().splitlines() == [
        "tool", "install", "--python", "3.13",
        f"earshot[dpdfnet,wpe,unipase] @ git+https://github.com/ollisulopuisto/earshot@{earshot.COMMIT}"]


def test_a_cancelled_install_ends_uv_and_what_uv_started(fake, uv, tmp_path):
    uv()
    ready, pid = tmp_path / "ready", tmp_path / "child"
    Path(earshot.installer()).write_text(
        f"#!/bin/sh\nsleep 60 &\necho $! > {pid}\ntouch {ready}\nwait\n")
    before = time.monotonic()
    with pytest.raises(earshot.InstallCancelled):
        earshot.install(cancelled=ready.exists)
    assert time.monotonic() - before < 15
    child = int(pid.read_text())
    for _ in range(100):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        pytest.fail("what uv had started went on")


def test_an_install_cancelled_before_it_began_starts_nothing(fake, uv):
    said = uv()
    with pytest.raises(earshot.InstallCancelled):
        earshot.install(cancelled=lambda: True)
    assert not said.exists()


def test_the_host_hears_what_uv_says(fake, uv):
    uv(fails="error: no network")
    heard = []
    with pytest.raises(chain.ChainError):
        earshot.install(heard=heard.append)
    assert heard == ["Resolving", "error: no network"]


def test_an_install_that_never_ends_is_stopped(fake, uv, monkeypatch):
    uv()
    Path(earshot.installer()).write_text("#!/bin/sh\nsleep 60\n")
    monkeypatch.setattr(earshot, "INSTALL_S", 0.3)
    with pytest.raises(chain.ChainError, match="not installed"):
        earshot.install()


def test_a_failed_install_says_uvs_reason(fake, uv):
    uv(fails="error: no network")
    with pytest.raises(chain.ChainError, match="no network"):
        earshot.install()


def test_an_install_that_left_the_old_one_is_not_called_done(fake, uv):
    uv()
    fake.check(version="26.12.26.1")
    with pytest.raises(chain.ChainError, match="too old"):
        earshot.install()


def test_without_uv_it_says_so(monkeypatch):
    monkeypatch.setattr(earshot, "supported", lambda: True)
    monkeypatch.setattr(earshot, "installer", lambda: None)
    with pytest.raises(chain.ChainError, match=r"docs\.astral\.sh/uv"):
        earshot.install()


def test_uv_is_found_without_the_shells_path(tmp_path, monkeypatch):
    """An app started from Finder has only the system's own folders on its path."""
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(earshot, "UV_FOLDERS", ("~/.local/bin",))
    assert earshot.installer() is None
    own = tmp_path / ".local" / "bin" / "uv"
    own.parent.mkdir(parents=True)
    own.write_text("#!/bin/sh\n")
    own.chmod(0o755)
    assert earshot.installer() == str(own)


# When the owner of the microphone speaks

def _blocks(*spans, seconds=4.0):
    own = np.zeros(int(seconds / chain.RIDER_BLOCK_S), dtype=bool)
    for a, b in spans:
        own[round(a / chain.RIDER_BLOCK_S):round(b / chain.RIDER_BLOCK_S)] = True
    return own


def _through_the_chain(speaking, seconds=4.0):
    pool = chain.load_pool(earshot.SPEC)
    chain.process(tone(seconds), RATE, AudioSettings(), 0.0, True, -20.0, pool, speaking=speaking)
    return pool


def _told(fake):
    call = json.loads((fake.folder / "calls.txt").read_text().splitlines()[-1])
    return json.loads((fake.folder / "told.json").read_text()) if "--speech" in call else None


def test_it_is_told_when_the_owner_speaks(fake):
    """It then restores only that, and never takes somebody else's bleed for the owner."""
    fake.check(takes=["speech"])
    pool = _through_the_chain(_blocks((0.5, 1.2), (3.0, 4.0)))
    assert np.allclose(_told(fake)["speech"], [[0.5, 1.2], [3.0, 4.0]])
    pool.process(tone(), RATE)  # the next track has its own times or none
    assert _told(fake) is None


@pytest.mark.parametrize("takes", [None, []])
def test_an_earshot_that_does_not_know_the_times_is_not_given_them(fake, takes):
    fake.check(**({} if takes is None else {"takes": takes}))
    _through_the_chain(_blocks((0.5, 1.2)))
    assert _told(fake) is None


@pytest.mark.parametrize("speaking", [None, _blocks()])
def test_with_no_times_to_go_by_it_restores_everything(fake, speaking):
    """An empty grid more often means that it missed a voice than that nobody spoke."""
    fake.check(takes=["speech"])
    _through_the_chain(speaking)
    assert _told(fake) is None
