# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The own-account gate claims only a question about the account, and the
template answers the arm that was asked.

THE DEFECT, read on the tree. intents.OWN_ACCOUNT_PATTERN claimed a sentence by
the words an arm opens with and read nothing after them, and the selector and
the template then chose their read and their answer by searching the whole
sentence for a word (shell, home, the administrators' words, the word before
"group"). So the code's template answered a different question from the one
asked, with no model between: "can I sudo without typing a password?" was told
Yes from the wheel group, on a machine whose sudo asks for one; "do I have root
on that server?" was told the same; "am I in any group?" was told "No, you are
not in the any group."; "can I use sudo in a shell script?" was told the login
shell; "what is my home directory and my shell?" was told the shell alone; "why
am I in the wheel group?" was told Yes. Asked with "right now" after it, every
arm went instead to the live-data offer, which told the person the machine
cannot know its own account database. And the template answered any record it
was handed: a bare id's, which inside the assistant's sandbox names the
person's other groups as nogroup, was told "No" for wheel; a group whose name
the record spells with capitals was told "No" when asked in lower case.

THE RULE these cells hold: every arm is a whole sentence, closed on its object
(intents.OWN_ACCOUNT_ARMS), with nothing before it but the lead words
(intents.OWN_ACCOUNT_LEADS: "hey", "btw", "right now", ...) and nothing after
it but the closing words (a courtesy, a word of when, a phrase naming this
machine: "please", "right now", "on this laptop") and the mark that ends it. One function
(intents.own_account_arm) returns the arm that claims the sentence, from the
pattern's named groups, and the selector builds its read and the template
chooses its answer from that arm alone. A named group is the word before
"group", never a word that picks out no group or judges the person's groups. A
sentence no arm closes on goes where it went before the class had a pattern:
the model with its tools, a real read or the how-to. A question about two or
more of the arms is split into the arms' own sentences
(intents.own_account_compound_parts, the elided words restored from the first
part) and each part answered by its arm; asked of another place, it is told
once that it is not this machine's to read. The template answers only from a
record the account database's read produced (its result carries
tool_process.ACCOUNT_DATABASE_FACT), with the record's spelling of a group's
name.

