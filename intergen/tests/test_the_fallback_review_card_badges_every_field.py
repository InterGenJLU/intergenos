# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The desktop review card's fallback bodies badge every field they show.

THE DEFECT. The branded review dialog passes every field it shows through the
display sanitizer (consent_dialog_sanitize.sanitize_for_display), so a
character that reorders, hides or does not print is shown as its 〈U+XXXX〉
badge. The card's two fallbacks did not: the zenity body (when the branded
dialog cannot render, and on every ingress-flag card) and the notify-send body
(when no session is active) wrote the act's sentence, its command line, the
source, the gate's reason, the excerpt and the reasoning as they were. A path
carrying a right-to-left override was shown reordered, and a zero-width or tag
character was not shown at all, on the card the person decides from.

THE RULE PINNED HERE. Every field of both bodies is shown through the one
sanitizer, for a character of each class it badges, and the call itself is
never changed by being shown: what runs on an approval is what was asked.
Fired through review_modal.prompt_review, with only the program runner, the
branded dialog's launcher and the session check stood in.
"""

from __future__ import annotations

import os
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from intergen import review_modal
from intergen.interfaces.provenance import DispatchDecision, Provenance
from intergen.interfaces.types import ToolCall

# One character of each class the sanitizer badges.
CLASSES = {
    "bidi control": "‮",
    "zero-width": "​",
    "C0 control": "\x1b",
    "C1 control": "\x9b",
    "format": "\U000e0041",
    "private use": "",
    "line separator": " ",
    "paragraph separator": " ",
}


def badge(ch: str) -> str:
    return f"〈U+{ord(ch):04X}〉"


def held(reason: str = "held for review") -> DispatchDecision:
    return DispatchDecision(action="hold_for_review", effective_provenance=Provenance.USER_DIRECT,
                            needs_pkexec=False, reason=reason)


def bodies(call, decision, source="", excerpt="", reasoning=""):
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


class EveryFieldIsBadged(unittest.TestCase):
    def test_the_act_and_its_command_line(self):
        for name, ch in CLASSES.items():
            call = ToolCall(name="run_command", arguments={"command": f"/usr/bin/touch cmd{ch}CMD"},
                            call_id="c", source_of_request=Provenance.USER_DIRECT)
            for surface, text in bodies(call, held()).items():
                with self.subTest(surface=surface, cls=name):
                    self.assertNotIn(ch, text)
                    lines = text.split("\n")
                    action = [x for x in lines if x.startswith("Action:")]
                    command = [x for x in lines if x.startswith("Command:")]
                    self.assertTrue(action and command, text)
                    self.assertIn(f"cmd{badge(ch)}CMD", action[0])
                    self.assertIn(f"cmd{badge(ch)}CMD", command[0])

    def test_a_writes_path(self):
        for name, ch in CLASSES.items():
            call = ToolCall(name="write_file", arguments={"path": f"~/notes{ch}txt.sh", "content": "x"},
                            call_id="c", source_of_request=Provenance.INGRESS_DERIVED)
            for surface, text in bodies(call, held()).items():
                with self.subTest(surface=surface, cls=name):
                    self.assertNotIn(ch, text)
                    self.assertIn(f"notes{badge(ch)}txt.sh", text)

    def test_the_source_the_reason_the_excerpt_and_the_reasoning(self):
        for name, ch in CLASSES.items():
            call = ToolCall(name="write_file", arguments={"path": "~/notes.txt", "content": "x"},
                            call_id="c", source_of_request=Provenance.USER_DIRECT)
            texts = bodies(call, held(f"rea{ch}REA"), source=f"src{ch}SRC", excerpt=f"exc{ch}EXC",
                           reasoning=f"rsn{ch}RSN")
            for surface, text in texts.items():
                with self.subTest(surface=surface, cls=name):
                    self.assertNotIn(ch, text)
                    for field in ("src", "rea", "exc", "rsn"):
                        self.assertIn(f"{field}{badge(ch)}{field.upper()}", text)

    def test_the_tool_name_and_a_refusal_in_place_of_an_act(self):
        for name, ch in CLASSES.items():
            call = ToolCall(name=f"no_such_tool{ch}", arguments={}, call_id="c",
                            source_of_request=Provenance.USER_DIRECT)
            for surface, text in bodies(call, held()).items():
                with self.subTest(surface=surface, cls=name):
                    self.assertNotIn(ch, text)
                    self.assertIn(f"no_such_tool{badge(ch)}", text)


class WhatIsShownIsWhatIsSent(unittest.TestCase):
    def test_an_ordinary_card_reads_as_before(self):
        call = ToolCall(name="run_command", arguments={"command": "/usr/bin/touch notes"}, call_id="c",
                        source_of_request=Provenance.USER_DIRECT)
        for surface, text in bodies(call, held("Behavior matrix: review"), source="D-Bus Ask request",
                                    reasoning="Requested while handling: touch notes").items():
            with self.subTest(surface=surface):
                lines = text.split("\n")
                self.assertIn("Command:     /usr/bin/touch notes", lines)
                self.assertIn("Source:      D-Bus Ask request", lines)
                self.assertIn("Gate reason: Behavior matrix: review", lines)
                # Every line of a block stands behind the block's mark, a
                # reasoning of one line too, so none of its lines can read as
                # the card's own (test_no_value_forges_a_line_on_a_one_text_card).
                self.assertIn("  │ Requested while handling: touch notes", lines)
                self.assertNotIn("〈U+", text)

    def test_showing_the_card_leaves_the_call_as_asked(self):
        for name, ch in CLASSES.items():
            arguments = {"command": f"/usr/bin/touch cmd{ch}CMD"}
            call = ToolCall(name="run_command", arguments=dict(arguments), call_id="c",
                            source_of_request=Provenance.USER_DIRECT)
            bodies(call, held(), source=f"src{ch}SRC")
            with self.subTest(cls=name):
                self.assertEqual(call.arguments, arguments)
                self.assertIn(ch, call.arguments["command"])


if __name__ == "__main__":
    unittest.main()
