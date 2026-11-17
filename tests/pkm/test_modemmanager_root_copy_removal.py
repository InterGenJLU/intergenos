"""modemmanager's post_install removes the copy 1.24.2-3 left at the root.

WHAT WAS WRONG. modemmanager 1.24.2-3 shipped its D-Bus activation drop-in
twice: at its unit's drop-in directory and, through the builder's copy of the
recipe's files/ tree, as /10-dbus-activation.conf. An upgrade removes the
earlier release's files, but pkm's remover never removes a single-segment path,
so the copy stays at the root of every machine that installed 1.24.2-3,
recorded by no package once the upgrade has removed that release's rows.

WHAT THIS PROVES, running the hook exactly as it ships (sealed from the recipe
by the real sealer, run with bash -e under PKM_PACKAGE_ROOT as pkm runs it,
against a scratch root whose package database has pkm's own schema):

  * the copy an upgrade left is removed, and the hook says so, while the
    upgrade's commits are still in pkm.db-wal: a read of pkm.db alone at that
    moment still names 1.24.2-3 as its owner (asserted here, so the trap the
    hook's read-only open avoids is shown to be real);
  * a copy whose bytes differ, a copy the database records for a package, a
    copy a text manifest lists, a link at that path, and a database that cannot
    be read each leave the file in place, with the reason said, and exit 0;
  * a system that never had the copy hears nothing;
  * a removal that fails is reported, with the cosmetic exit status 2.
"""

import importlib.util
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

from pkm.database import PackageDB

REPO = Path(__file__).resolve().parents[2]
RECIPE = REPO / "packages/desktop/modemmanager"
DROPIN_REL = "usr/lib/systemd/system/ModemManager.service.d/10-dbus-activation.conf"
STRAY_REL = "10-dbus-activation.conf"
DB_REL = "var/lib/igos/pkm.db"
MANIFESTS_REL = "var/lib/igos/packages"
DROPIN_BYTES = (RECIPE / "files" / DROPIN_REL).read_bytes()
OWNER_SQL = ("SELECT i.name, i.version FROM files f"
             " JOIN installed i ON f.package_id = i.id WHERE f.path = ?")


