# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The private-/tmp reader refuses where it cannot read the spelling.

A command whose program would read or write under the assistant's own /tmp or
/var/tmp by its own default is refused before any card and by the executor
(safety.default_in_private_tmp). Where the reader could not read the spelling it
answered no default, so the command was carded as running as the person and run
with its files in a /tmp the person never sees. It now refuses there as well,
naming the word it stopped at, never answering no default.

Nothing is executed: the registry's tools are recorders and the executor's launch
is faked at subprocess.run.
"""

from __future__ import annotations

import pytest

from intergen import safety
from intergen.tests.test_a_held_programs_own_default_in_the_assistants_tmp_is_refused import (
    HOME, _describe, _execute)
from intergen.tests.test_a_path_in_the_assistants_tmp_is_refused_before_any_card import (
    PRIVATE_TMP_WORDS)

UNREAD = "could not be read"


@pytest.fixture(autouse=True)
def _no_kerberos_configuration(tmp_path, monkeypatch):
    """No Kerberos configuration file: the library's compiled default cache."""
    monkeypatch.setattr(safety, "_KRB5_CONFIG", str(tmp_path / "no-krb5.conf"),
                        raising=False)


def _assert_refused(command, tmp_path, *words):
    """Refused before any card and by the executor, no process started, each
    of `words` in the record."""
    act = _describe(command)
    assert (act.kind, act.words) == ("private_tmp", PRIVATE_TMP_WORDS), act
    result, launched = _execute(command, tmp_path)
    assert launched == []
    assert (result.executed, result.outcome, result.refusal) == (
        False, "private_tmp", PRIVATE_TMP_WORDS), result
    for word in words:
        assert word in act.refusal and word in result.content, (word, act, result)


def _assert_unchanged(command, tmp_path):
    assert _describe(command).kind != "private_tmp", command
    result, launched = _execute(command, tmp_path)
    assert result.outcome != "private_tmp", result


# ── A command nested past the reader's depth ──

#: The exec prefixes and env, each five deep around mktemp -d.
FIVE_DEEP = [" ".join([wrapper] * 5) + " mktemp -d" for wrapper in (
    "nohup", "setsid", "command", "nice", "ionice", "stdbuf -oL", "time",
    "timeout 5", "firejail", "proot", "fakeroot", "strace", "ltrace", "valgrind",
    "catchsegv", "tsp", "busybox", "xargs", f"flock {HOME}/l", "taskset 1",
    "chrt -o 0", "env")] + [
    "nice nice nice nice nice nice mktemp",
    "env nohup env nohup env nohup mktemp",
    "nice nice nice nice nice nice ls",
]


@pytest.mark.parametrize("command", FIVE_DEEP)
def test_a_command_past_the_readers_depth_is_refused_as_not_read(command, tmp_path):
    _assert_refused(command, tmp_path, UNREAD)


@pytest.mark.parametrize("command", [
    "nohup nohup nohup nohup mktemp -d",
    f"flock {HOME}/l flock {HOME}/l flock {HOME}/l flock {HOME}/l mktemp -d",
    "env env env env mktemp -d",
])
def test_four_deep_is_still_read_to_its_program(command, tmp_path):
    _assert_refused(command, tmp_path, "mktemp", "/tmp")


def test_four_deep_around_a_program_with_no_default_is_unchanged(tmp_path):
    _assert_unchanged("nice nice nice nice ls", tmp_path)


# ── env -S: the split string is env's own words ──

@pytest.mark.parametrize("command", [
    "env -S 'FOO=1 mktemp -d'",
    "env -S'FOO=1 mktemp'",
    "env -S 'TMPDIR= mktemp'",
    "env -S 'TMPDIR= mktemp -d'",
    "env -S '-i mktemp -d'",
    "env -S 'FOO=1 env mktemp -d'",
    "env -S'-u TMPDIR mktemp -d'",
    "env --split-string='FOO=1 mktemp -d'",
    "env --split-string 'FOO=1 mktemp -d'",
    "env --split 'FOO=1 mktemp -d'",
    "env -vS 'FOO=1 mktemp -d'",
    "sh -c \"env -S 'FOO=1 mktemp -d'\"",
])
def test_env_s_reads_its_string_as_envs_own_words(command, tmp_path):
    _assert_refused(command, tmp_path, "mktemp", "/tmp")


def test_env_s_naming_another_place_is_unchanged(tmp_path):
    _assert_unchanged(f"env -S 'TMPDIR={HOME} mktemp'", tmp_path)
    _assert_unchanged(f"env -S 'FOO=1 mktemp -p {HOME}'", tmp_path)


def test_env_s_expanding_its_own_string_is_refused_as_not_read(tmp_path):
    _assert_refused("env -S 'TMPDIR=\\_ mktemp'", tmp_path, UNREAD, "env")
    # A ${NAME} is a shell construct the tool refuses before any card; the
    # reader answers it as not read all the same.
    assert _describe("env -S 'TMPDIR=${UNSET} mktemp'").kind == "shell_refused"
    assert safety.default_in_private_tmp(
        ["env", "-S", "TMPDIR=${UNSET} mktemp"]) == ("env", None)
