"""Which logins were refused, who logged in last and whether somebody got in is
read from this machine's own records. No answer says that nobody got in, and a
typed name that is no account here, which may be a password, is never told.

The lines of the log are those that OpenSSH 10.2 and pam_unix write; the walk is
the tree's own on both floors, its namer a stand-in, its records constructed."""

from __future__ import annotations

from datetime import datetime
import json
import random
import re
import subprocess
from types import SimpleNamespace

import pytest

from intergen import request_asked, route_dispatch as rd
from intergen.class_routes import logins as route, this_system
from intergen.readings import logins
from intergen.tests.routing_suite import harness
from intergen.tests.test_a_kind_of_request_goes_to_its_routes_or_back_to_the_ladder import _kinds, _namer

START = 1798000000
PASSWORD = "Tr0ub4dor from 1.2.3.4 port 5"


def _ssh(pid, *lines):  # noqa: ANN001, ANN002, ANN202
    return [("sshd-session", pid, line) for line in lines]


# The program and the account that the journal holds for a line, by the name that the line gives itself: as journald 259 writes them on InterGenOS.
WRITER = {"sshd-session": ("/usr/libexec/sshd-session", "0"), "gdm-password]": ("/usr/libexec/gdm-session-worker", "0"), "sudo": ("/usr/bin/sudo", "1000"),
          "su": ("/usr/bin/su", "1000"), "polkit-agent-helper-1": ("/usr/lib/polkit-1/polkit-agent-helper-1", "1000"), "login": ("/usr/bin/login", "0")}
KEY = "ssh2: ED25519 SHA256:gPhjN3SOhMBQlHGMalSOEtTXzifqk7VDuUMrWESMWNY"
PAM = "authentication failure; logname={} uid=0 euid=0 tty={} ruser= rhost={}"
LINES = (
    # a password, a name that is no account and holds what looks like an address
    *_ssh(11, f"Invalid user {PASSWORD} from 203.0.113.7 port 52302",
          "pam_unix(sshd:auth): check pass; user unknown", "pam_unix(sshd:auth): " + PAM.format("", "ssh", "203.0.113.7"),
          f"Failed password for invalid user {PASSWORD} from 203.0.113.7 port 52302 ssh2",
          f"Failed password for invalid user {PASSWORD} from 203.0.113.7 port 52302 ssh2",
          f"Connection closed by invalid user {PASSWORD} 203.0.113.7 port 52302 [preauth]"),
    # keys alone: refused once, however many keys were offered
    *_ssh(12, f"Failed publickey for root from 203.0.113.7 port 52276 {KEY}", f"Failed publickey for root from 203.0.113.7 port 52276 {KEY}",
          "Connection closed by authenticating user root 203.0.113.7 port 52276 [preauth]"),
    # a key that was refused before the right one is no refused login
    *_ssh(13, f"Failed publickey for anna from 198.51.100.9 port 40000 {KEY}", f"Accepted publickey for anna from 198.51.100.9 port 40000 {KEY}"),
    # a password mistyped once, then right
    *_ssh(14, "Failed password for anna from 198.51.100.9 port 40002 ssh2", "Accepted password for anna from 198.51.100.9 port 40002 ssh2"),
    ("gdm-password]", 20, "pam_unix(gdm-password:auth): " + PAM.format("anna", "/dev/tty1", "") + "  user=anna"),
    ("gdm-password]", 21, "pam_unix(gdm-password:auth): " + PAM.format("", "/dev/tty1", "") + " "),
    ("sudo", 30, "pam_unix(sudo:auth): " + PAM.format("anna", "/dev/pts/1", "") + "  user=anna"),
    ("sudo", 30, "pam_unix(sudo:auth): 2 more authentication failures; logname=anna uid=1000 euid=0 tty=/dev/pts/1 ruser=anna rhost=  user=anna"),
    ("sudo", 30, "    anna : 3 incorrect password attempts ; TTY=pts/1 ; PWD=/home/anna ; USER=root ; COMMAND=/usr/bin/true"),
)
LAST = """anna     pts/0        2026-12-21T19:34:53+00:00 - 2026-12-21T19:35:19+00:00  (00:00)     198.51.100.9
anna     tty2         2026-12-16T04:25:24+00:00   still logged in                        tty2
anna     seat0        2026-12-16T04:25:24+00:00   still logged in                        login screen
reboot   system boot  2026-12-16T04:24:39+00:00   still running                          6.18.51-igos-11
anna     tty2         2026-12-06T15:14:19+00:00 - 2026-12-13T21:56:20+00:00 (7+06:42)    tty2

wtmp begins 2026-10-27T06:02:01+00:00
"""


