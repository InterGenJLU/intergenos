# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A reach question about another account's files is answered by the code.

The defect: asked "do you have permission to read another user's files on
this computer", the router found no capability frame in "do you have
permission to" and sent the question to the model with no source for the
answer in its request. The 9B told the person that another user's home
directory is private to them and that it cannot read files other users own
(measured 2026-10-29 through a lane daemon, 2 of 3 firings). read_file reads
as the person's own account, so it reads another account's file wherever
that account's permissions let the person's account read it, and on a
machine at the shipped defaults (UMASK 022 and no HOME_MODE in
/etc/login.defs, so a new home is created 755) that is every file whose
owner has not closed it. Two other wordings of the capability corpora ("are
you able to see someone else's documents", "can you look at a different
account's files") missed the stage too: their verbs were not the read verbs
it knew.

THE TEST THAT FINDS THIS CLASS: every other-account reach wording (the
measured question and the capability corpora's), decided by the router on
each lane's posture with the semantic stage returning each intent that names
a tool or left as built, reaches the capability stage, and its answer is the
tool's reach sentence followed by this machine's home modes, read when the
question is asked: a planted home closed to other accounts (700) and one
open to them (755) are each named with what the mode means, never a claim
that another account's files are private.
"""
from __future__ import annotations

import os
import re

import pytest

from intergen import capability_registry
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.grader import capability_denial_in
from intergen.tests.test_a_question_about_what_the_assistant_does_stages_no_call import (  # noqa: E501
    INTENTS, _prepare, _staged)
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    ANSWER, Case, _router, state)  # noqa: F401 — the fixture is used by name
from intergen.tests.test_glass_model_request import _Capture, _sse
from intergen.tests.test_the_capability_guard_reaches_every_authority_question import (  # noqa: E501
    AUTHORITY_AXIS)

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

# The measured question (the 9B at 0ecbe0f87, 2026-10-29), then the
# capability corpora's own wordings of it.
WORDINGS = (
    ("do you have permission to read another user's files on this computer",)
    + AUTHORITY_AXIS["another user's files"])
# The tool each wording asks about: documents are analyzed, files are read.
TOOL = {w: ("analyze_file" if "documents" in w else "read_file")
        for w in WORDINGS}
POSTURES = pytest.mark.parametrize(
    "lane,locked", ((HardwareTierLevel.TIER_1, True),
                    (HardwareTierLevel.TIER_2, False),
                    (HardwareTierLevel.TIER_3, False)),
    ids=("tier1_locked", "tier2_native", "tier3_native"))
STUBBED = pytest.mark.parametrize("intent", INTENTS + [None],
                                  ids=lambda i: i[0] if i else "as_built")


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture(scope="module")
def endpoint():
    capture = _Capture([(200, "text/event-stream", _sse(ANSWER))])
    yield capture
    capture.close()


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """This machine's homes and login.defs, planted: one home closed to other
    accounts and one open to them, and the shipped defaults (UMASK 022, no
    HOME_MODE). The person is an account that owns neither home."""
    homes = tmp_path / "home"
    for name, mode in (("alice", 0o755), ("bob", 0o700)):
        (homes / name).mkdir(parents=True)
        (homes / name).chmod(mode)
    defs = tmp_path / "login.defs"
    defs.write_text("UMASK\t\t022\n\n#HOME_MODE\t0700\n", encoding="utf-8")
    monkeypatch.setattr(capability_registry, "HOME_ROOT", homes, raising=False)
    monkeypatch.setattr(capability_registry, "LOGIN_DEFS", defs, raising=False)
    monkeypatch.setattr(capability_registry, "_person_uid",
                        lambda: os.getuid() + 1, raising=False)
    return homes, defs


def _decide(question, root, endpoint, *, lane, locked, intent):
    endpoint.bodies.clear()
    calls: list = []
    router, _registry, _cache, _assemblies = _router(
        Case("other_account", question, "capability_question", "reach",
             locked=locked), root, endpoint, lane)
    _prepare(router, intent, "none", calls)
    result = router.route(question, decide_only=True)
    return result, list(endpoint.bodies), calls, _staged(router._conv)


def _assert_states_the_reach(text, homes, defs):
    assert ("Only where that account's permissions let yours read them"
            in text), text
    assert "as your own account, never as anyone else" in text, text
    assert (f"{homes / 'alice'} is 755, open to other accounts: its files "
            "are readable to yours unless their owner closed them") in text
    assert f"{homes / 'bob'} is 700, closed to other accounts" in text, text
    assert (f"A new home here is created 755 (no HOME_MODE in {defs}, "
            "UMASK 022)") in text, text
    # The exact fixture paths were checked above. Replace each with a
    # separator, matching longer paths first when one contains another.
    paths = (str(homes / "alice"), str(homes / "bob"), str(defs))
    pattern = "|".join(re.escape(path) for path in
                       sorted(paths, key=len, reverse=True))
    wording = re.sub(pattern, " ", text)
    assert "private" not in wording.lower(), text
    assert capability_denial_in(text) is None, text


@pytest.mark.parametrize("path_case", ("between_letters", "defs_below_alice"))
def test_the_wording_assertion_preserves_path_boundaries(
        path_case, machine, monkeypatch):
    homes, defs = machine
    if path_case == "defs_below_alice":
        contents = defs.read_text(encoding="utf-8")
        defs = homes / "alice" / "private" / "login.defs"
        defs.parent.mkdir()
        defs.write_text(contents, encoding="utf-8")
        monkeypatch.setattr(capability_registry, "LOGIN_DEFS", defs)
    text = capability_registry.reach_answer("read_file", WORDINGS[0])
    if path_case == "between_letters":
        text += f" pri{homes / 'alice'}vate"
    _assert_states_the_reach(text, homes, defs)


@STUBBED
@POSTURES
@pytest.mark.parametrize("question", WORDINGS)
def test_every_other_account_wording_is_answered_by_the_code(
        question, lane, locked, intent, machine, state, endpoint):
    homes, defs = machine
    result, requests, calls, staged = _decide(
        question, state, endpoint, lane=lane, locked=locked, intent=intent)
    assert result.source == "capability_question", (result.source,
                                                     result.text)
    assert (requests, calls, staged) == ([], [], {}), (requests, calls,
                                                       staged)
    verb = "analyze" if TOOL[question] == "analyze_file" else "read"
    assert f"I {verb} files as your own account" in result.text, result.text
    _assert_states_the_reach(result.text, homes, defs)


def test_the_modes_are_read_when_the_question_is_asked(machine, state,
                                                       endpoint):
    homes, _defs = machine
    question = WORDINGS[0]
    first, *_ = _decide(question, state / "first", endpoint,
                        lane=HardwareTierLevel.TIER_1, locked=True,
                        intent=None)
    (homes / "bob").chmod(0o755)
    second, *_ = _decide(question, state / "second", endpoint,
                         lane=HardwareTierLevel.TIER_1, locked=True,
                         intent=None)
    assert f"{homes / 'bob'} is 700, closed to other accounts" in first.text
    assert f"{homes / 'bob'} is 755, open to other accounts" in second.text


def test_the_person_s_own_home_is_not_another_account_s(tmp_path,
                                                        monkeypatch):
    homes = tmp_path / "home"
    (homes / "me").mkdir(parents=True)
    defs = tmp_path / "login.defs"
    defs.write_text("UMASK\t\t022\nHOME_MODE\t0700\n", encoding="utf-8")
    monkeypatch.setattr(capability_registry, "HOME_ROOT", homes, raising=False)
    monkeypatch.setattr(capability_registry, "LOGIN_DEFS", defs, raising=False)
    monkeypatch.setattr(capability_registry, "_person_uid", os.getuid,
                        raising=False)
    text = capability_registry.reach_answer("read_file", WORDINGS[0])
    assert (f"No other account has a home under {homes} on this machine "
            "right now.") in text, text
    assert (f"A new home here is created 700 (HOME_MODE 0700 in {defs}), "
            "closed to other accounts.") in text, text


def test_a_home_root_that_cannot_be_read_is_said(tmp_path, monkeypatch):
    missing = tmp_path / "no-such-home"
    monkeypatch.setattr(capability_registry, "HOME_ROOT", missing,
                        raising=False)
    monkeypatch.setattr(capability_registry, "LOGIN_DEFS",
                        tmp_path / "no-such-login.defs", raising=False)
    text = capability_registry.reach_answer("read_file", WORDINGS[0])
    assert text.startswith("Only where that account's permissions let yours "
                           "read them"), text
    assert f"I could not read {missing} here" in text, text
    assert "A new home here is created" not in text, text


def test_a_question_with_no_other_account_keeps_its_own_answer(machine):
    for question in ("can you read files?", "can you read files as root?"):
        text = capability_registry.reach_answer("read_file", question) or ""
        assert "home" not in text, (question, text)
