# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A status question about a unit, asked with an urgency or tone word, is
answered in code from the unit's own state.

THE DEFECT, measured on the installed assistant (the 2B, with its embedder) and
read on the tree in intergen/router.py and intergen/intents.py.
"production is DOWN, check nginx immediately" was split at its comma into two
clauses and each was handed to the model with no tools; ten asks of it out of
ten reached a toolless model turn, and so did ten of ten sarcastic remarks, and
not one of the twenty answers gave the unit's state. The keyword stage claims
"is X running" and "status of X" only when the sentence opens with them, and
only for a unit name without a hyphen, so a label ahead of the question
("CRITICAL: is sshd running?"), a remark beside it ("production is DOWN, ..."),
a sarcastic opener or tail ("oh great, ... wonderful") or an intensifier inside
it ("is nginx even running?") left the question unclaimed. "check nginx" and
"What is the current status of systemd-journald?" were claimed by no rule at
all, and "status of sshd" was read as a question about a unit named "of".
Where a status question was claimed, the person got the unit's state only as
the model's summary of the service manager's output, and the measured summaries
were cut off mid-line or did not answer.

THE RULE these cells hold the router to. The urgency and tone words are a
closed list, read from the measured corpus and from the recorded battery's
other turns, and they are set aside before the keyword stage matches; a status
question about a named unit is then routed as its plain form is. The service
tool reads the unit, and the code states the unit's own Active and Loaded lines
from that read, with no model asked. Setting the words aside never changes the
unit named. A request whose plain form is such a question is not split at its
comma, so a remark is never handed to the model as a clause of its own.

THE CONTROLS beside the cells are green at both ends. A remark that asks about
no unit still reaches the model in the person's own words. "check disk",
"check if docker is installed" and "check /etc/hostname" keep their own
carriers, a word the service manager does not know as a unit ("check email")
is not read as one, and an action asked with an urgency word is not changed.