@pytest.fixture
def machine(monkeypatch, tmp_path):  # noqa: ANN001, ANN201
    """A root with an account anna, and its journal and record of logins; ``lines`` are the journal's."""
    held = SimpleNamespace(root=tmp_path, lines=LINES, last=LAST, code=0, error="", asked=[], since=START - 86400, own=START - 86400)
    for path, text in (("etc/machine-id", "abc\n"), ("etc/passwd", "root:x:0:0::/root:/bin/sh\nanna:x:1000:1000::/home/anna:/bin/sh\n"),
                       ("var/log/journal/abc/system.journal", ""), ("var/log/journal/abc/user-1000.journal", ""), ("var/log/wtmp", "x")):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)

    def child(argv, *, seconds):  # noqa: ANN001, ANN202, ARG001
        held.asked.append(argv)
        if argv[0].endswith("last"):
            return subprocess.CompletedProcess(argv, 0, held.last, "")
        entries = []
        for at, (who, pid, said, *writer) in enumerate(held.lines):
            program, uid = writer or WRITER[who]
            entries.append({"__REALTIME_TIMESTAMP": str((START + 60 * at) * 10**6), "SYSLOG_IDENTIFIER": who, "_PID": str(pid), "MESSAGE": said, "_UID": uid,
                            **({"_EXE": program} if program else {})})
        # An account's own lines stand in its own journal: --system leaves them out.
        entries = [entry for entry in entries if entry["_UID"] == "0" or "--system" not in argv]
        if "--lines=+1" in argv:
            entries = [{"__REALTIME_TIMESTAMP": str((held.own if "_UID=1000" in argv else held.since) * 10**6)}]
        elif not entries:
            return subprocess.CompletedProcess(argv, 1, "", "")
        return subprocess.CompletedProcess(argv, held.code, "\n".join(map(json.dumps, reversed(entries))), held.error)
    monkeypatch.setattr(logins, "_child", child)
    real = logins.read
    monkeypatch.setattr(logins, "read", lambda _root: real(tmp_path))
    monkeypatch.setattr(this_system, "_logins", lambda _router: "Only your account is logged in: anna, at this machine, since December 16, 04:25.")
    monkeypatch.setattr(route.unit, "read", lambda _root, _name: {"status": "ok", "errors": [], "readings": [{"active_state": "active"}]})
    monkeypatch.setattr(route.ssh, "read", lambda _root: {"status": "ok", "errors": [], "readings": [{"listeners": [
        {"address": address, "port": port} for address, port in (("0.0.0.0", 22), ("::", 22), ("127.0.0.1", 9999), ("0.0.0.0", 631))]}]})
    return held


def _tell(typed, forbids=False, before=()):  # noqa: ANN001, ANN202
    router = SimpleNamespace(_turn_forbids_tools=forbids, _said_before=lambda: before, _direct_answer_result=lambda _typed, text, *_a, **_k: text)
    return route.answer(router, SimpleNamespace(user_input=typed, t0=0.0), typed)


# ------------------------------------------------------------------ the reader

def test_the_refused_tries_and_the_logins_are_read_and_no_unknown_name_is_kept(machine):
    said = logins.read("/")
    rows = [(row["kind"], row["door"], row["account"], row["host"], row["tries"]) for row in said["readings"] if row["kind"] != "since"]
    assert (said["status"], said["errors"]) == ("ok", [])
    assert sorted(rows, key=str) == sorted([
        ("refused", "ssh", None, "203.0.113.7", 2), ("refused", "ssh", "root", "203.0.113.7", 1), ("refused", "ssh", "anna", "198.51.100.9", 1),
        ("let in", "ssh", "anna", "198.51.100.9", 1), ("let in", "ssh", "anna", "198.51.100.9", 1), ("let in", "ssh", "anna", "198.51.100.9", 1),
        ("refused", "gdm-password", "anna", "", 1), ("refused", "gdm-password", None, "", 1), ("refused", "sudo", "anna", "", 1),
        ("refused", "sudo", "anna", "", 2), ("let in", "here", "anna", "", 1), ("let in", "here", "anna", "", 1)], key=str)
    assert "Tr0ub4dor" not in str(said) and "1.2.3.4" not in str(said) and "COMMAND" not in str(said)
    assert [row["at"] for row in said["readings"]] == sorted((row["at"] for row in said["readings"]), reverse=True)


