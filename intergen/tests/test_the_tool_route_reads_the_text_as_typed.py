# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The model's tool route is handed the turn's text as typed, and a call it
makes from any other text is checked against the text as typed.

Layer 0 (SemanticMatcher._normalize_input) corrects words and collapses
whitespace in the text every stage reads, and the tool route handed that text
to the model as its question. On a lane that lets the model choose its own
call (dispatch unlocked) the command the model proposed from it ran as Layer 0
made it: 'what is the output of printf "a   b"' ran printf "a b", and a held
search staged the corrected question. The route is now handed the turn's text
as typed, the text the panel's stream hands its model, and a clause's question
is the run of the typed text that is the clause's words. A text the turn does
not hold as typed (a clause the decomposer composed) is handed as it stands,
and the call the model makes from it is checked: a string it carries that the
text as typed holds only as another reading is not handed to the tool, and the
person is told what was read and what was typed. On the locked posture the
model chooses no call, so nothing it was handed reaches a tool.

The registry is real and its gates run; every tool's execute is replaced by a
recorder, the review approves once, the model is a stand-in that copies the
command from what it was handed (what a live model writes is not measured
here), and no child process starts.
"""
import os
import unittest
from unittest import mock

from intergen import howto
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import HardwareTierLevel, ToolCall, ToolResult
from intergen.intents import register_all_intents
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher, typed_command_read_as
from intergen.tool_registry import ToolRegistry

FRAMES = ("try running {c}", "what is the output of {c}", "show me what {c} prints",
          "{c}", "I need the output of `{c}`", "use the shell to run {c}",
          "execute the command {c}", "run this command: {c}")
COMMANDS = ('printf "a   b"', 'grep -c "x  y" notes.txt', "ls  -la", "echo dont stop")


def _last_user(messages):
    for message in reversed(messages):
        role = getattr(getattr(message, "role", None), "value", "")
        if str(role).lower().endswith("user"):
            return getattr(message, "content", "") or ""
    return ""


class _Turns:
    """A router over the real registry and matcher, its tools recorded, its
    model a stand-in that proposes the run tool with ``command`` exactly as it
    appears in what it was handed: the typed form if that is there, else the
    form Layer 0 makes of it, else no call."""

    def __init__(self, locked, command=None, call=None):
        self.runs, self.calls, self.handed, self.reviews = [], [], [], []
        registry = ToolRegistry()
        registry.discover_tools()
        for name in list(registry.get_all_names()):
            registry.get_tool(name).execute = self._recorder(name)
        matcher = SemanticMatcher(embedder=None)
        register_all_intents(matcher)
        with mock.patch.dict(os.environ, {"INTERGEN_HOWTO_DIR": str(howto._REPO_DIR)}):
            self.router = ConversationRouter(
                tool_registry=registry, semantic_matcher=matcher,
                llm=LLMRouter(config=None), lock_dispatch=locked,
                hardware_tier=HardwareTierLevel.TIER_2)
        self.command, self.call = command, call
        model = self.router._llm
        model.stream_with_tools = self._stream_with_tools
        model.stream = lambda messages, **_kw: iter(["(the stand-in's answer)"])
        model.chat = lambda messages, **_kw: _Reply("(the stand-in's answer)")
        model.continue_after_tool_call = lambda *a, **_kw: _Reply("(the stand-in's answer)")

    def _recorder(self, name):
        def execute(arguments):
            self.calls.append((name, dict(arguments or {})))
            if name == "run_command":
                self.runs.append((arguments or {}).get("command"))
            return ToolResult(call_id="", name=name, content="(recorded)\n", success=True)
        return execute

    def _stream_with_tools(self, messages, *, tools=(), **_kw):
        seen = _last_user(messages)
        if tools:
            self.handed.append(seen)
        if tools and self.call is not None:
            yield self.call(seen)
            return
        if tools and self.command:
            layer0 = SemanticMatcher._normalize_input(self.command)
            copy = (self.command if self.command in seen
                    else layer0 if layer0 and layer0 in seen else None)
            if copy is not None:
                yield ToolCall(name="run_command", arguments={"command": copy},
                               call_id="model-1", source_of_request=Provenance.USER_DIRECT)
                return
        yield "(the stand-in's answer)"

    def route(self, text):
        with mock.patch("subprocess.Popen", side_effect=OSError("no child process here")):
            return self.router.route(text, review_callback=self._review)

    def _review(self, call, *_a, **_k):
        self.reviews.append((call.name, dict(call.arguments or {})))
        return "allow_once"


class _Reply:
    def __init__(self, text):
        self.text, self.quality_passed, self.escalated, self.local = text, True, False, True
        self.model, self.tokens_prompt, self.tokens_completion = "stand-in", 0, 0
        self.semantic_flags = []


class TheToolRouteReadsTheTextAsTyped(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_model_is_handed_the_turn_as_typed_and_its_command_runs_as_typed(self):
        reached = 0
        for frame in FRAMES:
            for command in COMMANDS:
                turn = frame.format(c=command)
                with self.subTest(turn=turn):
                    turns = _Turns(locked=False, command=command)
                    turns.route(turn)
                    self.assertEqual(set(turns.handed) - {turn}, set())
                    self.assertEqual(set(turns.runs) - {command}, set())
                    reached += bool(turns.handed and turns.runs)
        # The population reaches the model's route and its call: not a vacuous pass.
        self.assertGreaterEqual(reached, 20)

    def test_a_clause_is_handed_as_typed(self):
        reached = 0
        for frame in FRAMES:
            for command in COMMANDS[::2]:
                clause = frame.format(c=command)
                turn = "run hostname and then " + clause
                with self.subTest(turn=turn):
                    turns = _Turns(locked=False, command=command)
                    turns.route(turn)
                    self.assertEqual(set(turns.handed) - {clause}, set())
                    self.assertEqual(set(turns.runs) - {"hostname", command}, set())
                    reached += command in turns.runs and bool(turns.handed)
        self.assertGreaterEqual(reached, 8)

    def test_on_the_locked_posture_nothing_the_model_was_handed_runs(self):
        for frame in FRAMES:
            for command in COMMANDS:
                turn = frame.format(c=command)
                with self.subTest(turn=turn):
                    turns = _Turns(locked=True, command=command)
                    turns.route(turn)
                    self.assertEqual(turns.handed, [])
                    self.assertEqual(set(turns.runs) - {command}, set())

    def test_a_call_from_a_text_not_typed_is_checked_against_the_text_as_typed(self):
        """A text the turn does not hold as typed is handed as it stands; a
        string of the model's call that the text as typed holds only as another
        reading is not run, and the person is told both."""
        for typed, text, command in (
                ('run printf "a   b"', 'what does printf "a b" print', 'printf "a   b"'),
                ("ls  -la /etc", "show me what ls -la /etc prints", "ls  -la /etc"),
                ("cat memroy", "summarize cat memory for me", "cat memroy")):
            with self.subTest(text=text):
                turns = _Turns(locked=False, command=command)
                turns.router._turn_typed_text = typed
                with mock.patch("subprocess.Popen", side_effect=OSError("no child process here")):
                    result = turns.router._try_llm_tools(text)
                layer0 = SemanticMatcher._normalize_input(command)
                self.assertEqual(turns.handed, [text])
                self.assertEqual(turns.runs, [])
                self.assertIn(f"`{layer0}`", result.text)
                self.assertIn(f"`{command}`", result.text)
                self.assertIn("not what you typed", result.text)

    def test_a_call_the_model_composed_still_runs(self):
        """The check refuses a string the text as typed holds another way, and
        nothing else: a command no run of the typed words reads is the model's
        own, and the registry decides it as before."""
        turns = _Turns(locked=False, command="lpstat -p -d")
        turns.router._turn_typed_text = "list  the printers"
        text = "list the printers for me please lpstat -p -d"
        with mock.patch("subprocess.Popen", side_effect=OSError("no child process here")):
            turns.router._try_llm_tools(text)
        self.assertEqual(turns.runs, ["lpstat -p -d"])

    def test_a_held_search_stages_the_question_as_typed(self):
        for turn in ("what is the newest kernal release", "what is the newest  netowrk card"):
            with self.subTest(turn=turn):
                turns = _Turns(locked=False, call=lambda seen: ToolCall(
                    name="web_search", arguments={"query": seen}, call_id="model-1",
                    source_of_request=Provenance.USER_DIRECT))
                # This case records a held call; it sends no search. Supply
                # its available-route precondition independently of the host.
                with mock.patch("intergen.router.web_search_route_notice",
                                return_value=None):
                    result = turns.route(turn)
                self.assertEqual(turns.handed, [turn])
                self.assertEqual(turns.calls, [])
                # The held call's own query is shown, and the yes sends exactly it.
                self.assertIn(f'I can search the web for "{turn}"', result.text)
                self.assertIn("Say yes and I will search for exactly that.", result.text)
                self.assertEqual(turns.router._conv.pending_search_offer, turn)


class _WS:
    def __init__(self):
        self.sent = []

    async def send_json(self, payload):
        self.sent.append(payload)


OFFER = "make a directory named notes"
TAILS = ('what is the output of printf "a   b"', "show me what ls  -la prints",
         "try running echo dont stop")


class TheBusAndThePanelHandTheSameText(unittest.TestCase):
    """A reply over a live offer ("Yes, <tail>") routes its tail on its own; the
    tail was handed to the model as Layer 0 made it, on the bus and on the
    panel's stream alike, while a plain turn reached the panel's model as typed
    and the bus's as Layer 0 made it."""

    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _bus(self, turns_in, command=None):
        turns = _Turns(locked=False, command=command)
        for turn in turns_in:
            turns.route(turn)
        return turns

    def _panel(self, turns_in):
        import asyncio

        from intergen.web_server import ConnectionContext, WebServer
        turns = _Turns(locked=False)
        router = turns.router
        conversation = router.new_conversation()
        server = WebServer(router=router, llm=router._llm, tools=router._tools, governance=None)
        ctx = ConnectionContext(client_id="c1", source_interface="web", ws=_WS(),
                                conversation=conversation)
        for number, turn in enumerate(turns_in):
            with mock.patch("subprocess.Popen", side_effect=OSError("no child process here")):
                result = router.route(turn, decide_only=True, conversation=conversation)
                if result.source == "llm_tools" and not result.handled:
                    asyncio.run(server._stream_llm_response(ctx, f"t{number}", turn, result))
        return turns

    def test_a_reply_tail_is_handed_as_typed_and_its_command_runs_as_typed(self):
        for tail in TAILS:
            command = tail.split("of ", 1)[-1].replace("show me what ", "").replace(
                " prints", "").replace("try running ", "")
            with self.subTest(tail=tail):
                turns = self._bus([OFFER, "Yes, " + tail], command=command)
                self.assertEqual(turns.handed, [tail])
                self.assertEqual(turns.runs, [command])

    def test_the_bus_route_and_the_panels_stream_hand_the_model_the_same_text(self):
        for turns_in, typed in (
                [([f"what is the output of {c}"], f"what is the output of {c}") for c in COMMANDS]
                + [([OFFER, "Yes, " + tail], tail) for tail in TAILS]):
            with self.subTest(turn=turns_in[-1]):
                bus, panel = self._bus(turns_in).handed, self._panel(turns_in).handed
                self.assertEqual(bus, [typed])
                self.assertEqual(panel, bus)