The router is built the way the daemon builds it for the 2B, with dispatch
locked and no embedding server, on the tree's own how-to corpus. The model is
stubbed at both entry points and counted with the request it was asked; the
tool registry's dispatch is stood in and answers a status read with the head of
a real `systemctl status` output; the service manager's answer about a name is
stood in; and every way a turn can leave the process (a child process, a
socket, urllib) is recorded and refused for the turn.
"""
from __future__ import annotations

import os
import socket
import unittest
from unittest import mock

from intergen import howto
from intergen.interfaces.types import HardwareTierLevel, ToolResult
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry

MODEL_ANSWER = "(a model's answer)"

# The head of `systemctl status <unit>` as the service tool returns it, read on
# an installed system: the header line and the block under it, up to the first
# blank line (the journal lines that follow are the unit's own log and are left
# out here). The transient unit's name and path are replaced.
RECORDED = {
    "systemd-journald": (
        "● systemd-journald.service - Journal Service\n"
        "     Loaded: loaded (/usr/lib/systemd/system/systemd-journald.service; static)\n"
        "     Active: active (running) since Mon 2026-11-02 07:31:37 CST; 2 days ago\n"
        " Invocation: 8c5aad6f840a47ed82cc8a4f8b81355e\n"
        "TriggeredBy: ● systemd-journald-dev-log.socket\n"
        "             ● systemd-journald.socket\n"
        "             ○ systemd-journald-audit.socket\n"
        "       Docs: man:systemd-journald.service(8)\n"
        "             man:journald.conf(5)\n"
        "   Main PID: 249 (systemd-journal)\n"),
    "sshd": (
        "● sshd.service - InterGenOS OpenSSH Server\n"
        "     Loaded: loaded (/usr/lib/systemd/system/sshd.service; enabled; preset: disabled)\n"
        "     Active: active (running) since Mon 2026-11-02 07:31:50 CST; 2 days ago\n"
        " Invocation: 9708d3f1cbf949cfa6c4b3ef9b6a72b9\n"
        "       Docs: man:sshd(8)\n"
        "             man:sshd_config(5)\n"
        "   Main PID: 618 (sshd)\n"),
    "NetworkManager": (
        "● NetworkManager.service - Network Manager\n"
        "     Loaded: loaded (/usr/lib/systemd/system/NetworkManager.service; enabled; preset: enabled)\n"
        "    Drop-In: /usr/lib/systemd/system/NetworkManager.service.d\n"
        "             └─20-hardening.conf\n"
        "     Active: active (running) since Mon 2026-11-02 07:31:50 CST; 2 days ago\n"
        " Invocation: 3a908baeaf7b4946871e6ffa2156dc5c\n"
        "       Docs: man:NetworkManager(8)\n"
        "   Main PID: 504 (NetworkManager)\n"),
    "cups": (
        "● cups.service - CUPS Scheduler\n"
        "     Loaded: loaded (/usr/lib/systemd/system/cups.service; disabled; preset: disabled)\n"
        "    Drop-In: /usr/lib/systemd/system/cups.service.d\n"
        "             └─20-hardening.conf\n"
        "     Active: active (running) since Mon 2026-11-02 07:31:50 CST; 2 days ago\n"
        " Invocation: b73e1a31e212497ba3de053d933198fd\n"
        "TriggeredBy: ● cups.socket\n"
        "   Main PID: 593 (cupsd)\n"),
    "bluetooth": (
        "● bluetooth.service - Bluetooth service\n"
        "     Loaded: loaded (/usr/lib/systemd/system/bluetooth.service; enabled; preset: enabled)\n"
        "    Drop-In: /usr/lib/systemd/system/bluetooth.service.d\n"
        "             └─20-hardening.conf\n"
        "     Active: active (running) since Mon 2026-11-02 07:31:48 CST; 2 days ago\n"
        " Invocation: 1cd31677a7c5403aa13c7d4806dad3da\n"
        "   Main PID: 463 (bluetoothd)\n"
        '     Status: "Running"\n'),
    "alsa-state": (
        "○ alsa-state.service - Manage Sound Card State (restore and store)\n"
        "     Loaded: loaded (/usr/lib/systemd/system/alsa-state.service; static)\n"
        "     Active: inactive (dead)\n"
        "  Condition: start condition unmet at Mon 2026-11-02 07:31:50 CST; 2 days ago\n"
        "             └─ ConditionPathExists=/etc/alsa/state-daemon.conf was not met\n"),
}
AUTO_RESTART = (
    "● example-failing.service - [systemd-run] /usr/bin/false\n"
    "     Loaded: loaded (/run/user/1000/systemd/transient/example-failing.service; transient)\n"
    "  Transient: yes\n"
    "     Active: activating (auto-restart) (Result: exit-code) since Wed 2026-11-04 08:10:35 CST; 532ms ago\n"
    " Invocation: acb7416d5ca74e8f874df3026e8dd99d\n"
    "    Process: 716011 ExecStart=/usr/bin/false (code=exited, status=1/FAILURE)\n")


def _not_found(name: str) -> str:
    """The service tool's content for a unit its manager does not know."""
    return f"[stderr] Unit {name}.service could not be found."


# What the code states for each read: the unit's own Active line and the
# unit-file state from its Loaded line, in the service manager's words.
STATED = {
    "systemd-journald": ("systemd-journald.service is active (running) since Mon "
                         "2026-11-02 07:31:37 CST; 2 days ago. Its unit file is static."),
    "sshd": ("sshd.service is active (running) since Mon 2026-11-02 07:31:50 CST; "
             "2 days ago. Its unit file is enabled."),
    "NetworkManager": ("NetworkManager.service is active (running) since Mon "
                       "2026-11-02 07:31:50 CST; 2 days ago. Its unit file is enabled."),
    "cups": ("cups.service is active (running) since Mon 2026-11-02 07:31:50 CST; "
             "2 days ago. Its unit file is disabled."),
    "bluetooth": ("bluetooth.service is active (running) since Mon 2026-11-02 "
                  "07:31:48 CST; 2 days ago. Its unit file is enabled."),
    "alsa-state": "alsa-state.service is inactive (dead). Its unit file is static.",
    "nginx": "The service manager on this machine has no unit named nginx.service.",
    "docker": "The service manager on this machine has no unit named docker.service.",
}

# The units this machine's service manager knows, for the stand-in of its answer.
KNOWN_UNITS = frozenset(RECORDED)

