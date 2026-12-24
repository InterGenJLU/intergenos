# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Open the installed desktop applications, and list them.

Installed applications are found by scanning the standard XDG directories
for desktop entries.

WHERE AN APPLICATION STARTS. In the person's own session, the way their
desktop starts one: as a transient service of their systemd user manager
(systemd-run --user, the launcher intergen.tool_process already uses), with
the manager's environment, outside the assistant service's own unit, sandbox
and mount namespace. Started as a child of the daemon, through gio launch, an
application inherited the daemon's system-call filter, and GNOME Calculator
was killed by it on fchown while the tool reported a launch from gio's exit
alone (measured on a reference machine, 2026-11-03). The service is named as
systemd's convention names a launched application (unit_name) and collected
by the manager once it ends.

WHAT STARTS. The program the desktop entry's Exec line names, read as the
Desktop Entry Specification reads it (desktop_entry_argv): nothing is opened
with it, so the field codes that would name files are dropped, and the
application starts with no arguments of the assistant's. A name is resolved
on the fixed tool_process.TOOL_PATH, never on an inherited PATH. An entry that
runs in a terminal runs in GNOME Terminal, which waits for its program.

WHEN IT IS A LAUNCH. Only when the application's service is still running
after SETTLE_SECONDS. A service that ended sooner is told with the result the
user manager gave it; one whose program exited at once with status 0 while
the application holds its own name on the session bus handed the request to
an instance already running, and is told as that.

WHAT IT DOES NOT COVER, named rather than claimed:
  * an application that ends after the settle has been reported launched;
  * an entry's TryExec and DBusActivatable keys are not read: the program its
    Exec line names is started, which a single-instance application turns
    into a hand-off to its running instance.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from typing import Any

from intergen import tool_process
from intergen.held_open import HeldOpenRefused, open_regular
from intergen.interfaces.tool import BaseTool, MachineReach
from intergen.interfaces.types import SafetyTier, ToolResult, ToolSchema
from intergen.private_state import data_dir_path

log = logging.getLogger(__name__)

# What people call a program in more words, each read as the one word.
IN_MORE_WORDS = (("google chrome", "chrome"), ("microsoft edge", "edge"), ("mozilla firefox", "firefox"), ("visual studio code", "vscode"),
                 ("vs code", "vscode"), ("claude code", "claude-code"), ("gnome shell", "gnome-shell"), ("gnome desktop", "gnome"),
                 ("libre office", "libreoffice"), ("node js", "node"), ("python 3", "python3"), ("vlc media player", "vlc"),
                 ("microsoft office", "office"), ("ms office", "office"), ("office 365", "office"), ("microsoft word", "word"), ("ms word", "word"),
                 ("microsoft excel", "excel"), ("ms excel", "excel"), ("microsoft powerpoint", "powerpoint"), ("microsoft outlook", "outlook"),
                 ("microsoft teams", "teams"), ("adobe photoshop", "photoshop"), ("adobe lightroom", "lightroom"), ("adobe illustrator", "illustrator"),
                 ("adobe acrobat", "acrobat"), ("adobe reader", "acrobat"), ("acrobat reader", "acrobat"), ("sublime text", "sublime"),
                 ("obs studio", "obs"), ("davinci resolve", "davinci-resolve"), ("tor browser", "tor-browser"))


def also_called(name: str) -> list[str]:
    """What else people call a program: "vs code" is vscode and visual studio code, "the firefox browser" is firefox and
    "gnome terminal" the terminal."""
    plain = re.sub(r"^gnome | (?:web )?browser$", "", name)
    one = dict(IN_MORE_WORDS).get(plain, plain)
    return [other for other in dict.fromkeys((plain, one, *(words for words, its in IN_MORE_WORDS if its == one))) if other != name]


