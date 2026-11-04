# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A held program whose own default is the assistant's /tmp is refused before any card.

A command's service has a /tmp and a /var/tmp of the assistant's own, never the
person's (intergen/tool_process.py), and a command naming a path there is refused
before any card. A program can reach either directory with no word naming it:
mktemp with no directory creates its file under /tmp and prints a path the person
cannot find, scan-build writes its reports there, the Kerberos tools keep the
person's tickets in FILE:/tmp/krb5cc_<uid>, and an option such as xmlto --noclean
or autoconf --debug keeps a program's temporary files there. A tool's service
starts with no TMPDIR, TMP, TEMP or KRB5CCNAME, so each program's own default is
the one it takes.

Each such program is now read by its own option grammar, and a command whose
program would read or write under /tmp or /var/tmp by its own default is refused
before any card and by the executor, in the words that say the assistant's /tmp is
its own. A spelling whose option, operand or environment names another place is
unchanged. The table is the enumeration's: every program with such a default on
the reference machine, each spelling's directory read from the program's own code
or measured on the real program (mktemp -u, ssh-agent -T, klist).

Nothing is executed: the registry's tools and the privileged dispatch are
recorders, and the executor's launch is faked at subprocess.run.
"""

from __future__ import annotations

from unittest import mock

import pytest

from intergen import safety, tool_process
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tool_registry import describe_call
from intergen.tools import run_command as run_command_module
from intergen.tools.run_command import RunCommandTool
from intergen.tests.test_a_path_in_the_assistants_tmp_is_refused_before_any_card import (
    CELLS, PRIVATE_TMP_WORDS, _Launches, _Recorders, _assert_refused_before_any_card)

HOME = "/home/user/d"
GPO = "{31B2F340-016D-11D2-945F-00C04FB984F9}"

#: (program, command, the directory its default reaches, or None when a word or
#: the environment names another place). Each program's spellings: its default,
#: the default through the wrappers a command line carries it in, and the options,
#: operands and assignments that name another place.
ROWS = [
    # mktemp (coreutils 9.10): no TEMPLATE, -t, or -p/--tmpdir naming no
    # directory take $TMPDIR, else /tmp; the last -p or --tmpdir wins.
    ("mktemp", "mktemp", "/tmp"),
    ("mktemp", "mktemp -d", "/tmp"),
    ("mktemp", "mktemp -u", "/tmp"),
    ("mktemp", "mktemp -q", "/tmp"),
    ("mktemp", "mktemp -dq", "/tmp"),
    ("mktemp", "mktemp --directory", "/tmp"),
    ("mktemp", "mktemp --di", "/tmp"),
    ("mktemp", "mktemp --dry-run", "/tmp"),
    ("mktemp", "mktemp -t notes.XXXXXX", "/tmp"),
    ("mktemp", "mktemp --tmpdir notes.XXXXXX", "/tmp"),
    ("mktemp", "mktemp -p '' notes.XXXXXX", "/tmp"),
    ("mktemp", f"mktemp -p {HOME} --tmpdir", "/tmp"),
    ("mktemp", "mktemp --suffix .txt", "/tmp"),
    ("mktemp", "mktemp --s=.txt", "/tmp"),
    ("mktemp", "/usr/bin/mktemp -d", "/tmp"),
    ("mktemp", "env mktemp -d", "/tmp"),
    ("mktemp", "env -i mktemp", "/tmp"),
    ("mktemp", "env TMPDIR= mktemp", "/tmp"),
    ("mktemp", f"env TMPDIR={HOME} env -u TMPDIR mktemp", "/tmp"),
    ("mktemp", f"env TMPDIR={HOME} env -i mktemp", "/tmp"),
    ("mktemp", "env -S'mktemp -d'", "/tmp"),
    ("mktemp", "sh -c 'mktemp -d'", "/tmp"),
    ("mktemp", "bash -c mktemp", "/tmp"),
    ("mktemp", "sh -c 'TMPDIR= mktemp'", "/tmp"),
    ("mktemp", "nice -n 5 mktemp", "/tmp"),
    ("mktemp", "timeout 5 mktemp -d", "/tmp"),
    ("mktemp", "nohup mktemp", "/tmp"),
    ("mktemp", "watch -n 1 mktemp", "/tmp"),
    ("mktemp", "xargs mktemp", "/tmp"),
    ("mktemp", f"mktemp -p {HOME}", None),
    ("mktemp", f"mktemp -p{HOME}", None),
    ("mktemp", f"mktemp -dp {HOME}", None),
    ("mktemp", f"mktemp --tmpdir={HOME}", None),
    ("mktemp", f"mktemp --tmp={HOME}", None),
    ("mktemp", f"mktemp {HOME}/notes.XXXXXX", None),
    ("mktemp", "mktemp notes.XXXXXX", None),
    ("mktemp", "mktemp -- notes.XXXXXX", None),
    ("mktemp", f"mktemp notes.XXXXXX -p {HOME}", None),
    ("mktemp", f"mktemp -t -p {HOME} notes.XXXXXX", None),
    ("mktemp", f"env TMPDIR={HOME} mktemp", None),
    ("mktemp", f"env TMPDIR={HOME} mktemp -t notes.XXXXXX", None),
    ("mktemp", f"sh -c 'TMPDIR={HOME} mktemp'", None),
    ("mktemp", "mktemp notes.XXXXXX other.XXXXXX", None),
    ("mktemp", "mktemp --help", None),
    ("mktemp", "mktemp --version", None),
    # scan-build: no -o writes its reports under $TMPDIR, $TEMP, $TMP, else /tmp;
    # its own options end at the build command.
    ("scan-build", "scan-build make", "/tmp"),
    ("scan-build", "scan-build -v make", "/tmp"),
    ("scan-build", "scan-build --use-cc gcc make", "/tmp"),
    ("scan-build", "scan-build -enable-checker alpha.core make", "/tmp"),
    ("scan-build", "scan-build gcc -o notes notes.c", "/tmp"),
    ("scan-build", "env scan-build make", "/tmp"),
    ("scan-build", f"scan-build -o {HOME}/reports make", None),
    ("scan-build", f"env TMPDIR={HOME} scan-build make", None),
    ("scan-build", "scan-build --help", None),
    # The Kerberos tools (krb5 1.22.2): the library's compiled default cache is
    # FILE:/tmp/krb5cc_<uid> (no /etc/krb5.conf names another); -c, klist's
    # operand and KRB5CCNAME name another; klist -k reads a keytab.
    ("kinit", "kinit", "/tmp"),
    ("kinit", "kinit user@EXAMPLE.ORG", "/tmp"),
    ("kinit", f"kinit -k -t {HOME}/user.keytab user@EXAMPLE.ORG", "/tmp"),
    ("kinit", f"kinit -c FILE:{HOME}/cache user@EXAMPLE.ORG", None),
    ("kinit", f"kinit -cFILE:{HOME}/cache user@EXAMPLE.ORG", None),
    ("kinit", f"env KRB5CCNAME=FILE:{HOME}/cache kinit user@EXAMPLE.ORG", None),
    ("klist", "klist", "/tmp"),
    ("klist", "klist -c", "/tmp"),
    ("klist", "klist -l", "/tmp"),
    ("klist", "klist -A", "/tmp"),
    ("klist", "sh -c klist", "/tmp"),
    ("klist", f"klist FILE:{HOME}/cache", None),
    ("klist", "klist -k", None),
    ("klist", "klist -V", None),
    ("klist", f"env KRB5CCNAME=FILE:{HOME}/cache klist", None),
    ("kdestroy", "kdestroy", "/tmp"),
    ("kdestroy", "kdestroy -A", "/tmp"),
    ("kdestroy", "kdestroy -p user@EXAMPLE.ORG", "/tmp"),
    ("kdestroy", f"kdestroy -c FILE:{HOME}/cache", None),
    ("kswitch", "kswitch -p user@EXAMPLE.ORG", "/tmp"),
    ("kswitch", f"kswitch -c FILE:{HOME}/cache", None),
    ("kvno", "kvno host/server.example.org", "/tmp"),
    ("kvno", f"kvno -c FILE:{HOME}/cache host/server.example.org", None),
    # dbus-cleanup-sockets: no directory takes its compiled /tmp.
    ("dbus-cleanup-sockets", "dbus-cleanup-sockets", "/tmp"),
    ("dbus-cleanup-sockets", f"dbus-cleanup-sockets {HOME}", None),
    ("dbus-cleanup-sockets", "dbus-cleanup-sockets --help", None),
    # xfs_copy: its log is /var/tmp/xfs_copy.log.XXXXXX unless -L.
    ("xfs_copy", f"xfs_copy {HOME}/a.img {HOME}/b.img", "/var/tmp"),
    ("xfs_copy", f"xfs_copy -d {HOME}/a.img {HOME}/b.img", "/var/tmp"),
    ("xfs_copy", f"xfs_copy -L {HOME}/copy.log {HOME}/a.img {HOME}/b.img", None),
    ("xfs_copy", "xfs_copy -V", None),
    # xfs_fsr: with no filesystem or file it keeps /var/tmp/.fsrlast_xfs unless -f.
    ("xfs_fsr", "xfs_fsr", "/var/tmp"),
    ("xfs_fsr", "xfs_fsr -v -t 60", "/var/tmp"),
    ("xfs_fsr", f"xfs_fsr {HOME}/notes.txt", None),
    ("xfs_fsr", f"xfs_fsr -f {HOME}/leftoff", None),
    ("xfs_fsr", "xfs_fsr -V", None),
    # alsa-info.sh: its report is made by mktemp -t unless --output names it;
    # --debug keeps its working directory there; --update and --pastebin fetch
    # the script there; --stdout, --about and the help remove what they made.
    ("alsa-info.sh", "alsa-info.sh", "/tmp"),
    ("alsa-info.sh", "alsa-info.sh --no-upload", "/tmp"),
    ("alsa-info.sh", "alsa-info.sh --upload", "/tmp"),
    ("alsa-info.sh", "alsa-info.sh --update", "/tmp"),
    ("alsa-info.sh", f"alsa-info.sh --output {HOME}/alsa.txt --debug", "/tmp"),
    ("alsa-info.sh", "alsa-info.sh --debug --stdout", "/tmp"),
    ("alsa-info.sh", f"alsa-info.sh --output {HOME}/alsa.txt", None),
    ("alsa-info.sh", f"alsa-info.sh --no-upload --output {HOME}/alsa.txt", None),
    ("alsa-info.sh", "alsa-info.sh --stdout", None),
    ("alsa-info.sh", "alsa-info.sh --help", None),
    # glilypond: its temporary directory, which keeps the EPS files its output
    # names, is under $TMPDIR, else /tmp, unless --temp_dir names one or
    # --eps_dir takes the EPS files out (and --keep_all keeps nothing there).
    ("glilypond", "glilypond notes.groff", "/tmp"),
    ("glilypond", "glilypond --keep_all notes.groff", "/tmp"),
    ("glilypond", f"glilypond -k -e {HOME}/eps notes.groff", "/tmp"),
    ("glilypond", f"glilypond -t {HOME}/work notes.groff", None),
    ("glilypond", f"glilypond --temp_dir={HOME}/work notes.groff", None),
    ("glilypond", f"glilypond --TEMP {HOME}/work notes.groff", None),
    ("glilypond", f"glilypond -e {HOME}/eps notes.groff", None),
    ("glilypond", "glilypond --help", None),
    # samba-tool gpo fetch and gpo backup leave the policy in a directory
    # tempfile makes unless --tmpdir names one; gpo create removes its own.
    ("samba-tool", f"samba-tool gpo fetch {GPO}", "/tmp"),
    ("samba-tool", f"samba-tool gpo backup {GPO} -H ldap://dc.example.org", "/tmp"),
    ("samba-tool", f"samba-tool gpo fetch {GPO} --tmpdir={HOME}/gpo", None),
    ("samba-tool", f"samba-tool gpo fetch {GPO} --tmpdir {HOME}/gpo", None),
    ("samba-tool", "samba-tool gpo create notes", None),
    ("samba-tool", "samba-tool gpo fetch --help", None),
    # ssh-agent (OpenSSH 10.2): -T binds its socket under $TMPDIR, else /tmp;
    # -a names the socket; its options end at the command it runs.
    ("ssh-agent", "ssh-agent -T", "/tmp"),
    ("ssh-agent", "ssh-agent -sT", "/tmp"),
    ("ssh-agent", "ssh-agent -T -t 3600", "/tmp"),
    ("ssh-agent", "ssh-agent", None),
    ("ssh-agent", f"ssh-agent -T -a {HOME}/agent.sock", None),
    ("ssh-agent", "ssh-agent -k", None),
    ("ssh-agent", "ssh-agent true -T", None),
    # ldapsearch -t writes the values it fetches under $TMPDIR, $TMP, $TEMP,
    # else /tmp, unless -T names a directory.
    ("ldapsearch", "ldapsearch -t uid=x", "/tmp"),
    ("ldapsearch", "ldapsearch -tt uid=x", "/tmp"),
    ("ldapsearch", "ldapsearch -x -LLL -t uid=x jpegPhoto", "/tmp"),
    ("ldapsearch", "ldapsearch uid=x -t", "/tmp"),
    ("ldapsearch", f"ldapsearch -t -T {HOME} uid=x", None),
    ("ldapsearch", f"ldapsearch -t -T{HOME} uid=x", None),
    ("ldapsearch", "ldapsearch -b -t uid=x", None),
    ("ldapsearch", "ldapsearch uid=x", None),
    # xmlto --noclean keeps its temporary files under $TMPDIR, else /tmp.
    ("xmlto", "xmlto --noclean man notes.xml", "/tmp"),
    ("xmlto", "xmlto --noc man notes.xml", "/tmp"),
    ("xmlto", "xmlto man notes.xml --noclean", "/tmp"),
    ("xmlto", "xmlto man notes.xml", None),
    ("xmlto", f"xmlto -o {HOME} man notes.xml", None),
    ("xmlto", f"env TMPDIR={HOME} xmlto --noclean man notes.xml", None),
    # The autoconf family: --debug keeps the temporary directory each makes
    # under $TMPDIR, else /tmp.
    ("autoconf", "autoconf -d", "/tmp"),
    ("autoconf", "autoconf --debug", "/tmp"),
    ("autoconf", "autoconf --deb", "/tmp"),
    ("autoconf", "autoconf -vd", "/tmp"),
    ("autoconf", "autoconf", None),
    ("autoconf", "autoconf -Id", None),
    ("autoconf", "autoconf -d --help", None),
    ("autoconf", f"env TMPDIR={HOME} autoconf -d", None),
    ("autoheader", "autoheader -d", "/tmp"),
    ("autoheader", "autoheader", None),
    ("autom4te", "autom4te -d -l autoconf configure.ac", "/tmp"),
    ("autom4te", "autom4te -l autoconf configure.ac", None),
    ("autoreconf", "autoreconf -d -i", "/tmp"),
    ("autoreconf", "autoreconf -fid", "/tmp"),
    ("autoreconf", "autoreconf -fi", None),
    ("autoscan", "autoscan -d", "/tmp"),
    ("autoscan", "autoscan", None),
    ("autoupdate", "autoupdate -d", "/tmp"),
    ("autoupdate", "autoupdate", None),
    # foomatic-rip -v writes its debugging log as /tmp/foomatic-rip-XXXXXX.log.
    ("foomatic-rip", "foomatic-rip -v", "/tmp"),
    ("foomatic-rip", f"foomatic-rip -v -p {HOME}/printer.ppd notes.ps", "/tmp"),
    ("foomatic-rip", f"foomatic-rip -p {HOME}/printer.ppd notes.ps", None),
]

PROGRAMS = {
    "mktemp", "scan-build", "kinit", "klist", "kdestroy", "kswitch", "kvno",
    "dbus-cleanup-sockets", "xfs_copy", "xfs_fsr", "alsa-info.sh", "glilypond",
    "samba-tool", "ssh-agent", "ldapsearch", "xmlto", "autoconf", "autoheader",
    "autom4te", "autoreconf", "autoscan", "autoupdate", "foomatic-rip",
}
REFUSED = [r for r in ROWS if r[2]]
UNCHANGED = [r for r in ROWS if not r[2]]


def _ids(rows):
    return [r[1] for r in rows]


@pytest.fixture(autouse=True)
def _no_kerberos_configuration(tmp_path, monkeypatch):
    """The reference machine's Kerberos: no configuration file, so the library's
    compiled default cache (klist measured reading /tmp/krb5cc_1000)."""
    monkeypatch.setattr(safety, "_KRB5_CONFIG", str(tmp_path / "no-krb5.conf"),
                        raising=False)


def _describe(command: str):
    call = ToolCall(name="run_command", arguments={"command": command},
                    source_of_request=Provenance.USER_DIRECT)
    return describe_call(call, RunCommandTool())


def _execute(command: str, tmp_path):
    """The executor's own answer, its launch faked at subprocess.run."""
    paths = (tmp_path / "dispatch-key", tmp_path / "web-token")
    for path in paths:
        path.write_text("fake\n", encoding="utf-8")
    (tmp_path / "units").mkdir(exist_ok=True)
    launches = _Launches(str(tmp_path / "units"))
    with mock.patch.object(tool_process, "credential_paths", return_value=paths), \
            mock.patch.object(run_command_module.shutil, "which",
                              lambda name, path=None: f"/usr/bin/{name}"), \
            mock.patch("subprocess.run", launches):
        result = RunCommandTool().execute({"command": command})
    return result, launches.launched


