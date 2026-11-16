# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Configure answers and sealed archive contents are independent fatal signals."""
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / 'scripts/check-configure-drift.py'


@pytest.fixture
def gate():
    assert GATE.is_file(), 'The configure-drift gate must exist'
    spec = importlib.util.spec_from_file_location('configure_drift_test', GATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('old,new', [
    ('checking for optional.h... no', 'checking for optional.h... (cached) yes'),
    ('Run-time dependency optional found: NO (tried pkgconfig)',
     'Run-time dependency optional found: YES 1.2'),
    ('Library optional found: NO', 'Library optional found: YES'),
    ('Program doxygen found: NO', 'Program doxygen found: YES (/usr/bin/doxygen)'),
    ('checking for cargo... no', 'checking for cargo... cargo'),
    ('Has header "optional.h" : NO', 'Has header "optional.h" : YES'),
    ('-- Could NOT find Optional (missing: OPTIONAL_LIBRARY)',
     '-- Found Optional: /usr/lib/liboptional.so (found version "1.0")'),
])
def test_detection_flips_in_both_directions(gate, old, new):
    for before, after in [(old, new), (new, old)]:
        findings, allowed = gate.compare_transcript('sample', gate.parse_transcript(before),
                                                  gate.parse_transcript(after), [])
        assert len(findings) == 1
        assert not allowed


def test_one_sided_questions_and_versions_are_not_flips(gate):
    old = 'checking for old.h... no\nRun-time dependency optional found: YES 1.0'
    new = 'checking for new.h... yes\nRun-time dependency optional found: YES 2.0'
    assert gate.compare_transcript('sample', gate.parse_transcript(old),
                                   gate.parse_transcript(new), []) == ([], [])


def test_repeated_questions_do_not_hide_a_flip(gate):
    old = 'checking for optional.h... yes\nchecking for optional.h... no'
    new = 'checking for optional.h... no\nchecking for optional.h... no'
    assert len(gate.compare_transcript('sample', gate.parse_transcript(old),
                                      gate.parse_transcript(new), [])[0]) == 1


def test_seed_covers_tinfo_but_not_other_libraries(gate):
    allow = gate.load_allowlist(ROOT / 'config/configure-drift-allowlist.txt')
    old = 'checking for tgetent in -ltinfo... no\nchecking which library has the termcap functions... using libcurses'
    new = 'checking for tgetent in -ltinfo... yes\nchecking which library has the termcap functions... using libtinfo'
    findings, allowed = gate.compare_transcript('bash', gate.parse_transcript(old),
                                               gate.parse_transcript(new), allow)
    assert not findings
    assert len(allowed) == 2
    assert gate.compare_transcript('vim', {'for gtk': ['no']}, {'for gtk': ['yes']}, allow)[0]


def test_allowlist_requires_reason_and_valid_fields(gate, tmp_path):
    path = tmp_path / 'allowlist'
    for body in ['sample\ttranscript: for x :: no -> yes\t\n', 'sample\tinvalid selector\treason\n']:
        path.write_text(body)
        with pytest.raises(ValueError):
            gate.load_allowlist(path)


def snapshots():
    before = dict(name='sample', version='1', release='1', needed=['libc.so.6'],
                  members=['usr/bin/sample'], provides=[])
    after = {**before, 'release': '2'}
    return before, after


def test_undeclared_or_unknown_gained_library_is_red(gate):
    before, after = snapshots()
    after['needed'] = ['libc.so.6', 'liboptional.so.1']
    assert gate.compare_archive(before, after, {'liboptional.so.1': ['optional']}, set())
    assert gate.compare_archive(before, after, {}, {'optional'})
    assert not gate.compare_archive(before, after, {'liboptional.so.1': ['optional']}, {'optional'})


def write_manifest(directory, name, version, members):
    directory.mkdir(parents=True, exist_ok=True)
    lines = [f'PACKAGE NAME: {name}-{version}', f'PACKAGE VERSION: {version}', 'PACKAGE RELEASE: 1',
             'UNCOMPRESSED SIZE: 1K (1024 bytes)', 'BUILD DATE: 2026-10-13T00:00:00Z', 'BUILD SYSTEM: fixture',
             'DESCRIPTION:', f'{name}: a fixture package: with a colon', 'FILE LIST:', 'usr/', 'usr/lib/']
    lines += [member + (' sha256:' + '0' * 64 if not member.endswith(('.so', '.so.1')) else '') for member in members]
    (directory / f'{name}-{version}').write_text('\n'.join(lines) + '\n')


def test_installed_manifests_supply_the_providers_the_reference_never_built(gate, tmp_path):
    installed = tmp_path / 'packages'
    write_manifest(installed, 'libnew', '1.0', ['usr/lib/libnew.so', 'usr/lib/libnew.so.1', 'usr/lib/libnew.so.1.0.0',
                                                 'usr/include/new.h', 'usr/lib/pkgconfig/new.pc'])
    write_manifest(installed, 'tool', '2', ['usr/bin/tool', 'usr/lib32/libtool32.so.4', 'usr/share/doc/tool/readme'])
    providers, manifests = gate.installed_provider_map(installed)
    assert manifests == 2
    assert providers == {'libnew.so': ['libnew'], 'libnew.so.1': ['libnew'], 'libnew.so.1.0.0': ['libnew'],
                         'libtool32.so.4': ['tool']}
    assert gate.installed_provider_map(tmp_path / 'absent') == ({}, 0)
    before, after = snapshots()
    after['needed'] = ['libc.so.6', 'libnew.so.1']
    merged = gate.merge_providers({}, providers)
    assert not gate.compare_archive(before, after, merged, {'libnew'})
    assert gate.compare_archive(before, after, merged, set()) == [
        'ARCHIVE gained undeclared NEEDED libnew.so.1; providers: libnew']
    assert gate.compare_archive(before, after, {}, {'libnew'}) == [
        'ARCHIVE gained undeclared NEEDED libnew.so.1; providers: unknown']


def test_merge_providers_keeps_every_provider_once(gate):
    merged = gate.merge_providers({'liba.so.1': ['a']}, {'liba.so.1': ['a', 'b'], 'libc.so.1': ['c']})
    assert merged == {'liba.so.1': ['a', 'b'], 'libc.so.1': ['c']}


def test_a_manifest_without_its_identity_or_file_list_fails_closed(gate, tmp_path):
    installed = tmp_path / 'packages'
    installed.mkdir()
    (installed / 'odd-1').write_text('PACKAGE NAME: odd\nFILE LIST:\nusr/lib/libodd.so.1\n')
    with pytest.raises(ValueError, match='identity'):
        gate.installed_provider_map(installed)
    (installed / 'odd-1').write_text('PACKAGE NAME: odd-1\nPACKAGE VERSION: 1\nusr/lib/libodd.so.1\n')
    with pytest.raises(ValueError, match='FILE LIST'):
        gate.installed_provider_map(installed)


def test_the_archive_check_reads_the_installed_set_for_a_declared_provider(gate, tmp_path):
    index, recipe = reference_with_sample(gate, tmp_path, ['usr/bin/sample'])
    row = json.loads(index.read_text())
    row['packages']['sample']['needed'] = []
    index.write_text(json.dumps(row))
    recipe.write_text(recipe.read_text() + 'dependencies:\n  build:\n  - glibc\n')
    archive = tmp_path / 'sample-1-2.igos.tar.gz'
    make_archive(archive, [('usr/bin/sample', Path('/usr/bin/true').read_bytes())])
    needed = gate.archive_snapshot(archive)['needed']
    assert 'libc.so.6' in needed
    empty = tmp_path / 'empty'
    empty.mkdir()
    allowlist = tmp_path / 'allow.txt'
    allowlist.write_text('')
    arguments = ['check', '--signal', 'archive', '--package', 'sample', '--recipe', str(recipe), '--index', str(index),
                 '--allowlist', str(allowlist), '--archive', str(archive)]
    code, output = run_gate(*arguments, '--installed', str(empty))
    assert code == 1, output
    assert 'RED sample: ARCHIVE gained undeclared NEEDED libc.so.6; providers: unknown' in output
    assert '+ installed set ' + str(empty) + ' (0 manifests)' in output
    installed = tmp_path / 'packages'
    write_manifest(installed, 'glibc', '2.42', ['usr/lib/libc.so.6'] + [f'usr/lib/lib{name}.so.1' for name in needed if name != 'libc.so.6'])
    for name in needed:
        write_manifest(installed, name.split('.so')[0].removeprefix('lib') or 'ld', '1', [f'usr/lib/{name}'])
    recipe.write_text(recipe.read_text() + ''.join(f'  - {name.split(".so")[0].removeprefix("lib") or "ld"}\n' for name in needed))
    code, output = run_gate(*arguments, '--installed', str(installed))
    assert code == 0, output
    assert 'GREEN sample: archive; 0 findings, 0 allowlisted' in output
    assert f'PROVIDERS sample: reference lineage fixture (1 packages) + installed set {installed} ({len(needed) + 1} manifests)' in output


def test_member_changes_need_a_version_change_not_a_release_change(gate):
    before, after = snapshots()
    for members in [[], ['usr/bin/sample', 'usr/bin/gui']]:
        after['members'] = members
        assert gate.compare_archive(before, after, {}, set())
        after['version'] = '2'
        assert not gate.compare_archive(before, after, {}, set())
        after['version'] = '1'


def make_archive(path, members, package='sample'):
    with tarfile.open(path, 'w:gz') as tf:
        data = f'pkgname={package}\npkgver=1\npkgrel=2\n'.encode()
        info = tarfile.TarInfo('./.PKGINFO'); info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
        for name, data in members:
            info = tarfile.TarInfo(name); info.size = len(data)
            tf.addfile(info, io.BytesIO(data))


def test_native_tier_suffix_record_index_and_refusal(gate, tmp_path):
    name = 'gst-plugins-base'
    recipe = tmp_path / 'package.yml'
    recipe.write_text(f"name: {name}\nversion: '1'\nrelease: 2\ndescription: sample\nlicense: MIT\nbuild_style: custom\nsource: []\n")
    archives = tmp_path / 'archives'; archives.mkdir()
    archive = archives / f'{name}-1-2.igos.tar.gz'
    make_archive(archive, [('usr/bin/sample', b'script')], package=name)
    logs = tmp_path / 'logs'; logs.mkdir()
    log = logs / f'{name}-20260101-000000.log'
    log.write_text('checking for optional.h... yes\n')
    records = tmp_path / 'records'; records.mkdir()
    (records / f'{name}.tsv').write_text(
        f'transcript\t{name}\t{log}\t{recipe}\narchive\t{name}\t{archive}\t{recipe}\n')
    candidate = tmp_path / 'candidate.json'
    assert gate.record_index(records, Path('/'), candidate, 'fixture') == 0
    index = gate.load_index(candidate)
    assert set(index['packages'][name]['logs']) == {'python'}
    command = [sys.executable, '-I', str(GATE), 'check', '--signal', 'both',
               '--package', name, '--recipe', str(recipe), '--log', str(log),
               '--archive', str(archive), '--index', str(candidate)]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    log.write_text('checking for optional.h... no\n')
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 1, result.stdout + result.stderr
    assert 'yes -> no' in result.stdout
    assert f'RED {name}: transcript' in result.stdout
    assert gate.generate_index(archives, logs, tmp_path / 'bulk.json', 1, 'fixture') == 0
    assert set(gate.load_index(tmp_path / 'bulk.json')['packages'][name]['logs']) == {'python'}
    empty = tmp_path / 'empty'; empty.mkdir()
    selections = tmp_path / 'selections.json'
    selections.write_text(json.dumps([dict(package=name, log=log.name,
        sha256=hashlib.sha256(log.read_bytes()).hexdigest(), reason='reviewed native log')]))
    supplemental = tmp_path / 'supplemental.json'
    assert gate.generate_index(archives, empty, supplemental, 1, 'fixture', logs, selections) == 0
    assert set(gate.load_index(supplemental)['packages'][name]['logs']) == {'python'}


@pytest.mark.parametrize('name', ['sample', 'sample-base', 'sample-ch8',
                                 'sample-ch10', 'sample-core-extra'])
def test_log_identity_uses_known_package_names(gate, name):
    stamp = '20260101-000000'
    assert gate.log_identity(Path(f'{name}-{stamp}.log'), {name}) == (name, 'python', stamp)
    for phase in ('base', 'ch8', 'ch10', 'core-extra'):
        assert gate.log_identity(Path(f'{name}-{phase}-{stamp}.log'), {name}) == (name, phase, stamp)


def test_log_identity_refuses_ambiguous_or_foreign_packages(gate):
    path = Path('sample-base-20260101-000000.log')
    with pytest.raises(ValueError, match='ambiguous'):
        gate.log_identity(path, {'sample', 'sample-base'})
    with pytest.raises(ValueError, match='does not match'):
        gate.log_identity(path, {'different'})


def test_archive_reads_real_elf_and_members_without_extracting(gate, tmp_path):
    archive = tmp_path / 'sample.tar.gz'
    make_archive(archive, [('usr/bin/sample', Path('/usr/bin/true').read_bytes()),
                           ('usr/share/doc/readme', b'example')])
    result = gate.archive_snapshot(archive)
    assert result['name'] == 'sample'
    assert result['version'] == '1'
    assert result['release'] == '2'
    assert result['needed']
    assert result['members'] == ['usr/bin/sample']
    assert result['archive_sha256'] == hashlib.sha256(archive.read_bytes()).hexdigest()
    assert not (tmp_path / 'usr').exists()


def test_archive_refuses_malformed_elf_and_unsafe_member(gate, tmp_path):
    archive = tmp_path / 'sample.tar.gz'
    for members in [[('usr/bin/sample', b'\x7fELFbroken')], [('../outside', b'bad')]]:
        make_archive(archive, members)
        with pytest.raises(ValueError):
            gate.archive_snapshot(archive)


def test_index_pin_refuses_changed_bytes(gate, tmp_path):
    index = tmp_path / 'reference.json'; pin = tmp_path / 'reference.sha256'
    index.write_text('{}\n'); pin.write_text('0' * 64 + '\n')
    with pytest.raises(ValueError, match='hash'):
        gate.load_index(index, pin)


def test_missing_reference_or_log_is_not_green(tmp_path):
    result = subprocess.run([sys.executable, '-I', str(GATE), 'check',
                             '--signal', 'transcript', '--package', 'sample',
                             '--recipe', str(tmp_path / 'package.yml'),
                             '--log', str(tmp_path / 'absent')], capture_output=True, text=True)
    assert result.returncode != 0
    assert 'ERROR' in result.stdout + result.stderr


def test_interleaving_stops_pair_attribution(gate):
    answers, coverage = gate.read_transcript('checking for stable... yes\nchecking for a... checking for b... yes\nchecking for later... no')
    assert answers == {'for stable': ['yes']}
    assert coverage == {'kind': 'interleaved-configure-output', 'line': 2}
    findings, _ = gate.compare_transcript('sample', {'for x': ['yes', 'no']},
                                          {'for x': ['no', 'yes']}, [])
    assert not findings


def test_exact_unreadable_allowance_keeps_other_members_enforced(gate):
    record = {'unreadable_members': [{'member': 'usr/lib/test/bad', 'error': 'invalid ELF'}]}
    entries = [('sample', 'archive-unreadable', 'usr/lib/test/bad', 'unreadable', 'test fixture')]
    assert gate.archive_coverage('sample', record, entries)[1]
    assert gate.archive_coverage('different', record, entries)[0]
    record['unreadable_members'].append({'member': 'usr/bin/sample', 'error': 'invalid ELF'})
    assert len(gate.archive_coverage('sample', record, entries)[0]) == 1


def test_fresh_record_candidate_is_usable_and_does_not_edit_reference(gate, tmp_path):
    recipe = tmp_path / 'package.yml'
    recipe.write_text("name: sample\nversion: '1'\nrelease: 2\ndescription: sample\nlicense: MIT\nbuild_style: custom\nsource: []\n")
    archive = tmp_path / 'sample-1-2.igos.tar.gz'
    make_archive(archive, [('usr/bin/sample', Path('/usr/bin/true').read_bytes())])
    log = tmp_path / 'sample-ch8-20260101-000000.log'
    log.write_text('checking for a... yes\n')
    records = tmp_path / 'records'; records.mkdir()
    record = records / 'sample.tsv'
    record.write_text(f'transcript\tsample\t{log}\t{recipe}\narchive\tsample\t{archive}\t{recipe}\n')
    candidate = tmp_path / 'candidate.json'
    assert gate.record_index(records, Path('/'), candidate, 'fixture') == 0
    index = gate.load_index(candidate)
    assert index['packages']['sample']['logs']['ch8']['sha256'] == hashlib.sha256(log.read_bytes()).hexdigest()
    result = subprocess.run([sys.executable, '-I', str(GATE), 'check', '--signal', 'both',
                             '--package', 'sample', '--recipe', str(recipe), '--log', str(log),
                             '--archive', str(archive), '--index', str(candidate)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    log.write_text('checking for a... no\n')
    result = subprocess.run([sys.executable, '-I', str(GATE), 'check', '--signal', 'transcript',
                             '--package', 'sample', '--recipe', str(recipe), '--log', str(log),
                             '--index', str(candidate)], capture_output=True, text=True)
    assert result.returncode == 1, result.stdout + result.stderr
    assert 'yes -> no' in result.stdout
    log.write_text('checking for a... yes\nchecking for x... checking for y... no\nchecking for a... no\n')
    both = [sys.executable, '-I', str(GATE), 'check', '--signal', 'both',
            '--package', 'sample', '--recipe', str(recipe), '--log', str(log),
            '--archive', str(archive), '--index', str(candidate)]
    result = subprocess.run(both, capture_output=True, text=True)
    assert result.returncode == 1, result.stdout + result.stderr
    assert 'interleaved configure output' in result.stdout
    assert 'GREEN sample: archive' in result.stdout
    assert 'yes -> no' not in result.stdout  # after the boundary, no pair is invented
    allow = tmp_path / 'reviewed-allowlist'
    allow.write_text('sample\ttranscript: archive-only\tparallel fixture; archive remains the verdict\n')
    result = subprocess.run(both + ['--allowlist', str(allow)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'TRANSCRIPT archive-only' in result.stdout
    make_archive(archive, [('usr/bin/sample', Path('/usr/bin/true').read_bytes()), ('usr/bin/extra', b'script')])
    result = subprocess.run(both + ['--allowlist', str(allow)], capture_output=True, text=True)
    assert result.returncode == 1
    assert 'RED sample: archive' in result.stdout
    make_archive(archive, [('usr/bin/sample', Path('/usr/bin/true').read_bytes())])
    helper_root = tmp_path / 'helper-root'
    helper_recipe = helper_root / 'packages/core/sample'
    helper_recipe.mkdir(parents=True)
    (helper_recipe / 'package.yml').write_bytes(recipe.read_bytes())
    (helper_root / 'scripts').mkdir()
    (helper_root / 'scripts/check-configure-drift.py').symlink_to(GATE)
    source = (ROOT / 'scripts/pkg-functions.sh').read_text()
    helper = re.search(r'^pkg_configure_drift\(\) \{\n.*?^\}', source, re.M | re.S).group()
    env = {**os.environ, 'PKG_TEMPLATE_DIR': str(helper_recipe),
           'IGOS_CONFIGURE_DRIFT_MODE': 'enforce', 'IGOS_CONFIGURE_DRIFT_INDEX': str(candidate)}
    log.write_text('checking for a... yes\n')
    shell = helper + '\npkg_configure_drift "$1" sample "$2"\n'
    result = subprocess.run(['/usr/bin/bash', '-c', shell, '--', 'transcript', str(log)],
                            env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    result = subprocess.run(['/usr/bin/bash', '-c', shell, '--', 'archive', str(archive)],
                            env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    log.write_text('checking for a... no\n')
    result = subprocess.run(['/usr/bin/bash', '-c', shell, '--', 'transcript', str(log)],
                            env=env, capture_output=True, text=True)
    assert result.returncode == 1, result.stdout + result.stderr
    log.unlink()
    result = subprocess.run([sys.executable, '-I', str(GATE), 'check', '--signal', 'transcript',
                             '--package', 'sample', '--recipe', str(recipe), '--log', str(log),
                             '--index', str(candidate)], capture_output=True, text=True)
    assert result.returncode == 2


def test_the_helper_writes_no_parser_cache_into_the_tree(gate, tmp_path):
    # The chroot entry point sets PYTHONDONTWRITEBYTECODE=1 (3.0-F26), which the
    # helper's python3 -I ignores; the gate loads the builder's parser from its
    # own resolved root, so the gate is copied (a symlink resolves to this
    # checkout) and only -B keeps igos-build/__pycache__ out of that root.
    index, recipe = reference_with_sample(gate, tmp_path, ['usr/bin/sample'])
    log = tmp_path / 'sample-ch8-20260101-000000.log'
    log.write_text('checking for a... yes\n')
    data = json.loads(index.read_text())
    data['packages']['sample']['logs']['ch8'] = gate.transcript_snapshot(log)
    index.write_text(json.dumps(data))
    root = tmp_path / 'copied-root'
    template = root / 'packages/core/sample'
    template.mkdir(parents=True)
    (template / 'package.yml').write_bytes(recipe.read_bytes())
    for path in ('scripts/check-configure-drift.py', 'igos-build/parser.py'):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes((ROOT / path).read_bytes())
    (root / 'config').mkdir()
    (root / 'config/configure-drift-allowlist.txt').write_text('')
    source = (ROOT / 'scripts/pkg-functions.sh').read_text()
    helper = re.search(r'^pkg_configure_drift\(\) \{\n.*?^\}', source, re.M | re.S).group()
    env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PKG_TEMPLATE_DIR': str(template),
           'IGOS_CONFIGURE_DRIFT_MODE': 'enforce', 'IGOS_CONFIGURE_DRIFT_INDEX': str(index)}
    cache = root / 'igos-build/__pycache__'
    result = subprocess.run(['/usr/bin/bash', '-c', helper + '\npkg_configure_drift transcript sample "$1"\n',
                             '--', str(log)], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'GREEN sample: transcript; 0 findings, 0 allowlisted' in result.stdout
    assert not cache.exists(), sorted(os.listdir(cache))
    # Without -B the same gate writes the cache there, so the check above can fail.
    result = subprocess.run([sys.executable, '-I', str(root / 'scripts/check-configure-drift.py'), 'check',
                             '--signal', 'transcript', '--package', 'sample', '--recipe', str(template / 'package.yml'),
                             '--log', str(log), '--index', str(index)], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert cache.is_dir()


def test_incomplete_records_cannot_make_a_candidate(gate, tmp_path):
    records = tmp_path / 'records'; records.mkdir()
    log = tmp_path / 'sample-ch8-20260101-000000.log'; log.write_text('checking for a... yes\n')
    recipe = tmp_path / 'package.yml'; recipe.write_text('name: sample\n')
    (records / 'sample.tsv').write_text(f'transcript\tsample\t{log}\t{recipe}\n')
    with pytest.raises(ValueError, match='incomplete'):
        gate.record_index(records, Path('/'), tmp_path / 'candidate.json', 'fixture')
    assert not (tmp_path / 'candidate.json').exists()


def test_supplemental_reference_needs_reviewed_identity_and_hash(gate, tmp_path):
    archives = tmp_path / 'archives'; archives.mkdir()
    make_archive(archives / 'sample-1.igos.tar.gz', [('usr/bin/sample', b'script')])
    logs = tmp_path / 'lineage'; logs.mkdir()
    later = tmp_path / 'later'; later.mkdir()
    log = later / 'sample-20260102-000000.log'; log.write_text('checking for a... no\n')
    selections = tmp_path / 'selections.json'
    digest = hashlib.sha256(log.read_bytes()).hexdigest()
    selections.write_text(json.dumps([dict(package='sample', log=log.name, sha256=digest, reason='added after the from-scratch')]))
    candidate = tmp_path / 'candidate.json'
    with pytest.raises(ValueError, match='requires --supplemental-logs'):
        gate.generate_index(archives, logs, candidate, 1, 'fixture', supplemental_references=selections)
    assert gate.generate_index(archives, logs, candidate, 1, 'fixture', later, selections) == 0
    data = gate.load_index(candidate)
    assert data['packages']['sample']['logs']['python']['reference_reason'] == 'added after the from-scratch'
    log.write_text('changed')
    with pytest.raises(ValueError, match='hash mismatch'):
        gate.generate_index(archives, logs, candidate, 1, 'fixture', later, selections)


def test_a_new_internal_library_is_supplied_by_the_same_archive(gate):
    before, after = snapshots()
    after['version'] = '2'
    after['needed'] = ['libc.so.6', 'libinternal.so.2']
    after['provides'] = ['libinternal.so.2']
    assert not gate.compare_archive(before, after, {}, set())


def test_staged_identity_and_member_count_are_checked(gate, tmp_path):
    archive = tmp_path / 'sample.tar.gz'
    make_archive(archive, [('usr/bin/sample', b'script')])
    row = gate.archive_snapshot(archive)
    row['logs'] = {}
    path = tmp_path / 'reference.json'
    data = dict(schema=2, lineage_id='fixture', member_count=1, packages={'sample': row})
    path.write_text(json.dumps(data))
    assert gate.load_index(path)['member_count'] == 1
    data['member_count'] = 2
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='member count'):
        gate.load_index(path)
    data['member_count'] = 1
    data['lineage_id'] = ''
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='lineage identity'):
        gate.load_index(path)


def test_a_question_containing_checking_twice_is_not_interleaved(gate):
    answers, coverage = gate.read_transcript('checking for compiler option needed when checking for declarations... none\nchecking use login and su access checking if PAM not used... no\n')
    assert coverage is None
    assert answers == {'use login and su access checking if PAM not used': ['no']}


def reference_without_sample(gate, tmp_path, lineage='fixture'):
    archive = tmp_path / 'other.tar.gz'
    make_archive(archive, [('usr/bin/other', b'script')])
    row = gate.archive_snapshot(archive)
    row['name'], row['logs'] = 'other', {}
    index = tmp_path / 'reference.json'
    index.write_text(json.dumps(dict(schema=2, lineage_id=lineage, member_count=1, packages={'other': row})))
    recipe = tmp_path / 'package.yml'
    recipe.write_text("name: sample\nversion: '1'\nrelease: 2\ndescription: sample\nlicense: MIT\nbuild_style: custom\nsource: []\n")
    log = tmp_path / 'sample-20260101-000000.log'
    log.write_text('checking for optional.h... yes\n')
    return index, recipe, log


def run_gate(*arguments):
    result = subprocess.run([sys.executable, '-I', str(GATE), *arguments], capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def test_new_package_allowance_is_exact_and_lineage_bound(gate, tmp_path):
    path = tmp_path / 'allowlist'
    path.write_text('sample\tnew-package: fixture\tadded after the lineage\n')
    assert gate.load_allowlist(path) == [('sample', 'new-package', 'fixture', 'absent', 'added after the lineage')]
    for body in ['samp*\tnew-package: fixture\treason\n', 'sample\tnew-package: \treason\n']:
        path.write_text(body)
        with pytest.raises(ValueError):
            gate.load_allowlist(path)


def test_a_package_absent_from_the_reference_fails_closed_unless_named(gate, tmp_path):
    index, recipe, log = reference_without_sample(gate, tmp_path)
    allowlist = tmp_path / 'allowlist'
    check = ('check', '--signal', 'both', '--package', 'sample', '--recipe', str(recipe),
             '--log', str(log), '--index', str(index), '--allowlist', str(allowlist))
    for body in ['# nothing named\n', 'sample\tnew-package: elsewhere\tanother lineage\n']:
        allowlist.write_text(body)
        code, output = run_gate(*check)
        assert code == 2 and 'missing reference package: sample' in output
    allowlist.write_text('sample\tnew-package: fixture\tadded after the lineage\n')
    code, output = run_gate(*check)
    assert code == 0
    assert 'ALLOW sample: TRANSCRIPT new package absent from reference lineage fixture; added after the lineage' in output
    assert 'ALLOW sample: ARCHIVE new package absent from reference lineage fixture' in output
    assert 'GREEN sample: both; 0 findings, 2 allowlisted' in output
    code, output = run_gate(*check[:2], 'transcript', *check[3:])
    assert code == 0 and output.count('ALLOW sample') == 1
    assert 'GREEN sample: transcript; 0 findings, 1 allowlisted' in output


def test_validate_refuses_a_stale_new_package_allowance(gate, tmp_path):
    index, recipe, log = reference_without_sample(gate, tmp_path)
    allowlist = tmp_path / 'allowlist'
    validate = ('validate', '--index', str(index), '--allowlist', str(allowlist))
    for body, fragment in [('other\tnew-package: fixture\tbut the reference carries it\n', 'the reference carries it'),
                           ('sample\tnew-package: elsewhere\twrong lineage\n', 'is not the staged reference fixture')]:
        allowlist.write_text(body)
        code, output = run_gate(*validate)
        assert code == 2 and 'stale new-package allowance' in output and fragment in output
    allowlist.write_text('sample\tnew-package: fixture\tadded after the lineage\n')
    code, output = run_gate(*validate)
    assert code == 0
    assert 'ALLOW new package sample: absent from lineage fixture; added after the lineage' in output
    assert 'VALID reference lineage fixture' in output


def test_archive_member_allowance_is_exact(gate, tmp_path):
    path = tmp_path / 'allowlist'
    path.write_text('sample\tarchive-member: added usr/bin/sample\tr2 ships the command\n'
                    'sample\tarchive-member: removed usr/sbin/old\tr2 drops the setuid helper\n')
    assert gate.load_allowlist(path) == [('sample', 'archive-member', 'usr/bin/sample', 'added', 'r2 ships the command'),
                                         ('sample', 'archive-member', 'usr/sbin/old', 'removed', 'r2 drops the setuid helper')]
    for body in ['samp*\tarchive-member: added usr/bin/sample\treason\n',         # a glob package
                 'sample\tarchive-member: changed usr/bin/sample\treason\n',      # not a direction
                 'sample\tarchive-member: added usr/bin/*\treason\n',             # a glob member
                 'sample\tarchive-member: added etc/sample.conf\treason\n',       # not a shipped member
                 'sample\tarchive-member: added ./usr/bin/sample\treason\n',      # not the normalized path
                 'sample\tarchive-member: added usr/bin/../bin/sample\treason\n',
                 'sample\tarchive-member: added\treason\n']:
        path.write_text(body)
        with pytest.raises(ValueError):
            gate.load_allowlist(path)


def test_member_waivers_name_one_member_in_one_direction(gate):
    before, after = snapshots()
    after['members'] = ['usr/bin/gui', 'usr/bin/sample', 'usr/sbin/tool']
    findings = gate.compare_archive(before, after, {}, set())
    assert len(findings) == 2
    entries = [('sample', 'archive-member', 'usr/bin/gui', 'added', 'r2 ships the gui')]
    remaining, allowed = gate.member_waivers('sample', findings, entries)
    assert remaining == ['ARCHIVE added member at unchanged version: usr/sbin/tool']
    assert allowed == ['ARCHIVE added member at unchanged version: usr/bin/gui; allowlisted: r2 ships the gui']
    assert gate.member_waivers('other', findings, entries) == (findings, [])
    wrong_direction = [('sample', 'archive-member', 'usr/bin/gui', 'removed', 'wrong direction')]
    assert gate.member_waivers('sample', findings, wrong_direction) == (findings, [])
    after['members'] = []
    removal = gate.compare_archive(before, after, {}, set())
    assert removal == ['ARCHIVE removed member at unchanged version: usr/bin/sample']
    dropped = [('sample', 'archive-member', 'usr/bin/sample', 'removed', 'r2 drops it')]
    assert gate.member_waivers('sample', removal, dropped) == ([], [removal[0] + '; allowlisted: r2 drops it'])
    after['needed'] = ['libc.so.6', 'liboptional.so.1']
    gained = gate.compare_archive(before, after, {}, set())
    assert gate.member_waivers('sample', gained, dropped)[0] == [item for item in gained if 'NEEDED' in item]


def reference_with_sample(gate, tmp_path, members, lineage='fixture'):
    archive = tmp_path / 'lineage-sample.tar.gz'
    make_archive(archive, [(member, b'script') for member in members])
    row = gate.archive_snapshot(archive)
    row['release'], row['logs'] = '1', {}
    index = tmp_path / 'reference.json'
    index.write_text(json.dumps(dict(schema=2, lineage_id=lineage, member_count=1, packages={'sample': row})))
    recipe = tmp_path / 'package.yml'
    recipe.write_text("name: sample\nversion: '1'\nrelease: 2\ndescription: sample\nlicense: MIT\nbuild_style: custom\nsource: []\n")
    return index, recipe


def test_an_intended_member_change_needs_its_exact_allowance(gate, tmp_path):
    index, recipe = reference_with_sample(gate, tmp_path, ['usr/bin/sample', 'usr/bin/old'])
    archive = tmp_path / 'sample-1-2.igos.tar.gz'
    make_archive(archive, [('usr/bin/sample', b'script'), ('usr/bin/new', b'script')])
    allowlist = tmp_path / 'allowlist'
    check = ('check', '--signal', 'archive', '--package', 'sample', '--recipe', str(recipe),
             '--archive', str(archive), '--index', str(index), '--allowlist', str(allowlist))
    allowlist.write_text('# nothing named\n')
    code, output = run_gate(*check)
    assert code == 1, output
    assert 'RED sample: ARCHIVE added member at unchanged version: usr/bin/new' in output
    assert 'RED sample: ARCHIVE removed member at unchanged version: usr/bin/old' in output
    allowlist.write_text('sample\tarchive-member: added usr/bin/new\tr2 ships the new command\n')
    code, output = run_gate(*check)
    assert code == 1, output
    assert 'ALLOW sample: ARCHIVE added member at unchanged version: usr/bin/new; allowlisted: r2 ships the new command' in output
    assert 'RED sample: ARCHIVE removed member at unchanged version: usr/bin/old' in output
    allowlist.write_text('sample\tarchive-member: added usr/bin/new\tr2 ships the new command\n'
                         'sample\tarchive-member: removed usr/bin/old\tr2 drops the old command\n')
    code, output = run_gate(*check)
    assert code == 0, output
    assert 'GREEN sample: archive; 0 findings, 2 allowlisted' in output
    validate = ('validate', '--index', str(index), '--allowlist', str(allowlist))
    code, output = run_gate(*validate)
    assert code == 0, output
    assert 'ALLOW sample: ARCHIVE added member usr/bin/new against reference lineage fixture; r2 ships the new command' in output
    assert 'ALLOW sample: ARCHIVE removed member usr/bin/old against reference lineage fixture; r2 drops the old command' in output
    for body, fragment in [('sample\tarchive-member: added usr/bin/sample\treason\n', 'already carries usr/bin/sample'),
                           ('sample\tarchive-member: removed usr/bin/new\treason\n', 'does not carry usr/bin/new'),
                           ('other\tarchive-member: added usr/bin/x\treason\n', 'does not carry the package')]:
        allowlist.write_text(body)
        code, output = run_gate(*validate)
        assert code == 2 and 'stale archive-member allowance' in output and fragment in output


def test_no_detection_answers_fails_closed_unless_archive_only_waived(gate, tmp_path):
    recipe = tmp_path / 'package.yml'
    recipe.write_text("name: sample\nversion: '1'\nrelease: 2\ndescription: sample\nlicense: MIT\nbuild_style: custom\nsource: []\n")
    archive = tmp_path / 'sample-1-2.igos.tar.gz'
    make_archive(archive, [('usr/bin/sample', Path('/usr/bin/true').read_bytes())])
    log = tmp_path / 'sample-ch8-20260101-000000.log'
    log.write_text('Found theme: /boot/grub/themes/sample/theme.txt\n')
    records = tmp_path / 'records'; records.mkdir()
    (records / 'sample.tsv').write_text(f'transcript\tsample\t{log}\t{recipe}\narchive\tsample\t{archive}\t{recipe}\n')
    candidate = tmp_path / 'candidate.json'
    assert gate.record_index(records, Path('/'), candidate, 'fixture') == 0
    assert gate.load_index(candidate)['packages']['sample']['logs']['ch8']['answers']
    log.write_text('installed the theme files; the menu is generated later\n')  # no detection answer at all
    check = [sys.executable, '-I', str(GATE), 'check', '--signal', 'transcript',
             '--package', 'sample', '--recipe', str(recipe), '--log', str(log), '--index', str(candidate)]
    result = subprocess.run(check, capture_output=True, text=True)
    assert result.returncode == 2, result.stdout + result.stderr  # fails closed: nothing to compare is not green
    assert 'no detection answers' in result.stdout
    allow = tmp_path / 'reviewed-allowlist'
    allow.write_text('sample\ttranscript: archive-only\tthe build no longer runs the step whose output read as probes; the archive is the verdict\n')
    result = subprocess.run(check + ['--allowlist', str(allow)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'TRANSCRIPT archive-only' in result.stdout and 'no detection answers' in result.stdout
    log.write_text('checking for a... no\n')  # an answer present again: the waiver does not hide a flip-free compare, nor is it needed
    result = subprocess.run(check, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
