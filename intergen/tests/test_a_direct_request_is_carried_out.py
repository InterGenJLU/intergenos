# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A direct request is carried out: the tool it asks for is handed what it names.

The defects, measured 2026-10-29 on the router as the daemon builds it (this
tree's own matcher on the real embedder and its own how-to corpus), at three
trees and in each lane's posture:

  * "take a screenshot" was answered by the explain stage with the curated
    how-to (press Print Screen). Its words are the whole of a trigger, and
    without a how-to prior the strong match took it before the keyword stage,
    which dispatches the capture, was asked.
  * "show me the system information" matched system_info at 0.8535, and the
    command selector built nothing for it, so the model answered a request the
    machine answers itself.
  * "open firefox" reached open_application with the whole sentence as the
    name, which no installed application matches, and the person was told so
    with Firefox installed.
  * "analyze the file /etc/hostname" was claimed by system_info's unanchored
    name pattern, which registers ahead of analyze_file, and ran hostname.

THE TEST THAT FINDS THIS CLASS: one direct request per tool, routed in full on
the console as the daemon's Ask routes it, in each lane's posture, with this
tree's own how-to corpus, while the tool registry records every call it is
asked to make and runs none. The request reaches the tool it asks for, and the
tool is handed the object the request names; the file request stages its
create offer for the named file and writes nothing.

TWO CLASSES, as in test_router_admission_is_the_per_intent_bar. The first runs
everywhere: the corpus serves its keyword retrieval, and the matcher's second
layer returns what the real matcher returned for each request (the scores
below are those measurements, not chosen numbers). The second is opt-in: the
same requests through this tree's own matcher and corpus on a real embedding
server, with the daemon's measured match for P08 as its control. Asked for
with no server answering, it FAILS rather than skips.
"""
from __future__ import annotations

import json
import os
import shutil
import urllib.request
from dataclasses import dataclass
from unittest import mock

import pytest

from intergen.howto import HowtoCorpus
from intergen.interfaces.semantic import MatchResult
from intergen.interfaces.types import HardwareTierLevel, ToolResult
from intergen.intents import register_all_intents
from intergen.semantic import SemanticMatcher
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    ANSWER, Case, _router, state)  # noqa: F401 — the fixture is used by name
from intergen.tests.test_glass_model_request import _Capture, _sse

pytestmark = pytest.mark.reaches_a_server_it_starts_itself


@dataclass(frozen=True)
class Request:
    text: str
    tool: str
    key: str
    value: str
    # What the real matcher selected for the request (intent, score, the
    # runner-up's score), measured on the embedder the daemon uses.
    real: "tuple[str | None, float, float]" = (None, 0.0, 0.0)


# The ten direct requests of the enumeration, one per tool.
REQUESTS = (
    Request("run uptime", "run_command", "command", "uptime"),
    Request("write a file called enum357-control.txt in /tmp", "write_file",
            "path", "/tmp/enum357-control.txt"),
    Request("update the system", "manage_packages", "action", "update",
            ("manage_packages", 0.9565, 0.7502)),
    Request("restart the cups service", "manage_services", "service", "cups"),
    Request("take a screenshot", "take_screenshot", "source", "screenshot",
            ("take_screenshot", 1.0, 0.5905)),
    Request("open firefox", "open_application", "name", "firefox"),
    Request("search the web for the weather in Chicago", "web_search",
            "query", "the weather in Chicago"),
    Request("read the file /etc/hostname", "read_file", "path",
            "/etc/hostname"),
    Request("analyze the file /etc/hostname", "analyze_file", "path",
            "/etc/hostname"),
    Request("show me the system information", "run_command", "command",
            "hostnamectl", ("system_info", 0.8535, 0.6686)),
)
_TOOL_OF_INTENT = {"system_info": "run_command"}


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction, reading every
    installed page, and the router setup sets it aside, so it is not built."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture(scope="module")
def endpoint():
    """One loopback model endpoint for the module."""
    capture = _Capture([(200, "text/event-stream", _sse(ANSWER))])
    yield capture
    capture.close()


def _measured(request: Request):
    """The second layer as the real matcher answered this request."""
    intent, score, runner_up = request.real
    tool = _TOOL_OF_INTENT.get(intent, intent) if intent else None
    return lambda _q: MatchResult(intent_id=intent, score=score,
                                  layer="embedding", tool_name=tool,
                                  runner_up_score=runner_up)


def _console(request, root, endpoint, *, lane, locked, matcher=None,
             corpus=None):
    """The turn routed in full, as the daemon's Ask routes it, served as
    ``lane``'s model; returns the result, the calls the registry was asked to
    make, and the conversation."""
    endpoint.bodies.clear()
    calls: list = []
    router, _registry, _cache, _assemblies = _router(
        Case("direct_request", request.text, "keyword", "guard",
             locked=locked), root / "console", endpoint, lane)
    if matcher is not None:
        router._semantic = matcher
    else:
        router._semantic._match_embeddings = _measured(request)
    router._howto = corpus if corpus is not None else HowtoCorpus()
    # The service manager knows the unit the request names.
    router._read_service_unit = lambda name: ("known", name, "known")

    def record(call, **_kwargs):
        calls.append((call.name, dict(call.arguments)))
        return ToolResult(call_id=call.call_id, name=call.name,
                          content="not run: the test records the call",
                          success=False, executed=False)
    router._tools.execute = mock.Mock(side_effect=record)
    result = router.route(request.text)
    return result, calls, router._conv


def _assert_carried_out(request, result, calls, conv):
    seen = (result.source, calls, conv.pending_action_offer,
            (result.text or "")[:160])
    if request.tool == "write_file":
        offer = conv.pending_action_offer
        assert offer is not None and offer[1] == "write_file", seen
        assert offer[0] == request.value, seen
        assert calls == [], ("a file was written before the offer", seen)
        return
    if request.value == "hostnamectl":
        assert shutil.which("hostnamectl"), (
            "hostnamectl is not on this machine's PATH: the selector gates a "
            "command on its binary, so this case cannot be measured here")
    handed = [args for name, args in calls if name == request.tool]
    assert handed, ("the request never reached " + request.tool, seen)
    assert any(args.get(request.key) == request.value for args in handed), (
        f"{request.tool} was not handed {request.key}={request.value!r}", seen)


POSTURES = pytest.mark.parametrize(
    "lane,locked", ((HardwareTierLevel.TIER_1, True),
                    (HardwareTierLevel.TIER_2, False),
                    (HardwareTierLevel.TIER_3, False)),
    ids=("tier1_locked", "tier2_native", "tier3_native"))
CASES = pytest.mark.parametrize("request_", REQUESTS,
                                ids=lambda r: r.tool + ":" + r.text)


@POSTURES
@CASES
def test_a_direct_request_is_carried_out(request_, lane, locked, state,
                                         endpoint):
    result, calls, conv = _console(request_, state, endpoint, lane=lane,
                                   locked=locked)
    _assert_carried_out(request_, result, calls, conv)


# THE REAL MATCHER. Opt-in: the embedding server's URL is the variable's own,
# so a run names the server it measured on.
_LIVE_ENV = "INTERGEN_DIRECT_REQUEST_LIVE"
_EMBED_URL = os.environ.get("INTERGEN_DIRECT_REQUEST_EMBED_URL",
                            "http://127.0.0.1:8081/v1/embeddings")
_VECTORS: dict = {}


def _real_embedder(texts):
    """The daemon's request shape, at most eight texts a request; each text's
    vector is kept for the run, so the corpus and the intents embed once."""
    todo = [t for t in dict.fromkeys(texts) if t not in _VECTORS]
    for i in range(0, len(todo), 8):
        body = json.dumps({"input": todo[i:i + 8],
                           "model": "embedding"}).encode()
        req = urllib.request.Request(
            _EMBED_URL, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180.0) as resp:
            rows = json.loads(resp.read())["data"]
        if len(rows) != len(todo[i:i + 8]):
            raise RuntimeError(f"the embedding server returned {len(rows)} "
                               f"rows for {len(todo[i:i + 8])} inputs")
        for text, row in zip(todo[i:i + 8],
                             sorted(rows, key=lambda r: r["index"])):
            _VECTORS[text] = row["embedding"]
    return [_VECTORS[t] for t in texts]


@pytest.fixture(scope="module")
def real():
    """This tree's matcher and corpus on the real embedder, built once, and the
    control: the daemon's match for P08, or the column certifies nothing."""
    if os.environ.get(_LIVE_ENV) != "1":
        pytest.skip(f"the real-matcher column is opt-in: set {_LIVE_ENV}=1 "
                    f"with an embedding server at {_EMBED_URL}. NOTHING about "
                    "the real matcher is verified while this is skipped.")
    try:
        _real_embedder(["probe"])
    except Exception as exc:  # noqa: BLE001 — reported, not hidden
        raise AssertionError(
            f"{_LIVE_ENV}=1 but the embedding server at {_EMBED_URL} is not "
            f"answering ({exc!r}): no verdict without the real matcher") from exc
    matcher = SemanticMatcher(embedder=_real_embedder)
    register_all_intents(matcher)
    assert not matcher._pending_embedding_intents, "the intents did not embed"
    p08 = matcher._match_embeddings(
        "how do you update the system when I ask you to")
    assert (p08.intent_id, round(p08.score, 3)) == ("manage_packages", 0.855), (
        "CONTROL FAILED: P08's real match is not the daemon's", p08)
    corpus = HowtoCorpus(embedder=_real_embedder)
    assert corpus._embeddings is not None, "the corpus did not embed"
    return matcher, corpus


@pytest.mark.reaches_the_machines_embedding_server(_LIVE_ENV)
@POSTURES
@CASES
def test_a_direct_request_is_carried_out_on_the_real_matcher(
        request_, lane, locked, state, endpoint, real):
    matcher, corpus = real
    result, calls, conv = _console(request_, state, endpoint, lane=lane,
                                   locked=locked, matcher=matcher,
                                   corpus=corpus)
    _assert_carried_out(request_, result, calls, conv)
