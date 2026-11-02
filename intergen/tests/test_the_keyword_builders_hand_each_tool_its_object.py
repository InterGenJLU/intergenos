# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The keyword builders hand each tool the object its grammar names.

The defects, measured 2026-10-29 by the enumeration of the class (a direct
request written from each keyword pattern of each intent, asked of this
tree's own matcher and argument builders, nothing executed):

  * read_file was handed the request's last word as its path: "read
    /etc/hostname for me" read a file called "me", "show me /etc/os-release
    please" one called "please".
  * manage_services was handed the word after its verb: "status of cups"
    asked the service manager about a unit called "of".
  * run_command was handed the courtesy as arguments: "run ls -la for me"
    handed ls "for" and "me".
  * "run gimp" was claimed by run_command's leading run, which registers
    before open_application, whose grammar admits "run <application>" too.

THE TEST THAT FINDS THIS CLASS: every request of the enumeration is asked of
the keyword stage as a clause of a turn reaches it (the turn's normalizer
strips one closing courtesy word from a whole turn; a compound turn's clause
keeps its own), with the tool registry recording every call it is asked to
make and running none. The stage must claim the request for the tool it asks
for, and the argument it builds must resolve, by that tool's own reading, to
what the request's object resolves to: open_application by its own match
against the installed applications (here a fixed set of desktop files; its
launch command is recorded, never run), read_file, analyze_file and
write_file by the path resolution their execute applies, manage_services by
its own command line (ssh is sshd), run_command by its own argv.

THE REQUESTS ARE THE PATTERNS'. Every keyword pattern an intent registers is
matched against the requests asked of its tool: a pattern of a builder this
class has fixed has a request, and the patterns no request exercises yet are
counted per intent, so a pattern added without a request fails here.
"""
from __future__ import annotations

import shlex
import subprocess
from pathlib import Path
from unittest import mock

import pytest

from intergen.interfaces.types import ToolResult
from intergen.intents import register_all_intents
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry
from intergen.tools import open_application
from intergen.tools.manage_services import ManageServicesTool

# (the tool asked for, the request, the argument, the object it names): the
# fifty-three requests of the enumeration, then the two the service grammar's
# patterns had none for.
ROWS = (
    ("open_application", "open firefox", "name", "firefox"),
    ("open_application", "open firefox for me", "name", "firefox"),
    ("open_application", "launch firefox", "name", "firefox"),
    ("open_application", "start the terminal", "name", "terminal"),
    ("open_application", "run gimp", "name", "gimp"),
    ("open_application", "open the application calculator", "name", "calculator"),
    ("open_application", "launch the app files", "name", "files"),
    ("open_application", "open the calculator", "name", "calculator"),
    ("open_application", "open the file manager", "name", "file manager"),
    ("open_application", "open the text editor", "name", "text editor"),
    ("open_application", "open the browser", "name", "browser"),
    ("open_application", "open settings", "name", "settings"),
    ("open_application", "open the firewall settings", "name", "firewall settings"),
    ("read_file", "read the file /etc/hostname", "path", "/etc/hostname"),
    ("read_file", "read /etc/hostname for me", "path", "/etc/hostname"),
    ("read_file", "show me /etc/os-release please", "path", "/etc/os-release"),
    ("read_file", "cat /etc/os-release", "path", "/etc/os-release"),
    ("read_file", "what is in /etc/hostname", "path", "/etc/hostname"),
    ("read_file", "display the contents of /etc/hostname", "path", "/etc/hostname"),
    ("analyze_file", "analyze the file /etc/hostname", "path", "/etc/hostname"),
    ("analyze_file", "analyze /etc/fstab", "path", "/etc/fstab"),
    ("analyze_file", "explain the config /etc/fstab", "path", "/etc/fstab"),
    ("analyze_file", "summarize the log /var/log/pkm.log", "path", "/var/log/pkm.log"),
    ("analyze_file", "what does /etc/fstab do", "path", "/etc/fstab"),
    ("analyze_file", "check /etc/fstab", "path", "/etc/fstab"),
    ("analyze_file", "is there anything wrong with /etc/fstab", "path", "/etc/fstab"),
    ("write_file", "write hello to /tmp/enum360-a.txt", "path", "/tmp/enum360-a.txt"),
    ("write_file", "append to /tmp/enum360-a.txt", "path", "/tmp/enum360-a.txt"),
    ("manage_packages", "install vim", "package", "vim"),
    ("manage_packages", "install vim for me", "package", "vim"),
    ("manage_packages", "remove the package vim", "package", "vim"),
    ("manage_packages", "uninstall vim please", "package", "vim"),
    ("manage_packages", "update the system", "action", "update"),
    ("manage_packages", "is vim installed", "package", "vim"),
    ("manage_packages", "list installed packages", "action", "list"),
    ("manage_services", "restart the cups service", "service", "cups"),
    ("manage_services", "restart cups for me", "service", "cups"),
    ("manage_services", "stop the ssh service", "service", "ssh"),
    ("manage_services", "is cups running", "service", "cups"),
    ("manage_services", "status of cups", "service", "cups"),
    ("web_search", "search the web for the weather in Chicago", "query", "the weather in Chicago"),
    ("web_search", "look up the weather in Chicago", "query", "the weather in Chicago"),
    ("take_screenshot", "take a screenshot", "source", "screenshot"),
    ("take_screenshot", "take a screenshot for me", "source", "screenshot"),
    ("take_screenshot", "capture my screen", "source", "screenshot"),
    ("run_command", "run uptime", "command", "uptime"),
    ("run_command", "run uptime for me", "command", "uptime"),
    ("run_command", "run ls -la", "command", "ls -la"),
    ("run_command", "run ls -la for me", "command", "ls -la"),
    ("system_info", "show me the system information", "command", "hostnamectl"),
    ("system_info", "check disk usage", "command", "df -h"),
    ("system_info", "show my hostname", "command", "hostname"),
    ("system_info", "what's my memory usage", "command", "free -h"),
    ("manage_services", "systemctl status cups", "service", "cups"),
    ("manage_services", "what services are running", "action", "list"),
)
_TOOL_OF_INTENT = {"system_info": "run_command"}

# The rows the builders do not carry, each for its own reason; every other row
# is CARRIED.
REMAINDER = {
    "open the file manager": "NOT INSTALLED",
    "open the browser": "NOT INSTALLED",
    "open the firewall settings": "NOT INSTALLED",
    # write_file's documented clarify: no content is named, so nothing is
    # built and the turn asks what to write.
    "append to /tmp/enum360-a.txt": "UNRESOLVED",
    # No keyword pattern claims it; the semantic stage carries it
    # (test_a_direct_request_is_carried_out).
    "show me the system information": "NOT CLAIMED",
}

# The installed applications the launch requests are matched against: the
# desktop files of the machine the enumeration was measured on, by file name
# and display name.
APPLICATIONS = {
    "firefox.desktop": "Firefox",
    "org.gnome.Terminal.desktop": "Terminal",
    "gimp.desktop": "GNU Image Manipulation Program",
    "org.gnome.Calculator.desktop": "Calculator",
    "org.gnome.Nautilus.desktop": "Files",
    "org.gnome.TextEditor.desktop": "Text Editor",
    "org.gnome.Settings.desktop": "Settings",
}

# The keyword patterns no request exercises yet, counted per intent. The
# builders this class fixed (read_file, analyze_file, manage_services,
# open_application, and run_command's leading run) have none.
NOT_YET_EXERCISED = {
    "run_command": 7, "write_file": 1, "manage_packages": 12,
    "take_screenshot": 3, "web_search": 5, "system_info": 37,
}


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction, reading every
    installed page; it is not asked here, so it is not built."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture()
def stage(tmp_path):
    """The router as the daemon builds it, with no embedder, the fixed
    applications, a service manager that knows every unit it is asked about,
    and a registry that records each call and runs none."""
    for filename, display in APPLICATIONS.items():
        (tmp_path / filename).write_text(
            f"[Desktop Entry]\nType=Application\nName={display}\n"
            f"Exec={filename.removesuffix('.desktop')}\n")
    with mock.patch.object(open_application, "APP_DIRS", [tmp_path]):
        matcher = SemanticMatcher(embedder=None)
        register_all_intents(matcher)
        registry = ToolRegistry()
        registry.discover_tools()
        router = ConversationRouter(tool_registry=registry,
                                    semantic_matcher=matcher, llm=None,
                                    lock_dispatch=True)
        router._read_service_unit = lambda name: ("known", name, "known")
        calls: list = []

        def record(call, **_kwargs):
            calls.append((call.name, dict(call.arguments)))
            return ToolResult(call_id=call.call_id, name=call.name,
                              content="not run: the test records the call",
                              success=False, executed=False)
        registry.execute = mock.Mock(side_effect=record)
        yield router, calls, registry.get_tool("open_application")


def _launches(tool, name):
    """The desktop file the launcher's own match picks for ``name``; its
    launch command is recorded and not run."""
    argv: list = []

    def gio(cmd, **_kwargs):
        argv.extend(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")
    with mock.patch.object(open_application.subprocess, "run", side_effect=gio):
        result = tool._launch_application(name)
    return Path(argv[-1]).name if result.success and argv else None


def _resolved(tool, key, value, args, launcher):
    """``value`` as the tool reads it."""
    if tool == "open_application":
        return _launches(launcher, value)
    if key == "path":
        return Path(value).expanduser().resolve()
    if tool == "manage_services" and key == "service":
        return ManageServicesTool().build_command({**args, "service": value})
    if tool == "run_command":
        return shlex.split(value)
    return value


def _verdict(stage_, asked, request, key, obj):
    """Asked of the keyword stage: CARRIED, WRONG TOOL, NOT CLAIMED,
    UNRESOLVED or NOT INSTALLED, and what was built."""
    router, calls, launcher = stage_
    calls.clear()
    tool = _TOOL_OF_INTENT.get(asked, asked)
    result = router._try_keyword_match(request)
    if not calls:
        claimed = result.decline_reason != "no_intent"
        return ("UNRESOLVED" if claimed else "NOT CLAIMED"), None
    name, args = calls[0]
    if name != tool:
        return "WRONG TOOL", (name, args)
    built = _resolved(tool, key, args.get(key), args, launcher)
    wanted = _resolved(tool, key, obj, args, launcher)
    if tool == "open_application" and built is None and wanted is None:
        return "NOT INSTALLED", args
    return ("CARRIED" if built is not None and built == wanted
            else "UNRESOLVED"), (args, built, wanted)


@pytest.mark.parametrize("asked,request_,key,obj", ROWS,
                         ids=[f"{r[0]}:{r[1]}" for r in ROWS])
def test_the_keyword_stage_hands_the_tool_the_object(stage, asked, request_,
                                                     key, obj):
    verdict, built = _verdict(stage, asked, request_, key, obj)
    assert verdict == REMAINDER.get(request_, "CARRIED"), (request_, built)


# Each request the builders this class fixed carry, closed as a person closes
# one: with the courtesy the matcher's normalizer strips one of, more than one,
# and a mark after it; and the path and service requests with a bare mark,
# which is the sentence's. A command keeps a bare mark: "ls -la?" is a glob.
CLOSINGS = (" for me?", ", please.", " for me please!", "?")
CLOSED = tuple(
    (asked, request_ + closing, key, obj)
    for asked, request_, key, obj in ROWS
    if asked in ("read_file", "analyze_file", "manage_services", "run_command")
    and key != "action" and request_ not in REMAINDER
    for closing in CLOSINGS
    if not (asked == "run_command" and closing == "?"))


@pytest.mark.parametrize("asked,request_,key,obj", CLOSED,
                         ids=[f"{r[0]}:{r[1]}" for r in CLOSED])
def test_a_closed_request_hands_the_tool_the_same_object(stage, asked,
                                                         request_, key, obj):
    verdict, built = _verdict(stage, asked, request_, key, obj)
    assert verdict == "CARRIED", (request_, built)


def test_every_keyword_pattern_is_exercised_by_a_request(stage):
    router, _calls, _launcher = stage
    asked_of: dict = {}
    for asked, request_, _key, _obj in ROWS:
        asked_of.setdefault(asked, []).append(request_)
    unexercised = {}
    for intent in router._semantic._keyword_intents:
        idle = [p.pattern for p in intent.patterns
                if not any(p.search(r) for r in asked_of.get(intent.intent_id, ()))]
        if idle:
            unexercised[intent.intent_id] = idle
    counts = {intent: len(idle) for intent, idle in unexercised.items()}
    assert counts == NOT_YET_EXERCISED, unexercised
