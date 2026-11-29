"""Launch the real AppKit window on the existing Mac test job."""
import os
import subprocess
import sys
from pathlib import Path

import pytest


def screenshot_path(folder_mode, variant=''):
    base = Path(os.environ.get('AUTOMIXER_SMOKE_PNG', '/tmp/automixer-smoke.png'))
    return base.with_name(base.stem + ('-folder' if folder_mode else '-files') + variant + base.suffix)


@pytest.mark.parametrize("folder_mode", [False, True])
def test_native_shell_renders_window_on_mac(tmp_path, folder_mode):
    if sys.platform != 'darwin':
        pytest.skip('native AppKit requires macOS')
    screenshot = screenshot_path(folder_mode)
    screenshot.unlink(missing_ok=True)
    env = {**os.environ, 'AUTOMIXER_SMOKE_PNG': str(screenshot), 'HOME': str(tmp_path)}
    result = subprocess.run([sys.executable, '-m', 'automixer.mac_gui', '--smoke',
                             *(['--smoke-folder'] if folder_mode else [])],
                            capture_output=True, text=True, env=env, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert screenshot.read_bytes().startswith(b'\x89PNG')
    assert screenshot.stat().st_size > 5000

    source = tmp_path / 'Library' / 'Application Support' / 'Automixer' / 'native-smoke.wav'
    output = source.with_name('native-smoke-mixed.wav')
    assert output.exists(), result.stdout + result.stderr
    import soundfile as sf
    audio = sf.info(output)
    assert audio.frames == 48000
    assert audio.channels == 1
    assert audio.samplerate == 48000
    assert source.read_bytes() != output.read_bytes()


def run_smoke(tmp_path, extra, variant, folder_mode=False):
    screenshot = screenshot_path(folder_mode, variant)
    screenshot.unlink(missing_ok=True)
    env = {**os.environ, 'AUTOMIXER_SMOKE_PNG': str(screenshot), 'HOME': str(tmp_path)}
    result = subprocess.run([sys.executable, '-m', 'automixer.mac_gui', '--smoke', *extra],
                            capture_output=True, text=True, env=env, timeout=60)
    return result, screenshot


def test_native_failure_opens_log_with_copy(tmp_path):
    if sys.platform != 'darwin':
        pytest.skip('native AppKit requires macOS')
    result, screenshot = run_smoke(tmp_path, ['--smoke-fail'], '-failed')
    out = result.stdout + result.stderr
    assert result.returncode == 0, out
    assert 'Failure log shown' in out, out
    assert 'Log copied:' in out, out
    assert screenshot.read_bytes().startswith(b'\x89PNG')


def test_native_window_renders_in_system_dark_mode(tmp_path):
    if sys.platform != 'darwin':
        pytest.skip('native AppKit requires macOS')
    result, screenshot = run_smoke(tmp_path, ['-AppleInterfaceStyle', 'Dark'], '-dark')
    assert result.returncode == 0, result.stdout + result.stderr
    assert screenshot.read_bytes().startswith(b'\x89PNG')


def test_native_cases_keep_distinct_screenshots(monkeypatch):
    monkeypatch.setenv('AUTOMIXER_SMOKE_PNG', '/tmp/automixer-smoke.png')
    assert screenshot_path(False) == Path('/tmp/automixer-smoke-files.png')
    assert screenshot_path(True) == Path('/tmp/automixer-smoke-folder.png')
    assert screenshot_path(False, '-dark') == Path('/tmp/automixer-smoke-files-dark.png')
