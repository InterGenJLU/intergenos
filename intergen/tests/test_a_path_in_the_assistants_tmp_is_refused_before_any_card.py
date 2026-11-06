# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A path in the assistant's own /tmp is refused before any card.

The daemon's unit and every tool's service carry PrivateTmp=yes
(intergen/tool_process.py): the /tmp and /var/tmp they see are the assistant's own,
never the person's. Said nowhere, that misled: a write under /tmp was reported done
in a /tmp the person never sees, and a file in the person's /tmp was reported absent.

A path under /tmp or /var/tmp is now refused before any card, in words that say the
assistant's /tmp is its own, on every tool of the registry that takes a path or a
command: read_file, analyze_file and write_file while the assistant's own /tmp is a
private one (read from its mount table), and run_command for any word of the
command, since a command's service always has one. A path elsewhere is unchanged.

Nothing is executed: the registry's tools and the privileged dispatch are recorders,
the token a stand-in, the review a recorder, and the mount table text.
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
from pathlib import Path
from unittest import mock

import pytest

from intergen import safety, tool_process, tool_registry
from intergen.interfaces.provenance import (
    ConversationTrustState, IngressTracker, Provenance, ToolRiskTier)
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.scanner.policy import ScannerPolicy
from intergen.tests.tool_process_fixture import systemd_run_answer
from intergen.tool_registry import (
    ToolRegistry, _classify_risk_tier, describe_call, gate_refusal_message)
from intergen.tools import run_command as run_command_module
from intergen.tools.analyze_file import AnalyzeFileTool
from intergen.tools.read_file import ReadFileTool
from intergen.tools.run_command import RunCommandTool

PRIVATE_TMP_WORDS = getattr(tool_process, "PRIVATE_TMP_WORDS", None)
TOLD = (f"Nothing was run: {PRIVATE_TMP_WORDS.rstrip('.')}."
        if PRIVATE_TMP_WORDS else None)
USER = ToolRiskTier.USER_SCOPE_STATE_CHANGING

#: The six cells: (ingress on the conversation, declared provenance).
CELLS = [(False, Provenance.USER_DIRECT), (False, Provenance.USER_IMPLIED),
         (False, Provenance.INGRESS_DERIVED), (True, Provenance.USER_DIRECT),
         (True, Provenance.USER_IMPLIED), (True, Provenance.INGRESS_DERIVED)]

#: The registry's tools and every parameter each takes, each classed as a path, a
#: command, or neither. A tool or a parameter added to the registry fails this table
#: until it is classed here, so the refusal covers every path a tool is given.
PARAMETERS = {
    "analyze_file": {"path": "path", "question": None},
    "manage_packages": {"action": None, "package": None, "query": None},
    "manage_services": {"action": None, "service": None, "user_mode": None},
    "open_application": {"list_apps": None, "name": None},
    "read_file": {"end_line": None, "path": "path", "start_line": None},
    "run_command": {"command": "command", "timeout": None},
    "take_screenshot": {"source": None},
    "web_search": {"num_results": None, "query": None},
    "write_file": {"append": None, "content": None, "create_dirs": None,
                   "create_only": None, "path": "path"},
}

#: A file the person means, under each of the two directories, and one elsewhere.
IN_TMP = ("/tmp/d/notes.txt", "/var/tmp/d/notes.txt")
ELSEWHERE = "/home/user/d/notes.txt"


def _cases(target: str) -> list[tuple[str, dict]]:
    """Every tool that takes a path or a command, given `target`: run_command as a
    read, as a held change and as a held form that writes its output there."""
    return [
        ("read_file", {"path": target}),
        ("analyze_file", {"path": target, "question": "What is in it?"}),
        ("write_file", {"path": target, "content": "x"}),
        ("run_command", {"command": f"cat {target}"}),
        ("run_command", {"command": f"touch {target}"}),
        ("run_command", {"command": f"strace -o {target} true"}),
    ]


FORMS_TSV = Path(__file__).with_name("held_command_forms.tsv")
with FORMS_TSV.open(encoding="utf-8", newline="") as _f:
    ROWS = list(csv.DictReader(_f, delimiter="\t"))
#: The table's forms that name a path under /tmp (its representative path for a
#: file the person owns was /tmp/d): read from the text, not from the code under test.
NAMING_TMP = [r for r in ROWS if "/tmp/" in r["form"]]
HELD_NAMING_TMP = [r for r in NAMING_TMP if r["class"] == "held"]


