# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Directory modes as seen on disk after an archive transaction."""

import io
import os
import stat
import tarfile

import pytest

from pkm import cli, rootpaths
from pkm.database import PackageDB
from pkm.installer import PackageInstaller
from pkm.remover import PackageRemover


def _archive(base, name, directories, version="1.0", files=()):
    path = base / f"{name}-{version}.igos.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        def regular(rel, data):
            info = tarfile.TarInfo("./" + rel)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))

        regular(".PKGINFO", f"pkgname={name}\npkgver={version}\npkgrel=1\n".encode())
        # A parent need not precede the file which first needs it.
        for rel in files:
            regular(rel, name.encode())
        for rel, mode in directories:
            info = tarfile.TarInfo("./" + rel)
            info.type = tarfile.DIRTYPE
            info.mode = mode
            archive.addfile(info)
    return path


def _mode(path):
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture
def machine(tmp_path):
    root = tmp_path / "target"
    root.mkdir()
    db = PackageDB(rootpaths.db_path(root), root=root)
    mask = os.umask(0o022)
    try:
        yield root, PackageInstaller(db, root)
    finally:
        os.umask(mask)
        db.close()


def _install(installer, name, directories, files=()):
    archive = _archive(installer.root.parent, name, directories, files=files)
    ok, message = installer.install(name, archive_path=str(archive))
    assert ok, message


def test_the_folder_is_private_before_its_first_file(machine, monkeypatch):
    root, installer = machine
    original = tarfile.TarFile.makefile
    seen = []

    def observe(self, member, target):
        if os.fspath(target) == str(root / "root/profile"):
            seen.append(_mode(root / "root"))
        return original(self, member, target)

    monkeypatch.setattr(tarfile.TarFile, "makefile", observe)
    _install(installer, "skeleton", [(".", 0o700), ("root", 0o750)], ["root/profile"])
    assert seen == [0o750]
    assert _mode(root / "root") == 0o750


def test_special_bits_and_repeated_names_do_not_add_write_access(machine):
    root, installer = machine
    os.umask(0)
    _install(installer, "service", [
        ("opt/team", 0o2770), ("opt/./team", 0o755),
        ("opt/spool", 0o1770), ("opt/build", 0o775),
        ("opt/locked", 0o4700), ("opt/public", 0o777),
    ])
    for path, mode in [("team", 0o2750), ("spool", 0o1750), ("build", 0o755),
                       ("locked", 0o700), ("public", 0o755)]:
        assert _mode(root / "opt" / path) == mode


def test_only_the_deployed_directory_is_changed(machine):
    root, installer = machine
    (root / "usr/lib").mkdir(parents=True)
    (root / "lib").symlink_to("usr/lib")
    (root / "here").mkdir()
    (root / "alias").symlink_to("here")
    before = _mode(root)
    _install(installer, "layout", [
        (".", 0o700), ("lib", 0o700), ("lib/sub", 0o710), ("alias", 0o700),
    ])
    assert _mode(root) == before
    assert _mode(root / "usr/lib") == _mode(root / "here") == 0o755
    assert _mode(root / "usr/lib/sub") == 0o710


@pytest.mark.parametrize("original", [0o700, 0o750, 0o751, 0o775, 0o1777, 0o2755])
def test_a_changed_mode_belongs_to_the_machine(machine, original):
    root, installer = machine
    _install(installer, "tools", [("shared", 0o755)])
    (root / "shared").chmod(original)
    _install(installer, "service", [("shared", 0o710)])
    assert _mode(root / "shared") == original


@pytest.mark.parametrize("raises", [True, False])
def test_an_unapplied_mode_stops_before_the_payload(machine, monkeypatch, raises):
    root, installer = machine
    original = os.fchmod

    def refuse(fd, mode):
        if os.readlink(f"/proc/self/fd/{fd}") == str(root / "private"):
            if raises:
                raise PermissionError("mode refused")
            return
        return original(fd, mode)

    monkeypatch.setattr(os, "fchmod", refuse)
    archive = _archive(root.parent, "sample", [("private", 0o2750)],
                       files=["private/payload"])
    ok, message = installer.install("sample", archive_path=str(archive))
    assert not ok and "/private" in message, message
    assert not (root / "private/payload").exists()
    assert installer.db.get_installed("sample")["degraded"]


