# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The per-user state files and the applications search follow their XDG homes.

Five writers read XDG_STATE_HOME as ``os.environ.get(name, default)``, which
hands back an EMPTY value as it is: with XDG_STATE_HOME exported but empty, the
daemon log, the glass record, the event log, the decision trace and the
governance tier file resolved against whatever directory the process started
in. The XDG Base Directory rule, and private_state's resolvers, read an empty
value as unset. Each case runs in a working directory of its own, so a path
resolved against it is caught there rather than created wherever the run was
started. Four of the writers, when their directory could not be created, fell
back to HOME's ~/.local/state whatever XDG_STATE_HOME named, and the
desktop-entry search read ~/.local/share/applications whatever XDG_DATA_HOME
named.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

from intergen import governance, metrics, trace
from intergen.config import Config
from intergen.glass import GlassLogger, default_glass_path
from intergen.tools.open_application import OpenApplicationTool


@pytest.fixture
def cwd(tmp_path, monkeypatch):
    """A working directory of the case's own, empty at the start."""
    directory = tmp_path / "cwd"
    directory.mkdir()
    monkeypatch.chdir(directory)
    return directory


@pytest.fixture
def unprivileged(monkeypatch):
    """The writers redirect /var/log only for a process that is not root."""
    monkeypatch.setattr(os, "geteuid", lambda: 1000)


@pytest.fixture
def root_logging():
    """setup_logging() replaces the ROOT logger's handlers for the whole
    process; the case's own are closed and the originals put back."""
    root = logging.getLogger()
    saved, level = list(root.handlers), root.level
    yield
    for handler in list(root.handlers):
        if handler not in saved:
            handler.close()
    root.handlers[:] = saved
    root.setLevel(level)


def _default_state_tree() -> Path:
    return Path(os.environ["HOME"]) / ".local" / "state" / "intergen"


def _daemon_log(monkeypatch, log_file: str) -> Path:
    """Run setup_logging with ``log_file`` configured and return the file its
    one file handler was opened on."""
    cfg = Config()
    monkeypatch.setattr(cfg, "get", lambda key, default=None: (
        log_file if key == "logging.file" else
        "INFO" if key == "logging.level" else default))
    cfg.setup_logging()
    files = [Path(handler.baseFilename) for handler in logging.getLogger().handlers
             if isinstance(handler, logging.FileHandler)]
    assert len(files) == 1, files
    return files[0]


def _glass(monkeypatch, log_dir: str) -> Path | None:
    monkeypatch.delenv("INTERGEN_GLASS", raising=False)
    return GlassLogger(log_dir=log_dir)._log_file


def _events(monkeypatch, log_dir: str) -> Path | None:
    return metrics.EventLogger(log_dir=log_dir)._log_file


def _decisions(monkeypatch, log_dir: str) -> Path | None:
    monkeypatch.setenv("INTERGEN_TRACE", "1")
    return trace.Tracer(log_dir=log_dir)._log_file


WRITERS = {
    "glass.jsonl": _glass,
    "events.jsonl": _events,
    "decisions.jsonl": _decisions,
}


# -- An empty XDG_STATE_HOME is read as unset --------------------------------

def test_an_empty_state_home_puts_the_daemon_log_in_the_default_tree(
        monkeypatch, cwd, unprivileged, root_logging):
    monkeypatch.setenv("XDG_STATE_HOME", "")
    log = _daemon_log(monkeypatch, "/var/log/intergen/intergen.log")
    assert log == _default_state_tree() / "intergen.log"
    assert list(cwd.iterdir()) == []


def test_a_set_state_home_holds_the_daemon_log(
        monkeypatch, tmp_path, cwd, unprivileged, root_logging):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    log = _daemon_log(monkeypatch, "/var/log/intergen/intergen.log")
    assert log == tmp_path / "state-home" / "intergen" / "intergen.log"


@pytest.mark.parametrize("name", WRITERS)
def test_an_empty_state_home_puts_the_record_in_the_default_tree(
        monkeypatch, cwd, unprivileged, name):
    monkeypatch.setenv("XDG_STATE_HOME", "")
    assert WRITERS[name](monkeypatch, "/var/log/intergen") == (
        _default_state_tree() / name)
    assert list(cwd.iterdir()) == []


