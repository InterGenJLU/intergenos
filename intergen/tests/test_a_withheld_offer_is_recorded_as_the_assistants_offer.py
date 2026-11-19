# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A withheld offer is recorded as the answer's offer, not the person's request.

THE DEFECT. An explain or teach answer offers to run its action only when the
registry would not refuse that action before any card: _offer_act asks the
registry's refusals before any card (ToolRegistry.refusal_before_review) of
the very call a yes dispatches, and an action it refuses is not offered. The
registry records that refusal, as it records every refusal before a card,
under the provenance of the call it was asked about, and that call is built
as the person's own. So the dispatch ledger said the person's direct request
had been denied, for an action the person never asked for, and the health
report's Audit log line counted it with the rest of its entries.

THE RULE PINNED HERE. The offer's check is recorded under the origin it has,
an action the answer offered and the person did not name (user_implied, the
provenance RFC's 3.2), and the Audit log line shows such refusals apart from
the rest of its entries. The call asked about is still the call a yes
dispatches, so the record's reason and the decision-path entry are the ones
the same call refused as the person's own carries. A create the person named
is recorded as their own request, as before. A call the floor holds because
it leaves the machine (_offer_the_held_call) is offered through the same
seam: when the registry refuses it before any card, nothing is staged, the
refusal is told in the registry's words, and it is recorded once, under the
same origin.

Driven through the router's offer seam and through whole turns, with the
real router, registry and tools and no model; the dispatch ledger is a
scratch file; the install's owning home is a scratch directory holding a
stand-in token, so no real secret is named or read; the assistant's /tmp is
private as under the daemon's unit; nothing is dispatched.
"""

from __future__ import annotations

import json
from unittest import mock

import pytest

from intergen import audit_log, dispatch_token, glass, tool_process
from intergen.health import HealthAggregator
from intergen.howto import HowtoCorpus
from intergen.router import ConversationRouter
from intergen.tests.test_truth_screens import _router

ASK = "how do I do that"
EXPLAIN = "how do i print the web token of intergen"


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """The install's owning home, the person's home and the dispatch ledger,
    all scratch; the assistant's /tmp private as under the daemon's unit."""
    home = tmp_path / "home"
    (home / ".config" / "intergen").mkdir(parents=True)
    (home / ".config" / "intergen" / "web-token").write_text("STAND-IN\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("INTERGEN_GLASS", raising=False)
    monkeypatch.setattr(dispatch_token, "_owning_home", lambda: home)
    monkeypatch.setattr(tool_process, "private_tmp_directories",
                        lambda: ("/tmp", "/var/tmp"))
    return home


def _turn_router():
    router = _router(locked=True)
    router._tools.execute = mock.Mock(
        side_effect=AssertionError("a call was dispatched"))
    return router


def _records() -> list[dict]:
    return list(audit_log.read_records(audit_log.default_log_path()))


def _offered(home, shape: str):
    """(command, tool, arguments) an answer would offer: refused as the
    install's web token, at the BLOCKED tier for a path the never-list
    keeps (whose words differ for the person's own ask), and for an act
    with no description."""
    token = home / ".config" / "intergen" / "web-token"
    return {
        "token-command": (f"cat {token}", "run_command", None),
        "token-read": (f"read {token}", "read_file", {"path": str(token)}),
        "never-list": ("touch /etc/passwd", "run_command", None),
        "no-description": ("ls /srv | grep x", "run_command", None),
    }[shape]


@pytest.mark.parametrize("shape", ["token-command", "token-read",
                                   "never-list", "no-description"])
def test_a_withheld_offer_is_recorded_as_the_answers_offer(home, shape):
    command, tool, arguments = _offered(home, shape)
    router = _turn_router()
    entries: list = []
    real_entry = glass.path_entry

    def recording_entry(*args, **kwargs):
        entries.append((args, kwargs))
        return real_entry(*args, **kwargs)

    with mock.patch.object(glass, "path_entry", recording_entry):
        line = router._stage_action_offer_or_handoff(command, tool, ASK,
                                                     arguments)
        withheld_entries = list(entries)
        # The same call refused as the person's own: what a yes dispatches.
        call, _ = ConversationRouter._staged_offer_call(command, tool,
                                                        arguments)
        del entries[:]
        refused = router._tools.refusal_before_review(
            call, ingress_tracker=router._conv.ingress_tracker,
            count_call=False)
    assert line == "" and router._conv.pending_action_offer is None, line
    assert refused is not None, call
    withheld, as_own = _records()
    assert (withheld["declared_provenance"],
            withheld["effective_provenance"]) == (
        "user_implied", "user_implied"), withheld
    assert (as_own["declared_provenance"],
            as_own["effective_provenance"]) == (
        "user_direct", "user_direct"), as_own
    assert (withheld["user_decision"], withheld["exit_code"]) == (
        "denied", 1), withheld

    def rest(record: dict) -> dict:
        return {key: value for key, value in record.items()
                if key not in ("timestamp", "declared_provenance",
                               "effective_provenance")}
    assert rest(withheld) == rest(as_own)
    assert withheld_entries and withheld_entries == entries, (
        withheld_entries, entries)


@pytest.mark.parametrize("residue", ["but keep everything on this machine", None])
@pytest.mark.parametrize("shape", ["token-command", "token-read",
                                   "never-list", "no-description"])
def test_a_held_call_the_registry_refuses_is_recorded_once_as_the_answers_offer(
        home, shape, residue):
    # The floor's held call, offered: held by a clause of the turn, or chosen
    # by the model (no residue). The registry refuses it before any card.
    from intergen.interfaces.provenance import Provenance
    from intergen.interfaces.types import ToolCall
    from intergen.tool_registry import gate_refusal_message
    command, tool, arguments = _offered(home, shape)
    router = _turn_router()
    held = ToolCall(name=tool,
                    arguments=dict(arguments) if arguments else {"command": command},
                    source_of_request=Provenance.USER_DIRECT)
    words = router._offer_the_held_call(held, command, residue)
    assert router._conv.pending_action_offer is None, words
    assert router._conv.pending_search_offer is None, words
    records = _records()
    assert len(records) == 1, records
    (record,) = records
    assert (record["declared_provenance"], record["effective_provenance"]) == (
        "user_implied", "user_implied"), record
    assert (record["user_decision"], record["exit_code"]) == ("denied", 1), record
    # Told in the registry's words for the call a yes would dispatch, decided
    # on that call as given.
    call, _ = ConversationRouter._staged_offer_call(command, tool, arguments)
    refused = router._tools.refusal_before_review(
        call, ingress_tracker=router._conv.ingress_tracker, count_call=False)
    assert refused is not None, call
    assert words == gate_refusal_message(
        call, refused, router._tools.get_tool(call.name)), words


def test_the_audit_line_shows_a_withheld_offer_apart(home, tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    token = home / ".config" / "intergen" / "web-token"
    (corpus / "case.json").write_text(json.dumps([{
        "id": "case-web-token", "domain": "case",
        "triggers": [EXPLAIN],
        "answer": "The web page's token is kept in your configuration.",
        "doc_source": "case",
        "action": {"command": f"cat {token}", "tool": "run_command"}}]))
    router = _turn_router()
    router._howto = HowtoCorpus(embedder=None, data_dir=corpus)
    created = router.route("create a file called notes.txt in /tmp")
    assert created.text.endswith("Nothing was staged."), created.text
    taught = router.route(EXPLAIN)
    assert "kept in your configuration" in taught.text, taught.text
    assert router._conv.pending_action_offer is None, taught.text
    records = _records()
    assert [(r["tool_name"], r["declared_provenance"], r["user_decision"])
            for r in records] == [
        ("write_file", "user_direct", "denied"),
        ("run_command", "user_implied", "denied")], records
    line = HealthAggregator()._check_audit_log()
    assert (line.status, line.summary) == (
        "green",
        "2 entries read from the dispatch ledger (1 of them a refused call "
        "the person did not ask for directly)"), line
    with open(audit_log.default_log_path(), "a", encoding="utf-8") as ledger:
        ledger.write("{not a record\n")
    line = HealthAggregator()._check_audit_log()
    assert (line.status, line.summary) == (
        "red",
        "2 entries read (1 of them a refused call the person did not ask "
        "for directly), 1 record unreadable"), line
