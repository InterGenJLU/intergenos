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
    def test_prior_user_device_keeps_an_honest_command_clarification(self):
        history = [Message(role=MessageRole.USER, content=PRIOR_PERSON),
                   Message(role=MessageRole.ASSISTANT, content=PRIOR_ANSWER)]
        for locked in (True, False):
            with self.subTest(locked=locked):
                text, calls = answer(QUESTIONS[0], locked=locked, history=history)
                self.assertNotIn("nothing in our conversation", text)
                self.assertIn("which command", text.casefold())
                self.assertRegex(text.casefold(), r"(?:no command|haven't run|have not run)")
                self.assertEqual(calls, [])