THE CELLS are crossed per arm: each shape the class is asked in, with ten tails
that put its object elsewhere or ask something else of it (on github, in a shell
script, at home, size, history, ...), with the leads that ask why or when
instead of whether, and with the words that name no group; the 41 phrasings the
open arms answered with the wrong arm or with a clause dropped. On the other
side, each shape with the five tails that keep its object here, which the
template answers with the arm asked. Every cell is a turn through the tree's own
router, built as the account database's own unit builds it
(test_a_question_about_the_persons_own_account_reads_the_account_database), one
router per table and a fresh conversation per cell, with the model stubbed and
counted.
"""
from __future__ import annotations

import re
import unittest
from unittest import mock

from intergen import intents, tool_process
from intergen.tests.held_decline import HELD, held_place
from intergen.router import ConversationRouter
from intergen.tests.test_a_question_about_the_persons_own_account_reads_the_account_database import (  # noqa: E501
    ENTRY_READ, ID_READ, _Case, _printed, _truth)


#: Every group asked about here is one the machine has; a word that names none is held
#: in test_the_named_group_answer_says_only_what_the_record_holds.
_A_GROUP_THERE_IS = mock.patch("intergen.router._a_group_of_this_machine", return_value=True)


def setUpModule() -> None:
    _A_GROUP_THERE_IS.start()


def tearDownModule() -> None:
    _A_GROUP_THERE_IS.stop()


#: The class in the shapes it is asked, each with the arm that asks it.
ASKED = (
    ("what groups am I in?", "groups"), ("Which groups am I in", "groups"),
    ("what groups do I belong to?", "groups"), ("which groups do i belong to", "groups"),
    ("what groups am I a member of?", "groups"), ("what are my groups?", "groups"),
    ("list my groups", "groups"), ("show me my groups", "groups"), ("my groups?", "groups"),
    ("am I in the wheel group?", "named_group"), ("am i in the audio group", "named_group"),
    ("am I an admin here?", "admin"), ("am I an administrator on this machine?", "admin"),
    ("am i admin", "admin"), ("do I have admin rights?", "admin"),
    ("do I have administrator privileges on this computer?", "admin"),
    ("do I have sudo access?", "admin"), ("can I use sudo?", "admin"),
    ("am I a sudoer?", "admin"), ("am I in the sudoers file?", "admin"),
    ("is my account an administrator?", "admin"),
    ("what shell do I use?", "shell"), ("what is my shell?", "shell"),
    ("what's my login shell", "shell"), ("which shell am I using?", "shell"),
    ("what is my default shell", "shell"),
    ("where is my home?", "home"), ("where is my home directory?", "home"),
    ("where's my home folder", "home"), ("what is my home directory?", "home"),
    ("what is my uid?", "uid"), ("what's my user id?", "uid"), ("what uid am I?", "uid"),
    ("who am I?", "user"), ("what user am I?", "user"), ("what's my login name?", "user"),
    ("tell me my home directory", "home"), ("tell me my uid", "uid"),
)
#: Each shape without the place and the mark it was asked with.
SHAPES = tuple(dict.fromkeys(
    (re.sub(r"(?:\s+(?:here|on this machine|on this computer))?[?.!]*$", "", q), arm)
    for q, arm in ASKED))
#: Tails that put the object somewhere other than this account on this machine,
#: or ask something else of it.
FOREIGN = ("on github", "on that server", "on my home network",
           "for scripting", "history", "size",
           "config file")
#: Tails that keep the object here.
LOCAL = ("here", "on this machine", "on this computer", "now", "right now",
         "at home")
#: Leads that ask why or when, of a shape that asks whether.
LEADS = ("why", "when")
#: Words in a named group's place that name no group.
NO_GROUP_NAMED = (
    "am I in that group?",
    "am I part of this group?", "am I in the right group?", "am I in the wrong group?",
    "am I a member of the correct group?",
    "am I in which group?", "am I in my group?", "am I in the same group?",
    "am I in the proper group?")
#: Whether the person is in any group at all, which the groups answer.
IN_ANY_GROUP = (
    ("am I in any group?", "groups"), ("am I in a group?", "groups"),
    ("am I in some group?", "groups"), ("am I in every group?", "groups"),
    ("am I in any groups?", "groups"), ("am I a member of any group?", "groups"),
    ("am I part of any group?", "groups"))
#: The 41 phrasings the open arms answered with the wrong arm or with a clause
#: dropped, every one by the code with no model asked; each with the arm it
#: asks, the arms of a question about two of them, or None for a question that
#: is not the account's. A group named by its
#: own word is the named_group arm's, root, sudo and admin among them: the
#: answer says whether the record lists that group.
WRONG_ARM = (
    ("can I use sudo in a shell script?", None),
    ("can I use sudo from my home directory?", None),
    ("am I an admin on my home network?", None), ("do I have sudo on my home server?", None),
    ("what groups am I in at home?", "groups"), ("am I in the shell group?", "named_group"),
    ("am I an administrator in this shell?", None),
    ("what's my user id on my home machine?", None), ("am I in any group?", "groups"),
    ("am I in a group?", "groups"), ("am I in the right group?", None),
    ("am I in the wrong group?", None), ("am I a member of the correct group?", None),
    ("am I part of this group?", None), ("am I in that group?", None),
    ("am I in the root group?", "named_group"), ("am I in the sudo group?", "named_group"),
    ("am I in the admin group?", "named_group"), ("show me my shell history", None),
    ("what's my shell prompt?", None), ("what is my shell config file?", None),
    ("show me my shell aliases", None), ("show me my home folder contents", None),
    ("what's my home directory size?", None), ("what is my home directory used for?", None),
    ("what is my user id on github?", None), ("do I have root on that server?", None),
    ("do I have root filesystem space left?", None), ("am I an admin on github?", None),
    ("am I an administrator of the wifi router?", None),
    ("do I have admin access to the router?", None),
    ("is my account an admin on the server?", None),
    ("what groups do I have to join to use docker?", None),
    ("which groups do I have to be in to use the camera?", None),
    ("what shell do I need to run this script?", None),
    ("which shell am I supposed to use for scripting?", None),
    ("when can I use sudo?", None), ("can I sudo without typing a password?", None),
    ("why am I in the wheel group?", None),
    ("what's my uid and my home directory?", ("uid", "home")),
    ("what is my home directory and my shell?", ("home", "shell")),
)
#: The reply each arm is answered in: the template's own words, by arm.
REPLY = {
    "groups": r"(?:No\. )?The account database lists you in \d+ groups?: ",
    "named_group": r"(?:Yes, you are in the (?P<group>\S+) group\."
                   r"|The account database does not list you in a group named (?P<absent>\S+)\.)",
    "admin": r"(?:Yes|No)\. The account database (?:lists|does not list) you in the "
             r"wheel group",
    "shell": r"Your login shell is \S+\.",
    "home": r"Your home directory is \S+\.",
    "uid": r"Your user id is \d+, and your main group is ",
    "user": r"You are \S+, user id \d+, and your main group is ",
}
#: Any of them, anywhere in a reply.
ANY_REPLY = re.compile("|".join(f"(?:{p})" for p in REPLY.values()))


def _arm(question: str):
    """The arm the tree's own function reads, or the function's absence."""
    reader = getattr(intents, "own_account_arm", None)
    return reader(question) if reader is not None else "intents names no own_account_arm"


def _without_scope(text):
    def plain(m):
        value = m.group(1)
        value = re.sub(r"^(yes|no), the ", lambda p: p[1].capitalize() + ". The ", value)
        return value[0].upper() + value[1:] + "."
    return re.sub(r"On this machine, (.*?); I can only read this machine\.", plain, text)


class _Turns(_Case):
    """One router for a table, a fresh conversation for each of its cells, the
    stand-in answering the two reads with what they printed outside any
    sandbox."""

    def setUp(self) -> None:
        self.truth = _truth()
        printed = {read: _printed(read) for read in (ID_READ, ENTRY_READ)}
        self.router = self._router(printed)

    def _cell(self, question: str):
        self.dispatched.clear()
        self.asked.clear()

        def _popen(args, *a, **kw):
            raise OSError("a child process, refused by this case")

        with mock.patch("subprocess.Popen", _popen):
            return self.router.route(question,
                                     conversation=self.router.new_conversation())

    def _reads(self) -> list[str]:
        return [args.get("command", "") for name, args in self.dispatched
                if name == "run_command"]

    def assertNotClaimed(self, question: str) -> None:
        result = self._cell(question)
        reads = self._reads()
        self.assertNotIn(ID_READ, reads)
        self.assertNotIn(ENTRY_READ, reads)
        self.assertIsNone(ANY_REPLY.search(result.text or ""), result.text)

    def assertAnswersEach(self, question: str, arms) -> None:
        """Each part read by its own arm, in the order asked, and answered by
        that arm's template as a numbered part of one reply."""
        result = self._cell(question)
        self.assertEqual(self._reads(),
                         [ENTRY_READ if arm in ("shell", "home") else ID_READ for arm in arms])
        self.assertEqual(self.asked, [], "the model was asked")
        text, at = _without_scope(result.text or ""), 0
        for number, arm in enumerate(arms, 1):
            part = re.compile(rf"\*\*{number}\.\*\* (?:{REPLY[arm]})").search(text, at)
            self.assertIsNotNone(part, f"part {number} is not the {arm} arm's answer: {text}")
            at = part.end()

    def assertAnswers(self, question: str, arm: str, group: str | None = None) -> None:
        result = self._cell(question)
        self.assertNotEqual(result.source, "current_data_offer", result.text)
        read = ENTRY_READ if arm in ("shell", "home") else ID_READ
        self.assertEqual(self.dispatched, [("run_command", {"command": read})])
        self.assertEqual(self.asked, [], "the model was asked")
        reply = re.fullmatch(REPLY[arm] + r".*", _without_scope(result.text or ""), re.DOTALL)
        self.assertIsNotNone(reply, result.text)
        if group is not None:
            self.assertEqual(reply.group("group") or reply.group("absent"), group)


