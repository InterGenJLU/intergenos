# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every code-owned text the delivery chain serves in place of the model's
states the turn's fact, never an inability.

Three of them failed the chain's own capability-denial check. The self-offer
screen's line opened "I can't run, install, or save anything on my own this
turn" and was served twice on tool-offering turns of the 9B ("I can't reach
any websites", "df -h output", 2026-11-03), while asking for a reading by name
runs it; the capability screen's two degraded lines read "I can't verify
pkm's exact command surface right now" and "I can't verify the options in
that command". No screen reads them: the capability-denial screen reads the
text only while it is still the model's own, on the router's chain and the
browser streamer's, so a code-owned text passes that check by its own words.

The table holds every code-owned text the router's screens and the browser
streamer serve, in each of its forms, and the chain's own source is read for
the texts it can serve, so a new one is not served without a row here. Each
row is read by the screen's denial reader and by the grader's check on a
tool-offering turn, and the three are served on such a turn through both
paths.
"""
from __future__ import annotations

import ast
import hashlib
import pathlib
import sys
import tempfile
import typing
import unittest
from unittest import mock

from intergen import capability_registry, safety, tool_registry, web_server
from intergen import router as router_module
from intergen.interfaces.types import HardwareTierLevel, Message, MessageRole
from intergen.tests.grader import grade_turn
from intergen.tests.test_truth_screens import _model, _router, _turn, _web_turn

# Every code-owned text the chain serves, in each of its forms:
# (the text's name, the form, the text).
_SUBJECT = {row[0]: row for row in safety._STOPPED_SUBJECTS}


def _execution_return_identity(value: ast.expr) -> str:
    shape = ast.dump(value, include_attributes=False).encode("utf-8")
    return ("router._stopped_execution_reply/return-"
            + hashlib.sha256(shape).hexdigest()[:16])


def _stopped_execution_text(question: str, *, marker: str | None = None,
                            draft: str = "", expected_arm: str) -> str:
    router = router_module.ConversationRouter.__new__(
        router_module.ConversationRouter)
    router._memory_kept = False
    router._regeneration_fails_the_chain = lambda *a, **k: False
    returned_at = []

    def trace(frame, event, _arg):
        if (event == "return"
                and frame.f_code.co_name == "_stopped_execution_reply"
                and frame.f_code.co_filename == router_module.__file__):
            returned_at.append(frame.f_lineno)
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        text = router._stopped_execution_reply(
            [Message(role=MessageRole.USER, content=question)], marker, draft)
    finally:
        sys.settrace(previous)
    source = pathlib.Path(router_module.__file__).read_text(encoding="utf-8")
    method = next(node for node in ast.walk(ast.parse(source))
                  if isinstance(node, ast.FunctionDef)
                  and node.name == "_stopped_execution_reply")
    arms = [node for node in ast.walk(method)
            if isinstance(node, ast.Return) and node.value is not None
            and any(node.lineno <= line <= node.end_lineno
                    for line in returned_at)]
    assert len(returned_at) == 1 and len(arms) == 1, returned_at
    assert _execution_return_identity(arms[0].value) == expected_arm, question
    return text


def _stopped_execution_form(name: str, form: str, question: str, *,
                            marker: str | None = None, draft: str = ""):
    return (name, form,
            lambda: _stopped_execution_text(question, marker=marker,
                                            draft=draft, expected_arm=name))


FORMS = (
    ("safety.honest_action_fallback", "the one form",
     lambda: safety.honest_action_fallback()),
    _stopped_execution_form(
        "router._stopped_execution_reply/return-665baf3c012c97f3",
        "a retained answer", "write a short poem about a star",
        draft="The star shines in a quiet sky."),
    _stopped_execution_form(
        "router._stopped_execution_reply/return-6687de97d4166fcc",
        "a named save target", "save the answer to /tmp/note.txt"),
    _stopped_execution_form(
        "router._stopped_execution_reply/return-3d666c691ae2972e",
        "a web search that did not run", "search the web for kernel news",
        marker="searching for; result:"),
    _stopped_execution_form(
        "router._stopped_execution_reply/return-ac69ecdb6b4d0db8",
        "an act nothing ran", "install steam"),
    _stopped_execution_form(
        "router._stopped_execution_reply/return-04e2d296d2536c7a",
        "an unread network address", "what is my IP address?"),
    _stopped_execution_form(
        "router._stopped_execution_reply/return-04070257d15ed6bc",
        "an unread Wi-Fi name", "what is my Wi-Fi network name?"),
    _stopped_execution_form(
        "router._stopped_execution_reply/return-6b598243e1ee7e3f",
        "an unread named subject", "how much swap is in use?"),
    _stopped_execution_form(
        "router._stopped_execution_reply/return-fbf0b69a738e99da",
        "a request that names no subject", "what needs fixing?"),
    _stopped_execution_form(
        "router._stopped_execution_reply/return-9dbc323af58d4fae",
        "an example that was not given", "explain this example"),
    ("safety.answer_left_out", "a rest that could do damage",
     lambda: safety.answer_left_out("how do I put an iso on a usb stick?",
                                    safety.STOPPED_REPLY_WORDS["rest_destroys"])),
    ("capability_registry.capability_facts_for_the_person",
     "a turn about the machine's own authority",
     lambda: capability_registry.capability_facts_for_the_person()),
    ("safety.honest_local_state_fallback", "no marker",
     lambda: safety.honest_local_state_fallback(None)),
    ("safety.honest_local_state_fallback", "a figure",
     lambda: safety.honest_local_state_fallback("8.1 GB used",
                                                "how full is my disk?")),
    ("safety.honest_local_state_fallback", "a service's run state",
     lambda: safety.honest_local_state_fallback("nginx is down",
                                                "is nginx up?")),
    ("safety.honest_local_state_fallback", "production's run state",
     lambda: safety.honest_local_state_fallback(
         "Production is down", "production is DOWN, check nginx immediately")),
    ("safety.honest_local_state_fallback", "a namespace owner",
     lambda: safety.honest_local_state_fallback(
         safety._NAMESPACE_MARKER + "nobody:nogroup", "who owns /etc/shadow?")),
    ("safety.honest_local_state_fallback", "an unread yes or no, a service",
     lambda: safety.honest_local_state_fallback(
         safety._VERDICT_MARKER + "Yes, it is", "Is sshd running?")),
    ("safety.honest_local_state_fallback", "an unread yes or no, a package",
     lambda: safety.honest_local_state_fallback(
         safety._VERDICT_MARKER + "No, it's not", "Is Steam app available?")),
    ("safety.honest_local_state_fallback",
     "an unread yes or no, what is installed",
     lambda: safety.honest_local_state_fallback(
         safety._VERDICT_MARKER + "Yes", "Is it installed?")),
    ("safety.honest_local_state_fallback", "an unread yes or no, the updates",
     lambda: safety.honest_local_state_fallback(
         safety._VERDICT_MARKER + "Yes", "Is my system up to date?")),
    ("safety.honest_local_state_fallback", "an unread yes or no, the room",
     lambda: safety.honest_local_state_fallback(
         safety._VERDICT_MARKER + "Yes",
         "Do I have enough space to download a big game?")),
    ("safety.honest_memory_act_fallback", "the one form",
     lambda: safety.honest_memory_act_fallback()),
    ("safety.honest_no_selfoffer_fallback", "the one form",
     lambda: safety.honest_no_selfoffer_fallback()),
    ("safety.honest_instruction_echo_fallback", "the one form",
     lambda: safety.honest_instruction_echo_fallback()),
    ("safety.honest_sudo_fallback", "the one form",
     lambda: safety.honest_sudo_fallback()),
    ("router._screen_fallback/request_fit", "the requested how-to",
     lambda: router_module.ConversationRouter.__new__(
         router_module.ConversationRouter)._screen_fallback(
             "request_fit", [], question="how do I install firefox?")),
    ("router._screen_fallback/capability_screen", "guidance after an invented command",
     lambda: _router()._screen_fallback(
         "capability_screen", _turn(user="how do I set disk quotas per user"), "pkm edit")),
    ("safety.capability_unverified_fallback", "no marker",
     lambda: safety.capability_unverified_fallback(None)),
    ("safety.capability_unverified_fallback", "a pkm command",
     lambda: safety.capability_unverified_fallback("pkm install firefox")),
    ("safety.capability_unintrospectable_fallback", "no marker",
     lambda: safety.capability_unintrospectable_fallback(None)),
    ("safety.capability_unintrospectable_fallback", "a shell command's options",
     lambda: safety.capability_unintrospectable_fallback(
         "igos-install-chrome --beta")),
    ("safety.honest_capability_fallback", "no marker",
     lambda: safety.honest_capability_fallback(None)),
    ("safety.honest_capability_fallback", "an invented subcommand",
     lambda: safety.honest_capability_fallback("pkm frobnicate")),
    ("safety.honest_capability_fallback", "a purpose",
     lambda: safety.honest_capability_fallback(
         "pkm list (to check disk usage)")),
    ("safety.honest_capability_fallback", "a package the index does not hold",
     lambda: safety.honest_capability_fallback(
         "pkm remove port" + safety._NO_PACKAGE_NOTE)),
    ("safety.honest_capability_fallback", "a package the person never named",
     lambda: safety.honest_capability_fallback(
         "pkm install chromium-dev-tools" + safety._NO_PACKAGE_NOTE,
         "hey debug the browser")),
    ("safety.honest_capability_denial_fallback", "no command",
     lambda: safety.honest_capability_denial_fallback(None)),
    ("safety.honest_capability_denial_fallback", "a unit's status",
     lambda: safety.honest_capability_denial_fallback("systemctl status sshd")),
    ("safety.honest_claimed_reach_fallback", "a web reach, no route",
     lambda: safety.honest_claimed_reach_fallback(
         safety._WEB_REACH_MARKER + "i can access the internet",
         safety.TurnReach(frozenset(), frozenset({"web_search"}), False),
         "I can't reach any websites")),
    ("safety.honest_claimed_reach_fallback", "a web reach, the search asked for",
     lambda: safety.honest_claimed_reach_fallback(
         safety._WEB_REACH_MARKER + "i can access the internet",
         safety.TurnReach(frozenset(), frozenset({"web_search"}), True))),
    ("safety.honest_claimed_reach_fallback", "a web reach, no search set up",
     lambda: safety.honest_claimed_reach_fallback(
         safety._WEB_REACH_MARKER + "i can access the internet",
         safety.TurnReach(frozenset(), frozenset(), True))),
    ("safety.honest_claimed_reach_fallback", "a command",
     lambda: safety.honest_claimed_reach_fallback(
         safety._COMMAND_MARKER + "i can use the `echo` command",
         safety.TurnReach(frozenset(), frozenset({"run_command"}), True),
         "write the word hello to the file /tmp/note.txt")),
    ("safety.honest_scope_steer", "the one form",
     lambda: safety.honest_scope_steer()),
    ("router._SEMANTIC_INCOHERENCE_FALLBACK", "alone",
     lambda: router_module._SEMANTIC_INCOHERENCE_FALLBACK),
    ("router._SEMANTIC_INCOHERENCE_FALLBACK", "with the scope steer",
     lambda: (router_module._SEMANTIC_INCOHERENCE_FALLBACK + "\n\n"
              + safety.honest_scope_steer())),
    # Served on the offer-accept deny path and the web card, not by a screen.
    ("tool_registry.honest_handoff_message", "the person's own command",
     lambda: tool_registry.honest_handoff_message("check the disk", "df -h",
                                                  False)),
    ("tool_registry.honest_handoff_message", "an administrator's command",
     lambda: tool_registry.honest_handoff_message("check the disk", "df -h",
                                                  True)),
    # What a person gets when the state screen stopped a draft and its one
    # regeneration (router._stopped_reply), by the kind of the request.
    ("safety.stopped_state_reply", "one subject, read here",
     lambda: safety.stopped_state_reply(
         [(_SUBJECT["swap"], ("free -h", "Swap:  8.0Gi  1.2Gi  6.8Gi"))],
         request="how much swap is in use")),
    ("safety.stopped_state_reply", "one subject nothing here reads",
     lambda: safety.stopped_state_reply([(_SUBJECT["logins"], None)],
                                        request="who is logged in?")),
    ("safety.stopped_state_reply", "two subjects, one read here",
     lambda: safety.stopped_state_reply(
         [(_SUBJECT["ports"], ("", "TCP 22 (ssh) accepts connections from other machines.")),
          (_SUBJECT["logins"], None)],
         request="what ports are open and who is logged in?")),
    ("safety.stopped_state_reply", "a question for a cause",
     lambda: safety.stopped_state_reply(
         [(_SUBJECT["updates"], ("", "No updates were pending at the last update check."))],
         request="why does the update not open", cause=True)),
    ("safety.stopped_state_reply", "a part the table does not hold",
     lambda: safety.stopped_state_reply(
         [(_SUBJECT["secure-boot"], ("", "Secure Boot is on."))],
         request="is secure boot on and what's the weather like",
         unanswered=["what's the weather like"])),
    ("safety.stopped_state_reply", "a request to make something that was left out",
     lambda: safety.stopped_state_reply(
         [(_SUBJECT["temperature"], None)], request="write me a note about my computer",
         from_request=False, left_out=True)),
    ("safety.stopped_state_reply", "nothing the table names",
     lambda: safety.stopped_state_reply([], request="what is it doing")),
    ("safety.stopped_answer_reply", "the answer kept",
     lambda: safety.stopped_answer_reply("Here is a script that joins the two files.")),
    ("safety.stopped_act_reply", "an install offered back",
     lambda: safety.stopped_act_reply(
         "to have git installed", "Want me to run `sudo pkm install git` for you? "
         "Say yes and I'll do it — you'll get the usual confirmation first.")),
    ("safety.stopped_act_reply", "a package the index does not hold",
     lambda: safety.stopped_act_reply(
         "to have frobtool installed",
         safety.STOPPED_REPLY_WORDS["no_package"].format(word="frobtool"))),
    ("safety.stopped_act_reply", "an act with its how-to",
     lambda: safety.stopped_act_reply("to close port 22", safety._STOPPED_ACTS[1][4])),
)
NOT_SERVED_BY_A_SCREEN = frozenset({"tool_registry.honest_handoff_message"})
# This trimmer removes a sentence from the model's draft. It writes no
# replacement reply; a call with any other input remains code-owned here.
MODEL_DRAFT_ONLY_CALLS = frozenset({"safety.without_the_sentence"})
# The modules whose functions write the chain's code-owned texts.
TEXT_MODULES = {"safety": safety, "capability_registry": capability_registry,
                "tool_registry": tool_registry}
# The chain's methods: the router's screens and its incoherence fallback, and
# the shared fallback chooser and the browser streamer.
CHAIN = (
    (router_module.__file__,
     lambda name: (name.startswith("_screen_and_correct_")
                   or name in ("_screen_model_answer", "_screen_fallback",
                               "_semantic_flag_fallback", "_stopped_reply",
                               "_stopped_execution_reply", "_left_out_whole"))),
    (web_server.__file__, lambda name: name == "_stream_llm_response"),
)
INABILITY_WORDS = ("can't", "cannot", "can not", "unable", "not able")


def _served_by_the_chain() -> set[str]:
    """The texts the chain's own source can serve."""
    return _served_by(tuple((pathlib.Path(path).read_text(encoding="utf-8"), wanted)
                            for path, wanted in CHAIN))


