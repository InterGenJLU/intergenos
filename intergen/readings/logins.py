# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the logins that stand in this machine's own records: the tries that
were refused and the logins over SSH that were let in, from the system's
journal, and the logins with a screen or a terminal, from the record that last
decodes (var/log/wtmp)."""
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
_SESSION = re.compile(r"(\S+)\s+(\S+(?: boot| down)?)\s+(\d{4}-\d\d-\d\dT\S+)\s+(?:- \S+(?: +\(\S+\))?|still \S+(?: \S+)?|gone - no logout|- (?:down|crash)(?: +\(\S+\))?)(?:\s+(.*))?")


def _child(argv: list[str], *, seconds: int) -> subprocess.CompletedProcess:
    return subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace", timeout=seconds,
                          env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC"})


def _journal(root: Path, *words: str) -> list[dict]:
    """The entries of the system's journal that fixed words ask for."""
    completed = _child(["/usr/bin/journalctl", *([] if root == Path("/") else [f"--root={root}"]), "--system", "--quiet", "--no-pager", "--output=json",
                        "--output-fields=MESSAGE,SYSLOG_IDENTIFIER,_PID", *words], seconds=20)
    # It ends with 1 where nothing it holds is asked for, and says nothing.
    if completed.returncode and (completed.stderr.strip() or completed.stdout.strip()):
        raise ValueError(completed.stderr.strip() or "journalctl could not read the journal")
    return [json.loads(line) for line in completed.stdout.splitlines()]


def _at(entry: dict) -> str:
    return datetime.fromtimestamp(int(entry["__REALTIME_TIMESTAMP"]) / 1e6, timezone.utc).isoformat(timespec="seconds")


def _of_the_journal(entries: list[dict], here: frozenset[str]) -> list[dict]:
    """A row for each door, account and address that a try was refused at, or a
    login let in over SSH, with its time. The lines of one connection are one
    row, for a client offers its keys one after another and is let in with
    the last; its refused passwords count one by one."""
    rows, connections = [], {}
    for entry in entries:
        said = entry.get("MESSAGE")
        if not isinstance(said, str):
            continue  # it holds what is no text
        said = said.strip()
        if str(entry.get("SYSLOG_IDENTIFIER") or "").startswith("sshd"):
            for form, kind in ((_TRIED, "tried"), (_NOBODY, "nobody"), (_LEFT, "left"), (_LET_IN, "in")):
                found = form.fullmatch(said)
                if found is None:
                    continue
                how, name, host, port = found.groups() if kind in ("tried", "in") else ("", *found.groups())
                one = connections.setdefault((host, port, entry.get("_PID")), {"name": name, "host": host, "at": _at(entry), "passwords": 0, "in": ""})
                one["passwords"] += kind == "tried" and how not in ("publickey", "none")
                if kind == "in":
                    one.update({"name": name, "in": how, "in_at": _at(entry)})
                break
            continue
        found = _PASSWORD.fullmatch(said)
        if found is not None and found[1] != "sshd":
            rows.append({"kind": "refused", "door": found[1], "account": found[4] if found[4] in here else None, "host": found[3],
                         "tries": int(found[2] or 1), "at": _at(entry)})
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


def read(root: str | Path = "/") -> dict:
    """Report the refused tries and the logins, the newest first, and since
    when the journal holds them (a row of the kind "since").

    A NAME THAT IS NO ACCOUNT HERE IS NOT RETURNED: people type their password
    into the field for the name. Its try is counted, with the account None. A
    journal that this account may not read is an error, and never "no try".
    """
    readings, errors = [], []
    root = Path(root).resolve()
    try:
        journals = [root / place / (root / "etc/machine-id").read_text(encoding="ascii").strip() / "system.journal"
                    for place in ("var/log/journal", "run/log/journal")]
        there = [path for path in journals if path.exists()]
        if not there:
            raise ValueError("no journal of the system is kept here")
        if not any(os.access(path, os.R_OK) for path in there):
            raise PermissionError("this account may not read the system's journal")
        here = frozenset(row["name"] for row in accounts.read(root)["readings"])
        entries = _journal(root, "SYSLOG_FACILITY=4", "SYSLOG_FACILITY=10", f"--grep={_LINES}", f"--lines={LIMIT}", "--reverse")
        oldest = entries[-1:] if len(entries) == LIMIT else _journal(root, "--lines=+1")
        if not oldest:
            raise ValueError("the journal of the system holds nothing")
        readings.append({"kind": "since", "at": _at(oldest[0])})
        readings.extend(_of_the_journal(entries, here))
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        errors.append({"path": "var/log/journal", "error": str(error)})
    try:
        readings.extend(_sessions(root))
    except FileNotFoundError:
        pass  # no login with a terminal was ever recorded
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        errors.append({"path": "var/log/wtmp", "error": str(error)})
    readings.sort(key=lambda row: row["at"], reverse=True)
    return {"status": "unavailable" if errors else "ok", "readings": readings, "errors": errors}
