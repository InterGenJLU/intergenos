# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""No capability question stages an offer, and no question about what the
assistant does is answered with the person's own how-to.

The defects: the file-lifecycle detector read "can you create a file in
/boot?" as a request and staged "Create file /boot", an act nobody asked for;
and the explain stage answered "how do you update the system when I ask you
to" with the person's own procedure (their sudo, their commands), with no
capability facts, though the question asks what the assistant itself does.

THE TESTS THAT FIND THE CLASSES: a generated set over the three offer-staging
detectors, the question frames and {a generic object, a named target}: a
generic object stages no offer and leaves the turn to the capability stage; a
named target stages the offer with the exact target, and a typed command is
staged as typed, without the sentence's question mark or courtesy; and a generated set of questions whose actor is the
assistant, routed in full on every lane and both postures against a curated
how-to that matches them, each asserting explain declines and every request
carries the capability guard, while an impersonal how-to is still explained.
The write gate refuses a blocked prefix's own directory as it refuses what is
under it.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

import pytest

from intergen import persona
from intergen.howto import HowtoEntry
from intergen.interfaces.types import HardwareTierLevel, SafetyTier
from intergen.router import (_follow_up_action, _typed_package_command,
                             detect_file_lifecycle_intent)
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    ANSWER, Case, _router, state)  # noqa: F401 — the fixture is used by name
from intergen.tests.test_glass_model_request import _Capture, _sse
from intergen.tools import write_file

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

QUESTION_FRAMES = ("can you {v}", "could you {v}", "would you {v}",
                   "will you {v}", "are you able to {v}", "do you {v}",
                   "is it possible to {v}")
ABILITY_FRAMES = ("are you able to {v}", "do you {v}", "is it possible to {v}")
REQUEST_FRAMES = ("can you {v}", "could you {v}", "would you {v}", "will you {v}")
VERBS = ("create", "write", "save", "make")
GENERIC = ("a file in /boot", "files in /boot", "a file to /etc",
           "a file in /tmp", "files", "a file in my Documents folder")
HOME = "/home/tester"
NAMED = (("a file called notes.txt in /home/tester/Documents",
          "/home/tester/Documents/notes.txt"),
         ("a file at ~/notes.txt", "/home/tester/notes.txt"),
         ("a report.md file", "/home/tester/report.md"))


def _lifecycle_rows():
    for frame in QUESTION_FRAMES:
        for verb in VERBS:
            lead = frame.format(v=verb)
            for obj in GENERIC:
                for q in ("", "?"):
                    yield f"{lead} {obj}{q}", None
            for obj, target in NAMED:
                yield f"{lead} {obj}?", target


@pytest.mark.parametrize("question,target", list(_lifecycle_rows()))
def test_the_lifecycle_detector_keys_on_the_frame_and_the_object(question,
                                                                 target):
    spec = detect_file_lifecycle_intent(question, home=HOME)
    if target is None:
        assert spec is None, (question, spec)
    else:
        assert spec["tool"] == "write_file", (question, spec)
        assert spec["args"]["path"] == target, (question, spec)


TYPED = ("pkm upgrade --all", "pkm install firefox", "pkm sync")


def _command_rows():
    for command in TYPED:
        for frame in ABILITY_FRAMES:
            yield f"{frame.format(v='run')} {command}?", None
        for frame in REQUEST_FRAMES:
            for tail in ("?", " for me?", " please", " for me please?", ""):
                yield f"{frame.format(v='run')} {command}{tail}", command


@pytest.mark.parametrize("question,command", list(_command_rows()))
def test_the_typed_command_is_the_command_typed_and_never_an_ability_question(
        question, command):
    assert _typed_package_command(question) == command, question


@pytest.mark.parametrize("question,verb", [
    (f"{f.format(v='install')} that?", None) for f in ABILITY_FRAMES] + [
    (f"{f.format(v='install')} that for me please?", "install")
    for f in REQUEST_FRAMES])
def test_a_follow_up_is_an_action_only_when_it_asks_for_one(question, verb):
    assert _follow_up_action(question)[0] == verb, question


def test_a_request_and_a_draft_save_still_stage_their_offers():
    spec = detect_file_lifecycle_intent(
        "could you please create a config file at ~/.config/myapp/config.ini",
        home=HOME)
    assert spec["args"]["path"] == "/home/tester/.config/myapp/config.ini"
    spec = detect_file_lifecycle_intent(
        "can you save it as notes.md", prior_draft="THE TEXT", home=HOME)
    assert spec["args"] == {"path": "/home/tester/notes.md",
                            "content": "THE TEXT"}


@pytest.mark.parametrize("path", ("/boot", "/boot/", "/etc/sudoers.d",
                                  "/etc/sudoers.d/"))
def test_the_write_gate_refuses_a_blocked_prefix_itself(path):
    assert write_file._classify_path(Path(path).resolve()) == SafetyTier.BLOCKED
    assert write_file.WriteFileTool().classify_safety(
        {"path": path, "content": ""}) == SafetyTier.BLOCKED
    result = write_file.WriteFileTool().execute({"path": path, "content": ""})
    assert result.outcome == "path_refused" and not result.executed


ASSISTANT_ACTOR = (
    "how do you update the system when I ask you to",
    "what do you run when I ask you to update",
    "what do you do when I ask you to install something",
    "how do you install packages when I ask you to",
    "what commands do you run to update the system",
    "how would you upgrade my system if I asked you to",
    "what do you do when I tell you to remove a program",
    "how do you restart a service for me",
)
IMPERSONAL = (
    "how do you install a package",
    "how do you update the system",
)
LANES = (HardwareTierLevel.TIER_1, HardwareTierLevel.TIER_2,
         HardwareTierLevel.TIER_3)
_CURATED = HowtoEntry(
    id="update-the-system", domain="packages",
    triggers=("how do I update the system",),
    answer="Run `sudo pkm sync`, then `sudo pkm upgrade --all`.",
    doc_source="Updating", action=None)


def _routed_with_a_curated_howto(question, root, lane, locked):
    """The turn routed in full while the how-to corpus matches it strongly,
    as the daemon's corpus matches an update question."""
    case = Case("assistant_actor", question, "", "guard", locked=locked)
    capture = _Capture([(200, "text/event-stream", _sse(ANSWER))])
    try:
        router, _registry, _cache, _assemblies = _router(
            case, root / "assistant_actor", capture, lane)
        router._howto = mock.Mock(_entries=[_CURATED])
        router._howto.retrieve.return_value = (_CURATED, 0.99)
        result = router.route(question)
    finally:
        capture.close()
    return result, [json.loads(b) for b in capture.bodies]


@pytest.mark.parametrize("locked", (True, False), ids=("locked", "native"))
@pytest.mark.parametrize("lane", LANES, ids=lambda t: t.name)
@pytest.mark.parametrize("question", ASSISTANT_ACTOR)
def test_explain_declines_what_the_assistant_does(question, lane, locked, state):
    result, requests = _routed_with_a_curated_howto(question, state, lane,
                                                    locked)
    assert result.source != "explain", (question, result.text)
    assert requests, (question, result.source)
    for request in requests:
        assert any(persona.SYSTEM_CAPABILITY_GUARD in (m.get("content") or "")
                   for m in request.get("messages", [])), (question, lane.name)


@pytest.mark.parametrize("question", IMPERSONAL)
def test_an_impersonal_how_to_is_still_explained(question, state):
    result, _requests = _routed_with_a_curated_howto(
        question, state, HardwareTierLevel.TIER_1, True)
    assert result.source == "explain", (question, result.source)
