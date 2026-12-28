"""Read update results and their advisory after an actual killed install."""
import importlib.util
import json
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location(
    'reader_recovery', Path(__file__).with_name(
        'test_other_readers_name_the_stopped_install.py'))
readers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(readers)


class UpdateRecovery(readers.ReaderRecovery):
    def __init__(self, work):
        super().__init__(work)
        driver = work / 'driver.py'
        text = driver.read_text()
        text = text.replace(
            '    def get_package(self, name):',
            '    def sync(self, **kwargs):\n'
            '        return [("fixture", True, "cached fixture index")]\n'
            '    def has_synced_index(self):\n'
            '        return True\n'
            '    def get_package(self, name):')
        driver.write_text(text)


def stopped_updates(work, completed):
    recovery = UpdateRecovery(work)
    if completed:
        installed = recovery.run(['--root', '/work/root', 'install', '--yes', 'seed'])
        assert installed.returncode == 0, installed.stdout + installed.stderr
        recovery.add_archive('seed', '2.0')
    recovery.stop(['install', '--yes', 'app'], 'app', 'install')
    recovery.add_archive('app', '2.0')
    return recovery


@pytest.mark.parametrize('completed', [False, True])
@pytest.mark.parametrize('quiet', [False, True])
def test_check_updates_never_publishes_the_stopped_package(tmp_path, completed, quiet):
    recovery = stopped_updates(tmp_path, completed)
    before = (recovery.work / readers.harness.RECORD).read_bytes()
    args = ['check-updates'] + (['--quiet'] if quiet else [])
    done = recovery.root_command(args)
    assert done.returncode == 0, done.stdout + done.stderr
    advisory = recovery.root / 'var/lib/pkm/available-updates.json'
    text = advisory.read_text()
    print('ADVISORY', str(advisory), text, flush=True)
    data = json.loads(text)
    assert [p['name'] for p in data['packages']] == (['seed'] if completed else [])
    assert data['count'] == int(completed)
    assert all(p['name'] != 'app' for p in data['skipped'])
    assert (recovery.work / readers.harness.RECORD).read_bytes() == before
    if not quiet:
        assert 'app                            1.0-1' not in done.stdout
        if not completed:
            assert 'Everything is up to date.' not in done.stdout
            assert 'completed installs' in done.stdout
    refused = recovery.root_command(['upgrade', '--yes', 'app'])
    assert refused.returncode == 75, refused.stdout + refused.stderr


@pytest.mark.parametrize('completed', [False, True])
def test_update_counts_only_completed_installs(tmp_path, completed):
    recovery = stopped_updates(tmp_path, completed)
    before = (recovery.work / readers.harness.RECORD).read_bytes()
    done = recovery.root_command(['update'])
    assert done.returncode == 0, done.stdout + done.stderr
    if completed:
        assert '1 package can be upgraded' in done.stdout
        assert '2 packages can be upgraded' not in done.stdout
    else:
        assert 'can be upgraded' not in done.stdout
        assert 'All packages are up to date.' not in done.stdout
        assert 'completed installs' in done.stdout
    assert (recovery.work / readers.harness.RECORD).read_bytes() == before


@pytest.mark.parametrize('completed', [False, True])
def test_transaction_refresh_uses_the_same_stopped_reading(tmp_path, monkeypatch, completed):
    from pkm import cli
    from pkm.database import PackageDB

    recovery = stopped_updates(tmp_path, completed)
    monkeypatch.setattr(cli, '_INSTALL_ROOT', recovery.root)

    class CachedRepo:
        def has_synced_index(self):
            return True

        def get_package(self, name):
            return dict(name=name, version='2.0', release=1)

    monkeypatch.setattr(cli, 'repo_manager', CachedRepo)
    advisory = tmp_path / 'refresh.json'
    before = (recovery.work / readers.harness.RECORD).read_bytes()
    db = PackageDB(recovery.root / 'var/lib/igos/pkm.db',
                   root=str(recovery.root), read_only=True)
    try:
        cli.refresh_available_updates_after_transaction(db, output_path=advisory)
    finally:
        db.close()
    text = advisory.read_text()
    print('CALL refresh_available_updates_after_transaction', str(advisory), text, flush=True)
    data = json.loads(text)
    assert [p['name'] for p in data['packages']] == (['seed'] if completed else [])
    assert data['count'] == int(completed)
    assert (recovery.work / readers.harness.RECORD).read_bytes() == before