def test_the_archive_cannot_open_a_folder_the_creation_mask_keeps_private(machine):
    root, installer = machine
    os.umask(0o077)
    _install(installer, "private", [("opt/local", 0o775), ("opt/data", 0o2750)])
    assert _mode(root / "opt/local") == 0o700
    assert _mode(root / "opt/data") == 0o2700


def test_an_in_root_parent_link_keeps_its_target_mode(machine):
    root, installer = machine
    (root / "real").mkdir()
    (root / "alias").symlink_to("real")
    _install(installer, "sample", [("alias", 0o700), ("alias/state", 0o710)])
    assert (root / "alias").is_symlink()
    assert _mode(root / "real") == 0o755
    assert _mode(root / "real/state") == 0o710


@pytest.mark.parametrize("reverse", [False, True])
def test_shared_directories_keep_the_restrictions_in_either_order(machine, reverse):
    root, installer = machine
    man = [f"usr/share/man/man{n}" for n in (1, 5, 7)]
    first = [("root", 0o750), ("var/tmp", 0o1777)] + [(p, 0o775) for p in man]
    second = [(p, 0o755) for p, _ in first]
    packages = [("skeleton", first), ("tools", second)]
    if reverse:
        packages.reverse()
    for name, folders in packages:
        _install(installer, name, folders)
    assert _mode(root / "root") == 0o750
    assert _mode(root / "var/tmp") == 0o1755
    assert all(_mode(root / p) == 0o755 for p in man)
    ok, message = PackageRemover(installer.db, root).remove("skeleton")
    assert ok, message
    assert _mode(root / "root") == 0o750
    assert _mode(root / "var/tmp") == 0o1755


def test_an_upgrade_uses_the_previous_builds_record(machine):
    root, installer = machine
    db = installer.db
    folders = [("root", 0o755), ("opt/kept", 0o755)]
    _install(installer, "example", folders, ["root/profile"])
    (root / "opt/kept").chmod(0o700)
    (root / "opt/kept/local").write_text("local data")
    upgrade = _archive(root.parent, "example", [("root", 0o750), ("opt/kept", 0o755)],
                       "2.0", ["root/profile"])
    ok, message, removed = cli._replace_installed(
        db, installer, PackageRemover(db, root), db.get_installed("example"), upgrade)
    assert ok and removed, message
    assert db.get_installed("example")["version"] == "2.0"
    assert _mode(root / "root") == 0o750
    assert _mode(root / "opt/kept") == 0o700
    assert (root / "opt/kept/local").read_text() == "local data"


def test_only_an_earlier_archive_directory_row_counts(machine):
    root, installer = machine
    db = installer.db
    paths = ["unrecorded", "generated", "helper", "file", "source", "archived"]
    for path in paths:
        (root / path).mkdir()
    owner = db.add_installed("previous", "1.0")
    db.add_files(owner, ["archived/", "file"])
    db.add_files(owner, ["helper/"], source="helper")
    db.record_generated_files(owner, ["generated/"])
    source = db.add_installed("built", "1.0", install_method="source")
    db.add_files(source, ["source/"])
    _install(installer, "second", [(p, 0o750) for p in paths])
    for path in paths[:-1]:
        assert _mode(root / path) == 0o755, path
    assert _mode(root / "archived") == 0o750


def test_a_recorded_name_cannot_change_a_links_target(machine):
    root, installer = machine
    _install(installer, "previous", [("old", 0o755), ("alias/child", 0o755)])
    (root / "old").rename(root / "original")
    (root / "old").symlink_to("original")
    (root / "alias").rename(root / "other")
    (root / "alias").symlink_to("other")
    _install(installer, "second", [("old", 0o700), ("alias/child", 0o700)])
    assert _mode(root / "original") == 0o755
    assert _mode(root / "other/child") == 0o755


def test_a_change_after_the_directory_check_cannot_widen_access(machine, monkeypatch):
    from pkm import installer as module

    root, installer = machine
    _install(installer, "first", [("shared", 0o755)])
    extract = module._safe_extract_tar

    def change_before_deploy(archive, dest, **kwargs):
        if dest == root:
            (root / "shared").chmod(0o700)
        return extract(archive, dest, **kwargs)

    monkeypatch.setattr(module, "_safe_extract_tar", change_before_deploy)
    archive = _archive(root.parent, "second", [("shared", 0o750)], files=["shared/data"])
    ok, message = installer.install("second", archive_path=str(archive))
    assert not ok and "/shared" in message
    assert _mode(root / "shared") == 0o700
    assert not (root / "shared/data").exists()
