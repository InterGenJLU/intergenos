"""The answer to "am I in the <word> group?" says only what the record holds.

The named-group arm of intents.OWN_ACCOUNT_ARMS takes the word before "group" as
a group's name, and router._summarize_own_account answers from `id <name>`, a
record of the groups the person is in. A word the record does not list may name
no group at all, and that record cannot say: "am I in the required group?" was
told "No, you are not in the required group.", in the code's own words with no
model between, as if a required group had been read and the person found outside
it; "am I in the primary group?" was told the same of every account. A closed list
of words that name no group cannot close the slot, so the reply states the record's
fact instead, which holds of any word, a real group or none: "The account database
does not list you in a group named required."

A WORD THAT NAMES NO GROUP OF THE MACHINE is told so since, by the group database and by
no list of words: "am I in the required group?" gets the person's groups and the question
which one is meant (AWordThatIsNoGroup). The sentence above stays for a group there is.

THE CELLS, red at the tree before this reply: the named-group shapes crossed with
words no group on a default install holds, for an account in wheel and one outside
it, through the template; the same words through the router, the model stubbed and
counted; and a real group for each account, as the positive control. The list of
words that pick out no group stays (intents._NOT_A_GROUP_NAME) and those sentences
stay unclaimed.

THE ARMS' TAIL. A whole-sentence arm closes on where it is asked: here, or on or in
this machine by the words intents.another_place_named reads as one. A sentence that
names another place is no arm's and is never answered from this machine's record;
it goes where any other sentence goes, as that reader sends it.

THE TAILS AS LATER READ. Four tails this file once held as another place are read
by later designs, and their cells say what each design answers, never a Yes or a
No for a group the record does not hold:
- "at home": an account record answers only a qualifier that preserves its fact,
  and the scope is one sentence with the reading: "On this machine, ...; I can only
  read this machine.", for every arm.
- "in a shell script": the same reading, which keeps the fact of the groups, the
  named group, the home directory and the user id (the record answers them), and
  changes it for the administrator and the shell (a script's own privileges and
  interpreter), which no arm claims.
- "on this server", "on these servers": "this" or "these" before a system's role
  keeps this machine, as "on this host" does.
- "am I in any group?" and "am I in some group?": whether the person is in any
  group is the groups arm's, which lists the groups it reads; the named-group arm
  still never reads such a word as a group's name.
"""
from __future__ import annotations

import unittest
from unittest import mock

from intergen import intents, router, tool_process
from intergen.router import ConversationRouter
from intergen.tests.test_the_own_account_gate_claims_only_a_question_about_the_account import (  # noqa: E501
    _Turns)
from intergen.tests.test_a_question_about_the_persons_own_account_reads_the_account_database import (  # noqa: E501
    ID_READ)

_READ_THE_GROUP_DATABASE = router._a_group_of_this_machine


#: Every group asked about here is one the machine has; a word that names none is held
#: in test_the_named_group_answer_says_only_what_the_record_holds.
_A_GROUP_THERE_IS = mock.patch("intergen.router._a_group_of_this_machine", return_value=True)


def setUpModule() -> None:
    _A_GROUP_THERE_IS.start()


def tearDownModule() -> None:
    _A_GROUP_THERE_IS.stop()


#: The three ways the arm asks it, with and without "the".
SHAPES = ("am I in the {} group?", "am I in {} group?", "am I a member of the {} group?",
          "am I a member of {} group?", "am I part of the {} group?", "am I part of {} group?")
#: Words in a group's place that no group on a default install is named.
NO_SUCH_GROUP = (
    "appropriate", "required", "needed", "necessary", "primary", "default", "main",
    "first", "second", "third", "last", "new", "old", "current", "good", "bad", "best",
    "worst", "suitable", "expected", "different", "certain", "specific", "particular",
    "special", "several", "many", "few", "both", "neither", "either", "such", "more",
    "most", "only", "own", "real", "actual", "usual", "normal", "standard", "regular",
    "basic", "important", "relevant", "valid", "invalid", "mandatory", "optional",
    "essential", "extra", "additional", "general", "common", "secondary")
#: Words a person may mean a real authority by, no group of that name in either record.
NOT_IN_EITHER_RECORD = ("root", "sudo", "admin", "shell", "sudoers", "administrators",
                        "user", "docker")
IN_WHEEL = "uid=1000(person) gid=1000(person) groups=1000(person),11(audio),97(wheel)"
OUTSIDE_WHEEL = "uid=1001(guest) gid=1001(guest) groups=1001(guest),11(audio)"
#: Words that pick out no group, from intents._NOT_A_GROUP_NAME: still not claimed.
PICKING_WORDS = ("any", "some", "that", "this", "which", "my", "right", "wrong", "correct",
                 "proper", "same", "other")
#: Of those, the shapes that ask whether the person is in any group at all: the
#: groups arm's.
ANY_OR_SOME_GROUP = tuple(shape.format(word) for word in ("any", "some") for shape in SHAPES
                          if "the {}" not in shape)


