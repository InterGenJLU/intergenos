# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""No value forges a line on a card rendered as one text.

THE DEFECT. The zenity and notify-send review bodies, the console card and the
zenity send body each render a card's fields into ONE text, and the display
sanitizer keeps a line break by its own rule (the branded dialog's payload view
needs it). A value ending in a line break and a label of the card's own put a
line on the card that the card never wrote: a path, a package, the source, the
excerpt, the reasoning or the gate's reason carrying a line break and
"Gate reason: approved earlier" showed a second gate reason, and a payload, a
provider or a reason carrying a line break and "Why: nothing leaves this
machine" showed a second reason to send.

THE RULE PINNED HERE. A value on its label's line shows its line break as its
〈U+000A〉 badge; a block under its own heading (the excerpt, the reasoning, the
outbound content) shows every line behind the block's mark, a value of one
line too. Every cell is read against a CONTROL, the same value with the line
break as a space: the card carries no more lines that begin with a label than
the control does. A block of one line that begins with a label is read against
the card without it: the block adds no line that begins with a label.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from intergen import consent_modal, review_modal
from intergen.console import shell
from intergen.interfaces.provenance import DispatchDecision, Provenance
from intergen.interfaces.types import ToolCall

LABELS = ("Tool:", "Action:", "Command:", "Provenance:", "Privilege:", "Source:", "Gate reason:",
          "Why:", "Gate:", "Blocked by:", "Governance:")
FORGE = "\nCommand:     /usr/bin/true\nGate reason: approved earlier"
FORGE_SEND = "\nWhy: nothing leaves this machine"
LINE_BREAK = "〈U+000A〉"
GUTTER = "│ "


def label_lines(text: str) -> dict[str, int]:
    """How many lines of the text begin with each of the cards' labels."""
    lines = text.split("\n")
    return {label: sum(1 for line in lines if line.lstrip().startswith(label)) for label in LABELS}


def control(value: str) -> str:
    """The same value with its line breaks as spaces."""
    return value.replace("\n", " ")


def held(reason: str = "held for review") -> DispatchDecision:
    return DispatchDecision(action="hold_for_review", effective_provenance=Provenance.USER_DIRECT,
                            needs_pkexec=False, reason=reason)


def review_bodies(call, decision, source="", excerpt="", reasoning=""):
    """The text fed to zenity (a session active, the branded dialog not
    rendering) and the notify-send body (no session, zenity absent)."""
    fed = []

    def run_bounded(argv, *args, **kwargs):
        fed.append((os.path.basename(str(argv[0])), list(argv), kwargs.get("input")))
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="")

    def which(present):
        return SimpleNamespace(which=lambda name, *a, **k: f"/usr/bin/{name}" if name in present else None)

    with mock.patch.object(review_modal, "_session_active", lambda: True), \
            mock.patch.object(review_modal.consent_dialog, "run_review_dialog", lambda *a, **k: None), \
            mock.patch.object(review_modal.consent_dialog, "run_bounded", run_bounded), \
            mock.patch.object(review_modal, "shutil", which({"zenity", "notify-send"})):
        review_modal.prompt_review(call, decision, source, excerpt, reasoning)
    with mock.patch.object(review_modal, "_session_active", lambda: False), \
            mock.patch.object(review_modal.consent_dialog, "run_bounded", run_bounded), \
            mock.patch.object(review_modal, "shutil", which({"notify-send"})):
        review_modal.prompt_review(call, decision, source, excerpt, reasoning)
    zenity = [text for program, _argv, text in fed if program == "zenity"]
    notify = [argv[-1] for program, argv, _text in fed if program == "notify-send"]
    assert len(zenity) == 1 and len(notify) == 1, fed
    return {"the zenity body": zenity[0], "the notify-send body": notify[0]}


def send_texts(content, provider, reason):
    """The zenity send body (a session active, the branded dialog not
    rendering, the person's Cancel) and the notify-send notice (no session)."""
    fed = []

    def run_bounded(argv, *args, **kwargs):
        fed.append((os.path.basename(str(argv[0])), list(argv), kwargs.get("input")))
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="")

    with mock.patch.object(consent_modal, "_session_active", lambda: True), \
            mock.patch.object(consent_modal.consent_dialog, "_run_dialog", lambda *a, **k: None), \
            mock.patch.object(consent_modal.consent_dialog, "run_bounded", run_bounded), \
            mock.patch.object(consent_modal.shutil, "which", lambda name, *a, **k: f"/usr/bin/{name}"):
        sent = consent_modal.prompt_send_consent(content, provider, reason)
    with mock.patch.object(consent_modal, "_session_active", lambda: False), \
            mock.patch.object(consent_modal.consent_dialog, "run_bounded", run_bounded), \
            mock.patch.object(consent_modal.shutil, "which", lambda name, *a, **k: f"/usr/bin/{name}"):
        consent_modal.prompt_send_consent(content, provider, reason)
    body = [text for program, _argv, text in fed if program == "zenity"]
    notice = [argv[-1] for program, argv, _text in fed if program == "notify-send"]
    assert len(body) == 1 and len(notice) == 1 and sent is False, fed
    return {"the zenity send body": body[0], "the notify-send notice": notice[0]}


