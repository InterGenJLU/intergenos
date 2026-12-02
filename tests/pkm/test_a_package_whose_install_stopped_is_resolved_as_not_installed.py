#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A package whose install stopped before its commit is resolved as not
installed.

An install writes its package's row, marked unfinished, before its first file
(pkm/installer.py), and the journal's record of it stands until the install
commits (pkm/journal.py standing). The dependency resolver
(RepoManager.resolve_dependencies) read any row as installed, so repeating the
recorded command of a stopped install, the finish pkm prints, never queued the
stopped package: a stopped dependency left its dependent refused by the
record, and a stopped typed name was skipped with the record still standing.
The resolver now reads the package the journal names as stopped as not
installed, and queues it, so the same install finishes it over its row. A
committed package, and every package the record does not name, read as
before.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pkm import journal, rootpaths  # noqa: E402
from pkm.database import PackageDB, unfinished_install_mark  # noqa: E402
from pkm.repo import RepoManager  # noqa: E402

PACKAGES = {"app": {"name": "app", "depends": ["dep"]},
            "dep": {"name": "dep", "depends": []}}


class APackageWhoseInstallStoppedIsResolvedAsNotInstalled(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pkm-stopped-resolve-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = self.tmp / "root"
        rootpaths.db_path(self.root).parent.mkdir(parents=True)
        self.db = PackageDB(str(rootpaths.db_path(self.root)), root=str(self.root))
        self.addCleanup(self.db.close)
        self.repo = RepoManager.__new__(RepoManager)
        self.repo.get_package = PACKAGES.get
        journal.set_command(["install", "--yes", "app"], "install")

    def _committed(self, name):
        self.db.add_installed(name=name, version="1.0", release=1)

    def _stopped(self, name):
        """The state a stop among NAME's files leaves: its row, marked
        unfinished, and the journal's record of its install."""
        pkg_id = self.db.add_installed(name=name, version="1.0", release=1,
                                       commit=False)
        self.db.mark_unfinished_install(
            pkg_id, unfinished_install_mark("1.0", 1, "2026-12-02T00:00:00+00:00"))
        self.db.conn.commit()
        journal.begin(self.root, journal.INSTALL, name, "1.0",
                      [f"usr/share/{name}/f0"], release=1)

    def test_a_stopped_dependency_is_queued_before_its_dependent(self):
        self._stopped("dep")
        self.assertEqual(self.repo.resolve_dependencies("app", self.db),
                         (True, ["dep", "app"]))

    def test_a_stopped_typed_name_is_queued(self):
        self._committed("dep")
        self._stopped("app")
        self.assertEqual(self.repo.resolve_dependencies("app", self.db),
                         (True, ["app"]))

    def test_a_committed_dependency_is_not_queued(self):
        self._committed("dep")
        self.assertEqual(self.repo.resolve_dependencies("app", self.db),
                         (True, ["app"]))


if __name__ == "__main__":
    unittest.main()
