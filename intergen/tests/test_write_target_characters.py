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
    "add milk to ~/li\rst.txt", "write to ~/a.txt\n~/.bashrc with the text hello",
    "save hello to ~/a\nb.txt", "write hello to ~/a.txt\n/etc/passwd",
    "add milk to ~/a\rb", "write hello to ~/a.txt\r\n~/other",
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


@pytest.mark.parametrize("request_text,path,content,options", [
    ("Save this to ~/Documents/notes.txt:\nBuy milk\nCall Bob", "~/Documents/notes.txt", "Buy milk\nCall Bob", {}),
    ("save this to ~/notes.txt\nBuy milk\nCall Bob", "~/notes.txt", "Buy milk\nCall Bob", {}),
    ("Put this in ~/list.txt:\n- eggs\n- bread", "~/list.txt", "- eggs\n- bread", {}),
    ("Add these to ~/list.txt:\nmilk\nbutter", "~/list.txt", "milk\nbutter", {"append": True}),
    ("write to ~/a.txt with the text:\nDear Ann,\nsee you soon", "~/a.txt", "Dear Ann,\nsee you soon", {}),
    ("create a file ~/poem.txt with this:\nRoses\nViolets", "~/poem.txt", "Roses\nViolets", {"create_only": True}),
    ("save this to ~/notes.txt:\nLine one\nThanks!", "~/notes.txt", "Line one\nThanks!", {}),
    ("save this to ~/notes.txt:\nFirst\n~/list.txt", "~/notes.txt", "First\n~/list.txt", {}),
    ("save this to ~/memo.txt:\r\nOne\r\nTwo", "~/memo.txt", "One\r\nTwo", {}),
])
def test_body_on_the_following_lines(machine, request_text, path, content, options):
    machine._fresh("")
    reply = machine.router.route(request_text, decide_only=True)
    assert reply.source == "keyword" and not machine.model_calls["n"]
    assert [(c.name, c.arguments) for c in reply.tool_calls] == [
        ("write_file", {"path": path, "content": content, **options})]


@pytest.mark.parametrize("tail", ["and then show it to me", "Thanks!", "Also check the time.", "Buy milk", "- eggs"])
def test_a_sentence_or_list_does_not_extend_the_name(tail):
    from intergen.router import _unshowable_write_target
    assert _unshowable_write_target("write hello to ~/a.txt\n" + tail) is None