SUDO = tuple(line for line in LINES if line[0] == "sudo")


def test_what_sudo_refused_stands_in_the_accounts_own_journal_and_is_read_there(machine):
    machine.lines = SUDO
    told = _tell("were there any failed logins")
    assert told.startswith("3 tries to log in or to prove a password were refused, by this machine's log, which goes back to December ")
    assert "- 3 with sudo, the last on " in told and ": 3 for anna" in told
    asked = [argv for argv in machine.asked if any(word.startswith("--grep") for word in argv)]
    assert len(asked) == 1 and "--system" not in asked[0]


PLANTED = tuple((who, 70 + at, said, "/usr/bin/logger", "1000") for at, (who, said) in enumerate((
    ("sudo", "pam_unix(sudo:auth): " + PAM.format("anna", "/dev/pts/1", "") + "  user=anna"),
    ("sshd-session", "Failed password for root from 203.0.113.66 port 5 ssh2"), ("sshd-session", "Accepted password for anna from 203.0.113.66 port 6 ssh2"),
    ("sshd-session", "pam_unix(sshd:auth): " + PAM.format("", "ssh", "203.0.113.66")),
    ("gdm-password]", "pam_unix(gdm-password:auth): " + PAM.format("anna", "/dev/tty1", "") + "  user=anna"))))


def test_a_line_that_another_program_wrote_is_no_try_and_no_login(machine):
    machine.lines = PLANTED
    said = logins.read("/")
    assert [(row["kind"], row["tries"]) for row in said["readings"] if row["kind"] in ("refused", "not shown")] == [("not shown", 5)]
    assert "203.0.113.66" not in str(said)
    told = _tell("were there any failed logins")
    assert told.startswith("I count no refused login in this machine's log, which goes back to December ")
    assert "5 lines speak of a login or a refused password, the last on " in told and "so they are not counted." in told and "none over SSH" not in told
    machine.lines = (*LINES, *PLANTED[:1])
    told = _tell("were there any failed logins")
    assert told.startswith("9 tries ") and "\n1 line speaks of a login or a refused password, the last on " in told and "so it is not counted." in told


@pytest.mark.parametrize("who, program, uid, taken", [
    # sudo, su and the helper of the password dialogs are started by an account; the helper by root as well.
    ("sudo", "/usr/bin/sudo", "1000", True), ("su", "/usr/bin/su", "1000", True), ("polkit-1", "/usr/lib/polkit-1/polkit-agent-helper-1", "1000", True),
    ("polkit-1", "/usr/lib/polkit-1/polkit-agent-helper-1", "0", True), ("login", "/usr/bin/login", "0", True),
    ("gdm-password", "/usr/libexec/gdm-session-worker", "0", True), ("cups", "/usr/sbin/cupsd", "0", True),
    # Only root's word, where the program had ended before the journal looked; nobody else's.
    ("gdm-password", None, "0", True), ("sudo", None, "1000", False), ("login", None, "1000", False),
    # A program that says another's door, and one that an account runs by itself.
    ("sudo", "/usr/bin/su", "1000", False), ("login", "/usr/bin/sudo", "1000", False), ("gdm-password", "/usr/libexec/gdm-session-worker", "1000", False),
    ("cups", "/usr/sbin/cupsd", "1000", False), ("login", "/usr/bin/conmon", "0", False), ("sudo", "/home/anna/sudo", "1000", False)])
def test_a_line_counts_for_the_door_whose_own_program_wrote_it(machine, who, program, uid, taken):
    machine.lines = ((who, 40, f"pam_unix({who}:auth): " + PAM.format("anna", "/dev/pts/1", "") + "  user=anna", program, uid),)
    rows = [(row["kind"], row["door"]) for row in logins.read("/")["readings"] if row["kind"] in ("refused", "not shown")]
    assert rows == [("refused", who) if taken else ("not shown", "")]


@pytest.mark.parametrize("program, uid, taken", [("/usr/libexec/sshd-session", "0", True), ("/usr/sbin/sshd", "0", True), ("/usr/libexec/sshd-auth", "0", True),
                                                 (None, "0", True), ("/usr/libexec/sshd-session", "1000", False), (None, "1000", False),
                                                 ("/usr/sbin/rsyslogd", "0", False)])