def _synth(question: str, record: str) -> str | None:
    return ConversationRouter._template_synthesis(
        question, tool_process.with_account_database_fact(record), "run_command")


class TheReplyStatesTheRecordsFact(unittest.TestCase):

    def test_a_word_the_record_does_not_list_for_either_account(self) -> None:
        for record in (IN_WHEEL, OUTSIDE_WHEEL):
            for word in NO_SUCH_GROUP + NOT_IN_EITHER_RECORD:
                for shape in SHAPES:
                    question = shape.format(word)
                    with self.subTest(question=question, record=record):
                        text = _synth(question, record)
                        self.assertNotIn(f"not in the {word} group", text or "")
                        self.assertEqual(
                            text,
                            f"The account database does not list you in a group named {word}.")

    def test_a_group_the_record_lists_is_still_a_yes(self) -> None:
        for record in (IN_WHEEL, OUTSIDE_WHEEL):
            for shape in SHAPES:
                question = shape.format("audio")
                with self.subTest(question=question, record=record):
                    self.assertEqual(_synth(question, record),
                                     "Yes, you are in the audio group.")

    def test_the_word_as_the_person_spelled_it(self) -> None:
        self.assertEqual(
            _synth("am I in the Required group?", IN_WHEEL),
            "The account database does not list you in a group named Required.")

    def test_the_reply_is_only_a_record_of_the_database(self) -> None:
        self.assertIsNone(ConversationRouter._template_synthesis(
            "am I in the required group?", OUTSIDE_WHEEL, "run_command"))


class AWordThatIsNoGroup(unittest.TestCase):
    def test_the_persons_groups_are_told_and_the_group_asked_for(self) -> None:
        with mock.patch("intergen.router._a_group_of_this_machine", return_value=False):
            for word in ("required", "Required", "main", "docker"):
                for shape in SHAPES:
                    with self.subTest(question=shape.format(word)):
                        self.assertEqual(
                            _synth(shape.format(word), IN_WHEEL),
                            f"There's no group named {word}. The account database lists you in 3 groups: person, "
                            "your main group, and audio and wheel. Which group do you mean?")
            self.assertEqual(_synth("am I in the audio group?", IN_WHEEL), "Yes, you are in the audio group.")

    def test_the_group_database_says_which_words_name_one(self) -> None:
        for name, there in (("root", True), ("Root", True), ("required", False)):
            with self.subTest(name=name):
                self.assertIs(_READ_THE_GROUP_DATABASE(name), there)


class TheRouterAnswersIt(_Turns):
    """Through the route, the model stubbed and counted."""

    def test_the_words_no_group_is_named(self) -> None:
        for word in NO_SUCH_GROUP:
            question = f"am I in the {word} group?"
            with self.subTest(question=question):
                result = self._cell(question)
                self.assertEqual(self._reads(), [ID_READ])
                self.assertEqual(self.asked, [], "the model was asked")
                self.assertEqual(
                    result.text,
                    f"The account database does not list you in a group named {word}.")

    def test_a_word_that_picks_out_no_group_is_still_not_claimed(self) -> None:
        for word in PICKING_WORDS:
            for shape in SHAPES:
                question = shape.format(word)
                if question in ANY_OR_SOME_GROUP:
                    continue
                with self.subTest(question=question):
                    self.assertNotClaimed(question)

    def test_whether_the_person_is_in_any_or_some_group_is_the_groups_arms(self) -> None:
        # Whether the person is in any group is the groups arm's, which lists the
        # groups it reads; the named-group arm never reads "any" or "some" as a
        # group's name, so no Yes or No is said of a group by that name.
        for question in ANY_OR_SOME_GROUP:
            with self.subTest(question=question):
                self.assertEqual(intents.own_account_arm(question), ("groups", None))
                self.assertAnswers(question, "groups")
                text = self._cell(question).text
                for word in ("any", "some"):
                    self.assertNotIn(f"the {word} group", text)
                    self.assertNotIn(f"a group named {word}", text)


#: An ask of each arm, with the arm that asks it.
ARMS = (("am I an admin", "admin"), ("am I in the wheel group", "named_group"),
        ("what groups am I in", "groups"), ("what shell do I use", "shell"),
        ("where is my home directory", "home"), ("what is my uid", "uid"))
#: The tails that name this machine, by the reader's own words.
THIS_MACHINE = tuple(f"{prep} {det} {word}" for prep in ("on", "in")
                     for det in ("this", "my", "the", "our")
                     for word in ("machine", "computer", "pc", "box", "system",
                                  "workstation", "laptop", "desktop"))
#: The tails that name another place, or a thing that is not this machine. "at home",
#: "in a shell script", "on this server" and "on these servers" are read by later
#: designs (TheTailsAsLaterRead below).
ELSEWHERE = ("on that server", "on my server", "on the server", "on github",
             "on my home network", "on my network", "on my home",
             "in a container", "on the router", "on 192.0.2.5",
             "on example.com", "in docker", "on this website", "in this shell",
             "in this script", "in this terminal",
             "in this directory")
