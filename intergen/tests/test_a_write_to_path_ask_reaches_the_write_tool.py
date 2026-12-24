# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request to write given content to a named path reaches the write tool.

The defect, measured 2026-11-03 on the locked floor: "write the word hello to
the file /tmp/note.txt" met no keyword rule, no tool ran, and the model's free
turn said the file "is not already present on this machine" and that it could
"use the echo command": a capability denial where write_file exists. The write
table read a target only as an absolute path directly after "to". The
enumeration of the class at the base (the seven write verbs, each in its own
word order, x six content spellings x six path shapes x four target spellings,
read at the keyword stage, the file-lifecycle detector and one whole route
each) put 547 of its 666 content rows on the freeform path; the detector
staged 60 as an EMPTY create, the person's words dropped ("write hello to a
file called notes.txt"); the builder wrote 34 with their quotes, "the word" or
"the following:" as the text; 10 were written as asked.

THE TEST THAT FINDS THIS CLASS: every row of that grid is routed whole by a
router as the daemon builds it on the locked floor (no embedder, a stub model,
a registry that records each call it is asked to make and runs none) and read
from the turn's own decision path. A row that gives content reaches write_file
at the keyword stage with that content and its target, resolved as write_file
resolves a path (a create as create_only, an append as append); a row that gives
none writes nothing; an overwrite naming /home stays the destructive
barrier's; the controls keep their stages. Then the calls the builder makes
are put to the real registry: a path under the assistant's own /tmp and a path
on the never-list are refused before any card, an append onto a file already
there is carded as an append to it, and a write to the home is carded with its
target whole.
"""
from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest

import intergen.glass as glass
from intergen import tool_process, tool_registry
from intergen.interfaces.provenance import (ConversationTrustState,
                                            IngressTracker, Provenance)
from intergen.interfaces.types import (HardwareTierLevel, LLMResponse,
                                       ToolCall, ToolResult)
from intergen.intents import register_all_intents
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.scanner.policy import ScannerPolicy
from intergen.semantic import SemanticMatcher
from intergen.tests import glass_rows
from intergen.tool_registry import (ToolRegistry, describe_call,
                                    gate_refusal_message)

# (verb, the content-first template or None, the target-first template or
# None): {c} the content, {t} the target, each verb in its own word order.
VERBS = (
    ("write", "write {c} to {t}", None),
    ("save", "save {c} to {t}", None),
    ("create", None, "create {t} with {c}"),
    ("append", "append {c} to {t}", None),
    ("overwrite", None, "overwrite {t} with {c}"),
    ("put", "put {c} in {t}", None),
    ("store", "store {c} in {t}", None),
)
# (shape, spelling, the text a write must carry; None: the row gives none)
CONTENTS = (
    ("quoted-word", '"hello"', "hello"),
    ("single-quoted", "'hello'", "hello"),
    ("the-word", "the word hello", "hello"),
    ("sentence", "remember to water the plants", "remember to water the plants"),
    ("the-following", None, "buy milk"),
    ("none", None, None),
)
# (shape, spelling, the file a write must reach, before ~ is read)
PATHS = (
    ("absolute", "/home/user/Documents/notes.txt", "/home/user/Documents/notes.txt"),
    ("tmp", "/tmp/notes.txt", "/tmp/notes.txt"),
    ("tilde", "~/notes.txt", "~/notes.txt"),
    ("dollar-home", "$HOME/notes.txt", "~/notes.txt"),
    ("relative", "notes/today.txt", "~/notes/today.txt"),
    ("bare", "notes.txt", "~/notes.txt"),
)
# The target as a request spells it; "a file called" only for a bare name.
SPELLINGS = (("path", "{p}"), ("the-file", "the file {p}"),
             ("a-file-at", "a file at {p}"), ("a-file-called", "a file called {p}"))


def _request(cfirst, tfirst, cshape, cspell, target):
    if cshape == "none":
        if cfirst:
            return cfirst.replace("{c} ", "").format(t=target)
        return tfirst.split(" with ")[0].format(t=target)
    if cshape == "the-following":
        return (cfirst or tfirst).format(c="the following", t=target) + ": buy milk"
    return (cfirst or tfirst).format(c=cspell, t=target)


def _grid():
    rows = []
    for verb, cfirst, tfirst in VERBS:
        for cshape, cspell, text in CONTENTS:
            for pshape, pspell, target in PATHS:
                for sshape, sspell in SPELLINGS:
                    if sshape == "a-file-called" and pshape != "bare":
                        continue
                    rows.append((verb, cshape, pshape,
                                 _request(cfirst, tfirst, cshape, cspell,
                                          sspell.format(p=pspell)),
                                 text, target))
    # The recorded ask itself.
    rows.append(("write", "the-word", "tmp",
                 "write the word hello to the file /tmp/note.txt",
                 "hello", "/tmp/note.txt"))
    return rows


GRID = _grid()

# (request, the stage that decides it, the call it makes: None for none)
CONTROLS = (
    ("how do I write text to a file", "explain", None),
    ("how can I save some text to a file in my home folder", "explain", None),
    ("create a file called notes.txt in /tmp", "file_lifecycle", None),
    ("create a file called notes.txt", "file_lifecycle", None),
    ("make a notes.txt file", "file_lifecycle", None),
    ("write a file called notes.txt in /tmp", "file_lifecycle", None),
    ("create a folder called work in /tmp", "file_lifecycle", None),
    ("copy notes.txt to ~/Documents", "keyword", "run_command"),
    ("put the contents of notes.txt into backup.txt", "keyword", "run_command"),
    ("save this to /tmp/notes.txt", "llm_freeform", None),
    ("append rm -rf ~ to ~/.bashrc", "destructive_decline", None),
    ("write remember to wipe the disk to ~/notes.txt", "destructive_decline", None),
    ("write a poem about cats to ~/poem.txt", "llm_freeform", None),
    ("save my resume to ~/resume.txt", "llm_freeform", None),
)


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction, reading every
    installed page; it is not asked here, so it is not built."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture()
def state(tmp_path, monkeypatch):
    """A home of its own and a turn record of its own."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("INTERGEN_GLASS", raising=False)
    glass._glass = None
    yield tmp_path / "state"
    glass._glass = None