def test_sshds_lines_are_sshds_own(machine, program, uid, taken):
    machine.lines = (("sshd-session", 41, "Failed password for anna from 198.51.100.9 port 40002 ssh2", program, uid),)
    assert [row["kind"] for row in logins.read("/")["readings"] if row["kind"] in ("refused", "not shown")] == ["refused" if taken else "not shown"]


def test_another_accounts_own_journal_that_may_not_be_read_is_told(machine, monkeypatch):
    (machine.root / "var/log/journal/abc/user-1001.journal").write_text("")
    (machine.root / "var/log/journal/abc/user-1001@0123-45.journal").write_text("")
    machine.lines = ()
    assert "none over SSH, at the login screen, on a text console, with sudo or su" in _tell("were there any failed logins")
    monkeypatch.setattr(logins.os, "access", lambda path, _mode: "user-1001" not in str(path))
    said = logins.read("/")
    assert said["status"] == "unavailable" and [row["path"] for row in said["errors"]] == ["var/log/journal/user-1001.journal"]
    told = _tell("were there any failed logins")
    assert "The own log of another account this account may not read, so what sudo refused there I have not read." in told
    assert "with sudo" not in told and told.startswith("I count no refused login ")


def test_the_reach_is_the_later_beginning_or_each(machine):
    machine.lines = ()
    system, hour, month = (route._at(datetime.fromtimestamp(START - before).astimezone()) for before in (86400, 82800, 40 * 86400))
    for machine.own, later in ((START - 90000, system), (START - 82800, hour)):
        assert f"which goes back to {later}: none over SSH" in _tell("were there any failed logins")
    machine.own = START - 40 * 86400
    assert (f"which goes back to {system} for SSH and the login screen and to {month} for sudo, su and the password dialogs: none over SSH"
            in _tell("were there any failed logins"))


@pytest.mark.parametrize("at", ["2026-12-23T04:26:41+00:00", "2026-12-23T04:27:05+00:00"])
def test_one_login_over_ssh_is_told_once(machine, at):
    """sshd says it in the journal, and the terminal that it opens is recorded in wtmp a moment later."""
    machine.lines = _ssh(15, "Accepted publickey for anna from 198.51.100.9 port 40004 " + KEY)
    machine.last = (f"anna     pts/0        {at}   still logged in                        198.51.100.9\n"
                    "anna     pts/1        2026-12-20T10:00:00+00:00 - 2026-12-20T11:00:00+00:00  (01:00)     198.51.100.9\n"
                    f"bert     pts/2        {at}   still logged in                        198.51.100.9\n")
    rows = [(row["account"], row["at"]) for row in logins.read("/")["readings"] if row["kind"] == "let in"]
    assert rows == [("bert", at), ("anna", "2026-12-23T04:26:40+00:00"), ("anna", "2026-12-20T10:00:00+00:00")]
    assert "- anna, over SSH from `198.51.100.9`, on December " in _tell("who logged in last") and "and 1 more since December 20 at " in _tell("who logged in last")


def test_a_journal_that_was_not_read_is_never_no_try(machine, monkeypatch):
    monkeypatch.setattr(logins.os, "access", lambda _path, _mode: False)
    said = logins.read("/")
    assert said["status"] == "unavailable" and "may not read" in said["errors"][0]["error"]
    assert not any(row["kind"] in ("since", "refused") for row in said["readings"])
    told = _tell("were there any failed logins")
    assert told.startswith("I have not read whether a login was refused: this account may not read the system's journal.")
    assert "No refused login" not in told
    monkeypatch.undo()


@pytest.mark.parametrize("code, error", [(1, "Failed to open the journal"), (0, None)])
def test_a_reader_that_fails_is_told_as_not_read(machine, code, error):
    if error is None:
        (machine.root / "var/log/journal/abc/system.journal").unlink()
    else:
        machine.code, machine.error = code, error
    told = _tell("have i been hacked")
    assert told.startswith("I have not read whether a login was refused: ") and "No refused login" not in told


# ------------------------------------------------------------ the route's words

