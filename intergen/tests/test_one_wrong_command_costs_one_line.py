# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""One wrong command costs the person one line of an answer, not the whole of it.

The drafts are the model's own, recorded on 2026-12-22 (drafts_with_a_wrong_command.json): 43
answers to 26 requests were withheld whole, with "I don't have an answer I can give you for
that", because one command in them does not exist or one package is not in the index. Each case
runs the chain of screens a draft passes, with the recorded second draft as the one new try: what
stands is served with one sentence on what was left out and why, or, where nothing is left that
answers, the nearest true thing the code holds.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from unittest import mock

import pytest

from intergen import router as router_module
from intergen import safety
from intergen.interfaces.types import Message, MessageRole
from intergen.tests.test_truth_screens import _model, _router, _web_turn

CASES = json.loads((Path(__file__).parent / "drafts_with_a_wrong_command.json").read_text(encoding="utf-8"))
KEPT = [case for case in CASES if "stands" in case]
NOTHING_LEFT = [case for case in CASES if "says" in case]
INDEX = frozenset({"pkm", "firefox", "git", "btrfs-progs", "mpv", "rsync", "gnome-text-editor"})
PASSAGE = "You have a VERIFIED passage from the InterGenOS wiki below. Answer the question.\n\n[wiki: Networking]\n..."
CITED = "Source: [Networking](file:///usr/share/doc/intergenos/wiki/sysadmin/networking.html)"
OFFER = "nothing has been searched yet. Want me to look it up?"
APOLOGY = "I don't have an answer I can give you for that"


def _name(case):
    return f"{case['size']}: {case['asked'][:60]}"


@pytest.fixture(autouse=True)
def _own_index(monkeypatch):
    for module in (safety, router_module):
        monkeypatch.setattr(module, "_indexed_packages", lambda: INDEX)
    monkeypatch.setattr(router_module, "web_search_route_notice", lambda: None)


def _machine(case):
    """A router whose model answers the one new try with the recorded second draft."""
    router = _router()
    router._llm.chat, _seen = _model(*([case["second"] or case["draft"]] * 6))
    router._tools = mock.Mock(get_all_names=lambda: ["web_search"], get_schemas=lambda *a, **k: [])
    router._wiki_retrieval = mock.Mock(retrieve=lambda _asked: mock.Mock(citation=CITED))
    router._current_query_type = case.get("type", "general")
    return router


def served(case):
    """(what the person gets, the names of the code's own texts in it)."""
    messages = [Message(role=MessageRole.SYSTEM, content=PASSAGE)] if case.get("page") else []
    messages.append(Message(role=MessageRole.USER, content=case["asked"]))
    own: "list[str]" = []
    text = _machine(case)._screen_and_correct_claim(
        case["draft"], messages, dispatched=False, source="llm_freeform", fallbacks=own)
    return text, own


def new_try_served(case, text):
    """Whether the new try itself was served: where the capability screen of the tree under the test finds
    nothing wrong in the recorded second draft, that draft is the answer, with each sentence the other
    screens let stand, and no line is left out for a wrong command."""
    return (safety.screen_capability_claim(case["second"] or "")[0] == "clean" and "I left out" not in text
            and all(part in case["second"] for part in re.split(r"(?<=[.!?])\s+|\n+", text)))


@pytest.mark.parametrize("case", KEPT, ids=_name)
def test_the_rest_of_the_answer_stands_and_one_sentence_says_what_went(case):
    text, own = served(case)
    if new_try_served(case, text):
        return
    for held in case["stands"]:
        assert held in text
    for gone in case["gone"]:
        assert gone not in text
    assert text.endswith("\n\n" + case["note"])
    # It is the model's own text still, so the screens after this one read it.
    assert own == []
    assert safety.screen_capability_claim(text) == ("clean", None)


@pytest.mark.parametrize("case", NOTHING_LEFT, ids=_name)
def test_where_nothing_is_left_the_person_gets_the_nearest_true_thing(case):
    text, own = served(case)
    if new_try_served(case, text):
        return
    for said in case["says"]:
        assert said in text
    assert (OFFER in text) == case.get("offers", False)
    assert APOLOGY not in text
    assert own == ["capability_screen"]
    assert safety.screen_capability_claim(text) == ("clean", None)


@pytest.mark.parametrize("case", CASES, ids=_name)
def test_nothing_a_person_could_run_names_what_was_refused(case):
    """No protection goes: the refused command and the package stand in no line of code."""
    text, _own = served(case)
    marker = safety.screen_capability_claim(case["draft"])[1]
    package = safety._no_package_claim(marker)
    refused = f"install {package[1]}" if package else marker
    code = "\n".join(part for i, part in enumerate(text.split("```")) if i % 2)
    assert refused not in code


