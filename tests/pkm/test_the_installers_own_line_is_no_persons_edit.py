# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An upgraded machine says which release it runs.

At the end of an installation the installer writes the medium it came from
into /etc/os-release, one line, IMAGE_VERSION, behind what the package laid
down. pkm read that line as the person's edit of the file: at every upgrade it
kept the old file and put the new one beside it as /etc/os-release.pkmnew, and
a machine brought to a new release went on saying that it was the old one.

The machine here is a scratch root: the installer's own function writes the
line, and pkm's own step for an upgrade (pkm.cli._replace_installed) lays the
next build down.
"""
import hashlib
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from installer.backend import config as installer_config  # noqa: E402
from pkm import cli  # noqa: E402
from pkm.database import PackageDB  # noqa: E402
from pkm.installer import PackageInstaller  # noqa: E402
from pkm.remover import PackageRemover  # noqa: E402

OS_RELEASE = "etc/os-release"
OTHER = "etc/other.conf"
LINE = 'IMAGE_VERSION="r001.4-03"\n'


def stock(release):
    return (f'NAME="InterGenOS"\nVERSION="{release} (Revival)"\nID=intergenos\n'
            f'VERSION_ID={release.lower()}\nVERSION_CODENAME=revival\n'
            f'PRETTY_NAME="InterGenOS {release} (Revival)"\nLOGO=intergenos\n')


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class AnInstalledMachine(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory(prefix="os-release-")
        self.addCleanup(held.cleanup)
        self.tmp = Path(held.name)
        self.root = self.tmp / "root"
        self.root.mkdir()
        self.db = PackageDB(self.tmp / "pkm.db", root=str(self.root))
        self.addCleanup(self.db.close)
        self.live = self.root / OS_RELEASE
        self.beside = self.root / (OS_RELEASE + ".pkmnew")

    def archive(self, version, release):
        tree = self.tmp / f"tree-{version}"
        (tree / "etc").mkdir(parents=True)
        (tree / OS_RELEASE).write_text(stock(release))
        os.chmod(tree / OS_RELEASE, 0o644)
        (tree / OTHER).write_text(f"release = {release}\n")
        (tree / "etc/igos-release").write_text(f"{release}\n")
        (tree / ".PKGINFO").write_text(f"pkgname = base\npkgver = {version}\n")
        out = self.tmp / f"base-{version}.igos.tar.gz"
        with tarfile.open(out, "w:gz") as tf:
            tf.add(tree, arcname=".")
        return str(out)

    def install(self, release="R001.4"):
        ok, said = PackageInstaller(self.db, root=str(self.root)).install(
            "base", archive_path=self.archive("1.0", release))
        self.assertTrue(ok, said)
        with mock.patch.object(installer_config, "_live_build_id", return_value="r001.4-03"):
            installer_config.generate_os_release(str(self.root))
        self.assertEqual(self.live.read_text(), stock(release) + LINE)

    def upgrade(self, version="1.1", release="R001.5"):
        ok, said, _ = cli._replace_installed(
            self.db, PackageInstaller(self.db, root=str(self.root)), PackageRemover(self.db),
            self.db.get_installed("base"), self.archive(version, release))
        return ok, said

    def assert_kept_as_the_persons(self, text):
        self.assertEqual(self.live.read_text(), text)
        self.assertEqual(self.beside.read_text(), stock("R001.5"))

    def test_it_says_the_new_release_and_keeps_the_line(self):
        self.install()
        ok, said = self.upgrade()
        self.assertTrue(ok, said)
        self.assertEqual(self.live.read_text(), stock("R001.5") + LINE)
        self.assertFalse(self.beside.exists())
        self.assertEqual(self.live.stat().st_mode & 0o7777, 0o644)
        self.assertEqual(self.db.get_original_checksum(OS_RELEASE), sha(stock("R001.5")))
        self.assertEqual([p.name for p in (self.root / "etc").iterdir() if p.name.startswith("os-release")], ["os-release"])

    def test_the_upgrade_after_that_does_the_same(self):
        self.install()
        self.upgrade()
        ok, said = self.upgrade("1.2", "R001.6")
        self.assertTrue(ok, said)
        self.assertEqual(self.live.read_text(), stock("R001.6") + LINE)
        self.assertFalse(self.beside.exists())

    def test_a_machine_whose_file_was_taken_over_by_hand_is_helped_too(self):
        """R001.4's notes told a person to put the new file in place and the line behind it. pkm's record of what was shipped
        stayed at the release before; the installed package's own record names what it brought."""
        self.install()
        self.upgrade()
        self.db.update_original_checksum(OS_RELEASE, sha(stock("R001.3")))
        self.live.write_text(stock("R001.5") + LINE)
        ok, said = self.upgrade("1.2", "R001.6")
        self.assertTrue(ok, said)
        self.assertEqual(self.live.read_text(), stock("R001.6") + LINE)

    def test_another_line_changed_is_the_persons(self):
        self.install()
        mine = stock("R001.4").replace("LOGO=intergenos", "LOGO=mine")
        self.live.write_text(mine)
        self.upgrade()
        self.assert_kept_as_the_persons(mine)

    def test_that_line_and_another_is_the_persons(self):
        self.install()
        mine = stock("R001.4").replace("LOGO=intergenos", "LOGO=mine") + LINE
        self.live.write_text(mine)
        self.upgrade()
        self.assert_kept_as_the_persons(mine)

    def test_a_line_added_beside_it_is_the_persons(self):
        self.install()
        mine = stock("R001.4") + LINE + "VARIANT=mine\n"
        self.live.write_text(mine)
        self.upgrade()
        self.assert_kept_as_the_persons(mine)

    def test_the_line_twice_is_the_persons(self):
        self.install()
        mine = stock("R001.4") + LINE + LINE
        self.live.write_text(mine)
        self.upgrade()
        self.assert_kept_as_the_persons(mine)

    def test_the_line_missing_makes_none_up(self):
        self.install()
        self.live.write_text(stock("R001.4"))
        ok, said = self.upgrade()
        self.assertTrue(ok, said)
        self.assertEqual(self.live.read_text(), stock("R001.5"))
        self.assertFalse(self.beside.exists())

    def test_the_same_line_in_another_file_is_the_persons(self):
        self.install()
        mine = "release = R001.4\n" + LINE
        (self.root / OTHER).write_text(mine)
        self.upgrade()
        self.assertEqual((self.root / OTHER).read_text(), mine)
        self.assertEqual((self.root / (OTHER + ".pkmnew")).read_text(), "release = R001.5\n")

    def test_a_write_that_fails_leaves_the_old_file_whole_and_says_so(self):
        self.install()
        real = os.replace

        def refuse(src, dst, *a, **k):
            if str(dst) == str(self.live):
                raise OSError(28, "No space left on device")
            return real(src, dst, *a, **k)

        with mock.patch("os.replace", refuse):
            ok, said = self.upgrade()
        self.assertFalse(ok)
        self.assertIn("No space left on device", said)
        self.assertEqual(self.live.read_text(), stock("R001.4") + LINE)
        self.assertEqual([p.name for p in (self.root / "etc").iterdir() if p.name.startswith("os-release")], ["os-release"])


if __name__ == "__main__":
    unittest.main()
