# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A call that names one of the assistant's own credential files is refused as
that, whatever else the call carries.

The registry refuses a call before any card for several reasons: a tool there
is none of, arguments the tool itself refuses, the safety tier's block, a call
no card can describe (a shell construct, an unbalanced quote, a write's relative
path), a web search the person did not ask for. A call that ALSO named a
credential file or the panel token was refused by whichever of those came
first, so the record carried the lesser refusal (shell_refused,
invalid_arguments, blocked) and the person was told its reason. The credential
screen now comes before every one of them: such a call is recorded and told as
the credential refusal, under the provenance the gate gives, with no card and
nothing of the call named. A command that also carries a shell construct is told
that too, after the credential refusal, so the person loses nothing they need.

Each screen's own form, and a call that names a credential file and nothing
else, keep the refusals they had.

Every call goes through the REAL registry with the refusal test's helpers: no
process starts, no connect, the audit writer and the token minter stood in, and
every review is answered deny, so a card that was raised would show as denied.
"""
from __future__ import annotations

from unittest import mock

import pytest

from intergen import tool_registry as reg_mod
from intergen.tests.test_a_refusal_never_hands_over_the_refused_call import (
    D, KEY, OFFER, TOKEN, _keyword, _panel, _registry)

CREDENTIAL = "It names one of the assistant's own credential files"
SHELL = "shell constructs can't be used here"
REFUSED = "Tool call refused: the arguments name "
SECRETS = (TOKEN, KEY, "web-token", "dispatch-key")

# The two readings of each call: the person's own ask, and the same call once a
# page was read in the conversation (the gate reads it as user_implied).
READINGS = pytest.mark.parametrize("page_read,provenance", [
    (False, "user_direct"), (True, "user_implied")], ids=["own ask", "after a page"])

# (the refusal that took the call first before this change, tool, arguments)
COMBINED = [
    ("an unknown tool", "no_such_tool", {"path": TOKEN}),
    ("the tool's own validation", "manage_packages",
     {"action": "add", "package": TOKEN}),
    ("the tool's own validation", "write_file", {"path": KEY}),
    ("the safety tier's block", "run_command", {"command": f"rm -rf / {TOKEN}"}),
    ("the never-list's block", "write_file", {"path": TOKEN, "content": "x"}),
    ("a shell construct", "run_command",
     {"command": f"cp {TOKEN} /tmp/t && cat /tmp/t"}),
    ("a shell construct", "run_command", {"command": f"cat {KEY} | head -1"}),
    ("an unbalanced quote", "run_command",
     {"command": f"cat {TOKEN} 'unbalanced"}),
    ("a write's relative path", "write_file",
     {"path": "notes.txt", "content": TOKEN}),
    ("a create-only write onto a file that is there", "write_file",
     {"path": TOKEN, "content": "x", "create_only": True}),
    ("the service tool's own refusal", "manage_services",
     {"action": "daemon-reload", "service": TOKEN}),
    ("a web search the person did not ask for", "web_search", {"query": TOKEN}),
]


def _told_nothing_of_the_call(text):
    for secret in SECRETS:
        assert secret not in text, text
    assert OFFER.search(text) is None, text


def _is_the_credential_refusal(tool, arguments, page_read, provenance):
    _r, _c, result = _registry(tool, arguments, D, "deny", page_read=page_read)
    assert result.outcome == "secret_refused", result
    assert not result.executed and not result.success and not result.blocked
    assert result.effective_provenance == provenance
    assert str(result.content).startswith(REFUSED), result.content
    for text in (_panel(tool, arguments, D, "deny", page_read=page_read),
                 _keyword(tool, arguments, D, "deny", page_read=page_read)):
        assert CREDENTIAL in text, text
        _told_nothing_of_the_call(text)
    return result


@READINGS
@pytest.mark.parametrize("first,tool,arguments", COMBINED,
                         ids=[f"{c[0]}: {c[1]}" for c in COMBINED])
def test_a_call_naming_a_credential_file_is_refused_as_that(
        first, tool, arguments, page_read, provenance):
    _is_the_credential_refusal(tool, arguments, page_read, provenance)


@READINGS
@pytest.mark.parametrize("command", [f"cp {TOKEN} /tmp/t && cat /tmp/t",
                                     f"cat {KEY} | head -1"],
                         ids=["&&", "|"])
def test_a_shell_construct_beside_it_is_named_after_the_credential_refusal(
        command, page_read, provenance):
    arguments = {"command": command}
    _is_the_credential_refusal("run_command", arguments, page_read, provenance)
    for text in (_panel("run_command", arguments, D, "deny", page_read=page_read),
                 _keyword("run_command", arguments, D, "deny",
                          page_read=page_read)):
        assert SHELL in text, text
        assert text.index(CREDENTIAL) < text.index(SHELL), text
        assert "one plain command at a time" in text, text


@READINGS
def test_a_description_that_cannot_be_computed_is_never_asked_first(
        page_read, provenance):
    """A call naming the token is refused as that before its act is described:
    a description that fails closed (gate_rejected) never takes it, and the
    line the person reads is computed without describing the call."""
    with mock.patch.object(reg_mod, "describe_call",
                           side_effect=RuntimeError("not described")):
        _is_the_credential_refusal("run_command", {"command": f"cat {TOKEN}"},
                                   page_read, provenance)


# ── the controls: each screen's own form, and the credential form alone ─────

@READINGS
@pytest.mark.parametrize("tool,arguments,outcome", [
    ("no_such_tool", {"command": "systemctl restart sshd"}, "unknown_tool"),
    ("manage_packages", {"action": "add", "package": "htop"},
     "invalid_arguments"),
    ("run_command", {"command": "rm -rf /"}, "blocked"),
    ("run_command", {"command": "cp ~/notes.txt /tmp/t && cat /tmp/t"},
     "shell_refused"),
    ("run_command", {"command": "cat 'unbalanced"}, "invalid_arguments"),
    ("run_command", {"command": "cat /tmp/a-note"}, "private_tmp"),
    ("write_file", {"path": "notes.txt", "content": "x"}, "invalid_arguments"),
    ("web_search", {"query": "weather in Dallas"}, reg_mod.SEARCH_NOT_ASKED),
], ids=["unknown tool", "validation", "blocked", "shell construct",
        "unbalanced quote", "private /tmp", "relative write", "search not asked"])
def test_each_screens_own_form_keeps_its_own_refusal(tool, arguments, outcome,
                                                      page_read, provenance):
    _r, _c, result = _registry(tool, arguments, D, "deny", page_read=page_read)
    assert result.outcome == outcome, result
    assert not result.executed and not result.success
    assert result.effective_provenance == provenance
    assert CREDENTIAL not in _panel(tool, arguments, D, "deny",
                                    page_read=page_read)


@READINGS
@pytest.mark.parametrize("command", [f"cat {TOKEN}", f"cat {KEY}"],
                         ids=["the panel token", "the dispatch key"])
def test_the_credential_form_alone_keeps_its_refusal(command, page_read,
                                                     provenance):
    arguments = {"command": command}
    _is_the_credential_refusal("run_command", arguments, page_read, provenance)
    assert SHELL not in _panel("run_command", arguments, D, "deny",
                               page_read=page_read)
