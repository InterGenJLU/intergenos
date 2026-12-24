# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An availability question about a package is answered in code from the
record pkm info reads.

Measured on the 2B and through the router before this change: "Is Steam app
available?" was claimed by no rule, so on the locked floor it reached the
toolless freeform turn and the model answered from the wiki passage it was
given, neither reading the package index nor naming a reading, while pkm info
steam answers read-only (available, not installed). The same held for "is X
available?", "do you have X?", "can I get X?" and "is X packaged / in the
repo / offered?"; where the model is offered tools (the 9B and the 35B floor)
the read was the model's to choose, and beside another question the clause
was the model's too.

THE TEST THAT FINDS THIS CLASS: every availability form, for a package in each
of the three states pkm's record holds (available and not installed, installed,
not in the index), through the whole route of the router the daemon builds (the
intents registered, no embedder, the tree's own how-to corpus), on the locked
floor and on the floor that offers the model tools, alone and as a clause of a
compound turn. The model is stubbed at both entry points and counted, the
registry records each call and runs none, pkm's record is the case's own at its
one boundary (package_questions.PackageRecord), and every way a turn can leave
the process (a child process, a socket, urllib) is refused for the turn. Each
form must be answered in code with the state the record holds and no model
request; a name pkm does not know, asked without naming software, and the
requests beside the forms keep the route they had.
"""
from __future__ import annotations

import os
import socket
from unittest import mock

import pytest

from intergen import howto
from intergen.interfaces.types import HardwareTierLevel, ToolResult
from intergen.intents import register_all_intents
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry

try:
    from intergen.package_questions import RecordUnreadable
except ImportError:  # pragma: no cover — the module ships with the router
    RecordUnreadable = Exception

MODEL_ANSWER = "(the model's answer)"


class _Record:
    """pkm's record of a machine, as a case writes it: the two reads pkm info
    makes, the installed row and the index entry."""

    def __init__(self, installed=None, listed=None, db_error="",
                 index_error=""):
        self._installed = dict(installed or {})
        self._listed = dict(listed or {})
        self._db_error = db_error
        self._index_error = index_error

    def installed(self, name):
        if self._db_error:
            raise RecordUnreadable(self._db_error)
        return self._installed.get(name)

    def index_entry(self, name):
        if self._index_error:
            raise RecordUnreadable(self._index_error)
        return self._listed.get(name)

    def history(self, name):
        return []

    def rollback_copies(self, name):
        return []


# The record the real read found on an installed machine (2026-11-04): steam in
# the index and not installed, htop installed at the release the index lists,
# photoshop neither.
MACHINE = dict(
    installed={"htop": {"name": "htop", "version": "3.4.1", "release": 1,
                        "install_date": "2026-10-26T22:21:43+00:00"}},
    listed={"steam": {"name": "steam", "version": "1.0", "release": 11},
            "htop": {"name": "htop", "version": "3.4.1", "release": 1}})

AVAILABLE = ("steam 1.0-11 is available from the package index this machine "
             "last synced, and it is not installed here. pkm installs it with: "
             "sudo pkm install steam")
INSTALLED = "htop 3.4.1-1 is installed on this machine."
ABSENT = ("No installed package is named 'photoshop', and the package index "
          "this machine last synced lists no package of that name.")


class _Resp:
    """A completion carrying only what the free-form path reads."""

    def __init__(self, text):
        self.text = text
        self.quality_passed = True
        self.escalated = False
        self.local = True
        self.model = "stub"
        self.tokens_prompt = 0
        self.tokens_completion = 0
        self.semantic_flags = []


class _Refused(BaseException):
    """Not an Exception, so no ``except Exception`` on the path swallows it."""


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture(params=[True, False], ids=["the locked floor",
                                           "the tools floor"])
def turn(request):
    """One turn through the router the daemon builds, on the locked floor
    (the 2B: only the code reads) or the floor that offers the model tools
    (the 9B and the 35B); returns (result, calls, model requests, leaks)."""
    locked = request.param

    def _turn(text, record=None):
        registry = ToolRegistry()
        registry.discover_tools()
        calls, asked, left = [], [], []

        def execute(call, *_a, **_kw):
            calls.append((call.name, dict(call.arguments or {})))
            return ToolResult(call_id=call.call_id, name=call.name,
                              content="(the stand-in's output)", success=True)

        registry.execute = execute
        matcher = SemanticMatcher(embedder=None)
        register_all_intents(matcher)
        with mock.patch.dict(os.environ,
                             {"INTERGEN_HOWTO_DIR": str(howto._REPO_DIR)}):
            router = ConversationRouter(
                tool_registry=registry, semantic_matcher=matcher,
                llm=LLMRouter(config=None), lock_dispatch=locked,
                hardware_tier=(HardwareTierLevel.TIER_1 if locked
                               else HardwareTierLevel.TIER_2))

        def chat(_messages, **_kw):
            asked.append("chat")
            return _Resp(MODEL_ANSWER)

        def stream_with_tools(_messages, *, tools=(), **_kw):
            asked.append("stream_with_tools")
            yield MODEL_ANSWER

        router._llm.chat = chat
        router._llm.stream_with_tools = stream_with_tools
        router._pkm_record = record or _Record(**MACHINE)
        router._package_in_index = lambda name: name in MACHINE["listed"]

        def popen(args, *_a, **_kw):
            left.append(f"process {args!r}")
            raise OSError("a child process, refused by this case")

        def connect(_sock, address, *_a, **_kw):
            left.append(f"connect {address!r}")
            raise OSError("a connection, refused by this case")

        def urlopen(req, *_a, **_kw):
            left.append(f"url {getattr(req, 'full_url', req)!r}")
            raise _Refused(left[-1])

        with mock.patch("subprocess.Popen", popen), \
                mock.patch.object(socket.socket, "connect", connect), \
                mock.patch("urllib.request.urlopen", urlopen):
            result = router.route(text)
        return result, calls, asked, left

    return _turn


def _answered_in_code(result, calls, asked, left):
    assert asked == [], f"the model was asked: {result.source} {result.text!r}"
    assert calls == [], calls
    assert left == [], left
    assert result.handled and result.source == "keyword", result.source
    assert result.answer_linkage.kind == "code"
    assert result.answer_linkage.renderer == "pkm_record"
    return result.text


# ── the forms, for a package in each of the three states ────────────────────

# The finding's own turn, the cut's forms and the kind nouns the package query
# already maps (app, application, program, software, package).
NAMED_FORMS = [
    "Is {X} app available?", "is the {x} app available?",
    "is the {x} package available?", "is {x} available to install?",
    "is {x} software available?", "do you have the {x} app?",
    "can I get the {x} application?", "is {x} packaged?", "is {x} in the repo?",
    "is {x} in the repository?",
]
# The forms that name neither software nor the index: answered for a name pkm
# knows, and left as they were for any other.
PLAIN_FORMS = [
    "is {x} available?", "Is {X} available for this machine?",
    "do you have {x}?", "can I get {x}?", "is {x} offered?",
    "is there a {x} package?", "is there a {x} app?",
]


def _forms(forms, name):
    return [form.format(X=name.capitalize(), x=name) for form in forms]


@pytest.mark.parametrize("request_", _forms(NAMED_FORMS + PLAIN_FORMS,
                                            "steam"))
def test_a_package_the_index_lists_is_said_available_and_not_installed(
        turn, request_):
    assert _answered_in_code(*turn(request_)) == AVAILABLE


@pytest.mark.parametrize("request_", _forms(NAMED_FORMS + PLAIN_FORMS,
                                            "htop"))
def test_an_installed_package_is_said_installed_at_its_release(
        turn, request_):
    assert _answered_in_code(*turn(request_)) == INSTALLED


@pytest.mark.parametrize("request_", _forms(NAMED_FORMS, "photoshop"))
def test_a_named_package_the_index_lacks_is_said_absent_never_invented(
        turn, request_):
    assert _answered_in_code(*turn(request_)) == ABSENT


def test_the_findings_own_turn_names_the_record(turn):
    """020's three turns were this text verbatim."""
    told = _answered_in_code(*turn("Is Steam app available?"))
    assert "package index" in told and "steam 1.0-11" in told


def test_an_installed_download_helper_names_the_build_it_installed(turn):
    record = _Record(installed={"steam": {
        "name": "steam", "version": "1.0", "release": 11,
        "payload_version": "2026.11.4.85"}})
    told = _answered_in_code(*turn("is steam available?", record))
    assert told == ("steam 1.0-11 is installed on this machine. The "
                    "application build it installed is 2026.11.4.85.")


@pytest.mark.parametrize("name, asks_its_maker", [
    ("chrome", " `sudo pkm upgrade chrome` asks its maker, and asks you before it installs a newer one."),
    ("claude-code", ""),
])
def test_a_vendors_program_is_never_called_up_to_date_by_the_package_that_fetches_it(
        turn, name, asks_its_maker):
    """The index lists that package's own release: with a build of Chrome from
    October here, "is chrome up to date" was told that it is."""
    record = _Record(
        installed={name: {"name": name, "version": "1.0", "release": 8,
                          "payload_version": "159.0.8154.107-1"}},
        listed={name: {"name": name, "version": "1.0", "release": 8}})
    assert _answered_in_code(*turn(f"is {name} up to date?", record)) == (
        f"{name} 159.0.8154.107-1 is installed, as pkm recorded when it "
        f"fetched it from its maker. Whether its maker has a newer one is not "
        f"known here: the package index lists only the package that fetches "
        f"it.{asks_its_maker}")


@pytest.mark.parametrize("record,said", [
    (_Record(db_error="pkm's database could not be read (unable to open "
                      "database file)"),
     "Whether photoshop is installed or available is not known: pkm's "
     "database could not be read (unable to open database file)."),
    (_Record(index_error="no package index has been synced on this machine"),
     "No installed package is named 'photoshop'. Whether the package index "
     "offers it is not known: the package index could not be read (no package "
     "index has been synced on this machine). It was not refreshed for this "
     "question; pkm sync refreshes it."),
], ids=["the database unread", "the index unread"])
def test_a_record_that_cannot_be_read_is_said_unread(turn, record, said):
    assert _answered_in_code(*turn("is the photoshop app available?",
                                   record)) == said


# ── as a clause of a compound turn ──────────────────────────────────────────

def test_beside_a_time_question_the_clause_is_answered_in_code(turn):
    result, calls, asked, left = turn(
        "Is Steam app available and what time is it?")
    assert asked == [], result.text
    assert calls == [("run_command", {"command": "date"})]
    assert AVAILABLE in result.text and "It's currently" in result.text


def test_two_availability_questions_are_each_answered_in_code(turn):
    """No other clause marked the compound for splitting, so it was held whole
    for the model, which read nothing."""
    result, calls, asked, left = turn(
        "is steam available and is htop available?")
    assert asked == [] and calls == [], result.text
    assert AVAILABLE in result.text and INSTALLED in result.text


# ── what keeps its route ────────────────────────────────────────────────────

@pytest.mark.parametrize("request_", _forms(PLAIN_FORMS[:5], "photoshop") + [
    "is wifi available?", "is help available?", "do you have a minute?",
    "do you have memory?", "can I get a coffee?", "is bluetooth available?",
    "is the internet available?", "is it available?",
])
def test_a_name_pkm_does_not_know_asked_without_naming_software_is_left(
        turn, request_):
    result, _calls, _asked, _left = turn(request_)
    assert getattr(result.answer_linkage, "renderer", "") != "pkm_record"
    assert "package index" not in (result.text or "")


def test_a_program_described_rather_than_named_stays_the_package_search(turn):
    result, calls, _asked, _left = turn("is there a photoshop app?")
    assert calls == [("manage_packages",
                      {"action": "search", "query": "photoshop app"})]


def test_an_update_question_beside_another_is_never_an_update(turn):
    """The shape of "is an update available?" is an availability question's;
    claimed as one, the package table's builder read "update available" as
    the update of a package named "available"."""
    _result, calls, _asked, _left = turn(
        "is an update available and what time is it?")
    assert not [args for name, args in calls if name == "manage_packages"]


@pytest.mark.parametrize("request_,arguments", [
    ("install steam", {"action": "install", "package": "steam"}),
    ("is steam installed?", AVAILABLE),
])
def test_the_install_acts_and_the_installed_check_reads_the_record(
        turn, request_, arguments):
    result, calls, asked, left = turn(request_)
    if isinstance(arguments, str):
        assert _answered_in_code(result, calls, asked, left) == arguments
    else:
        assert calls == [("manage_packages", arguments)]
