"""UI-independent command registry and desktop job coordination."""
from __future__ import annotations

import re
import threading
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from automixer.file_jobs import FileQueue, JobError, media_environment
from automixer.folder_watch import MEDIA_SUFFIXES, FolderState, WatchError


@dataclass(frozen=True)
class Command:
    id: str
    menu: str
    title_en: str
    title_fi: str
    key: str = ''


COMMANDS = (
    Command('add', 'File', 'Add Files...', 'Lisää tiedostoja...', 'o'),
    Command('folder', 'File', 'Watch Folder...', 'Seuraa kansiota...', 'O'),
    Command('tools', 'File', 'Choose Media Tools...', 'Valitse mediatyökalut...'),
    Command('start', 'Process', 'Start', 'Aloita', '\r'),
    Command('cancel', 'Process', 'Cancel', 'Peru', '.'),
    Command('reveal', 'File', 'Reveal Output', 'Näytä tulos Finderissa', 'r'),
    Command('retry', 'Process', 'Retry', 'Yritä uudelleen', 'R'),
    Command('log', 'Process', 'Show Log', 'Näytä loki', 'l'),
    Command('copylog', 'Process', 'Copy Log', 'Kopioi loki', 'C'),
    Command('changes', 'Help', "What's New", 'Uutta tässä versiossa'),
    Command('shortcuts', 'Help', 'Keyboard Shortcuts', 'Pikanäppäimet'),
    Command('quit', 'Automixer', 'Quit Automixer', 'Lopeta Automixer', 'q'),
)


def command_id(sender):
    ident = sender.identifier() if hasattr(sender, 'identifier') else None
    if not ident and hasattr(sender, 'representedObject'):
        ident = sender.representedObject()
    return str(ident) if ident else None


def shortcut_text(language='en'):
    return '\n'.join(
        f'{c.title_fi if language == "fi" else c.title_en}: ⌘{c.key.upper()}'
        for c in COMMANDS if c.key
    )


def progress_percent(line):
    match = re.fullmatch(r'\s+[A-Za-z_ -]+ \((\d{1,3})%\)', line)
    if match and 0 <= int(match[1]) <= 100:
        # Chain completion is not publication; reserve the last 5% for encoding.
        return min(95, int(match[1]))
    return None


LOG_LIMIT = 2000
TERMINATE_GRACE = 8.0


def begin_termination(close, done, *, grace=TERMINATE_GRACE, spawn=threading.Thread):
    """Run ``close`` off the UI thread, then call ``done`` exactly once.

    AppKit is waiting for ``done`` (terminate-later). If ``close`` raises or
    hangs past ``grace`` seconds, ``done`` still runs so Cmd-Q never sticks.
    """
    finished = threading.Event()
    gate = threading.Lock()
    state = {'called': False}

    def once():
        with gate:
            if state['called']:
                return
            state['called'] = True
        done()

    def work():
        try:
            close()
        except Exception:
            import logging
            logging.getLogger(__name__).exception('Shutdown cleanup failed')
        finally:
            finished.set()
            once()

    def watchdog():
        if not finished.wait(grace):
            once()

    worker = spawn(target=work, daemon=True)
    guard = spawn(target=watchdog, daemon=True)
    worker.start()
    guard.start()
    return worker, guard