#: The arms whose fact a shell script keeps, and those it changes.
KEPT_IN_A_SCRIPT = ("named_group", "groups", "home", "uid")
CHANGED_IN_A_SCRIPT = ("admin", "shell")


class TheTailIsAWholeMachine(_Turns):

    def test_the_reader_reads_every_tail_an_arm_closes_on_as_this_machine(self) -> None:
        for tail in THIS_MACHINE:
            with self.subTest(tail=tail):
                self.assertIsNone(intents.another_place_named(tail))

    def test_every_arm_closes_on_this_machine(self) -> None:
        for ask, arm in ARMS:
            for tail in THIS_MACHINE:
                for time in ("", " right now"):
                    question = f"{ask} {tail}{time}?"
                    with self.subTest(question=question):
                        claimed = intents.own_account_arm(question)
                        self.assertEqual(claimed and claimed[0], arm)

    def test_the_router_answers_it_from_the_record(self) -> None:
        for ask, arm in ARMS:
            for tail in ("on this laptop", "on my computer", "in the system"):
                question = f"{ask} {tail}?"
                with self.subTest(question=question):
                    self.assertAnswers(question, arm, "wheel" if arm == "named_group" else None)

    def test_no_arm_closes_on_another_place(self) -> None:
        for ask, _arm in ARMS:
            for tail in ELSEWHERE:
                question = f"{ask} {tail}?"
                with self.subTest(question=question):
                    self.assertIsNone(intents.own_account_arm(question))
                    self.assertNotClaimed(question)


class TheTailsAsLaterRead(_Turns):
    """The four tails later designs read, each as its design answers it."""

    def _scoped(self, question: str) -> str:
        result = self._cell(question)
        self.assertEqual(self.asked, [], "the model was asked")
        text = result.text or ""
        self.assertTrue(text.startswith("On this machine, "), text)
        self.assertTrue(text.endswith("; I can only read this machine."), text)
        self.assertNotIn("Yes.", text)
        self.assertNotIn("No.", text)
        return text

    def test_at_home_every_arm_tells_this_machines_record_with_the_scope_line(self) -> None:
        # An account record answers only a qualifier that preserves its fact; asked
        # at home, the scope is one sentence with the reading.
        for ask, arm in ARMS:
            question = f"{ask} at home?"
            with self.subTest(question=question):
                self.assertEqual(intents.own_account_arm(question)[0], arm)
                self.assertAnswers(question, arm, "wheel" if arm == "named_group" else None)
                self._scoped(question)

    def test_at_home_a_group_the_record_does_not_hold_is_told_as_the_record_says(self) -> None:
        for word in NO_SUCH_GROUP + NOT_IN_EITHER_RECORD:
            question = f"am I in the {word} group at home?"
            with self.subTest(question=question):
                self.assertEqual(
                    self._scoped(question),
                    f"On this machine, the account database does not list you in a group "
                    f"named {word}; I can only read this machine.")
                self.assertEqual(self._reads(), [ID_READ])

    def test_in_a_shell_script_a_fact_it_keeps_is_read_and_one_it_changes_is_not(self) -> None:
        # The qualifier keeps the fact of the groups, the named group, the home
        # directory and the user id, which the record answers; it changes the
        # administrator's and the shell's (a script's own privileges and
        # interpreter), which no arm claims.
        for ask, arm in ARMS:
            question = f"{ask} in a shell script?"
            with self.subTest(question=question):
                if arm in CHANGED_IN_A_SCRIPT:
                    self.assertIsNone(intents.own_account_arm(question))
                    self.assertNotClaimed(question)
                    continue
                self.assertIn(arm, KEPT_IN_A_SCRIPT)
                self.assertEqual(intents.own_account_arm(question)[0], arm)
                self.assertAnswers(question, arm, "wheel" if arm == "named_group" else None)
        for word in NOT_IN_EITHER_RECORD:
            question = f"am I in the {word} group in a shell script?"
            with self.subTest(question=question):
                self.assertEqual(
                    self._cell(question).text,
                    f"The account database does not list you in a group named {word}.")

    def test_this_server_and_these_servers_are_this_machine(self) -> None:
        # "this" or "these" before a system's role keeps this machine, as
        # "on this host" does.
        for tail in ("on this server", "on these servers"):
            for ask, arm in ARMS:
                question = f"{ask} {tail}?"
                with self.subTest(question=question):
                    self.assertIsNone(intents.another_place_named(question))
                    self.assertEqual(intents.own_account_arm(question)[0], arm)
                    self.assertAnswers(question, arm, "wheel" if arm == "named_group" else None)
            for word in NOT_IN_EITHER_RECORD:
                question = f"am I in the {word} group {tail}?"
                with self.subTest(question=question):
                    self.assertEqual(
                        self._cell(question).text,
                        f"The account database does not list you in a group named {word}.")


if __name__ == "__main__":
    unittest.main()
