"""Exercise row readers against the record left by an actual killed install."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shlex
import signal
import subprocess
import tarfile
from unittest.mock import patch

import pytest


spec = importlib.util.spec_from_file_location(
    'recovery_harness', Path(__file__).with_name(
        'test_the_printed_recovery_commands_finish_the_stop.py'))
harness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(harness)


class ReaderRecovery(harness.Recovery):
    def __init__(self, work):
        super().__init__(work)
        driver = (work / 'driver.py').read_text()
        driver = driver.replace(
            "version='1.0', release=1, sha256=digest,",
            "version=spec.get('versions', {}).get(name, '1.0'), release=1, sha256=digest,")
        driver = driver.replace(
            "description='test package', filename=Path(path).name,",
            "description='test package', filename=Path(path).name,\n"
            "                    payload_license=('test license' if spec.get('helper') == name else None),")
        driver = driver.replace(
            "lambda *a, **k: False", "lambda name, *a, **k: spec.get('helper') == name")
        driver = driver.replace(
            "patch.object(cli, '_save_rollback_archive', lambda *a, **k: None)",
            "patch.object(cli, '_save_rollback_archive', lambda *a, **k: "
            "(Path(spec['rollback'][0]), spec['rollback'][1]) if spec.get('rollback') else None)")
        driver = driver.replace(
            'stop_package = os.environ.get',
            "cli.acceptance_record_exists = lambda *a: True\n"
            "if spec.get('helper'):\n"
            "    cli.APT_DOWNLOAD_HELPERS = frozenset({spec['helper']})\n"
            "    installer.PackageInstaller.query_helper_version = lambda *a: (dict(version='2.0', comparison=1), None)\n"
            'stop_package = os.environ.get')
        driver = driver.replace(
            '    def resolve_dependencies(self, name, db):',
            '    def search(self, term):\n'
            '        return [self.get_package(n) for n in spec["archives"] if term in n]\n'
            '    def resolve_dependencies(self, name, db):')
        driver = driver.replace(
            "if stop_operation == 'install':",
            "if stop_operation == 'after-files':\n"
            "    def stop_after_files(*args, **kwargs):\n"
            "        print('STOP SIGKILL after payload files', flush=True)\n"
            "        os.kill(os.getpid(), signal.SIGKILL)\n"
            "    installer.PackageInstaller._run_post_install_hook = stop_after_files\n"
            "elif stop_operation == 'hook-walk':\n"
            "    def cannot_clear(*args, **kwargs):\n"
            "        raise OSError('test: record removal refused')\n"
            "    journal.clear = cannot_clear\n"
            "    def interrupt_walk(*args, **kwargs):\n"
            "        print('STOP SIGINT in hook walk with record still present', flush=True)\n"
            "        os.kill(os.getpid(), signal.SIGINT)\n"
            "    installer.PackageInstaller._hook_walk = interrupt_walk\n"
            "elif stop_operation == 'failure':\n"
            "    original = installer._unlink_existing_file_or_link\n"
            "    def fail_at_file(path):\n"
            "        global seen\n"
            "        if (str(path).startswith(('/work/root/usr/share/', '/usr/share/'))\n"
            "                and str(path).endswith('/' + stop_package + '/f2')):\n"
            "            raise OSError('test: payload write refused')\n"
            "        return original(path)\n"
            "    installer._unlink_existing_file_or_link = fail_at_file\n"
            "elif stop_operation == 'install':")
        (work / 'driver.py').write_text(driver)

    def root_command(self, args, **kwargs):
        """The command's /var and package payload are private writable mounts.

        This exercises command surfaces unavailable under --root without
        reaching the machine's installed database, payload or session.
        """
        for relative in ('var', 'usr/share'):
            (self.root / relative).mkdir(parents=True, exist_ok=True)
        run = subprocess.run

        def private_mounts(command, *positional, **keywords):
            command = list(command)
            assert Path(command[0]).name == 'bwrap'
            at = command.index('--clearenv')
            command[at:at] = [
                '--bind', str(self.root / 'var'), '/var',
                '--bind', str(self.root / 'usr/share'), '/usr/share',
            ]
            return run(command, *positional, **keywords)

        with patch.object(harness.subprocess, 'run', private_mounts):
            return self.run(args, **kwargs)

    def add_archive(self, name, version='1.0', depends=(), hook=False, extra_files=None,
                    links=None):
        archive = self.work / f'{name}-{version}-1.igos.tar.gz'
        with tarfile.open(archive, 'w:gz') as stream:
            members = {'.PKGINFO': (
                f'pkgname = {name}\npkgver = {version}\npkgrel = 1\n'
                'pkgdesc = test package\n'
                + ''.join(f'depend = {d}\n' for d in depends)).encode()}
            members.update({f'usr/share/{name}/f{i}': f'{name} {i}\n'.encode()
                            for i in range(harness.FILES)})
            members.update(extra_files or {})
            if hook:
                members['.scripts/post_install.sh'] = b'#!/bin/sh\nexit 0\n'
            for path, data in members.items():
                entry = tarfile.TarInfo(path)
                entry.mode = 0o755 if path.startswith('.scripts/') else 0o644
                entry.size = len(data)
                stream.addfile(entry, io.BytesIO(data))
            for path, target in (links or {}).items():
                entry = tarfile.TarInfo(path)
                entry.type = tarfile.SYMTYPE
                entry.linkname = target
                stream.addfile(entry)
        data = archive.read_bytes()
        self.spec['archives'][name] = [
            '/work/' + archive.name, hashlib.sha256(data).hexdigest(), len(data)]
        self.spec.setdefault('versions', {})[name] = version


@pytest.fixture
def stopped(tmp_path):
    recovery = ReaderRecovery(tmp_path)
    recovery.stop(['install', '--yes', 'app'], 'app', 'install')
    return recovery


def assert_record_advice(recovery, text):
    statement = recovery.statement()
    text = text.replace(str(recovery.root), '/work/root')
    assert 'reinstall app' not in text
    assert 'app is installed' not in text
    assert 'a reinstall finishes it' not in text
    assert 'and app is installed afresh' not in text
    assert 'not installed' in text
    assert recovery.printed(statement, 'Finish the install with:') in text
    assert recovery.printed(statement, 'Or take it back out with:') in text


@pytest.mark.parametrize('command', [
    ['search', 'app'], ['list', 'upgradable'],
    ['upgrade', '--dry-run', 'app'],
    ['upgrade', '--dry-run', 'app', '--archive', '/work/app-1.0-1.igos.tar.gz'],
])
def test_a_read_or_preview_does_not_call_a_stopped_package_installed(stopped, command):
    before = (stopped.work / harness.RECORD).read_bytes()
    done = stopped.root_command(command)
    print('SURFACE', command, done.returncode)
    assert done.returncode in (0, 1, 75), done.stdout + done.stderr
    assert '[installed]' not in done.stdout
    assert 'stopped install' in done.stdout.lower()
    assert 'Everything is up to date' not in done.stdout
    assert 'Upgrade plan' not in done.stdout
    assert (stopped.work / harness.RECORD).read_bytes() == before


def test_a_stopped_dependency_is_not_labelled_installed(stopped):
    from pkm.database import PackageDB

    db = PackageDB(stopped.root / 'var/lib/igos/pkm.db', root=str(stopped.root))
    try:
        package = db.add_installed('seed', '1.0')
        db.add_depends(package, [('app', 'runtime')])
    finally:
        db.close()
    done = stopped.run(['--root', '/work/root', 'depends', 'seed'])
    assert done.returncode == 0, done.stdout + done.stderr
    assert '[installed:' not in done.stdout
    assert 'stopped install' in done.stdout.lower()


@pytest.mark.parametrize('archive', [False, True])
def test_a_failed_finish_uses_the_standing_record(stopped, archive):
    args = ['--root', '/work/root', 'install', '--yes', 'app']
    if archive:
        args += ['--archive', '/work/app-1.0-1.igos.tar.gz']
    done = stopped.run(args, stop_package='app', stop_operation='failure')
    assert done.returncode == 1, done.stdout + done.stderr
    assert (stopped.work / harness.RECORD).exists()
    assert 'payload write refused' in ' '.join((done.stdout + done.stderr).split())
    assert_record_advice(stopped, done.stdout + done.stderr)
    assert 'app is installed, but' not in done.stdout + done.stderr


def test_verify_without_a_standing_record_keeps_the_degraded_advice(tmp_path):
    recovery = ReaderRecovery(tmp_path)
    done = recovery.run(['--root', '/work/root', 'install', '--yes', 'app'],
                        stop_package='app', stop_operation='after-files')
    assert done.returncode in (-signal.SIGKILL, 128 + signal.SIGKILL), done.stdout + done.stderr
    assert len(list((recovery.root / 'usr/share/app').glob('f*'))) == harness.FILES
    assert not (recovery.work / harness.RECORD).exists()
    done = recovery.run(['--root', '/work/root', 'verify', 'app'])
    assert done.returncode == 1, done.stdout + done.stderr
    assert 'reinstall app' in done.stdout
    assert 'DEGRADED' in done.stdout


@pytest.mark.parametrize('script_ran', [False, True])
def test_the_hook_walk_reader_uses_the_actual_stop(stopped, monkeypatch, script_ran):
    from pkm import cli
    from pkm.database import PackageDB
    from pkm.installer import PackageInstaller

    monkeypatch.setattr(cli, '_INSTALL_ROOT', stopped.root)
    db = PackageDB(stopped.root / 'var/lib/igos/pkm.db', root=str(stopped.root), read_only=True)
    try:
        text = PackageInstaller(db, root=str(stopped.root))._walk_stopped_line('app', script_ran)
        print(json.dumps({'reader': 'PackageInstaller._walk_stopped_line',
                          'script_ran': script_ran, 'output': text}), flush=True)
        assert 'app 1.0-1 is installed' not in text
        assert 'not installed' in text
    finally:
        db.close()


def test_failed_next_step_uses_the_actual_stop(stopped, monkeypatch):
    from pkm import cli
    from pkm.database import PackageDB

    monkeypatch.setattr(cli, '_INSTALL_ROOT', stopped.root)
    db = PackageDB(stopped.root / 'var/lib/igos/pkm.db', root=str(stopped.root), read_only=True)
    try:
        text = cli._failed_install_next_step(db, 'app', False, 'write failed', 'pkm install app')
        print(json.dumps({'reader': '_failed_install_next_step', 'output': text}), flush=True)
        assert_record_advice(stopped, text)
    finally:
        db.close()


def test_the_version_option_does_not_certify_a_stopped_package_manager(tmp_path):
    recovery = ReaderRecovery(tmp_path)
    recovery.add_archive('pkm')
    recovery.stop(['install', '--yes', 'pkm'], 'pkm', 'install')
    done = recovery.root_command(['--version'])
    assert done.returncode == 0, done.stdout + done.stderr
    assert 'pkm 1.0-1\n' not in done.stdout
    assert 'stopped install' in done.stdout.lower()


def test_the_proprietary_route_resumes_its_package_before_reading_its_payload(stopped):
    stopped.spec['helper'] = 'app'
    done = stopped.root_command(['install', '--yes', 'app'])
    said = done.stdout + done.stderr
    assert 'app is already installed' not in said
    assert 'reinstall app' not in said
    assert 'Repair:' in said


def test_a_vendor_preview_does_not_read_a_stopped_package_as_installed(stopped):
    from pkm.database import PackageDB

    stopped.spec['helper'] = 'app'
    db = PackageDB(stopped.root / 'var/lib/igos/pkm.db', root=str(stopped.root))
    try:
        db.conn.execute("UPDATE installed SET payload_version = '1.0' WHERE name = 'app'")
        db.conn.commit()
    finally:
        db.close()
    done = stopped.root_command(['upgrade', '--dry-run', 'app'])
    assert 'installed payload' not in done.stdout
    assert 'stopped install' in done.stdout.lower()


def test_an_archive_preview_does_not_count_a_stopped_dependency(tmp_path):
    recovery = ReaderRecovery(tmp_path)
    assert recovery.run(['--root', '/work/root', 'install', '--yes', 'seed']).returncode == 0
    recovery.stop(['install', '--yes', 'app'], 'app', 'install')
    recovery.add_archive('seed', '2.0', depends=['app'])
    done = recovery.root_command([
        'upgrade', '--dry-run', 'seed', '--archive', '/work/seed-2.0-1.igos.tar.gz'])
    assert 'Upgrade plan' not in done.stdout
    assert 'stopped install' in done.stdout.lower()


@pytest.mark.parametrize('rollback', [False, True])
def test_an_upgrade_failure_does_not_describe_a_stopped_build_as_installed(tmp_path, rollback):
    recovery = ReaderRecovery(tmp_path)
    assert recovery.run(['--root', '/work/root', 'install', '--yes', 'app']).returncode == 0
    old = recovery.spec['archives']['app']
    if rollback:
        recovery.spec['rollback'] = old[:2]
    recovery.add_archive('app', '2.0')
    done = recovery.root_command(['upgrade', '--yes', 'app'],
                                 stop_package='app', stop_operation='failure')
    said = ' '.join((done.stdout + done.stderr).split())
    assert done.returncode == 1, said
    assert (recovery.work / harness.RECORD).exists(), said
    assert 'payload write refused' in said
    assert 'same upgrade command' not in said
    assert 'app is upgraded to' not in said
    assert 'app is back at' not in said
    assert 'reinstall app' not in said
    assert 'not installed' in said


@pytest.mark.parametrize('command', ['reinstall', 'upgrade'])
@pytest.mark.parametrize('answer', ['own', 'no', 'enter', 'eof', 'no-terminal', 'yes'])
def test_the_replacement_question_precedes_removal(tmp_path, command, answer):
    from pkm.database import PackageDB

    recovery = ReaderRecovery(tmp_path)
    assert recovery.run(['--root', '/work/root', 'install', '--yes', 'app']).returncode == 0
    # The remover keeps hook output on disk. It remains the package's own.
    generated = 'usr/share/app/f1'
    db = PackageDB(recovery.root / 'var/lib/igos/pkm.db', root=str(recovery.root))
    try:
        before = db.get_installed('app')
        db.mark_files_generated(before['id'], [generated])
        files = db.get_files('app')
        assert any(f['is_generated'] and f['path'] == generated for f in files)
    finally:
        db.close()
    (recovery.root / generated).write_bytes(b'hook output')
    foreign = 'usr/share/app/local'
    extra = {}
    if answer != 'own':
        (recovery.root / foreign).write_bytes(b'local')
        extra[foreign] = b'stock'
    version = '2.0' if command == 'upgrade' else '1.0'
    recovery.add_archive('app', version, extra_files=extra)
    # The upgrade plan has its own confirmation, separate from file consent.
    replies = {'own': b'n\n', 'no': b'n\n', 'enter': b'\n', 'eof': b'\x04',
               'no-terminal': None, 'yes': b'y\nn\n'}
    answers = replies[answer]
    if command == 'upgrade' and answers is not None:
        answers = b'y\n' + answers
    done = recovery.root_command([command, 'app'], answers=answers)
    said = ' '.join((done.stdout + done.stderr).split())
    if answer in ('own', 'yes'):
        assert done.returncode == 0, said
        recovery.installed(['app'])
        if answer == 'own':
            assert "no package's record owns" not in said
            assert 'belongs to no package' not in said
        else:
            assert said.count("Replace it with app's own?") == 1
            # The person reads which file it is before the answer, not after.
            assert (done.stdout.index(f'      /{foreign}') < done.stdout.index('Replace it with')
                    < done.stdout.index('BEGIN remove app'))
            assert (recovery.root / foreign).read_bytes() == b'stock'
        return
    assert done.returncode != 0, said
    assert 'BEGIN remove' not in said and 'BEGIN install' not in said, said
    assert not (recovery.work / harness.RECORD).exists()
    assert (recovery.root / generated).read_bytes() == b'hook output'
    assert (recovery.root / foreign).read_bytes() == b'local'
    assert (recovery.root / 'usr/share/app/f0').read_bytes() == b'app 0\n'
    assert ('Replace it with' in said) == (answers is not None)
    assert ('You kept your file, so app was not replaced. Nothing was changed. To go on, '
            'move the file away and run the same command again.' in said) == (
                answers is not None), said
    db = PackageDB(recovery.root / 'var/lib/igos/pkm.db', root=str(recovery.root), read_only=True)
    try:
        assert db.get_installed('app') == before
        assert db.get_files('app') == files
    finally:
        db.close()


@pytest.mark.parametrize('command', ['upgrade', 'reinstall'])
@pytest.mark.parametrize('case', ['same', 'absolute', 'changed', 'dropped', 'foreign'])
def test_directory_links_are_checked_before_removal(tmp_path, command, case):
    from pkm.database import PackageDB

    recovery = ReaderRecovery(tmp_path)
    path = 'usr/share/shortcut'
    link = recovery.root / path
    recovery.add_archive('app', links={path: 'app'} if case != 'foreign' else {})
    first = recovery.run(['--root', '/work/root', 'install', 'app'])
    assert first.returncode == 0, first
    if case == 'foreign':
        link.symlink_to('app')
    assert link.is_dir() and link.readlink() == Path('app')
    if case in ('changed', 'dropped'):
        # Older builds list the directory link in the text manifest only.
        manifest = recovery.root / 'var/lib/igos/packages/app-1.0'
        with manifest.open('a') as f:
            f.write(path + '/\n')
        db = PackageDB(recovery.root / 'var/lib/igos/pkm.db', root=str(recovery.root))
        try:
            db.set_manifest_sha256('app', hashlib.sha256(manifest.read_bytes()).hexdigest())
            assert path not in {f['path'].rstrip('/') for f in db.get_files('app')}
        finally:
            db.close()

    version = '2.0' if command == 'upgrade' else '1.0'
    target = 'app' if case in ('same', 'absolute') else 'other'
    incoming = '/usr/share/app' if case == 'absolute' else target
    recovery.add_archive('app', version, extra_files={'usr/share/other/x': b'x'},
                         links={} if case == 'dropped' else {path: incoming})
    answers = b'y\nn\n' if command == 'upgrade' else b'n\n'
    done = recovery.root_command([command, 'app'], answers=answers)
    said = done.stdout + done.stderr
    if case == 'foreign':
        assert done.returncode != 0 and 'Replace it with' in said, said
        assert 'BEGIN remove' not in said
        assert link.readlink() == Path('app')
    else:
        assert done.returncode == 0 and 'Replace it with' not in said, said
        if case == 'dropped':
            assert not link.is_symlink()
        else:
            assert link.is_dir() and link.readlink() == Path(target)
    recovery.installed(['app'])


@pytest.mark.parametrize('target', ['app', 'private'])
def test_install_asks_only_for_a_different_directory_link(tmp_path, target):
    recovery = ReaderRecovery(tmp_path)
    path = 'usr/share/shortcut'
    link = recovery.root / path
    (link.parent / target).mkdir(parents=True)
    link.symlink_to(target)
    recovery.add_archive('app', links={path: 'app'})
    done = recovery.run(['--root', '/work/root', 'install', 'app'], answers=b'n\n')
    assert ('Replace it with' in done.stdout) == (target != 'app'), done
    assert (done.returncode == 0) == (target == 'app'), done
    assert link.readlink() == Path(target)


def test_an_explicit_yes_allows_a_noninteractive_upgrade(tmp_path):
    recovery = ReaderRecovery(tmp_path)
    assert recovery.run(['--root', '/work/root', 'install', '--yes', 'app']).returncode == 0
    foreign = 'usr/share/app/local'
    (recovery.root / foreign).write_bytes(b'local')
    recovery.add_archive('app', '2.0', extra_files={foreign: b'stock'})
    done = recovery.root_command(['upgrade', '--yes', 'app'], answers=None)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stderr.count('replaces 1 file already on the disk') == 1
    assert (recovery.root / foreign).read_bytes() == b'stock'


@pytest.mark.parametrize('source', [
    'repository', 'cache', 'stale-cache', 'offline', 'unreachable', 'wrong-digest',
    'missing-digest'])
def test_the_printed_install_finishes_a_stopped_replacement(tmp_path, source):
    from pkm.database import PackageDB, is_replacement_mark

    recovery = ReaderRecovery(tmp_path)
    recovery.spec['resolve_with_index'] = True
    assert recovery.run(['--root', '/work/root', 'install', 'app']).returncode == 0
    interrupted = recovery.root_command(
        ['reinstall', 'app'], stop_package='app', stop_operation='handoff')
    assert interrupted.returncode in (-signal.SIGINT, 128 + signal.SIGINT)
    assert 'STOP after removal' in interrupted.stdout
    command = recovery.printed(interrupted.stderr, 'Finish the install with:')
    assert shlex.split(command) == ['sudo', 'pkm', 'install', 'app']
    record = tmp_path / harness.RECORD
    saved = record.read_bytes()
    assert json.loads(saved)['replacing'] and not json.loads(saved)['files']
    payload = recovery.root / 'usr/share/app/f0'
    assert not payload.exists()
    if source in ('cache', 'stale-cache'):
        cache = recovery.root / 'var/lib/igos/archives'
        cache.mkdir(exist_ok=True, parents=True)
        archive = tmp_path / 'app-1.0-1.igos.tar.gz'
        extra = b'stale' if source == 'stale-cache' else b''
        (cache / archive.name).write_bytes(archive.read_bytes() + extra)
    if source in ('offline', 'unreachable'):
        recovery.spec[source] = True
    if source in ('wrong-digest', 'missing-digest'):
        recovery.spec['archives']['app'][1] = '0' * 64 if source == 'wrong-digest' else None

    # The private namespace already runs as root. Use the exact arguments
    # printed after sudo pkm, in a fresh process with the same mounts.
    done = recovery.root_command(shlex.split(command)[2:])
    said = ' '.join((done.stdout + done.stderr).split())
    assert 'app is installed' not in said, said
    if source in ('repository', 'cache', 'stale-cache'):
        assert done.returncode == 0, said
        assert said.count('FETCH app') == (0 if source == 'cache' else 1)
        recovery.installed(['app'])
        return
    assert done.returncode == 1, said
    assert {'offline': "package 'app' not found", 'unreachable': 'repository unreachable',
            'wrong-digest': 'Archive integrity check FAILED',
            'missing-digest': 'No signed index checksum'}[source] in said
    assert 'Nothing was changed' in said
    assert 'BEGIN install' not in said
    assert record.read_bytes() == saved and not payload.exists()
    assert 'Finish the install with:' in recovery.statement()
    db = PackageDB(recovery.root / 'var/lib/igos/pkm.db', root=str(recovery.root), read_only=True)
    try:
        assert is_replacement_mark(db.get_installed('app')['degraded'])
    finally:
        db.close()


def _saved_install(recovery):
    from pkm.database import PackageDB
    db = PackageDB(recovery.root / 'var/lib/igos/pkm.db',
                   root=str(recovery.root), read_only=True)
    try:
        files = {p.name: (p.stat().st_ino, p.read_bytes())
                 for p in (recovery.root / 'usr/share/app').iterdir()}
        return db.get_installed('app'), db.get_files('app'), files
    finally:
        db.close()


@pytest.mark.parametrize('answer', [b'n\n', b'\n', b'\x04'])
def test_no_to_a_retry_keeps_the_partial_install(tmp_path, answer):
    recovery = ReaderRecovery(tmp_path)
    local = recovery.root / 'usr/share/app/f6'
    local.parent.mkdir(parents=True)
    local.write_bytes(b'local file')
    command = ['--root', '/work/root', 'install', 'app']
    first = recovery.run(command, stop_package='app', stop_operation='install')
    assert first.returncode in (-signal.SIGKILL, 128 + signal.SIGKILL), first
    record = tmp_path / harness.RECORD
    saved = record.read_bytes()
    before = _saved_install(recovery)
    assert set(before[2]) == {'f0', 'f1', 'f6'}
    done = recovery.run(command, answers=answer)
    assert done.returncode == 1, done
    assert '      /usr/share/app/f6\n  Replace it with' in done.stdout
    assert ('You kept your file, so app was not installed. Nothing was changed.'
            in ' '.join(done.stderr.split()))
    assert record.read_bytes() == saved
    assert _saved_install(recovery) == before
    done = recovery.run(command, answers=b'y\nn\n')
    assert done.returncode == 0, done
    recovery.installed(['app'])


def test_bad_download_keeps_a_partial_installs_files_and_record(stopped):
    record = stopped.work / harness.RECORD
    saved = record.read_bytes()
    files = stopped.root / 'usr/share/app'
    before = {p.name: p.read_bytes() for p in files.iterdir()}
    assert len(before) == 2
    stopped.spec['archives']['app'][1] = '0' * 64
    command = stopped.printed(stopped.statement(), 'Finish the install with:')
    done = stopped.run_printed(command)
    assert done.returncode == 1 and 'Archive integrity check FAILED' in done.stderr
    assert record.read_bytes() == saved
    assert {p.name: p.read_bytes() for p in files.iterdir()} == before


@pytest.mark.parametrize('command', ['reinstall', 'upgrade'])
def test_wrong_package_in_a_verified_archive_keeps_the_installed_one(tmp_path, command):
    recovery = ReaderRecovery(tmp_path)
    assert recovery.run(['--root', '/work/root', 'install', 'app']).returncode == 0
    before = _saved_install(recovery)
    version = '2.0' if command == 'upgrade' else '1.0'
    # Both the index checksum and the filename match the offered artifact.
    # Its own package declaration is what contradicts the transaction.
    header = f'pkgname = other\npkgver = {version}\npkgrel = 1\n'.encode()
    recovery.add_archive('app', version, extra_files={'.PKGINFO': header})
    offered = tmp_path / f'app-{version}-1.igos.tar.gz'
    assert hashlib.sha256(offered.read_bytes()).hexdigest() == recovery.spec['archives']['app'][1]
    done = recovery.root_command([command, 'app'])
    said = ' '.join((done.stdout + done.stderr).split())
    assert done.returncode == 1, said
    assert 'sealed header names other' in said
    assert 'BEGIN remove' not in said and 'Nothing was removed' in said
    assert not (tmp_path / harness.RECORD).exists()
    assert _saved_install(recovery) == before


def test_a_reinstall_failure_uses_the_record_created_in_its_own_run(tmp_path):
    recovery = ReaderRecovery(tmp_path)
    assert recovery.run(['--root', '/work/root', 'install', '--yes', 'app']).returncode == 0
    done = recovery.root_command(['reinstall', 'app'],
                                 stop_package='app', stop_operation='failure')
    said = ' '.join((done.stdout + done.stderr).split())
    assert done.returncode == 1, said
    assert (recovery.work / harness.RECORD).exists(), said
    assert 'payload write refused' in said
    assert 'app is reinstalled' not in said
    assert 'Retry it with: sudo pkm reinstall app' not in said
    assert 'not installed' in said


def test_the_interrupt_handler_does_not_append_reinstall_to_the_record(stopped, monkeypatch, capsys):
    import sys
    from pkm import cli
    from pkm.hookrecord import WalkInterrupted

    monkeypatch.setattr(cli, '_INSTALL_ROOT', stopped.root)
    monkeypatch.setattr(sys, 'excepthook', sys.excepthook)

    def interrupted():
        raise WalkInterrupted('the hook walk stopped', 'app')

    monkeypatch.setattr(cli, '_main', interrupted)
    with pytest.raises(KeyboardInterrupt):
        cli.main()
    captured = capsys.readouterr()
    print(json.dumps({'reader': 'main WalkInterrupted handler',
                      'stdout': captured.out, 'stderr': captured.err}), flush=True)
    assert_record_advice(stopped, captured.err)


def test_an_actual_hook_walk_interrupt_reports_the_record_that_could_not_be_cleared(tmp_path):
    recovery = ReaderRecovery(tmp_path)
    recovery.add_archive('app', hook=True)
    done = recovery.run(['--root', '/work/root', 'install', '--yes', 'app'],
                        stop_package='app', stop_operation='hook-walk')
    assert done.returncode in (-signal.SIGINT, 128 + signal.SIGINT), done.stdout + done.stderr
    assert 'STOP SIGINT in hook walk with record still present' in done.stdout
    assert (recovery.work / harness.RECORD).exists()
    assert len(list((recovery.root / 'usr/share/app').glob('f*'))) == harness.FILES
    assert 'app 1.0-1 is installed' not in done.stderr
    assert_record_advice(recovery, done.stderr)


@pytest.mark.parametrize('tools', [
    ('pkm',), ('intergenos-backup',), ('pkm', 'intergenos-backup'),
])
@pytest.mark.parametrize('answer', ['decline', 'accept', 'typed'])
def test_file_consent_after_restart(tmp_path, tools, answer):
    _upgrade_past_tools(tmp_path, tools, answer)


@pytest.mark.parametrize('tools', [(), ('intergenos-backup',)])
@pytest.mark.parametrize('answer', ['decline', 'no-terminal'])
def test_file_consent_after_older_pkm(tmp_path, tools, answer):
    _upgrade_past_tools(tmp_path, tools, answer, older=True)


def _upgrade_past_tools(tmp_path, tools, answer, older=False):
    recovery = ReaderRecovery(tmp_path)
    for name in tools:
        recovery.add_archive(name)
    done = recovery.run(['--root', '/work/root', 'install', '--yes', *tools, 'app'])
    assert done.returncode == 0, done.stdout + done.stderr
    for name in tools:
        recovery.add_archive(name, '2.0')
    foreign = 'usr/share/app/local'
    (recovery.root / foreign).write_bytes(b'local')
    recovery.add_archive('app', '2.0', extra_files={foreign: b'stock'})
    before = _saved_install(recovery)

    # Reopen the same private repository in the new interpreter, keeping
    # pkm's actual command arguments, environment and terminal across exec.
    driver = tmp_path / 'driver.py'
    restart = """
