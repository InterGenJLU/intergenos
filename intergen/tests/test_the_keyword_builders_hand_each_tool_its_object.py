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

import os
import pwd
import shlex
from pathlib import Path
from types import SimpleNamespace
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
# fifty-three requests of the enumeration, the two the service grammar's
# patterns had none for, then one request for each pattern no request
# exercised (sixty-six). A question about the person's own account is read by
# the account's name, so its object names the account this test runs as.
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
    # The status intent registered last: "check X" and "the status of X" name a unit.
    ("service_status", "check cups", "service", "cups"),
    ("service_status", "what is the current status of cups?", "service", "cups"),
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
    # One request per pattern no request above exercised.
    ("run_command", "execute uname -r", "command", "uname -r"),
    ("run_command", "shell whoami", "command", "whoami"),
    ("run_command", "$ ls ~/Documents", "command", "ls ~/Documents"),
    ("run_command", "kill 4242", "command", "kill 4242"),
    ("run_command", "find the largest files in my home folder", "command", ""),
    ("run_command", "copy the contents of notes.txt into backup.txt", "command",
     "cp notes.txt backup.txt"),
    ("run_command", "copy report.pdf to ~/Documents", "command",
     "cp report.pdf ~/Documents"),
    ("write_file", "create /tmp/enum366-list.txt with milk and eggs", "path",
     "/tmp/enum366-list.txt"),
    ("write_file", "add the line milk to ~/enum376-list.txt", "path",
     "~/enum376-list.txt"),
    ("write_file", "write the following to ~/enum376-list.txt: milk and eggs",
     "path", "~/enum376-list.txt"),
    ("write_file", "write to ~/list.txt with the text:\nmilk\neggs", "path", "~/list.txt"),
    ("manage_packages", "pkm search gimp", "query", "gimp"),
    ("manage_packages", "package info htop", "package", "htop"),
    ("manage_packages", "search for the package inkscape", "query", "inkscape"),
    ("manage_packages", "get me vlc", "package", "vlc"),
    ("manage_packages", "what packages are installed", "action", "list"),
    ("manage_packages", "show me my installed packages", "action", "list"),
    ("manage_packages", "check if gimp is installed", "package", "gimp"),
    ("manage_packages", "do I have python3 installed", "package", "python3"),
    ("manage_packages", "is there a package for blender", "query", "blender"),
    ("manage_packages", "do you have a package for kdenlive", "query", "kdenlive"),
    ("manage_packages", "what version of the curl package is installed",
     "package", "curl"),
    ("manage_packages", "find me a pdf reader", "query", "pdf reader"),
    ("manage_packages", "is there a markdown editor", "query", "markdown editor"),
    ("manage_packages", "I'd like you to help me install vlc please", "package",
     "vlc"),
    ("manage_packages", "bring htop up to date", "package", "htop"),
    ("manage_packages", "is htop up to date?", "package", "htop"),
    ("manage_packages", "roll back htop", "package", "htop"),
    ("take_screenshot", "take a picture of my screen", "source", "screenshot"),
    ("take_screenshot", "use that to take a screenshot", "source", "screenshot"),
    ("take_screenshot", "use it to capture the screen", "source", "screenshot"),
    ("web_search", "what is the latest linux kernel release", "query",
     "latest linux kernel release"),
    ("web_search", "find reviews of the framework laptop online", "query",
     "reviews of the framework laptop"),
    ("web_search", "do a web search for rust async tutorials", "query",
     "rust async tutorials"),
    ("web_search", "show me pictures of the northern lights", "query",
     "pictures of the northern lights"),
    ("web_search", "find me a recipe for banana bread", "query",
     "a recipe for banana bread"),
    ("system_info", "lsblk", "command", "lsblk"),
    ("system_info", "system health", "command", ""),
    ("system_info", "what is my kernel", "command", "uname -r"),
    ("system_info", "what's my local ip address", "command", ""),
    ("system_info", "how long has this computer been running", "command", "uptime"),
    ("system_info", "what is this machine called", "command", "hostname"),
    ("system_info", "tell me the name of this computer", "command", "hostname"),
    ("system_info", "show the computer name", "command", "hostname"),
    ("system_info", "how full is my disk", "command", "df -h"),
    ("system_info", "am I running low on memory", "command", "free -h"),
    ("system_info", "what is eating my disk", "command", ""),
    ("system_info", "how much space do I have", "command", "df -h"),
    ("system_info", "how much space remaining on my laptop", "command", "df -h"),
    ("system_info", "how much room do I have on my drive", "command", "df -h"),
    ("system_info", "is there room left on my disk", "command", "df -h"),
    ("system_info", "what version of the os is this", "command",
     "cat /etc/os-release"),
    ("system_info", "what os is this", "command", "cat /etc/os-release"),
    ("system_info", "is my computer 64-bit", "command", "uname -m"),
    ("system_info", "is this machine 32 or 64 bit", "command", "uname -m"),
    ("system_info", "what is my cpu architecture", "command", "lscpu"),
    ("system_info", "which processor do I have", "command", "lscpu"),
    ("system_info", "how many cores do I have", "command", "lscpu"),
    ("system_info", "tell me about my hardware", "command", "hostnamectl"),
    ("system_info", "what are the laptop's specs", "command", "hostnamectl"),
    ("system_info", "show me the specs", "command", "hostnamectl"),
    ("system_info", "how much free space is left", "command", "df -h"),
    ("system_info", "what is taking up all my disk", "command", ""),
    ("system_info", "what graphics card is in this laptop", "command", "lspci"),
    ("system_info", "tell me about my graphics card", "command", "lspci"),
    ("system_info", "show the cpu usage", "command",
     "ps -eo pcpu,pmem,comm --sort=-pcpu --no-headers"),
    ("system_info", "why is my cpu so busy", "command",
     "ps -eo pcpu,pmem,comm --sort=-pcpu --no-headers"),
    ("system_info", "my processor is too high", "command",
     "ps -eo pcpu,pmem,comm --sort=-pcpu --no-headers"),
    ("system_info", "what's the time", "command", "date"),
    ("system_info", "what time is it", "command", "date"),
    ("system_info", "tell me the current time", "command", "date"),
    ("system_info", "what time of day is it", "command", "date"),
    ("system_info", "why is my laptop taking so long to boot", "command",
     "systemd-analyze time"),
    ("system_info", "what groups am I in", "command",
     f"id {pwd.getpwuid(os.getuid()).pw_name}"),
    ("system_info", "what groups am I in on that server", "command", ""),
    ("system_info", "what is my home directory and my shell on that server", "command", ""),
)
_TOOL_OF_INTENT = {"system_info": "run_command", "service_status": "manage_services"}

