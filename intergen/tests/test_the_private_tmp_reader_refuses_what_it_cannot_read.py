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

import shlex

import pytest

from intergen import safety
from intergen.interfaces.types import SafetyTier
from intergen.tests.test_a_held_programs_own_default_in_the_assistants_tmp_is_refused import (
    GPO, HOME, _describe, _execute)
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


# ── A path behind a type or scheme prefix ──

#: A path a word names behind a prefix its program reads past: the Kerberos
#: library's TYPE:residual for a cache or keytab (krb5 1.22's krb5_cc_resolve and
#: krb5_kt_resolve; DIR::path is one cache of a directory collection), a file:
#: URL's path whatever its authority and however its octets are escaped (curl,
#: sqlite3), and a file named after @ (curl's @file, a compiler's response file).
PREFIXED = [
    ("klist FILE:/tmp/krb5cc_1000", "FILE:/tmp/krb5cc_1000", "/tmp"),
    ("klist DIR:/tmp/krb5cc", "DIR:/tmp/krb5cc", "/tmp"),
    ("klist DIR::/tmp/krb5cc/tkt", "DIR::/tmp/krb5cc/tkt", "/tmp"),
    ("klist -k WRFILE:/tmp/k.keytab", "WRFILE:/tmp/k.keytab", "/tmp"),
    ("klist -k FILE:/tmp/k.keytab", "FILE:/tmp/k.keytab", "/tmp"),
    ("klist -k FILE:/tmp/user.keytab", "FILE:/tmp/user.keytab", "/tmp"),
    ("kinit -c FILE:/tmp/krb5cc_1000 user@EXAMPLE.ORG", "FILE:/tmp/krb5cc_1000", "/tmp"),
    ("kinit -c DIR:/var/tmp/cc user@EXAMPLE.ORG", "DIR:/var/tmp/cc", "/var/tmp"),
    ("kdestroy -c FILE:/tmp/krb5cc_1000", "FILE:/tmp/krb5cc_1000", "/tmp"),
    ("kswitch -c DIR:/tmp/krb5cc -p user@EXAMPLE.ORG", "DIR:/tmp/krb5cc", "/tmp"),
    ("kvno -c FILE:/tmp/krb5cc_1000 host/server.example.org", "FILE:/tmp/krb5cc_1000",
     "/tmp"),
    ("sh -c 'klist FILE:/tmp/krb5cc_1000'", "FILE:/tmp/krb5cc_1000", "/tmp"),
    ("sqlite3 file:/tmp/x.db", "file:/tmp/x.db", "/tmp"),
    ("sqlite3 'file:/tmp/x.db?mode=rwc'", "file:/tmp/x.db?mode=rwc", "/tmp"),
    ("sqlite3 file://localhost/tmp/x.db", "file://localhost/tmp/x.db", "/tmp"),
    ("sqlite3 file:/%74mp/x.db", "file:/%74mp/x.db", "/tmp"),
    ("sqlite3 'file://[/tmp/x.db'", "file://[/tmp/x.db", "/tmp"),
    ("curl file://localhost/tmp/x", "file://localhost/tmp/x", "/tmp"),
    ("curl FILE://localhost/tmp/x", "FILE://localhost/tmp/x", "/tmp"),
    ("curl file:/tmp/x", "file:/tmp/x", "/tmp"),
    ("curl file:/var/tmp/x", "file:/var/tmp/x", "/var/tmp"),
    ("curl --url=file://localhost/tmp/x", "--url=file://localhost/tmp/x", "/tmp"),
    ("curl -d @/tmp/x http://localhost/", "@/tmp/x", "/tmp"),
    ("curl --data-urlencode n@/tmp/x http://localhost/", "n@/tmp/x", "/tmp"),
    ("curl -F f=@/tmp/x http://localhost/", "f=@/tmp/x", "/tmp"),
    ("gcc @/tmp/opts", "@/tmp/opts", "/tmp"),
]


@pytest.mark.parametrize("command,word,directory", PREFIXED)
def test_a_path_behind_a_type_or_scheme_prefix_is_refused(command, word, directory,
                                                          tmp_path):
    _assert_refused(command, tmp_path, repr(word), directory)


