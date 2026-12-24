# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The package tool's four readings are made on the ask, and none of them reaches out.

WHAT WAS RECORDED on 2026-12-22, 10 times. "find a pdf editor and install it": "I have not
run /usr/bin/pkm search 'pdf editor' yet: it looks for "pdf editor" in the package list
kept on this machine ... Say yes and I will run exactly that." The tool declared every one
of its calls as leaving the machine, so the floor for calls that leave held a reading of
the index kept here.

WHAT IS PINNED: list, search, info and verify are declared as acting on this machine
alone, and that is read off the calls themselves: with the index kept here present, too
old and missing, no connection is tried and no program is started, the index's own refresh
included. install, update and remove, an action the tool has not, none, and one text that
names several count as leaving, as every call did.
"""
from __future__ import annotations

import gzip
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from intergen import net_diagnostics
from intergen.interfaces.provenance import IngressTracker, Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests.routing_suite import harness
from intergen.tool_registry import ToolRegistry, call_leaves_the_machine
from intergen.tools.manage_packages import ACTIONS, AUTO_SUBCOMMANDS, ManagePackagesTool

TREE = Path(__file__).parents[2]
READINGS = {
    "list": {"action": "list"},
    "search": {"action": "search", "query": "htop"},
    "info": {"action": "info", "package": "htop"},
    "verify": {"action": "verify", "package": "htop"},
}
CHANGES = {
    "install": {"action": "install", "package": "a-package-that-is-not-here"},
    "update": {"action": "update"},
    "remove": {"action": "remove", "package": "htop"},
}


def test_the_readings_are_the_tools_own():
    assert set(READINGS) == AUTO_SUBCOMMANDS and {*READINGS, *CHANGES} == set(ACTIONS)


# ── on the wire ─────────────────────────────────────────────────────────────

#: pkm as it is started here, on a machine of its own, with every connection it tries and
#: every program it starts written down.
HEARD = """
import json, sys
from pathlib import Path
here, heard = Path(sys.argv.pop(1)), []
def hear(event, args):
    if event.startswith(("socket.", "urllib.", "http.", "ftplib.", "os.exec", "os.posix_spawn",
                         "os.fork", "os.system", "pty.", "subprocess.")):
        heard.append(event)
sys.addaudithook(hear)
import pkm.cli, pkm.repo
pkm.repo.REPO_CONFIG_PATH = pkm.repo.GPG_KEYRING = here / "repos.conf"
pkm.repo.REPO_CACHE_DIR, pkm.repo.REPO_DB_CACHE = here / "cache", here / "cache/db"
pkm.repo.RepoManager._verify_signature = lambda *a, **kw: True
sys.argv[0] = "pkm"
try:
    sys.exit(pkm.repo.RepoManager().sync() if sys.argv[1:] == ["the refresh"] else pkm.cli.main())
finally:
    (here / "heard.json").write_text(json.dumps(heard))