_OFFICE = ("suite", "program", "app", "application", "package")
# A kind: what one is called, and several; the phrases a person says; and what
# its entry holds, one of the sets of categories whole, or the type it opens.
KINDS = (
    ("a file manager", "file managers", ("file manager", "file browser", "file explorer"), ({"FileManager"},)),
    ("a web browser", "web browsers", ("web browser", "internet browser", "browser"), ({"WebBrowser"},)),
    ("a part of an office suite", "parts of an office suite", tuple(f"office {what}" for what in _OFFICE),
     ({"WordProcessor"}, {"Spreadsheet"}, {"Presentation"})),
    ("a word processor", "word processors", ("word processor",), ({"WordProcessor"},)),
    ("a video player", "video players", ("video player", "movie player", "film player"), ({"Video", "Player"},)),
    ("a music player", "music players", ("music player", "audio player", "mp3 player"), ({"Audio", "Player"},)),
    ("a media player", "media players", ("media player",), ({"AudioVideo", "Player"},)),
    ("an email client", "email clients", tuple(f"{mail} {what}" for mail in ("email", "mail") for what in ("client", "program", "app")),
     ({"Email"},)),
    ("a text editor", "text editors", ("text editor",), ({"TextEditor"},)),
    ("a PDF viewer", "PDF viewers", ("pdf reader", "pdf viewer"), ({"Viewer", "application/pdf"},)),
    ("a terminal", "terminals", ("terminal", "terminal emulator"), ({"TerminalEmulator"},)),
    ("a calculator", "calculators", ("calculator",), ({"Calculator"},)),
)


def kind_called(name: str) -> "tuple | None":
    """The kind of application a name says, and no one application's: "browser", "music player", "email"."""
    said = " ".join(name.lower().split())
    return next((kind for kind in KINDS if {said, f"{said} app"} & set(kind[2])), None)


# A page of the settings by a word its own entry shares with other pages'.
_PAGE_OF = {"audio": "sound", "volume": "sound", "screen": "display", "monitor": "display"}


def entry_kinds(desktop_file: Path) -> set[str]:
    """The categories of an application and the types it opens, by its own desktop entry."""
    lines = _entry_bytes(desktop_file).decode("utf-8", "replace").splitlines()
    start = lines.index("[Desktop Entry]") + 1 if "[Desktop Entry]" in lines else len(lines)
    said = set()
    for line in lines[start:]:
        if line.startswith("["):
            break
        if line.startswith(("Categories=", "MimeType=")):
            said.update(line.partition("=")[2].split(";"))
    return said


# The system data directories when XDG_DATA_DIRS is unset or empty, in their
# order (environment.d(5); xdg-desktop-menu's search path).
DEFAULT_DATA_DIRS = (
    Path("/usr/local/share"),
    Path("/usr/share"),
)


def application_dirs() -> list[Path]:
    """The directories the desktop-entry search reads, in the order it reads
    them, resolved when the search runs. The person's own comes first, so their
    entry overrides a system entry of the same name: the data home's
    (XDG_DATA_HOME, ~/.local/share when it is unset or empty; data_dir_path() is
    InterGen's tree in the data home, so its parent is the data home itself).
    Then each XDG_DATA_DIRS directory in order, DEFAULT_DATA_DIRS when it is
    unset or empty. An entry that is not an absolute path is skipped, and said
    so in the log: it would name a directory relative to wherever the process
    started."""
    value = os.environ.get("XDG_DATA_DIRS", "")
    data_dirs = []
    for entry in value.split(":"):
        if entry.startswith("/"):
            data_dirs.append(Path(entry))
        elif entry:
            log.warning("XDG_DATA_DIRS entry %r is not an absolute path; the "
                        "desktop-entry search does not read it", entry)
    if not value:
        data_dirs = list(DEFAULT_DATA_DIRS)
    return [data_dir_path().parent / "applications",
            *(directory / "applications" for directory in data_dirs)]

#: How long a started application must still be running before its start is
#: reported as a launch. Measured on a reference machine (2026-11-03, systemd
#: 259.1): a start that failed in GTK's own startup ended its service 0.064 s
#: after it began (3 of 3), a program killed by a signal 0.019 s after, and the
#: second start of a single-instance application handed over to the first and
#: ended 0.164 s after; GNOME Calculator was running at 0.5, 1, 2 and 3 s in
#: each of three starts. Two seconds is twelve times the slowest of those ends.
SETTLE_SECONDS = 2.0

# The Exec line's field codes (Desktop Entry Specification 1.5, "The Exec
# key"). With no file or URL to open, the file codes name nothing, and the
# deprecated codes are removed.
_FILE_CODES = frozenset({"%f", "%F", "%u", "%U"})
_DEPRECATED_CODES = frozenset({"%d", "%D", "%n", "%N", "%v", "%m"})

