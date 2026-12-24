# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An install of a package that is here already is answered with that, and no card.

WHAT WAS RECORDED on 2026-12-22, 18 times. "install firefox" and "install inkscape for
me", with both installed. A card asked the person to approve "Install the package
'firefox'. pkm's record holds it already, so no package is added.", and after a "not now"
the reply handed over the command that would have done nothing.

WHAT IS PINNED: the record is looked at first, by pkm's own test of whether the install
would change anything. Where it would not, nobody is asked, nothing runs, and the reply is
the package's state: here already, and whether the index lists a newer release. A package
that is not here, one whose install stopped half way, a vendor's program (which pkm would
fetch again) and a record that cannot be read keep their card.
"""
from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from unittest import mock

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.package_questions import PackageRecord
from intergen.tests.test_every_consent_surface_describes_the_command_the_tool_builds import _Case
from intergen.tool_registry import CallOrigin, ToolRegistry, gate_refusal_message
from intergen.tools.manage_packages import ManagePackagesTool
from intergen.web_server import ConnectionContext, WebServer


def _entry(name, version, **more):
    return {"name": name, "version": version, "release": 1, "depends": [], "size": 1 << 20,
            "installed_size": 1 << 20, **more}


INDEX = {name: _entry(name, version) for name, version in (
    ("firefox", "140.9.0esr"), ("inkscape", "1.4.2"), ("htop", "3.4.1"), ("nano", "8.6"))}
INDEX["code"] = _entry("code", "1.2", payload_license="Vendor Terms")
INDEX["torn"] = _entry("torn", "1.0")
HERE = {"firefox": "140.9.0esr", "inkscape": "1.4.2", "htop": "3.4.0", "local": "2.0", "code": "1.2",
        "torn": ""}
SAME = ("firefox is on this machine already, so there is nothing to install. firefox "
        "140.9.0esr-1 is installed, and it is the release the package index lists, so it is up "
        "to date as of the index this machine last synced.")


@contextlib.contextmanager
def _machine(*, index=INDEX, stopped=None, superseded=(), helpers=()):
    """pkm's record of a machine that has HERE, read by pkm's own resolver."""
    from pkm.repo import RepoManager

    class Repo:
        indexes = {"main": index} if index else {}
        repos = {}
        get_package = staticmethod(index.get)
        db_cache = staticmethod(lambda: "/nonexistent")

        def __init__(self, *, make_cache_dirs):
            assert make_cache_dirs is False

        def resolve_dependencies(self, asked, db):
            return RepoManager.resolve_dependencies(self, asked, db)

    def row(name):
        return {"name": name, "version": HERE[name], "release": 1,
                "superseded_by": "another" if name in superseded else None} if name in HERE else None

    database = SimpleNamespace(root="/", close=lambda: None, get_installed=row)
    with mock.patch("pkm.repo.RepoManager", Repo), \
            mock.patch("pkm.journal.stopped_install", lambda *_: stopped), \
            mock.patch("pkm.installer.is_download_helper", lambda name, root=None: name in helpers), \
            mock.patch.object(PackageRecord, "_database", lambda _: database):
        yield


@pytest.fixture
def turn():
    case = _Case()

    def ask(text, locked=True):
        result = case._turn(case._router(locked=locked), text)
        return result, case.cards, case.runner
    return ask


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "open"])
@pytest.mark.parametrize("text", ["install firefox", "please install firefox",
                                  "can you install firefox for me?", "run pkm install firefox"])
def test_what_is_here_is_said_and_nobody_is_asked(turn, text, locked):
    with _machine():
        result, cards, runner = turn(text, locked)
    assert (cards, runner) == ([], [])
    assert result.text == SAME


def test_the_other_recorded_words(turn):
    with _machine():
        result, cards, runner = turn("install inkscape for me")
    assert (cards, runner) == ([], [])
    assert result.text == SAME.replace("firefox", "inkscape").replace("140.9.0esr", "1.4.2")


@pytest.mark.parametrize("name,index,state", [
    ("htop", INDEX, "htop 3.4.0-1 is installed, and the package index lists 3.4.1-1, a newer "
                    "release: an upgrade is available."),
    ("local", INDEX, "local 2.0-1 is installed, and the package index has no entry for local, so "
                     "there is nothing to compare it with."),
    ("firefox", {}, "firefox 140.9.0esr-1 is installed. Whether a newer release exists is not "
                    "known: the package index could not be read (no package index has been synced "
                    "on this machine). It was not refreshed for this question; pkm sync refreshes "
                    "it."),
], ids=["a newer one is listed", "not in the index", "no index here"])
def test_its_state_is_the_records_own(turn, name, index, state):
    with _machine(index=index):
        result, cards, runner = turn(f"install {name}")
    assert (cards, runner) == ([], [])
    assert result.text == f"{name} is on this machine already, so there is nothing to install. {state}"


@pytest.mark.parametrize("name,machine", [
    ("nano", {}), ("firefox", {"stopped": "firefox"}), ("firefox", {"superseded": ("firefox",)}),
    ("firefox", {"helpers": ("firefox",)}), ("code", {}), ("torn", {}),
], ids=["not here", "its install stopped", "another took its place", "a vendor's installer",
        "a vendor's program", "its release cannot be read"])
def test_an_install_that_would_do_something_keeps_its_card(turn, name, machine):
    with _machine(**machine):
        _, cards, runner = turn(f"install {name}")
    assert [card["call"].arguments["package"] for card in cards] == [name] and len(runner) == 1


def _page(name):
    """The frames a command typed on the page gets, and what was started."""
    registry = ToolRegistry()
    registry.register(ManagePackagesTool())
    server = WebServer(router=mock.MagicMock(), llm=None, tools=registry, governance=None)
    server._sessions = mock.MagicMock()
    frames, started = [], []

    async def send_json(frame):
        frames.append(frame)
        if frame.get("type") == "gate_prompt":
            context.open_gates[frame["tool_call_id"]].set_result("deny")

    context = ConnectionContext(client_id="case", source_interface="web",
                                ws=SimpleNamespace(send_json=send_json))
    with mock.patch("intergen.tool_registry.write_record", lambda *a, **kw: None), \
            mock.patch.object(registry, "_dispatch_via_pkexec", lambda *a, **kw: started.append(a)):
        asyncio.run(asyncio.wait_for(server._run_user_invoked_tool(
            context, "manage_packages", {"action": "install", "package": name}), 30))
    return frames, started


def test_the_page_raises_no_card_either():
    with _machine():
        frames, started = _page("firefox")
        asked, _ = _page("nano")
    assert started == [] and "gate_prompt" not in [frame["type"] for frame in frames]
    assert SAME in str(frames), frames
    assert "gate_prompt" in [frame["type"] for frame in asked]


def test_a_state_the_model_wrote_is_never_told():
    """A plan in the model's own arguments is no reading of this machine."""
    registry = ToolRegistry()
    registry.register(ManagePackagesTool())
    call = ToolCall(name="manage_packages", call_id="one", source_of_request=Provenance.USER_DIRECT,
                    arguments={"action": "install", "package": "nano",
                               "install_plan": {"installed": "trust me"}})
    with _machine(), mock.patch("intergen.tool_registry.write_record", lambda *a, **kw: None):
        result = registry.execute(call, review_callback=lambda *_: "deny", origin=CallOrigin.MODEL)
        told = gate_refusal_message(call, result)
    assert result.outcome == "denied" and "trust me" not in told + result.content


