"""Run the recovery line after a real stopped install or removal.

Each command runs in a private filesystem and user namespace with no network.
Only the repository and unrelated transaction side effects are stood in. A
signal ends the real installer after two payload files; the next process reads
the resulting record and runs the command that pkm printed. A private terminal
supplies the confirmation answers, without adding options to that command.
"""

import hashlib
import io
import json
import os
from pathlib import Path
import pty
import shlex
import shutil
import signal
import subprocess
import tarfile

import pytest


TREE = Path(__file__).resolve().parents[2]
RECORD = "root/var/lib/igos/pkm.transaction"
FILES = 8

DRIVER = r'''
import json, os, signal, socket, sys
from pathlib import Path
from unittest.mock import patch

assert os.geteuid() == 0
assert Path('/').stat().st_uid == 0
for name in ('HOME', 'XDG_RUNTIME_DIR', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME',
             'XDG_STATE_HOME', 'XDG_CACHE_HOME'):
    assert os.environ[name].startswith('/work/')
outer = os.environ['TEST_OUTER_UID']
endpoints = ['/run/user/' + outer + '/bus',
             '/run/user/' + outer + '/systemd/private',
             '/run/user/' + outer + '/wayland-0',
             '/tmp/.X11-unix/X0', '/run/dbus/system_bus_socket',
             '/work/runtime/no-session-bus', '/work/runtime/no-system-bus',
             '/work/runtime/no-wayland']
for address in endpoints:
    with socket.socket(socket.AF_UNIX) as connection:
        try:
            connection.connect(address)
        except OSError:
            pass
        else:
            raise AssertionError('unexpected reachable endpoint: ' + address)
print('ISOLATION private root, no network; refused endpoints: ' + json.dumps(endpoints), flush=True)
sys.path.insert(0, '/src')
sys.path.insert(1, '/src/igos-build')
from pkm import cli, installer, journal

spec = json.loads(Path('/work/repo.json').read_text())
class Repo:
    def __init__(self, *args, **kwargs):
        pass
    def has_synced_index(self):
        return True
    def get_package(self, name):
        if spec.get('offline'):
            return None
        path, digest, size = spec['archives'][name]
        return dict(name=name, version='1.0', release=1, sha256=digest,
                    size=size, installed_size=size, download_size=size,
                    description='test package', filename=Path(path).name,
                    depends=[n for n in spec['orders'].get(name, [name]) if n != name])
    def resolve_dependencies(self, name, db):
        if spec.get('resolve_with_index'):
            from pkm.repo import RepoManager
            return RepoManager.resolve_dependencies(self, name, db)
        # As pkm/repo.py resolves: the package whose install stopped before
        # its commit is not installed, though its row stands marked unfinished.
        stopped = journal.stopped_install(db, db.root)
        return True, [n for n in spec['orders'].get(name, [name])
                      if not db.get_installed(n) or n == stopped]
    def download_package(self, name, *args, **kwargs):
        print('FETCH ' + name, flush=True)
        if spec.get('unreachable'):
            return False, 'repository unreachable'
        return True, spec['archives'][name][0]

stop_package = os.environ.get('TEST_STOP_PACKAGE')
stop_operation = os.environ.get('TEST_STOP_OPERATION')
seen = 0
def at_file(path):
    global seen
    if stop_package and str(path).startswith('/work/root/usr/share/' + stop_package + '/'):
        seen += 1
        if seen == 3:
            print('STOP SIGKILL before third payload file: ' + str(path), flush=True)
            os.kill(os.getpid(), signal.SIGKILL)
if stop_operation == 'install':
    original = installer._unlink_existing_file_or_link
    def place(path):
        at_file(path)
        return original(path)
    installer._unlink_existing_file_or_link = place
elif stop_operation == 'handoff':
    def stop_before_install(*args, **kwargs):
        print('STOP after removal, before install', flush=True)
        os.kill(os.getpid(), signal.SIGINT)
    installer.PackageInstaller.install = stop_before_install
elif stop_operation == 'remove':
    original = os.remove
    def remove(path, *args, **kwargs):
        at_file(path)
        return original(path, *args, **kwargs)
    os.remove = remove

begin = journal.begin
def observed_begin(root, operation, package, *args, **kwargs):
    print('BEGIN ' + operation + ' ' + package, flush=True)
    return begin(root, operation, package, *args, **kwargs)
journal.begin = observed_begin
sys.argv = ['pkm', *sys.argv[1:]]
with patch.object(cli, 'RepoManager', Repo), \
     patch.object(cli, '_save_rollback_archive', lambda *a, **k: None), \
     patch.object(cli, 'refresh_available_updates_after_transaction', lambda *a, **k: None), \
     patch.object(cli, 'helper_is_present', lambda *a, **k: False), \
     patch.object(cli, 'helper_payload_present', lambda *a, **k: False), \
     patch('pkm.pretxn.run_pre_transaction_hook', lambda *a, **k: None):
    cli.main()
'''


