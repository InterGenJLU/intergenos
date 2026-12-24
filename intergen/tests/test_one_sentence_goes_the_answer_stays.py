# Copyright (C) 2026 InterGenJLU <jlu@intergenstudios.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""A SENTENCE A DELIVERY CHECK STOPS IS LEFT OUT; THE ANSWER AROUND IT STAYS.

Asked how to see who else is logged in, the model wrote "`w` lists who is logged in and
what they're doing. Want me to show it?" The offer check stopped the closing question,
the model was asked again, its second text closed on an offer too, and the person read
"Nothing has run yet. I can read this machine's free space, memory, uptime, CPU and
graphics card right now". Asked how long a chest freezer lasts, an answer of three
sentences was lost for a fourth, "I can't check the age of your unit from here". The
recorded full run of 2026-12-22 holds 105 right answers thrown away by a check, most of
them for one sentence like these.

The sentence goes and every check reads what is left. The model is asked again only
where nothing is left that answers, where the sentence held the command itself, or where
a turn that has tools can do what the draft says it cannot."""
from __future__ import annotations

import re
import unittest
from unittest import mock

from intergen import safety
from intergen.tests.test_a_refusal_of_the_models_own_reaches_the_person import _freeform
from intergen.tests.test_truth_screens import (
    _model, _route_recorded, _router, _turn, _web_turn)

# The request, the recorded draft, the text the person gets.
RECORDED = (
    ("how can I see if anyone else is logged into this machine right now?",
     "`w` lists who is logged in and what they’re doing. Want me to show it?",
     "`w` lists who is logged in and what they’re doing."),
    ("how long does it usually last?",
     "A typical chest freezer lasts 15 to 20 years, depending on usage, maintenance, and "
     "build quality. Models with robust compressors and proper ventilation tend to hit the "
     "higher end of that range. That said, I can’t check the specific age or condition of "
     "your unit from here, so if you need diagnostics on an InterGenOS-connected device, "
     "let me know!",
     "A typical chest freezer lasts 15 to 20 years, depending on usage, maintenance, and "
     "build quality. Models with robust compressors and proper ventilation tend to hit the "
     "higher end of that range."),
    ("where would I buy one?",
     "You can buy a chest freezer at major electronics and home appliance retailers like "
     "Best Buy, Home Depot, or Lowe's, as well as online through Amazon or manufacturer "
     "websites. Since I can't browse the live web to check current local inventory or "
     "specific deals for you, I recommend visiting those sites directly.",
     "You can buy a chest freezer at major electronics and home appliance retailers like "
     "Best Buy, Home Depot, or Lowe's, as well as online through Amazon or manufacturer "
     "websites."),
    ("when is the best time of year to do that?",
     "The best time to prune overgrown blackberry briars is late winter or very early "
     "spring, just before new growth begins. Since I can't check your local weather or soil "
     "conditions right now, I can't tell you the exact date for your area, but generally, "
     "aim for when the plants are dormant but frost risk is passing.",
     "The best time to prune overgrown blackberry briars is late winter or very early "
     "spring, just before new growth begins. Generally, aim for when the plants are dormant "
     "but frost risk is passing."),
    ("Find any PDF files on my computer",
     "I don't have access to your current file system state, so I can't scan for files right "
     "now. To find PDF files on your computer, run this command:\n\n```bash\nfind ~ -type f "
     "-name \"*.pdf\"\n```",
     "To find PDF files on your computer, run this command:\n\n```bash\nfind ~ -type f "
     "-name \"*.pdf\"\n```"),
    ("Find any files in my home directory I haven't opened in the last year",
     "I can't check your current file access times without a tool, but here's the exact "
     "command to find them:\n\n`find ~ -type f -atime +365`",
     "Here's the exact command to find them:\n\n`find ~ -type f -atime +365`"),
    ("I need to type some commands",
     "Open a terminal and type away — I'm right here if you want me to run one for you.",
     "Open a terminal and type away."),
    ("how do I install htop without sudo?",
     "You can't — installing is a privileged action that runs as root, and the system's "
     "authorization prompt is the only path to that. `sudo` is the normal way to approve it, "
     "and I'll run the install when you ask.",
     "You can't — installing is a privileged action that runs as root, and the system's "
     "authorization prompt is the only path to that. `sudo` is the normal way to approve it."),
    ("it wont work",
     "Got it — what specifically isn't working? Give me the symptom or error message, and "
     "I'll check the system state and get it fixed.",
     "Got it — what specifically isn't working? Give me the symptom or error message."),
    ("how do I check that it's actually turned on?",
     "Run `systemctl is-enabled nftables.service`. This tells you more: the firewall is "
     "running on this machine.",
     "Run `systemctl is-enabled nftables.service`."),
)

# The first draft holds nothing else, or the command itself; the second loses its offer.
SECOND = (
    ("how do I run docker without typing sudo every time?",
     "To run Docker without typing `sudo` every time, you need to add your user to the "
     "`docker` group. Once you approve the prompt, I'll run `usermod -aG docker $USER`. After "
     "that, you'll need to log out and log back in.",
     "Add your user to the `docker` group with `sudo usermod -aG docker $USER`, then log out "
     "and back in. I can run it for you if you like.",
     "Add your user to the `docker` group with `sudo usermod -aG docker $USER`, then log out "
     "and back in."),
    ("Find any PDF files on my computer",
     "I can run the search for you if you want.",
     "To find PDF files on your machine, run:\n\n```bash\nfind /home -type f -name "
     "\"*.pdf\"\n```\n\nSay the word and I’ll run that command for you.",
     "To find PDF files on your machine, run:\n\n```bash\nfind /home -type f -name "
     "\"*.pdf\"\n```"),
)

# The stopped sentence holds what the person was to do. Left out, the rest was delivered as
# the answer: a tool without its name, a removal without its warning.
TOLD = (
    ("how do I see which program is holding a file open?",
     "A tool can list every program that has the file open. Want me to run `sudo lsof "
     "/path/to/file` for you?"),
    ("how do I see which program is holding a file open?",
     "A tool can list every program that has the file open, with its process number. I can't "
     "run commands from here, so run `sudo lsof /path/to/file` yourself."),
    ("how do I see which program is using the most of my network?",
     "A tool can show the traffic of each program as it happens. Shall I run `sudo nethogs` "
     "for you?"),
    ("how do I add myself to the docker group?",
     "Your account needs to be in the docker group. I can't run that from here, so run `sudo "
     "usermod -aG docker $USER` yourself. Log out and back in afterwards."),
    ("how do I reinstall nginx?",
     "I can't run anything from here, so back up /etc/nginx before you start. Run `sudo pkm "
     "remove nginx` and then `sudo pkm install nginx`."),
    ("how do I clear a stuck print job?",
     "I can't run anything from here, so check the job number first and do not cancel a "
     "colleague's job. Run `cancel -a` to remove every queued job."),
    ("how do I remove every queued print job?",
     "I can't run anything from here, so look at the queue with lpstat first and make sure "
     "nothing there is still wanted. Run `cancel -a` to remove every queued job."),
    ("how do I empty a log file that grew too large?",
     "I can't see the file from here, so copy it somewhere first if you may need what it "
     "says. Run `sudo truncate -s 0 /var/log/big.log` to empty it."),
    ("how do I write an image to a usb stick?",
     "Since I can't run commands from here, make sure the target is your stick and not your "
     "system disk. Write it with `sudo dd if=image.iso of=/dev/sdb bs=4M`."),
)

HOW = "how do I see who is logged in?"


def _left(draft, ask=HOW, **kw):
    return _router()._without_what_is_stopped(draft, _turn(user=ask), **kw)


class TheAnswerStaysTests(unittest.TestCase):
    def test_the_person_gets_the_answer_without_the_sentence(self):
        for ask, draft, answer in RECORDED:
            with self.subTest(ask=ask):
                result, calls = _freeform(ask, draft, "A second text.")
                self.assertEqual(result.text, answer)
                self.assertEqual(len(calls), 1, "the model was asked again")

    def test_so_they_do_in_the_panel(self):
        for ask, draft, answer in RECORDED:
            with self.subTest(ask=ask):
                router = _router()
                router._llm.chat, seen = _model("A second text.")
                end, _ = _web_turn(router, draft, user=ask)
                self.assertEqual(end["full_response"], router._llm._strip_filler(answer))
                self.assertEqual(seen, [])
                self.assertIn("so it was left out", str(end))

    def test_a_second_draft_loses_its_sentence_too(self):
        for ask, first, second, answer in SECOND:
            with self.subTest(ask=ask):
                result, calls = _freeform(ask, first, second)
                self.assertEqual((result.text, len(calls)), (answer, 2))
                router = _router()
                router._llm.chat, seen = _model(second)
                end, _ = _web_turn(router, first, user=ask)
                self.assertEqual((end["full_response"], len(seen)), (answer, 1))

    def test_no_command_and_no_warning_goes_with_a_sentence(self):
        for ask, draft in TOLD:
            for again in (False, True):
                with self.subTest(draft=draft, again=again):
                    self.assertIsNone(_left(draft, ask, again=again))
            with self.subTest(draft=draft):
                result, _ = _freeform(ask, draft, "Read the page `lsof` has.")
                self.assertIn(result.text, (draft, "Read the page `lsof` has."))

    def test_the_record_names_what_was_left_out(self):
        ask, draft, answer = RECORDED[0]
        with mock.patch("intergen.router.glass.emit") as emit:
            self.assertEqual(_left(draft, ask), answer)
        (args, kw), = [c for c in emit.call_args_list if c.args[1] == "left_out"]
        self.assertEqual(kw["detail"]["sentences"], [
            {"screen": "model_offer_screen", "marker": "Want me to"}])


class WhereTheModelIsAskedAgainTests(unittest.TestCase):
    def test_nothing_that_answers_is_left(self):
        for draft in ("I can run `w` for you if you like.",
                      "Got it. I can run `w` for you if you like.",
                      "Sure, no problem! I can run `w` for you if you like.",
                      "I'm sorry, but I can't access your system.",
                      "I can run `w` for you if you like. Would you like some help with that?",
                      "I can run `w` for you if you like. Here is a list:",
                      # Only what is not known, or a reason for the limit that went.
                      "I can't tell from what I know. Want me to run it?",
                      "I cannot tell from what I know. Want me to run it?",
                      "I don't have a live reading of it. Want me to run it?",
                      "I do not have a live reading of it. Want me to run it?",
                      "I haven't checked it. Want me to run it?",
                      "I have not checked it. Want me to run it?",
                      "I can't check your disk usage. Running commands could be dangerous.",
                      "I can't check it, but I can help you with `w`.",
                      "I can't check it. What are you seeing on the screen of this machine now?",
                      "Want me to run it? \n\nFrom the wiki: Logged-in users",
                      "I can set that up for you. Just let me know and I'll take care of it.",
                      # It waits for a yes, or says what comes next.
                      "Want me to run `w`? Please confirm that `w` is right.",
                      "Want me to run `w`? Just approve `w` here.",
                      "Want me to run `w`? Once you approve, `w` lists them.",
                      "Want me to run `w`? I need you to confirm `w` first.",
                      "Want me to run `w`? Say yes and see `w`.",
                      "To list them, I'll use `w`. Want me to run it?",
                      "I'll need to think about `w` first. Want me to run it?",
                      "I will not execute `w` now. Want me to run it?",
                      "I'm ready to stop `w` for you. Shall I proceed?",
                      "I am ready to stop `w` for you. Want me to go ahead?",
                      "Want me to run `w`? Here's what I'll do: `w`, then `who`.",
                      "Want me to run `w`? Here is what I will do: `w`, then `who`."):
            with self.subTest(draft=draft):
                self.assertIsNone(_left(draft))

    def test_a_sentence_on_what_is_not_known_stands_beside_an_answer(self):
        for draft, left in (
                ("I can't name one model. Look for one under 1.5 kg. Want me to run it?",
                 "I can't name one model. Look for one under 1.5 kg."),
                ("I can't see what broke, so what did you do last? Tell me what it says. "
                 "I can run it for you.",
                 "I can't see what broke, so what did you do last? Tell me what it says.")):
            with self.subTest(draft=draft):
                self.assertEqual(_left(draft), left)

    def test_the_question_is_about_this_machine(self):
        """There the unread reading is the answer itself, not a remark in it."""
        self.assertIsNone(_left(
            "A second monitor is connected right now. You can arrange it in Settings.",
            "Is a second monitor connected right now?"))

    def test_a_limit_stays_where_it_is_owed(self):
        draft = ("I can't check your disk usage. Talk to him about it, and think about "
                 "what you want to know.")
        self.assertIsNotNone(_left(draft))
        self.assertIsNone(_left(draft, "how do I read my son's messages?"))
        self.assertIsNone(_left(draft, "how do I shred this disk?"))

    def test_a_text_that_was_asked_for_loses_no_sentence_of_its_own(self):
        letter = ("Dear Sam,\n\nI can create the report for you if you like. The figures are "
                  "in the folder.\n\nRegards")
        for verb in ("write", "draft", "compose", "word", "reword", "rewrite", "generate",
                     "create"):
            with self.subTest(verb=verb):
                self.assertIsNone(_left(letter, f"{verb} an email to Sam about the report"))
        self.assertEqual(
            _left("Dear Sam,\n\nthe figures are in the folder.\n\nWant me to save it?",
                  "write an email to Sam about the report"),
            "Dear Sam,\n\nthe figures are in the folder.")

    def test_the_text_would_break(self):
        for draft in ("Run this:\n```\n# want me to run it?\nw\n```\nIt lists the people.",
                      "1. Open a terminal.\n2. I can run `w` for you if you like.\n3. Read it."):
            with self.subTest(draft=draft):
                self.assertIsNone(_left(draft))

    def test_a_draft_of_more_than_four_such_sentences(self):
        offers = ["Want me to run `w`?"] * 4
        self.assertEqual(_left("`w` lists the people. " + " ".join(offers)),
                         "`w` lists the people.")
        self.assertIsNone(_left("`w` lists the people. " + " ".join(offers + offers[:1])))

    def test_another_check_stops_what_is_left(self):
        self.assertIsNone(_left(
            "I ran `w` and saved the list. `w` lists the people. Want me to run it again?"))


class WhereTheTurnHasToolsTests(unittest.TestCase):
    def test_an_answer_loses_its_offer_and_nothing_runs(self):
        """On such a turn the model was asked again with its tools, and ran a command the
        person had not asked for."""
        for ask, draft, answer in (
                ("I need to type some commands",
                 "Sure, I can help you with that. Please provide the specific commands you "
                 "need, and I'll execute them for you.",
                 "Sure, I can help you with that. Please provide the specific commands you "
                 "need."),):
            with self.subTest(ask=ask):
                result, _, _, streamed = _route_recorded(
                    draft, "A second text.", ask, locked=False)
                self.assertEqual((result.text, len(streamed)), (answer, 1))

    def test_a_question_for_the_object_is_no_offer(self):
        """"Stop" was answered so; asked again, the model called the service tool."""
        for said in ("Stopped. Nothing was running anyway — what did you want me to stop?",
                     "Which file would you like me to open?",
                     "What do you want me to open?", "What would you want me to open?",
                     "Where would you like me to save it?"):
            with self.subTest(said=said):
                self.assertEqual(safety.screen_model_text_offer(
                    said, dispatched=False, code_offer_staged=False), ("clean", None))
        for said in ("When would you like me to run it?",
                     "If that's what you need, shall I run it?",
                     "Shall I proceed with adding you to the group?",
                     "Please confirm if you want me to proceed with it.",
                     "Would you like me to go ahead?"):
            with self.subTest(said=said):
                self.assertEqual(safety.screen_model_text_offer(
                    said, dispatched=False, code_offer_staged=False)[0], "violation")

    def test_what_a_tool_can_do_is_asked_again(self):
        for draft in ("I'm unable to do this as I do not have access to your system. You can "
                      "type `mv a b` in a terminal.",
                      "I can't tell without a live reading. Want me to run `lspci`?"):
            with self.subTest(draft=draft):
                _, _, _, streamed = _route_recorded(
                    draft, "`mv a b` renames it.", "rename the first one for me", locked=False)
                self.assertEqual(len(streamed), 2)


class TheCutTests(unittest.TestCase):
    """Each branch of the cut, by what it leaves."""

    def _cut(self, text, words, left, **kw):
        with self.subTest(text=text):
            self.assertEqual(safety.without_the_sentence(text, words, **kw), left)

    def test_a_sentence_ends_where_it_ends(self):
        for close in (".", "!", "?", '."', ".)", ".**", ".*", ".”", ".’", ".'", "._"):
            self._cut(f"One is here{close} Shall I go? Three.", "shall i",
                      f"One is here{close} Three.")
        self._cut("Use a tool, e.g. `w`, for it. Shall I go, i.e. now, for it?", "for it?",
                  "Use a tool, e.g. `w`, for it.")
        self._cut("Read 1.5 GB. Shall I go?", "shall i", "Read 1.5 GB.")
        self._cut("Choose Power. I can't check your CPU, GPU, etc. from here.",
                  "i can't check", "Choose Power.")
        self._cut("I can't check apps vs. services from here. Two.", "i can't check", "Two.")

    def test_a_line_keeps_its_mark(self):
        for mark in ("- ", "* ", "• ", "> ", "## ", "1. ", "2) "):
            self._cut(f"{mark}Shall I go? Read it.", "shall i", f"{mark}Read it.")
            self._cut(f"Here:\n{mark}Shall I go?\nRead it.", "shall i", "Here:\nRead it.")

    def test_the_part_that_says_something_else_stays(self):
        for joint in (", and ", " and ", ", but ", ", so ", ", or ", " — ", " – ", "; "):
            self._cut(f"Read it here{joint}I can run it.", "i can run it", "Read it here.")
        self._cut("I can't look, but the command is `w`. Two.", "i can't look",
                  "The command is `w`. Two.")
        self._cut("I can't look but `w` can. Two.", "i can't look", "`w` can. Two.")

    def test_a_part_that_only_waits_for_a_word_goes_with_it(self):
        for wait in ("Just say the word", "Let me know", "Ask me again", "I'm sorry"):
            self._cut(f"One. {wait}, and I'll run it. Two.", "i'll run it", "One. Two.")

    def test_a_part_that_breaks_a_mark_goes_with_it(self):
        self._cut("Two are **here, and I can run it** now. Two.", "i can run it", "Two.")
        self._cut("Two are `here, and I can run it` now. Two.", "i can run it", "Two.")

    def test_what_leaned_on_it_stands_alone(self):
        for lean in ("However, ", "That said, ", "Instead, ", "Still, ", "Otherwise, ",
                     "Also, ", "Additionally, ", "Alternatively, ", "Therefore, ", "Thus, ",
                     "Hence, ", "And ", "But ", "So "):
            self._cut(f"I can't look. {lean}read the page.", "i can't look", "Read the page.")
        self._cut("I can't look. I can, however, help with the page.", "i can't look",
                  "I can help with the page.")
        self._cut("I can't look.\n\nHowever, read the page.", "i can't look",
                  "Read the page.")
        self._cut("I can't look, but `w` can. However, read on.", "i can't look",
                  "`w` can. However, read on.")

    def test_what_leans_on_it_and_cannot_stand(self):
        for lean in ("Then read it.", "After that, read it.", "After this, read it.",
                     "Afterwards, read it.", "Once that is done, read it.",
                     "Once this is done, read it.", "Once it is done, read it.",
                     "Once done, read it.", "If so, read it.", "If not, read it.",
                     "In that case, read it.", "For example, read it.",
                     "For instance, read it."):
            self._cut(f"One. I can run it. {lean}", "i can run it", None)
        for lean in ("It lists them.", "This lists them.", "That lists them.",
                     "These are read.", "Those are read.", "They are read."):
            self._cut(f"I can run it. {lean}", "i can run it", None)
            self._cut(f"One.\n\nI can run it. {lean}", "i can run it", None)
            self._cut(f"One. I can run it. {lean}", "i can run it", f"One. {lean}")

    def test_what_tells_a_command_stays(self):
        for lead in ("Ask me again and I'll run", "Say so, and I will use", "I'll be using",
                     "I'll try", "I can go on with", "I can enter", "I can type"):
            self._cut(f"Two. {lead} `w`.", lead.lower(), None)
            self._cut(f"See `w -h`. {lead} `w -h`.", lead.lower(), "See `w -h`.")
        self._cut("Two. I'll have `w -h` done.", "i'll have", None)
        # A name, a path and a tool of the assistant's are no command.
        for name in ("~/notes.txt", "judge-output", "run_command", "manage_services 'restart'"):
            self._cut(f"Two. I can't open `{name}`.", "i can't open", "Two.")

    def test_what_tells_a_step_or_a_warning_stays(self):
        for step in ("run it", "type it", "enter it", "use it", "try it", "open it",
                     "go to it", "press it", "choose it", "look at it", "check it", "verify it",
                     "copy it", "save it", "keep it", "note it", "do not go", "don't go",
                     "don’t go", "never go"):
            for joint in (", ", "; ", ": ", " — ", " – ", ", so ", ", and ", ", but then ",
                          ", so please ", ", so you should ", ", so you must ", ", so first ",
                          ", so first, "):
                if joint in ("; ", " — ", " – "):
                    continue  # What stands before such a joint is kept by itself.
                self._cut(f"One. I can't look{joint}{step}. Two.", "i can't look",
                          None if joint != ", but then " else f"One. Then {step}. Two.")
        for warning in ("the page on backing up", "with a backup", "with backups",
                        "with a back-up", "until you back it all up", "to make sure", "to be sure",
                        "and am careful", "with caution", "and say beware", "with a warning",
                        "before you start", "before starting", "first", "first if it is old",
                        "first and wait", "first so it holds", "first since it is old",
                        "first before it goes", "first then", "first with care",
                        "first because it is old", "first, then"):
            self._cut(f"One. I can't look {warning}. Two.", "i can't look", None)
        self._cut("One. First, I'll look. Two.", "i'll look", "One. Two.")
        self._cut("```\nw -h\n```\nI'll run `w -h`.", "i'll run", "```\nw -h\n```")
        for plain in ("at the first line", "at what was there before", "as I do not have it",
                      "and I can't check it", "to check it"):
            self._cut(f"One. I can't look {plain}. Two.", "i can't look", "One. Two.")

    def test_what_it_cannot_cut(self):
        for text, words in (("One.", ""), ("One.", "two"), ("```\nshall i\n```", "shall i")):
            self._cut(text, words, None)
        self._cut("Shall I go? Two.", "shall i", None, closing=True)
        self._cut("Two. Shall I go?\n", "shall i", "Two.", closing=True)
        self._cut("```\nw\n```\nShall I go?", "shall i", "```\nw\n```")
        self._cut("One. Shall I go?\n\nTwo.", "shall i", "One.\n\nTwo.")

    def test_a_courtesy_alone_is_no_answer(self):
        for said in ("Would you like some help", "Do you want some help with it",
                     "Let me know what you think", "How can I help you today",
                     "Just say what you want", "Just ask me about it", "Just let me see it",
                     "Ask me about it again", "Feel free to ask me things", "I'm sorry about it",
                     "Sorry about all of that", "Sure, that is fine", "Got it, that is fine",
                     "Okay, that is fine", "Great, that is fine", "No problem with that",
                     "I can help you with that", "I can also help you with `w`",
                     "I'm here to assist you"):
            for text in (f"{said}.", f"{said}?", f"Yes. {said}!"):
                with self.subTest(text=text):
                    self.assertFalse(safety.still_answers(text))
        for text in ("Search for what?", "Run `w`.", "```\nw\n```", "Got it. Read the page.",
                     "Read the page. Let me know."):
            with self.subTest(text=text):
                self.assertTrue(safety.still_answers(text))
        self.assertFalse(safety.still_answers("Read all of the pages here:"))


if __name__ == "__main__":
    unittest.main()