# What systemd-run --wait prints once the service it started has ended
# (measured at systemd 259.1).
_FINISHED = re.compile(r"^\s*Finished with result: (\S+)\s*$", re.MULTILINE)
_TERMINATED = re.compile(
    r"^\s*Main processes terminated with: code=(\S+), status=(\S+)\s*$", re.MULTILINE)

# A well-known name on the bus: two or more dot-separated elements, none
# starting with a digit (the D-Bus Specification, "Bus names").
_BUS_NAME = re.compile(r"[A-Za-z_-][A-Za-z0-9_-]*(?:\.[A-Za-z_-][A-Za-z0-9_-]*)+")


class LaunchNotStarted(RuntimeError):
    """The application was not started; the words say why."""


def _installed(program: str) -> str | None:
    """The executable a desktop entry's program word names, or None: an
    absolute path as written, a name looked up on tool_process.TOOL_PATH, whose
    directories are root's, so a directory the account can write never
    decides which program a name starts."""
    path = program if program.startswith("/") else shutil.which(program, path=tool_process.TOOL_PATH)
    if path and os.path.isfile(path) and os.access(path, os.X_OK):
        return path
    return None


def _entry_bytes(desktop_file: Path) -> bytes:
    """A desktop entry's bytes, read only as a regular file: an entry's name in
    a directory the person's account writes can name a FIFO or a device, whose
    ordinary open would hold the tool until something arrived at its other end,
    so the open answers at once and anything but a regular file is refused
    (held_open.open_regular) before a byte is read."""
    fd = open_regular(desktop_file, os.O_RDONLY)
    with os.fdopen(fd, "rb") as stream:
        return stream.read()


def _entry_keys(desktop_file: Path) -> dict[str, Any]:
    """The [Desktop Entry] keys a start reads (Exec, Icon, Path and Terminal),
    read by GLib's own key-file reader, as gio reads them: its string escapes
    undone, and a value it cannot interpret refused. A key the entry does not
    have is left out. Raises LaunchNotStarted when the file cannot be read.

    The bytes are read here (_entry_bytes) and handed to the reader whole:
    GLib's own load from a file opens the name with an ordinary open, which an
    entry replaced by a FIFO after the search found it would hold."""
    import gi
    gi.require_version("GLib", "2.0")
    from gi.repository import GLib

    try:
        data = _entry_bytes(desktop_file)
    except OSError as exc:
        raise LaunchNotStarted(
            f"its desktop entry could not be read ({str(exc).rstrip('.')})") from exc
    keyfile = GLib.KeyFile()
    keys: dict[str, Any] = {}
    try:
        keyfile.load_from_bytes(GLib.Bytes.new(data), GLib.KeyFileFlags.NONE)
        for key, read in (("Exec", keyfile.get_string), ("Icon", keyfile.get_string),
                          ("Path", keyfile.get_string), ("Terminal", keyfile.get_boolean)):
            try:
                keys[key] = read("Desktop Entry", key)
            except GLib.Error as exc:
                if not exc.matches(GLib.key_file_error_quark(), GLib.KeyFileError.KEY_NOT_FOUND):
                    raise
    except GLib.Error as exc:
        raise LaunchNotStarted(f"its desktop entry could not be read ({exc.message})") from exc
    return keys


def _expanded(word: str, display_name: str, desktop_file: Path) -> str:
    """One Exec word with its field codes filled for a start that opens
    nothing: %c the name, %k the entry's own path, %% a percent sign, and
    every other code, a file's or a deprecated one, nothing."""
    out: list[str] = []
    i = 0
    while i < len(word):
        if word[i] == "%" and i + 1 < len(word):
            code = word[i + 1]
            out.append({"%": "%", "c": display_name, "k": str(desktop_file)}.get(code, ""))
            i += 2
            continue
        out.append(word[i])
        i += 1
    return "".join(out)