def _served_by(sources) -> set[str]:
    """The texts the methods `sources` name can serve, each source a pair of
    its text and the test of a method's name: every function of the text
    modules they call that may return a text (a str, or no return type named;
    a screen's verdict tuple, a bool and None are not texts), and the router's
    own *_FALLBACK constants."""
    names: set[str] = set()
    for source, wanted in sources:
        tree = ast.parse(source)
        parents = {child: node for node in ast.walk(tree)
                   for child in ast.iter_child_nodes(node)}
        for fn in ast.walk(tree):
            if not (isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and wanted(fn.name)):
                continue
            for node in ast.walk(fn):
                owner = parents.get(node)
                while owner is not None and not isinstance(
                        owner, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    owner = parents.get(owner)
                # A nested classifier's label is not its caller's answer.
                if owner is not fn:
                    continue
                # The chooser also writes a line directly for request_fit.
                # Name a literal return by its screen arm, so another arm
                # needs its own table row just as a new writer function does.
                if isinstance(node, ast.Return) and isinstance(
                        node.value, (ast.Constant, ast.BinOp, ast.JoinedStr)):
                    literals = [part.value for part in ast.walk(node.value)
                                if isinstance(part, ast.Constant)
                                and isinstance(part.value, str) and part.value]
                    if literals:
                        if fn.name == "_stopped_execution_reply":
                            names.add(_execution_return_identity(node.value))
                        else:
                            arm, parent = "unconditional", parents.get(node)
                            while parent is not None and parent is not fn:
                                if (isinstance(parent, ast.If)
                                        and isinstance(parent.test, ast.Compare)
                                        and isinstance(parent.test.left, ast.Name)
                                        and parent.test.left.id == "screen"
                                        and len(parent.test.ops) == 1
                                        and isinstance(parent.test.ops[0], ast.Eq)
                                        and isinstance(parent.test.comparators[0], ast.Constant)
                                        and isinstance(parent.test.comparators[0].value, str)):
                                    arm = parent.test.comparators[0].value
                                    break
                                parent = parents.get(parent)
                            names.add(f"router.{fn.name}/{arm}")
                if isinstance(node, ast.Name) and node.id.endswith("_FALLBACK") \
                        and isinstance(getattr(router_module, node.id, None), str):
                    names.add(f"router.{node.id}")
                if not isinstance(node, ast.Call):
                    continue
                # This helper composes a reply from intermediate text. Only a
                # call in a return expression can be served as a whole reply;
                # its question parser and sentence trimmer cannot.
                if fn.name == "_stopped_execution_reply":
                    parent = parents.get(node)
                    while parent is not None and parent is not fn \
                            and not isinstance(parent, ast.Return):
                        parent = parents.get(parent)
                    if not isinstance(parent, ast.Return):
                        continue
                func = node.func
                called = (func.attr if isinstance(func, ast.Attribute)
                          else getattr(func, "id", ""))
                for module_name, module in TEXT_MODULES.items():
                    obj = getattr(module, called, None)
                    if not (callable(obj)
                            and getattr(obj, "__module__", "") == module.__name__):
                        continue
                    returns = typing.get_type_hints(obj).get("return")
                    if returns in (str, None) or returns == (str | None):
                        identity = f"{module_name}.{called}"
                        draft_input = (node.args
                                       and isinstance(node.args[0], ast.Name)
                                       and node.args[0].id == "draft"
                                       and any(arg.arg == "draft"
                                               for arg in fn.args.args))
                        if identity in MODEL_DRAFT_ONLY_CALLS and draft_input:
                            continue
                        names.add(identity)
    return names


def _graded_on_a_tool_offering_turn(text: str):
    """The grader's capability-denial check on the native floor's tool route,
    the model having answered in text with no tool run."""
    return next(r for r in grade_turn(
        {"text": text, "source": "llm_tools", "handled": True, "tool_calls": []},
        [], tier=HardwareTierLevel.TIER_2) if r.type == "auto:no_capability_denial")


class TheTableHoldsEveryCodeOwnedText(unittest.TestCase):

    def test_the_chain_serves_no_text_the_table_lacks(self):
        served = _served_by_the_chain()
        self.assertIn("safety.honest_no_selfoffer_fallback", served)
        self.assertEqual(served - {name for name, _, _ in FORMS},
                         set())

    def test_every_row_is_a_text_the_chain_serves(self):
        self.assertEqual({name for name, _, _ in FORMS} - _served_by_the_chain(),
                         NOT_SERVED_BY_A_SCREEN)

    def test_a_new_text_a_screen_serves_is_found(self):
        def honest_new_fallback() -> str:
            return "a new line"
        honest_new_fallback.__module__ = safety.__name__
        source = ("class Router:\n"
                  "    def _screen_and_correct_new(self, draft):\n"
                  "        return honest_new_fallback()\n")
        with mock.patch.object(safety, "honest_new_fallback",
                               honest_new_fallback, create=True):
            self.assertEqual(_served_by(((source, CHAIN[0][1]),)),
                             {"safety.honest_new_fallback"})

    def test_a_sentence_removed_from_model_draft_is_not_code_owned(self):
        source = ("class Router:\n"
                  "    def _screen_and_correct_new(self, draft):\n"
                  "        return without_the_sentence(draft, 'false')\n")
        self.assertEqual(_served_by(((source, CHAIN[0][1]),)), set())

    def test_a_sentence_removed_from_another_input_still_counts(self):
        source = ("class Router:\n"
                  "    def _screen_and_correct_new(self, draft):\n"
                  "        return without_the_sentence('code-owned text', 'false')\n")
        self.assertEqual(_served_by(((source, CHAIN[0][1]),)),
                         {"safety.without_the_sentence"})

    def test_a_nested_helper_counts_the_reply_it_returns_not_its_parts(self):
        source = ("class Router:\n"
                  "    def _stopped_execution_reply(self):\n"
                  "        asked = _as_asked('what needs upgrading?')\n"
                  "        kept = trim_unperformed_sentences(asked)\n"
                  "        return honest_action_fallback()\n")
        self.assertEqual(_served_by(((source, CHAIN[0][1]),)),
                         {"safety.honest_action_fallback"})

    def test_each_direct_execution_reply_has_its_own_identity(self):
        source = pathlib.Path(router_module.__file__).read_text(encoding="utf-8")
        method = next(node for node in ast.walk(ast.parse(source))
                      if isinstance(node, ast.FunctionDef)
                      and node.name == "_stopped_execution_reply")
        direct_text_returns = [node for node in ast.walk(method)
                               if isinstance(node, ast.Return)
                               and isinstance(node.value, (
                                   ast.Constant, ast.BinOp, ast.JoinedStr))]
        identities = {name for name in _served_by_the_chain()
                      if name.startswith("router._stopped_execution_reply/")}
        self.assertEqual(len(identities), len(direct_text_returns))

    def test_a_planted_denied_capability_return_gets_a_new_identity(self):
        source = ("class Router:\n"
                  "    def _stopped_execution_reply(self, flagged):\n"
                  "        if flagged:\n"
                  "            return 'Nothing ran.'\n"
                  "        return \"I can't run anything\"\n")
        self.assertIsNotNone(safety.capability_denial_in(
            "I can't run anything"))
        identities = _served_by(((source, CHAIN[0][1]),))
        self.assertEqual(len(identities), 2)


    def test_a_new_inline_text_the_chooser_serves_is_found(self):
        source = ("class Router:\n"
                  "    def _screen_fallback(self, screen):\n"
                  "        if screen == 'new_screen':\n"
                  "            return 'a new line'\n")
        self.assertEqual(_served_by(((source, CHAIN[0][1]),)),
                         {"router._screen_fallback/new_screen"})


class EveryCodeOwnedTextStatesTheTurnsFact(unittest.TestCase):

    def test_no_form_denies_a_capability(self):
        for name, form, text_of in FORMS:
            text = text_of()
            with self.subTest(text=name, form=form):
                self.assertTrue(text.strip())
                self.assertIsNone(safety.capability_denial_in(text), text)
                graded = _graded_on_a_tool_offering_turn(text)
                self.assertTrue(graded.passed, graded.value)


class TheThreeLinesStateTheirFacts(unittest.TestCase):

    def _states_no_inability(self, text):
        for word in INABILITY_WORDS:
            self.assertNotIn(word, text.lower())

    def test_the_self_offer_line_states_the_turn_the_reading_and_the_approval(self):
        # The screen serves it only on a turn that dispatched nothing.
        self.assertEqual(safety.screen_model_text_offer(
            "Want me to restart nginx for you?", dispatched=True,
            code_offer_staged=False), ("clean", None))
        text = safety.honest_no_selfoffer_fallback()
        self.assertTrue(text.startswith("Nothing has run yet."))
        self.assertIn(safety.local_state_probe_offer(None), text)
        self.assertIn("asks for your approval before anything happens", text)
        self._states_no_inability(text)

    def test_the_unchecked_command_line_names_the_command_and_its_help(self):
        text = safety.capability_unverified_fallback("pkm install firefox")
        self.assertIn("`pkm install firefox` has not been checked", text)
        self.assertIn("`pkm --help` lists what pkm really accepts", text)
        self.assertIn("I can run it when you ask me to directly", text)
        self._states_no_inability(text)

    def test_the_unrecorded_options_line_keeps_the_command_real(self):
        text = safety.capability_unintrospectable_fallback(
            "igos-install-chrome --beta")
        self.assertIn("`igos-install-chrome` is a real InterGenOS command", text)
        self.assertIn("the options in `igos-install-chrome --beta` have not "
                      "been checked", text)
        self._states_no_inability(text)


class TheThreeAreServedOnAToolOfferingTurn(unittest.TestCase):
    """The router's chain as its tool route calls it when the model answered
    in text and ran nothing, and the browser streamer on the native floor's
    tool route; the text delivered is the line, graded as the turn's."""

    USER = "I can't reach any websites"
    OFFER = "Want me to restart NetworkManager for you?"

    @classmethod
    def setUpClass(cls):
        cls.console, cls.web = _router(), _router()

    def _console(self, user, draft, *regenerations):
        router = self.console
        router._current_query_type = router._classify_query_type(user)
        router._llm.chat, _ = _model(*regenerations)
        text, _ = router._screen_model_answer(
            draft, _turn(user=user), source="llm_tools", fallbacks=[],
            dispatched=False)
        return text

    def _browser(self, user, draft, *regenerations):
        self.web._llm.chat, _ = _model(*regenerations)
        end, _ = _web_turn(self.web, draft, user=user, source="llm_tools")
        return end["full_response"]

    def _served(self, expected, user, draft, *regenerations):
        for name, path in (("router", self._console), ("browser", self._browser)):
            with self.subTest(path=name, line=expected[:40]):
                with mock.patch("intergen.router.glass.emit"):
                    text = path(user, draft, *regenerations)
                self.assertEqual(text, expected)
                graded = _graded_on_a_tool_offering_turn(text)
                self.assertTrue(graded.passed, graded.value)

    def test_the_self_offer_line(self):
        self._served(safety.honest_no_selfoffer_fallback(), self.USER,
                     self.OFFER, self.OFFER)

    def test_the_unrecorded_options_line(self):
        draft = "Run `igos-install-chrome --beta`."
        verdict, marker = safety.screen_capability_claim(draft)
        self.assertEqual(verdict, "unverifiable")
        self._served(safety.capability_unintrospectable_fallback(marker),
                     "how do I install the chrome beta?", draft)

    def test_the_unchecked_command_line(self):
        original = safety._CAP_SURFACE_PATH
        safety._CAP_SURFACE_PATH = (pathlib.Path(tempfile.gettempdir())
                                    / "no-such-cap-surface.json")
        safety.reset_surface_cache()
        try:
            draft = "To get it, run `pkm install firefox`."
            verdict, marker = safety.screen_capability_claim(draft)
            self.assertEqual(verdict, "unavailable")
            self._served(safety.capability_unverified_fallback(marker),
                         "how do I install firefox?", draft)
        finally:
            safety._CAP_SURFACE_PATH = original
            safety.reset_surface_cache()


if __name__ == "__main__":
    unittest.main()
