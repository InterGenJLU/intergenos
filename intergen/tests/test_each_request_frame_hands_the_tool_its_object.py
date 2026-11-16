# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Request frames reach the registered carrier with the named object intact."""
import pytest

from intergen.tests.test_the_keyword_builders_hand_each_tool_its_object import (
    _no_wiki_index, stage,
)

ROWS = (
    ('read /tmp/meeting-notes.txt', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('could you please read /tmp/meeting-notes.txt for me?', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('What do the meeting notes at /tmp/meeting-notes.txt say?', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ("I'd like you to read /tmp/meeting-notes.txt.", 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('Can you summarize the install notes in /tmp/install-notes.txt for me?', 'read_file', {'path': '/tmp/install-notes.txt'}),
    ('write hello to /tmp/notes.txt', 'write_file', {'path': '/tmp/notes.txt', 'content': 'hello'}),
    ('could you please write hello to /tmp/notes.txt for me?', 'write_file', {'path': '/tmp/notes.txt', 'content': 'hello'}),
    ('can you put hello in /tmp/notes.txt?', 'write_file', {'path': '/tmp/notes.txt', 'content': 'hello'}),
    ("I'd like you to write hello to /tmp/notes.txt.", 'write_file', {'path': '/tmp/notes.txt', 'content': 'hello'}),
    ('put this summary in /tmp/notes.txt: hello', 'write_file', {'path': '/tmp/notes.txt', 'content': 'hello'}),
    ('run uname -r', 'run_command', {'command': 'uname -r'}),
    ('could you please run uname -r for me?', 'run_command', {'command': 'uname -r'}),
    ('what does uname -r print on this machine?', 'run_command', {'command': 'uname -r'}),
    ("I'd like you to run uname -r.", 'run_command', {'command': 'uname -r'}),
    ('summarize the output of uname -r on this machine', 'run_command', {'command': 'uname -r'}),
    ('install htop', 'manage_packages', {'action': 'install', 'package': 'htop'}),
    ('could you please install htop for me?', 'manage_packages', {'action': 'install', 'package': 'htop'}),
    ('can you install htop?', 'manage_packages', {'action': 'install', 'package': 'htop'}),
    ("I'd like you to install htop.", 'manage_packages', {'action': 'install', 'package': 'htop'}),
    ('summarize the package details for htop', 'manage_packages', {'action': 'info', 'package': 'htop'}),
    ('restart cups', 'manage_services', {'action': 'restart', 'service': 'cups'}),
    ('could you please restart cups for me?', 'manage_services', {'action': 'restart', 'service': 'cups'}),
    ('can you restart cups?', 'manage_services', {'action': 'restart', 'service': 'cups'}),
    ("I'd like you to restart cups.", 'manage_services', {'action': 'restart', 'service': 'cups'}),
    ('describe the current status of cups', 'manage_services', {'action': 'status', 'service': 'cups'}),
    ('open firefox', 'open_application', {'name': 'firefox'}),
    ('could you please open firefox for me?', 'open_application', {'name': 'firefox'}),
    ('can you open firefox?', 'open_application', {'name': 'firefox'}),
    ("I'd like you to open firefox.", 'open_application', {'name': 'firefox'}),
    ('open firefox so I can read the summary', 'open_application', {'name': 'firefox'}),
    ('take a screenshot', 'take_screenshot', {'source': 'screenshot'}),
    ('could you please take a screenshot for me?', 'take_screenshot', {'source': 'screenshot'}),
    ('can you take a screenshot?', 'take_screenshot', {'source': 'screenshot'}),
    ("I'd like you to take a screenshot.", 'take_screenshot', {'source': 'screenshot'}),
    ('capture the screen so I can describe it', 'take_screenshot', {'source': 'screenshot'}),
    ('search the web for InterGenOS release notes', 'web_search', {'query': 'InterGenOS release notes'}),
    ('could you please search the web for InterGenOS release notes for me?', 'web_search', {'query': 'InterGenOS release notes'}),
    ('can you search the web for InterGenOS release notes?', 'web_search', {'query': 'InterGenOS release notes'}),
    ("I'd like you to search the web for InterGenOS release notes.", 'web_search', {'query': 'InterGenOS release notes'}),
    ('find the InterGenOS release notes online and summarize them', 'web_search', {'query': 'InterGenOS release notes'}),
    ('analyze /tmp/report.pdf', 'analyze_file', {'path': '/tmp/report.pdf'}),
    ('could you please analyze /tmp/report.pdf for me?', 'analyze_file', {'path': '/tmp/report.pdf'}),
    ('what does the report in /tmp/report.pdf say?', 'analyze_file', {'path': '/tmp/report.pdf'}),
    ("I'd like you to analyze /tmp/report.pdf.", 'analyze_file', {'path': '/tmp/report.pdf'}),
    ('summarize /tmp/report.pdf', 'analyze_file', {'path': '/tmp/report.pdf'}),
    ('check disk space', 'run_command', {'command': 'df -h'}),
    ('could you please check disk space for me?', 'run_command', {'command': 'df -h'}),
    ('how much disk space is free?', 'run_command', {'command': 'df -h'}),
    ("I'd like you to check disk space.", 'run_command', {'command': 'df -h'}),
    ('summarize the disk usage on this machine', 'run_command', {'command': 'df -h'}),
    ('show /tmp/meeting-notes.txt', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('cat /tmp/meeting-notes.txt', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('display /tmp/meeting-notes.txt', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('print /tmp/meeting-notes.txt', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('view /tmp/meeting-notes.txt', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ("what's in /tmp/meeting-notes.txt?", 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('tell me what is in /tmp/meeting-notes.txt', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('can you read /tmp/meeting-notes.txt?', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('can you show /tmp/meeting-notes.txt?', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
    ('can you read or show /tmp/meeting-notes.txt?', 'read_file', {'path': '/tmp/meeting-notes.txt'}),
 )


@pytest.mark.parametrize("text,tool,arguments", ROWS)
def test_each_request_frame_hands_the_tool_its_object(stage, text, tool, arguments):
    router, calls, _launcher = stage
    router._turn_typed_text = text  # the turn's text as typed, as a routed turn holds it
    router._try_keyword_match(text)
    assert calls == [(tool, arguments)], (text, calls)


@pytest.mark.parametrize("text", [
    "can you take a screenshot?",
    "could you please take a screenshot for me?",
    "could you stop the sshd service?",
])
def test_a_concrete_request_is_not_answered_as_a_capability(stage, text):
    router, calls, _launcher = stage
    assert router._try_tool_capability_question(text, 0) is None
    assert not calls


@pytest.mark.parametrize("text", [
    "can you read files?", "can you open an app?",
    "can you start and stop services?", "can you take screenshots?",
    "can you take a screenshot without asking?",
])
def test_an_abstract_or_qualified_question_keeps_its_capability_answer(stage, text):
    router, calls, _launcher = stage
    assert router._try_tool_capability_question(text, 0) is not None
    assert not calls


@pytest.mark.parametrize("text", [
    "how do I read /tmp/meeting-notes.txt?",
    "why would you run uname -r?",
    "I would not like you to restart cups",
    "don't take a screenshot",
    "tell me how to install htop",
    "what does rm -rf /tmp/example do?",
    "what would uname -r print on another machine?",
])
def test_a_question_or_negation_is_not_a_new_keyword_request(stage, text):
    router, calls, _launcher = stage
    assert router._semantic._match_keywords(text).intent_id is None
    assert not calls


@pytest.mark.parametrize("text,tool,arguments", [
    ("can you run ls -la?", "run_command", {"command": "ls -la"}),
    ("run ls -la?", "run_command", {"command": "ls -la?"}),
    ("run printf 'hello?'", "run_command", {"command": "printf 'hello?'"}),
    ("I'd like you to write 'please for me?' to /tmp/literal.txt.",
     "write_file", {"path": "/tmp/literal.txt", "content": "please for me?"}),
])
def test_the_frame_preserves_literal_arguments(stage, text, tool, arguments):
    router, calls, _launcher = stage
    router._turn_typed_text = text  # the turn's text as typed, as a routed turn holds it
    router._try_keyword_match(text)
    assert calls == [(tool, arguments)]


@pytest.mark.parametrize("text,tool,arguments", [
    ("what does /tmp/notes.txt say?", "read_file", {"path": "/tmp/notes.txt"}),
    ('what does the report in "/tmp/annual report.pdf" say?', "analyze_file",
     {"path": "/tmp/annual report.pdf"}),
    ('what do the notes at "/tmp/meeting notes.txt" say?', "read_file",
     {"path": "/tmp/meeting notes.txt"}),
    ("what does /tmp/notes/.. say?", "read_file", {"path": "/tmp/notes/.."}),
    ("can you read /tmp/notes/..?", "read_file", {"path": "/tmp/notes/.."}),
    ("can you read /tmp/notes/.?", "read_file", {"path": "/tmp/notes/."}),
    ("what are the contents of /tmp/notes.txt?", "read_file",
     {"path": "/tmp/notes.txt"}),
    ("what's wrong with /tmp/settings.conf?", "analyze_file",
     {"path": "/tmp/settings.conf"}),
    ("open /tmp/notes.txt and show me what it says", "read_file",
     {"path": "/tmp/notes.txt"}),
    ("what does uname -r print?", "run_command", {"command": "uname -r"}),
    ("read /tmp/notes.txt and tell me the title", "read_file",
     {"path": "/tmp/notes.txt"}),
])
def test_the_file_and_output_question_forms_keep_their_carrier(stage, text, tool,
                                                              arguments):
    router, calls, _launcher = stage
    router._turn_typed_text = text  # the turn's text as typed, as a routed turn holds it
    router._try_keyword_match(text)
    assert calls == [(tool, arguments)]


def test_the_summary_request_keeps_its_task_for_synthesis(stage):
    # Every delivered model answer passes the screens: the keyword route's
    # synthesis over a tool's output meets the one screen sequence, asked with the
    # prompt of a turn that offers no tools. The stage has no model, so its
    # stand-in gives the screens that prompt. The summary request keeps its task
    # for the synthesis, and the synthesis is what the screens read.
    from types import SimpleNamespace
    from intergen.interfaces.types import Message, MessageRole, ToolResult
    router, calls, _launcher = stage
    received, prompts, screened = [], [], []
    text = "Can you summarize the install notes in /tmp/install-notes.txt for me?"
    router._tools.execute = lambda call, **kw: ToolResult(
        call_id=call.call_id, name=call.name, success=True, content="The notes.")
    router._template_synthesis = lambda *a, **kw: None
    router._synthesize_tool_result = lambda question, *a, **kw: (
        received.append(question) or "A summary.")

    def build_system_messages(**kwargs):
        prompts.append(kwargs)
        return [Message(role=MessageRole.SYSTEM, content="The turn's system prompt.")]
    router._llm = SimpleNamespace(build_system_messages=build_system_messages)
    screen = router._screen_model_answer

    def recording_screen(draft, messages, **kwargs):
        screened.append((draft, [m.content for m in messages]))
        return screen(draft, messages, **kwargs)
    router._screen_model_answer = recording_screen
    normalized = router._semantic._normalize_input(text)
    router._turn_typed_text = text  # the turn's text as typed, as a routed turn holds it
    router._try_keyword_match(normalized)
    assert len(received) == 1
    assert "summarize the install notes" in received[0]
    assert [p.get("with_tools") for p in prompts] == [False]
    assert len(screened) == 1
    assert screened[0][0] == "A summary."
    assert screened[0][1][0] == "The turn's system prompt."
    assert screened[0][1][-1] == normalized
