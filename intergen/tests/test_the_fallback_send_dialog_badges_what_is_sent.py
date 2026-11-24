# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The show-before-send fallback badges every field it shows.

THE DEFECT. The branded send dialog shows the outbound content, the provider
and the reason through the display sanitizer
(consent_dialog_sanitize.sanitize_for_display), so a character that reorders,
hides or does not print is shown as its 〈U+XXXX〉 badge. Its zenity fallback
and its notify-send notice wrote them as they were: a tag character or a
zero-width character in the content was invisible on the one dialog that is
supposed to show everything that leaves the machine.

THE RULE PINNED HERE. Every field of the zenity send body and of the
notify-send notice is shown through the one sanitizer, for a character of each
class it badges; the content itself is never changed by being shown.
Fired through consent_modal.prompt_send_consent, with only the program runner,
the branded dialog's runner and the session check stood in.
"""

from __future__ import annotations

import os
import subprocess
import unittest
from unittest import mock

from intergen import consent_modal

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


def shown(content, provider, reason):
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
    return body[0], notice[0]


class EveryFieldIsBadged(unittest.TestCase):
    def test_the_content_the_provider_and_the_reason(self):
        for name, ch in CLASSES.items():
            body, notice = shown(f"please summarise pay{ch}PAY", f"prv{ch}PRV", f"why{ch}WHY")
            with self.subTest(surface="the zenity send body", cls=name):
                self.assertNotIn(ch, body)
                for field in ("pay", "prv", "why"):
                    self.assertIn(f"{field}{badge(ch)}{field.upper()}", body)
            with self.subTest(surface="the notify-send notice", cls=name):
                self.assertNotIn(ch, notice)
                self.assertIn(f"prv{badge(ch)}PRV", notice)


class WhatIsShownIsWhatIsSent(unittest.TestCase):
    def test_ordinary_content_reads_as_before(self):
        body, notice = shown("please summarise this\nand that", "frontier", "you asked")
        self.assertIn("model (frontier).", body)
        self.assertIn("Why: you asked", body)
        # Content of several lines is shown whole, every line behind the
        # block's mark, so none of its lines can read as the body's own
        # (test_no_value_forges_a_line_on_a_one_text_card).
        self.assertTrue(body.endswith("│ please summarise this\n│ and that"), body)
        self.assertIn("send to frontier needs your review", notice)
        self.assertNotIn("〈U+", body + notice)

    def test_the_content_a_send_carries_is_the_callers_own(self):
        # An approved send returns True and the caller sends its own content:
        # the dialog is handed the content and hands nothing back.
        for name, ch in CLASSES.items():
            content = f"please summarise pay{ch}PAY"
            seen = []

            def run_bounded(argv, *args, **kwargs):
                seen.append(kwargs.get("input"))
                return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

            with mock.patch.object(consent_modal, "_session_active", lambda: True), \
                    mock.patch.object(consent_modal.consent_dialog, "_run_dialog", lambda *a, **k: None), \
                    mock.patch.object(consent_modal.consent_dialog, "run_bounded", run_bounded), \
                    mock.patch.object(consent_modal.shutil, "which", lambda n, *a, **k: f"/usr/bin/{n}"):
                sent = consent_modal.prompt_send_consent(content, "frontier", "you asked")
            with self.subTest(cls=name):
                self.assertIs(sent, True)
                self.assertEqual(content, f"please summarise pay{ch}PAY")
                self.assertIn(f"pay{badge(ch)}PAY", seen[0])


if __name__ == "__main__":
    unittest.main()