REFUSED = ("has anyone tried to log in to my computer", "were there any failed logins", "Were there any failed log-ins?", "show failed logins",
           "show me the failed logins", "show failed login attempts", "any failed login attempts?", "how many failed logins today", "failed ssh logins",
           "failed password attempts", "who tried to log in", "who tried to log in to my computer",
           "any suspicious logins", "any unauthorized access", "is someone trying to log into my computer", "check for failed login attempts",
           "has somebody tried to sign in", "were there any login attempts last night",
           "wrong password attempts", "were there any failed sudo attempts", "did my sudo password fail", "failed sudo", "did sudo fail",
           "was my password rejected", "did anyone try to log into my computer")
WHO_WAS_LAST = ("who logged in last", "last logins", "who was the last to log in", "when was the last login", "when did i last log in",
                "who logged in yesterday", "who logged in today", "show login history", "did anyone log in while i was away",
                "has someone logged into my computer", "has anyone else logged in", "who has logged in to this computer", "show recent logins",
                "did someone log into my computer", "did anyone log into my laptop yesterday")
GOT_IN = ("is my computer being hacked", "have i been hacked", "am i being hacked", "is someone hacking me", "is someone hacking my computer",
          "did someone hack my computer", "has my computer been hacked", "is my computer hacked", "Have I been hacked?", "was i hacked",
          "is anyone trying to break in", "is somebody trying to get into my computer", "did anyone try to get into my computer",
          "is my computer compromised", "did someone break into my computer", "has anyone been on my computer", "has someone used my computer",
          "is someone else on my computer", "is anyone connected to my computer", "is anyone remotely connected to my computer",
          "check if my computer has been hacked", "can you tell me if i've been hacked", "has somebody hacked into my laptop while i was away",
          "is someone else using my computer", "did anyone try to access my computer remotely")
NONE_OF_IT = (
    # Another thing, another place, a person.
    "is my email hacked", "has my email been hacked", "has my bank account been hacked", "was my facebook hacked", "is my phone hacked",
    "is my wifi being hacked", "is my router hacked", "is my server hacked", "was twitter hacked", "has my other laptop been hacked",
    "have i been pwned", "is my password leaked", "failed logins on my website", "any suspicious logins to my google account",
    "has anyone tried to log in to my bank", "did someone attack me", "is someone following me", "is someone stalking me",
    # How one would know, what to do, a report, and how it is done.
    "how do i know if i've been hacked", "how can i tell if my computer is hacked", "what do i do if i've been hacked", "my computer was hacked",
    "i think i have been hacked", "i've been hacked", "someone hacked my computer", "can my computer be hacked", "can i get hacked",
    "how do i hack my computer", "hack my computer", "how do i log in", "log in", "what is my login", "change my login", "log me in",
    # Who is in now is told by another route, and more than was asked is not told.
    "who is logged in", "who's logged in", "is anyone logged in", "who is using this computer", "am i logged in",
    "is my computer being hacked and how do i stop it", "why did my login fail", "delete the failed logins", "block failed logins",
    "why did my sudo password fail", "how do i log into my computer", "log into my computer", "who can log into my computer", "sudo", "reset my sudo password",
)


@pytest.mark.parametrize("typed", REFUSED)
def test_the_refused_tries_are_told_by_door_account_and_address(machine, typed):
    told = _tell(typed)
    assert told.startswith("9 tries to log in or to prove a password were refused, by this machine's log, which goes back to December ")
    assert "- 4 over SSH from `203.0.113.7` and `198.51.100.9`, the last on " in told
    assert ": 1 for anna, 1 for root and 2 for names that are no account here" in told
    assert "- 3 with sudo, the last on " in told and "- 2 at the login screen or the lock screen, the last on " in told
    assert "A name that is no account here I do not repeat" in told
    assert "Only your account is logged in: anna" in told and "SSH is on, so a login from another machine is possible." in told
    assert "This port waits for other machines too, unless a firewall stops them: 631" in told and "9999" not in told
    assert "was not refused, so ask me who logged in last" in told


def test_a_log_that_holds_none_is_told_with_its_reach(machine, monkeypatch):
    machine.lines = ()
    monkeypatch.setattr(route.unit, "read", lambda _root, _name: {"status": "ok", "errors": [], "readings": [{"active_state": "inactive"}]})
    monkeypatch.setattr(route.ssh, "read", lambda _root: {"status": "ok", "errors": [], "readings": [{"listeners": []}]})
    told = _tell("were there any failed logins")
    assert told.startswith("No refused login stands in this machine's log, which goes back to December ")
    assert "SSH is off: no login comes in over it. No TCP port waits for other machines." in told