@pytest.mark.parametrize("command", [
    f"klist FILE:{HOME}/cache",
    f"kinit -c DIR::{HOME}/cc/tkt user@EXAMPLE.ORG",
    "klist KEYRING:persistent:1000",
    "klist KCM:1000",
    "kinit -c MEMORY:x user@EXAMPLE.ORG",
    f"sqlite3 file:{HOME}/x.db",
    f"curl file://localhost{HOME}/x",
    f"curl -d @{HOME}/x http://localhost/",
    "scp /home/user/d/notes.txt host:/tmp/x",
    "scp /home/user/d/notes.txt user@host:/tmp/x",
])
def test_a_prefix_naming_another_place_is_unchanged(command, tmp_path):
    _assert_unchanged(command, tmp_path)


def test_curls_content_from_a_file_is_a_shell_construct_refused_before_any_card():
    # curl -F name=<file reads the file's content; the < is refused as a shell
    # construct before any reading of where it points.
    assert _describe("curl -F 'f=</tmp/x' http://localhost/").kind == "shell_refused"


# ── A path in a command line carried at any depth ──

def _nested(command: str, times: int) -> str:
    for _ in range(times):
        command = "sh -c " + shlex.quote(command)
    return command


@pytest.mark.parametrize("times", [1, 3, 4, 6])
def test_a_path_in_a_command_line_carried_at_any_depth_is_named(times, tmp_path):
    _assert_refused(_nested("cat /tmp/x", times), tmp_path, "'/tmp/x' names /tmp")


def test_a_command_line_carried_four_deep_naming_no_such_path_is_unchanged(tmp_path):
    _assert_unchanged(_nested(f"cat {HOME}/x", 4), tmp_path)


def test_a_whitespace_shlex_keeps_ends_the_reading():
    # str.isspace is true of a no-break space and a vertical tab; shlex splits at
    # neither, so the word comes back whole, read once.
    assert safety.names_private_tmp(["sh", "-c", "cat\u00a0x", "y\x0bz"]) is None


# ── Work files: of the autoconf family only autoupdate --debug keeps one ──

#: The autoconf family's rows moved from the class table: autom4te, autoheader
#: and autoreconf make their temporary directory before they read --debug, so it
#: is removed as always, and autoconf and autoscan make none of their own
#: (autoconf 2.72, measured with TMPDIR a fresh directory: nothing left by any of
#: the five, one directory left by autoupdate -d).
WORK_FILES = [
    "autoconf -d", "autoconf --debug", "autoconf --deb", "autoconf -vd", "autoconf",
    "autoconf -Id", "autoconf -d --help", f"env TMPDIR={HOME} autoconf -d",
    "autoheader -d", "autoheader", "autom4te -d -l autoconf configure.ac",
    "autom4te -l autoconf configure.ac", "autoreconf -d -i", "autoreconf -fid",
    "autoreconf -fi", "autoscan -d", "autoscan",
]


@pytest.mark.parametrize("command", WORK_FILES)
def test_a_run_that_keeps_nothing_in_the_assistants_tmp_is_unchanged(command, tmp_path):
    _assert_unchanged(command, tmp_path)


def test_the_class_table_no_longer_holds_the_five():
    assert not {"autoconf", "autoheader", "autom4te", "autoreconf",
                "autoscan"} & set(safety._TMP_DEFAULT_RULES)


@pytest.mark.parametrize("command", ["autoupdate -d", "autoupdate --debug"])
def test_autoupdates_debug_run_keeps_its_directory_and_is_refused(command, tmp_path):
    _assert_refused(command, tmp_path, "autoupdate", "/tmp")


# ── A TMPDIR read by each program's own test ──

#: Each program of the class table that takes its directory from the
#: environment, a form of it that keeps its files there, and how it tests a
#: value: C's getenv and *env and a shell's ${TMPDIR:-/tmp} pass over an empty
#: one (mktemp, alsa-info.sh, xmlto); Perl's || an empty one and 0 (scan-build
#: 156); Perl's File::Spec->tmpdir and Python's tempfile test the directory
#: itself when they run (glilypond, autoupdate, samba-tool); OpenSSH's
#: mktemp_proto takes any value that fits its buffer (ssh-agent, misc.c);
#: ldapsearch the first that is set, an empty one /tmp (ldapsearch.c).
TMPDIR_FORMS = [
    ("mktemp", "taken"),
    ("alsa-info.sh", "taken"),
    ("xmlto --noclean man notes.xml", "taken"),
    ("scan-build make", "perl-or"),
    ("glilypond notes.groff", "tested"),
    ("autoupdate -d", "tested"),
    (f"samba-tool gpo fetch {GPO}", "tested"),
    ("ssh-agent -T", "set"),
    ("ldapsearch -t uid=x", "first-set"),
]