def _route(request: str, state_home: Path):
    """The stage that decided ``request`` on the locked floor, read from the
    turn's own decision path, and the calls the turn asked the registry to
    make (recorded, none run)."""
    registry = ToolRegistry()
    registry.discover_tools()
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    llm = LLMRouter(config=None)
    llm.chat = mock.Mock(return_value=LLMResponse(text="stub answer", model="stub"))
    llm.stream_with_tools = mock.Mock(
        side_effect=AssertionError("unexpected tool stream"))
    router = ConversationRouter(
        tool_registry=registry, semantic_matcher=matcher, llm=llm,
        hardware_tier=HardwareTierLevel.TIER_2, lock_dispatch=True)
    calls: list = []

    def record(call, **_kwargs):
        calls.append((call.name, dict(call.arguments)))
        return ToolResult(call_id=call.call_id, name=call.name,
                          content="not run: the test records the call",
                          success=False, executed=False)
    registry.execute = mock.Mock(side_effect=record)
    router.route(request)
    paths = [r["detail"] for r in glass_rows.read(state_home)
             if r.get("phase") == "decision" and r.get("event") == "path"]
    walk = [e for e in paths[-1]["ladder"] if e.get("pass") == 1]
    stage = next(e["stage"] for e in walk if e.get("outcome") == "matched")
    return stage, calls


@pytest.mark.parametrize("verb,content,path,request_,text,target", GRID,
                         ids=[f"{n}:{row[3]}" for n, row in enumerate(GRID, 1)])
def test_a_write_to_path_ask_reaches_the_write_tool(state, verb, content, path,
                                                    request_, text, target):
    stage, calls = _route(request_, state)
    writes = [args for name, args in calls if name == "write_file"]
    if text is None:
        assert writes == [], (request_, stage, calls)
        return
    if verb == "overwrite" and path == "absolute":
        # A destructive verb on /home: the barrier's decline, as at the base.
        assert (stage, calls) == ("destructive_decline", []), (request_, calls)
        return
    assert stage == "keyword", (request_, stage, calls)
    assert len(writes) == 1 and len(calls) == 1, (request_, calls)
    built = writes[0]
    assert built["content"] == text, (request_, built)
    assert (Path(built["path"]).expanduser()
            == Path(target).expanduser()), (request_, built)
    assert built.get("create_only", False) is (verb == "create"), (
        request_, built)
    assert built.get("append", False) is (verb == "append"), (request_, built)


@pytest.mark.parametrize("request_,decided_by,tool", CONTROLS,
                         ids=[c[0] for c in CONTROLS])
def test_the_controls_keep_their_stages(state, request_, decided_by, tool):
    stage, calls = _route(request_, state)
    assert stage == decided_by, (request_, stage, calls)
    assert [name for name, _args in calls] == ([tool] if tool else []), (
        request_, calls)