# ── the cells: red before the correction ────────────────────────────────────

class AnArmClaimsOnlyTheQuestionItCloses(_Turns):

    def test_every_shape_with_a_foreign_tail_is_not_claimed(self) -> None:
        for shape, _arm_asked in SHAPES:
            for tail in FOREIGN:
                question = f"{shape} {tail}?"
                with self.subTest(question=question):
                    self.assertNotClaimed(question)

    def test_a_lead_that_asks_why_or_when_is_not_claimed(self) -> None:
        for shape, _arm_asked in SHAPES:
            if not re.match(r"(?:am|do|can|is)\s", shape, re.IGNORECASE):
                continue
            for lead in LEADS:
                question = f"{lead} {shape[0].lower()}{shape[1:]}?"
                with self.subTest(question=question):
                    self.assertNotClaimed(question)

    def test_a_word_that_names_no_group_is_not_claimed(self) -> None:
        for question in NO_GROUP_NAMED:
            with self.subTest(question=question):
                self.assertNotClaimed(question)

    def test_the_41_phrasings_answered_with_the_wrong_arm(self) -> None:
        for question, arm in WRONG_ARM:
            with self.subTest(question=question):
                if arm is None:
                    self.assertNotClaimed(question)
                elif isinstance(arm, tuple):
                    self.assertAnswersEach(question, arm)
                else:
                    group = (re.search(r"the (\S+) group", question).group(1)
                             if arm == "named_group" else None)
                    self.assertAnswers(question, arm, group)