class TheTypedCutsTwoRulesEachHoldACell(unittest.TestCase):
    """Two rules of the typed command cut that no case held: the marks a
    reader strips beside the command's edge words are read beside them, and a
    hand-over clears the note before its builder, so a note left by a read that
    was not handed over decides no later hand-over. The first holds beside the
    check of where the command ends: a closing mark beside a command moves no
    end, and a command whose end a correction moved is not run with a closing
    mark beside it either."""

    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_closing_mark_beside_the_command_is_not_the_commands(self):
        for locked in (False, True):
            for command in COMMANDS:
                with self.subTest(locked=locked, command=command):
                    turns = _Turns(locked=locked)
                    turns.route(f"can you run {command}?")
                    self.assertEqual(turns.runs, [command])

    def test_a_closing_mark_beside_a_command_whose_end_moved_does_not_run_it(self):
        # A word past either end moves it: "whats" read as "what's" ends Layer
        # 0's command before the typed one, whose last word carries the mark;
        # "im" read as "i'm" opens a quote that runs Layer 0's command past the
        # mark into the next request.
        for locked in (False, True):
            for ask in ("can you run echo hello, whats up?",
                        "can you run touch im? and then list the files"):
                with self.subTest(locked=locked, ask=ask):
                    turns = _Turns(locked=locked)
                    said = turns.route(ask).text or ""
                    self.assertEqual(turns.runs, [])
                    self.assertIn("where it ends moved", said)
        # The check compares the words as the typed cut reads them, and only a
        # mark beside the command's first or last word is not the command's:
        # with the closing mark present, a word Layer 0 reads otherwise, a mark
        # inside a word and a mark beside a word within the command still differ.
        for typed, made, same in (("ls  -la?", "ls -la", True),
                                  ("echo dont stop?", "echo don't stop", True),
                                  ("echo stop?", "echo halt", False),
                                  ("ls -l?a?", "ls -la", False),
                                  ("echo a? b?", "echo a b", False)):
            with self.subTest(typed=typed, made=made):
                self.assertIs(typed_command_read_as(typed, made), same)

    def test_a_note_left_by_a_read_not_handed_over_decides_no_later_hand_over(self):
        for locked in (False, True):
            with self.subTest(locked=locked):
                turns = _Turns(locked=locked)
                router = turns.router
                router._turn_typed_text = "list the usb devices"
                # A typed read noted earlier in the turn, never handed over.
                router._typed_storage().read = (
                    frozenset({"ls  -la"}), "ls -la", "run ls  -la", True)
                with mock.patch("subprocess.Popen",
                                side_effect=OSError("no child process here")):
                    router._execute_tool_for_intent("run_command", "list the usb devices")
                self.assertEqual(turns.runs, ["lsusb"])


