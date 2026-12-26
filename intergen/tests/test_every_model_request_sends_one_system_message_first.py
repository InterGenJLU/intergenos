# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every model request sends one system message, and sends it first.

The system-state route built its request as the system prompt, then a second
system message (the note that the running-service list is bounded), then the
history, the live data and the question. The 9B's chat template refuses a
system message anywhere but first: the model server answered HTTP 500
("System message must be at the beginning"), and the browser delivered the
rephrase line for a question it had read and routed, with the machine's live
data in the request. That was every system-state turn served on the 9B
(4 of 4, measured 2026-11-03). The note now joins the one system prompt.

THE TEST THAT FINDS THIS CLASS: every request each surface sends for each
route of the both-surfaces table, the tool route's retry, the tool synthesis
and each screen's regeneration is captured where it leaves for the model, and
each one carries exactly one system message, at index 0. Each row checks
first that its route was reached and that a request was sent, so a row that
stopped reaching its condition cannot pass. The census beside the table finds
every place the package builds a system-role message or asks the prompt
builder for one, and fails on a place the table does not name, so a new
request builder is classified here before it ships; no request appends a
system-role message to a list it has started.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    ANSWER, CASES, _router, console, panel, state)  # noqa: F401 — state is a fixture
from intergen.tests.test_glass_model_request import _Capture, _sse
from intergen.tests.test_the_persons_message_is_the_last_message_of_every_model_request import (  # noqa: E501
    REGENERATIONS, guarded_router)

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

PACKAGE = Path(__file__).resolve().parent.parent


def roles(messages) -> list:
    """The role of each message of a request, as sent or as built."""
    return [m.get("role") if isinstance(m, dict) else m.role.value
            for m in messages]


def one_system_message_first(messages) -> bool:
    found = roles(messages)
    return bool(found) and found[0] == "system" and found.count("system") == 1


def _case(name: str):
    return next(c for c in CASES if c.name == name)


@pytest.mark.parametrize("surface", ("console", "panel"))
@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_every_request_of_every_route_sends_one_system_message_first(
        case, surface, state):
    """The router's two builders on each surface: the freeform and tool
    requests with their groundings and guards, and the system-state request
    with the data read once and read again."""
    seen = (console if surface == "console" else panel)(case, state)
    assert seen.source == case.route, (seen.source, case.route)
    assert seen.requests, f"{case.name} on the {surface}: no request was sent"
    for body in seen.requests:
        assert one_system_message_first(body["messages"]), (
            f"{case.name} on the {surface}: the request's roles were "
            f"{roles(body['messages'])}")


def _cut_off(text: str) -> bytes:
    """A streamed answer the token cap ended (finish reason "length")."""
    chunks = [
        {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "length"}],
         "timings": {"prompt_n": 11, "predicted_n": 2}},
    ]
    return b"".join(b"data: " + json.dumps(c).encode() + b"\n\n"
                    for c in chunks) + b"data: [DONE]\n\n"


def test_the_tool_routes_retry_sends_one_system_message_first(state):
    """router.py _try_llm_tools: a text answer the cap cut off is asked for
    once more with more room, with the prompt of a turn that has no tools
    ahead of the turn's own messages (screen_messages, the list each screen's
    regeneration on that route is given as well)."""
    case = _case("tools_reference")
    capture = _Capture([
        (200, "text/event-stream", _cut_off("You can print to the printers")),
        (200, "text/event-stream", _sse(ANSWER))])
    try:
        router, _registry, _cache, _assemblies = _router(
            case, state / "retry", capture)
        result = router.route(case.question)
    finally:
        capture.close()
    requests = [json.loads(b) for b in capture.bodies]
    assert result.source == case.route, result.source
    assert len(requests) == 2, f"the retry was not sent: {len(requests)} sent"
    assert requests[0].get("tools") and not requests[1].get("tools"), (
        "the second request is not the toolless retry")
    assert requests[1]["max_tokens"] > requests[0]["max_tokens"], (
        "the second request is not the retry with more room")
    for body in requests:
        assert one_system_message_first(body["messages"]), roles(body["messages"])


def test_the_tool_synthesis_sends_one_system_message_first(state):
    """router.py _synthesize_tool_result: the request that asks the model to
    say a tool's answer in words. The instruction it hands the screen in the
    system role (screen_turn) is the screen's own and is never sent."""
    case = _case("freeform_reference")
    capture = _Capture([(200, "text/event-stream", _sse("lp0 is idle."))])
    try:
        router, _registry, _cache, _assemblies = _router(
            case, state / "synthesis", capture)
        router._synthesize_tool_result(case.question, "run_command",
                                       "printer lp0 is idle")
    finally:
        capture.close()
    requests = [json.loads(b) for b in capture.bodies]
    assert requests, "the synthesis sent no request"
    for body in requests:
        assert one_system_message_first(body["messages"]), roles(body["messages"])


@pytest.mark.parametrize("position,method,kwargs", REGENERATIONS,
                         ids=[r[1] for r in REGENERATIONS])
def test_each_regeneration_sends_one_system_message_first(
        position, method, kwargs, tmp_path):
    """Each screen's regeneration sends the turn's request with its corrective
    added in the user role."""
    router, messages, sent = guarded_router(tmp_path)
    assert getattr(router, method)(messages, **kwargs) is None
    assert len(sent) == 1, (position, len(sent))
    assert one_system_message_first(sent[0]), (position, roles(sent[0]))