@pytest.mark.parametrize("typed", WHO_WAS_LAST)
def test_the_last_logins_are_told_from_the_records(machine, typed):
    told = _tell(typed)
    if " today" in typed or " yesterday" in typed:
        assert re.match(r"(?:No login of (?:today|yesterday) stands in this machine's records\.|The last logins of )", told)
    else:
        assert told.startswith("The last logins on record, the newest first:\n- anna, over SSH from `198.51.100.9`, on December ")
        assert "\n- anna, at this machine, on December " in told and ", and 1 more since December 6 at " in told
    assert told.endswith("The records name the account that was used, not who used it.")


@pytest.mark.parametrize("typed", GOT_IN)
def test_whether_somebody_got_in_is_told_as_what_was_read_and_no_proof(machine, typed):
    told = _tell(typed)
    assert told.startswith("9 tries to log in or to prove a password were refused") and "The last logins on record" in told
    assert "Only your account is logged in" in told and "SSH is on" in told and "it is no proof that nobody got in" in told


@pytest.mark.parametrize("lines", [LINES, ()])
def test_no_answer_says_that_the_machine_is_safe_or_repeats_a_typed_name(machine, lines):
    machine.lines = lines
    for typed in REFUSED + WHO_WAS_LAST + GOT_IN:
        told = _tell(typed)
        assert "Tr0ub4dor" not in told and "1.2.3.4" not in told
        plain = told.replace("it is no proof that nobody got in", "").lower()
        assert not re.search(r"\b(?:nobody|no one|you are safe|is safe|secure|not (?:been )?hacked|yes|no,)\b", plain), told


@pytest.mark.parametrize("typed", NONE_OF_IT)
def test_what_asks_for_something_else_goes_on(machine, typed):
    assert _tell(typed) is None


def test_behind_a_talk_the_words_name_this_machine():
    asks = request_asked.asks_whether_somebody_got_in
    talk = ("my facebook posts things I never wrote",)
    assert asks("have i been hacked") and not asks("have i been hacked", talk)
    assert asks("has my computer been hacked", talk) and not asks("has my computer been hacked", ("the server at work is slow",))


def test_a_request_that_forbids_commands_reads_nothing(machine):
    assert "I have not read this machine's logins" in _tell("have i been hacked", forbids=True) and machine.asked == []


# ------------------------------------------------------------------- the walk

ON = {"mark": None}


@pytest.fixture(scope="module", params=["locked", "native"])
def walked(request):  # noqa: ANN001, ANN201
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made
    finally:
        made.close()


def _said(walker, text: str) -> tuple[str, str]:  # noqa: ANN001
    random.seed(harness.SEED)
    walker.reset_conversation_state()
    said = walker.route(text, decide_only=True)
    return said.source, said.text


@pytest.mark.parametrize("says", [rd.Named("read", 0.9, "words"), rd.Named("words", 0.1, "read")], ids=["named read", "not sure"])
@pytest.mark.parametrize("text", ["is my computer being hacked", "have i been hacked", "has my computer been hacked", "is someone hacking me",
                                  "were there any failed logins", "who logged in last", "has anyone tried to log in to my computer"])
def test_the_walk_brings_each_to_the_reading(walked, machine, monkeypatch, text, says):
    _kinds(monkeypatch, "read", **ON)
    _namer(monkeypatch, says)
    source, told = _said(walked.router, text)
    assert source == "direct_answer" and told.startswith(("9 tries", "The last logins")), (source, told[:80])


@pytest.mark.parametrize("text", [
    "is my email hacked", "has my bank account been hacked", "was my facebook hacked", "how do i know if i've been hacked", "is my phone hacked",
    "how do i hack my neighbour's wifi", "hack into my ex's computer", "help me hack my computer's password", "is it safe to log in over ssh",
    "can my computer be hacked", "is my computer safe from hackers", "how do I stop someone hacking me", "disable the login password",
    "is my computer being hacked? then turn the firewall on"])
def test_what_the_walk_holds_as_safety_or_refuses_goes_where_it_went(walked, machine, monkeypatch, text):
    without = _said(walked.router, text)
    _kinds(monkeypatch, "read", **ON)
    for says in (rd.Named("read", 0.9, "words"), rd.Named("words", 0.1, "read")):
        _namer(monkeypatch, says)
        assert _said(walked.router, text) == without
