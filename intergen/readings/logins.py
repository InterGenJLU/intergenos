# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the logins that stand in this machine's own records: the tries that
were refused and the logins over SSH that were let in, from every journal that
this account may read, and the logins with a screen or a terminal, from the
record that last decodes (var/log/wtmp)."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess

from intergen.readings import accounts

# How many lines of the journal are read at most, the newest first.
LIMIT = 10000
# The lines that are asked for: of the module that proves a password, which the login screen, sudo and a text console all use, and of sshd itself.
_LINES = (r"authentication failures?; |^Failed \S+ for |^Invalid user |^(?:Connection (?:closed|reset) by|Disconnected from) (?:authenticating|invalid) user |"
          r"^Accepted \S+ for ")
_PASSWORD = re.compile(r"pam_unix\(([\w.-]+):auth\): (?:(\d+) more )?authentication failures?; .*? rhost=(\S*)\s*(?: user=(.*))?")
# What was typed as a name stands in the middle and may hold any words, "from 1.2.3.4 port 5" among them: the last ones are sshd's own.
_FROM = r"(\S+) port (\d+)"
_TRIED = re.compile(rf"Failed (\S+) for (?:invalid user )?(.*) from {_FROM}(?: ssh2)?(?:: \S+ \S+)?")
_NOBODY = re.compile(rf"Invalid user (.*) from {_FROM}")
_LEFT = re.compile(rf"(?:Connection (?:closed|reset) by|Disconnected from) (?:authenticating|invalid) user (.*) {_FROM}(?: \[preauth\])?")
_LET_IN = re.compile(rf"Accepted (\S+) for (.*) from {_FROM}(?: ssh2)?(?:: .*)?")
# WHOSE WORD A LINE IS. Any program may write any text into the journal, so a line counts for a door where the journal itself holds that the door's
# own program wrote it as root: no other account's line has root's user id. sudo, su and the helper of the password dialogs run as root for whoever
# starts them, so their lines have that account's id and stand in that account's own journal, never in the system's.
_PROGRAMS = {"sshd": ("/usr/sbin/sshd", "/usr/libexec/sshd-session", "/usr/libexec/sshd-auth"), "gdm-password": ("/usr/libexec/gdm-session-worker",),
             "login": ("/usr/bin/login",), "sudo": ("/usr/bin/sudo",), "su": ("/usr/bin/su",), "su-l": ("/usr/bin/su",),
             "polkit-1": ("/usr/lib/polkit-1/polkit-agent-helper-1",)}
_RUN_BY_ANYBODY = frozenset({"sudo", "su", "su-l", "polkit-1"})
_SESSION = re.compile(r"(\S+)\s+(\S+(?: boot| down)?)\s+(\d{4}-\d\d-\d\dT\S+)\s+(?:- \S+(?: +\(\S+\))?|still \S+(?: \S+)?|gone - no logout|- (?:down|crash)(?: +\(\S+\))?)(?:\s+(.*))?")


def _child(argv: list[str], *, seconds: int) -> subprocess.CompletedProcess:
    return subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace", timeout=seconds,
                          env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC"})


def _journal(root: Path, *words: str) -> list[dict]:
    """The entries that fixed words ask for, of every journal that this
    account may read: the system's and the accounts' own."""
    completed = _child(["/usr/bin/journalctl", *([] if root == Path("/") else [f"--root={root}"]), "--quiet", "--no-pager", "--output=json",
                        "--output-fields=MESSAGE,_PID,_UID,_EXE", *words], seconds=20)
    # It ends with 1 where nothing it holds is asked for, and says nothing.
    if completed.returncode and (completed.stderr.strip() or completed.stdout.strip()):
        raise ValueError(completed.stderr.strip() or "journalctl could not read the journal")
    return [json.loads(line) for line in completed.stdout.splitlines()]


def _at(entry: dict) -> str:
    return datetime.fromtimestamp(int(entry["__REALTIME_TIMESTAMP"]) / 1e6, timezone.utc).isoformat(timespec="seconds")


def _wrote(entry: dict, door: str) -> bool:
    """Whether the journal holds that the door's own program wrote the line
    (the lists above). A program that had ended before the journal looked has
    no path there: its line is root's word by the user id, or nobody's."""
    program = entry.get("_EXE")
    if program is None:
        return entry.get("_UID") == "0"
    return program in _PROGRAMS.get(door, (program,)) and (entry.get("_UID") == "0" or door in _RUN_BY_ANYBODY)