# The rows the builders do not carry, each for its own reason; every other row
# is CARRIED.
REMAINDER = {
    # A statement names state but requests no reading of it.
    "my processor is too high": "NOT CLAIMED",
    "open the file manager": "NOT INSTALLED",
    "open the browser": "NOT INSTALLED",
    "open the firewall settings": "NOT INSTALLED",
    # write_file's documented clarify: no content is named, so nothing is
    # built and the turn asks what to write.
    "append to /tmp/enum360-a.txt": "UNRESOLVED",
    # No keyword pattern claims it; the semantic stage carries it
    # (test_a_direct_request_is_carried_out).
    "show me the system information": "NOT CLAIMED",
    # The command selector builds no command for these by design
    # (router._natural_language_to_command): the answer needs a sorted du or
    # find listing, a pipeline the shell-free executor refuses, so the stage
    # answers them from the bounded disk-usage probe, with no command run
    # (test_the_largest_files_and_a_named_folder_are_answered_by_the_probe).
    "find the largest files in my home folder": "ANSWERED",
    "what is eating my disk": "ANSWERED",
    "what is taking up all my disk": "ANSWERED",
    # A package's currency and its roll-back are answered in code from pkm's
    # record, with no call (test_the_package_route_claims_the_framed_ask_and_
    # the_currency_question).
    "is htop up to date?": "ANSWERED",
    "roll back htop": "ANSWERED",
    "is vim installed": "ANSWERED",
    "check if gimp is installed": "ANSWERED",
    "do I have python3 installed": "ANSWERED",
    # No one command answers it; the question goes on to the model's turn.
    "system health": "UNRESOLVED",
    # The route's code-owned IP answer serves an IP ask before this stage
    # (router._IP_QUERY_RE: a composite of several reads, never one command).
    "what's my local ip address": "UNRESOLVED",
    # The own account asked of another machine: the code answers that it is
    # not this machine's to read (router._another_place_read), no command run;
    # once for a question about two or more of its facts.
    "what groups am I in on that server": "ANSWERED",
    "what is my home directory and my shell on that server": "ANSWERED",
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

# The keyword patterns no request exercises yet, counted per intent: none.
# A pattern added without a request fails here.
NOT_YET_EXERCISED: dict = {}


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction, reading every
    installed page; it is not asked here, so it is not built."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


# The package index the get requests are resolved against: the names the
# requests of this test and its siblings ask for, and nothing else.
PACKAGE_INDEX = frozenset({"vlc", "htop", "firefox", "gimp", "obs-studio"})


@pytest.fixture()
def stage(tmp_path):
    """The router as the daemon builds it, with no embedder, the fixed
    applications, the fixed package index, a service manager that knows every
    unit it is asked about, and a registry that records each call and runs
    none."""
    for filename, display in APPLICATIONS.items():
        (tmp_path / filename).write_text(
            f"[Desktop Entry]\nType=Application\nName={display}\n"
            f"Exec={filename.removesuffix('.desktop')}\n")
    with mock.patch.object(open_application, "application_dirs", lambda: [tmp_path]):
        matcher = SemanticMatcher(embedder=None)
        register_all_intents(matcher)
        registry = ToolRegistry()
        registry.discover_tools()
        router = ConversationRouter(tool_registry=registry,
                                    semantic_matcher=matcher, llm=None,
                                    lock_dispatch=True)
        router._read_service_unit = lambda name: ("known", name, "known")
        router._package_in_index = PACKAGE_INDEX.__contains__
        # pkm's record as the stage reads it, never this machine's: each
        # package of the index installed at the release the index lists, no
        # upgrade recorded, an empty rollback cache.
        router._pkm_record = SimpleNamespace(
            installed=lambda name: ({"version": "1.0", "release": 1,
                                     "install_date": "2026-10-26"}
                                    if name in PACKAGE_INDEX else None),
            history=lambda name: [],
            index_entry=lambda name: ({"version": "1.0", "release": 1}
                                      if name in PACKAGE_INDEX else None),
            rollback_copies=lambda name: [])
        # The disk-usage probe answers within a short budget here; a test of
        # its answer sets its own.
        router._DISK_USAGE_BUDGET_S = 0.2
        calls: list = []

        def record(call, **_kwargs):
            calls.append((call.name, dict(call.arguments)))
            return ToolResult(call_id=call.call_id, name=call.name,
                              content="not run: the test records the call",
                              success=False, executed=False)
        registry.execute = mock.Mock(side_effect=record)
        yield router, calls, registry.get_tool("open_application")


def _launches(tool, name):
    """The desktop file the launcher's own match picks for ``name``; the
    start it would make is recorded and not made, so no application starts.
    (The start is a service of the person's user manager, never a process this
    test could fake at subprocess.run alone: faked there, the start reached
    the manager and opened real windows.)"""
    picked: list = []

    def start(display_name, desktop_file):
        picked.append(desktop_file)
        return ToolResult(call_id="", name="open_application",
                          content=f"Launched {display_name}", success=True)
    with mock.patch.object(tool, "_start", side_effect=start), \
            mock.patch.object(open_application.subprocess, "Popen",
                              side_effect=AssertionError("a start was made")):
        result = tool._launch_application(name)
    return Path(picked[-1]).name if result.success and picked else None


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
    UNRESOLVED, NOT INSTALLED or ANSWERED (in code, with no call), and what
    was built."""
    router, calls, launcher = stage_
    calls.clear()
    tool = _TOOL_OF_INTENT.get(asked, asked)
    router._turn_typed_text = request  # the turn's text as typed, as a routed turn holds it
    result = router._try_keyword_match(request)
    if not calls and result.handled:
        return "ANSWERED", result.text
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
    if asked == "manage_packages" and request_.startswith(("remove ", "uninstall ")):
        # The removal cases name an installed package. The separate status
        # question still exercises the machine without it.
        stage[0]._pkm_record.installed = lambda name: {"version": "1.0", "release": 1} if name == obj else None
    verdict, built = _verdict(stage, asked, request_, key, obj)
    assert verdict == REMAINDER.get(request_, "CARRIED"), (request_, built)
    installed_answers = {
        "is vim installed": "No installed package is named 'vim', and the package "
                            "index this machine last synced lists no package of that name.",
        "check if gimp is installed": "gimp 1.0-1 is installed on this machine.",
        "do I have python3 installed": "No installed package is named 'python3', and "
                                     "the package index this machine last synced "
                                     "lists no package of that name.",
    }
    if request_ in installed_answers:
        assert built == installed_answers[request_]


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


# A file named first is written the words after its connector: the pattern's
# own "with", and "containing", which the pattern claims as well and which
# built nothing (the turn asked what to write). Every argument is asserted:
# the pattern's row above reads the path alone. A create never replaces a file
# already there, so it carries create_only.
WRITES = (
    ("create /tmp/enum366-list.txt with milk and eggs",
     "/tmp/enum366-list.txt", "milk and eggs"),
    ("create /tmp/enum366-notes.txt containing milk and eggs",
     "/tmp/enum366-notes.txt", "milk and eggs"),
)


@pytest.mark.parametrize("request_,path,content", WRITES,
                         ids=[w[0] for w in WRITES])
def test_a_file_named_first_is_handed_the_words_after_its_connector(
        stage, request_, path, content):
    router, calls, _launcher = stage
    calls.clear()
    router._turn_typed_text = request_  # the turn's text as typed, as a routed turn holds it
    router._try_keyword_match(request_)
    assert calls == [("write_file", {"path": path, "content": content,
                                     "create_only": True})], (request_, calls)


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
