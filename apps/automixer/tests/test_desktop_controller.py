"""The desktop stages references until Start; folder jobs record only success."""
from automixer import desktop_controller


class Queue:
    def __init__(self, **kwargs):
        self.event = kwargs['on_event']
        self.added = []
    def add(self, source, **kwargs):
        self.added.append((source, kwargs))
    def close(self):
        pass
    def cancel(self):
        pass


def test_files_are_staged_without_copying_or_starting(tmp_path):
    source = tmp_path / 'one.wav'
    source.write_bytes(b'audio')
    c = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue)
    c.add_paths([source, source])
    assert c.queue.added == []
    assert c.files == [source]
    c.start()
    assert c.queue.added == [(source, {'target_lufs': -16})]
    assert source.read_bytes() == b'audio'


def test_folder_success_persists_and_failure_does_not(tmp_path):
    folder = tmp_path / 'watch'
    folder.mkdir()
    source = folder / 'one.wav'
    source.write_bytes(b'audio')
    events = []
    c = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue, on_event=events.append)
    c.add_paths([folder])
    assert c.folder == folder
    c.start(mode="folder")
    c.scan(now=0)
    c.scan(now=2)
    assert c.queue.added == [(source, {'target_lufs': -16})]
    c.queue.event({'source': str(source), 'state': 'done', 'target': str(folder / 'one-mixed.wav')})
    c.close()
    fresh = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue)
    fresh.add_paths([folder])
    fresh.start(mode="folder")
    fresh.scan(now=4)
    fresh.scan(now=6)
    assert fresh.queue.added == []


def test_commands_have_one_registry_for_menus_and_shortcuts():
    commands = desktop_controller.COMMANDS
    ids = [c.id for c in commands]
    assert len(ids) == len(set(ids))
    assert {'add', 'folder', 'start', 'cancel', 'reveal', 'changes', 'quit'} <= set(ids)
    assert all(c.title_en and c.title_fi and c.menu for c in commands)


def test_symlink_and_explicit_files_mode_do_not_start_folder(tmp_path):
    source = tmp_path / 'one.wav'
    source.touch()
    link = tmp_path / 'link.wav'
    link.symlink_to(source)
    c = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue)
    c.add_paths([link])
    assert c.files == []
    c.add_paths([tmp_path])
    c.start(mode='files')
    assert not c.watching


def test_progress_is_clamped_and_only_chain_stage_lines_count():
    from automixer.desktop_controller import progress_percent
    assert progress_percent('  cleanup (10%)') == 10
    assert progress_percent('  lag (100%)') == 95
    assert progress_percent('  bad (999%)') is None
    assert progress_percent('Measured -16 LUFS') is None


def test_start_retries_failure_and_cancel_but_never_repeats_success(tmp_path):
    sources = [tmp_path / f'{name}.wav' for name in ('failed', 'cancelled', 'done')]
    for source in sources:
        source.touch()
    c = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue)
    c.add_paths(sources)
    c.start()
    for source, state in zip(sources, ('failed', 'cancelled', 'done')):
        c.queue.event({'source': str(source), 'state': state, 'target': str(source.with_suffix('.out.wav'))})
    c.start()
    assert [item[0] for item in c.queue.added] == sources + sources[:2]
    c.start()
    assert len(c.queue.added) == 5


def test_native_command_uses_button_identifier_before_represented_object():
    class Button:
        def identifier(self):
            return 'start'
        def representedObject(self):
            return None
    class MenuItem:
        def representedObject(self):
            return 'folder'
    assert desktop_controller.command_id(Button()) == 'start'
    assert desktop_controller.command_id(MenuItem()) == 'folder'


def test_media_tools_setting_validates_both_binaries_before_saving(tmp_path):
    import pytest

    from automixer.file_jobs import MissingTools
    tools = tmp_path / 'tools'
    tools.mkdir()
    c = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue)
    with pytest.raises(MissingTools):
        c.set_media_tools(tools)
    for name in ('ffmpeg', 'ffprobe'):
        tool = tools / name
        tool.write_text('#!/bin/sh\n')
        tool.chmod(0o755)
    c.set_media_tools(tools)
    fresh = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue)
    assert fresh.queue.media_tools_dir == tools


def test_retry_source_rearms_failed_folder_fingerprint(tmp_path):
    source = tmp_path / 'one.wav'
    source.touch()
    c = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue)
    c.add_paths([tmp_path])
    c.start(mode='folder')
    c.scan(now=0)
    c.scan(now=2)
    c.queue.event({'source': str(source), 'state': 'failed'})
    c.retry_source(source)
    c.scan(now=4)
    assert [p for p, _ in c.queue.added] == [source, source]