class Recovery:
    def __init__(self, work):
        self.work = work
        self.root = work / 'root'
        for name in ('root', 'home', 'runtime', 'config', 'data', 'state', 'cache'):
            (work / name).mkdir()
        (work / 'driver.py').write_text(DRIVER)
        self.spec = {'archives': {}, 'orders': {}}
        for name in ('app', 'dep', 'a', 'b', 'extra', 'seed'):
            archive = work / (name + '-1.0-1.igos.tar.gz')
            with tarfile.open(archive, 'w:gz') as stream:
                members = {'.PKGINFO': (
                    f'pkgname = {name}\npkgver = 1.0\npkgrel = 1\n'
                    f'pkgdesc = test package\n').encode()}
                members.update({f'usr/share/{name}/f{i}': f'{name} {i}\n'.encode()
                                for i in range(FILES)})
                for path, data in members.items():
                    entry = tarfile.TarInfo(path)
                    entry.mode = 0o644
                    entry.size = len(data)
                    stream.addfile(entry, io.BytesIO(data))
            data = archive.read_bytes()
            self.spec['archives'][name] = [
                '/work/' + archive.name, hashlib.sha256(data).hexdigest(), len(data)]

    def run(self, args, *, stop_package=None, stop_operation=None, program='pkm',
            answers=b'y\n' * 8):
        assert shutil.which('bwrap'), 'these real-stop cases require bwrap'
        (self.work / 'repo.json').write_text(json.dumps(self.spec))
        environment = {
            'PATH': '/usr/bin', 'LANG': 'C.UTF-8', 'HOME': '/work/home',
            'XDG_RUNTIME_DIR': '/work/runtime', 'XDG_CONFIG_HOME': '/work/config',
            'XDG_DATA_HOME': '/work/data', 'XDG_STATE_HOME': '/work/state',
            'XDG_CACHE_HOME': '/work/cache', 'TMPDIR': '/tmp', 'DISPLAY': ':987',
            'WAYLAND_DISPLAY': '/work/runtime/no-wayland',
            'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/work/runtime/no-session-bus',
            'DBUS_SYSTEM_BUS_ADDRESS': 'unix:path=/work/runtime/no-system-bus',
            'TEST_OUTER_UID': str(os.getuid()),
        }
        if stop_package:
            environment.update(TEST_STOP_PACKAGE=stop_package,
                               TEST_STOP_OPERATION=stop_operation)
        command = [shutil.which('bwrap'), '--unshare-all', '--uid', '0', '--gid', '0',
                   '--die-with-parent', '--ro-bind', '/usr', '/usr',
                   '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib', '/lib',
                   '--symlink', 'usr/sbin', '/sbin', '--ro-bind', '/lib64', '/lib64',
                   '--ro-bind', '/etc', '/etc', '--dev', '/dev', '--proc', '/proc',
                   '--dir', '/tmp', '--dir', '/run', '--ro-bind', str(TREE), '/src',
                   '--bind', str(self.work), '/work', '--clearenv']
        for key, value in environment.items():
            command += ['--setenv', key, value]
        command += ['--chdir', '/work']
        if program == 'rm':
            assert args == ['/work/root/var/lib/igos/pkm.transaction']
            command += ['/usr/bin/rm', *args]
        else:
            assert program == 'pkm'
            command += ['/usr/bin/python3', '-I', '-B', '/work/driver.py', *args]
        master, terminal = pty.openpty()
        try:
            if answers is not None:
                os.write(master, answers)
            done = subprocess.run(command, stdin=terminal if answers is not None else subprocess.DEVNULL,
                                  capture_output=True,
                                  text=True, timeout=30)
        finally:
            os.close(terminal)
            os.close(master)
        print(json.dumps({'command': [program, *args], 'stop_package': stop_package,
                          'private_terminal_answers': repr(answers), 'rc': done.returncode,
                          'stdout': done.stdout, 'stderr': done.stderr}), flush=True)
        return done

    def stop(self, args, package, operation):
        done = self.run(['--root', '/work/root', *args],
                        stop_package=package, stop_operation=operation)
        assert done.returncode in (-signal.SIGKILL, 128 + signal.SIGKILL), done.stdout + done.stderr
        assert 'STOP SIGKILL before third payload file:' in done.stdout
        record = json.loads((self.work / RECORD).read_text())
        assert record['package'] == package
        assert record['operation'] == operation
        present = len(list((self.root / 'usr/share' / package).glob('f*')))
        assert present == (2 if operation == 'install' else FILES - 2)
        return record

    def statement(self):
        done = self.run(['--root', '/work/root', 'list'])
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stderr

    def printed(self, statement, prefix):
        matches = [line.split(prefix, 1)[1].strip() for line in statement.splitlines()
                   if line.strip().startswith(prefix)]
        assert len(matches) == 1, statement
        return matches[0]

    def run_printed(self, command):
        for part in command.split(' && '):
            words = shlex.split(part)
            if words[0] == 'sudo':
                words = words[1:]  # Already root in this command's private namespace.
            assert words[0] in ('pkm', 'rm'), command
            done = self.run(words[1:], program=words[0])
            if done.returncode:
                return done
        return done

    def installed(self, names, manual=None):
        from pkm.database import PackageDB

        assert not (self.work / RECORD).exists()
        done = self.run(['--root', '/work/root', 'list'])
        assert done.returncode == 0, done.stdout + done.stderr
        db = PackageDB(self.root / 'var/lib/igos/pkm.db', root=str(self.root), read_only=True)
        try:
            for name in names:
                row = db.get_installed(name)
                assert row is not None
                assert row['install_reason'] == (
                    'manual' if manual is None or name in manual else 'dependency')
                for i in range(FILES):
                    assert (self.root / 'usr/share' / name / f'f{i}').read_text() == f'{name} {i}\n'
        finally:
            db.close()


