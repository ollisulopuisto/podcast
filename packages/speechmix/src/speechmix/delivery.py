"""The finished file for the listener: encode, add chapters, reopen, check.

The mix is a WAV. What gets published is an MP3, M4A or FLAC made from it, and
the ways that goes wrong are silent: a file that stops half way, one without
its chapters, one that holds silence. So the file is written under a partial
name, decoded to its end and compared with the WAV, and only a file that
passed every check gets the final name. The WAV is only ever read, and an
earlier file with the same name stays until a better one is ready.

A failed delivery is an answer (``Delivery.ok``), not an exception: the mix it
was made from took minutes and is still good. A caller's own mistake (unknown
format, target equal to the source) is a ``ValueError``.

Chapters are written the way each format's players read them, all through
ffmpeg: ID3v2 CHAP and CTOC frames in MP3, chapter atoms in M4A, and
``CHAPTER000`` comments in FLAC, where ffmpeg drops ordinary chapters without
a word (checked with ffmpeg on 2026-12-24).

Prior art: writing chapters and checking the finished export are both things
Altered Audio Editor does (https://github.com/geekcastradio/altered-audio-editor,
GPL-3.0). The idea is from there; no code is.
"""

from __future__ import annotations

import itertools
import json
import math
import os
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .binaries import get_binary_path
from .errors import SpeechmixError

FORMATS = ("mp3", "m4a", "flac")

#: The rate the repo's other exports already use (automixer's file jobs,
#: autoraffkat's video). Not measured here.
DEFAULT_KBPS = 256
KBPS_RANGE = (32, 320)

#: MP3 has no sample rate above this.
MP3_MAX_RATE = 48000

#: How far the length may be off. A lossy encoder pads to whole frames (24 ms
#: at 48 kHz for MP3, 21 ms for AAC) and players trim the padding from a tag
#: that not every decoder reads. Lossless has no reason to differ at all.
LOSSY_LENGTH_S = 0.1

#: Level of the whole file against the WAV. Encoders cut the highest treble:
#: white noise, the worst case, lost 0.8 dB in a 256 kbit/s MP3 (measured).
#: One of two equal channels gone is 3.0 dB, so the limit sits below that.
LEVEL_DB = 2.5
SILENCE_DBFS = -60.0

#: Chapter times are stored in milliseconds by all three formats.
CHAPTER_S = 0.002

#: M4A chapters are a track of their own that starts at zero, so a first
#: chapter at 3 s reads back as 0 s. This entry fills the time before it.
LEAD_IN = "–"


@dataclass(frozen=True)
class Chapter:
    start: float  # seconds from the first sample of the mix
    title: str


@dataclass(frozen=True)
class Check:
    name: str  # decodes, length, rate, channels, audible, chapters
    ok: bool
    detail: str


@dataclass(frozen=True)
class Delivery:
    path: str | None  # None when nothing was delivered
    format: str
    ok: bool
    checks: tuple[Check, ...] = ()
    error: str | None = None  # set when there was no file to check


class _Failed(SpeechmixError):
    """ffmpeg or ffprobe did not do what was asked; the message is its own."""


@dataclass(frozen=True)
class _Sound:
    rate: int
    channels: int
    frames: int
    dbfs: float  # mean level of the whole file
    problem: str  # what the decoder complained about, or ""

    @property
    def seconds(self) -> float:
        return self.frames / self.rate


def read_chapters(path: str | os.PathLike) -> tuple[Chapter, ...]:
    """Podcasting 2.0 JSON chapters, in time order. ``ValueError`` if malformed.

    A chapter with ``"toc": false`` is one the author does not want listed, so
    it is left out.
    """
    name = os.path.basename(path)

    def bad(why: str) -> ValueError:
        return ValueError(f"{name}: {why}")

    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise bad(exc.strerror or str(exc)) from exc
    except ValueError as exc:  # not UTF-8, or not JSON
        raise bad(f"not a JSON file ({exc})") from exc
    rows = data.get("chapters") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise bad('no "chapters" list')
    found = []
    for number, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise bad(f"chapter {number} is not an object")
        if row.get("toc") is False:
            continue
        start, title = row.get("startTime"), row.get("title")
        if (isinstance(start, bool) or not isinstance(start, (int, float))
                or not math.isfinite(start) or start < 0):
            raise bad(f"chapter {number} has no usable startTime: {start!r}")
        if not isinstance(title, str) or not title.strip():
            raise bad(f"chapter {number} has no title")
        found.append(Chapter(float(start), " ".join(title.split())))
    if not found:
        raise bad("no chapters in it")
    found.sort(key=lambda c: c.start)
    for one, two in itertools.pairwise(found):
        if one.start == two.start:
            raise bad(f"two chapters start at {one.start:g} s: {one.title}, {two.title}")
    return tuple(found)