def _ids(rows):
    return [r["form"] for r in rows]


def _tracker(ingress: bool) -> IngressTracker:
    tracker = IngressTracker()
    if ingress:
        tracker.record_tool_call("web_search")
    return tracker


@pytest.fixture(autouse=True)
def _state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def _assistants_tmp(monkeypatch, directories=("/tmp", "/var/tmp")):
    """This process's /tmp and /var/tmp made the assistant's own, as its unit makes
    them: the mount table's answer, faked at the function that reads it."""
    monkeypatch.setattr(tool_process, "private_tmp_directories",
                        lambda mountinfo=None: tuple(directories), raising=False)


class _Recorders:
    """A registry whose every tool's execute, and the privileged dispatch, are
    recorders, and a review that records the card and answers as told."""

    def __init__(self, monkeypatch, answer: str):
        self.ran, self.privileged, self.cards = [], [], []
        self.answer = answer
        self.registry = ToolRegistry(scanner_policy=ScannerPolicy())
        self.registry.discover_tools()
        for name, tool in self.registry._tools.items():
            def record(arguments, _name=name):
                self.ran.append(_name)
                return ToolResult(call_id="c", name=_name, content="(recorded)", success=True)
            tool.execute = record

        def dispatch(_self, call, tool_name, arguments, token):
            self.privileged.append(tool_name)
            return ToolResult(call_id=call.call_id, name=tool_name, content="(root)", success=True)

        monkeypatch.setattr(ToolRegistry, "_dispatch_via_pkexec", dispatch)
        monkeypatch.setattr(tool_registry, "mint_token", lambda *a, **k: "stand-in-token")

    def run(self, name: str, arguments: dict, ingress: bool = False,
            declared: Provenance = Provenance.USER_DIRECT):
        call = ToolCall(name=name, arguments=dict(arguments), call_id="c",
                        source_of_request=declared)

        def review(c, decision):
            self.cards.append(decision)
            return self.answer

        result = self.registry.execute(call, ingress_tracker=_tracker(ingress),
                                       trust_state=ConversationTrustState(),
                                       review_callback=review)
        return call, result


def _assert_refused_before_any_card(rec, call, result):
    assert result.executed is False, result
    assert result.outcome == "private_tmp", result
    assert PRIVATE_TMP_WORDS and result.refusal == PRIVATE_TMP_WORDS, result
    assert rec.cards == [] and rec.ran == [] and rec.privileged == []
    assert gate_refusal_message(call, result) == TOLD


def test_every_parameter_of_the_registry_is_classed_as_a_path_a_command_or_neither():
    registry = ToolRegistry(scanner_policy=ScannerPolicy())
    registry.discover_tools()
    taken = {name: set(tool.schema.parameters.get("properties", {}))
             for name, tool in registry._tools.items()}
    assert taken == {name: set(params) for name, params in PARAMETERS.items()}
    assert registry._tools["run_command"].command_line_parameters == ("command",)


@pytest.mark.parametrize("target", IN_TMP)
@pytest.mark.parametrize("ingress,declared", CELLS)
def test_a_path_in_the_assistants_tmp_is_refused_before_any_card_on_every_tool(
        target, ingress, declared, monkeypatch):
    _assistants_tmp(monkeypatch)
    for name, arguments in _cases(target):
        rec = _Recorders(monkeypatch, "allow_once")
        call, result = rec.run(name, arguments, ingress, declared)
        _assert_refused_before_any_card(rec, call, result)


def test_a_path_elsewhere_is_unchanged_on_every_tool(monkeypatch):
    _assistants_tmp(monkeypatch)
    expected = {  # what ran, the cards, what went to the runner, as before
        "read_file": (["read_file"], 0, []),
        "analyze_file": (["analyze_file"], 0, []),
        "write_file": ([], 1, ["write_file"]),
    }
    for name, arguments in _cases(ELSEWHERE):
        rec = _Recorders(monkeypatch, "allow_once")
        _call, result = rec.run(name, arguments)
        assert result.outcome != "private_tmp" and result.refusal != PRIVATE_TMP_WORDS
        if name == "run_command":
            # The read runs without a card; the held forms are carded and run in
            # the person's own process.
            held = not arguments["command"].startswith("cat ")
            assert (rec.ran, len(rec.cards), rec.privileged) == (
                ["run_command"], 1 if held else 0, []), arguments
        else:
            assert (rec.ran, len(rec.cards), rec.privileged) == expected[name]