@pytest.mark.parametrize('names,orders,stopped,expected', [
    pytest.param(['app'], {'app': ['dep', 'app']}, 'dep', ['dep', 'app'], id='D1-dependency'),
    pytest.param(['a', 'b'], {}, 'b', ['a', 'b'], id='M1-second-name'),
    pytest.param(['app'], {'app': ['dep', 'app']}, 'app', ['dep', 'app'], id='D2-typed-name'),
])
def test_the_printed_finish_completes_the_stopped_install(tmp_path, names, orders, stopped, expected):
    recovery = Recovery(tmp_path)
    recovery.spec['orders'] = orders
    recovery.stop(['install', '--yes', *names], stopped, 'install')
    statement = recovery.statement()
    command = recovery.printed(statement, 'Finish the install with:')
    refused = recovery.run(['--root', '/work/root', 'install', '--yes', 'extra'])
    assert refused.returncode == 75
    assert not (recovery.root / 'usr/share/extra').exists()
    done = recovery.run_printed(command)
    assert done.returncode == 0, done.stdout + done.stderr
    recovery.installed(expected, manual=names)


@pytest.mark.parametrize('names,stopped', [
    pytest.param(['app'], 'app', id='P6-one-name'),
    pytest.param(['a', 'b'], 'b', id='P7-later-name'),
])
def test_the_other_line_puts_a_stopped_removal_back_under_root(tmp_path, names, stopped):
    recovery = Recovery(tmp_path)
    installed = recovery.run(['--root', '/work/root', 'install', '--yes', *names])
    assert installed.returncode == 0, installed.stdout + installed.stderr
    recovery.stop(['remove', '--yes', *names], stopped, 'remove')
    command = recovery.printed(recovery.statement(), f'Or put {stopped} back with:')
    done = recovery.run_printed(command)
    assert done.returncode == 0, done.stdout + done.stderr
    recovery.installed([stopped])
    for name in names:
        if name != stopped:
            assert not (recovery.root / 'usr/share' / name).exists()


def test_a_removal_on_the_running_system_still_offers_reinstall():
    from pkm import journal

    assert journal.other_command({'operation': journal.REMOVE, 'package': 'app'}, '/') == (
        'sudo pkm reinstall app')


def test_the_same_command_cannot_overwrite_another_packages_record(tmp_path):
    from pkm import journal

    recovery = Recovery(tmp_path)
    recovery.spec['orders'] = {'app': ['dep', 'app']}
    recovery.stop(['install', '--yes', 'app'], 'dep', 'install')
    command = recovery.printed(recovery.statement(), 'Finish the install with:')
    before = (tmp_path / RECORD).read_bytes()
    with pytest.raises(journal.TransactionStands):
        journal.begin(recovery.root, journal.INSTALL, 'extra', '1.0', ['usr/share/extra/f0'])
    assert (tmp_path / RECORD).read_bytes() == before
    recovery.spec['orders'] = {'app': ['extra', 'dep', 'app']}
    done = recovery.run_printed(command)
    assert done.returncode != 0
    assert "Resolving 'app'" in done.stdout, 'the recorded command was not admitted'
    assert (tmp_path / RECORD).read_bytes() == before
    assert not (recovery.root / 'usr/share/extra').exists()


def test_the_unreadable_records_check_line_runs_as_printed(tmp_path):
    recovery = Recovery(tmp_path)
    installed = recovery.run(['--root', '/work/root', 'install', '--yes', 'seed'])
    assert installed.returncode == 0, installed.stdout + installed.stderr
    recovery.stop(['install', '--yes', 'app'], 'app', 'install')
    record = tmp_path / RECORD
    damaged = b'{"format": 1, "operation": "install", "pack'
    record.write_bytes(damaged)
    statement = recovery.statement()
    check = recovery.printed(statement, 'Check what is installed with:')
    done = recovery.run_printed(check)
    # The check runs as printed, never a usage error. The stopped install's
    # row stands marked unfinished (its record cannot be read, so nothing takes
    # it out), and the check says so, with the exit of a check that found it.
    said = done.stdout + done.stderr
    assert done.returncode == 1, said
    assert 'app 1.0' in said and 'its install did not finish' in said, said
    assert record.read_bytes() == damaged, 'the check must leave the unreadable record in place'
    remove = recovery.printed(statement, 'Then remove the record with:')
    done = recovery.run_printed(remove)
    assert done.returncode == 0, done.stdout + done.stderr
    recovery.installed(['seed'])