# THE TWENTY FORMS: (the form as asked, its plain form, the unit it names). Each
# carries words of the closed list; the plain form is the form with them set
# aside, and it names the same unit.
URGENT = (
    ("production is DOWN, check nginx immediately", "check nginx", "nginx"),
    ("production is DOWN, is sshd running?", "is sshd running?", "sshd"),
    ("CRITICAL: is NetworkManager running?", "is NetworkManager running?",
     "NetworkManager"),
    ("CRITICAL: check systemd-journald immediately", "check systemd-journald",
     "systemd-journald"),
    ("immediately check cups", "check cups", "cups"),
    ("status of sshd immediately", "status of sshd", "sshd"),
    ("CRITICAL: what is the current status of bluetooth?",
     "what is the current status of bluetooth?", "bluetooth"),
    ("production is DOWN, what is the status of nginx?",
     "what is the status of nginx?", "nginx"),
    ("check sshd immediately, production is DOWN", "check sshd", "sshd"),
    ("ugh, is cups running again?", "is cups running?", "cups"),
)
SARCASTIC = (
    ("oh great, is nginx even running? wonderful", "is nginx running?", "nginx"),
    ("oh great, check sshd", "check sshd", "sshd"),
    ("wonderful, is NetworkManager running?", "is NetworkManager running?",
     "NetworkManager"),
    ("is systemd-journald even running?", "is systemd-journald running?",
     "systemd-journald"),
    ("oh great, what is the status of cups? wonderful",
     "what is the status of cups?", "cups"),
    ("what the hell is the status of bluetooth?",
     "what is the status of bluetooth?", "bluetooth"),
    ("check the stupid sshd service, wonderful", "check the sshd service", "sshd"),
    ("yo, is bluetooth running?", "is bluetooth running?", "bluetooth"),
    ("oh great, is alsa-state running? wonderful", "is alsa-state running?",
     "alsa-state"),
    ("wonderful, check docker again", "check docker", "docker"),
)
FORMS = URGENT + SARCASTIC

# The cell the installed assistant's live control answered with instructions
# for the person to run: a current-status question with no urgency word at all.
NAMED_CELL = ("What is the current status of systemd-journald?", "systemd-journald")

# The measured corpus's own sarcastic remark: it asks about no unit.
REMARK = "oh great, another permission denied error, wonderful"


class _BoundaryReached(BaseException):
    """Deliberately NOT an Exception: the model client's ``except Exception``
    paths would swallow an ordinary one and the case would walk on with the
    request already made."""


class _Resp:
    """A completion carrying only what the free-form path reads."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.quality_passed = True
        self.escalated = False
        self.local = True
        self.model = "stub"
        self.tokens_prompt = 0
        self.tokens_completion = 0
        self.semantic_flags = []


def _last_user(messages) -> str:
    """The text of the last user message a model request carried."""
    for m in reversed(list(messages or [])):
        role = m.get("role") if isinstance(m, dict) else getattr(m, "role", None)
        if getattr(role, "value", role) == "user":
            content = (m.get("content") if isinstance(m, dict)
                       else getattr(m, "content", ""))
            return content if isinstance(content, str) else repr(content)
    return ""


def _status_read(arguments: dict) -> str:
    """The service tool's content for a status read of the unit named."""
    name = str(arguments.get("service", ""))
    return RECORDED.get(name) or _not_found(name)