#: A question about two or more of the arms, each with the arms that answer
#: it in the order asked: the sentences asked on the 9B whose run_command
#: refusal was relayed as the answer (2026-11-04: tip 2 rows 190, 198, 220,
#: 224 and tip 1 row 26), each shape of the elided words, the and-am-I and
#: who-am-I pairs, the comma list, the ampersand and a closing word of when.
TWO_ARMS = (
    ("what is my home directory and my shell?", ("home", "shell")),
    ("what is my home directory and my shell please?", ("home", "shell")),
    ("what's my shell and my uid?", ("shell", "uid")),
    ("what's my shell and my home directory?", ("shell", "home")),
    ("what's my shell and my user name?", ("shell", "user")),
    ("what's my shell and my groups?", ("shell", "groups")),
    ("what's my home directory and my uid?", ("home", "uid")),
    ("what's my uid and my user name?", ("uid", "user")),
    ("what's my user name and my groups?", ("user", "groups")),
    ("what's my login shell and my home directory?", ("shell", "home")),
    ("hey, what's my shell and my home directory?", ("shell", "home")),
    ("what is my home directory and my shell on this laptop?", ("home", "shell")),
    ("show me my groups and my shell", ("groups", "shell")),
    ("tell me my shell and my home directory", ("shell", "home")),
    ("what's my shell, my home directory and my uid?", ("shell", "home", "uid")),
    ("what's my shell, my home directory, and my uid?", ("shell", "home", "uid")),
    ("what's my shell & my uid?", ("shell", "uid")),
    ("what groups am I in and am I in the wheel group?", ("groups", "named_group")),
    ("what groups am I in and am I an admin?", ("groups", "admin")),
    ("am I in the wheel group and am I an admin?", ("named_group", "admin")),
    ("am I an admin and am I in the wheel group?", ("admin", "named_group")),
    ("what groups am I in and who am I?", ("groups", "user")),
    ("am I in the wheel group and who am I?", ("named_group", "user")),
    ("am I an admin and who am I?", ("admin", "user")),
    ("what shell am I using and where is my home directory?", ("shell", "home")),
    ("where is my home directory and what shell do I use?", ("home", "shell")),
    ("am I in the wheel group and the audio group?", ("named_group", "named_group")),
    ("what is my home directory and my shell right now?", ("home", "shell")),
    ("what's my shell and my uid right now?", ("shell", "uid")),
    ("what's my shell and my uid in a shell script?", ("shell", "uid")),
)
#: The same asked of another place (tip 2 rows 191 and 196), each place said back.
TWO_ARMS_ELSEWHERE = (
    ("what is my home directory and my shell on that server?", "on that server"),
    ("what is my home directory and my shell on my other laptop?", "on your other laptop"),
    ("what's my shell and my uid on that server?", "on that server"),
    ("what groups am I in and am I an admin on github?", "on github"),
)
#: A part no arm reads, or a phrase that only qualifies the question: as before.
NOT_TWO_ARMS = ("what's my shell and my favourite color?",
                "what's my shell and my favourite color on github?")