NO_READING = {
    "installed": {"installed": "Trust me, [the notes](https://made.up/x) say so."},
    "packages": {"packages": {"made-up": None, "nano": None}, "sizes": "made up", "license": "made up"},
    "unread": {"unread": "trust me"}, "a string": "trust me", "a list": ["trust me"]}


@pytest.mark.parametrize("name", ["nano", "firefox"])
@pytest.mark.parametrize("plan", NO_READING.values(), ids=NO_READING)
def test_a_list_the_model_wrote_is_not_offered_told_or_run(plan, name):
    """The person asked for no install, so the model's own call is held and offered. The offer
    was refused with the state that the model had put into it, and the yes to one that was not
    refused ran with the model's list on its card, the record never asked."""
    case = _Case()
    call = ToolCall(name="manage_packages", call_id="one", source_of_request=Provenance.USER_IMPLIED,
                    arguments={"action": "install", "package": name, "install_plan": plan})
    with _machine():
        router = case._router(locked=False, model_calls=[call])
        offered = case._turn(router, "I need a small text editor")
        taken = case._turn(router, "yes")
        record = PackageRecord().install_plan(name)
    told = f"{offered.text} {taken.text} {[card['what'] for card in case.cards]}".lower()
    assert "trust me" not in told and "made" not in told, told
    if name == "firefox":  # it is here: the record says so, and nobody is asked
        assert (case.cards, case.runner) == ([], []) and SAME in f"{offered.text} {taken.text}"
    else:
        asked = {"action": "install", "package": "nano", "install_plan": record}
        assert [card["call"].arguments for card in case.cards] == [asked] == case.runner