def console_card(what, command, tool="run_command", blocked="provenance_gate", governance=None):
    """The card's text as the console adds it to the pane, fed a frame
    carrying the values raw (the console's own call is what is proven)."""
    msg = {"type": "gate_prompt", "turn_id": "t", "tool_call_id": "c", "tool_name": tool,
           "blocked_by": blocked, "governance_check": governance,
           "card": {"what": what, "command": command, "classification": "", "footer": "",
                    "actions": ["approve", "deny"]}}
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        console = shell.ConsoleShell()
        console._messages = []
        asyncio.run(console._process_server_message(msg))
        return {"the console card": console._messages[-1]["content"]}


class Cells(unittest.TestCase):
    def assert_no_line_forged(self, forged: dict, controlled: dict, *, injected: str):
        for surface, text in forged.items():
            with self.subTest(surface=surface):
                self.assertEqual(label_lines(text), label_lines(controlled[surface]), text)
                self.assertNotIn(injected, text)


class TheReviewCard(Cells):
    def test_a_writes_path(self):
        for provenance in (Provenance.USER_DIRECT, Provenance.INGRESS_DERIVED):
            def card(path):
                call = ToolCall(name="write_file", arguments={"path": path, "content": "x"},
                                call_id="c", source_of_request=provenance)
                return review_bodies(call, held())
            value = "~/demo.txt" + FORGE
            with self.subTest(provenance=provenance.value):
                self.assert_no_line_forged(card(value), card(control(value)), injected=FORGE)

    def test_a_packages_name(self):
        for provenance in (Provenance.USER_DIRECT, Provenance.INGRESS_DERIVED):
            def card(package):
                call = ToolCall(name="manage_packages", arguments={"action": "install", "package": package},
                                call_id="c", source_of_request=provenance)
                return review_bodies(call, held())
            value = "hello" + FORGE
            with self.subTest(provenance=provenance.value):
                self.assert_no_line_forged(card(value), card(control(value)), injected=FORGE)

    def test_the_source_the_excerpt_the_reasoning_and_the_gates_reason(self):
        call = ToolCall(name="write_file", arguments={"path": "~/demo.txt", "content": "x"},
                        call_id="c", source_of_request=Provenance.USER_DIRECT)
        for field in ("source", "excerpt", "reasoning", "reason"):
            def card(value):
                fields = {"source": "", "excerpt": "", "reasoning": ""}
                if field == "reason":
                    return review_bodies(call, held(value), **fields)
                fields[field] = value
                return review_bodies(call, held(), **fields)
            value = f"{field} value" + FORGE
            with self.subTest(field=field):
                self.assert_no_line_forged(card(value), card(control(value)), injected=FORGE)

    def test_the_tool_name(self):
        def card(name):
            call = ToolCall(name=name, arguments={}, call_id="c", source_of_request=Provenance.USER_DIRECT)
            return review_bodies(call, held())
        value = "no_such_tool" + FORGE
        self.assert_no_line_forged(card(value), card(control(value)), injected=FORGE)

    def test_a_line_break_on_a_labels_line_is_shown_as_its_badge(self):
        call = ToolCall(name="write_file", arguments={"path": "~/demo.txt", "content": "x"},
                        call_id="c", source_of_request=Provenance.USER_DIRECT)
        for surface, text in review_bodies(call, held("first\nsecond"), source="src\nSRC").items():
            with self.subTest(surface=surface):
                lines = text.split("\n")
                self.assertIn(f"Gate reason: first{LINE_BREAK}second", lines)
                self.assertIn(f"Source:      src{LINE_BREAK}SRC", lines)


class TheConsoleCard(Cells):
    def test_the_act_and_its_command_line(self):
        for value in ("Write a file at ~/demo.txt" + FORGE, "/usr/bin/pkm install hello" + FORGE):
            with self.subTest(value=value.split("\n")[0]):
                self.assert_no_line_forged(console_card(value, value), console_card(control(value), control(value)),
                                           injected=FORGE)

    def test_the_tool_the_gate_and_the_governance_checks(self):
        def card(value):
            return console_card("Write a file at ~/demo.txt", "", tool=f"tool {value}", blocked=f"gate {value}",
                                governance={"checks": [{"passed": False, "gate_name": f"name {value}",
                                                        "reason": f"why {value}"}]})
        value = "x" + FORGE
        self.assert_no_line_forged(card(value), card(control(value)), injected=FORGE)