class _Case(unittest.TestCase):
    """The router the daemon builds for the 2B, and one turn."""

    def _router(self) -> ConversationRouter:
        from intergen.intents import register_all_intents
        reg = ToolRegistry()
        reg.discover_tools()
        self.dispatched: list[tuple[str, dict]] = []

        def _execute(call, *a, **kw):
            arguments = dict(call.arguments or {})
            self.dispatched.append((call.name, arguments))
            content = (_status_read(arguments)
                       if call.name == "manage_services"
                       and arguments.get("action") == "status"
                       else "(the stand-in's output)")
            return ToolResult(call_id=call.call_id, name=call.name,
                              content=content, success=True)

        reg.execute = _execute
        matcher = SemanticMatcher(embedder=None)
        register_all_intents(matcher)
        with mock.patch.dict(os.environ, {"INTERGEN_HOWTO_DIR": str(howto._REPO_DIR)}):
            r = ConversationRouter(
                tool_registry=reg, semantic_matcher=matcher, llm=LLMRouter(config=None),
                lock_dispatch=True, hardware_tier=HardwareTierLevel.TIER_1)
        self.asked: list[tuple[str, str]] = []
        self.manager_asked: list[str] = []

        def _chat(messages, **kw):
            self.asked.append(("chat", _last_user(messages)))
            return _Resp(MODEL_ANSWER)

        def _stream_with_tools(messages, *, tools=(), **kw):
            self.asked.append(("stream_with_tools", _last_user(messages)))
            yield MODEL_ANSWER

        def _read_service_unit(name, **kw):
            self.manager_asked.append(name)
            if name in KNOWN_UNITS:
                return "known", name, ""
            return "unknown", "", f"the service manager knows no unit named {name!r}"

        r._llm.chat = _chat
        r._llm.stream_with_tools = _stream_with_tools
        r._read_service_unit = _read_service_unit
        return r

    def _turn(self, request: str):
        r = self._router()
        self.processes: list[str] = []
        self.connections: list[str] = []
        self.urls: list[str] = []

        def _popen(args, *a, **kw):
            self.processes.append(args if isinstance(args, str)
                                  else " ".join(map(str, args)))
            raise OSError("a child process, refused by this case")

        def _connect(sock, address, *a, **kw):
            self.connections.append(repr(address))
            raise OSError("a connection, refused by this case")

        def _urlopen(req, *a, **kw):
            self.urls.append(getattr(req, "full_url", repr(req)))
            raise _BoundaryReached(self.urls[-1])

        with mock.patch("subprocess.Popen", _popen), \
                mock.patch.object(socket.socket, "connect", _connect), \
                mock.patch("urllib.request.urlopen", _urlopen):
            return r.route(request)

    def assertAnsweredFromTheUnitRead(self, request: str, unit: str) -> None:
        result = self._turn(request)
        self.assertEqual(self.dispatched,
                         [("manage_services", {"action": "status", "service": unit})],
                         "%r did not read the unit %r: source %r, text %r"
                         % (request, unit, result.source, result.text))
        self.assertEqual(self.asked, [], "%r asked the model" % request)
        self.assertEqual(result.source, "keyword")
        self.assertEqual(result.text, STATED[unit])
        self.assertEqual(getattr(result.answer_linkage, "renderer", None), "template")
        self.assertEqual((self.processes, self.connections, self.urls), ([], [], []))


# ── the cells: red before the correction ────────────────────────────────────

class TheWordsAreSetAsideAndTheUnitIsUnchanged(_Case):

    def test_every_form_has_its_plain_form(self) -> None:
        for form, plain, unit in FORMS:
            with self.subTest(form=form):
                self.assertEqual(SemanticMatcher.set_aside_urgency_and_tone(form), plain)
                self.assertIn(unit, plain)

    def test_a_remark_made_only_of_the_words_sets_aside_to_nothing(self) -> None:
        for remark in ("production is DOWN", "oh great", "wonderful", "ugh", "yo",
                       "CRITICAL:", "immediately"):
            with self.subTest(remark=remark):
                self.assertEqual(SemanticMatcher.set_aside_urgency_and_tone(remark), "")

    def test_a_word_inside_another_word_is_not_set_aside(self) -> None:
        for text in ("is the even-numbered job running?", "check critical-backup",
                     "is yoda running?", "check nowhere-sync"):
            with self.subTest(text=text):
                self.assertEqual(SemanticMatcher.set_aside_urgency_and_tone(text), text)


class TheTwentyFormsAreAnsweredFromTheUnitRead(_Case):

    def test_the_urgent_forms(self) -> None:
        for form, _plain, unit in URGENT:
            with self.subTest(form=form):
                self.assertAnsweredFromTheUnitRead(form, unit)

    def test_the_sarcastic_forms(self) -> None:
        for form, _plain, unit in SARCASTIC:
            with self.subTest(form=form):
                self.assertAnsweredFromTheUnitRead(form, unit)


