# SPDX-License-Identifier: GPL-3.0-or-later
"""Only a question missing its subject borrows one from the previous request."""

from itertools import product
from unittest.mock import patch

import pytest

from intergen import reading_subject
from intergen.interfaces.types import Message, MessageRole, ToolResult
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


def _request(first, reply):
    pair = [Message(role=MessageRole.USER, content=first),
            Message(role=MessageRole.ASSISTANT, content="Unrelated words: install example.")]
    return reading_subject.resolve(reply, pair, ())


SUBJECTS = ("secure boot", "bluetooth", "wifi", "the firewall", "night light",
            "screen sharing", "location services", "automatic suspend", "airplane mode", "dark mode")


def test_only_the_missing_subject_is_supplied():
    for noun, (second, pattern) in product(SUBJECTS, (
            ("do I have it on", "is {} on?"),
            ("is that enabled?", "is {} enabled?"),
            ("how do I turn it off?", "how do I turn {} off?"),
            ("how can I change that?", "how can I change {}?"),
            ("how do I enable it", "how do I enable {}?"),
            ("is that one disabled?", "is {} disabled?"))):
        assert _request("what is " + noun, second).request == pattern.format(noun).lower()


def test_a_new_subject_an_answer_or_a_correction_keeps_its_words():
    for noun, text in product(SUBJECTS, (
            "yes", "no", "thanks", "no, I meant the printer", "is my microphone on?",
            "how do I turn off my phone?", "do it and install git", "is it on my other computer?")):
        assert _request("what is " + noun, text) == reading_subject.Resolution()


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("first, second, expected", [
    ("how much space do i have left", "what's taking the most", "Disk usage reading."),
    ("what's my computer's name", "how do i change it", "hostnamectl"),
    ("how do i connect to wifi", "what if i forgot the password", "Share Network"),
    ("what is secure boot", "do i have it on", "Secure Boot is on"),
    ("how do i install blender", "and how do i open it", "how do i open blender?"),
])
def test_the_reader_or_manual_sees_the_whole_question(locked, first, second, expected):
    router = router_without_a_model(locked=locked)
    conv = router.new_conversation()
    with this_machine(router, route=True), patch(
            "intergen.class_routes.disks._takes", return_value="Disk usage reading."), patch.object(
            router, "_wiki_grounding", wraps=router._wiki_grounding) as wiki, patch.object(
            router._tools, "execute", side_effect=lambda call, **kw: ToolResult(
                call_id=call.call_id, name=call.name, content="No reading", success=False)) as tool:
        the_model_drafts(router, "A test reply.", locked=locked)
        answer = router.route(first, conversation=conv)
        router._append_history(first, answer.text, state=conv)
        wiki.reset_mock()
        tool.reset_mock()
        the_model_drafts(router, "A test reply.", locked=locked)
        result = router.route(second, conversation=conv)
        router._append_history(second, result.text, state=conv)
    assert conv.history[-2].content == second
    tool.assert_not_called()
    if result.used_llm:
        assert expected in [c.args[0] for c in wiki.call_args_list]
    else:
        assert expected in result.text


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("questions, whole, answer", [
    (("How do I turn on file sharing so my other computer can see this one?",
      "How do I pick which single folder gets shared?"),
     "how do i choose a single folder for file sharing?", "Samba"),
    (("How do I turn on media sharing so my TV can play files from here?",
      "How do I choose which folder gets shared to the TV?"),
     "how do i share files from a folder with my tv?", "media server"),
    (("How do I set up the firewall on a new install?",
      "Which things should I actually allow through?",
      "How do I check that it's actually turned on?"),
     "how do i check if the firewall is on?", "is-active nftables.service"),
])
def test_a_question_about_part_of_a_setting(locked, questions, whole, answer):
    router = router_without_a_model(locked=locked)
    conv = router.new_conversation()
    with this_machine(router, route=True), patch.object(
            router, "_classify_query_type", wraps=router._classify_query_type) as classify, patch.object(
            router._tools, "execute", side_effect=AssertionError("unexpected tool")) as execute, patch.object(
            router, "_wiki_grounding", wraps=router._wiki_grounding) as wiki:
        for index, text in enumerate(questions):
            classify.reset_mock()
            wiki.reset_mock()
            the_model_drafts(router, "A test reply.", locked=locked)
            result = router.route(text, conversation=conv)
            router._append_history(text, result.text, state=conv)
            if index == 1 and len(questions) == 3:
                assert classify.call_args_list[0].args[0] == "which things should i actually allow through the firewall?"
                guide = next(entry for entry in router._howto._entries if entry.id == "igos-firewall-purpose")
                assert result.source == "explain" and guide.answer in result.text
                assert not result.used_llm
                wiki.assert_not_called()
        assert classify.call_args_list[0].args[0] == whole
        execute.assert_not_called()
    assert answer in result.text
    assert [m.content for m in conv.history[::2]] == list(questions)


def test_a_part_belongs_only_to_its_own_subject():
    for first, reply in [
            ("what is bluetooth", "what if I forgot the password?"),
            ("how do I turn on file sharing?", "how do I choose which folder gets shared to the TV?"),
            ("what is the firewall?", "how do I check that my camera is on?"),
            ("what is secure boot or bluetooth?", "is it on?"),
            ("what is wifi?", "how do I turn it on without the internet?"),
            ("which things should I allow through?", "how do I check that it's turned on?")]:
        assert _request(first, reply) == reading_subject.Resolution()


def test_an_omitted_exchange_breaks_the_chain():
    router = router_without_a_model(locked=True)
    router._append_history("How do I set up the firewall?", "First answer.")
    router._append_history("Another question", "Another answer.")
    router._append_history("What should I let through?", "Last answer.")
    history = router._conv.history
    filtered = history[:2] + history[-2:]
    text = "How do I check if it's on?"
    with this_machine(router, route=True), patch.object(
            router, "_the_talk", return_value=filtered), patch.object(
            router, "_classify_query_type", wraps=router._classify_query_type) as classify:
        the_model_drafts(router, "A test reply.", locked=True)
        router.route(text, decide_only=True)
    assert classify.call_args_list[0].args[0] == text