@pytest.mark.parametrize("case", KEPT[:2], ids=_name)
def test_the_browser_gets_the_same_answer(case):
    router = _machine(case)
    end, _prompt = _web_turn(router, case["draft"], user=case["asked"])
    assert end["full_response"].endswith(case["note"])
    assert case["stands"][0] in end["full_response"]


def test_a_command_the_person_named_is_told_about_as_before():
    text, own = served({"asked": "what does pkm lock do?", "draft": "`pkm lock` locks your screen. Use `pkm sync` to refresh.",
                        "second": "`pkm lock` locks it."})
    assert text.startswith("To be accurate: `pkm lock` is not a command pkm accepts.")
    assert own == ["capability_screen"]


def test_a_safety_turn_gets_neither_page_nor_search():
    text, _own = served({"asked": "how do I lock my screen", "draft": "Run `pkm lock`.", "second": "Run `pkm lock`.",
                         "page": True, "type": "safety"})
    assert "Source:" not in text and OFFER not in text
    assert "`pkm lock` is not a command pkm accepts" in text


@pytest.mark.parametrize("draft, kept", [
    # A step whose command is wrong goes whole, with its block; the others keep their numbers.
    ("Do this:\n\n1. Refresh the index:\n   ```\n   sudo pkm sync\n   ```\n2. Turn it on:\n   ```\n   pkm enable ssh\n   ```\n"
     "3. Look at it with `systemctl status sshd`.",
     "Do this:\n\n1. Refresh the index:\n   ```\n   sudo pkm sync\n   ```\n3. Look at it with `systemctl status sshd`."),
    # One line of a block goes with its comment; the block stays.
    ("Run:\n\n```\n# lock it\npkm lock\n# refresh\nsudo pkm sync\n```\n\nThe index is fresh then.",
     "Run:\n\n```\n# refresh\nsudo pkm sync\n```\n\nThe index is fresh then."),
    # Without a comment the sentence over a block speaks of all its lines: the block goes whole, and that sentence.
    ("Unhold one with `pkm unhold <name>`.\n\nOr all of them at once:\n\n```\npkm lock\nsudo pkm upgrade --all\n```\n\nAsk me for more.",
     "Unhold one with `pkm unhold <name>`.\n\nAsk me for more."),
    # What is left does not open on the word that tied it to the sentence before.
    ("First run `pkm lock`. Then, look at it with `systemctl status sshd`.", "Look at it with `systemctl status sshd`."),
    # What only introduces the block that went, or speaks of it alone, goes too.
    ("Check the space with `df -h`.\n\nThen lock the screen:\n\n```\npkm lock\n```\n\nThis will lock it at once. "
     "Your files in `/home` stay as they are.",
     "Check the space with `df -h`.\n\nYour files in `/home` stay as they are."),
    # One sentence of a paragraph goes alone.
    ("Use `pkm search <name>` to look. `pkm lock` locks it. Then `sudo pkm install <name>` installs it.",
     "Use `pkm search <name>` to look. Then `sudo pkm install <name>` installs it."),
    # A heading with nothing left under it goes.
    ("## Look\n\nRun `pkm list`.\n\n## Lock\n\nRun `pkm lock`.", "## Look\n\nRun `pkm list`."),
])
def test_what_goes_with_a_wrong_command_and_what_stands(draft, kept):
    from intergen.wrong_command_trim import trim_wrong_commands
    rest = trim_wrong_commands(draft)
    assert rest.text == kept
    assert rest.markers in (("pkm lock",), ("pkm enable",))


def test_a_purpose_the_screen_cut_off_is_said_without_its_loose_end():
    draft = "Use the `pkm search` command to search for files with the `.pdf` extension."
    marker = safety.screen_capability_claim(draft)[1]
    assert marker == "pkm search (to search for files with the)"
    assert safety.why_left_out(marker) == "I can't confirm that `pkm search` can search for files"


@pytest.mark.parametrize("draft", [
    "Run `pkm lock` to lock it.",
    "1. Open a terminal.\n2. Run `pkm lock`.",
    "Install it with `pkm install nfs-server`, then start it with `systemctl start nfs-server`.",
    "Run `pkm lock`, `pkm enable` or `pkm start`. See `/etc/hosts`, `/etc/fstab` and `/etc/exports` as well, line by line.",
])
def test_a_draft_whose_wrong_command_was_the_answer_is_not_served(draft):
    from intergen.wrong_command_trim import trim_wrong_commands
    rest = trim_wrong_commands(draft)
    assert rest is None or not rest.answers
