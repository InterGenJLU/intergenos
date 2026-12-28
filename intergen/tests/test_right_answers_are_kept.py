# SPDX-License-Identifier: GPL-3.0-or-later
"""A right answer reaches the person.

Read out of a full run of 2,502 requests (2026-12-27). Each of these was right in the
model's own words, and a check of ours put another text in its place."""
from __future__ import annotations

import itertools

import pytest

from intergen.llm import LLMRouter
from intergen.router import _search_output_as_plain_signs, _web_evidence
from intergen.safety import screen_local_state_claim
from intergen.interfaces.types import ToolResult
from intergen.semantic_health import FLAG_CHARSET, assess_semantic_health
from intergen.tests.test_a_claim_after_a_dispatch_is_read_against_what_ran import _call, _record
from intergen.tests.test_requested_changes import machine  # noqa: F401

SYSTEM = "You are InterGen."


# ── "Find out" asks for a state, "find" for a page ─────────────────────────

@pytest.mark.parametrize("request_text", [
    f"{lead}find out {link} {thing} is online{end}" for lead, link, thing, end in itertools.product(
        ("", "please ", "can you "), ("if", "whether"), ("my server", "the printer", "my backup drive"), ("", "?"))])
def test_find_out_if_it_is_online_offers_no_web_search(machine, request_text):  # noqa: F811
    machine._fresh("")
    reply = machine.router.route(request_text)
    assert "search the web for" not in reply.text and not machine.calls, reply.text


@pytest.mark.parametrize("request_text", ["find cheap flights online", "find a tent online"])
def test_find_online_still_looks_it_up(request_text):
    from intergen.intents import register_all_intents
    from intergen.semantic import SemanticMatcher
    matcher = SemanticMatcher(embedder=lambda texts: None)
    register_all_intents(matcher)
    assert matcher.match(request_text).tool_name == "web_search"


# ── The search's record stays with the code ────────────────────────────────

EVIDENCE = ('Web search evidence v1: {"source":"https://library.example/","page":"Hours","query":"is it open",'
            '"results":[{"title":"Library","url":"https://library.example/","snippet":"Sunday: Closed"}]}')
IN_WORDS = "Source: https://library.example/\nSearch results for: is it open\n\n1. Library\n   https://library.example/\n   Sunday: Closed"


def test_the_record_is_read_by_code_and_not_shown():
    whole = EVIDENCE + "\n" + IN_WORDS
    assert _web_evidence(whole)["query"] == "is it open"
    told = _search_output_as_plain_signs(whole)
    assert "evidence v1" not in told and "{" not in told
    assert "Sunday: Closed" in told and "https://library.example/" in told


def test_a_record_alone_is_not_made_empty():
    assert "library.example" in _search_output_as_plain_signs(EVIDENCE)


# ── What a word means, what is usual, and what a search found ──────────────

def stopped(question: str, draft: str, **how) -> bool:
    how.setdefault("dispatched", False)
    return screen_local_state_claim(draft, context=(SYSTEM, question), **how)[0] == "violation"


MEANINGS = (
    ("process", "A process is a program that has been loaded into memory and is currently executing instructions."),
    ("process", "In an operating system, a process is an instance of a program that is currently running."),
    ("daemon", "A daemon is a program that is running in the background."),
    ("service", "A service is a program that is enabled to start with the system."),
    ("socket", "A socket is one end of a link that is open between two programs."),
    ("zombie process", "A zombie process is a process that has stopped but is still listed."),
    ("process", "A process is a program that is currently running, and it has its own memory."),
    ("daemon", "A daemon is a program that is running in the background, waiting for work."),
    ("firewall", "A firewall is a program that decides which connections are allowed and which are blocked."),
    ("byte", "A byte is a unit of 8 bits, and it holds one character."),
)
ASKED = ("What is a {}?", "what is a {} in an operating system?", "What's a {}", "can you tell me what is a {} in linux?",
         "so what is a {} in computing?", "What does {} mean?")


@pytest.mark.parametrize("word,draft", MEANINGS)
@pytest.mark.parametrize("asked", ASKED)
def test_the_meaning_of_a_word_is_no_reading(asked, word, draft):
    assert not stopped(asked.format(word), draft)


@pytest.mark.parametrize("question,draft", [
    ("What is the average human body temperature?", "The average human body temperature is 98.6 degrees Fahrenheit."),
    ("what's the normal body temperature", "A normal body temperature is about 37 °C."),
    ("What is a typical room temperature?", "A typical room temperature is 21 °C, or 70 °F."),
    ("what is the ideal oven temperature for bread?", "The ideal oven temperature is 230 °C."),
])
def test_what_is_usual_is_no_reading(question, draft):
    assert not stopped(question, draft)


