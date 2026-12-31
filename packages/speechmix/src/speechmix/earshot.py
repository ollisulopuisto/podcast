"""Earshot: an open restorer in the plug-in slot, off unless the user picks it.

https://github.com/ollisulopuisto/earshot (Apache-2.0). It brings PyTorch and a gigabyte
of models, so it is installed on its own and run as a program; nothing of it is in
our apps. ``SPEC`` stands where a plug-in's path would, and is the one spec accepted:
Earshot's own can name any plug-in file to load, and a project may come from a stranger.

One microphone at a time, whole: Earshot listens to the track and settles on one model
for all of it. Cut into our own pieces, a voice could change between them.

Not decided here: whether it is better than dxRevive. No one had listened to a whole
restored call when this was written (2026-12-25).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import zoneinfo
from collections.abc import Callable
from pathlib import Path

import numpy as np

from . import log
from .errors import ChainError
from .messages import t

NAME = "Earshot"
SPEC = "earshot:route"
# Before commit 45fcd24 RE-USE made up sounds where the speaker only listened, and
# Sidon then dropped real short replies: on one 56-minute call 20 real sounds missing
# and 9.5 s made up, against 5 and 1.0 s after (Earshot's measurement, 2026-12-25).
# Before 26.12.26.1 Sidon also put the voice 2.4 ms early (117 samples at 48 kHz, the
# median of ten voices; 3 samples late since. Earshot's measurement): not heard alone,
# but past the 1 ms our plug-ins are held to, and other microphones hear the same voice.
# Before 26.12.27.1 Sidon still left out short replies on calls: 6 lost sounds on one
# 56-minute call, 1 since (0.08 s), with no more made up (Earshot's measurement).
# 26.12.27.1 put noises back with them: the owner heard three among ten sounds.
MIN_VERSION = (26, 12, 27, 2)
# The one to install, and its version. Above MIN_VERSION the update is offered, not required.
# 26.12.31.1 restores only the owner's turns and nothing that is digitally silent: ten minutes
# of a real export took 1298 s in a mix, 2345 before (Earshot's measurement, 2026-12-30).
VERSION = (26, 12, 31, 1)
COMMIT = "acaea7f9544342161a16e754747b7bb6e5688670"
INSTALL = ('uv tool install --python 3.13 "earshot[dpdfnet,wpe,unipase] @ '
           f'git+https://github.com/ollisulopuisto/earshot@{COMMIT}"')

# Where uv puts itself: its own installer, cargo, Homebrew on Apple silicon and on Intel.
UV_FOLDERS = ("~/.local/bin", "~/.cargo/bin", "/opt/homebrew/bin", "/usr/local/bin")
INSTALL_S = 3600.0  # a slow line, not a measurement: PyTorch is hundreds of megabytes

# The owner's rule: no GPU work from midnight to seven, Helsinki time. Earshot does not
# keep it, so whoever starts Earshot does.
PAUSE = (0, 7)
WATCH_S = 5.0  # between looks at the clock; the wall's, so a sleeping Mac is noticed
STOP_S = 20.0  # to end its child programs before it is killed

# How far the result may sit from the input: one picture frame at 25 a second. The
# plug-ins' rule (1 ms, on the envelope) refused most right results. Measured 2026-12-25 on
# three synthetic voices whose clean original was at hand: RE-USE does not move the voice,
# Sidon put it 2 to 3 ms early (no longer: MIN_VERSION). Taking a heavy echo away read as
# -16 to -45 ms on the envelope and 0 to -25 ms on onsets, against at most 5 ms for real.
MAX_SHIFT_MS = 40

# The program ends when our end of its standard input closes, however we ended: a killed
# app would otherwise leave an hour of GPU work running with no one waiting for it.
_TETHER = """
exec 3<&0
"$@" </dev/null 3<&- &
child=$!
trap 'kill -TERM $child 2>/dev/null' TERM INT
( trap - TERM INT; read -r _ <&3; kill -TERM $child 2>/dev/null ) >/dev/null 2>&1 &
watcher=$!
wait $child; code=$?
while kill -0 $child 2>/dev/null; do wait $child; code=$?; done
kill $watcher 2>/dev/null
exit $code
"""


class InstallCancelled(ChainError):
    """The user stopped the install: nothing to show as an error."""


def supported() -> bool:
    """Apple Macs: the models it was measured with run nowhere else."""
    return (sys.platform, platform.machine()) == ("darwin", "arm64")


def program() -> str | None:
    """The installed ``earshot``. An app started from Finder has no shell's PATH."""
    if not supported():
        return None
    own = Path.home() / ".local" / "bin" / "earshot"  # where uv and pipx put it
    return shutil.which("earshot") or (str(own) if os.access(own, os.X_OK) else None)


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def paused(when: dt.datetime | None = None) -> bool:
    # Looked up here: Windows has no time zones of its own, and imports this module too.
    local = (when or now()).astimezone(zoneinfo.ZoneInfo("Europe/Helsinki"))
    return PAUSE[0] <= local.hour < PAUSE[1]