def test_every_program_the_reader_reads_has_its_rows():
    assert {r[0] for r in ROWS} == PROGRAMS
    assert set(getattr(safety, "_TMP_DEFAULT_RULES", {})) == PROGRAMS
    assert len(ROWS) == 156 and len(REFUSED) == 86 and len(UNCHANGED) == 70


@pytest.mark.parametrize("program,command,directory", ROWS, ids=_ids(ROWS))
def test_every_spelling_is_held_for_the_persons_consent(program, command, directory):
    assert safety.classify_command(command).value == "confirm"
    assert not safety.command_needs_root(command)


@pytest.mark.parametrize("program,command,directory", REFUSED, ids=_ids(REFUSED))
def test_a_default_in_the_assistants_tmp_is_refused_before_any_card(
        program, command, directory):
    act = _describe(command)
    assert (act.kind, act.words) == ("private_tmp", PRIVATE_TMP_WORDS), act
    assert program in act.refusal and directory in act.refusal, act


@pytest.mark.parametrize("program,command,directory", REFUSED, ids=_ids(REFUSED))
def test_the_executor_refuses_it_and_starts_no_process(
        program, command, directory, tmp_path):
    result, launched = _execute(command, tmp_path)
    assert launched == []
    assert (result.executed, result.outcome, result.refusal) == (
        False, "private_tmp", PRIVATE_TMP_WORDS), result
    assert program in result.content and directory in result.content


