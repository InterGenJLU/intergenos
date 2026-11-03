# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The desktop-entry search reads the person's own entries first.

The search read /usr/share/applications and /usr/local/share/applications
before the person's own applications directory in the data home, and the first
file name it saw won, so a person's own entry that overrides a system entry of
the same name was shadowed by it; XDG_DATA_DIRS was not read at all. The XDG
search order (xdg-desktop-menu's search path, environment.d(5)'s default) is
the data home first, then each XDG_DATA_DIRS directory in order, with
/usr/local/share and /usr/share when XDG_DATA_DIRS is unset or empty.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from intergen.tools.open_application import OpenApplicationTool, application_dirs


def _desktop_entry(directory: Path, filename: str, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    entry = directory / filename
    entry.write_text("[Desktop Entry]\nType=Application\n"
                     f"Name={name}\nExec=true\n")
    return entry


@pytest.fixture
def data_home(tmp_path, monkeypatch) -> Path:
    home = tmp_path / "data-home"
    monkeypatch.setenv("XDG_DATA_HOME", str(home))
    return home


def _a_system_entry() -> Path:
    """An entry the system itself ships in /usr/share/applications."""
    entries = sorted(Path("/usr/share/applications").glob("*.desktop"))
    if not entries:
        pytest.skip("this machine ships no entry in /usr/share/applications")
    return entries[0]


def test_a_persons_own_entry_overrides_the_system_entry_of_the_same_name(
        data_home, monkeypatch):
    monkeypatch.delenv("XDG_DATA_DIRS", raising=False)
    system = _a_system_entry()
    own = _desktop_entry(data_home / "applications", system.name,
                         "The Person's Own Override Probe")
    found = OpenApplicationTool()._discover_apps()
    assert ("The Person's Own Override Probe", own) in found
    assert all(path != system for _, path in found)


def test_xdg_data_dirs_is_read_in_its_order(data_home, tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    monkeypatch.setenv("XDG_DATA_DIRS", f"{first}:{second}")
    winner = _desktop_entry(first / "applications", "org.example.shared-probe.desktop",
                            "Shared Probe From The First")
    _desktop_entry(second / "applications", "org.example.shared-probe.desktop",
                   "Shared Probe From The Second")
    only_second = _desktop_entry(second / "applications", "org.example.second-probe.desktop",
                                 "Second Directory Probe")
    own = _desktop_entry(data_home / "applications", "org.example.own-probe.desktop",
                         "Own Probe")
    found = dict(OpenApplicationTool()._discover_apps())
    assert found.get("Shared Probe From The First") == winner
    assert "Shared Probe From The Second" not in found
    assert found.get("Second Directory Probe") == only_second
    assert found.get("Own Probe") == own
    assert application_dirs() == [data_home / "applications", first / "applications",
                                  second / "applications"]


@pytest.mark.parametrize("value", [None, ""])
def test_an_unset_or_empty_xdg_data_dirs_reads_the_default_system_directories(
        data_home, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("XDG_DATA_DIRS", raising=False)
    else:
        monkeypatch.setenv("XDG_DATA_DIRS", value)
    assert application_dirs() == [data_home / "applications",
                                  Path("/usr/local/share/applications"),
                                  Path("/usr/share/applications")]


def test_a_relative_xdg_data_dirs_entry_is_not_read(data_home, tmp_path, monkeypatch,
                                                    caplog):
    absolute = tmp_path / "absolute"
    monkeypatch.setenv("XDG_DATA_DIRS", f"relative/share::{absolute}")
    with caplog.at_level(logging.WARNING, logger="intergen.tools.open_application"):
        dirs = application_dirs()
    assert dirs == [data_home / "applications", absolute / "applications"]
    assert "'relative/share'" in caplog.text
