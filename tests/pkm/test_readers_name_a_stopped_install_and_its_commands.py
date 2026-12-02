"""Read a real stopped install through info, verify and list."""
import importlib.util
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location(
    'recovery_harness', Path(__file__).with_name(
        'test_the_printed_recovery_commands_finish_the_stop.py'))
recovery_harness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery_harness)


@pytest.mark.parametrize('command', [['info', 'app'], ['verify', '--all'], ['list']])
def test_a_reader_names_the_stopped_install_without_reinstall_advice(tmp_path, command):
    recovery = recovery_harness.Recovery(tmp_path)
    recovery.stop(['install', '--yes', 'app'], 'app', 'install')
    record = tmp_path / recovery_harness.RECORD
    before = record.read_bytes()
    done = recovery.run(['--root', '/work/root', *command])
    assert done.returncode == (1 if command[0] == 'verify' else 0)
    assert 'reinstall app' not in done.stdout + done.stderr
    assert 'stopped install' in done.stdout.lower()
    assert 'not installed' in done.stdout.lower()
    if command[0] == 'list':
        assert 'Installed packages (1)' not in done.stdout
        assert 'No packages installed' in done.stdout
    else:
        finish = recovery.printed(done.stderr, 'Finish the install with:')
        take_out = recovery.printed(done.stderr, 'Or take it back out with:')
        assert finish in done.stdout
        assert take_out in done.stdout
    assert record.read_bytes() == before


def test_the_same_readers_still_describe_a_completed_install(tmp_path):
    recovery = recovery_harness.Recovery(tmp_path)
    done = recovery.run(['--root', '/work/root', 'install', '--yes', 'app'])
    assert done.returncode == 0
    for command in [['info', 'app'], ['verify', '--all'], ['list']]:
        done = recovery.run(['--root', '/work/root', *command])
        assert done.returncode == 0
        assert 'stopped install' not in done.stdout.lower()
        if command[0] == 'list':
            assert 'Installed packages (1)' in done.stdout