@pytest.mark.parametrize("program,command,directory", UNCHANGED, ids=_ids(UNCHANGED))
def test_a_spelling_that_names_another_place_is_unchanged(
        program, command, directory, tmp_path):
    assert _describe(command).kind != "private_tmp", command
    result, launched = _execute(command, tmp_path)
    assert result.outcome != "private_tmp", result
    assert launched and launched[0][0] == tool_process.SYSTEMD_RUN, launched


@pytest.mark.parametrize("default,directory", [
    ("KEYRING:persistent:%{uid}", None),
    (f"DIR:{HOME}/krb5cc", None),
    ("FILE:/tmp/krb5cc_%{uid}", "/tmp"),
    ("DIR:/var/tmp/krb5cc", "/var/tmp"),
])
def test_the_kerberos_tools_take_the_configurations_default_cache(
        default, directory, tmp_path, monkeypatch):
    conf = tmp_path / "krb5.conf"
    conf.write_text("[libdefaults]\n    default_realm = EXAMPLE.ORG\n"
                    f"    default_ccache_name = {default}\n", encoding="utf-8")
    monkeypatch.setattr(safety, "_KRB5_CONFIG", str(conf), raising=False)
    for command in ("klist", "kinit user@EXAMPLE.ORG", "kdestroy"):
        act = _describe(command)
        if directory is None:
            assert act.kind != "private_tmp", act
        else:
            assert act.kind == "private_tmp" and directory in act.refusal, act


@pytest.mark.parametrize("program", sorted(PROGRAMS))
@pytest.mark.parametrize("ingress,declared", CELLS)
def test_through_the_registry_no_card_is_shown(program, ingress, declared, monkeypatch):
    command = next(r[1] for r in REFUSED if r[0] == program)
    rec = _Recorders(monkeypatch, "allow_once")
    call, result = rec.run("run_command", {"command": command}, ingress, declared)
    _assert_refused_before_any_card(rec, call, result)