def check_format(target: str | os.PathLike) -> str:
    """The format a file name asks for, or ``ValueError``."""
    kind = Path(target).suffix.lower().lstrip(".")
    if kind not in FORMATS:
        raise ValueError(f"{os.path.basename(target)}: a finished file is one of "
                         f"{', '.join(FORMATS)}")
    return kind


def check_kbps(value: float) -> int:
    low, high = KBPS_RANGE
    if not low <= float(value) <= high:
        raise ValueError(f"the bit rate must be {low}-{high} kbit/s, not {value}")
    return int(value)


def check_target(wav: str | os.PathLike, target: str | os.PathLike) -> str:
    """The format of ``target``; ``ValueError`` if it is the WAV itself."""
    kind = check_format(target)
    if os.path.realpath(wav) == os.path.realpath(target):
        raise ValueError(f"{os.path.basename(target)} would be written over itself")
    return kind


def deliver(
    wav: str | os.PathLike,
    target: str | os.PathLike,
    chapters: Sequence[Chapter] = (),
    kbps: int | None = None,
) -> Delivery:
    """Encode ``wav`` to ``target`` (its suffix is the format) and check it."""
    wav, target = Path(wav), Path(target)
    kind = check_target(wav, target)
    kbps = check_kbps(DEFAULT_KBPS if kbps is None else kbps)
    chapters = tuple(sorted(chapters, key=lambda c: c.start))
    try:
        source = _listen(wav)
        if source.problem or not source.frames:
            raise _Failed(f"{wav.name} cannot be read: {source.problem or 'no audio in it'}")
        late = [c.title for c in chapters if c.start >= source.seconds]
        if late:
            raise _Failed("chapters start after the end of the audio: " + ", ".join(late))
        # A folder of its own beside the target: the same disk, so the rename
        # is atomic, and ffmpeg creates the file with the usual permissions
        # (mkstemp would make it readable by the owner only).
        with tempfile.TemporaryDirectory(
            prefix=f".{target.stem}.partial-", dir=target.parent
        ) as work:
            partial = Path(work) / f"partial.{kind}"
            if kind == "m4a" and chapters and chapters[0].start > 0:
                chapters = (Chapter(0.0, LEAD_IN), *chapters)
            _encode(wav, partial, kind, chapters, kbps, source)
            checks = _check(partial, kind, source, chapters)
            if not all(c.ok for c in checks):
                return Delivery(None, kind, False, checks)
            os.replace(partial, target)
    except (SpeechmixError, OSError) as exc:
        return Delivery(None, kind, False, (), str(exc))
    return Delivery(str(target), kind, True, checks)


def _encode(
    wav: Path, partial: Path, kind: str, chapters: tuple[Chapter, ...], kbps: int, source: _Sound
) -> None:
    command = ["-i", str(wav)]
    if chapters:
        notes = partial.with_name("chapters.txt")
        notes.write_text(_metadata(chapters, kind, source.seconds), encoding="utf-8")
        command += ["-f", "ffmetadata", "-i", str(notes),
                    "-map_metadata", "1", "-map_chapters", "1"]
    command += ["-map", "0:a:0"]
    if kind == "mp3":
        command += ["-c:a", "libmp3lame", "-b:a", f"{kbps}k", "-id3v2_version", "3",
                    "-ar", str(_target_rate(kind, source.rate))]
    elif kind == "m4a":
        command += ["-c:a", "aac", "-b:a", f"{kbps}k", "-movflags", "+faststart"]
    else:
        command += ["-c:a", "flac"]
    _run("ffmpeg", "-nostdin", "-v", "error", "-y", *command, str(partial))


def _target_rate(kind: str, rate: int) -> int:
    return min(rate, MP3_MAX_RATE) if kind == "mp3" else rate


