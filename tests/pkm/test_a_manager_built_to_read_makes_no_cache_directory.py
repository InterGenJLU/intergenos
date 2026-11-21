#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A repository manager built only to read creates nothing.

The constructor makes the cache directories and sets the mode of the package
cache, which the commands that write need before they stage an archive. A
caller that only reads the index or the rollback cache builds the manager with
make_cache_dirs=False: no directory is created and no mode is set. The default
is unchanged.
"""

from pkm.repo import RepoManager


def test_a_manager_built_to_read_makes_no_cache_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(RepoManager, "_load_repos", lambda self: {})
    reader = RepoManager(root=tmp_path, make_cache_dirs=False)
    assert not reader.cache_dir().exists()
    assert (reader.cache_ready, reader.cache_error) == (True, None)
    writer = RepoManager(root=tmp_path)
    assert writer.cache_ready is True
    assert reader.db_cache().is_dir() and reader.pkg_cache().is_dir()
    assert reader.pkg_cache().stat().st_mode & 0o777 == 0o700