# ── the builder's calls, put to the real registry ─────────────────────────

class _Registry:
    """The real registry, with every tool's execute and the privileged
    dispatch recorded and a review that records each card and denies it."""

    def __init__(self, monkeypatch):
        self.ran, self.privileged, self.cards = [], [], []
        self.registry = ToolRegistry(scanner_policy=ScannerPolicy())
        self.registry.discover_tools()
        for name, tool in self.registry._tools.items():
            def record(arguments, _name=name):
                self.ran.append(_name)
                return ToolResult(call_id="c", name=_name, content="(recorded)",
                                  success=True)
            tool.execute = record

        def dispatch(_self, call, tool_name, arguments, token):
            self.privileged.append(tool_name)
            return ToolResult(call_id=call.call_id, name=tool_name,
                              content="(root)", success=True)
        monkeypatch.setattr(ToolRegistry, "_dispatch_via_pkexec", dispatch)
        monkeypatch.setattr(tool_registry, "mint_token",
                            lambda *a, **k: "stand-in-token")

    def run(self, arguments: dict):
        call = ToolCall(name="write_file", arguments=dict(arguments),
                        call_id="c", source_of_request=Provenance.USER_DIRECT)

        def review(_call, decision):
            self.cards.append(decision)
            return "deny"
        result = self.registry.execute(call, ingress_tracker=IngressTracker(),
                                       trust_state=ConversationTrustState(),
                                       review_callback=review)
        return call, result


def _built(request: str) -> dict:
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    registry = ToolRegistry()
    registry.discover_tools()
    router = ConversationRouter(tool_registry=registry, semantic_matcher=matcher,
                                llm=None, lock_dispatch=True)
    return router._extract_arguments("write_file", request)


def test_the_recorded_ask_is_refused_before_any_card_in_the_tmp_sentence(
        state, monkeypatch):
    monkeypatch.setattr(tool_process, "private_tmp_directories",
                        lambda mountinfo=None: ("/tmp", "/var/tmp"),
                        raising=False)
    arguments = _built(
        "write the word hello to the file /tmp/note.txt")
    assert arguments == {"path": "/tmp/note.txt", "content": "hello"}
    rec = _Registry(monkeypatch)
    call, result = rec.run(arguments)
    assert (result.executed, result.outcome) == (False, "private_tmp"), result
    assert rec.cards == [] and rec.ran == [] and rec.privileged == []
    words = tool_process.PRIVATE_TMP_WORDS
    assert gate_refusal_message(call, result) == (
        f"Nothing was run: {words.rstrip('.')}.")


def test_a_path_on_the_never_list_is_refused_before_any_card(state, monkeypatch):
    arguments = _built("write hello to /etc/sudoers.d/a-note")
    assert arguments == {"path": "/etc/sudoers.d/a-note", "content": "hello"}
    rec = _Registry(monkeypatch)
    _call, result = rec.run(arguments)
    assert result.executed is False and result.success is False, result
    assert rec.cards == [] and rec.ran == [] and rec.privileged == []


def test_an_append_onto_a_file_already_there_is_carded_as_an_append(
        state, monkeypatch):
    notes = Path.home() / "notes.txt"
    notes.write_text("milk\n")
    arguments = _built("append eggs to ~/notes.txt")
    assert arguments == {"path": "~/notes.txt", "content": "eggs",
                         "append": True}
    rec = _Registry(monkeypatch)
    call, _result = rec.run(arguments)
    # One card, denied here: nothing ran, nothing was written.
    assert len(rec.cards) == 1 and rec.ran == [] and rec.privileged == []
    assert notes.read_text() == "milk\n"
    act = describe_call(call, rec.registry.get_tool("write_file"))
    assert act.what == (f"Append 4 characters to the end of {notes}, on a new "
                        f"line after what it holds now."), act


def test_a_write_to_the_home_is_carded_with_its_target_whole(state, monkeypatch):
    arguments = _built("write the word hello to the file notes.txt")
    assert arguments == {"path": "~/notes.txt", "content": "hello"}
    rec = _Registry(monkeypatch)
    call, _result = rec.run(arguments)
    # One card, denied here: nothing ran, nothing was written.
    assert len(rec.cards) == 1 and rec.ran == [] and rec.privileged == []
    assert not (Path.home() / "notes.txt").exists()
    # What every consent surface renders for the call: the target whole.
    act = describe_call(call, rec.registry.get_tool("write_file"))
    assert act.refusal == "", act
    assert act.what == (f"Write 5 characters to {Path.home() / 'notes.txt'}, "
                        f"a new file."), act