def _refuse_at_night() -> None:
    if paused():
        raise ChainError(t("audio.earshot_paused"))


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text))


def _dotted(version: tuple[int, ...]) -> str:
    return ".".join(map(str, version))


def check() -> dict:
    """What the installed Earshot says of itself; refuses one that cannot be used."""
    found = _ask()
    if found is None:
        raise ChainError(t("audio.earshot_missing", command=INSTALL))
    if _version(str(found.get("version", ""))) < MIN_VERSION:
        raise ChainError(t("audio.earshot_old", version=found.get("version") or "?",
                           wanted=_dotted(MIN_VERSION), command=INSTALL))
    if not found.get("usable"):
        raise ChainError(t("audio.earshot_failed",
                           error="; ".join(map(str, found.get("problems") or ["?"]))))
    return found


def _ask() -> dict | None:
    """The installed Earshot's own report, or None when there is none that answers."""
    path = program()
    if not path:
        return None
    try:
        said = subprocess.run([path, "check", "--engine", "route", "--json"],
                              capture_output=True, text=True, timeout=120, check=False)
        return dict(json.loads(said.stdout.strip().splitlines()[-1]))
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, IndexError):
        return None


def installed(path: str) -> dict:
    """``version`` and ``commit`` of the Earshot at ``path``, from what uv and pip write
    beside it; empty when they do not say. Does not start it, which loads PyTorch."""
    found = {"version": "", "commit": ""}
    try:
        root = Path(path).resolve().parent.parent
        info = list(root.glob("lib/python*/site-packages/earshot-*.dist-info"))
        if len(info) == 1:
            found["version"] = info[0].name.removeprefix("earshot-").removesuffix(".dist-info")
            origin = json.loads((info[0] / "direct_url.json").read_text(encoding="utf-8"))
            found["commit"] = str(origin["vcs_info"]["commit_id"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return found


def state(start: bool = True) -> dict:
    """For an app's button. ``unsupported``: not on this computer. ``missing``. ``old``:
    refused by :func:`check`. ``outdated``: works, and a newer one is recommended.
    ``ready``. ``unknown``: installed some other way, so nothing is claimed of it.

    One that looks current is started once to see that it works; one that does not counts
    as missing, since installing it again is the cure. ``start=False`` trusts its files."""
    path = program()
    found = installed(path) if path else {"version": "", "commit": ""}
    version = _version(found["version"])
    if not supported():
        name = "unsupported"
    elif not path:
        name = "missing"
    elif not version:
        name = "unknown"
    elif version < MIN_VERSION:
        name = "old"
    elif version < VERSION and found["commit"] != COMMIT:
        name = "outdated"
    else:
        name = "ready" if not start or (_ask() or {}).get("usable") else "missing"
    return {"state": name, "version": found["version"], "needed": _dotted(MIN_VERSION),
            "wanted": _dotted(VERSION), "command": INSTALL}


def installer() -> str | None:
    """uv, also for an app started from Finder, which has no shell's PATH."""
    for folder in UV_FOLDERS:
        own = Path(folder).expanduser() / "uv"
        if os.access(own, os.X_OK):
            return str(own)
    return shutil.which("uv")


def install(cancelled: Callable[[], bool] = lambda: False,
            heard: Callable[[str], None] | None = None) -> dict:
    """Runs the README's own line and says what is installed after it. The same line
    updates: uv replaces a tool whose commit differs (tried with uv 0.14.0). Takes
    minutes, since PyTorch comes with it; do not call it while a track is restored.

    ``cancelled`` is asked a few times a second, and ``InstallCancelled`` raised when it
    says so. Stopped while uv downloads or builds, the old one stays as it was (tried
    with uv 0.14.0). ``heard`` gets uv's lines, from another thread."""
    uv = installer()
    if not uv:
        raise ChainError(t("audio.earshot_no_uv"))
    if cancelled():
        raise InstallCancelled
    lines: list[str] = []

    def listen(pipe) -> None:
        for line in pipe:
            if line.strip():
                lines.append(line.strip())
                if heard:
                    heard(line.strip())

    try:
        # From the home folder: uv reads settings from the folder it is started in.
        child = subprocess.Popen([uv, *shlex.split(INSTALL)[1:]], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 encoding="utf-8", errors="replace", cwd=Path.home(),
                                 start_new_session=True)
    except OSError as exc:
        raise ChainError(t("audio.earshot_install_failed", error=exc)) from exc
    listener = threading.Thread(target=listen, args=(child.stdout,), daemon=True)
    listener.start()
    until = time.monotonic() + INSTALL_S
    try:
        while child.poll() is None:
            if cancelled():
                raise InstallCancelled
            if time.monotonic() > until:
                raise ChainError(t("audio.earshot_install_failed", error=f"{INSTALL_S:.0f} s"))
            time.sleep(0.2)
    finally:
        _end_group(child)
        listener.join(STOP_S)
    if child.returncode:
        raise ChainError(t("audio.earshot_install_failed",
                           error=" ".join(lines[-3:]) or f"uv {child.returncode}"))
    found = check()
    if state(start=False)["state"] == "outdated":  # uv put the new one somewhere else
        raise ChainError(t("audio.earshot_install_failed",
                           error=f"{program()}: {found['version']}"))
    return found


def _end_group(child: subprocess.Popen) -> None:
    """Ends uv with the git and the builds it has started."""
    if child.poll() is not None:
        return
    for how in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(child.pid, how)
            child.wait(STOP_S)
            return
        except ProcessLookupError:
            child.wait()
            return
        except subprocess.TimeoutExpired:
            continue


def identity() -> str:
    """For a cache key: another version or other weights give another sound."""
    found = check()
    return f"{SPEC} {found['version']} {found.get('weights', '')}"


def _onsets(x: np.ndarray, rate: int) -> np.ndarray:
    """How steeply the voice band rises, in steps of a millisecond."""
    from scipy import signal

    step = max(1, rate // 1000)
    sos = signal.butter(4, [300, 3400], "bandpass", fs=rate, output="sos")
    state = np.zeros((len(sos), 2))
    levels = []
    for at in range(0, len(x) // step * step, 60_000 * step):  # a minute at a time
        block, state = signal.sosfilt(sos, x[at : at + 60_000 * step], zi=state)
        block = block[: len(block) // step * step].reshape(-1, step)
        levels.append(np.sqrt((block**2).mean(axis=1)))
    level = np.concatenate(levels) if levels else np.zeros(1)
    level = np.convolve(level, np.hanning(12) / np.hanning(12).sum(), mode="same")
    log_level = np.log(level + 1e-3 * level.max() + 1e-9)
    return np.maximum(np.diff(log_level, prepend=log_level[0]), 0.0)


def shift_ms(before: np.ndarray, after: np.ndarray, rate: int) -> int:
    """How much later ``after`` is than ``before``, in milliseconds."""
    from scipy import signal

    a, b = _onsets(before, rate), _onsets(after, rate)
    a, b = a - a.mean(), b - b.mean()
    if not a.any() or not b.any():
        return 0
    return int(np.argmax(signal.fftconvolve(b, a[::-1]))) - (len(a) - 1)


def turns(speaking: np.ndarray | None, block_s: float) -> list[tuple[float, float]]:
    """The runs of a mask that has one value for each ``block_s`` seconds, in seconds."""
    if speaking is None:
        return []
    edges = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(speaking, dtype=int), [0]])))
    return [(round(float(a * block_s), 3), round(float(b * block_s), 3))
            for a, b in zip(edges[::2], edges[1::2], strict=True)]


class Restorer:
    """What ``chain.apply_plugin`` runs; made on the way to a run, so it checks first."""

    def __init__(self):
        _refuse_at_night()
        found = check()
        self.path = program()
        self.progress = None  # called with 0..1 while it works; raising stops the work
        self.turns = None  # [(start, end)] in seconds: when this track's owner speaks
        self.takes_turns = "speech" in (found.get("takes") or [])
        if found.get("missing"):
            size = found.get("download_bytes")
            log.LOGGER.warning("Earshot fetches its models first, up to %s",
                               f"{size / 1e9:.1f} GB" if size else "an unknown size")

    def process(self, audio: np.ndarray, rate: int, reset: bool = True) -> np.ndarray:
        """``reset`` is the slot's; every run here is a new program, so it always is."""
        del reset
        if any(not np.array_equal(audio[0], other) for other in audio[1:]):
            raise ChainError(t("audio.earshot_channels"))
        _refuse_at_night()
        # Its files are 24-bit and stop at full scale; de-bleeding can leave a peak above.
        scale = max(1.0, float(np.abs(audio[0]).max(initial=0.0)) / 0.99)
        with tempfile.TemporaryDirectory(prefix="earshot-") as folder:  # mode 0700
            source, target = os.path.join(folder, "in.wav"), os.path.join(folder, "out.wav")
            self._write(source, audio[0] / scale, rate)
            self._run(folder, source, target, self._times(folder))
            restored = self._read(target)
        if restored.shape[1] == audio.shape[1]:  # another length is refused by the slot
            shift = shift_ms(audio[0], restored[0], rate)
            if abs(shift) > MAX_SHIFT_MS:
                raise ChainError(t("audio.plugin_shifted", samples=shift * rate // 1000,
                                   ms=shift, name=NAME))
        return np.repeat(restored * scale, audio.shape[0], axis=0).astype(audio.dtype)

    def close(self) -> None:
        """Nothing is kept running between tracks."""

    @staticmethod
    def _write(path: str, mono: np.ndarray, rate: int) -> None:
        from pedalboard.io import AudioFile

        with AudioFile(path, "w", rate, 1, bit_depth=32) as out:
            out.write(np.ascontiguousarray(mono[None, :], dtype=np.float32))

    @staticmethod
    def _read(path: str) -> np.ndarray:
        from pedalboard.io import AudioFile

        with AudioFile(path) as handle:
            return handle.read(handle.frames)

    def _times(self, folder: str) -> list[str]:
        """The owner's turns for Earshot, which then restores only them and turns the rest
        down as far as the background went. No turns at all are not passed on: the grid
        more often missed a voice than there was none."""
        if not self.turns or not self.takes_turns:
            return []
        path = os.path.join(folder, "speech.json")
        with open(path, "w", encoding="utf-8") as out:
            json.dump({"speech": self.turns}, out)
        return ["--speech", path]

    def _run(self, folder: str, source: str, target: str, times: list[str]) -> None:
        command = ["/bin/sh", "-c", _TETHER, "earshot", self.path, "restore", source,
                   "--out", target, "--engine", "route", "--progress", *times]
        over, night = threading.Event(), threading.Event()
        why = ""
        with open(os.path.join(folder, "errors.txt"), "w+", encoding="utf-8") as errors:
            child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=errors, text=True, encoding="utf-8",
                                     errors="replace", start_new_session=True)

            def watch() -> None:
                while not over.wait(WATCH_S):
                    if paused():
                        night.set()
                        child.terminate()
                        return

            watcher = threading.Thread(target=watch, daemon=True)
            watcher.start()
            try:
                for line in child.stdout:
                    why = self._heard(line) or why
                code = child.wait()
            finally:
                over.set()
                self._end(child)
                watcher.join()
            errors.seek(0)
            last = [line.strip() for line in errors if line.strip()][-1:]
        if night.is_set():
            raise ChainError(t("audio.earshot_stopped"))
        if code or not os.path.exists(target):
            raise ChainError(t("audio.earshot_failed",
                               error=why or "".join(last) or f"exit code {code}"))

    def _heard(self, line: str) -> str:
        """One line of its output: progress to the host, a failure's reason back."""
        progress = re.match(r"PROGRESS (\d+)\b", line)
        if progress and self.progress is not None:
            self.progress(min(100, int(progress[1])) / 100)
        if not line.startswith("@@earshot "):
            return ""
        try:
            said = json.loads(line.removeprefix("@@earshot "))
        except ValueError:
            return ""
        if said.get("event") == "restored":
            log.debug(f"earshot: {said.get('model') or 'no model'} ({said.get('reason', '')})")
        return str(said.get("error") or "")

    @staticmethod
    def _end(child: subprocess.Popen) -> None:
        if child.poll() is None:
            child.terminate()
        for pipe in (child.stdin, child.stdout):
            pipe.close()
        try:
            child.wait(STOP_S)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()