@pytest.mark.parametrize("orphan", [False, True])
def test_autoremove_preview_refuses_an_unfinished_dependency(tmp_path, orphan):
    recovery = UpdateRecovery(tmp_path)
    if orphan:
        recovery.spec['orders'] = {'seed': ['app', 'seed']}
    recovery.stop(['install', '--yes', 'seed' if orphan else 'app'], 'app', 'install')
    before = (recovery.work / readers.harness.RECORD).read_bytes()
    done = recovery.root_command(['autoremove', '--dry-run'])
    actual = recovery.root_command(['autoremove', '--yes'])
    assert actual.returncode == 75, actual.stdout + actual.stderr
    assert done.returncode == 75, done.stdout + done.stderr
    assert 'eligible for removal' not in done.stdout
    assert 'stopped install' in done.stdout.lower()
    assert (recovery.work / readers.harness.RECORD).read_bytes() == before


@pytest.mark.parametrize('option', ['--list', '--all'])
@pytest.mark.parametrize('completed', [False, True])
def test_restart_reading_does_not_present_a_stopped_package_as_upgraded(tmp_path, option, completed):
    recovery = UpdateRecovery(tmp_path)
    if completed:
        recovery.add_archive('glibc')
        installed = recovery.run(['--root', '/work/root', 'install', '--yes', 'glibc'])
        assert installed.returncode == 0, installed.stdout + installed.stderr
    recovery.add_archive('linux-firmware')
    recovery.stop(['install', '--yes', 'linux-firmware'], 'linux-firmware', 'install')
    before = (recovery.work / readers.harness.RECORD).read_bytes()
    done = recovery.root_command(['restart-services', option])
    assert done.returncode == 0, done.stdout + done.stderr
    assert 'linux-firmware ships' not in done.stdout
    assert 'linux-firmware (changed' not in done.stdout
    if completed:
        assert 'glibc ships' in done.stdout
        assert 'REBOOT REQUIRED' in done.stdout
    else:
        assert 'REBOOT REQUIRED' not in done.stdout
        assert 'sudo reboot' not in done.stdout
    assert (recovery.work / readers.harness.RECORD).read_bytes() == before


@pytest.mark.parametrize('failure', ['signing', 'boot', 'critical'])
def test_the_next_check_names_the_installed_build_that_needs_work(tmp_path, failure):
    from pkm.database import PackageDB

    r = UpdateRecovery(tmp_path)
    name = 'linux-kernel'
    r.add_archive(name)
    first = r.run(['--root', '/work/root', 'install', '--yes', name])
    assert first.returncode == 0, first
    r.add_archive(name, '2.0')
    upgrade = ['upgrade', name, '--allow-kernel-replace']
    if failure == 'critical':
        driver = tmp_path / 'driver.py'
        driver.write_text(driver.read_text().replace('    cli.main()', """
    from pkm.hooks import HookResult
    if sys.argv[1] == 'upgrade':
        installer.run_canonical_hooks = lambda *a, **k: HookResult(['depmod'], [], [])
    cli.main()"""))
    else:
        # The package step's real exit status, with no signing key involved.
        hook = r.root / 'var/lib/pkm/hooks' / name / 'post-install'
        hook.parent.mkdir(parents=True, exist_ok=True)
        status = 77 if failure == 'signing' else 78
        hook.write_text(f'#!/bin/sh\nexit {status}\n')
        hook.chmod(0o755)
    first = r.root_command(upgrade)
    assert first.returncode == 1, first
    assert 'same upgrade command' not in first.stderr
    db = PackageDB(r.root / 'var/lib/igos/pkm.db', root=str(r.root), read_only=True)
    try:
        row = db.get_installed(name)
        assert row['version'] == '2.0' and row['degraded']
        for command, expected in [(['list', 'upgradable'], 0), (['check-updates'], 0),
                                  (upgrade, 1), (['upgrade', '--all'], 1)]:
            result = r.root_command(command, answers=b'n\n')
            said = ' '.join((result.stdout + result.stderr).split())
            assert 'Everything is up to date' not in said, said
            assert said.count('sudo pkm reinstall linux-kernel') == 1, said
            assert ('passphrase in hand' in said) == (failure == 'signing')
            assert 'Proceed with upgrade' not in said and 'BEGIN remove' not in said
            assert result.returncode == expected, said
            assert db.get_installed(name) == row
    finally:
        db.close()


def test_a_quiet_kernel_upgrade_still_announces_the_question(tmp_path):
    r = UpdateRecovery(tmp_path)
    r.add_archive('linux-kernel')
    assert r.run(['--root', '/work/root', 'install', 'linux-kernel']).returncode == 0
    r.add_archive('linux-kernel', '2.0')
    result = r.root_command(['-q', 'upgrade', 'linux-kernel', '--allow-kernel-replace'],
                            answers=b'n\n')
    said = ' '.join(result.stdout.split())
    assert result.returncode == 0, result
    assert 'The question waits 15 minutes. Proceed with upgrade?' in said
