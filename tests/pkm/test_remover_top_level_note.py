# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A removal names the top-level paths it left for what they are.

pkm's remover refuses every manifest path with no directory part, a guard
written for the system skeleton (/bin, /lib, /sbin, /lib64). Its note called
every such path "a top-level FHS skeleton entry ... never package-owned",
which a regular file an archive carried at / (a package's drop-in, shipped a
second time at the root) is not. The note now says what the refusal is and
that the path stays on disk until the person removes it.
"""
from __future__ import annotations

import inspect

from pkm import remover


def test_a_refused_top_level_file_is_not_called_skeleton():
    note = remover.top_level_paths_note(["10-dbus-activation.conf"])
    assert note.startswith("NOTE: 1 path directly under / was NOT removed.")
    assert note.endswith(": /10-dbus-activation.conf")
    assert "until you remove it" in note
    assert "never package-owned" not in note
    assert "skeleton entr" not in note


def test_each_path_is_counted_once():
    note = remover.top_level_paths_note(["bin", "lib", "bin", "/lib64"])
    assert note.startswith("NOTE: 3 paths directly under / were NOT removed.")
    assert note.endswith(": /bin, /lib, /lib64")


def test_remove_prints_this_note():
    source = inspect.getsource(remover.PackageRemover.remove)
    assert "top_level_paths_note(protected_skipped)" in source
    assert "never package-owned" not in source