def desktop_entry_argv(desktop_file: Path, display_name: str) -> tuple[list[str], str | None]:
    """The command an application's desktop entry starts with when it opens
    nothing, and its working directory (the entry's Path, or None).

    The Exec value is read as gio reads it: GLib's key-file reader undoes its
    string escapes (_entry_keys), and GLib's g_shell_parse_argv reads its
    quoting; then the field codes are filled (_expanded), a word that was a
    code alone and names nothing is dropped, and %i alone becomes --icon and
    the entry's Icon. An entry with Terminal=true runs in GNOME Terminal with
    --wait, so the terminal's service lives as long as the program in it.
    Raises LaunchNotStarted when the entry or its Exec line cannot be read or
    its program is not installed.
    """
    import gi
    gi.require_version("GLib", "2.0")
    from gi.repository import GLib

    keys = _entry_keys(desktop_file)
    try:
        _, words = GLib.shell_parse_argv(keys.get("Exec", ""))
    except GLib.Error as exc:
        if exc.matches(GLib.shell_error_quark(), GLib.ShellError.EMPTY_STRING):
            words = []
        else:
            raise LaunchNotStarted(f"its Exec line could not be read ({exc.message})") from exc
    argv: list[str] = []
    for word in words:
        if word in _FILE_CODES or word in _DEPRECATED_CODES:
            continue
        if word == "%i":
            if keys.get("Icon"):
                argv += ["--icon", keys["Icon"]]
            continue
        expanded = _expanded(word, display_name, desktop_file)
        if expanded or not word:
            argv.append(expanded)
    if not argv:
        raise LaunchNotStarted("its desktop entry names no program to start")
    program = _installed(argv[0])
    if program is None:
        raise LaunchNotStarted(
            f"the program its desktop entry names, {argv[0]!r}, is not installed "
            f"({'as that path' if argv[0].startswith('/') else 'in ' + tool_process.TOOL_PATH})")
    argv[0] = program
    if keys.get("Terminal"):
        terminal = _installed("gnome-terminal")
        if terminal is None:
            raise LaunchNotStarted(
                "it runs in a terminal, and GNOME Terminal, the terminal it is "
                "started in, is not installed")
        argv = [terminal, "--wait", "--", *argv]
    return argv, keys.get("Path") or None


def unit_name(desktop_file: Path) -> str:
    """The service an application starts as: app-intergen-<id>@<random>.service,
    systemd's convention for a launched application (app-<launcher>-<application
    id>@<random>.service), the id the desktop entry's own, escaped as
    systemd-escape escapes a string, and cut whole escapes at a time so the name
    stays within systemd's 255 characters."""
    escaped = ""
    for i, char in enumerate(desktop_file.stem):
        piece = (char if (char.isascii() and (char.isalnum() or char in ":_" or (char == "." and i)))
                 else "".join(f"\\x{byte:02x}" for byte in char.encode()))
        if len(escaped) + len(piece) > 200:
            break
        escaped += piece
    return f"app-intergen-{escaped}@{secrets.token_hex(8)}.service"