def test_a_tool_that_reads_in_its_own_process_refuses_only_while_its_tmp_is_private(
        monkeypatch):
    # Started from a terminal, the process's /tmp is the person's own: a read there
    # reads what the person sees, and is not refused. A command's service has a
    # private /tmp whatever its daemon's is, so a command naming one still is.
    _assistants_tmp(monkeypatch, ())
    for name in ("read_file", "analyze_file"):
        rec = _Recorders(monkeypatch, "allow_once")
        _call, result = rec.run(name, {"path": IN_TMP[0]})
        assert rec.ran == [name] and result.outcome != "private_tmp"
    rec = _Recorders(monkeypatch, "allow_once")
    call, result = rec.run("run_command", {"command": f"cat {IN_TMP[0]}"})
    _assert_refused_before_any_card(rec, call, result)


def test_a_link_elsewhere_that_leads_into_the_assistants_tmp_is_refused(tmp_path, monkeypatch):
    _assistants_tmp(monkeypatch, ("/var/tmp",))
    link = tmp_path / "notes.txt"
    link.symlink_to("/var/tmp/d/notes.txt")
    for name in ("read_file", "analyze_file"):
        rec = _Recorders(monkeypatch, "allow_once")
        call, result = rec.run(name, {"path": str(link)})
        _assert_refused_before_any_card(rec, call, result)


@pytest.mark.parametrize("tool", [ReadFileTool(), AnalyzeFileTool()], ids=["read_file", "analyze_file"])
@pytest.mark.parametrize("target", IN_TMP)
def test_the_tool_itself_refuses_a_path_in_the_assistants_tmp(tool, target, monkeypatch):
    # A caller that runs the tool without the registry meets the same refusal.
    _assistants_tmp(monkeypatch)
    result = tool.execute({"path": target})
    assert (result.executed, result.outcome, result.refusal) == (
        False, "private_tmp", PRIVATE_TMP_WORDS)


class _Launches:
    """subprocess.run as run_command's launch path meets it, and nothing started
    by the manager: its unit search path (one empty directory) is answered, a
    launch through systemd-run is recorded and answered as the manager answers
    a start (the start line the launch report reads), and a read the executor
    makes beside the launch (the never-list's signature check) runs as it is."""

    def __init__(self, units: str):
        self.units = units
        self.launched: list[list[str]] = []
        self._run = subprocess.run

    def __call__(self, args, *a, **kw):
        argv = [str(x) for x in args]
        if os.path.basename(argv[0]) == "busctl":
            reply = json.dumps({"type": "as", "data": [self.units]})
            return subprocess.CompletedProcess(argv, 0, reply + "\n", "")
        if argv[0] == tool_process.SYSTEMD_RUN:
            self.launched.append(argv)
            return systemd_run_answer(argv)
        return self._run(args, *a, **kw)


def test_a_command_naming_the_assistants_tmp_starts_no_process(tmp_path):
    paths = (tmp_path / "dispatch-key", tmp_path / "web-token")
    for path in paths:
        path.write_text("fake\n", encoding="utf-8")
    (tmp_path / "units").mkdir()
    launches = _Launches(str(tmp_path / "units"))
    with mock.patch.object(tool_process, "credential_paths", return_value=paths), \
            mock.patch.object(run_command_module.shutil, "which",
                              lambda name, path=None: f"/usr/bin/{name}"), \
            mock.patch("subprocess.run", launches):
        result = RunCommandTool().execute({"command": "touch /tmp/d/x"})
    assert launches.launched == []
    assert (result.executed, result.outcome, result.refusal) == (
        False, "private_tmp", PRIVATE_TMP_WORDS)


