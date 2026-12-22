# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Which command run as administrator a stop never cuts, read from the command's own
words, and which mark beside a request is the person's Stop or Force stop."""

import os
import stat

import pytest
import threading
from types import SimpleNamespace

from intergen import privileged_request as pr
from intergen import safety, tool_process
from intergen.safety import command_needs_root, what_a_stop_keeps

REQUEST = "0123456789abcdef" * 2


@pytest.mark.parametrize("command,kept", [
    # A change to the system's packages, however it is wrapped.
    ("pkm install htop", "package"),
    ("pkm remove htop", "package"),
    ("pkm upgrade", "package"),
    ("pkm sync", "package"),
    ("/usr/bin/pkm install htop", "package"),
    ("nohup pkm install htop", "package"),
    ("timeout 200 pkm install htop", "package"),
    ("env LANG=C pkm install htop", "package"),
    ('bash -c "pkm install htop"', "package"),
    # One change of the command's own, or one asked of a running service.
    ("systemctl restart cups", ""),
    ("chown root /srv/a-file", ""),
    ("nice systemctl restart cups", ""),
    ("ionice -c 1 -p 1", ""),
    ("strace -p 1", ""),
    # What it runs as root is not read from the words.
    ("strace -u root make install", "unread"),
    ("strace -u root pkm install htop", "unread"),
])
def test_what_a_stop_keeps(command, kept, monkeypatch):
    monkeypatch.setattr(safety, "_ptrace_scope", lambda: 1)
    assert command_needs_root(command) is True
    assert what_a_stop_keeps(command) == kept


def test_a_command_whose_act_as_root_is_not_found_is_unread():
    assert what_a_stop_keeps("make install") == "unread"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(pr, "RUNTIME_ROOT", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / str(os.getuid())))
    made = tmp_path / str(os.getuid()) / pr.RUNTIME_SUBDIR
    made.mkdir(parents=True)
    made.chmod(0o700)
    return made


def _states():
    return pr.stop_state(REQUEST, os.getuid()), pr.force_state(REQUEST, os.getuid())


def test_each_mark_the_person_leaves_is_read_as_its_own_and_both_are_taken_away(folder):
    assert _states() == ("", "")
    pr.write_stop(REQUEST)
    assert _states() == (pr.MARK_LEFT, "")
    pr.write_force(REQUEST)
    assert _states() == (pr.MARK_LEFT, pr.MARK_LEFT)
    assert {stat.S_IMODE(p.stat().st_mode) for p in folder.iterdir()} == {0o600}
    pr.discard_stop(REQUEST)
    assert _states() == ("", "") and list(folder.iterdir()) == []


@pytest.mark.parametrize("make", [
    lambda path, aside: path.symlink_to(aside),
    lambda path, aside: path.mkdir(),
    lambda path, aside: os.link(aside, path),
    lambda path, aside: os.mkfifo(path),
], ids=["a link", "a directory", "a second name of another file", "a pipe"])
def test_a_force_stop_that_is_not_a_plain_file_of_its_own_counts_for_nothing(folder, make):
    aside = folder / "aside"
    aside.touch()
    make(folder / (pr.FORCE_PREFIX + REQUEST), aside)
    assert pr.force_state(REQUEST, os.getuid()) == pr.MARK_UNREADABLE


def test_a_force_stop_of_another_request_or_another_account_counts_for_nothing(folder, monkeypatch):
    pr.write_force("f" * 32)
    assert pr.force_state(REQUEST, os.getuid()) == ""
    pr.write_force(REQUEST)
    real = os.lstat

    def anothers(path, *args, **kwargs):
        info = real(path, *args, **kwargs)
        if os.path.basename(path).startswith(pr.FORCE_PREFIX):
            return os.stat_result(list(info[:4]) + [info.st_uid + 1] + list(info[5:]))
        return info

    monkeypatch.setattr(os, "lstat", anothers)
    assert pr.force_state(REQUEST, os.getuid()) == pr.MARK_UNREADABLE


def test_a_folder_that_cannot_be_trusted_stops_and_never_says_that_stop_was_pressed(folder):
    folder.chmod(0o755)
    assert _states() == (pr.MARK_UNREADABLE, pr.MARK_UNREADABLE)
    assert pr.stop_requested(REQUEST, os.getuid()) is True


def test_no_tool_writes_where_a_request_and_its_marks_cross(folder):
    from intergen.interfaces.types import SafetyTier
    from intergen.tools import write_file
    mark = folder / f"privileged-force-{REQUEST}"
    assert str(folder) in pr.crossing_dirs()
    assert write_file.never_written(mark)
    assert not write_file.never_written(folder.parent / "another-programs-file")
    assert safety.classify_command(f"touch {mark}") is SafetyTier.BLOCKED
    assert safety.classify_command(f"rm -r {folder}") is SafetyTier.BLOCKED


@pytest.mark.parametrize("kept, asked_for, how", [
    ("package", ["stop"], "stopped"), ("unread", ["stop"], "stopped"),
    ("", ["stop", "kill"], "cut off")])
def test_what_is_kept_is_not_cut_even_when_force_stop_was_pressed(
        kept, asked_for, how, monkeypatch):
    """No surface offers Force stop for it; the one that would cut it asks again."""
    asked, returned = [], threading.Event()
    monkeypatch.setattr(tool_process, "_asked_of_the_manager",
                        lambda words, unit: asked.append(words[0]) or True)
    monkeypatch.setattr(tool_process, "service_running", lambda *_a, **_k: False)
    service = SimpleNamespace(unit="u", kept=kept, returned=returned, ended=lambda: None)
    wind = SimpleNamespace(begin=lambda _kept: None, forced=lambda: True,
                           look=lambda _runs: returned.set())
    assert (tool_process.wind_down(service, wind), asked) == (how, asked_for)


def test_a_privileged_call_that_is_one_short_step_never_offers_force_stop():
    from intergen.tool_registry import _what_a_stop_keeps
    assert _what_a_stop_keeps("run_command", {"command": "chown root /srv/a-file"}) == ""
    assert _what_a_stop_keeps("run_command", {"command": "pkm upgrade"}) == "package"
    assert _what_a_stop_keeps("manage_packages", {"action": "install", "package": "htop"}) == (
        "package")
    assert _what_a_stop_keeps("manage_services", {"action": "restart", "service": "cups"}) is None
    assert _what_a_stop_keeps("write_file", {"path": "/etc/motd", "content": ""}) is None