execve = os.execve
def again(path, argv, env):
    assert argv[:4] == [sys.executable, '-P', '-m', 'pkm']
    execve(path, [path, '-I', '-B', __file__, *argv[4:]], env)
os.execve = again
if spec['older']:
    os.environ.setdefault('PKM_CONTINUED_AFTER_SELF_UPGRADE', '1-1 -> 2-1')
"""
    driver.write_text(driver.read_text().replace('begin = journal.begin',
                                                 restart + 'begin = journal.begin'))
    recovery.spec['older'] = older
    words = ['upgrade', '--all']
    if older or answer == 'typed':
        words.append('--yes')
    replies = {'decline': b'y\nn\n', 'accept': b'y\ny\n',
               'typed': b'n\n', 'no-terminal': None}
    done = recovery.root_command(words, answers=replies[answer])
    said = ' '.join((done.stdout + done.stderr).split())
    assert said.count('Continuing the upgrade') == len(tools) + int(older), said
    asks = answer in ('decline', 'accept')
    assert said.count('Proceed with upgrade?') == int(asks), said
    assert said.count('Replace it with') == int(asks), said
    if answer == 'decline':
        assert done.returncode == 1, said
        assert 'BEGIN remove app' not in said and 'BEGIN install app' not in said
        assert _saved_install(recovery) == before
    else:
        assert done.returncode == 0, said
        if answer == 'accept':
            assert said.index(f'/{foreign} Replace it with') < said.index('BEGIN remove app')
        assert (recovery.root / foreign).read_bytes() == b'stock'
        assert _saved_install(recovery)[0]['version'] == '2.0'