@pytest.mark.parametrize("name", WRITERS)
def test_a_set_state_home_holds_the_record(monkeypatch, tmp_path, cwd,
                                           unprivileged, name):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    assert WRITERS[name](monkeypatch, "/var/log/intergen") == (
        tmp_path / "state-home" / "intergen" / name)


def test_the_glass_writer_and_its_reader_name_one_file_under_an_empty_state_home(
        monkeypatch, cwd, unprivileged):
    monkeypatch.setenv("XDG_STATE_HOME", "")
    assert _glass(monkeypatch, "/var/log/intergen") == default_glass_path()


def test_an_empty_state_home_puts_the_tier_file_in_the_default_tree(
        monkeypatch, cwd, unprivileged):
    monkeypatch.setenv("XDG_STATE_HOME", "")
    path = governance._resolve_tier_config_path()
    assert path == _default_state_tree() / "governance.json"
    assert path.is_absolute()


def test_a_set_state_home_holds_the_tier_file(monkeypatch, tmp_path, unprivileged):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    assert governance._resolve_tier_config_path() == (
        tmp_path / "state-home" / "intergen" / "governance.json")


# -- A write failure falls back into the state home, not HOME's tree ---------
#
# The configured directory sits under a regular file, so creating it fails the
# way an unwritable one does; the fallback then has to land in the state home
# XDG_STATE_HOME names, and nothing may appear in HOME's ~/.local/state.

@pytest.fixture
def unwritable(tmp_path) -> Path:
    blocker = tmp_path / "blocker"
    blocker.write_text("")
    return blocker / "logs"


def test_the_daemon_log_falls_back_into_the_state_home(
        monkeypatch, tmp_path, unwritable, unprivileged, root_logging):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    log = _daemon_log(monkeypatch, str(unwritable / "intergen.log"))
    assert log == tmp_path / "state-home" / "intergen" / "intergen.log"
    assert not (Path(os.environ["HOME"]) / ".local" / "state").exists()


@pytest.mark.parametrize("name", WRITERS)
def test_the_record_falls_back_into_the_state_home(monkeypatch, tmp_path,
                                                   unwritable, unprivileged, name):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    assert WRITERS[name](monkeypatch, str(unwritable)) == (
        tmp_path / "state-home" / "intergen" / name)
    assert not (Path(os.environ["HOME"]) / ".local" / "state").exists()


@pytest.mark.parametrize("name", WRITERS)
def test_a_writable_directory_takes_no_fallback(monkeypatch, tmp_path,
                                                unprivileged, name):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    assert WRITERS[name](monkeypatch, str(tmp_path / "logs")) == (
        tmp_path / "logs" / name)
    assert not (tmp_path / "state-home").exists()


# -- The applications search reads the data home XDG_DATA_HOME names ---------

def _desktop_entry(directory: Path, filename: str, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    entry = directory / filename
    entry.write_text("[Desktop Entry]\nType=Application\n"
                     f"Name={name}\nExec=true\n")
    return entry


def _home_applications() -> Path:
    return Path(os.environ["HOME"]) / ".local" / "share" / "applications"


def test_the_applications_search_reads_the_data_home_it_is_given(
        monkeypatch, tmp_path):
    data_home = tmp_path / "data-home"
    monkeypatch.setenv("XDG_DATA_HOME", str(data_home))
    entry = _desktop_entry(data_home / "applications",
                           "org.example.relocated-probe.desktop",
                           "Relocated Probe Application")
    _desktop_entry(_home_applications(), "org.example.home-probe.desktop",
                   "Home Probe Application")
    found = dict(OpenApplicationTool()._discover_apps())
    assert found.get("Relocated Probe Application") == entry
    assert "Home Probe Application" not in found


def test_an_empty_data_home_searches_the_default_one(monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", "")
    entry = _desktop_entry(_home_applications(),
                           "org.example.default-probe.desktop",
                           "Default Probe Application")
    found = dict(OpenApplicationTool()._discover_apps())
    assert found.get("Default Probe Application") == entry