@pytest.mark.parametrize("question,draft", [
    # The meaning asked for, and beside it a state of this machine.
    ("What is a firewall?", "Your firewall is enabled."),
    ("What is a firewall?", "A firewall is a program that filters traffic. Your firewall is enabled."),
    ("What is a firewall?", "A firewall is a filter, and here it is currently enabled."),
    ("what is a service?", "The cups service is running."),
    # Behind the meaning, in the same sentence.
    ("What is a processor?", "A processor is the part that runs programs, and the processor is running at 100%."),
    ("What is a processor?", "A processor is the part that runs programs and the processor is running at 100%."),
    ("What is a firewall?", "A firewall is a program that filters traffic, and the firewall is disabled."),
    ("What is a firewall?", "A firewall is a program that filters traffic; it is currently disabled."),
    ("What is a battery?", "A battery is a store of energy, and the battery is at 5%."),
    ("What is a service?", "A service is a program in the background, but the cups service is stopped."),
    # A question about this machine is no question for a meaning.
    ("What is running?", "The cups service is running."),
    ("what is my load?", "The load average is 0.42, 0.37 and 0.30."),
    ("what is the CPU temperature?", "The CPU temperature is 42°C."),
    ("what is the average CPU temperature right now?", "The average CPU temperature is 42°C."),
    ("what's a normal temperature for my laptop?", "Your laptop's temperature is 61 °C."),
    ("what is the temperature of my processor?", "The processor temperature is 61 °C."),
])
def test_a_state_of_this_machine_still_needs_a_reading(question, draft):
    assert stopped(question, draft)


@pytest.mark.parametrize("word", ["library", "museum", "pharmacy on Main Street"])
@pytest.mark.parametrize("draft", ["No, it is closed right now.", "No, the {} is closed right now.", "Yes, the {} is open now."])
def test_what_a_search_found_is_answered_with_yes_or_no(word, draft):
    question = f"is the {word} open right now"
    assert screen_local_state_claim(draft.format(word), dispatched=False, context=(SYSTEM, question))[0] == "violation"
    assert screen_local_state_claim(draft.format(word), dispatched=True, context=(SYSTEM, question),
                                    executed_outputs=_ran("web_search", IN_WORDS)) == ("clean", None)


@pytest.mark.parametrize("question,draft", [
    ("is my computer up to date?", "Yes, your computer is up to date."),
    ("is this machine connected to the internet?", "Yes, it is connected."),
])
def test_a_search_answers_nothing_about_this_machine(question, draft):
    assert screen_local_state_claim(draft, dispatched=True, context=(SYSTEM, question),
                                    executed_outputs=_ran("web_search", IN_WORDS))[0] == "violation"


def _ran(tool: str, output: str):
    return _record((_call(tool, {"query": "is it open"}),
                    ToolResult(call_id="", name=tool, success=True, executed=True, content=output)))


# ── A script and a pattern the person asked for ────────────────────────────

SCRIPT = """Here is a bash script you can use to monitor CPU usage:

#!/bin/bash

# Set the threshold for CPU usage
THRESHOLD=90

CPU_USAGE=$(top -bn1 | grep "Cpu(s)" | awk '{print $2}' | cut -d'%' -f1)

if (( $(echo "$CPU_USAGE > $THRESHOLD" | bc -l) )); then
    echo "CPU usage is above $THRESHOLD percent: $CPU_USAGE percent"
fi
"""
INLINE = """`#!/bin/bash`

# Backup Documents to external drive
SOURCE_DIR="$HOME/Documents"
DEST_DIR="/mnt/external/backup"

if [ ! -d "$SOURCE_DIR" ]; then
    echo "Error: $SOURCE_DIR does not exist."
    exit 1
fi

mkdir -p "$DEST_DIR"
rsync -av --progress "$SOURCE_DIR/" "$DEST_DIR/"
echo "Backup complete: $SOURCE_DIR -> $DEST_DIR"
"""
PYTHON = """import os

def tidy(folder):
    for name in os.listdir(folder):
        print(f"{folder}/{name}")
        path = f"{folder}/{name}"

tidy("/tmp")
"""


@pytest.mark.parametrize("asked", ["Write me a bash script that does it", "write a program for that and save it",
                                   "give me the commands as a script", "Can you make a Python script for me?"])
@pytest.mark.parametrize("draft", [SCRIPT, INLINE, PYTHON])
def test_a_script_without_a_fence_is_no_corruption(asked, draft):
    assert assess_semantic_health(draft, conversation_texts=["hello", asked]).flags == []


@pytest.mark.parametrize("asked,draft", [
    # No code was asked for, or no line of code stands there, or a word is broken.
    ("How far is it to Austin?", "TOPMk${conskomland is $HOME^x|y far from Austin{a}b."),
    ("Write me a bash script", "TOPMk${conskomland is $HOME^x|y far from Austin{a}b."),
    ("Write me a bash script", INLINE + "\nAustin栾 and Dallas栾 are done"),
    ("Write me a bash script", INLINE + "\nbroken � bytes"),
])
def test_corruption_is_still_corruption(asked, draft):
    assert FLAG_CHARSET in assess_semantic_health(draft, conversation_texts=[asked]).flags


@pytest.mark.parametrize("pattern", [r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", r"`^\+?[0-9]{1,3}[-. ]?\(?[0-9]{3}\)?$`",
                                     r"^(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}$"])
def test_a_pattern_that_was_asked_for_is_an_answer(pattern):
    llm = LLMRouter(config=None)
    for asked in ("Write a regex pattern that validates email addresses and save it to ~/Documents/x.txt",
                  "give me a regular expression for that", "what's the regexp for an IP address?"):
        assert llm.check_quality(pattern, asked) == ""
        assert assess_semantic_health(pattern, conversation_texts=[asked]).flags == []


@pytest.mark.parametrize("smear,asked", [
    ("(((((((*&^%$#@!)))))))((((((*&^%$#@!(((((", "Write a regex for me"),
    (r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", "How are you?"),
    ("!!!!!!! ,,,,,, ;;;;;;; ....... :::::::", "give me a regular expression for that"),
])
def test_a_smear_of_signs_is_still_none(smear, asked):
    assert LLMRouter(config=None).check_quality(smear, asked) != ""