"""


@pytest.fixture(params=["present", "old", "missing"])
def machine(request, tmp_path, monkeypatch):
    """A machine with htop installed and the package index present, too old or missing."""
    from pkm.database import PackageDB
    db = PackageDB(db_path=tmp_path / "pkm.db")
    db.add_installed("htop", "3.4.1", release=1)
    db.close()
    (tmp_path / "repos.conf").write_text("[main]\nurl = https://mirror.invalid/main\n")
    index = tmp_path / "cache" / "db"
    index.mkdir(parents=True)
    if request.param != "missing":
        made = datetime.now(timezone.utc) - timedelta(days=4000 if request.param == "old" else 0)
        with gzip.open(index / "main.db", "wt") as f:
            json.dump({"version": 1, "generated": made.strftime("%Y-%m-%dT%H:%M:%SZ"), "packages": {
                name: {"version": version, "release": 1, "description": "a viewer", "tier": "extra"}
                for name, version in (("htop", "3.4.1"), ("htop-extra", "1.0"))}}, f)
        (index / "main.db.sig").write_text("")
    pkm = tmp_path / "bin" / "pkm"
    pkm.parent.mkdir()
    (tmp_path / "heard.py").write_text(HEARD)
    pkm.write_text(f'#!/bin/sh\nexec {sys.executable} -B {tmp_path}/heard.py {tmp_path} "$@"\n')
    pkm.chmod(0o755)
    monkeypatch.setenv("PATH", f"{pkm.parent}:{os.environ['PATH']}")
    monkeypatch.setenv("PYTHONPATH", str(TREE))
    monkeypatch.setenv("IGOS_PKM_DB", str(tmp_path / "pkm.db"))
    return tmp_path


def _heard(machine):
    return json.loads((machine / "heard.json").read_text())


@pytest.mark.parametrize("action", sorted(AUTO_SUBCOMMANDS))
def test_a_reading_tries_no_connection_and_starts_nothing(machine, action):
    result = ManagePackagesTool().execute(READINGS[action])
    assert "htop" in result.content, result
    assert _heard(machine) == []
    assert call_leaves_the_machine(ManagePackagesTool(), READINGS[action]) is False


@pytest.mark.parametrize("machine", ["present"], indirect=True)
def test_a_refresh_is_heard(machine):
    """The instrument's own proof: the index's refresh, which none of the four makes."""
    told = subprocess.run([machine / "bin" / "pkm", "the refresh"], capture_output=True, timeout=60)
    assert any(event.startswith(("socket.", "urllib.")) for event in _heard(machine)), told


# ── the declaration ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("arguments", [
    *CHANGES.values(), {}, {"action": None}, {"action": ""}, {"action": "sync"},
    {"action": "refresh"}, {"action": "SEARCH"}, {"action": "search "}, {"action": "search install"},
    {"action": "search, install", "query": "vim"}, {"action": "list && install", "package": "vim"},
    {"action": ["search", "install"]}, {"query": "vim"},
], ids=repr)
def test_every_other_call_counts_as_leaving(arguments):
    assert call_leaves_the_machine(ManagePackagesTool(), arguments) is True


def test_a_text_that_names_a_second_act_stays_one_word_to_pkm():
    for arguments in ({"action": "search", "query": "vim; pkm install vim"},
                      {"action": "info", "package": "vim && pkm sync"}):
        (command,) = ManagePackagesTool().build_commands(arguments)
        assert command[1:] == [arguments["action"], arguments.get("query") or arguments["package"]]


# ── what a person meets ─────────────────────────────────────────────────────

@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    with harness.Harness(harness.OWN_TREE, request.param, frozenset()) as made:
        yield made


@pytest.fixture(autouse=True)
def _a_route_out(monkeypatch):
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)


@pytest.mark.parametrize("typed,query", [
    ("find a pdf editor and install it", "pdf editor"),
    ("find a good note-taking app and install it", "good note-taking app"),
    ("search for a file manager app, and install it if it is missing", "file manager app"),
    ("find a video player and install it", "video player"),
])
def test_a_search_with_an_install_behind_it_is_made(h, typed, query):
    h.router.reset_conversation_state()
    h.calls.clear()
    said = h.router.route(typed, decide_only=True).text
    assert ["manage_packages", {"action": "search", "query": query}] in h.calls, (h.calls, said)
    assert "I have not run" not in said
    assert not [call for call in h.calls if call[1].get("action") == "install"], h.calls


def _model(arguments):
    return ToolCall(name="manage_packages", arguments=dict(arguments), call_id="c1",
                    source_of_request=Provenance.USER_DIRECT)


@pytest.mark.parametrize("typed,arguments", [
    ("is my system bloated?", READINGS["list"]),
    ("is there an editor like vim I could get?", {"action": "search", "query": "vim"}),
    ("what is the htop package exactly?", READINGS["info"]),
    ("are the files of htop still intact?", READINGS["verify"]),
])
def test_the_models_own_reading_is_made(h, typed, arguments):
    h.router.reset_conversation_state()
    h.router.route(typed, decide_only=True)
    assert h.router.model_call_refused(_model(arguments), typed) is None


@pytest.mark.parametrize("arguments", [*READINGS.values(), *CHANGES.values()],
                         ids=lambda arguments: arguments["action"])
def test_after_outside_text_a_reading_asks_nobody_and_a_change_does(monkeypatch, arguments):
    registry = ToolRegistry()
    registry.register(ManagePackagesTool())
    ran, asked, outside = [], [], IngressTracker()
    outside.record_tool_call("web_search")
    monkeypatch.setattr(ManagePackagesTool, "execute", lambda _, given: ran.append(given) or ToolResult(
        call_id="", name="manage_packages", content="read", success=True))
    monkeypatch.setattr("intergen.tool_registry.write_record", lambda *a, **kw: None)
    registry.execute(_model(arguments), ingress_tracker=outside,
                     review_callback=lambda call, _: asked.append(call) or "deny")
    reading = arguments["action"] in AUTO_SUBCOMMANDS
    assert (len(ran), len(asked)) == ((1, 0) if reading else (0, 1))