def _hookseal():
    spec = importlib.util.spec_from_file_location(
        "_hookseal_modemmanager_test", REPO / "igos-build" / "hookseal.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sealed(tmp_path):
    hs = _hookseal()
    body = hs.extract_function((RECIPE / "build.sh").read_text(), "post_install")
    assert body is not None, (
        "modemmanager's recipe declares no post_install, so nothing removes "
        "the copy 1.24.2-3 left at the filesystem root")
    script = tmp_path / "post_install.sh"
    script.write_text(hs.render_script("post_install", body, "modemmanager",
                                       "1.24.2"))
    script.chmod(0o755)
    return script


def _run(tmp_path, root):
    script = _sealed(tmp_path)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp_path),
        "PKM_PACKAGE_ROOT": str(root),
    }
    r = subprocess.run([shutil.which("bash"), "-e", str(script)], env=env,
                       capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout, r.stderr


def _root(tmp_path, stray_bytes=DROPIN_BYTES):
    """A scratch root holding the shipped drop-in and, unless None, the copy."""
    root = tmp_path / "root"
    dropin = root / DROPIN_REL
    dropin.parent.mkdir(parents=True)
    dropin.write_bytes(DROPIN_BYTES)
    if stray_bytes is not None:
        (root / STRAY_REL).write_bytes(stray_bytes)
    (root / MANIFESTS_REL).mkdir(parents=True)
    return root


def _manifest(root, name, version, paths):
    lines = [f"PACKAGE NAME: {name}-{version}", "FILE LIST:"]
    lines += [f"{p} sha256:{'0' * 64}" for p in paths]
    (root / MANIFESTS_REL / f"{name}-{version}").write_text("\n".join(lines) + "\n")


def _register(root, release, paths):
    db = PackageDB(db_path=str(root / DB_REL), root=str(root))
    pid = db.add_installed(name="modemmanager", version="1.24.2",
                           release=release, install_method="archive")
    db.add_files(pid, list(paths))
    return db


def _upgraded(root):
    """1.24.2-3 installed and folded into pkm.db, then the upgrade to 1.24.2-4
    committed and left in pkm.db-wal, its writer still open, as it is while
    pkm runs the new release's hook. Returns the open writer."""
    _register(root, 3, [STRAY_REL, DROPIN_REL]).close()
    writer = PackageDB(db_path=str(root / DB_REL), root=str(root))
    writer.conn.execute("PRAGMA wal_autocheckpoint = 0")
    writer.remove_installed("modemmanager")
    pid = writer.add_installed(name="modemmanager", version="1.24.2",
                               release=4, install_method="archive")
    writer.add_files(pid, [DROPIN_REL])
    _manifest(root, "modemmanager", "1.24.2", [DROPIN_REL])
    return writer


def test_the_copy_an_upgrade_left_is_removed_and_the_hook_says_so(tmp_path):
    root = _root(tmp_path)
    writer = _upgraded(root)
    try:
        db = root / DB_REL
        assert os.path.getsize(f"{db}-wal") > 0, "the upgrade's commits are not in the log"
        stale = sqlite3.connect(f"file:{db}?immutable=1", uri=True)
        try:
            assert stale.execute(OWNER_SQL, (STRAY_REL,)).fetchall() == [
                ("modemmanager", "1.24.2")], (
                "positive control: pkm.db alone should still name 1.24.2-3")
        finally:
            stale.close()
        rc, out, err = _run(tmp_path, root)
    finally:
        writer.close()
    assert rc == 0, out + err
    assert not (root / STRAY_REL).exists(), out + err
    assert (root / DROPIN_REL).read_bytes() == DROPIN_BYTES
    assert f"modemmanager: removed {root}/{STRAY_REL}" in out, out + err
    assert "neither the package database nor a text manifest records it" in out


def test_a_copy_whose_bytes_differ_is_left_with_the_reason(tmp_path):
    root = _root(tmp_path, stray_bytes=DROPIN_BYTES + b"# a local line\n")
    _upgraded(root).close()
    rc, out, err = _run(tmp_path, root)
    assert rc == 0, out + err
    assert (root / STRAY_REL).exists()
    assert "differs from the drop-in this package ships" in out, out + err


def test_a_copy_the_database_records_is_left_and_its_owner_named(tmp_path):
    # 1.24.2-3 still installed: its own rows record the copy.
    root = _root(tmp_path)
    _register(root, 3, [STRAY_REL, DROPIN_REL]).close()
    rc, out, err = _run(tmp_path, root)
    assert rc == 0, out + err
    assert (root / STRAY_REL).exists()
    assert "the package database records it for modemmanager-1.24.2" in out, out + err


def test_a_copy_a_text_manifest_lists_is_left(tmp_path):
    root = _root(tmp_path)
    _upgraded(root).close()
    _manifest(root, "another-package", "1.0", [STRAY_REL])
    rc, out, err = _run(tmp_path, root)
    assert rc == 0, out + err
    assert (root / STRAY_REL).exists()
    assert "another-package-1.0 lists it" in out, out + err


@pytest.mark.parametrize("state", ["absent", "unreadable"])
def test_a_database_that_cannot_be_asked_leaves_the_copy(tmp_path, state):
    root = _root(tmp_path)
    if state == "unreadable":
        (root / DB_REL).write_bytes(b"this is not an SQLite database\n" * 64)
        expected = ("could not be read (", "so whether a package records it is unknown")
    else:
        expected = (f"there is no package database at {root}/{DB_REL}",)
    rc, out, err = _run(tmp_path, root)
    assert rc == 0, out + err
    assert (root / STRAY_REL).exists()
    assert all(text in out for text in expected), out + err


def test_a_link_at_that_path_is_left(tmp_path):
    root = _root(tmp_path, stray_bytes=None)
    (root / STRAY_REL).symlink_to(root / DROPIN_REL)
    _upgraded(root).close()
    rc, out, err = _run(tmp_path, root)
    assert rc == 0, out + err
    assert (root / STRAY_REL).is_symlink()
    assert "it is not a regular file" in out, out + err


def test_a_system_without_the_copy_hears_nothing(tmp_path):
    root = _root(tmp_path, stray_bytes=None)
    _upgraded(root).close()
    rc, out, err = _run(tmp_path, root)
    assert (rc, out, err) == (0, "", "")


@pytest.mark.skipif(os.geteuid() == 0, reason="root removes from a read-only directory")
def test_a_removal_that_fails_is_reported_as_a_warning(tmp_path):
    root = _root(tmp_path)
    _upgraded(root).close()
    root.chmod(0o555)
    try:
        rc, out, err = _run(tmp_path, root)
    finally:
        root.chmod(0o755)
    assert rc == 2, out + err
    assert (root / STRAY_REL).exists()
    assert f"could not remove {root}/{STRAY_REL}" in err, out + err