def _metadata(chapters: tuple[Chapter, ...], kind: str, seconds: float) -> str:
    """The chapters in ffmpeg's metadata format."""

    def escaped(text: str) -> str:
        return "".join("\\" + ch if ch in "=;#\\\n" else ch for ch in text)

    lines = [";FFMETADATA1"]
    if kind == "flac":
        for number, chapter in enumerate(chapters):
            ms = round(chapter.start * 1000)
            clock = f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}"
            lines += [f"CHAPTER{number:03d}={clock}.{ms % 1000:03d}",
                      f"CHAPTER{number:03d}NAME={escaped(chapter.title)}"]
        return "\n".join(lines) + "\n"
    ends = [c.start for c in chapters[1:]] + [seconds]
    for chapter, end in zip(chapters, ends, strict=True):
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={round(chapter.start * 1000)}",
                  f"END={round(end * 1000)}", f"title={escaped(chapter.title)}"]
    return "\n".join(lines) + "\n"


def _check(
    path: Path, kind: str, source: _Sound, chapters: tuple[Chapter, ...]
) -> tuple[Check, ...]:
    got = _listen(path)
    off = got.seconds - source.seconds
    allowed = 0.0 if kind == "flac" else LOSSY_LENGTH_S
    rate = _target_rate(kind, source.rate)
    level = got.dbfs - source.dbfs
    checks = [
        Check("decodes", not got.problem, got.problem or "read to the end"),
        Check("length", abs(off) <= allowed,
              f"{got.seconds:.3f} s, the mix is {source.seconds:.3f} s"),
        Check("rate", got.rate == rate, f"{got.rate} Hz, expected {rate} Hz"),
        Check("channels", got.channels == source.channels,
              f"{got.channels}, the mix has {source.channels}"),
        Check("audible", got.dbfs > SILENCE_DBFS and abs(level) <= LEVEL_DB,
              f"{got.dbfs:.1f} dBFS, the mix is {source.dbfs:.1f} dBFS"),
    ]
    if chapters:
        checks.append(_check_chapters(path, chapters))
    return tuple(checks)


def _check_chapters(path: Path, chapters: tuple[Chapter, ...]) -> Check:
    found = json.loads(_run("ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(path)))
    got = [Chapter(float(c["start_time"]), c.get("tags", {}).get("title", ""))
           for c in found.get("chapters", [])]
    if len(got) != len(chapters):
        return Check("chapters", False, f"{len(got)} read back, {len(chapters)} written")
    for number, (one, two) in enumerate(zip(chapters, got, strict=True), start=1):
        if one.title != two.title or abs(one.start - two.start) > CHAPTER_S:
            return Check("chapters", False, f"chapter {number} reads back as "
                         f"{two.start:.3f} s {two.title!r}, not {one.start:.3f} s {one.title!r}")
    return Check("chapters", True, f"{len(got)} read back")


def _listen(path: Path) -> _Sound:
    """Decode the whole file, keeping only sums: an episode is hours long."""
    streams = json.loads(_run(
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=sample_rate,channels", "-of", "json", str(path),
    )).get("streams")
    if not streams:
        raise _Failed(f"{path.name}: no audio in it")
    rate, channels = int(streams[0]["sample_rate"]), int(streams[0]["channels"])
    count, energy = 0, 0.0
    # The complaints go to a file: a pipe nobody reads fills up and stops ffmpeg.
    with tempfile.TemporaryFile() as said:
        with subprocess.Popen(
            [get_binary_path("ffmpeg"), "-nostdin", "-v", "error", "-i", str(path),
             "-map", "0:a:0", "-f", "f32le", "-c:a", "pcm_f32le", "-"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=said,
        ) as process:
            try:
                while block := process.stdout.read(1 << 20):
                    samples = np.frombuffer(block[: len(block) // 4 * 4], dtype="<f4")
                    count += samples.size
                    energy += float(np.square(samples, dtype=np.float64).sum())
            except BaseException:
                process.kill()
                raise
        said.seek(0)
        problem = _last_line(said.read())
    if process.returncode and not problem:
        problem = f"the decoder stopped with code {process.returncode}"
    mean = energy / count if count else 0.0
    return _Sound(rate, channels, count // channels, 10 * math.log10(max(mean, 1e-20)), problem)


def _last_line(raw: bytes) -> str:
    lines = raw.decode("utf-8", "replace").strip().splitlines()
    return lines[-1].strip() if lines else ""


def _run(tool: str, *args: str) -> bytes:
    done = subprocess.run(
        [get_binary_path(tool), *args], stdin=subprocess.DEVNULL, capture_output=True, check=False,
    )
    if done.returncode:
        raise _Failed(_last_line(done.stderr) or f"{tool} stopped with code {done.returncode}")
    return done.stdout
