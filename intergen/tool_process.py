# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every process the assistant starts for a tool starts where the install's
credential files cannot be opened, but one: the application open_application
opens, the person's own installed program started with no arguments, starts
in the person's session as their desktop starts one, outside this boundary
and the daemon's sandbox alike (intergen/tools/open_application.py).

WHY A PROCESS BOUNDARY. A tool that runs as its own process performs its own
opens. The dispatcher's screen sees only a call's arguments, and the file
boundary in read_file, analyze_file and write_file decides only the opens those
tools make in the daemon, so neither can see what run_command's child or an MCP
server opens: a parent-directory spelling, a symbolic link, or an ordinary
containing directory from which the process derives the protected child itself.
Only a boundary around the process answers all of those, because there the
kernel decides every open.

THE BOUNDARY. Such a process starts as a transient service of the owner's own
systemd user manager (of the system manager under the privileged runner, below),
through the launcher the privileged dispatch already uses
(systemd-run --user), with InaccessiblePaths= naming the install's two
credential files (intergen.dispatch_token.SECRET_RELATIVE_PATHS under the owning
account's home). systemd mounts an inaccessible node over each of them in the
service's own mount namespace, so every open of either file from inside the
service fails, whatever spelling or derivation reached it, and the service holds
nothing that could remove the mount: no capabilities, no new namespaces, no new
privileges. The service also runs in a user namespace of its own, so the kernel
refuses it /proc/<pid>/root, cwd and fd of every process outside it, which would
otherwise spell the same file through a process that sees it unmasked.

THE MANAGER IS OUT OF REACH. The same property makes the owner's user-manager
control socket and session bus socket inaccessible in the service, because a
process that reached either could ask the user manager to start another service,
one without the mask. A command that does that is never read-only, and
run_command sends every command that is not read-only to the review surface and
the privileged runner; an MCP server's tools are not in that tier, though, and
the gate can run them without review on a user-direct or user-implied call, so
the route is closed at the process rather than left to the review.

WHAT WRITE_FILE NEVER WRITES IS READ-ONLY HERE. The service holds every
location write_file refuses in every context read-only (ReadOnlyPaths=,
read_only_paths): the signed never-list, write_file's floor and InterGen's
own per-user state trees. run_command's classifier refuses each such path a
command names in a spelling it can read; a program that names its target in
its own syntax, or a tree copied in from elsewhere, meets the kernel instead.
A location absent at the launch is not held (the leading "-"), so each state
tree that is absent is made, owner-only, before the binds are written, and
named without the "-": held, or the service is not started
(held_state_trees). A location behind another account's folder that this one
may not enter (root's own files, where /root is closed) is not named at all:
the "-" passes over what is absent, not over what may not be looked at, and
the service, the same account with less, cannot reach it either
(behind_a_closed_folder). A rename of a directory above a held location is not
a write to it, and the kernel's limit: the classifier refuses those it can see,
and one in a program's own syntax is a CONFIRM the person reviews.

THE SAME HARDENING AS THE DAEMON. A transient service does not inherit the
daemon's sandbox; it gets what it is given. It is given the daemon unit's own
hardening lines, verbatim (DAEMON_HARDENING, held equal to
intergen/data/intergen.service by a test, so a line added to the unit fails that
test until it is added here). When the daemon itself runs as a service of the
same manager, the tool's service joins its private /tmp, so a tool sees the
/tmp it saw as the daemon's child.

WHAT THE SANDBOX DOES IS SAID, NEVER LEFT TO SURPRISE. The /tmp and /var/tmp a
tool's service sees are private ones of the assistant's, not the person's, so a
call that names a path under either is refused before any card, in words that
say so (PRIVATE_TMP_WORDS): a command naming one (run_command, any word of it),
a command whose program would reach one by its own default, no word naming it
(safety.default_in_private_tmp: mktemp, scan-build, the Kerberos tools), and a
path a tool reads or writes in a process whose own /tmp is private
(in_the_assistants_tmp). A program the system call filter stops ends on signal
SYS; systemd-run's exit status cannot tell that from an exit 1, so a command's
service is started without --collect and the manager's own record of how it
ended is read (service_end), so the person is told the sandbox stopped it.

THE ENVIRONMENT IS WRITTEN HERE. A transient service inherits the user
manager's environment block, which any process of the account can change
without asking anyone, and the daemon's own environment came from the same
block. A value there can name a program a command then runs (BASH_ENV,
NODE_OPTIONS, RIPGREP_CONFIG_PATH, a PATH with the account's directory first,
LD_PRELOAD) or a destination it contacts (CUPS_SERVER). So a command the
executor runs gets an environment written here and nothing inherited
(tool_environment): the service unsets glibc's unsafe variables
(LOADER_UNSAFE_VARIABLES) for env itself, and env -i starts the command with
the allowlist alone, its values read from the password database and the
account's id, never from the environment, and the program resolved on the
fixed TOOL_PATH. An MCP server's service unsets the same list, and a
launcher starts the server with the allowlist and its configured names
alone (intergen/mcp_client.py).

DROP-INS AND DEPENDENCY DIRECTORIES ARE REFUSED. Beside a unit's file the user
manager reads a drop-in directory (.d), whose files change the unit, and three
dependency directories (.wants, .requires, .upholds), whose entries are units
it starts with the unit, each under every name systemd applies to the unit:
its own, every dash-ended prefix of it (intergen-tool-.service,
intergen-.service) and its type alone (service). One the account owns, or one
under a directory the account owns, is the account's to change whatever its
mode says, and so anyone's to fill. The launcher derives those names by
systemd's own rule (unit_directory_names), reads the search path the manager
actually uses, at every launch, and refuses the start, naming the directory
and the reason, unless every such directory present is root's alone
(check_unit_dropins).

UNDER THE PRIVILEGED RUNNER THE SYSTEM MANAGER STARTS IT. An approved
run_command that changes the machine reaches its execute in the privileged
dispatcher, as root, through pkexec, and root has no user manager there: the
runner's environment names no runtime directory or session bus,
user@0.service is not started for a process pkexec starts, and /run/user/0 is
absent (read on a reference machine), so a --user start could never connect.
There (under_the_privileged_runner) the command starts as a transient service
of the system manager instead, systemd-run --system, with the same hardening
lines, the masks over the credential files of the account the runner acts for
(PKEXEC_UID's home, as dispatch_token resolves it) and over the manager sockets
of root's runtime directory and of that account's, and the environment written
here, root's own as the runner gives it (HOME=/root). The drop-in gate reads the
system manager's unit search path over the system bus at its fixed path, the
service joins no namespace (the system manager cannot join a unit of a user
manager), and a command that outlives its answer is stopped on the system
manager. The system manager itself stays reachable from the command, as it is
from any root process whose account owns its private socket: an approved act
such as systemctl reload needs it, and every command that reaches the runner
was reviewed and authenticated with an administrator's password, unlike an MCP
server's tools. systemd-run is not quiet there, nor on the user manager, so the
start line it writes once the manager has accepted the service tells a start
that failed from a command that ran (read_launch_report).

IT FAILS CLOSED. A credential file that is absent cannot be masked, and systemd
refuses to start a service whose mask it cannot make, so the launcher checks
first and names the missing file; a credential path that cannot be read at all
is refused with that reason instead. Nothing is started directly in either case.
If the manager cannot be reached, the tool's process does not run, and under the
privileged runner a start the system manager did not make is told as a command
that was not run.

AN OWNER READ INSIDE IS THE NAMESPACE'S. The user namespace the service runs in,
like the daemon unit's own, maps the account's id and no other, so every file,
directory and process owned by root or another account reads there as the
kernel's overflow id, 65534, which the password and group databases name nobody
and nogroup; so do the account's own supplementary groups. That is a fact about
the namespace, never the machine's state: a tool's result that names nobody,
nogroup or 65534 carries NAMESPACE_FACT on one line after it
(with_namespace_fact), and an owner the daemon reads that way is told as such
wherever it is named (unseen_owner_note). Every ownership check compares with
root's id or the account's own, so the overflow id can only refuse; it is never
taken for root's.

A READ OF THE ACCOUNT DATABASE IS THE MACHINE'S. id or groups given an account's
name, getent's passwd, group and initgroups databases, and /etc/passwd or
/etc/group read as text and nothing else beside them (reads_the_account_database;
read_file and analyze_file, fact_for_a_file_read) read the database's own
records, which the namespace does not change: every group a name belongs to is
read by its name there. Such a result carries ACCOUNT_DATABASE_FACT instead of
NAMESPACE_FACT, which would be false of it: the nogroup it names is the group of
that name. A command that reads another file beside them prints that file's
lines too, and keeps the namespace's line.

WHAT IT DOES NOT COVER, named rather than claimed:
  * a second name (a hard link) for either file made before this boundary
    existed reaches the same bytes under a path the mask does not name. The first
    launch in each daemon reads back both files' link counts and logs a warning
    when either is not 1; it does not refuse.
  * a process outside the service that a tool's process can still reach some
    other way, such as a terminal multiplexer's socket or an X11 client, could be
    driven to open the file on the tool's behalf.

COST. One round trip to the user manager per command, about 36 ms measured on a
reference machine against under 2 ms for a direct start, and one per MCP server
start.
"""

from __future__ import annotations

import errno
import glob
import json
import logging
import os
import pwd
import re
import secrets
import shlex
import signal
import stat
import subprocess
import threading
import time
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote

from intergen import dispatch_token, private_state

logger = logging.getLogger(__name__)

SYSTEMD_RUN = "/usr/bin/systemd-run"
SYSTEMCTL = "/usr/bin/systemctl"
BUSCTL = "/usr/bin/busctl"
ENV = "/usr/bin/env"
#: The interpreter a tool service runs the assistant's own code with (a write
#: that runs as the person, tool_registry): the system's, never one on a PATH.
PYTHON = "/usr/bin/python3"

#: The system bus, at its fixed path: under the privileged runner the drop-in
#: gate asks the system manager over it, never at an address the environment
#: names.
SYSTEM_BUS_ADDRESS = "unix:path=/run/dbus/system_bus_socket"

#: What systemd-run writes to its standard error when it is not quiet: the start
#: line, once the manager has accepted the transient service, and the first line
#: of the summary it writes after the service has ended, followed by the line
#: naming how the main process ended (systemd 259.1, measured; earlier releases
#: add "; invocation ID: <id>" to the start line).
_LAUNCH_STARTED = "Running as unit: "
_LAUNCH_FINISHED = "Finished with result: "
_LAUNCH_ENDED = "Main processes terminated with: "

#: The PATH a command is resolved on and runs with: systemd's own default for a
#: service on a merged /usr, every directory of it root's. The daemon's
#: inherited PATH is never read for a tool: a directory the account can write,
#: placed first in it, would decide which program a name starts.
TOOL_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin"

#: glibc's own list of unsafe environment variables (UNSECURE_ENVVARS in
#: sysdeps/generic/unsecvars.h at glibc 2.43, the 34 names its loader carries).
#: env is dynamically linked, so a loader variable in the service's environment
#: (LD_PRELOAD, LD_AUDIT) would run inside env before env -i cleared anything:
#: the service unsets these first, and neither env nor the command sees them.
LOADER_UNSAFE_VARIABLES = (
    "GCONV_PATH", "GETCONF_DIR", "GLIBC_TUNABLES", "HOSTALIASES", "LD_AUDIT",
    "LD_BIND_NOT", "LD_BIND_NOW", "LD_DEBUG", "LD_DEBUG_OUTPUT",
    "LD_DYNAMIC_WEAK", "LD_LIBRARY_PATH", "LD_ORIGIN_PATH", "LD_PRELOAD",
    "LD_PROFILE", "LD_PROFILE_OUTPUT", "LD_SHOW_AUXV", "LD_VERBOSE", "LD_WARN",
    "LOCALDOMAIN", "LOCPATH", "MALLOC_ARENA_MAX", "MALLOC_ARENA_TEST",
    "MALLOC_MMAP_MAX_", "MALLOC_MMAP_THRESHOLD_", "MALLOC_PERTURB_",
    "MALLOC_TOP_PAD_", "MALLOC_TRACE", "MALLOC_TRIM_THRESHOLD_", "NIS_PATH",
    "NLSPATH", "RESOLV_HOST_CONF", "RES_OPTIONS", "TMPDIR", "TZDIR",
)

#: Settings every command runs with, each closing a configuration read that
#: would start a program or contact a destination no one asked for: npm list's
#: update check contacts a registry the configuration may name; lpstat and lpq
#: ask the local scheduler, never a ServerName from the home; python runs
#: nothing from the user site (a .pth file, usercustomize).
TOOL_PINS = (
    ("npm_config_update_notifier", "false"),
    ("CUPS_SERVER", "/run/cups/cups.sock"),
    ("PYTHONNOUSERSITE", "1"),
)

#: A locale value carried into a command's environment: a name, never a path
#: (glibc reads a locale whose name holds a slash from that file).
_LOCALE_VALUE = re.compile(r"[A-Za-z0-9_.@-]+\Z")

#: The directories the user manager reads beside a unit's file, under every name
#: it applies to the unit (unit_directory_names): the dependency directories,
#: whose entries name units it starts with the unit, and the drop-in directory,
#: whose .conf files change the unit itself (systemd 259.1,
#: src/core/load-dropin.c unit_load_dropin, lines 116-129).
UNIT_DIRECTORY_SUFFIXES = (".wants", ".requires", ".upholds", ".d")

#: systemd's unit types (259.1, src/basic/unit-def.c unit_type_table, 73-85). A name
#: that is a type alone is the top-level name a directory applies to every unit
#: of that type under, and no prefix is taken from it.
_UNIT_TYPES = ("service", "socket", "target", "device", "mount", "automount",
               "swap", "timer", "path", "slice", "scope")

#: The daemon unit's hardening lines, verbatim and in order, from the [Service]
#: section of intergen/data/intergen.service. A test holds the two equal.
DAEMON_HARDENING = (
    "NoNewPrivileges=yes",
    "PrivateTmp=yes",
    "PrivateDevices=no",
    "DevicePolicy=closed",
    "DeviceAllow=char-drm rw",
    "DeviceAllow=/dev/nvidiactl rw",
    "DeviceAllow=/dev/nvidia0 rw",
    "DeviceAllow=/dev/nvidia-uvm rw",
    "DeviceAllow=/dev/nvidia-uvm-tools rw",
    "ProtectSystem=strict",
    "ProtectKernelTunables=yes",
    "ProtectKernelModules=yes",
    "ProtectKernelLogs=yes",
    "ProtectControlGroups=yes",
    "ProtectClock=yes",
    "ProtectHostname=yes",
    "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6",
    "RestrictNamespaces=yes",
    "RestrictRealtime=yes",
    "RestrictSUIDSGID=yes",
    "LockPersonality=yes",
    "SystemCallArchitectures=native",
    "SystemCallFilter=@system-service",
    "SystemCallFilter=~@privileged",
    "SystemCallFilter=~@resources",
    "SystemCallFilter=sched_setaffinity",
    "SystemCallFilter=sched_setscheduler",
    "SystemCallFilter=setpriority",
    "SystemCallFilter=mbind",
    # fchown (2026-12-13): the consent and review dialogs' GTK cache save
    # calls it; the measurement and the reason are in the unit's comment.
    "SystemCallFilter=fchown",
    "CapabilityBoundingSet=",
    "AmbientCapabilities=",
)

#: The id every owner and group a user namespace does not map reads as inside
#: it: the kernel's overflowuid and overflowgid (/proc/sys/kernel/overflowuid,
#: 65534 unless an administrator changed it), named nobody and nogroup.
OVERFLOW_ID = 65534

#: The line a tool's result carries when it names nobody, nogroup or 65534.
NAMESPACE_FACT = (
    "Inside the assistant's sandbox every user and group except you and your "
    "main group reads as nobody or nogroup (65534), your other groups "
    "included, so nobody, nogroup or 65534 here does not tell you the real "
    "owner or group.")

#: nobody, nogroup or 65534 as a whole name or number, the way ls -l, ls -n,
#: stat, find -printf, ps, id and /proc/<pid>/status print an owner or a group.
_OVERFLOW_NAMED = re.compile(r"(?<![\w.-])(?:nobody|nogroup|65534)(?![\w-])")

#: Where this process reads its own user namespace's id mappings.
ID_MAPS = ("/proc/self/uid_map", "/proc/self/gid_map")

#: The line a tool's result carries when it read the account database.
ACCOUNT_DATABASE_FACT = (
    "This is the account database's own record (/etc/passwd and /etc/group), "
    "not this sandboxed process's identity, so the users and groups it names "
    "are this machine's real ones.")

#: The account database's two files, as a command names them to read them.
ACCOUNT_DATABASE_FILES = ("/etc/passwd", "/etc/group")

#: How long the waiting client allows beyond the service's own RuntimeMaxSec
#: before it gives up on the user manager. The service's bound is what ends a
#: command that runs too long; this only keeps a manager that never answers
#: from holding the daemon.
CLIENT_GRACE_SECONDS = 10

#: The directories PrivateTmp=yes makes private to a service: systemd mounts a
#: /tmp and a /var/tmp of the unit's own over the machine's (systemd.exec(5),
#: PrivateTmp=). The daemon's unit carries the line, and so does every tool's
#: service (DAEMON_HARDENING).
PRIVATE_TMP_DIRECTORIES = ("/tmp", "/var/tmp")

#: True while a tool's service is given a private /tmp and /var/tmp, which is as
#: long as DAEMON_HARDENING carries the line: a command naming a path under
#: either is refused before it runs (run_command), so the refusal holds exactly
#: as long as what it says does.
TOOL_TMP_IS_PRIVATE = "PrivateTmp=yes" in DAEMON_HARDENING

#: What a person is told when a call names a path under the assistant's own
#: /tmp or /var/tmp (ToolResult.refusal): why, and what to use instead, and
#: nothing of the call itself.
PRIVATE_TMP_WORDS = (
    "the assistant keeps out of /tmp and /var/tmp, because its sandbox gives it "
    "a private /tmp and /var/tmp of its own: it cannot see what is in yours, and "
    "could not show you or check anything it did there. Use a folder in your "
    "home directory instead")

#: How a service's main process ended, by the number the user manager reports
#: as ExecMainCode (the kernel's SIGCHLD codes CLD_EXITED, CLD_KILLED and
#: CLD_DUMPED).
_EXEC_MAIN_CODES = {1: "exited", 2: "killed", 3: "dumped"}

_LINK_COUNTS_READ_BACK = False


class ToolProcessNotStarted(RuntimeError):
    """The tool's process was not started, because the boundary could not be made."""


class ServiceEnd(NamedTuple):
    """How a tool's service ended, as its user manager recorded it: the unit's
    Result (exit-code, signal, core-dump, timeout and so on), how its main
    process ended (exited, killed or dumped) and its exit status or signal
    number."""
    result: str
    code: str
    status: int

    @property
    def signal(self) -> str | None:
        """The signal that ended the main process, named without SIG ("SYS");
        None when it exited."""
        if self.code not in ("killed", "dumped"):
            return None
        try:
            return signal.Signals(self.status).name[len("SIG"):]
        except ValueError:
            return str(self.status)


def under_private_tmp(path: str,
                      directories: tuple[str, ...] = PRIVATE_TMP_DIRECTORIES) -> str | None:
    """The directory of `directories` that `path` is, or lies under, read from
    its spelling alone; None for a relative path and for any other.

    The path's repeated slashes and its . and .. components are collapsed
    (os.path.normpath, a leading // read as /) and the result compared whole,
    component by component: /var/./tmp/x and /usr/../tmp are under /var/tmp
    and /tmp, and /tmpfiles is under neither. No link is followed here; a
    caller that resolves its path asks this of the resolved path as well.
    """
    if not path.startswith("/"):
        return None
    spelled = os.path.normpath("/" + path.lstrip("/"))
    for directory in directories:
        if spelled == directory or spelled.startswith(directory + "/"):
            return directory
    return None


def private_tmp_directories(mountinfo: str | None = None) -> tuple[str, ...]:
    """The directories of PRIVATE_TMP_DIRECTORIES this process sees as private
    ones of its own.

    Read from this process's mount table (/proc/self/mountinfo, or `mountinfo`
    as its text): a directory is private when its top mount is systemd's
    PrivateTmp directory for a unit, a mount whose root ends in
    systemd-private-<boot>-<unit>-<random>/tmp. Under the daemon's unit both
    are; in a process started from a terminal neither is, and its /tmp is the
    one the person sees. A table that cannot be read is taken to name both,
    since the daemon's unit asks for both, and the reason is logged.
    """
    if mountinfo is None:
        try:
            mountinfo = Path("/proc/self/mountinfo").read_text(encoding="utf-8")
        except OSError as exc:
            logger.warning("this process's mount table could not be read (%s); "
                           "its /tmp and /var/tmp are taken as private", exc)
            return PRIVATE_TMP_DIRECTORIES
    top: dict[str, str] = {}
    for line in mountinfo.splitlines():
        fields = line.split()
        if len(fields) > 4 and fields[4] in PRIVATE_TMP_DIRECTORIES:
            # A later line is a mount made over the earlier ones there.
            top[fields[4]] = fields[3]
    private = []
    for directory in PRIVATE_TMP_DIRECTORIES:
        parent, _, leaf = top.get(directory, "").rstrip("/").rpartition("/")
        if leaf == "tmp" and parent.rpartition("/")[2].startswith("systemd-private-"):
            private.append(directory)
    return tuple(private)


def in_the_assistants_tmp(*paths: object) -> str | None:
    """The private directory (private_tmp_directories) that any of `paths`
    names or lies under (under_private_tmp); None when this process has no
    private one, or no path is under one.

    Asked of a path a tool reads in this process (read_file, analyze_file), and
    of a write's path (write_file), whose file the assistant could not read
    back either, each as it was asked and as it resolves."""
    directories = private_tmp_directories()
    if not directories:
        return None
    for path in paths:
        found = under_private_tmp(os.fspath(path), directories)
        if found:
            return found
    return None


def credential_paths() -> tuple[Path, ...]:
    """The install's credential files, at the owning account's home."""
    return dispatch_token.install_secret_paths()


def under_the_privileged_runner() -> bool:
    """Whether this process is the privileged runner's root side, acting for an
    account: root, with the PKEXEC_UID the runner set (dispatch_token's rule).
    A tool's process starts as a service of the system manager there."""
    return dispatch_token._under_the_privileged_runner()


def _manager_name(system: bool) -> str:
    return "system manager" if system else "user manager"


def manager_socket_paths() -> tuple[Path, ...]:
    """The sockets through which a process could ask the owner's user manager,
    or any service on the owner's session bus, to act for it.

    The account's own runtime directory always, since the environment a
    command is written points there (tool_environment); under the privileged
    runner also the runtime directory of the account the runner acts for, whose
    manager would start a service as that account; then any other the daemon's
    environment names.
    """
    runtimes = [f"/run/user/{os.getuid()}"]
    if under_the_privileged_runner():
        owner = os.environ["PKEXEC_UID"]
        if not owner.isdecimal():
            raise ToolProcessNotStarted(
                f"PKEXEC_UID {owner!r} is not a uid, so the manager sockets of the "
                f"account the runner acts for cannot be named and the tool's "
                f"process was not started")
        runtimes.append(f"/run/user/{int(owner)}")
    runtimes.append(os.environ.get("XDG_RUNTIME_DIR"))
    paths: list[Path] = []
    for runtime in runtimes:
        if not runtime:
            continue
        for path in (Path(runtime, "systemd", "private"), Path(runtime, "bus")):
            if path not in paths:
                paths.append(path)
    for address in os.environ.get("DBUS_SESSION_BUS_ADDRESS", "").split(";"):
        transport, _, params = address.partition(":")
        if transport != "unix":
            continue
        for param in params.split(","):
            key, _, value = param.partition("=")
            if key == "path" and value:
                path = Path(unquote(value))
                if path not in paths:
                    paths.append(path)
    return tuple(paths)


def closed_folders() -> tuple[Path, ...]:
    """The folders a privileged request and the marks of its Stop cross in
    (privileged_request.crossing_dirs), which no tool's service may open.

    One that is not there yet is made here, owner-only, as the daemon makes it: a
    program in the service could otherwise make it and leave a mark in it. Root makes
    nothing in the person's runtime directory, and a request it runs crossed in the
    folder that is there. Where the account can make none, a program in the service,
    the same account with less, cannot either.
    """
    from intergen import privileged_request
    folders = tuple(Path(folder) for folder in privileged_request.crossing_dirs())
    for folder in folders if os.geteuid() != 0 else ():
        try:
            folder.mkdir(mode=0o700)
        except FileExistsError:
            pass
        except OSError as exc:
            if (exc.errno not in (errno.ENOENT, errno.ENOTDIR, errno.EACCES, errno.EPERM,
                                  errno.EROFS) or os.path.lexists(folder)):
                raise ToolProcessNotStarted(
                    f"{folder} is not present and could not be made "
                    f"({exc.strerror or exc}). A stopped request's marks cross in it and "
                    f"are kept from a tool's service, so the tool's process was not "
                    f"started.") from exc
    return folders


def read_only_paths() -> tuple[Path, ...]:
    """Every location a tool's service holds read-only.

    The locations write_file refuses in every context (the signed never-list
    when it is trusted, write_file's floor and InterGen's own per-user state
    trees, write_file.refused_locations), a glob expanded to what it names at
    this launch. run_command's classifier refuses each path a command it can
    read names; inside the service the kernel refuses a write to any of them
    whatever spelling or program reached it. Raises InstallOwnerUnresolved when
    the trees' owner cannot be established.
    """
    from intergen.tools import write_file
    paths: list[Path] = []
    for location in write_file.refused_locations():
        if any(character in location for character in "*?["):
            paths += [Path(p) for p in sorted(glob.glob(location))]
        else:
            paths.append(Path(location.rstrip("/") or "/"))
    return tuple(dict.fromkeys(paths))


def behind_a_closed_folder(path: Path) -> bool:
    """Whether another account's folder, closed to this one, is on the way to `path`.

    The user manager writes a service's binds as this account. The leading "-"
    makes it pass over a location that is absent; one it may not look at is an
    error to it, and the service is not started at all (226/NAMESPACE, measured
    on systemd 259 with /root at mode 0750: every command a tool ran was
    refused). Leaving such a location out opens nothing: a program in the
    service is the same account with less, so the closed folder stands in its
    way as well. That holds only for a folder this account can't open again. One
    it owns it can, so a location behind that is named; there the manager may
    look (measured, the same systemd), and it holds the location. Root enters
    every folder, so under the privileged runner every location is named.
    """
    try:
        os.lstat(path)
        return False
    except PermissionError:
        pass
    except OSError:
        return False
    for folder in reversed(path.parents):
        try:
            owner = os.stat(folder).st_uid
        except OSError:
            return False  # a link into a closed folder: whose way it is, is not known
        if not os.access(folder, os.X_OK, effective_ids=True):
            return owner != os.geteuid()
    return False


def held_state_trees() -> tuple[Path, ...]:
    """InterGen's own per-user state trees, each present for this launch, that
    the launch names without the leading "-".

    ReadOnlyPaths= skips a location given with the "-" when it is absent at the
    start, and a fresh account has no data, state or cache tree until the
    daemon first writes one, so a program in the service could make such a tree
    and fill it where the daemon reads its state next. Each tree
    (dispatch_token.install_owner_state_roots) that does not exist is therefore
    made here, owner-only, in the process that writes the binds, before it
    writes them (private_state.make_absent_root); one that exists is left as it
    is. Named without the "-", each is held by the kernel or the service is not
    started. A tree below PRIVATE_TMP_DIRECTORIES is made but not returned: the
    service's own directories keep it out of reach unless the service joins the
    daemon's, where the daemon made it, and the "-" holds it there.

    Root makes nothing (the runner, among others): a tree root made in the
    person's home would be root's. The trees are then named as any other
    location, as is a tree with nothing at its path that this account may not
    make (a HOME below a directory it cannot write): a program in the service
    cannot make it either. Raises ToolProcessNotStarted when a tree cannot be
    made for any other reason, or is not present after (a symbolic link to
    nothing, for one).
    """
    if os.geteuid() == 0:
        return ()
    held: list[Path] = []
    for tree in dispatch_token.install_owner_state_roots():
        try:
            private_state.make_absent_root(tree)
        except OSError as exc:
            if (exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS)
                    and not os.path.lexists(tree)):
                # Nothing is there and this account may not make it: a program
                # in the service, the same account with less, cannot either.
                continue
            raise ToolProcessNotStarted(
                f"{tree} is not present and could not be made "
                f"({exc.strerror or exc}). InterGen's own state is held read-only "
                f"in a tool's service, and a tree that is not there cannot be "
                f"held, so the tool's process was not started.") from exc
        try:
            present = tree.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ToolProcessNotStarted(
                f"{tree} is not present and could not be made "
                f"({getattr(exc, 'strerror', None) or exc}). InterGen's own state "
                f"is held read-only in a tool's service, and a tree that is not "
                f"there cannot be held, so the tool's process was not started."
            ) from exc
        if not any(str(present).startswith(directory + "/")
                   for directory in PRIVATE_TMP_DIRECTORIES):
            held.append(present)
    return tuple(dict.fromkeys(held))


def _quoted(path: Path, *, if_present: bool = False) -> str:
    """One InaccessiblePaths= entry, quoted so a path with a space stays one path.

    A double quote or a backslash in the path has no spelling here that this
    module has measured, so such a path refuses the start instead of being
    passed in a form systemd might read as another path.
    """
    text = str(path)
    if not text.startswith("/") or '"' in text or "\\" in text:
        raise ToolProcessNotStarted(
            f"{text!r} cannot be named to systemd as one path, so the tool's "
            f"process was not started")
    return f'"{"-" if if_present else ""}{text}"'


def own_service_unit() -> str | None:
    """The service of this account's user manager that this process runs in.

    Read from the process's own cgroup. None when the process is not in a service
    of its own account's user manager (a test run from a terminal, for one); the
    tool's service then keeps a private /tmp of its own.
    """
    try:
        text = Path("/proc/self/cgroup").read_text(encoding="utf-8")
    except OSError:
        return None
    manager = f"/user@{os.getuid()}.service/"
    for line in text.splitlines():
        if not line.startswith("0::") or manager not in line:
            continue
        leaf = line[3:].rstrip("/").rsplit("/", 1)[-1]
        if leaf.endswith(".service"):
            return leaf
    return None


def new_unit_name(name: str = "") -> str:
    """The name of one tool process's service: fresh, or `name`'s own when the action
    it runs for has one (StartedAction.name, a privileged request's identifier, by
    which the side that waits for the answer can ask whether the service runs)."""
    return f"intergen-tool-{name or secrets.token_hex(8)}.service"


def read_back_link_counts(paths: tuple[Path, ...] | None = None) -> list[str]:
    """Once per process: say so when a credential file has a second name.

    The mask names paths, so a hard link made before the boundary existed would
    still reach the same file. This reads the link count back and logs a warning
    for each file whose count is not 1. It refuses nothing.
    """
    global _LINK_COUNTS_READ_BACK
    if _LINK_COUNTS_READ_BACK:
        return []
    _LINK_COUNTS_READ_BACK = True
    warnings = []
    for path in credential_paths() if paths is None else paths:
        try:
            count = os.stat(path, follow_symlinks=False).st_nlink
        except OSError:
            continue
        if count != 1:
            message = (
                f"{path} has {count} names on disk. The tool-process boundary "
                f"masks this path only, so a tool's process can read the same "
                f"file through any other name. Remove the other names, or "
                f"generate a new credential.")
            logger.warning(message)
            warnings.append(message)
    return warnings


def tool_environment() -> dict[str, str]:
    """The whole environment a command the executor runs starts with.

    Written, never inherited: the account's name and home from the password
    database, its runtime directory and session bus by its id, the fixed
    TOOL_PATH, TERM=dumb (no terminal is ever attached), the daemon's LANG and
    LC_* only when each is a locale name, and TOOL_PINS. Raises
    ToolProcessNotStarted when the account has no entry to write it from.
    """
    uid = os.getuid()
    try:
        entry = pwd.getpwuid(uid)
    except KeyError as exc:
        raise ToolProcessNotStarted(
            f"account {uid} has no entry in the password database, so the "
            f"command's environment could not be written and the tool's "
            f"process was not started") from exc
    env = {
        "PATH": TOOL_PATH,
        "HOME": entry.pw_dir,
        "USER": entry.pw_name,
        "LOGNAME": entry.pw_name,
        "XDG_RUNTIME_DIR": f"/run/user/{uid}",
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus",
        "TERM": "dumb",
    }
    for name, value in sorted(os.environ.items()):
        if re.fullmatch(r"LANG|LC_[A-Z]+", name) and _LOCALE_VALUE.match(value):
            env[name] = value
    env.update(TOOL_PINS)
    return env


def unit_search_path() -> list[str]:
    """The unit search path of the manager that starts a tool's service, asked
    of the manager itself.

    Read at every launch from the manager's UnitPath: the user manager's over
    the session bus at the account's own runtime directory, or, under the
    privileged runner, the system manager's over the system bus at its fixed
    path (never an address the environment names), so a directory added to the
    path is read as the manager reads it. Raises ToolProcessNotStarted when the
    manager does not answer.
    """
    system = under_the_privileged_runner()
    address = (SYSTEM_BUS_ADDRESS if system
               else f"unix:path=/run/user/{os.getuid()}/bus")
    command = [BUSCTL, f"--address={address}",
               "--json=short", "get-property", "org.freedesktop.systemd1",
               "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager",
               "UnitPath"]
    why = None
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, check=False,
            timeout=CLIENT_GRACE_SECONDS, stdin=subprocess.DEVNULL,
            env={"PATH": TOOL_PATH, "LANG": "C"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        why = str(exc)
    else:
        try:
            reply = json.loads(done.stdout) if done.returncode == 0 else None
        except ValueError:
            reply = None
        paths = reply.get("data") if isinstance(reply, dict) else None
        if (isinstance(paths, list) and paths
                and all(isinstance(p, str) and p.startswith("/") for p in paths)):
            return paths
        why = (done.stderr.strip() or f"exit {done.returncode}, no path list")
    raise ToolProcessNotStarted(
        f"the {_manager_name(system)}'s unit search path could not be read "
        f"({why}), so the drop-ins that would apply to the tool's service are "
        f"unknown and the tool's process was not started")


def unit_directory_names(unit: str) -> list[str]:
    """Every name under which the user manager applies a directory to `unit`.

    systemd's own rule (259.1, src/shared/dropin.c): unit_file_find_dropin_paths
    (lines 240-295) searches the unit's own name and, last, its type alone
    ("service"); unit_file_find_dirs (143-238) searches each name it is given,
    then an instance's template, and then, unless the name is a type alone, the
    name built from its dash-ended prefix, the same way in turn: for
    "intergen-tool-1f.service" also "intergen-tool-.service" and
    "intergen-.service". A trailing dash is chopped once before the next dash is
    looked for, and no prefix is taken at a leading dash. (A prefix cut from a
    valid unit name always passes unit_prefix_is_valid, so that check is not
    repeated here.) Each name takes every suffix in UNIT_DIRECTORY_SUFFIXES.
    """
    names: list[str] = []

    def search(name: str) -> None:
        names.append(name)
        stem, _, kind = name.rpartition(".")
        prefix, at, instance = stem.partition("@")
        if at and instance:
            search(f"{prefix}@.{kind}")
        if name in _UNIT_TYPES:
            return
        chopped = False
        while True:
            dash = prefix.rfind("-")
            if dash <= 0:
                return
            if dash + 1 < len(prefix) or chopped:
                prefix = prefix[:dash + 1]
                break
            prefix = prefix[:dash]
            chopped = True
        search(f"{prefix}@{instance}.{kind}" if at and instance else f"{prefix}.{kind}")

    search(unit)
    names.append(unit.rpartition(".")[2])
    return names


def namespace_fact_for(output: str, *, read_here: bool = False) -> str:
    """NAMESPACE_FACT when `output` names nobody, nogroup or 65534 and does not
    carry it already; "" otherwise.

    What a tool's process printed always ran in its service's namespace. What
    this process read itself (`read_here`: read_file, analyze_file) is the
    namespace's only when this process's own namespace hides other owners
    (hides_other_owners), as the daemon's unit does.
    """
    if (not isinstance(output, str) or not _OVERFLOW_NAMED.search(output)
            or NAMESPACE_FACT in output):
        return ""
    if read_here and not hides_other_owners():
        return ""
    return NAMESPACE_FACT


def with_namespace_fact(output: str, *, read_here: bool = False) -> str:
    """`output`, with NAMESPACE_FACT on a line after it when it names nobody,
    nogroup or 65534 (namespace_fact_for): once for the whole output, however
    many of its lines name one."""
    fact = namespace_fact_for(output, read_here=read_here)
    return f"{output.rstrip(chr(10))}\n{fact}" if fact else output


#: The options of the text readers below that take a value, by tool: the value
#: is the option's, never a file the command prints. grep's -e and -f give the
#: pattern (-f names a file of patterns, matched and never printed), so its first
#: operand is then a file like the rest.
_VALUED_SHORT_OPTIONS = {"grep": "efmABCdD", "head": "nc", "tail": "ncs"}
_VALUED_LONG_OPTIONS = {
    "grep": ("--regexp", "--file", "--max-count", "--after-context",
             "--before-context", "--context", "--directories", "--devices",
             "--label", "--binary-files", "--include", "--exclude",
             "--exclude-from", "--exclude-dir", "--group-separator"),
    "head": ("--lines", "--bytes"),
    "tail": ("--lines", "--bytes", "--sleep-interval", "--pid",
             "--max-unchanged-stats"),
}


def _files_printed(tool: str, args: list[str]) -> list[str]:
    """The files cat, grep, head or tail given `args` reads and prints: every
    operand but grep's pattern, and never an option's value."""
    short = _VALUED_SHORT_OPTIONS.get(tool, "")
    long = _VALUED_LONG_OPTIONS.get(tool, ())
    operands: list[str] = []
    pattern_given = False
    i = 0
    while i < len(args):
        arg = args[i]
        i += 1
        if arg == "--":
            operands += args[i:]
            break
        if arg.startswith("--"):
            name = arg.split("=", 1)[0]
            pattern_given |= tool == "grep" and name in ("--regexp", "--file")
            if name in long and "=" not in arg:
                i += 1
            continue
        if arg.startswith("-") and arg != "-":
            for at, flag in enumerate(arg[1:], start=1):
                if flag in short:
                    pattern_given |= tool == "grep" and flag in "ef"
                    if at == len(arg) - 1:
                        i += 1
                    break
            continue
        operands.append(arg)
    return operands[1:] if tool == "grep" and not pattern_given else operands


def reads_the_account_database(command: str) -> bool:
    """Whether `command` reads the account database's records rather than its
    own process's identity: id or groups given an account's name, getent's
    passwd, group or initgroups database, or cat, grep, head or tail printing
    /etc/passwd or /etc/group and no other file. One that prints another file
    beside them is not ("cat /etc/passwd /proc/self/status"; "grep /etc/passwd
    /var/log/app.log", whose first operand is the pattern; "grep -f /etc/passwd
    /var/log/app.log", whose -f names the patterns' file): what it prints of
    that file is the namespace's view. An owner read of those files (ls -l,
    stat) is not one either: it reads the namespace's view of who owns them."""
    try:
        argv = shlex.split(command)
    except ValueError:
        return False
    if not argv:
        return False
    tool = os.path.basename(argv[0])
    operands = [arg for arg in argv[1:] if not arg.startswith("-")]
    if tool in ("id", "groups"):
        return bool(operands)
    if tool == "getent":
        return bool(operands) and operands[0] in ("passwd", "group", "initgroups")
    if tool not in ("cat", "grep", "head", "tail"):
        return False
    files = _files_printed(tool, argv[1:])
    return bool(files) and all(os.path.normpath(path) in ACCOUNT_DATABASE_FILES
                               for path in files)


def fact_for_a_file_read(path: str | os.PathLike, output: str) -> str:
    """The line a file this process read itself (read_file, analyze_file)
    carries: ACCOUNT_DATABASE_FACT for /etc/passwd or /etc/group, whose text is
    the database's own record whatever the namespace; otherwise the
    namespace's line where it applies (namespace_fact_for, read_here)."""
    if os.path.normpath(os.fspath(path)) in ACCOUNT_DATABASE_FILES:
        return ACCOUNT_DATABASE_FACT
    return namespace_fact_for(output, read_here=True)


def with_account_database_fact(output: str) -> str:
    """`output`, with ACCOUNT_DATABASE_FACT on a line after it, once."""
    if not isinstance(output, str) or ACCOUNT_DATABASE_FACT in output:
        return output
    return f"{output.rstrip(chr(10))}\n{ACCOUNT_DATABASE_FACT}"


def hides_other_owners() -> bool:
    """Whether this process's user namespace leaves the overflow id unmapped, so
    that a 65534 it reads stands for an owner or a group it is not shown.

    Read from its own uid_map and gid_map (ID_MAPS): the daemon's unit maps the
    account's id alone (1000 1000 1); the initial namespace maps every id
    (0 0 4294967295), and there 65534 is the nobody account itself. A mapping
    that cannot be read is logged and taken as hiding, the way the daemon's
    unit runs.
    """
    for path in ID_MAPS:
        try:
            text = Path(path).read_text(encoding="ascii")
        except OSError as exc:
            logger.warning("%s could not be read (%s), so an owner read here is "
                           "told as the namespace's", path, exc)
            return True
        if not any(len(fields) == 3 and all(f.isdigit() for f in fields)
                   and int(fields[0]) <= OVERFLOW_ID < int(fields[0]) + int(fields[2])
                   for fields in (line.split() for line in text.splitlines())):
            return True
    return False


def unseen_owner_note(uid: int) -> str:
    """What follows an owner's uid where it is named: when it is the overflow id
    this process's namespace hides (hides_other_owners), that it is not the real
    owner; "" otherwise."""
    if uid == OVERFLOW_ID and uid != os.getuid() and hides_other_owners():
        return (", which is how every owner other than you reads inside the "
                "assistant's sandbox, root included, so the real owner is not "
                "known here")
    return ""


class _UnseenOwner(str):
    """_not_root_alone's reason when the owner it read is the overflow id of a
    namespace that hides it: `path` is the entry whose real owner it is not."""

    path = ""


def _not_root_alone(path: str) -> str | None:
    """Why the directory entry at `path` is not root's alone, in words; None when it is.

    Decided by ownership, never by a mode its owner can change: the entry, every
    directory above it, the same for the path it resolves to, and everything
    within it (a link within, and every directory above what it leads to), each
    owned by uid 0, none but a link writable by its group or by others. What the
    account owns is the account's to change, and an account-owned directory above
    lets it put another entry in that place. Inside a namespace that hides other
    owners, root's own entries read as the overflow id too, so such an entry is
    never taken for root's: the reason (an _UnseenOwner) says it cannot be seen.
    """
    uid = os.getuid()

    def components(spelled: str) -> list[str]:
        # The entry first, then each directory above it, so the reason names
        # the nearest one that is not root's alone.
        parts = os.path.abspath(spelled).split(os.sep)
        return [os.sep.join(parts[:i]) or os.sep for i in range(len(parts), 0, -1)]

    def judge(each: str) -> str | None:
        try:
            st = os.lstat(each)
        except OSError as exc:
            return f"{each} could not be read ({exc.strerror or exc})"
        if st.st_uid != 0:
            if st.st_uid != uid and st.st_uid == OVERFLOW_ID and hides_other_owners():
                unseen = _UnseenOwner(
                    f"{each} reads as owned by nobody (uid {st.st_uid}), which is "
                    f"how every owner other than you reads inside the assistant's "
                    f"sandbox, root included")
                unseen.path = each
                return unseen
            who = "this account" if st.st_uid == uid else "another account"
            return f"{each} is owned by {who} (uid {st.st_uid}), not root"
        if not stat.S_ISLNK(st.st_mode) and st.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            return f"{each} is writable by {'others' if st.st_mode & stat.S_IWOTH else 'its group'}"
        return None

    def root_alone(spelled: str) -> str | None:
        for each in components(spelled) + components(os.path.realpath(spelled)):
            why = judge(each)
            if why:
                return why
        return None

    why = root_alone(path)
    if why:
        return why
    resolved = os.path.realpath(path)
    if os.path.isdir(resolved):
        unread: list[OSError] = []
        for top, dirs, files in os.walk(resolved, onerror=unread.append):
            for name in dirs + files:
                why = root_alone(os.path.join(top, name))
                if why:
                    return why
        if unread:
            return f"{unread[0].filename} could not be read ({unread[0].strerror or unread[0]})"
    return None


def check_unit_dropins(unit: str) -> None:
    """Refuse a tool's service that a directory the account can change would change.

    Every drop-in and dependency directory the user manager would apply to
    `unit` (unit_directory_names x UNIT_DIRECTORY_SUFFIXES, in every directory of
    the search path the manager reports) that is present must be root's alone
    (_not_root_alone): one the account owns, whatever its mode, or one under a
    directory the account owns, is the account's to fill, and refuses the start,
    named with the reason. One that is root's alone is the administrator's, and
    is logged. Under the privileged runner the search path is the system
    manager's, and the same rule holds there: what an account other than root
    owns, that account can fill.
    """
    system = under_the_privileged_runner()
    who = "an account other than root" if system else "this account"
    for directory in unit_search_path():
        for name in unit_directory_names(unit):
            for suffix in UNIT_DIRECTORY_SUFFIXES:
                path = os.path.join(directory, name + suffix)
                if not os.path.lexists(path):
                    continue
                why = _not_root_alone(path)
                if why:
                    kind = ("a drop-in directory, whose files change the service"
                            if suffix == ".d" else
                            f"a dependency directory ({suffix}), whose entries the "
                            f"manager starts with the service")
                    if isinstance(why, _UnseenOwner):
                        raise ToolProcessNotStarted(
                            f"{path} is {kind}, in the user manager's unit search path "
                            f"and applied to the tool's service; {why}, so whether it "
                            f"is root's alone cannot be checked from here, and the "
                            f"tool's process was not started. Outside the sandbox, "
                            f"ls -ld {why.path} in a terminal shows its real owner.")
                    raise ToolProcessNotStarted(
                        f"{path} is {kind}, in the {_manager_name(system)}'s unit "
                        f"search path and applied to the tool's service; {why}, so "
                        f"{who} can change what it holds, and the tool's process was "
                        f"not started. Remove it if you did not create it.")
                logger.warning(
                    "%s applies to the tool's service; it, every directory above "
                    "it and everything within it are root's alone, so it is read "
                    "as the administrator's", path)


def launch_argv(argv: list[str], *, unit: str,
                runtime_max_sec: int | None = None,
                setenv_names: tuple[str, ...] = (),
                write_environment: bool = False,
                collect: bool = True,
                umask: str | None = None,
                kept: bool = False) -> list[str]:
    """The command line that starts `argv` as a tool service behind the boundary.

    With `write_environment` (every command the executor runs), the service
    unsets LOADER_UNSAFE_VARIABLES and env -i starts the command with
    tool_environment() and nothing else, so no value of the user manager's
    block reaches it; `argv[0]` must then be a path (resolved on TOOL_PATH by
    the caller) with no "=" in it, which env would read as an assignment. For
    an MCP server, intergen/mcp_client.py hands its configured variables over
    by name (`setenv_names`) and adds to this command line the written
    environment, the unsetting of LOADER_UNSAFE_VARIABLES and a launcher that
    keeps only those names.

    Without `collect` the service is started without --collect, so one that
    fails stays loaded with the manager's record of how it ended until its
    caller reads that record and clears it (service_end).

    With `umask` (an octal string), the service runs under that umask
    instead of the manager's default: a write that runs as the person asks for
    0077, so what it creates has the modes the privileged path gives it.

    A service told to end has STOP_GRACE_SECONDS to do it, then the manager kills
    what is left of it. With `kept` (safety.what_a_stop_keeps) nothing ever does,
    its own time limit included: its main process is told to end, once, and the
    service lasts until it has.

    Under the privileged runner the service is the system manager's
    (systemd-run --system, joining no namespace); everywhere else it is the user
    manager's, as it always was. On both, systemd-run is not quiet, so its start
    line can be read (read_launch_report).

    Raises ToolProcessNotStarted when a credential file is absent, cannot be
    read or cannot be named, when a state tree cannot be made present
    (held_state_trees), when the program cannot be named to env, or when a
    drop-in or dependency directory the account can change would apply to the
    service (check_unit_dropins), so nothing is started without its boundary.
    """
    if not argv:
        raise ToolProcessNotStarted("an empty command has no process to start")
    if write_environment and (not argv[0].startswith("/") or "=" in argv[0]):
        raise ToolProcessNotStarted(
            f"{argv[0]!r} is not a path env can start as the program, so the "
            f"tool's process was not started")
    try:
        credentials = credential_paths()
        held_read_only = read_only_paths()
    except dispatch_token.InstallOwnerUnresolved as exc:
        raise ToolProcessNotStarted(
            f"the account that owns this install could not be established "
            f"({exc}), so there is nothing to mask and the tool's process was "
            f"not started") from exc
    missing = []
    for path in credentials:
        try:
            os.lstat(path)
        except FileNotFoundError:
            missing.append(str(path))
        except OSError as exc:
            # Present or not, a path that cannot be read (a path that runs
            # through a file included) cannot be masked with certainty, so the
            # start is refused with what actually happened.
            raise ToolProcessNotStarted(
                f"{path} could not be read ({exc.strerror or exc}). A credential "
                f"file whose path cannot be read cannot be masked, so the tool's "
                f"process was not started.") from exc
    if missing:
        raise ToolProcessNotStarted(
            f"{', '.join(missing)} does not exist. A credential file that is "
            f"absent cannot be masked, so the tool's process was not started; "
            f"running intergen setup creates it.")
    read_back_link_counts(credentials)
    held_trees = held_state_trees()
    closed = closed_folders()
    environment = tool_environment() if write_environment else None
    check_unit_dropins(unit)
    # Under the privileged runner the system manager is the one root reaches.
    # systemd-run is not quiet on either manager: a start the manager refused
    # and a command that ran and failed both exit 1, and only its start line
    # tells them apart (read_launch_report).
    system = under_the_privileged_runner()
    run = [SYSTEMD_RUN, "--system" if system else "--user"]
    if collect:
        run.append("--collect")
    run += ["--wait", "--pipe", "--same-dir", "--expand-environment=no",
            f"--unit={unit}"]
    run += [f"--property={line}" for line in DAEMON_HARDENING]
    run += [f"--property=InaccessiblePaths={_quoted(p)}" for p in credentials]
    run += [f"--property=ReadOnlyPaths={_quoted(p)}" for p in held_trees]
    run += [f"--property=ReadOnlyPaths={_quoted(p, if_present=True)}"
            for p in held_read_only if p not in held_trees and p not in closed
            and not behind_a_closed_folder(p)]
    run += [f"--property=InaccessiblePaths={_quoted(p, if_present=True)}"
            for p in (*manager_socket_paths(), *closed)]
    if runtime_max_sec is not None:
        run.append(f"--property=RuntimeMaxSec={int(runtime_max_sec)}")
    run += (["--property=KillMode=mixed", "--property=SendSIGKILL=no",
             "--property=TimeoutStopSec=infinity"] if kept
            else [f"--property=TimeoutStopSec={STOP_GRACE_SECONDS}"])
    if umask is not None:
        if not umask or any(c not in "01234567" for c in umask):
            raise ToolProcessNotStarted(
                f"{umask!r} is not an octal umask, so the tool's process was "
                f"not started")
        run.append(f"--property=UMask={umask}")
    joined = None if system else own_service_unit()
    if joined:
        run.append(f"--property=JoinsNamespaceOf={joined}")
    # A name alone: systemd-run takes the value from its own environment, so a
    # value never appears in a process listing.
    run += [f"--setenv={name}" for name in setenv_names]
    if environment is None:
        return run + ["--"] + list(argv)
    run.append("--property=UnsetEnvironment=" + " ".join(LOADER_UNSAFE_VARIABLES))
    return (run + ["--", ENV, "-i"]
            + [f"{name}={value}" for name, value in environment.items()]
            + list(argv))


def read_launch_report(stderr: str, unit: str) -> tuple[bool, str]:
    """Whether the manager started `unit`, and the command's own standard error.

    systemd-run is not quiet on either manager (launch_argv). It writes its
    start line once the manager has accepted the service, and a summary of how
    the service ended after everything the command wrote. A start that failed
    has no start line, since nothing ran that could have written one, so its
    absence is the fact: (False, systemd-run's own words). A command that ran
    keeps its own output, with the start line and the summary taken out.
    """
    lines = stderr.split("\n")
    started = f"{_LAUNCH_STARTED}{unit}"
    for index, line in enumerate(lines):
        if line == started or line.startswith(started + "; "):
            del lines[index]
            break
    else:
        return False, stderr
    text = "\n".join(lines)
    at = text.rfind(_LAUNCH_FINISHED)
    if at != -1 and text[at:].partition("\n")[2].startswith(_LAUNCH_ENDED):
        # The summary's labels are right-aligned with spaces, and its first line
        # follows the command's last output directly when that ended without a
        # newline.
        while at > 0 and text[at - 1] == " ":
            at -= 1
        text = text[:at]
    return True, text


def _cleanup_wait(deadline: float | None) -> float:
    if deadline is None:
        return CLIENT_GRACE_SECONDS
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('the tool deadline left no time to confirm cleanup')
    return min(CLIENT_GRACE_SECONDS, remaining)


def stop_unit(unit: str, *, deadline: float | None = None) -> None:
    """Stop a tool's service whose waiting client has gone. Best effort, logged.

    The service outlives its client by design, so a client that is killed or
    gives up leaves the service running until it is stopped here, on the
    manager that started it.
    """
    manager = "--system" if under_the_privileged_runner() else "--user"
    try:
        completed = subprocess.run(
            [SYSTEMCTL, manager, "stop", unit],
            capture_output=True, text=True, timeout=_cleanup_wait(deadline),
            check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("could not stop the tool service %s: %s", unit, exc)
        return
    if completed.returncode != 0:
        logger.warning("stopping the tool service %s exited %d: %s", unit,
                       completed.returncode, completed.stderr.strip())


def service_end(unit: str, *, deadline: float | None = None) -> ServiceEnd | None:
    """How the tool's service `unit` ended, read from the manager that started
    it after its waiting client returned non-zero; the failed unit is then
    cleared there. Under the privileged runner that is the system manager, as
    for stop_unit; everywhere else the user manager.

    systemd-run's own exit status cannot tell a program the sandbox stopped
    from one that exited 1: a main process ended by a signal that dumps core
    (the system call filter's SIGSYS among them) makes the unit's Result
    core-dump, which systemd-run reports as 1 (measured on systemd 259.1). The
    manager keeps how the process ended on the unit itself, so a service whose
    end is read here is started without --collect (launch_argv): one that
    failed stays loaded, with that record, until this reads it and clears it
    (reset-failed); one that succeeded is collected as before. Read over the
    account's own runtime directory, never an address the environment names.
    None when the manager does not answer or holds no failed unit by that name:
    nothing is assumed then, and a unit left failed is logged.
    """
    manager = "--system" if under_the_privileged_runner() else "--user"
    env = {"PATH": TOOL_PATH, "LANG": "C", "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}
    try:
        shown = subprocess.run(
            [SYSTEMCTL, manager, "show", unit,
             "--property=LoadState,ActiveState,Result,ExecMainCode,ExecMainStatus"],
            capture_output=True, text=True, timeout=_cleanup_wait(deadline),
            check=False, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("how the tool service %s ended could not be read: %s", unit, exc)
        return None
    values = dict(line.partition("=")[::2] for line in str(shown.stdout or "").splitlines())
    if (shown.returncode != 0 or values.get("LoadState") != "loaded"
            or values.get("ActiveState") != "failed"):
        # A unit that is not loaded reads as Result=success with status 0,
        # which says nothing of the unit that ran.
        return None
    try:
        ended = ServiceEnd(values.get("Result", ""),
                           _EXEC_MAIN_CODES.get(int(values.get("ExecMainCode", "")), ""),
                           int(values.get("ExecMainStatus", "")))
    except ValueError:
        ended = None
    try:
        cleared = subprocess.run(
            [SYSTEMCTL, manager, "reset-failed", unit],
            capture_output=True, text=True, timeout=_cleanup_wait(deadline),
            check=False, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("the failed tool service %s could not be cleared: %s", unit, exc)
    else:
        if cleared.returncode != 0:
            logger.warning("clearing the failed tool service %s exited %d: %s", unit,
                           cleared.returncode, str(cleared.stderr or "").strip())
    return ended


#: How long a service told to end has before the manager kills what is left of it.
#: Written on every service, so no default of the machine's decides it (launch_argv).
STOP_GRACE_SECONDS = 90

#: How often a command that was told to end is looked at (wind_down).
WIND_DOWN_LOOK_SECONDS = 0.1


class ToolService:
    """One command's service, shared by the worker that waits for it and the closer
    that ends it when its turn stops (wind_down).

    `kept` says why it is told to end and never cut, "" when it may be
    (safety.what_a_stop_keeps). `result` is what its client returned, once it has.
    How it ended is read from the manager once, by whichever of the two asks first,
    since that read clears the failed service (service_end)."""

    def __init__(self, unit: str, kept: str = ""):
        self.unit = unit
        self.kept = kept
        self.returned = threading.Event()
        self.result: subprocess.CompletedProcess | None = None
        self._lock = threading.Lock()
        self._read = False
        self._end: ServiceEnd | None = None

    def ended(self, *, deadline: float | None = None) -> ServiceEnd | None:
        with self._lock:
            if not self._read:
                self._end = service_end(self.unit, deadline=deadline)
                self._read = True
            return self._end

    def ended_by_a_signal(self) -> bool:
        """Whether the client's own summary says a signal ended the main process
        (a service that ended on the stop's own signal reads as a success)."""
        report = self.result.stderr if self.result is not None else ""
        return " code=killed" in (report or "").rpartition(_LAUNCH_ENDED[:-1])[2]


def _asked_of_the_manager(verb: list[str], unit: str) -> bool:
    """Ask the manager that started `unit` for one thing; True when it took it."""
    manager = "--system" if under_the_privileged_runner() else "--user"
    try:
        completed = subprocess.run(
            [SYSTEMCTL, manager, *verb, unit], capture_output=True, text=True,
            timeout=CLIENT_GRACE_SECONDS, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("%s of the tool service %s: %s", verb[0], unit, exc)
        return False
    return completed.returncode == 0


def wind_down(service: ToolService, wind) -> str:
    """End a command's service when its turn stopped, wait until it has ended, and
    say how, as the manager saw it:

    "finished"   it had ended before the stop
    "stopped"    it was told to end, and ended
    "cut off"    Force stop ended it (`wind`.forced)
    "timed out"  it did not end, and the manager ended it STOP_GRACE_SECONDS later
    "running"    whether it has ended could not be read

    Every process of the service is told to end; of one that is kept, its main
    process alone, and nothing ever ends that one but itself. The request that
    started the command stays open until this returns. `wind` (turn_work.WindDown)
    is told that it began, and is asked for the person's second press."""
    if service.returned.is_set() and service_running(service.unit) is False:
        return "finished"
    wind.begin(service.kept)
    asked_at = None
    cut = False
    unread_since = None
    while True:
        # A stop that comes while the client is still asking the manager for the
        # service finds no service yet, so it is asked again until it is taken.
        if asked_at is None and _asked_of_the_manager(["stop", "--no-block"], service.unit):
            asked_at = time.monotonic()
        if service.returned.wait(WIND_DOWN_LOOK_SECONDS):
            running = service_running(service.unit)
            if running is False:
                break
            now = time.monotonic()
            unread_since = (unread_since or now) if running is None else None
            if unread_since is not None and now - unread_since >= CLIENT_GRACE_SECONDS:
                return "running"
            time.sleep(WIND_DOWN_LOOK_SECONDS)
        if not cut and not service.kept and wind.forced():
            cut = _asked_of_the_manager(["kill", "--signal=SIGKILL"], service.unit)
        wind.look(lambda: service_running(service.unit))
    end = service.ended()
    if cut:
        return "cut off"
    if (end is not None and end.result == "timeout" and asked_at is not None
            and time.monotonic() - asked_at >= STOP_GRACE_SECONDS - 1):
        return "timed out"
    return "stopped"


#: How long the turn's owner gives a tool's service it stops at the turn's end
#: to be seen to end (end_with_the_turn) before the reply says it was not.
STOP_SEEN_SECONDS = 2.0

#: The states the manager gives a service whose processes may still run.
_STILL_RUNNING = frozenset({"active", "activating", "deactivating", "reloading", "refreshing"})


def service_running(unit: str, *, deadline: float | None = None,
                    system: bool | None = None) -> bool | None:
    """Whether the manager that started the tool's service `unit` holds it
    running (its processes may still run): False once it is inactive, failed
    or no longer loaded (a service that ended cleanly is collected), True
    while it is in any other state, None when the manager does not answer.
    `system` names the manager for a caller on the other side of the privileged
    runner; without it, this side's own is asked."""
    if system is None:
        system = under_the_privileged_runner()
    manager = "--system" if system else "--user"
    env = {"PATH": TOOL_PATH, "LANG": "C", "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}
    try:
        shown = subprocess.run(
            [SYSTEMCTL, manager, "show", unit, "--property=LoadState,ActiveState"],
            capture_output=True, text=True, timeout=_cleanup_wait(deadline),
            check=False, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("whether the tool service %s still runs could not be read: %s", unit, exc)
        return None
    values = dict(line.partition("=")[::2] for line in str(shown.stdout or "").splitlines())
    if shown.returncode != 0 or "LoadState" not in values or "ActiveState" not in values:
        return None
    if values["LoadState"] != "loaded":
        return False
    return values["ActiveState"] in _STILL_RUNNING


def end_with_the_turn(unit: str, client_returned: threading.Event,
                      seconds: float = STOP_SEEN_SECONDS) -> str:
    """End the tool's service `unit` when the turn that started it ends, and
    say what was seen of its end: the closer a started action holds for it
    (http_deadline.hand_over), run by the turn's owner before the reply.

    "finished" when its client had returned before the turn's end and the
    manager no longer holds it running: the command had ended. Otherwise it
    is stopped as its own limit stops it (stop_unit), again until its client
    returns, since a stop that comes while the client is still asking the
    manager for the service finds no service yet; "stopped" once the client
    has returned and the manager no longer holds it running, "running" when
    that is not seen within `seconds`: its stop has been asked for, and
    whether it has ended is not known."""
    end = time.monotonic() + seconds
    if client_returned.is_set() and service_running(unit, deadline=end) is False:
        return "finished"
    while True:
        stop_unit(unit, deadline=end)
        remaining = end - time.monotonic()
        if client_returned.wait(max(0.0, min(0.05, remaining))):
            if service_running(unit, deadline=end) is False:
                return "stopped"
        if time.monotonic() >= end:
            return "running"
