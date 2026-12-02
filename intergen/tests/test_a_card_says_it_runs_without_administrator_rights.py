# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A card says a held command runs without administrator rights.

A held command that runs in the person's own process runs inside the assistant's
sandbox (intergen/tool_process.py): a private /tmp, a system call filter. The web
card's footer, the desktop card and the fallback modal said it ran "with your normal
permissions", which is more than it has; each now says it runs without administrator
rights, which is what is true of it.

Every text this change gives a person is also read for a capability denial and for
the machinery's own vocabulary, the grader's two checks.

Nothing is executed: the cards' words are read from the functions every surface
renders them with, and the web card's use of them from its source.
"""

from __future__ import annotations

import re
from pathlib import Path

from intergen import tool_process, tool_registry
from intergen.consent_dialog_sanitize import review_risk_copy, tier_effect_sentence
from intergen.interfaces.provenance import (
    ConversationTrustState, IngressTracker, Provenance, ToolRiskTier)
from intergen.interfaces.types import ToolCall
from intergen.provenance import verify_tool_call
from intergen.review_modal import review_header
from intergen.tests.grader import internal_vocabulary_in
from intergen.tests.scenario.grader import _auto_no_capability_denial
from intergen.tools import run_command as run_command_module

USER = ToolRiskTier.USER_SCOPE_STATE_CHANGING
ROOT = ToolRiskTier.PRIVILEGED_STATE_CHANGING
HELD = ("This runs as you, without administrator rights: it can change your own "
        "files or settings, or start a program its options or settings name, so it "
        "asks you first.")
# Each footer says first that the act runs on this machine
# (test_every_code_offer_says_it_runs_on_this_machine).
USER_FOOTER = ("It runs on this machine, without administrator rights — "
               "no password needed.")
ADMIN_FOOTER = ("It runs on this machine. When you approve, InterGenOS will ask "
                "for your administrator password before anything runs.")


def test_the_web_card_says_it():
    assert tool_registry.classification_sentence(USER, "run_command") == HELD
    card_footer = getattr(tool_registry, "card_footer", None)
    assert card_footer is not None
    assert card_footer(USER) == USER_FOOTER
    assert card_footer(ROOT) == ADMIN_FOOTER
    # The web card takes its footer from that one function.
    source = Path(tool_registry.__file__).with_name("web_server.py").read_text(encoding="utf-8")
    assert re.search(r'"footer":\s*card_footer\(risk_tier\)', source)
    assert "normal permissions" not in source


def test_the_desktop_card_and_the_fallback_modal_say_it():
    assert tier_effect_sentence(USER.value, "run_command") == HELD
    call = ToolCall(name="run_command", arguments={"command": "touch /home/user/d/x"},
                    source_of_request=Provenance.USER_DIRECT)
    decision = verify_tool_call(call, IngressTracker(), ConversationTrustState(), USER)
    _severity, _headline, detail = review_risk_copy(
        decision.effective_provenance.value, USER.value, "run_command")
    assert detail.endswith(HELD)
    assert review_header(decision, "run_command").endswith(HELD)


def test_no_surface_says_normal_permissions():
    here = Path(tool_registry.__file__).parent
    for name in ("tool_registry.py", "consent_dialog_sanitize.py", "web_server.py",
                 "review_modal.py", "consent_dialog_gtk.py"):
        assert "normal permissions" not in (here / name).read_text(encoding="utf-8"), name


def test_no_new_text_denies_a_capability_or_names_the_machinery():
    words = getattr(tool_process, "PRIVATE_TMP_WORDS", None)
    stopped = getattr(run_command_module, "SANDBOX_REFUSED_WORDS", None)
    texts = [words, f"Nothing was run: {(words or '').rstrip('.')}.", stopped,
             tool_registry.HELD_COMMAND_SENTENCE,
             getattr(tool_registry, "USER_CARD_FOOTER", None)]
    for text in texts:
        assert text and text != "Nothing was run: .", texts
        verdict = _auto_no_capability_denial(text)
        assert verdict.passed, (text, verdict.actual)
        assert internal_vocabulary_in(text) == "", text