@pytest.mark.parametrize("command,directory", [
    ("cat //tmp/x", "/tmp"),
    ("cat /var//tmp/x", "/var/tmp"),
    ("cat /./tmp/x", "/tmp"),
    ("cat /usr/../tmp/x", "/tmp"),
    ("ls /tmp", "/tmp"),
    ("ls /var/tmp", "/var/tmp"),
    ("/tmp/d/rec.sh", "/tmp"),
    ("sort --output=/tmp/d/sorted.out /home/user/d/big.txt", "/tmp"),
    ("strace -o/tmp/d/strace.out true", "/tmp"),
    ("env -S'PATH=/tmp/d/bin ls'", "/tmp"),
    ("env --split-string=PATH=/tmp/d/bin ls", "/tmp"),
    ("env PATH=/usr/bin:/tmp/d/bin ls", "/tmp"),
    ("sh -c 'cat /var/tmp/x'", "/var/tmp"),
    ("xdg-open file:///tmp/d/notes.txt", "/tmp"),
    ("cat /tmpfiles/x", None),
    ("cat /var/tmpx", None),
    ("cat /home/user/tmp/x", None),
    ("scp /home/user/d/notes.txt host:/tmp/x", None),
    ("cat /home/user/d/notes.txt", None),
])
def test_a_command_names_the_assistants_tmp_however_it_is_spelled(command, directory):
    call = ToolCall(name="run_command", arguments={"command": command},
                    source_of_request=Provenance.USER_DIRECT)
    act = describe_call(call, RunCommandTool())
    if directory is None:
        assert act.kind != "private_tmp", act
    else:
        assert (act.kind, act.words) == ("private_tmp", PRIVATE_TMP_WORDS), act
        assert directory in act.refusal


def test_the_table_names_the_assistants_tmp_in_the_forms_it_measured():
    assert len(ROWS) == 232
    assert len(NAMING_TMP) == 76
    assert {r["class"] for r in NAMING_TMP} == {"held", "refused-or-free"}
    assert len(HELD_NAMING_TMP) == 74


@pytest.mark.parametrize("row", HELD_NAMING_TMP, ids=_ids(HELD_NAMING_TMP))
def test_a_held_form_naming_the_assistants_tmp_is_refused_before_any_card(row, monkeypatch):
    # Both readings: the form is still held, still the person's own act (its class,
    # its tier, no root), and it is refused before any card, since its path is in
    # the assistant's /tmp.
    command = row["form"]
    assert safety.classify_command(command).value == "confirm"
    assert _classify_risk_tier(RunCommandTool(), {"command": command}, "run_command") is USER
    assert not safety.command_needs_root(command)
    for ingress, declared in CELLS:
        rec = _Recorders(monkeypatch, "allow_once")
        call, result = rec.run("run_command", {"command": command}, ingress, declared)
        _assert_refused_before_any_card(rec, call, result)


def test_no_other_form_of_the_table_is_refused_for_the_assistants_tmp():
    for row in ROWS:
        if row in NAMING_TMP:
            continue
        call = ToolCall(name="run_command", arguments={"command": row["form"]},
                        source_of_request=Provenance.USER_DIRECT)
        assert describe_call(call, RunCommandTool()).kind != "private_tmp", row["form"]


def test_the_mount_table_says_whose_tmp_it_is():
    reader = getattr(tool_process, "private_tmp_directories", None)
    assert reader is not None
    # The daemon's own table, as its unit's PrivateTmp=yes makes it (measured on the
    # installed daemon): a private /tmp over the machine's, and a private /var/tmp.
    daemon = (
        "854 773 0:37 / /tmp rw,nosuid,nodev shared:769 master:179 - tmpfs tmpfs rw\n"
        "953 854 0:37 /systemd-private-ff4c5f1559174ef596c670b8d39321c2-intergen.service-"
        "Nzi4mm/tmp /tmp rw,nosuid,nodev shared:770 master:179 - tmpfs tmpfs rw\n"
        "955 773 252:0 /var/tmp/systemd-private-ff4c5f1559174ef596c670b8d39321c2-"
        "intergen.service-jCC7jT/tmp /var/tmp rw,nosuid,relatime shared:867 master:1 - "
        "ext4 /dev/mapper/root rw\n")
    assert reader(daemon) == ("/tmp", "/var/tmp")
    # A process started from a terminal: the machine's own /tmp.
    assert reader("49 29 0:37 / /tmp rw,nosuid,nodev shared:179 - tmpfs tmpfs rw\n") == ()
    # Only the top mount at a directory counts.
    lines = daemon.splitlines()
    assert reader(lines[1] + "\n" + lines[0] + "\n") == ()


def test_the_refusal_holds_only_while_the_sandbox_gives_a_private_tmp():
    unit = Path(tool_process.__file__).with_name("data") / "intergen.service"
    assert "PrivateTmp=yes" in unit.read_text(encoding="utf-8").splitlines()
    assert "PrivateTmp=yes" in tool_process.DAEMON_HARDENING
    assert getattr(tool_process, "TOOL_TMP_IS_PRIVATE", None) is True
    assert getattr(tool_process, "PRIVATE_TMP_DIRECTORIES", None) == ("/tmp", "/var/tmp")
