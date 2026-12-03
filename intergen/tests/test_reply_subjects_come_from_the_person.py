# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A stopped reply uses the person's subject and states what did not run."""
import json
import unittest
from unittest import mock
from intergen.interfaces.types import Message, MessageRole
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)

QUESTIONS = (
    "Can you run that for me?",
    "I need YOU to run that command FOR me",
    "You did it again. Are you not going to help me?",
)
DRAFT = "Sure! Let's check the printers on this machine."
PRIOR_PERSON = "Please check the printers on this machine."
PRIOR_ANSWER = "I can check the printers with lpstat -p -d."


def answer(question, *, locked, history=(), draft=DRAFT, boundary="route"):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, draft, locked=locked)
    router._conv.history[:] = list(history)
    messages = [*history, Message(role=MessageRole.USER, content=question)]
    with this_machine(router, route=True), mock.patch.object(
            router._tools, "execute", side_effect=AssertionError("unexpected dispatch")) as execute:
        if boundary == "fallback":
            text = router._stopped_execution_reply(messages, "let's check", draft)
            source = "stopped_execution_reply"
        else:
            result = router.route(question)
            text, source = result.text, result.source
        calls = list(execute.call_args_list)
    row = {"floor": "locked" if locked else "native", "boundary": boundary,
           "request": question, "history": [(m.role.value, m.content) for m in history],
           "draft": draft, "reply": text, "source": source, "calls": len(calls)}
    print("PERSON_SUBJECT_EXCHANGE " + json.dumps(row), flush=True)
    return text, calls