def _client_environment() -> dict[str, str]:
    """systemd-run's, systemctl's and busctl's own environment: the fixed PATH,
    the C locale (their reports are read here) and the account's runtime
    directory, through which they reach its user manager. Nothing of the
    daemon's own environment is handed on; the application takes the user
    manager's, as one the desktop starts does."""
    return {"PATH": tool_process.TOOL_PATH, "LANG": "C",
            "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}


class OpenApplicationTool(BaseTool):
    """Launch desktop applications."""

    # It starts an installed program by name; no argument names a host or an address.
    leaves_the_machine = MachineReach.NEVER

    @property
    def name(self) -> str:
        return "open_application"

    @property
    def description(self) -> str:
        return (
            "Launch an installed desktop APPLICATION by name (searches "
            ".desktop files), or list the installed desktop applications. Use "
            "this only for GUI applications — not for systemd services (use "
            "manage_services) or software packages (use manage_packages)."
        )

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": (
                            "Application name to launch (e.g., 'Firefox', "
                            "'Files', 'Terminal', 'Settings')."
                        ),
                    },
                    "list_apps": {
                        "type": "boolean",
                        "description": "If true, list available applications instead of launching.",
                        "default": False,
                    },
                },
                "required": [],
            },
            safety_tier=SafetyTier.AUTO,
        )

    def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Launch the application or list available apps."""
        if arguments.get("list_apps"):
            return self._list_applications()

        app_name = arguments.get("name", "").strip()
        if not app_name:
            # Nothing was launched: told in its own words, never narrated as a
            # launch that errored.
            return ToolResult(
                call_id="", name=self.name,
                content="Error: no application name provided",
                success=False,
                executed=False, outcome="invalid_arguments",
                refusal="no application was named to open",
            )

        return self._launch_application(app_name)

    def _list_applications(self) -> ToolResult:
        """List all installed desktop applications."""
        apps = self._discover_apps()
        if not apps:
            return ToolResult(
                call_id="", name=self.name,
                content="No desktop applications found",
                success=False,
            )

        lines = ["Installed applications:\n"]
        for display_name, desktop_file in sorted(apps, key=lambda x: x[0].lower()):
            lines.append(f"  {display_name}  ({desktop_file.name})")

        return ToolResult(
            call_id="", name=self.name,
            content="\n".join(lines),
            success=True,
        )

    def _launch_application(self, app_name: str) -> ToolResult:
        """Find and launch an application by name."""
        apps = self._discover_apps()
        search = app_name.lower()

        # What the name is first, then the kind it says, then substring match
        fits = self._fitting(app_name, apps)
        if len(fits) > 1:
            return ToolResult(
                call_id="", name=self.name,
                content=(f"Error: {app_name!r} fits {len(fits)} installed applications: "
                         f"{', '.join(shown for shown, _file in fits)}. Name the one to open."),
                success=False,
                executed=False, outcome="invalid_arguments",
                refusal=f"{len(fits)} installed applications match {app_name!r}, and one is to be named",
            )
        match = fits[0] if fits else None

        if match is None:
            for display_name, desktop_file in apps:
                if search in display_name.lower() or search in desktop_file.stem.lower():
                    match = (display_name, desktop_file)
                    break

        if match is None:
            # Show available apps to help the user
            available = sorted(set(name for name, _ in apps))[:20]
            return ToolResult(
                call_id="", name=self.name,
                content=(
                    f"Application '{app_name}' not found.\n"
                    f"Available: {', '.join(available)}"
                ),
                success=False,
                # Nothing was launched. The words name the call's own name,
                # quoted, and none of the installed entries' text.
                executed=False, outcome="not_found",
                refusal=f"no installed application matches {app_name!r}",
            )

        display_name, desktop_file = match
        log.info("Launching application: %s (%s)", display_name, desktop_file.name)
        return self._start(display_name, desktop_file)

    def _not_started(self, display_name: str, why: str) -> ToolResult:
        # Nothing of the application ran: told in its own words, never
        # narrated as a launch that went wrong.
        return ToolResult(
            call_id="", name=self.name,
            content=f"{display_name} was not started: {why}",
            success=False,
            executed=False, outcome="not_started",
            refusal=f"{display_name} was not started: {why}",
        )

    def _start(self, display_name: str, desktop_file: Path) -> ToolResult:
        """Start the application as its own service of the person's user
        manager and read, after the settle, whether it is still running.

        The starting client is systemd-run --wait: it holds the service until
        it ends and then reports the result the manager gave it, which a
        collected service no longer has once it is gone. A client still
        waiting at the settle means a service still running; the client is
        then let go, and the service runs on without it (measured at systemd
        259.1: a client sent SIGTERM or SIGKILL leaves its service active).
        """
        try:
            argv, workdir = desktop_entry_argv(desktop_file, display_name)
        except LaunchNotStarted as exc:
            return self._not_started(display_name, str(exc))
        unit = unit_name(desktop_file)
        command = [tool_process.SYSTEMD_RUN, "--user", "--collect", "--wait",
                   "--expand-environment=no", f"--unit={unit}",
                   "--property=Type=exec", "--property=ExitType=cgroup"]
        if workdir:
            command.append(f"--working-directory={workdir}")
        command += ["--", *argv]
        try:
            client = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, text=True, env=_client_environment())
        except OSError as exc:
            return self._not_started(
                display_name, f"the user manager could not be asked to start it ({exc})")
        try:
            _, report = client.communicate(timeout=SETTLE_SECONDS)
        except subprocess.TimeoutExpired:
            state = self._unit_state(unit)
            if state.get("ActiveState") == "active":
                self._release(client, unit)
                log.info("%s is running as %s", display_name, unit)
                return ToolResult(
                    call_id="", name=self.name,
                    content=f"Launched {display_name}",
                    success=True,
                )
            # It ended between the settle and the read: its client reports it.
            try:
                _, report = client.communicate(timeout=tool_process.CLIENT_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                self._release(client, unit)
                return ToolResult(
                    call_id="", name=self.name,
                    content=(f"{display_name} did not stay running: its service "
                             f"{unit} reads {state.get('ActiveState', 'unknown')} "
                             f"after the settle"),
                    success=False,
                )
        return self._ended(display_name, desktop_file, unit, report or "")

    def _ended(self, display_name: str, desktop_file: Path, unit: str,
               report: str) -> ToolResult:
        """What a start whose service ended within the settle was, from the
        starting client's report of the result the manager gave it."""
        finished = _FINISHED.search(report)
        if finished is None:
            # No service ran: the manager refused the start, or could not be
            # reached; its own words say which.
            why = " ".join(report.split()) or "the user manager gave no reason"
            return self._not_started(display_name, f"the user manager did not start it ({why})")
        result = finished.group(1)
        terminated = _TERMINATED.search(report)
        code, status = terminated.groups() if terminated else ("unknown", "unknown")
        if result == "success" and code == "exited" and status.startswith("0"):
            if self._instance_running(desktop_file):
                return ToolResult(
                    call_id="", name=self.name,
                    content=f"{display_name} was already running; the new start handed over to it.",
                    success=True,
                )
            return ToolResult(
                call_id="", name=self.name,
                content=(f"{display_name} did not stay running: its program exited at "
                         f"once with status 0, and no running {display_name} took the "
                         f"request."),
                success=False,
            )
        return ToolResult(
            call_id="", name=self.name,
            content=(f"{display_name} did not stay running: its service ended within "
                     f"{SETTLE_SECONDS:g} s of its start, with the result {result} "
                     f"({code}, status {status})."),
            success=False,
        )

    def _unit_state(self, unit: str) -> dict[str, str]:
        """The service's state as the user manager reports it; empty when it
        cannot be read."""
        try:
            done = subprocess.run(
                [tool_process.SYSTEMCTL, "--user", "show", unit,
                 "--property=ActiveState,SubState,Result"],
                capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL,
                timeout=tool_process.CLIENT_GRACE_SECONDS, env=_client_environment())
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.warning("could not read the state of %s: %s", unit, exc)
            return {}
        return dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)

    def _instance_running(self, desktop_file: Path) -> bool:
        """Whether the application's own name, its desktop entry's id, has an
        owner on the person's session bus: a single-instance application holds
        it while it runs, and a second start of it hands over and exits 0. A
        page of the settings is shown by the settings' own instance."""
        name = "org.gnome.Settings" if re.fullmatch(r"gnome-.+-panel", desktop_file.stem) else desktop_file.stem
        if len(name) > 255 or not _BUS_NAME.fullmatch(name):
            return False
        try:
            done = subprocess.run(
                [tool_process.BUSCTL, f"--address=unix:path=/run/user/{os.getuid()}/bus",
                 "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                 "org.freedesktop.DBus", "NameHasOwner", "s", name],
                capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL,
                timeout=tool_process.CLIENT_GRACE_SECONDS, env=_client_environment())
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.warning("could not ask the session bus for %s: %s", name, exc)
            return False
        return done.stdout.strip() == "b true"

    def _release(self, client: Any, unit: str) -> None:
        """Let the starting client go; the service it started runs on."""
        client.terminate()
        try:
            client.communicate(timeout=tool_process.CLIENT_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            log.warning("the starting client of %s did not end when asked", unit)

    def installed_application_named(self, name: str) -> tuple[str, Path] | None:
        """The installed application a name IS, or None: its display name
        ("GNU Image Manipulation Program", "Calculator"), its desktop file's
        id ("gimp", "org.gnome.Calculator") or that id's last part
        ("calculator"), in any case; then what else people call it ("vs
        code", "the chrome browser"). Exact, never the substring match a
        launch falls back to, which reads "ps" as Maps: a name found only
        inside another is no application's name. Reads the desktop files
        and launches nothing."""
        return self._application_called(name, self._discover_apps()) or self._settings_page(name)

    def applications_called(self, name: str) -> list[tuple[str, Path]]:
        """The installed applications a name fits, by the names they show: the
        one it is, or every one of the kind it says ("browser", "music
        player"), which their own entries' categories tell."""
        return self._fitting(name, self._discover_apps())

    def _fitting(self, name: str, apps: list[tuple[str, Path]]) -> list[tuple[str, Path]]:
        one = self._application_called(name, apps) or self._settings_page(name)
        kind = kind_called(name) if one is None else None
        fits = [] if one is None else [one]
        for app in apps if kind is not None else ():
            try:
                if any(these <= entry_kinds(app[1]) for these in kind[3]):
                    fits.append(app)
            except OSError:
                continue
        # Two entries that show one name are one application to the person, the entry found first.
        return sorted({app[0].lower(): app for app in reversed(fits)}.values(), key=lambda app: app[0].lower())

    @staticmethod
    def _application_called(name: str, apps: list[tuple[str, Path]]) -> tuple[str, Path] | None:
        """Of ``apps``, the one ``name`` is: by the name it shows before any
        by its desktop file's id, and by the name as said before what else
        people call it."""
        said = " ".join((name or "").lower().split())
        for wanted in filter(None, (said, *also_called(said))):
            for display_name, desktop_file in apps:
                if wanted == display_name.lower():
                    return display_name, desktop_file
            for display_name, desktop_file in apps:
                desktop_id = desktop_file.stem.lower().removesuffix(".application")
                if wanted in (desktop_id, desktop_id.rsplit(".", 1)[-1]):
                    return display_name, desktop_file
        return None

    @staticmethod
    def _settings_page(name: str) -> tuple[str, Path] | None:
        """The page of the settings a name says ("sound settings", "wifi
        settings"), by the entry each page has, which no menu shows: the page
        of that name, else the only one whose keywords hold the word."""
        said = re.fullmatch(r"(.+) settings", " ".join((name or "").lower().split()))
        if said is None:
            return None

        def plain(words: str) -> str:
            return words.replace("-", "").replace("&", "and").removesuffix("s")
        wanted, keyed = plain(_PAGE_OF.get(said[1], said[1])), []
        for directory in application_dirs():
            for entry in sorted(directory.glob("gnome-*-panel.desktop")):
                try:
                    lines = _entry_bytes(entry).decode("utf-8", "replace").splitlines()
                except OSError:
                    continue
                keys = dict(line.split("=", 1) for line in reversed(lines) if line.startswith(("Name=", "Keywords=")))
                shown = keys.get("Name", "")
                page = f"{shown} settings", entry
                if wanted in map(plain, (entry.stem.removeprefix("gnome-").removesuffix("-panel"),
                                         shown.lower(), *shown.lower().split(" & "))):
                    return page
                if wanted in map(plain, keys.get("Keywords", "").lower().split(";")):
                    keyed.append(page)
        return keyed[0] if len(keyed) == 1 else None

    def _discover_apps(self) -> list[tuple[str, Path]]:
        """Discover installed .desktop files and extract display names.

        Returns list of (display_name, desktop_file_path) tuples.
        Skips hidden apps (NoDisplay=true) and apps without a Name.
        """
        apps = []
        seen = set()

        for app_dir in application_dirs():
            if not app_dir.is_dir():
                continue
            for desktop_file in app_dir.glob("*.desktop"):
                if desktop_file.name in seen:
                    continue
                seen.add(desktop_file.name)

                name, hidden = self._parse_desktop_file(desktop_file)
                if name and not hidden:
                    apps.append((name, desktop_file))

        return apps

    def _parse_desktop_file(self, path: Path) -> tuple[str | None, bool]:
        """Parse a .desktop file for Name and NoDisplay.

        Returns (name, hidden) tuple.
        """
        name = None
        hidden = False
        in_desktop_entry = False

        try:
            # An entry is read only as a regular file (held_open.open_regular,
            # as _entry_bytes reads one): a FIFO or a device among the entries
            # is skipped, and said so, never waited on.
            fd = open_regular(path, os.O_RDONLY)
            with os.fdopen(fd, "r", errors="replace") as stream:
                text = stream.read()
        except HeldOpenRefused as refused:
            log.warning("The desktop-entry search skipped %s: %s", path, refused)
            return name, hidden
        except OSError:
            return name, hidden
        for line in text.splitlines():
            stripped = line.strip()
            if stripped == "[Desktop Entry]":
                in_desktop_entry = True
                continue
            if stripped.startswith("[") and stripped.endswith("]"):
                if in_desktop_entry:
                    break  # Past the [Desktop Entry] section
                continue
            if not in_desktop_entry:
                continue
            if stripped.startswith("Name=") and name is None:
                name = stripped[5:].strip()
            elif stripped == "NoDisplay=true":
                hidden = True
            elif stripped == "Hidden=true":
                hidden = True

        return name, hidden
