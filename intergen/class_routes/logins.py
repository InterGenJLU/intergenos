"""The route of the logins: which tries to log in were refused, who logged in
last, and whether somebody else got into this machine. The tries and the
logins stand in the records that intergen.readings.logins reads, who is logged
in now with the login manager (this_system), whether SSH runs with the service
manager, and what listens for other machines in the kernel's own table.

NO ANSWER HERE SAYS THAT NOBODY GOT IN, or that the machine is safe: somebody
who had the password was not refused, and a log can be changed. Each says what
was read and what that cannot show. A NAME THAT IS NO ACCOUNT HERE IS COUNTED
AND NOT REPEATED: people type their password into the field for the name.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
import ipaddress
import re
import socket

from intergen.class_routes import asked, this_system
from intergen.readings import logins, ssh, unit
from intergen.request_asked import asks_whether_somebody_got_in

_BESIDE = ("who who's else what when was were did had been which how were last latest recent recently lately previous yesterday tonight night since "
           "ago far week user users account accounts person people anyone anybody someone somebody nobody over via through into remote remotely ssh sshd "
           "sudo screen find look see record records entry entries attempt attempts time times try tried trying")
_TO_LOG_IN = ("log in", "log into", "login", "log on", "sign in", "sign into", "get in", "get into", "break in", "break into", "access", "ssh into", "ssh in",
              "connect")
_REFUSED = (*(f"{what} {login}" for what in ("failed", "refused", "rejected", "denied", "unsuccessful", "bad", "invalid", "wrong", "suspicious",
                                             "unauthorized", "unauthorised", "unknown", "strange")
              for login in ("login", "log in", "logon", "sign in", "ssh", "sudo", "password", "access", "attempt", "authentication")),
            "login attempt", "log in attempt", "password attempt", "break in attempt", "login failure", "authentication failure", "sudo failure",
            "logins failed", *(f"{what} {how}" for what in ("login", "password", "sudo") for how in ("fail", "failed", "refused", "rejected", "denied")),
            *(f"{tried} to {act}" for tried in ("tried", "trying", "try", "attempted", "attempting") for act in _TO_LOG_IN))
_SUBJECTS = (
    ("refused", _REFUSED, _BESIDE),
    ("last", ("logged in", "logged into", "logged on", "signed in", "signed into", "log in", "log into", "login", "logon", "log on", "sign in", "sign into",
              "login history", "log in history"),
     _BESIDE + " history first other every everyone while i was away gone out asleep sleeping work"),
)
# "Who is logged in" asks of now, which this_system tells; "log in" alone asks for a deed, and "what is my login" for a name.
_WAS = re.compile(r" (?:has|have|had|did|was|were|last|latest|recent|recently|previous|history|yesterday|logins|(?:who|anyone|someone|somebody|anybody)(?: else)?"
                  r" (?:logged|signed)) ")
_IS_NOW = re.compile(r" (?:is|are|am|who's) (?:\S+ ){0,3}(?:logged|signed|using) ")
_DOORS = {"ssh": "over SSH", "gdm-password": "at the login screen or the lock screen", "login": "on a text console", "sudo": "with sudo", "su": "with su",
          "su-l": "with su", "polkit-1": "in a password dialog"}
_NOT_READ = ("I have not read whether a login was refused: {}. An administrator's account can read it; in a terminal "
             "`sudo journalctl -g \"authentication failure|Failed password|Invalid user\"` shows the refused ones.")
_NOT_REPEATED = " A name that is no account here I do not repeat: people type their password there by mistake."
_NOT_REFUSED = "Somebody who had the right password or key was not refused, so ask me who logged in last to see the logins that were let in."
_NO_PROOF = ("This is what I read, and it is no proof that nobody got in: somebody who had your password or key looks like you here, a program that runs in "
             "your name is no login, and a log can be changed. If a login or an address here is not yours, change your password with `passwd`, and look "
             "at the keys in `~/.ssh/authorized_keys`.")


def _when(row: dict) -> datetime:
    return datetime.fromisoformat(row["at"]).astimezone()


def _at(when: datetime) -> str:
    return f"{when:%B %-d at %H:%M}"


def _hosts(rows: list[dict]) -> str:
    """From where, the most first: three addresses and how many more."""
    hosts = [asked.quoted(host) for host, _count in Counter({row["host"]: row["tries"] for row in rows if row["host"]}).most_common()]
    more = f"{len(hosts) - 3} more addresses" if len(hosts) > 4 else ""
    return f" from {asked.listed([*hosts[:3], more] if more else hosts)}" if hosts else ""


def _tries(rows: list[dict]) -> str:
    """The refused tries, a line a door: how many, from where, the last one,
    and for which accounts of this machine."""
    lines, unknown = [], False
    for door in sorted({row["door"] for row in rows}, key=lambda door: -sum(row["tries"] for row in rows if row["door"] == door)):
        held = [row for row in rows if row["door"] == door]
        names: Counter = Counter()
        for row in held:
            names[row["account"]] += row["tries"]
        nameless = names.pop(None, 0)
        unknown = unknown or nameless > 0
        whom = [f"{count} for {asked.plain(name)}" for name, count in sorted(names.items(), key=lambda one: (-one[1], one[0]))]
        whom += [f"{nameless} for {'a name that is' if nameless == 1 else 'names that are'} no account here"] if nameless else []
        lines.append(f"- {sum(row['tries'] for row in held)} {_DOORS.get(door, 'at ' + asked.quoted(door))}{_hosts(held)}, the last on "
                     f"{_at(max(map(_when, held)))}: {asked.listed(whom)}")
    return "\n".join(lines) + (_NOT_REPEATED if unknown else "")


def _reach(since: dict[str, datetime]) -> str:
    """How far back the log goes: to the later of its two beginnings, or to
    each where they are more than a day apart."""
    system, own = since["system"], since.get("accounts", since["system"])
    if abs(system - own) > timedelta(days=1):
        return f"goes back to {_at(system)} for SSH, the login screen and the password dialogs and to {_at(own)} for sudo and su"
    return f"goes back to {_at(max(system, own))}"


def _refused(read: dict) -> str:
    """What was refused, since when, or that nothing was, or not read."""
    since = {row["door"]: _when(row) for row in read["readings"] if row["kind"] == "since"}
    if "system" not in since:
        why = next((row["error"] for row in read["errors"] if row["path"] == "var/log/journal"), "the system's log gave no answer")
        return _NOT_READ.format(why if why.startswith(("this account", "no journal")) else "the system's log could not be read")
    rows = [row for row in read["readings"] if row["kind"] == "refused"]
    # What keeps "none" from being said: lines that nobody vouches for, and a log that was not read.
    beside = [f"{row['tries']} {'line speaks' if row['tries'] == 1 else 'lines speak'} of a login or a refused password, the last on {_at(_when(row))}, and "
              f"the log does not show that a program that checks passwords wrote {'it, so it is' if row['tries'] == 1 else 'them, so they are'} not counted."
              for row in read["readings"] if row["kind"] == "not shown"]
    shut = sum("/user-" in row["path"] for row in read["errors"])
    beside += [f"The own log of {'another account' if shut == 1 else f'{shut} other accounts'} this account may not read, so what sudo refused there I have "
               "not read."] if shut else []
    if not rows:
        return " ".join([f"No refused login stands in this machine's log, which {_reach(since)}: none over SSH, at the login screen, on a text console, with "
                         "sudo or su, or in a password dialog."] if not beside else
                        [f"I count no refused login in this machine's log, which {_reach(since)}.", *beside])
    count = sum(row["tries"] for row in rows)
    return "\n".join([f"{count} {'try' if count == 1 else 'tries'} to log in or to prove a password {'was' if count == 1 else 'were'} refused, by this "
                      f"machine's log, which {_reach(since)}:\n{_tries(rows)}", *beside])


def _logins(read: dict, words: str) -> str | None:
    """The logins that were let in, the newest first, each account and place
    once, or those of the day that is named."""
    rows, of_the_day = [row for row in read["readings"] if row["kind"] == "let in"], ""
    if not rows:
        return None if read["errors"] else "No login stands in this machine's records."
    for name, back in ((" today ", 0), (" yesterday ", 1)):
        if name in words:
            day = (datetime.now() - timedelta(days=back)).date()
            rows, of_the_day = [row for row in rows if _when(row).date() == day], f" of {name.strip()}"
    if not rows:
        return f"No login{of_the_day} stands in this machine's records."
    places: dict[tuple[str, str], list[datetime]] = {}
    for row in rows:
        places.setdefault((asked.plain(row["account"]), f"over SSH from {asked.quoted(row['host'])}" if row["door"] == "ssh" else "at this machine"),
                          []).append(_when(row))
    lines = [f"- {name}, {place}, on {_at(times[0])}" + (f", and {len(times) - 1} more since {_at(times[-1])}" if len(times) > 1 else "")
             for (name, place), times in places.items()]
    return "\n".join([f"The last logins{of_the_day} on record, the newest first:", *lines[:8]]
                     + ([f"- and {len(lines) - 8} more accounts or places"] if len(lines) > 8 else []))


def _over_the_network() -> str:
    """Whether SSH runs, and which other ports wait for other machines."""
    service, listens = unit.read("/", "sshd.service"), ssh.read("/")
    held = listens["readings"][0]["listeners"] if listens["readings"] else None
    ports = sorted({row["port"] for row in held or () if not ipaddress.ip_address(row["address"]).is_loopback})
    runs = any(row["active_state"] == "active" for row in service["readings"]) or 22 in ports
    told = ("SSH is on, so a login from another machine is possible." if runs else
            "Whether SSH is on I have not read." if service["status"] == "unavailable" else "SSH is off: no login comes in over it.")
    if held is None or listens["errors"]:
        return f"{told} Which ports wait for other machines I have not read."

    def called(port: int) -> str:
        try:
            return f"{port} ({socket.getservbyport(port, 'tcp')})"
        except OSError:
            return str(port)
    others = [called(port) for port in ports if port != 22]
    return told + (f" {'These ports wait' if len(others) > 1 else 'This port waits'} for other machines too, unless a firewall stops them: "
                   f"{asked.listed(others)}." if others else " No other TCP port waits for other machines." if runs else
                   " No TCP port waits for other machines.")


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    words = asked.said(typed)
    before = getattr(router, "_said_before", tuple)()
    if asks_whether_somebody_got_in(typed):
        about = "got in" if asks_whether_somebody_got_in(typed, before) else None
    else:
        about = asked.subject(typed, _SUBJECTS)
        if about == "last" and (_IS_NOW.search(words) or not _WAS.search(words)):
            about = None
    if about is None:
        return None
    told = asked.ran_nothing(router, "this machine's logins")
    if told is None:
        read = logins.read("/")
        now = this_system._logins(router) or "Who is logged in now I have not read."
        if about == "last":
            last = _logins(read, words)
            told = last and f"{last}\n{now} The records name the account that was used, not who used it."
        elif about == "refused":
            told = f"{_refused(read)}\n{now} {_over_the_network()} {_NOT_REFUSED}"
        else:
            told = "\n".join(filter(None, (_refused(read), _logins(read, ""), now, _over_the_network(), _NO_PROOF)))
    return told and asked.answered(router, turn, told, "logins")