#: Every place the package builds a system-role message, or asks the prompt
#: builder for one, by file and function, and what that message is for.
#: "request": sent to the model, and captured by the rows above (the prompt
#: builder is the first message of each). "literal": a request written as one
#: literal list, checked below. "screen": handed to a local screen as
#: instruction text, never sent. "display": a console pane entry, never sent.
#: "restored": a saved session's message, whose role is the one its file
#: names; the history it is restored into holds the person's and the
#: assistant's messages.
SITES = {
    ("intergen/router.py", "ConversationRouter._build_messages"): "request",
    ("intergen/router.py", "ConversationRouter._read_screenshot"): "request",
    ("intergen/router.py",
     "ConversationRouter._build_system_map_messages"): "request",
    ("intergen/router.py", "ConversationRouter._try_llm_tools"): "request",
    ("intergen/router.py",
     "ConversationRouter._answer_from_the_dispatch"): "request",
    ("intergen/router.py", "ConversationRouter.answer_without_a_tool"): "request",
    ("intergen/router.py",
     "ConversationRouter._regeneration_reply"): "request",
    ("intergen/router.py",
     "ConversationRouter._synthesize_tool_result"): "request",
    ("intergen/router.py", "ConversationRouter._screen_synthesis"): "request",
    ("intergen/router.py",
     "ConversationRouter._the_models_answer_about_someone"): "request",
    ("intergen/llm.py", "LLMRouter.build_system_messages"): "request",
    ("intergen/llm.py", "LLMRouter.transcribe_image"): "literal",
    ("intergen/tools/analyze_file.py", "AnalyzeFileTool._call_llm"): "literal",
    ("intergen/scanner/local_qwen.py", "LocalQwenScanner.scan"): "literal",
    ("intergen/scanner/cloud_scanner.py", "CloudScanner.scan"): "literal",
    ("intergen/llm.py",
     "LLMRouter._the_instruction_after_the_tool_exchange"): "screen",
    ("intergen/console/shell.py", "startup_messages"): "display",
    ("intergen/cli.py", "_glass_turn_page"): "display",
    ("intergen/session_manager.py",
     "SessionManager._dict_to_message"): "restored",
}

#: The one system-role message appended to a list already started: the tool
#: synthesis hands its instruction to the screen (llm.chat's screen_messages);
#: the request it sends is `messages`.
SCREEN_APPENDS = {("intergen/router.py",
                   "ConversationRouter._synthesize_tool_result", "screen_turn")}


def _system_role(node: ast.AST) -> bool:
    """A Message built with the system role or with a role read from data,
    or a dict literal whose role is "system"."""
    if isinstance(node, ast.Call) and getattr(
            node.func, "id", getattr(node.func, "attr", None)) in (
            "Message", "ContextMessage"):
        role = next((kw.value for kw in node.keywords if kw.arg == "role"),
                    node.args[0] if node.args else None)
        literal = (isinstance(role, ast.Attribute)
                   and isinstance(role.value, ast.Name)
                   and role.value.id == "MessageRole")
        return not literal or role.attr == "SYSTEM"
    if isinstance(node, ast.Dict):
        return any(isinstance(k, ast.Constant) and k.value == "role"
                   and isinstance(v, ast.Constant) and v.value == "system"
                   for k, v in zip(node.keys, node.values))
    return False


def _prompt_builder_call(node: ast.AST) -> bool:
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "build_system_messages")


def census() -> list[tuple[str, str, ast.AST, ast.AST]]:
    """(file, function, node, its parent) for every system-role message the
    package builds and every call of the prompt builder, tests excluded."""
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        if "tests" in path.relative_to(PACKAGE).parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parent = {child: node for node in ast.walk(tree)
                  for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not (_system_role(node) or _prompt_builder_call(node)):
                continue
            names, up = [], parent.get(node)
            while up is not None:
                if isinstance(up, (ast.FunctionDef, ast.AsyncFunctionDef,
                                   ast.ClassDef)):
                    names.append(up.name)
                up = parent.get(up)
            found.append((path.relative_to(PACKAGE.parent).as_posix(),
                          ".".join(reversed(names)) or "<module>",
                          node, parent.get(node)))
    return found


def test_the_census_names_every_place_a_system_message_is_built():
    found = {(path, function) for path, function, _n, _p in census()}
    assert found - set(SITES) == set(), (
        "a place that builds a system-role message, or asks the prompt "
        f"builder for one, is not in the table: {sorted(found - set(SITES))}")
    assert set(SITES) - found == set(), (
        f"the table names a place that no longer exists: "
        f"{sorted(set(SITES) - found)}")


def test_no_request_appends_a_system_message_to_a_list_it_has_started():
    """The mechanism of the class: a system-role message added after the
    request's first. The prompt builder's message leads any list it is
    joined to."""
    appended, behind = [], []
    for path, function, node, up in census():
        if SITES.get((path, function)) not in ("request", "literal"):
            continue
        if (isinstance(up, ast.Call) and isinstance(up.func, ast.Attribute)
                and up.func.attr in ("append", "insert", "extend")
                and node in up.args):
            target = ast.unparse(up.func.value)
            if (path, function, target) not in SCREEN_APPENDS:
                appended.append(f"{path}:{node.lineno} {function} "
                                f"{target}.{up.func.attr}()")
        if isinstance(up, ast.BinOp) and up.right is node:
            behind.append(f"{path}:{node.lineno} {function}")
    assert appended == [], f"a system-role message appended: {appended}"
    assert behind == [], f"the system prompt joined behind a list: {behind}"


@pytest.mark.parametrize("site", sorted(k for k, v in SITES.items()
                                        if v == "literal"),
                         ids=lambda s: s[1])
def test_each_literal_request_writes_one_system_message_first(site):
    lists = [up for path, function, node, up in census()
             if (path, function) == site and _system_role(node)]
    assert lists, f"{site}: no system-role message found"
    for up in lists:
        assert isinstance(up, ast.List), (site, type(up).__name__)
        assert [_system_role(e) for e in up.elts][:1] == [True], site
        assert sum(_system_role(e) for e in up.elts) == 1, site
