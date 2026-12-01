# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A state question is read past its opening, and a time tail names no place.

The state-question gate (router._state_question) took a sentence as a
question about the machine only when its first word, after the lead-ins it
knew, was a question word, a yes-no opener or a request for a reading. A
question opened by a clause saying how to answer it ("without going online,
is secure boot on") or by a word of its opening typed one key off ("plaese
is the firewall running now", "can you tlel me is the system up to date")
was no question to it, so the reading that answered it at release
0.1.0-343 was never asked and the model answered in its own words. The
place readers took a time tail after "on" or "at" ("is secure boot on these
days", "at thiis moment") for another place, so the reading was refused
there too.

The gate now reads each sentence through the closed lists of
reading_openings (data/reading-openings.json): a clause of the list closed by
a comma or a colon is set aside, and a typed-off word the list names reads as
its word; the place readers close on the time tails of
intents._PLACE_CLOSING_WORDS. What is pinned here:

  * each question of the class, as the corpus holds it, takes the reading
    release 0.1.0-343 gave it;
  * the state guard reads a memory or process question past a typed-off
    lead-in, and the keyword route's place reader names no place for a
    typed-off time tail;
  * a statement or an act behind the same openings still takes no reading
    (a reading of the machine answers only a question about it);
  * the lists are closed: no ordinary word one edit from an opening's word
    is read as that word, no entry is set aside without its comma, and a list
    that cannot be read leaves every sentence as typed, with a warning.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from intergen import intents, router
from intergen.tests.test_a_reading_answers_only_a_question import _direct_reading
from intergen.tests.test_router_direct_answer import _da_router

# Each question of the class (the round's corpus key after it) and the reading
# release 0.1.0-343 answered it with.
QUESTIONS = (
    ('pleaase how long has the system been running', 'uptime'),  # 2889
    ('plese how long since the last reboot', 'uptime'),  # 2927
    ("telll me what's the uptime", 'uptime'),  # 4461
    ('can you telll me is the system up to date these days?', 'pending_updates'),  # 4580
    ('can you tell me is secure boot on these days', 'secure_boot'),  # 4652
    ('quick question: is secure boot on these days', 'secure_boot'),  # 4909
    ('is secure boot on these days', 'secure_boot'),  # 4986
    ('i neeed to know, is the system up to date currently', 'pending_updates'),  # 5058
    ('hey, tlel me how long has the machine been up right now?', 'uptime'),  # 7303
    ('can you tlel me why is the battery so loud', 'battery'),  # 9366
    ('cuold you tell me are there security updates pending now', 'pending_updates'),  # 9770
    ('can you tlel me is the system up to date at the moment?', 'pending_updates'),  # 9913
    ('can you check is secure boot on currntly', 'secure_boot'),  # 10001
    ('could you tlel me is secure boot on right now?', 'secure_boot'),  # 10044
    ('can you tell me is secure boot on at thiis moment?', 'secure_boot'),  # 10139
    ('quick question: waht is the hostname?', 'hostname'),  # 14434
    ('can you cehck do i have pending updates at the moment?', 'pending_updates'),  # 17856
    ('without searching the web, what ports are open?', 'listening_sockets'),  # 18059
    ('without searching the web, what ports are open', 'listening_sockets'),  # 18070
    ("would you please sohw me what's listening for me", 'listening_sockets'),  # 18081
    ('without searching the web, is the system up to date?', 'pending_updates'),  # 18089
    ('without searching the web, is the system up to date', 'pending_updates'),  # 18100
    ('without searching the web, is secure boot on?', 'secure_boot'),  # 18184
    ('without searching the web, is secure boot on', 'secure_boot'),  # 18195
    ('withhout searching the web, is secure boot on', 'secure_boot'),  # 18205
    ('please lisst listening ports now', 'listening_sockets'),  # 18234
    ('cehck the security posture for me', 'security_posture'),  # 18236
    ('no web search, what ports are open?', 'listening_sockets'),  # 18272
    ('no web search, what ports are open', 'listening_sockets'),  # 18282
    ('no web search, is the system up to date?', 'pending_updates'),  # 18299
    ('no web search, is the system up to date', 'pending_updates'),  # 18309
    ('can you check what is the security status at ths moment?', 'security_posture'),  # 18343
    ('no web search, is secure boot on?', 'secure_boot'),  # 18383
    ('no web search, is secure boot on', 'secure_boot'),  # 18393
    ('so what is listening on port 22 these days', 'listening_sockets'),  # 18444
    ('is secure boot on these days', 'secure_boot'),  # 18448
    ('is secure boot on these dyas', 'secure_boot'),  # 18457
    ('offline please, what ports are open?', 'listening_sockets'),  # 18468
    ('offline please, what ports are open', 'listening_sockets'),  # 18478
    ('OFFLINE PLEASE, WHAT PORTS ARE OPEN', 'listening_sockets'),  # 18488
    ('offline please, is the system up to date?', 'pending_updates'),  # 18497
    ('offline please, is the system up to date', 'pending_updates'),  # 18507
    ('OFFLINE PLEASE, IS THE SYSTEM UP TO DATE', 'pending_updates'),  # 18516
    ('pleaase show me the security status for me', 'security_posture'),  # 18577
    ('offline please, is secure boot on?', 'secure_boot'),  # 18584
    ('offline please, is secure boot on', 'secure_boot'),  # 18594
    ('please shw me the security status please', 'security_posture'),  # 18606
    ('tell me, what is listening on the network these days', 'listening_sockets'),  # 18832
    ('without going online, what ports are open?', 'listening_sockets'),  # 18865
    ('without going online, what ports are open', 'listening_sockets'),  # 18875
    ('without going online, is the system up to date?', 'pending_updates'),  # 18894
    ('without going online, is the system up to date', 'pending_updates'),  # 18904
    ('can you shw me the security status now', 'security_posture'),  # 18972
    ('without going online, is secure boot on?', 'secure_boot'),  # 18979
    ('without going online, is secure boot on', 'secure_boot'),  # 18989
    ('wihtout going online, is secure boot on', 'secure_boot'),  # 18999
    ('hey which ports are open at this moemnt', 'listening_sockets'),  # 19050
    ('are there any security updates pending at this moemnt', 'pending_updates'),  # 19275
    ('can you check is secure boot on these days?', 'secure_boot'),  # 19408
    ('locally, what ports are open?', 'listening_sockets'),  # 19409
    ('locally, what ports are open', 'listening_sockets'),  # 19418
    ('LOCALLY, WHAT PORTS ARE OPEN', 'listening_sockets'),  # 19426
    ('would you gvie me a security overview now', 'security_posture'),  # 19502
    ('locally, is secure boot on?', 'secure_boot'),  # 19509
    ('locally, is secure boot on', 'secure_boot'),  # 19518
    ('would you gvie me a security overview for me', 'security_posture'),  # 19526
    ('what is listening on port 22 these days', 'listening_sockets'),  # 19579
    ('from this machine, what ports are open?', 'listening_sockets'),  # 19584
    ('from this machine, what ports are open', 'listening_sockets'),  # 19593
    ('from this machine, is the system up to date?', 'pending_updates'),  # 19610
    ('from this machine, is the system up to date', 'pending_updates'),  # 19619
    ('plese which ports are open', 'listening_sockets'),  # 19623
    ('From this machine, is the system up to date', 'pending_updates'),  # 19627
    ('quick question: what is listening on port 22 these days?', 'listening_sockets'),  # 19640
    ('QUICK QUESTION: WHAT IS LISTENING ON PORT 22 THESE DAYS?', 'listening_sockets'),  # 19649
    ('from this machine, is secure boot on?', 'secure_boot'),  # 19688
    ('from this machine, is secure boot on', 'secure_boot'),  # 19697
    ('FROM THIS MACHINE, IS SECURE BOOT ON', 'secure_boot'),  # 19705
    ('i neeed to know, which ports are open at the moment?', 'listening_sockets'),  # 19752
    ('plese how long has the machine been up these days?', 'uptime'),  # 20143
)
STATEMENTS_AND_ACTS = (
    'would you please restore the battery',  # 7669
    'would you please resore the battery',  # 7679
    "can you kick the battery, it's not responding",  # 7729
    "Can you kick the battery, it's not responding",  # 7738
    'please restart the battery',  # 7872
    'Please restart the battery',  # 7881
    'the battery is broken and the fans not working',  # 7974
    'help me, the battery keeps dropping, fix it if you can',  # 8131
    'could you get going again the battery',  # 8159
    'no web search, the battery keeps crashing, fix it',  # 8280
    "ok so the battery hangs, see what's wrong and fix it",  # 8368
    "no web search, the battery won't turn on, figure out why and fix it",  # 8565
    "NO WEB SEARCH, THE BATTERY WON'T TURN ON, FIGURE OUT WHY AND FIX IT",  # 8573
    'hey, the battery is frozen, fix it',  # 8613
    'locally, nginx drains the battery, what is wrong',  # 8665
    'please get going again the battery',  # 8717
    'from this machine, the battery is making noise, figure out why and fix it',  # 8863
    'restart the battery',  # 8892
    'the battery is not detected, fix it if you can',  # 8949
    'hey the battery is very slow, diagnose it',  # 8966
    'without going online, the battery is very slow, please fix it',  # 9110
    'locally, the update drains the battery, what is wrong',  # 9120
    'please revive the battery',  # 9172
    'PLEASE REVIVE THE BATTERY',  # 9181
    'firefox drains the battery and firefox loud',  # 9206
    'the wifi drains the battery and the printer stuck, look into it',  # 9278
    'help me, the battery is very slow, can you sort it',  # 9309
    'the network drains the battery and the screen loud, what is wrong',  # 9316
    'hlep me, the battery is very slow, can you sort it',  # 9319
    'quick one: the model server drains the battery, figure out why and fix it',  # 9334
    'quiick one: the model server drains the battery, figure out why and fix it',  # 9342
    "can you please reconnect the battery, it won't come back",  # 9443
    "um, the fans drains the battery, what's going on",  # 9467
    'ok so sort out the battery',  # 9468
    "Um, the fans drains the battery, what's going on",  # 9475
    "um, the battery won't work, diagnose it",  # 9550
    'thunderbird drains the battery and the bluetooth stuck, fix it',  # 9601
    'help me, the battery hangs, what is wrong',  # 9640
)

# The time tail after "on" or "at" in a question whose reading was refused as
# asked about another place; the encryption reading is asked once it is read.
ENCRYPTION_TAILS = (
    "is full disk encryption on these days",  # 19069
    "IS FULL DISK ENCRYPTION ON THESE DAYS",  # 19078
    "could you tell me is full disk encryption on these days",  # 19096
)
# The state guard's memory and process questions behind a typed-off lead-in.
GUARD_QUESTIONS = (
    "i need to knw how many programs are going now?",  # 3000
    "tlel me how much ram is taken right now?",  # 3103
    "i want to knoow how much memory is in use?",  # 7473
    "i wnat to know how much memory is in use at this moment?",  # 7620
    "hey, tlel me how much memory is in use at the moment?",  # 20120
    "i want to knoow how much memory is in use currently",  # 25292
)
KEYWORD_TAIL = "please is anything running in the background at ths moment?"  # 7367
# Ordinary words one edit from a word an opening holds (the corpus measure of
# the edit rule this list stands in place of: go and do, no and now, that and
# what, won't and don't, the words the plan's author named): each stays as typed.
ORDINARY_NEAR_AN_OPENING = ("go", "no", "my", "that", "put", "add", "kill", "git",
                            "rust", "won't", "doing", "form", "count", "crash",
                            "tel", "jut", "wold", "sell", "well")


def _guard_reads(text: str) -> bool:
    r = _da_router()
    return (router.ConversationRouter._looks_like_state_question(r, text.lower())
            and bool(router._reading_stage_question(text)))


class TheClassQuestionsTakeTheirReadingTests(unittest.TestCase):

    def test_each_question_takes_the_reading_the_release_gave_it(self):
        for text, intent in QUESTIONS:
            with self.subTest(text=text):
                self.assertEqual(_direct_reading(text), intent)

    def test_the_two_rows_of_the_finding(self):
        self.assertEqual(_direct_reading("plaese is the firewall running now"), "firewall")
        self.assertEqual(_direct_reading("without going online, is secure boot on"),
                         "secure_boot")

    def test_the_encryption_question_with_a_time_tail(self):
        for text in ENCRYPTION_TAILS:
            with self.subTest(text=text):
                self.assertEqual(_direct_reading(text), "encrypted_root")

    def test_the_state_guard_reads_past_a_typed_off_lead_in(self):
        for text in GUARD_QUESTIONS:
            with self.subTest(text=text):
                self.assertTrue(_guard_reads(text))

    def test_a_typed_off_time_tail_names_no_other_place(self):
        self.assertIsNone(intents.another_place_named(KEYWORD_TAIL))


class TheSameOpeningsBeforeAStatementOrAnActTests(unittest.TestCase):

    def test_a_statement_or_an_act_takes_no_reading(self):
        for text in STATEMENTS_AND_ACTS:
            with self.subTest(text=text):
                self.assertIsNone(_direct_reading(text))

    def test_a_statement_behind_a_clause_asks_nothing(self):
        for text in ("without going online, I closed the listening ports.",
                     "offline please, I closed the listening ports.",
                     "plaese, I closed the listening ports.",
                     "from this machine, I turned secure boot off."):
            with self.subTest(text=text):
                self.assertEqual(router._state_question(text, router._DA_LISTENING_RE), "")


class TheTimeTailsTests(unittest.TestCase):

    TAILS = ("these days", "these dyas", "nowadays", "currntly", "at thiis moment",
             "at ths moment", "at this moemnt", "currently", "at this moment", "right now")

    def test_a_time_tail_after_on_or_at_is_no_place(self):
        for tail in self.TAILS:
            for text in (f"is secure boot on {tail}", f"which ports are open {tail}"):
                with self.subTest(text=text):
                    self.assertIsNone(intents.another_place_named(text))
                    self.assertEqual(intents.without_a_local_place(text), text)

    def test_a_place_after_on_is_still_a_place(self):
        self.assertEqual(intents.another_place_named("is secure boot on web1"), "on web1")
        self.assertEqual(intents.another_place_named("is secure boot on web1 these days"),
                         "on web1")


class TheClosedListTests(unittest.TestCase):

    def setUp(self):
        from intergen import reading_openings
        self.ro = reading_openings
        self.data = json.loads((Path(reading_openings.__file__).with_name("data")
                                / "reading-openings.json").read_text())

    def test_each_typed_off_word_reads_as_its_word_in_the_opening(self):
        for typed, word in self.data["typed_off"].items():
            with self.subTest(typed=typed):
                self.assertEqual(self.ro.plain_opening(f"{typed} is secure boot on"),
                                 f"{word} is secure boot on")

    def test_an_ordinary_word_near_an_openings_word_stays_as_typed(self):
        for word in ORDINARY_NEAR_AN_OPENING:
            with self.subTest(word=word):
                self.assertNotIn(word, self.data["typed_off"])
                self.assertEqual(self.ro.plain_opening(f"{word} the open ports"),
                                 f"{word} the open ports")

    def test_a_word_past_the_opening_stays_as_typed(self):
        text = "is the firewall on one two three four plese"
        self.assertEqual(self.ro.plain_opening(text), text)

    def test_each_clause_is_set_aside_only_where_its_comma_closes_it(self):
        for clause in self.data["clauses"]:
            with self.subTest(clause=clause):
                self.assertEqual(self.ro.without_opening_clause(f"{clause}, is secure boot on"),
                                 "is secure boot on")
                self.assertEqual(self.ro.without_opening_clause(f"{clause} packages are fine"),
                                 f"{clause} packages are fine")

    def test_a_list_that_cannot_be_read_leaves_the_sentence_as_typed(self):
        self.ro._lists.cache_clear()
        try:
            with mock.patch.object(self.ro, "_PATH", Path("/nonexistent/reading-openings.json")), \
                    self.assertLogs("intergen.reading_openings", level="WARNING"):
                self.assertEqual(self.ro.plain_opening("plaese is the firewall on"),
                                 "plaese is the firewall on")
                self.assertEqual(self.ro.without_opening_clause("offline, is secure boot on"),
                                 "offline, is secure boot on")
        finally:
            self.ro._lists.cache_clear()


if __name__ == "__main__":
    unittest.main()
