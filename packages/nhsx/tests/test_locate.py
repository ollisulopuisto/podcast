"""Where ``locate`` searches: the session file must not choose the whole disk."""

from __future__ import annotations

from pathlib import Path

import pytest

from nhsx.read import locate, read


def _session(folder: Path, pool: str):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "s.nhsx"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<Session Name="s"><AudioPool Path="{pool}">'
        '<File Id="1" Name="a.wav" Path="a.wav"/></AudioPool><Tracks/></Session>',
        encoding="utf-8")
    return read(path)


@pytest.fixture
def searched(monkeypatch):
    """The folders searched through, without searching them."""
    roots = []
    monkeypatch.setattr(Path, "rglob", lambda self, _pattern: roots.append(self.resolve()) or [])
    return roots


@pytest.mark.parametrize("pool", ["/", "../.."])
def test_a_session_cannot_have_the_whole_disk_searched(tmp_path, searched, pool):
    """``Path="/"`` and one missing file took 123 s (kuulas), per missing file."""
    folder = tmp_path / "one" / "two" / "session"
    session = _session(folder, pool)
    assert locate(session, session.files[0]) == ""
    assert set(searched) == {folder.resolve()}


def test_a_link_beside_the_session_does_not_widen_the_search(tmp_path, searched):
    folder, outside = tmp_path / "session", tmp_path / "outside"
    folder.mkdir()
    outside.mkdir()
    (folder / "Files").symlink_to(outside)
    session = _session(folder, "Files")
    assert locate(session, session.files[0]) == ""
    assert outside.resolve() not in searched


def test_an_outside_audio_folder_still_gives_its_own_files(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.wav").write_bytes(b"")
    session = _session(tmp_path / "session", "../outside")
    assert Path(locate(session, session.files[0])).samefile(outside / "a.wav")


def test_the_folder_the_user_chose_is_searched_through(tmp_path):
    chosen = tmp_path / "chosen"
    (chosen / "deep").mkdir(parents=True)
    (chosen / "deep" / "a.wav").write_bytes(b"")
    session = _session(tmp_path / "session", "")
    found = locate(session, session.files[0], str(chosen))
    assert Path(found).samefile(chosen / "deep" / "a.wav")