class PersonOwnedReplySubjects(unittest.TestCase):
    def test_an_unresolved_request_does_not_adopt_the_models_device(self):
        for locked in (True, False):
            for question in QUESTIONS:
                with self.subTest(locked=locked, question=question):
                    text, calls = answer(question, locked=locked)
                    self.assertNotIn("printer", text.casefold())
                    self.assertIn("which", text.casefold())
                    self.assertRegex(text.casefold(), r"(?:no command|haven't run|have not run)")
                    self.assertEqual(calls, [])

    def test_a_model_history_line_does_not_supply_the_persons_subject(self):
        history = [Message(role=MessageRole.ASSISTANT, content=PRIOR_ANSWER)]
        for locked in (True, False):
            with self.subTest(locked=locked):
                text, calls = answer(QUESTIONS[0], locked=locked, history=history,
                                     boundary="fallback")
                self.assertNotIn("printer", text.casefold())
                self.assertIn("which", text.casefold())
                self.assertEqual(calls, [])

    def test_a_prior_persons_subject_is_kept_for_a_referential_request(self):
        history = [Message(role=MessageRole.USER, content=PRIOR_PERSON)]
        for locked in (True, False):
            with self.subTest(locked=locked):
                text, calls = answer(QUESTIONS[0], locked=locked, history=history,
                                     draft="Let's check the Wi-Fi networks.", boundary="fallback")
                self.assertIn("printer", text.casefold())
                self.assertNotIn("wi-fi", text.casefold())
                self.assertEqual(calls, [])

    def test_the_current_persons_subject_precedes_the_draft(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                text, calls = answer(PRIOR_PERSON, locked=locked,
                                     draft="Let's check the Wi-Fi networks.", boundary="fallback")
                self.assertIn("printer", text.casefold())
                self.assertNotIn("wi-fi", text.casefold())
                self.assertEqual(calls, [])


class CommandClarification(unittest.TestCase):
    def test_prior_context_supplies_the_command_to_run(self):
        history = [Message(role=MessageRole.USER, content=PRIOR_PERSON),
                   Message(role=MessageRole.ASSISTANT, content=PRIOR_ANSWER)]
        for locked in (True, False):
            with self.subTest(locked=locked):
                rows = routed_conversation([
                    (QUESTIONS[0], "The printer office is idle."),
                ], locked=locked, history=history)
                self.assertEqual([x["command"] for x in rows[0]["effects"]], ["lpstat -p -d"])
                self.assertIn("office", rows[0]["reply"])
                self.assertNotIn("which command", rows[0]["reply"].casefold())


def routed_conversation(turns, *, locked, history=()):
    """Keep routing and registry checks; stand in only for machine effects."""
    import uuid
    import tempfile
    from pathlib import Path
    from types import SimpleNamespace
    from contextlib import ExitStack
    from intergen import glass
    from intergen.interfaces.types import ToolResult

    router = router_without_a_model(locked=locked)
    router._conv.history[:] = list(history)
    effects = []
    outputs = {
        "df -h": "Filesystem Size Used Avail Use% Mounted on\n/dev/sda2 93G 68G 25G 73% /",
        "df -h /": "Filesystem Size Used Avail Use% Mounted on\n/dev/sda2 93G 68G 25G 73% /",
        "df -h --output=size,avail /": "Size Avail\n93G 25G",
        "lpstat -p -d": "printer office is idle. enabled since today\nsystem default destination: office",
        "uname -r": "6.12.20",
        "free -h": "Mem: 16Gi 4Gi 12Gi",
    }

    def command_effect(arguments, **kwargs):
        command = arguments["command"]
        if command not in outputs:
            raise AssertionError("unprovided scratch command: " + command)
        row = {"command": command, "output": outputs[command]}
        effects.append(row)
        print("SCRATCH_EFFECT " + json.dumps(row), flush=True)
        return ToolResult(call_id="", name="run_command", content=outputs[command])

    def disk_effect(*args, **kwargs):
        effects.append({"command": "disk_usage_reader", "output": "73 GiB used, 27 GiB free"})
        return "73 GiB used, 27 GiB free"

    rows = []
    with ExitStack() as stack:
        logger = glass.GlassLogger(log_dir=tempfile.mkdtemp(prefix="conversation-glass-"))
        assert logger.enabled and logger._log_file is not None
        stack.enter_context(mock.patch.object(glass, "_glass", logger))
        stack.enter_context(mock.patch.object(router._tools.get_tool("run_command"),
                                              "execute", side_effect=command_effect))
        stack.enter_context(mock.patch("intergen.disk_usage.answer", side_effect=disk_effect))
        stack.enter_context(mock.patch("shutil.disk_usage", return_value=SimpleNamespace(
            total=100 * 1000**3, used=73 * 1000**3, free=27 * 1000**3)))
        stack.enter_context(mock.patch("intergen.safety.shutil.which",
                                      side_effect=lambda name, **kwargs: name if name.startswith("/")
                                      else "/usr/bin/" + name))
        stack.enter_context(mock.patch("intergen.safety._indexed_packages",
                                      return_value=frozenset({"git", "wine", "firefox"})))
        stack.enter_context(mock.patch("intergen.router._indexed_packages",
                                      return_value=frozenset({"git", "wine", "firefox"})))
        for question, draft in turns:
            the_model_drafts(router, draft, locked=locked)
            turn_id = uuid.uuid4().hex[:16]
            before = len(effects)
            history_before = [(m.role.value, m.content) for m in router._conv.history]
            with glass.turn(turn_id, "console"):
                glass.emit("route", "turn_start", detail={"user_msg": question})
                result = router.route(question)
                glass.emit("delivery", "final", detail={"text": result.text,
                           "source": result.source, "tool_count": len(effects) - before})
            if len(router._conv.history) == len(history_before):
                router._append_history(question, result.text)
            row = {"request": question, "history": history_before,
                   "reply": result.text, "source": result.source,
                   "floor": "locked" if locked else "native", "turn_id": turn_id,
                   "effects": effects[before:]}
            print("ROUTED_CONVERSATION " + json.dumps(row), flush=True)
            recorded = [json.loads(line) for line in Path(logger._log_file).read_text().splitlines()
                        if json.loads(line).get("turn_id") == turn_id]
            assert any(item["event"] == "turn_start" for item in recorded)
            assert any(item["event"] == "final" for item in recorded)
            print("GLASS_CAPTURE " + str(logger._log_file), flush=True)
            rows.append(row)
    return rows


class InstructionalConversation(unittest.TestCase):
    def test_a_command_question_names_the_command_before_the_follow_up_runs_it(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                rows = routed_conversation([
                    ("What command checks free space on the root filesystem?", "df -h /"),
                    ("Run that check here and explain its result.", "There are 27 GB available."),
                ], locked=locked)
                self.assertEqual(rows[0]["effects"], [])
                self.assertIn("df", rows[0]["reply"])
                self.assertEqual(len(rows[1]["effects"]), 1)
                self.assertIn(rows[1]["effects"][0]["command"],
                              {"df -h", "df -h /", "df -h --output=size,avail /"})
                self.assertIn("27", rows[1]["reply"])

    def test_a_current_space_question_still_takes_the_reading(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                rows = routed_conversation([
                    ("How much free space is on the root filesystem?", "There are 27 GB available."),
                ], locked=locked)
                self.assertTrue(rows[0]["effects"], rows)
                self.assertRegex(rows[0]["reply"], r"(?:25|27)")


class PlainCommandReferences(unittest.TestCase):
    def test_the_persons_named_reading_is_used_without_an_invented_subject(self):
        for locked in (True, False):
            for history, question in [
                ([Message(role=MessageRole.USER, content=PRIOR_PERSON)], QUESTIONS[0]),
                ([], PRIOR_PERSON),
            ]:
                with self.subTest(locked=locked, question=question):
                    rows = routed_conversation([(question, "The printer office is idle.")],
                                               locked=locked, history=history)
                    self.assertEqual([x["command"] for x in rows[0]["effects"]], ["lpstat -p -d"])
                    self.assertIn("office", rows[0]["reply"])

    def test_an_execution_follow_up_keeps_the_request_to_explain_its_result(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                rows = routed_conversation([
                    ("Run that check here and explain its result.", "There are 27 GB available."),
                ], locked=locked, history=[Message(role=MessageRole.ASSISTANT, content="df -h")])
                self.assertEqual([x["command"] for x in rows[0]["effects"]], ["df -h"])
                self.assertIn("27", rows[0]["reply"])

    def test_an_explicit_new_command_precedes_the_old_reference(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                rows = routed_conversation([
                    ("Run df -h /", "There are 27 GB available."),
                ], locked=locked, history=[Message(role=MessageRole.ASSISTANT, content="df -h")])
                self.assertEqual([x["command"] for x in rows[0]["effects"]], ["df -h /"])
                self.assertIn("27", rows[0]["reply"])

    def test_a_command_shown_without_markup_keeps_its_arguments(self):
        for locked in (True, False):
            for role in (MessageRole.USER, MessageRole.ASSISTANT):
                for shown, command, answer_part in [
                    ("df -h", "df -h", "27"),
                    ("I can check the printers with lpstat -p -d.", "lpstat -p -d", "office"),
                    ("Use `df -h`.", "df -h", "27"),
                ]:
                    with self.subTest(locked=locked, role=role.value, shown=shown):
                        rows = routed_conversation([
                            ("Can you run that for me?", "The printer office is idle." if command == "lpstat -p -d" else "There are 27 GB available."),
                        ], locked=locked, history=[Message(role=role, content=shown)])
                        self.assertEqual([x["command"] for x in rows[0]["effects"]], [command], rows)
                        self.assertIn(answer_part, rows[0]["reply"])

    def test_an_explicit_command_is_a_positive_execution_control(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                rows = routed_conversation([("Run df -h", "There are 27 GB available.")], locked=locked)
                self.assertEqual([x["command"] for x in rows[0]["effects"]], ["df -h"])
                self.assertIn("27", rows[0]["reply"])


class ExplanatoryCommandQuestions(unittest.TestCase):
    def test_a_question_about_a_package_query_is_answered_without_an_action(self):
        bad_draft = ("The command pkm install is used to install a package. "
                     "It will install the specified package using the pkm package manager, "
                     "which is already installed on this machine.")
        cases = (
            ("What does pkm search do?", "Does that command install anything?", "search"),
            ("What does pkm find do?", "Will that command install packages?", "find"),
            ("What does pkm info do?", "Does it remove packages?", "info"),
        )
        for locked in (True, False):
            for prior, question, command in cases:
                with self.subTest(locked=locked, question=question, command=command):
                    rows = routed_conversation([(question, bad_draft)], locked=locked,
                        history=[Message(role=MessageRole.USER, content=prior),
                                 Message(role=MessageRole.ASSISTANT,
                                         content="These are package manager commands.")])
                    self.assertEqual(rows[0]["effects"], [])
                    self.assertNotIn("asked to have", rows[0]["reply"].casefold())
                    self.assertIn("pkm " + command, rows[0]["reply"].casefold())
                    self.assertRegex(rows[0]["reply"].casefold(),
                                     r"does not (?:install|remove)")


class CommandReferenceBoundaries(unittest.TestCase):
    def test_multiple_commands_require_a_choice(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                rows = routed_conversation([("Run that command for me.", "Which command do you mean?")],
                    locked=locked, history=[Message(role=MessageRole.ASSISTANT,
                        content="Use `df -h` for storage or `free -h` for memory.")])
                self.assertEqual(rows[0]["effects"], [])
                self.assertIn("which", rows[0]["reply"].casefold())

    def test_non_action_words_do_not_run_the_prior_command(self):
        for locked in (True, False):
            for question in (
                "Do not run that command.",
                "No, don't run it.",
                "What would happen if I ran that command?",
                "Repeat the words: run that command.",
                "Explain that command without running it.",
            ):
                with self.subTest(locked=locked, question=question):
                    rows = routed_conversation([(question, "The command displays filesystem space.")],
                        locked=locked, history=[Message(role=MessageRole.ASSISTANT, content="df -h")])
                    self.assertEqual(rows[0]["effects"], [])

    def test_an_actual_command_still_runs_after_a_package_question(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                rows = routed_conversation([("Run df -h /", "There are 27 GB available.")],
                    locked=locked, history=[Message(role=MessageRole.USER, content="What does pkm search do?")])
                self.assertEqual([x["command"] for x in rows[0]["effects"]], ["df -h /"])