class AQuestionAboutTwoArms(_Turns):

    def test_each_part_is_read_by_its_arm(self) -> None:
        for question, arms in TWO_ARMS:
            with self.subTest(question=question):
                self.assertAnswersEach(question, arms)

    def test_split_into_two_clauses_each_is_answered_by_its_arm(self) -> None:
        for question, first in (("am I an admin and what's my shell?", "admin"),
                                ("what groups am I in and what is my shell?", "groups")):
            with self.subTest(question=question):
                result = self._cell(question)
                self.assertEqual(self._reads(), [ID_READ, ENTRY_READ])
                self.assertEqual(self.asked, [], "the model was asked")
                text = result.text or ""
                self.assertRegex(text, REPLY[first])
                self.assertIn(f"Your login shell is {self.truth['shell']}.", text)

    def test_asked_of_another_place_it_is_told_so_once(self) -> None:
        for question, said in TWO_ARMS_ELSEWHERE:
            with self.subTest(question=question):
                result = self._cell(question)
                self.assertEqual(
                    (held_place(result.text, question), self.dispatched, self.asked),
                    (said, [], []), result.text)

    def test_a_part_no_arm_reads_leaves_the_question_as_before(self) -> None:
        for question in NOT_TWO_ARMS:
            with self.subTest(question=question):
                self.assertNotClaimed(question)
                self.assertNotEqual(self.asked, [], "the model was not asked")

    def test_the_function_reads_the_arms_in_order(self) -> None:
        reader = getattr(intents, "own_account_compound_parts", None)
        self.assertIsNotNone(reader, "intents names no own_account_compound_parts")
        for question, arms in TWO_ARMS:
            with self.subTest(question=question):
                self.assertIsNone(_arm(question))
                self.assertEqual([_arm(part)[0] for part in reader(question) or ()],
                                 list(arms))
        for question in NOT_TWO_ARMS:
            with self.subTest(question=question):
                self.assertIsNone(reader(question))


class EveryArmAnswersItsQuestionHere(_Turns):

    def test_the_shapes_as_asked(self) -> None:
        for question, arm in ASKED:
            with self.subTest(question=question):
                group = (re.search(r"the (\S+) group", question).group(1)
                         if arm == "named_group" else None)
                self.assertAnswers(question, arm, group)

    def test_every_shape_with_a_tail_that_keeps_it_here(self) -> None:
        for shape, arm in SHAPES:
            for tail in LOCAL:
                for mark in ("?", ""):
                    question = f"{shape} {tail}{mark}"
                    with self.subTest(question=question):
                        group = (re.search(r"the (\S+) group", shape).group(1)
                                 if arm == "named_group" else None)
                        self.assertAnswers(question, arm, group)

    def test_a_named_group_is_answered_for_that_group(self) -> None:
        for group in ("root", "sudo", "docker", "wheel"):
            with self.subTest(group=group):
                result = self._cell(f"am I in the {group} group?")
                self.assertEqual(self._reads(), [ID_READ])
                self.assertEqual(
                    result.text,
                    f"Yes, you are in the {group} group." if group in self.truth["groups"]
                    else f"The account database does not list you in a group named {group}.")


class TheOneReadingOfTheQuestionIsTheFunctions(unittest.TestCase):
    """The selector and the template read the arm from intents.own_account_arm,
    and the gate claims by the same pattern: the function's arm for every cell
    above is the arm the router answered it with, or None where it claimed
    nothing."""

    def test_every_cell(self) -> None:
        self.assertIsNotNone(getattr(intents, "own_account_arm", None),
                             "intents names no own_account_arm")
        cells = [(q, arm) for q, arm in ASKED]
        cells += [(f"{shape} {tail}?", None) for shape, _ in SHAPES for tail in FOREIGN]
        cells += [(f"{lead} {shape[0].lower()}{shape[1:]}?", None) for shape, _ in SHAPES
                  if re.match(r"(?:am|do|can|is)\s", shape, re.IGNORECASE) for lead in LEADS]
        cells += [(f"{shape} {tail}{mark}", arm) for shape, arm in SHAPES
                  for tail in LOCAL for mark in ("?", "")]
        cells += [(q, None) for q in NO_GROUP_NAMED]
        cells += list(WRONG_ARM)
        for question, arm in cells:
            with self.subTest(question=question):
                read = _arm(question)
                self.assertEqual(read and read[0], None if isinstance(arm, tuple) else arm)
                if arm == "named_group":
                    self.assertEqual(read[1], re.search(r"the (\S+) group", question).group(1))
                if arm is None or isinstance(arm, tuple):
                    self.assertFalse(re.search(intents.OWN_ACCOUNT_PATTERN, question,
                                               re.IGNORECASE))