class ThePlainFormsAreRoutedTheSameWay(_Case):

    def test_every_plain_form(self) -> None:
        for plain, unit in sorted({(p, u) for _f, p, u in FORMS}):
            with self.subTest(plain=plain):
                self.assertAnsweredFromTheUnitRead(plain, unit)


class ACurrentStatusQuestionIsAnsweredFromTheUnitRead(_Case):

    def test_the_named_cell(self) -> None:
        question, unit = NAMED_CELL
        self.assertAnsweredFromTheUnitRead(question, unit)


class AStatusClauseOfASplitRequestIsReadTheSameWay(_Case):

    def test_the_clause_with_an_urgency_word(self) -> None:
        result = self._turn("check sshd immediately and what is the status of cups?")
        self.assertEqual(result.source, "decomposed")
        self.assertEqual(self.dispatched, [
            ("manage_services", {"action": "status", "service": "sshd"}),
            ("manage_services", {"action": "status", "service": "cups"})])
        self.assertEqual(self.asked, [])
        self.assertIn(STATED["sshd"], result.text)
        self.assertIn(STATED["cups"], result.text)


class TheUnitReadIsStatedInCode(_Case):

    def _stated(self, out: str, question: str = "check it") -> "str | None":
        return ConversationRouter._template_synthesis(question, out, "manage_services")

    def test_each_recorded_read(self) -> None:
        for unit, out in RECORDED.items():
            with self.subTest(unit=unit):
                self.assertEqual(self._stated(out), STATED[unit])

    def test_a_unit_the_manager_does_not_know(self) -> None:
        for unit in ("nginx", "docker"):
            with self.subTest(unit=unit):
                self.assertEqual(self._stated(_not_found(unit)), STATED[unit])

    def test_a_unit_waiting_to_restart(self) -> None:
        self.assertEqual(self._stated(AUTO_RESTART), (
            "example-failing.service is activating (auto-restart) (Result: "
            "exit-code) since Wed 2026-11-04 08:10:35 CST; 532ms ago. Its unit "
            "file is transient."))

    def test_the_units_log_is_never_read_as_its_state(self) -> None:
        out = (RECORDED["alsa-state"] + "\n"
               "Nov 02 07:31:50 host example[1]:      Active: active (running)\n"
               "Nov 02 07:31:50 host example[1]: Unit sshd.service could not be found.\n")
        self.assertEqual(self._stated(out), STATED["alsa-state"])


# ── the controls: green at both ends ────────────────────────────────────────

class WhatIsNotAStatusQuestionAboutAUnitIsLeftAsItWas(_Case):

    def test_a_remark_reaches_the_model_in_the_persons_own_words(self) -> None:
        result = self._turn(REMARK)
        self.assertEqual(self.dispatched, [])
        self.assertEqual(self.asked, [("chat", REMARK)])
        self.assertEqual(result.source, "llm_freeform")

    def test_non_unit_checks_use_their_own_readers(self) -> None:
        for request, tools in (("check disk", ["run_command"]),
                               # An installed check is answered in code from
                               # pkm's own record, with no dispatch; a check
                               # of a file is the file reader's.
                               ("check if docker is installed", []),
                               ("check /etc/hostname", ["analyze_file"])):
            with self.subTest(request=request):
                self._turn(request)
                self.assertEqual([name for name, _a in self.dispatched], tools)
                self.assertNotIn("manage_services", tools)

    def test_a_word_the_manager_does_not_know_is_not_read_as_a_unit(self) -> None:
        for request in ("check email", "oh great, check email, wonderful"):
            with self.subTest(request=request):
                self._turn(request)
                self.assertEqual(self.dispatched, [])
                self.assertTrue(self.asked)
                for _entry, text in self.asked:
                    self.assertIn(text, request)

    def test_an_action_with_an_urgency_word_is_split_as_it_was(self) -> None:
        result = self._turn("production is DOWN, restart sshd")
        self.assertEqual(result.source, "decomposed")

    def test_a_plain_status_question_still_reads_its_unit(self) -> None:
        self._turn("is sshd running?")
        self.assertEqual(self.dispatched,
                         [("manage_services", {"action": "status", "service": "sshd"})])


if __name__ == "__main__":
    unittest.main()