class Controller:
    """Owns referenced paths; native shell dispatches callbacks to the main thread.

    Folder scans and worker completion events share a lock. No disk or UI
    polling is started here; a platform filesystem adapter supplies changes.
    """

    def __init__(self, state_dir, *, queue_factory=FileQueue, on_event=lambda _e: None):
        self.files = []
        self.folder = None
        self.target_lufs = -16
        self.watching = False
        self.outputs = {}
        self._notify = on_event
        self._lock = threading.RLock()
        self._watch = FolderState(Path(state_dir) / 'folder-history.json')
        self._watched_pending = set()
        self._submitted = set()
        self.logs = {}
        self.last_failure = None
        self.last_error = ''
        self.queue = queue_factory(on_event=self._event)
        self._tools_path = Path(state_dir) / 'media-tools-dir'
        try:
            self.queue.media_tools_dir = Path(self._tools_path.read_text(encoding='utf-8').strip())
        except FileNotFoundError:
            self.queue.media_tools_dir = None

    def set_media_tools(self, folder):
        folder = Path(folder).resolve()
        # Validate this directory, not a coincidental ffmpeg on the inherited PATH.
        media_environment(path='', search_dirs=[folder])
        self._tools_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._tools_path.with_suffix('.partial')
        temporary.write_text(str(folder), encoding='utf-8')
        temporary.replace(self._tools_path)
        self.queue.media_tools_dir = folder

    def retry_source(self, source):
        with self._lock:
            self._watch.retry(source)
            self._submitted.discard(Path(source))

    def add_paths(self, paths):
        with self._lock:
            for raw in paths:
                path = Path(raw)
                if path.is_symlink():
                    continue
                path = path.resolve()
                if path.is_dir():
                    if self.folder != path:
                        self.watching = False
                    self.folder = path
                elif path.is_file() and path.suffix.lower() in MEDIA_SUFFIXES and path not in self.files:
                    self.files.append(path)

    def start(self, mode='files'):
        with self._lock:
            if mode == 'folder':
                if self.folder is None:
                    raise JobError('Choose a folder first')
                self.watching = True
                return
            for source in self.files:
                if source not in self._submitted:
                    self.queue.add(source, target_lufs=self.target_lufs)
                    self._submitted.add(source)

    def scan(self, *, now):
        with self._lock:
            if not self.watching or self.folder is None:
                return []
            ready = self._watch.scan(self.folder, now=now)
            for source in ready:
                self._watched_pending.add(str(source))
                try:
                    self.queue.add(source, target_lufs=self.target_lufs)
                except Exception:
                    self._watch.fail(source)
                    self._watched_pending.discard(str(source))
                    raise
            return self._watch.unsettled()

    def _record(self, source, state, event):
        lines = self.logs.setdefault(source, deque(maxlen=LOG_LIMIT))
        if state == 'running':
            lines.clear()
            if self.last_failure == source:
                self.last_failure = None
        elif state == 'progress':
            lines.append(str(event.get('line', '')))
        elif state == 'failed':
            error = str(event.get('error', '')) or 'Processing failed'
            lines.append('Failed: ' + error)
            self.last_failure = source
            self.last_error = error
        elif state == 'cancelled':
            lines.append('Cancelled')

    def log_text(self, source=None):
        with self._lock:
            source = source or self.last_failure
            return '\n'.join(self.logs.get(source, ()))

    def failure_report(self, version='unknown'):
        """Text for the Copy button: enough to file a bug without a screenshot."""
        with self._lock:
            if self.last_failure is None:
                return ''
            head = [f'Automixer {version}', f'File: {self.last_failure}']
            if self.last_error:
                head.append(f'Error: {self.last_error}')
            return '\n'.join(head) + '\n\n' + self.log_text(self.last_failure)

    def retry_failed(self):
        """Re-arm the last failed file. Returns 'files', 'folder' or None."""
        with self._lock:
            source = self.last_failure
            if source is None:
                return None
            self.last_failure = None
            self.retry_source(source)
            if self.watching:
                return 'folder'
            self.start(mode='files')
            return 'files'

    def _event(self, event):
        with self._lock:
            source, state = event['source'], event['state']
            self._record(source, state, event)
            if state == 'done':
                self.outputs[source] = event['target']
            elif state in {'failed', 'cancelled'}:
                # Start retries unfinished files, never a successfully published one.
                self._submitted.discard(Path(source))
            if source in self._watched_pending and state in {'done', 'failed', 'cancelled'}:
                if state == 'done':
                    try:
                        self._watch.complete(source)
                    except WatchError as exc:
                        self._notify({'source': source, 'state': 'failed', 'error': str(exc)})
                        return
                else:
                    self._watch.fail(source)
                self._watched_pending.discard(source)
        self._notify(event)

    def cancel(self):
        with self._lock:
            self.watching = False
        self.queue.cancel()

    def close(self):
        self.watching = False
        self.queue.close()