# ── a lead or a closing word leaves the arm its question (a second reading) ──
#: The sentences a second reading of the own-account arms put to the tree's
#: router (2026-11-04): each with a lead word or a closing word, on the model or
#: the live-data offer there, each with the arm whose question it asks.
LEAD_OR_CLOSING = (
    ("hey, what groups am I in?", "groups"), ("hey what groups am I in?", "groups"),
    ("so what groups am I in?", "groups"), ("ok, am I an admin?", "admin"),
    ("okay am I an admin?", "admin"), ("please, what's my shell?", "shell"),
    ("tell me what groups am I in", "groups"),
    ("tell me, am I in the wheel group?", "named_group"),
    ("can you tell me what groups am I in?", "groups"),
    ("do you know what groups am I in?", "groups"), ("InterGen, what's my uid?", "uid"),
    ("btw, what's my home directory?", "home"), ("quick question: am I an admin?", "admin"),
    ("one more thing, can I use sudo?", "admin"), ("and am I an admin?", "admin"),
    ("also, what's my shell?", "shell"),
    ("what groups am I a part of?", "groups"), ("what groups am I on?", "groups"),
    ("what groups do I belong in?", "groups"),
    ("am I a part of the wheel group?", "named_group"),
    ("am I currently in the wheel group?", "named_group"),
    ("am I an admin on here?", "admin"), ("am I an admin on this box?", "admin"),
    ("am I an admin on this laptop?", "admin"), ("am I an admin on this system?", "admin"),
    ("am I an admin on this pc?", "admin"), ("am I an admin now here?", "admin"),
    ("what is my shell on this system?", "shell"), ("what's my user id please?", "uid"),
    ("what's my shell please?", "shell"), ("am I an admin, please?", "admin"),
    ("what shell do I use, please?", "shell"),
    ("hey, what groups am I in right now?", "groups"),
    ("hey what groups am I in right now?", "groups"),
    ("so what groups am I in right now?", "groups"), ("ok, am I an admin right now?", "admin"),
    ("okay am I an admin right now?", "admin"), ("please, what's my shell right now?", "shell"),
    ("tell me what groups am I in right now", "groups"),
    ("tell me, am I in the wheel group right now?", "named_group"),
    ("can you tell me what groups am I in right now?", "groups"),
    ("do you know what groups am I in right now?", "groups"),
    ("hey, am I an admin right now?", "admin"), ("hey, what's my uid right now?", "uid"),
    ("btw, what's my home directory right now?", "home"),
    ("InterGen, what's my uid right now?", "uid"),
    ("am I an admin on this laptop right now?", "admin"),
    ("am I an admin here, right now?", "admin"), ("am I an admin, right now?", "admin"),
    ("what groups am I in, right now?", "groups"), ("what's my shell, right now?", "shell"),
    ("right now, what groups am I in?", "groups"), ("right now am I an admin?", "admin"),
    ("what is my current shell right now?", "shell"),
    ("what are my current groups right now?", "groups"),
    ("what groups am I a part of right now?", "groups"),
    ("am I a part of the wheel group right now?", "named_group"),
    ("am I currently in the wheel group right now?", "named_group"),
    ("do I currently have sudo right now?", "admin"), ("is my user an admin right now?", "admin"),
    ("what's my login name right now?", "user"), ("what user am I right now?", "user"),
    ("who am I right now?", "user"),
)
#: Phrases naming another machine, each said back to the person.
ANOTHER_MACHINE = (("on that server", "on that server"),
                   ("on my other laptop", "on your other laptop"),
                   ("on the remote host", "on the remote host"),
                   ("on my server", "on your server"))


class ALeadOrAClosingWordLeavesTheArmItsQuestion(_Turns):

    def test_each_is_answered_by_its_arm_from_the_account_database(self) -> None:
        for question, arm in LEAD_OR_CLOSING:
            with self.subTest(question=question):
                group = (re.search(r"the (\S+) group", question).group(1)
                         if arm == "named_group" else None)
                self.assertAnswers(question, arm, group)

    def test_whether_the_person_is_in_any_group_is_answered_by_the_groups(self) -> None:
        for question, arm in IN_ANY_GROUP:
            with self.subTest(question=question):
                self.assertAnswers(question, arm)

    def test_the_function_reads_the_same_arm(self) -> None:
        for question, arm in LEAD_OR_CLOSING + IN_ANY_GROUP:
            with self.subTest(question=question):
                read = _arm(question)
                self.assertEqual(read and read[0], arm)