def test_changing_watched_folder_requires_explicit_new_start(tmp_path):
    old, new = tmp_path / 'old', tmp_path / 'new'
    old.mkdir()
    new.mkdir()
    source = new / 'one.wav'
    source.touch()
    c = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue)
    c.add_paths([old])
    c.start(mode='folder')
    c.add_paths([new])
    assert not c.watching
    c.scan(now=0)
    c.scan(now=2)
    assert c.queue.added == []
    c.start(mode='folder')
    c.scan(now=3)
    c.scan(now=5)
    assert [p for p, _ in c.queue.added] == [source]


def failing_controller(tmp_path):
    source = tmp_path / 'one.wav'
    source.touch()
    c = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue)
    c.add_paths([source])
    c.start()
    return c, source


def test_failure_log_keeps_progress_lines_and_the_error(tmp_path):
    c, source = failing_controller(tmp_path)
    ev = c.queue.event
    ev({'source': str(source), 'state': 'running', 'target': 'x'})
    ev({'source': str(source), 'state': 'progress', 'line': '  cleanup (10%)'})
    ev({'source': str(source), 'state': 'failed', 'error': 'Processing failed (exit 1)'})
    assert c.last_failure == str(source)
    text = c.log_text()
    assert text.splitlines() == ['  cleanup (10%)', 'Failed: Processing failed (exit 1)']
    report = c.failure_report('1.2')
    assert report.startswith('Automixer 1.2\nFile: ' + str(source))
    assert 'Error: Processing failed (exit 1)' in report
    assert report.endswith(text)


def test_new_attempt_clears_the_old_log_and_failure(tmp_path):
    c, source = failing_controller(tmp_path)
    ev = c.queue.event
    ev({'source': str(source), 'state': 'progress', 'line': 'old'})
    ev({'source': str(source), 'state': 'failed', 'error': 'boom'})
    ev({'source': str(source), 'state': 'running'})
    assert c.last_failure is None
    assert c.log_text(str(source)) == ''
    assert c.failure_report() == ''


def test_log_is_capped(tmp_path):
    c, source = failing_controller(tmp_path)
    for i in range(desktop_controller.LOG_LIMIT + 50):
        c.queue.event({'source': str(source), 'state': 'progress', 'line': str(i)})
    lines = c.log_text(str(source)).splitlines()
    assert len(lines) == desktop_controller.LOG_LIMIT
    assert lines[-1] == str(desktop_controller.LOG_LIMIT + 49)


def test_retry_resubmits_only_the_failed_file(tmp_path):
    c, source = failing_controller(tmp_path)
    assert c.retry_failed() is None
    c.queue.event({'source': str(source), 'state': 'failed', 'error': 'boom'})
    assert c.retry_failed() == 'files'
    assert [p for p, _ in c.queue.added] == [source, source]
    assert c.last_failure is None
    assert c.retry_failed() is None


def test_retry_in_folder_mode_rearms_and_asks_for_a_rescan(tmp_path):
    source = tmp_path / 'one.wav'
    source.touch()
    c = desktop_controller.Controller(tmp_path / 'state', queue_factory=Queue)
    c.add_paths([tmp_path])
    c.start(mode='folder')
    c.scan(now=0)
    c.scan(now=2)
    c.queue.event({'source': str(source), 'state': 'failed', 'error': 'boom'})
    assert c.retry_failed() == 'folder'
    c.scan(now=4)
    assert [p for p, _ in c.queue.added] == [source, source]


def test_log_commands_are_in_the_shared_registry():
    ids = {c.id: c for c in desktop_controller.COMMANDS}
    assert {'retry', 'log', 'copylog', 'quit'} <= set(ids)
    keys = [(c.key) for c in desktop_controller.COMMANDS if c.key]
    assert len(keys) == len(set(keys))
    assert ids['quit'].key == 'q'


def test_termination_replies_once_after_close():
    import threading
    order = []
    done_evt = threading.Event()
    def close():
        order.append('close')
    def done():
        order.append('done')
        done_evt.set()
    desktop_controller.begin_termination(close, done, grace=5)
    assert done_evt.wait(2)
    import time
    time.sleep(.1)
    assert order == ['close', 'done']


def test_termination_replies_even_if_close_raises():
    import threading
    done_evt = threading.Event()
    def close():
        raise RuntimeError('boom')
    desktop_controller.begin_termination(close, done_evt.set, grace=5)
    assert done_evt.wait(2)


def test_termination_replies_after_grace_when_close_hangs():
    import threading
    release = threading.Event()
    calls = []
    done_evt = threading.Event()
    def done():
        calls.append(1)
        done_evt.set()
    desktop_controller.begin_termination(lambda: release.wait(10), done, grace=.2)
    assert done_evt.wait(2)
    release.set()
    import time
    time.sleep(.2)
    assert calls == [1]