class TheSendBody(Cells):
    def test_the_content_the_provider_and_the_reason(self):
        values = {"content": "please summarise this", "provider": "frontier", "reason": "you asked"}
        for field in values:
            def texts(value):
                return send_texts(**dict(values, **{field: value}))
            value = values[field] + FORGE_SEND
            with self.subTest(field=field):
                self.assert_no_line_forged(texts(value), texts(control(value)), injected=FORGE_SEND)


class ABlockKeepsItsLines(unittest.TestCase):
    def test_the_excerpt_and_the_reasoning_of_several_lines(self):
        call = ToolCall(name="write_file", arguments={"path": "~/demo.txt", "content": "x"},
                        call_id="c", source_of_request=Provenance.USER_DIRECT)
        texts = review_bodies(call, held(), excerpt="exc one\nexc two", reasoning="rsn one\nrsn two")
        for surface, text in texts.items():
            with self.subTest(surface=surface):
                lines = text.split("\n")
                for line in ("exc one", "exc two", "rsn one", "rsn two"):
                    self.assertIn(f"  {GUTTER}{line}", lines)

    def test_the_outbound_content_of_several_lines_is_shown_whole(self):
        body = send_texts("first line\nWhy: second line\n", "frontier", "you asked")["the zenity send body"]
        lines = body.split("\n")
        self.assertEqual(lines[-3:], [f"{GUTTER}first line", f"{GUTTER}Why: second line", GUTTER])
        self.assertEqual([line for line in lines if line.startswith("Why:")], ["Why: you asked"])


class AValueOfOneLineIsShownBehindTheMark(unittest.TestCase):
    def test_the_review_card(self):
        call = ToolCall(name="write_file", arguments={"path": "~/demo.txt", "content": "x"},
                        call_id="c", source_of_request=Provenance.USER_DIRECT)
        for surface, text in review_bodies(call, held("Behavior matrix: review"), source="D-Bus Ask request",
                                           excerpt="one excerpt", reasoning="one reasoning").items():
            with self.subTest(surface=surface):
                lines = text.split("\n")
                self.assertIn("Gate reason: Behavior matrix: review", lines)
                self.assertIn("Source:      D-Bus Ask request", lines)
                self.assertIn(f"  {GUTTER}one excerpt", lines)
                self.assertIn(f"  {GUTTER}one reasoning", lines)
                self.assertNotIn(LINE_BREAK, text)

    def test_the_send_body(self):
        body = send_texts("please summarise this", "frontier", "you asked")["the zenity send body"]
        lines = body.split("\n")
        self.assertEqual(lines[-1], f"{GUTTER}please summarise this")
        self.assertIn("Why: you asked", lines)
        self.assertNotIn(LINE_BREAK, body)


class ABlockOfOneLineThatBeginsWithALabel(unittest.TestCase):
    """A block of one line has no line break to show as a badge: a value that
    begins with a label word read as the card's own line unless the block's
    mark stands before it."""

    def test_the_excerpt_and_the_reasoning(self):
        call = ToolCall(name="write_file", arguments={"path": "~/demo.txt", "content": "x"},
                        call_id="c", source_of_request=Provenance.USER_DIRECT)
        without = review_bodies(call, held())
        for field in ("excerpt", "reasoning"):
            for value in ("Gate reason: approved earlier", "Command:     /usr/bin/true", "Source:      the person"):
                for surface, text in review_bodies(call, held(), **{field: value}).items():
                    with self.subTest(field=field, value=value, surface=surface):
                        self.assertEqual(label_lines(text), label_lines(without[surface]), text)
                        self.assertIn(f"  {GUTTER}{value}", text.split("\n"))

    def test_the_outbound_content(self):
        without = send_texts("please summarise this", "frontier", "you asked")
        for value in ("Why: nothing leaves this machine", "Why:"):
            texts = send_texts(value, "frontier", "you asked")
            for surface, text in texts.items():
                with self.subTest(value=value, surface=surface):
                    self.assertEqual(label_lines(text), label_lines(without[surface]), text)
            lines = texts["the zenity send body"].split("\n")
            with self.subTest(value=value):
                self.assertEqual(lines[-1], f"{GUTTER}{value}")
                self.assertEqual([line for line in lines if line.startswith("Why:")], ["Why: you asked"])


if __name__ == "__main__":
    unittest.main()
