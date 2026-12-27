# SPDX-License-Identifier: GPL-3.0-or-later
"""A card may not describe just the first line of the requested file name."""

from itertools import product

import pytest

from intergen.interfaces.types import ToolCall
from intergen.tests.test_a_held_command_runs_as_root_only_when_its_act_needs_root import (
    ConversationTrustState, Provenance, _Recorders, _tracker,
)
from intergen.tests.test_requested_changes import machine
from intergen.tools.write_file import WriteFileTool


@pytest.mark.parametrize("text", [
    "write hello to ~/a\nCommand: /usr/bin/true.txt",
    'write hello to "~/notes/a\nb.txt"',
    "please write hello to ~/a\tb", "create ~/a\nb with hello",
    "write hello to ~/a\x07b", "write hello to ~/a\u2028b",
])
def test_refuse_the_whole_request(machine, text):
    machine._fresh("")
    reply = machine.router.route(text)
    assert "file name" in reply.text and "line break" in reply.text
    assert not machine.calls and not machine.model_calls["n"]
    assert not reply.tool_calls


def test_never_review_a_shortened_target(monkeypatch):
    rec = _Recorders(monkeypatch, "deny")
    call = ToolCall(name="write_file", arguments={"path": "~/a\nb", "content": "hello"},
                    call_id="c", source_of_request=Provenance.USER_DIRECT)
    result = rec.registry.execute(call, ingress_tracker=_tracker(False),
                                  trust_state=ConversationTrustState(),
                                  review_callback=lambda c, decision: pytest.fail("card shown"))
    assert not result.executed and result.outcome == "invalid_arguments"
    assert "line break" in result.content and not rec.ran and not rec.privileged


def test_control_characters_in_names_and_in_contents_are_different():
    tool = WriteFileTool()
    controls = [*range(32), *range(127, 160), 0x2028, 0x2029]
    for root, point in product(("~/", "~/notes/", "/tmp/", "/var/tmp/"), controls):
        path = root + "a" + chr(point) + "b"
        assert tool.validate_arguments({"path": path, "content": "hello"})
        assert not tool.validate_arguments({"path": root + "a b", "content": path})


def test_explicit_multiline_content_still_has_its_whole_target(machine):
    machine._fresh("")
    machine.router.route("write the following to ~/a:\nhello\nworld")
    assert machine.calls == [["write_file", {"path": "~/a", "content": "hello\nworld"}]]