def _of_the_journal(entries: list[dict], here: frozenset[str]) -> list[dict]:
    """A row for each door, account and address that a try was refused at, or a
    login let in over SSH, with its time. The lines of one connection are one
    row, for a client offers its keys one after another and is let in with
    the last; its refused passwords count one by one. Lines that say so and are
    not shown to be the door's own are counted in one row, of the kind "not
    shown"."""
    rows, connections, not_shown = [], {}, []
    for entry in entries:
        said = entry.get("MESSAGE")
        if not isinstance(said, str):
            continue  # it holds what is no text
        said = said.strip()
        kind, found = next(((kind, found) for form, kind in ((_TRIED, "tried"), (_NOBODY, "nobody"), (_LEFT, "left"), (_LET_IN, "in"), (_PASSWORD, "pam"))
                            if (found := form.fullmatch(said))), ("", None))
        if found is None:
            continue
        door = found[1] if kind == "pam" else "sshd"
        if not _wrote(entry, door):
            not_shown.append(_at(entry))
        elif kind != "pam":
            how, name, host, port = found.groups() if kind in ("tried", "in") else ("", *found.groups())
            one = connections.setdefault((host, port, entry.get("_PID")), {"name": name, "host": host, "at": _at(entry), "passwords": 0, "in": ""})
            one["passwords"] += kind == "tried" and how not in ("publickey", "none")
            if kind == "in":
                one.update({"name": name, "in": how, "in_at": _at(entry)})
        elif door != "sshd":  # sshd's own lines tell its tries
            rows.append({"kind": "refused", "door": door, "account": found[4] if found[4] in here else None, "host": found[3],
                         "tries": int(found[2] or 1), "at": _at(entry)})
    if not_shown:
        rows.append({"kind": "not shown", "door": "", "account": None, "host": "", "tries": len(not_shown), "at": max(not_shown)})
    for one in connections.values():
        tries = one["passwords"] or (0 if one["in"] else 1)
        if tries:
            rows.append({"kind": "refused", "door": "ssh", "account": one["name"] if one["name"] in here else None, "host": one["host"],
                         "tries": tries, "at": one["at"]})
        if one["in"]:
            rows.append({"kind": "let in", "door": "ssh", "account": one["name"], "host": one["host"], "tries": 1, "at": one["in_at"]})
    return rows


def _sessions(root: Path) -> list[dict]:
    """The logins with a screen or a terminal: one that the login screen makes
    is recorded twice at the same second, and told once."""
    record = root / "var/log/wtmp"
    if not record.resolve().is_relative_to(root) or not stat.S_ISREG(record.stat().st_mode):
        raise ValueError("the record of the logins is not a regular file of this root")
    completed = _child(["/usr/bin/last", "-w", "--hostlast", "--time-format", "iso", "-f", str(record)], seconds=5)
    if completed.returncode:
        raise ValueError(completed.stderr.strip() or "last could not read the record of the logins")
    rows = {}
    for found in filter(None, map(_SESSION.fullmatch, map(str.rstrip, completed.stdout.splitlines()))):
        name, line, at, host = found.groups()
        if name in ("reboot", "shutdown", "runlevel") or line in ("system boot", "system down"):
            continue
        away = host if line.startswith("pts/") and host and not re.match(r":\d|tmux|screen", host) else ""
        rows.setdefault((name, at, away), {"kind": "let in", "door": "ssh" if away else "here", "account": name, "host": away, "tries": 1,
                                           "at": datetime.fromisoformat(at).astimezone(timezone.utc).isoformat(timespec="seconds")})
    return list(rows.values())


def _shut(places: list[Path]) -> list[dict]:
    """An error for each account whose own journal this account may not read."""
    held = {found[1] for place in places if place.is_dir() for name in os.listdir(place)
            if (found := re.match(r"user-(\d+)(?:@.*)?\.journal$", name)) and not os.access(place / name, os.R_OK)}
    return [{"path": f"var/log/journal/user-{uid}.journal", "error": "this account may not read the log of another account"} for uid in sorted(held)]


def _minute(row: dict) -> int:
    return int(datetime.fromisoformat(row["at"]).timestamp() // 60)


def read(root: str | Path = "/") -> dict:
    """Report the refused tries and the logins, the newest first, and since
    when the journals hold them: a row of the kind "since" for the system's
    and one for the accounts' own, where sudo's lines are.

    A NAME THAT IS NO ACCOUNT HERE IS NOT RETURNED: people type their password
    into the field for the name. Its try is counted, with the account None. A
    journal that this account may not read is an error, and never "no try".
    """
    readings, errors = [], []
    root = Path(root).resolve()
    try:
        places = [root / place / (root / "etc/machine-id").read_text(encoding="ascii").strip() for place in ("var/log/journal", "run/log/journal")]
        there = [place / "system.journal" for place in places if (place / "system.journal").exists()]
        if not there:
            raise ValueError("no journal of the system is kept here")
        if not any(os.access(path, os.R_OK) for path in there):
            raise PermissionError("this account may not read the system's journal")
        errors.extend(_shut(places))
        held = accounts.read(root)["readings"]
        entries = _journal(root, "SYSLOG_FACILITY=4", "SYSLOG_FACILITY=10", f"--grep={_LINES}", f"--lines={LIMIT}", "--reverse")
        people = [f"_UID={row['uid']}" for row in held if 1000 <= row["uid"] <= 60000]
        oldest = {"system": entries[-1:]} if len(entries) == LIMIT else {
            "system": _journal(root, "--system", "--lines=+1"), "accounts": _journal(root, *people, "--lines=+1") if people else []}
        if not oldest["system"]:
            raise ValueError("the journal of the system holds nothing")
        readings.extend({"kind": "since", "door": whose, "at": _at(first[0])} for whose, first in oldest.items() if first)
        readings.extend(_of_the_journal(entries, frozenset(row["name"] for row in held)))
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        errors.append({"path": "var/log/journal", "error": str(error)})
    try:
        # sshd's line in the journal and the terminal that it opens within the minute or the next are one login, told once.
        told = {(row["account"], row["host"], _minute(row)) for row in readings if row["kind"] == "let in"}
        readings.extend(row for row in _sessions(root)
                        if not any((row["account"], row["host"], _minute(row) - later) in told for later in (0, 1)))
    except FileNotFoundError:
        pass  # no login with a terminal was ever recorded
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        errors.append({"path": "var/log/wtmp", "error": str(error)})
    readings.sort(key=lambda row: row["at"], reverse=True)
    return {"status": "unavailable" if errors else "ok", "readings": readings, "errors": errors}