#: Empty, 0, missing, unwritable and relative, and what each test makes of each:
#: "/tmp" (refused, naming it), UNREAD (refused as not read) or None (another
#: place: unchanged).
TMPDIR_VALUES = ["", "0", "/nonexistent", "/proc", "rel"]
TMPDIR_ANSWERS = {
    "taken": ["/tmp", None, None, None, None],
    "perl-or": ["/tmp", "/tmp", None, None, None],
    "tested": ["/tmp", UNREAD, UNREAD, UNREAD, UNREAD],
    "set": [None, None, None, None, None],
    "first-set": ["/tmp", None, None, None, None],
}
TMPDIR_CELLS = [(f"env TMPDIR={value} {form}", answer)
                for form, test in TMPDIR_FORMS
                for value, answer in zip(TMPDIR_VALUES, TMPDIR_ANSWERS[test])]


def _assert_answer(command, answer, tmp_path):
    if answer is None:
        _assert_unchanged(command, tmp_path)
    else:
        words = command.split()
        if words[0] == "env":
            words = [w for w in words[1:] if "=" not in w]
        _assert_refused(command, tmp_path, words[0], answer)


@pytest.mark.parametrize("command,answer", TMPDIR_CELLS)
def test_a_tmpdir_is_read_by_the_programs_own_test(command, answer, tmp_path):
    _assert_answer(command, answer, tmp_path)


#: ssh-agent's socket directory is "$TMPDIR/ssh-XXXXXXXXXXXX" in a PATH_MAX
#: buffer: a TMPDIR of 4079 bytes or more does not fit, and it takes /tmp.
_FITS = HOME + "/" + "a" * (4078 - len(HOME) - 1)


@pytest.mark.parametrize("command,answer", [
    (f"env TMPDIR= TMP={HOME} ldapsearch -t uid=x", "/tmp"),
    (f"env TMP= TEMP={HOME} ldapsearch -t uid=x", "/tmp"),
    (f"env TEMP={HOME} ldapsearch -t uid=x", None),
    (f"env TMPDIR=0 TEMP={HOME} scan-build make", None),
    ("env TMPDIR=0 TEMP=0 TMP=0 scan-build make", "/tmp"),
    (f"env TEMP={HOME} samba-tool gpo fetch {GPO}", UNREAD),
    (f"env TMPDIR= TEMP= TMP= samba-tool gpo fetch {GPO}", "/tmp"),
    (f"env TMPDIR={_FITS} ssh-agent -T", None),
    (f"env TMPDIR={_FITS}a ssh-agent -T", "/tmp"),
])
def test_the_order_and_the_bounds_of_each_programs_own_test(command, answer, tmp_path):
    _assert_answer(command, answer, tmp_path)


# ── tmux: a server under the assistant's own /tmp ──

#: tmux 3.6b's server listens in tmux-UID under the first of $TMUX_TMPDIR and
#: /tmp that resolves (tmux.c make_label: realpath, so an empty or missing
#: TMUX_TMPDIR is passed over and any other is tested when it runs), unless -S
#: names its socket; -V and -h print and exit before any server. A server under
#: the assistant's /tmp is one the person can never reach.
@pytest.mark.parametrize("command,answer", [
    ("tmux", "/tmp"),
    ("tmux ls", "/tmp"),
    ("tmux new-session -d", "/tmp"),
    ("tmux kill-server", "/tmp"),
    ("tmux -L work ls", "/tmp"),
    ("tmux -N ls", "/tmp"),
    ("tmux -c 'echo x'", "/tmp"),
    ("env TMUX_TMPDIR= tmux ls", "/tmp"),
    (f"env TMUX_TMPDIR={HOME} tmux ls", UNREAD),
    ("env TMUX_TMPDIR=/nonexistent tmux ls", UNREAD),
    ("tmux -V", None),
    ("tmux -h", None),
    (f"tmux -S {HOME}/s ls", UNREAD),
    (f"tmux -S {HOME}/s new-session -d 'mktemp -d'", UNREAD),
])
def test_a_tmux_server_under_the_assistants_tmp_is_refused(command, answer, tmp_path):
    _assert_answer(command, answer, tmp_path)


# ── Runners the reader and the classifier read alike ──