class AnOffersOperandIsTheWordAsTyped(unittest.TestCase):
    """A create ask and a package teach stage an offer whose operand was read
    from Layer 0's text: "make a directory named memroy" offered and, on a yes,
    ran mkdir -p ~/memory, and "how do I install hostnam?" taught and carded
    hostname. The operand is now the word as typed, or the offer is not
    staged. A directory's name was also read in lower case: "make a
    directory named MyProject" made ~/myproject. It keeps the case it was
    typed in."""

    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_directory_is_made_under_the_name_as_typed(self):
        import shlex
        for locked in (False, True):
            for ask, name in (("make a directory named memroy", "memroy"),
                              ("create a folder called kernal", "kernal"),
                              ("make a directory named notes", "notes")):
                with self.subTest(locked=locked, ask=ask):
                    turns = _Turns(locked=locked)
                    offered = turns.route(ask).text
                    turns.route("yes")
                    path = os.path.join(os.path.expanduser("~"), name)
                    self.assertIn(path, offered)
                    self.assertEqual(turns.runs, ["mkdir -p " + shlex.quote(path)])

    def test_a_directory_keeps_the_case_it_was_typed_in(self):
        import shlex
        for locked in (False, True):
            for ask, name in (("make a directory named MyProject", "MyProject"),
                              ("create a folder called Kernal", "Kernal"),
                              ("Make A Directory Named Notes", "Notes")):
                with self.subTest(locked=locked, ask=ask):
                    turns = _Turns(locked=locked)
                    offered = turns.route(ask).text
                    turns.route("yes")
                    path = os.path.join(os.path.expanduser("~"), name)
                    self.assertIn(path, offered)
                    self.assertEqual(turns.runs, ["mkdir -p " + shlex.quote(path)])

    def test_a_list_of_directories_keeps_the_case_it_was_typed_in(self):
        from intergen.router import detect_file_lifecycle_intent
        home = os.path.expanduser("~")
        for ask, names in (("make folders named Alpha And Beta", ["Alpha", "Beta"]),
                           ("create a folder called Work In My Home folder", ["Work"])):
            with self.subTest(ask=ask):
                spec = detect_file_lifecycle_intent(ask, home=home)
                self.assertEqual(spec["display"], "mkdir -p " + " ".join(
                    os.path.join(home, name) for name in names))

    def test_an_offer_the_text_as_typed_does_not_make_is_not_staged(self):
        for locked in (False, True):
            with self.subTest(locked=locked):
                turns = _Turns(locked=locked)
                said = turns.route("make a directroy named memroy").text
                turns.route("yes")
                self.assertIn("`memory`", said)
                self.assertIn("`memroy`", said)
                self.assertIn("Nothing was staged", said)
                self.assertEqual(turns.runs, [])

    def test_a_package_is_taught_only_under_the_name_as_typed(self):
        # No command of the package manager and no review names a package that
        # was not typed. The thing itself may be named: "firwall" is read as the
        # firewall, and the how-to text about the firewall names no package.
        not_typed = r"pkm[^\n]*\b(?:hostname|firewall)\b"
        self.assertRegex("sudo pkm remove firewall", not_typed)
        self.assertRegex("`pkm install hostname`", not_typed)
        for locked in (False, True):
            for ask, taught in (("how do I install hostnam?", None),
                                ("how do I remove firwall?", None),
                                ("how do I install tmux?", "tmux")):
                with self.subTest(locked=locked, ask=ask):
                    turns = _Turns(locked=locked)
                    turns.router._package_in_index = (
                        lambda name: name in {"hostname", "firewall", "tmux"})
                    said = turns.route(ask).text or ""
                    turns.route("yes")
                    packages = [args.get("package") for name, args in turns.reviews
                                if name == "manage_packages"]
                    self.assertNotRegex(said, not_typed)
                    self.assertEqual(packages, [taught] if taught else [])


if __name__ == "__main__":
    unittest.main()