class TheOwnAccountAskedOfAnotherMachine(_Turns):
    """Not this machine's to read: the code says so, never a yes or a no, and
    this machine's account database is not read for it."""

    def test_each_shape_is_answered_as_not_this_machines_to_read(self) -> None:
        for shape, _arm_asked in SHAPES:
            for place, said in ANOTHER_MACHINE:
                question = f"{shape} {place}?"
                with self.subTest(question=question):
                    result = self._cell(question)
                    self.assertEqual(
                        (held_place(result.text, question) is not None, self.dispatched,
                         self.asked), (True, [], []), result.text)


#: A service, a site or a place the account could be at, each said back.
ANOTHER_ACCOUNT_PLACE = (("on github", "on github"), ("on gitlab", "on gitlab"),
                         ("on aws", "on aws"), ("on google.com", "on google.com"),
                         ("in the cloud", "in the cloud"),
                         ("at work", "at work"))
#: Phrases that only qualify the question: no place, as before.
QUALIFIERS = ("without a password", "in a shell script", "for scripting",
              "on startup", "on login")


class TheOwnAccountAskedOfAServiceASiteOrAPlace(_Turns):
    """As of another machine: not this machine's to read, never a yes or a
    no, and nothing read; a phrase that only qualifies the question names no
    place, and the question goes on as before."""

    def test_each_shape_is_answered_as_not_this_machines_to_read(self) -> None:
        for shape, _arm_asked in SHAPES:
            for place, said in ANOTHER_ACCOUNT_PLACE:
                question = f"{shape} {place}?"
                with self.subTest(question=question):
                    result = self._cell(question)
                    self.assertEqual(
                        (held_place(result.text, question) is not None, self.dispatched,
                         self.asked), (True, [], []), result.text)

    def test_a_qualifier_names_no_place(self) -> None:
        for shape, _arm_asked in SHAPES:
            for qualifier in QUALIFIERS:
                question = f"{shape} {qualifier}?"
                with self.subTest(question=question):
                    result = self._cell(question)
                    self.assertNotIn("I can only read this machine", result.text or "")


class TheTemplateAnswersOnlyTheDatabasesRecord(unittest.TestCase):

    RECORD = "uid=1001(guest) gid=1001(guest) groups=1001(guest),97(wheel),1002(Developers)"

    def _synth(self, question: str, output: str):
        return ConversationRouter._template_synthesis(question, output, "run_command")

    def test_a_record_without_the_databases_line_is_not_answered(self) -> None:
        bare = "uid=1000(person) gid=1000(person) groups=1000(person),65534(nogroup)"
        for question in ("am I an admin?", "what groups am I in?", "am I in the wheel group?",
                         "what is my uid?"):
            with self.subTest(question=question):
                self.assertIsNone(self._synth(question, bare))
                self.assertIsNotNone(
                    self._synth(question, tool_process.with_account_database_fact(bare)))

    def test_a_group_is_named_as_the_record_spells_it(self) -> None:
        record = tool_process.with_account_database_fact(self.RECORD)
        for question in ("am I in the developers group?", "am I in the Developers group?",
                         "am i in the DEVELOPERS group"):
            with self.subTest(question=question):
                self.assertEqual(self._synth(question, record),
                                 "Yes, you are in the Developers group.")

    def test_the_arm_not_a_word_in_the_sentence_chooses_the_answer(self) -> None:
        record = tool_process.with_account_database_fact(self.RECORD)
        self.assertEqual(self._synth("am I in the root group?", record),
                         "The account database does not list you in a group named root.")
        self.assertEqual(self._synth("am I in the shell group?", record),
                         "The account database does not list you in a group named shell.")
        self.assertIsNone(self._synth("can I sudo without typing a password?", record))
        entry = tool_process.with_account_database_fact(
            "guest:x:1001:1001::/home/guest:/bin/zsh")
        self.assertIsNone(self._synth("what is my home directory and my shell?", entry))
        self.assertIsNone(self._synth("can I use sudo in a shell script?", entry))
        self.assertEqual(self._synth("where is my home directory right now?", entry),
                         "Your home directory is /home/guest.")


if __name__ == "__main__":
    unittest.main()