#: Each runner of the shared table (safety._RUNNER_SPECS) as one form of it
#: before the command it runs, its own options in it; None where its grammar is
#: not read and a command it carries is refused by name.
RUNNER_FORMS = {
    "setarch": "setarch x86_64 -R",
    "i386": "i386",
    "linux32": "linux32 --3gb",
    "linux64": "linux64",
    "uname26": "uname26",
    "x86_64": "x86_64 --addr-no-randomize",
    "prlimit": "prlimit --nofile=64 -n64 -o RESOURCE",
    "aa-exec": "aa-exec -p unconfined --",
    "coresched": "coresched new -t pid --",
    "dbus-run-session": f"dbus-run-session --config-file {HOME}/s.conf --",
    "dbus-launch": f"dbus-launch --exit-with-session --config-file {HOME}/s.conf",
    "enosys": "enosys -s read",
    "msgexec": f"msgexec -i {HOME}/n.po",
    "padsp": "padsp -n notes",
    "pasuspender": "pasuspender -s server --",
    "pipesz": "pipesz -s 4096 -i --",
    "run-with-aspell": "run-with-aspell",
    "systemd-cat": "systemd-cat -t notes --priority info",
    "systemd-inhibit": "systemd-inhibit --what=sleep --why notes",
    "systemd-pty-forward": "systemd-pty-forward --title notes",
    "systemd-socket-activate": "systemd-socket-activate -l 4444 --fdname=x",
    "unbuffer": "unbuffer -p",
    "ssh-agent": "ssh-agent -t 60",
    "capsh": "capsh --print --",
    **dict.fromkeys(("parallel", "sem", "niceload", "dislocate", "autoexpect", "screen")),
}
READ_RUNNERS = [r for r, form in RUNNER_FORMS.items() if form]
UNREAD_RUNNERS = [r for r, form in RUNNER_FORMS.items() if not form]


def _run(runner: str, command: str) -> str:
    form = RUNNER_FORMS[runner]
    if runner == "capsh":
        return f"{form} -c {shlex.quote(command)}"
    return f"{form or runner} {command}"


def test_the_runner_table_is_one_for_the_reader_and_the_classifier():
    assert set(RUNNER_FORMS) == set(safety._RUNNER_SPECS)
    assert {r for r, spec in safety._RUNNER_SPECS.items() if spec is None} == set(
        UNREAD_RUNNERS)


@pytest.mark.parametrize("runner", READ_RUNNERS)
def test_the_command_a_runner_runs_is_read_by_the_reader_and_the_classifier(runner, tmp_path):
    _assert_refused(_run(runner, "mktemp -d"), tmp_path, "mktemp", "/tmp")
    assert safety.classify_command(_run(runner, "sudo id")) is SafetyTier.BLOCKED
    assert safety.classify_command(_run(runner, "ls")) is SafetyTier.CONFIRM
    _assert_unchanged(_run(runner, f"ls {HOME}"), tmp_path)


@pytest.mark.parametrize("runner", UNREAD_RUNNERS)
def test_a_runner_whose_grammar_is_not_read_is_refused_by_name(runner, tmp_path):
    _assert_refused(_run(runner, "mktemp -d"), tmp_path, runner, UNREAD)
    assert safety.classify_command(_run(runner, "ls")) is SafetyTier.CONFIRM


@pytest.mark.parametrize("command,runner", [
    ("setarch x86_64 --bogus mktemp -d", "setarch"),
    ("setarch x86_64 -Q mktemp -d", "setarch"),
    ("systemd-cat --bogus mktemp -d", "systemd-cat"),
    ("prlimit -z mktemp -d", "prlimit"),
    ("systemd-inhibit --list=x mktemp -d", "systemd-inhibit"),
    ("capsh --print == mktemp -d", "capsh"),
    ("capsh mktemp -d", "capsh"),
])
def test_an_option_a_runner_does_not_name_is_refused_as_not_read(command, runner, tmp_path):
    _assert_refused(command, tmp_path, runner, UNREAD)


@pytest.mark.parametrize("command", [
    "setarch --list", "setarch x86_64", "systemd-inhibit --list", "capsh --print",
    "prlimit --nofile=64 -p 1", "ssh-agent -t 60", "parallel", "screen",
])
def test_a_runner_running_nothing_is_unchanged(command, tmp_path):
    _assert_unchanged(command, tmp_path)


def test_capsh_runs_the_shell_it_is_given():
    assert safety.default_in_private_tmp(
        ["capsh", "--shell=/bin/sh", "--", "-c", "mktemp -d"]) == ("mktemp", "/tmp")
