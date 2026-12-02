# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question about another place that a table here claims is answered by the
code, never by the model's guess.

THE DEFECT, read on the 9B. The tables that answer with a reading of this
machine decline a question whose object is another place
(intents.another_place_named), and the sentence went on to the model, which
answered with a state or a time nothing had read: "what's my hostname on that
server?" was told "The hostname is not set. You can change it by running sudo
hostnamectl set-hostname ...", and "what time is it in Tokyo?" was told
"It's currently 11:04 AM on Wednesday, November 4th, 2026 in Tokyo" when it
was 21:04 in Tokyo. The system prompt's clock carries no zone, and the
machine reads Tokyo's time itself.

THE RULE these cells hold (ConversationRouter._another_place_answer): the
code answers whichever stage declines — the direct answers, the address
answer, the state cache, the keyword stage, the semantic path and the state
fallback. The
time or the date of a place this machine's time zone database names (a zone,
a zone's city, a city with its country, a country with one zone) is read by
one date command with the zone set and named with its zone; a country with
several zones is named with how many; any other place or object is told
plainly that it is not this machine's to read, and this machine's own reading
of the question, where a table here has one in code, is named as this
machine's. No model is asked on the verdict.

THE CELLS: the places the database names x the clock asks; the other places
x the asks with this machine's value and without one; the same question at the
keyword stage and the semantic path, and from a warm state cache; the service
table's status and list reads, and a unit named in the closing phrase; both
surfaces (the delivered turn and the streaming decision); a zone
file that does not load; the database's tables read and never trusted; and
on the other side every question about this machine and every sentence no
table claims, as before. Every turn goes through the tree's own router, built
as the account database's unit builds it, the model stubbed and counted.
"""
from __future__ import annotations

import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from intergen import intents
from intergen import router as router_module
from intergen.interfaces.semantic import MatchResult
from intergen.interfaces.types import ToolResult
from intergen.router import ConversationRouter
from intergen.tests.held_decline import HELD, held_place
from intergen.tests.test_a_question_about_the_persons_own_account_reads_the_account_database import (  # noqa: E501
    _Case)

#: At a tree without them, a reader that takes nothing out and a database
#: that names nothing, so each cell below fails on its own.
_without = getattr(intents, "without_another_place", lambda text: None)
_zone_places = getattr(router_module, "_zone_places", None)

ZONEINFO = Path("/usr/share/zoneinfo")
TIME = "+%-I:%M%n%p%n%Z"
DATE = "+%A,%n%B%n%-d,%n%Y%n%Z"

#: A place the database names, the zone the code reads, and the name the
#: answer says it by.
ZONE_PLACES = (
    ("what time is it in Tokyo?", "Asia/Tokyo", "Tokyo"),
    ("what's the time in London right now?", "Europe/London", "London"),
    ("what time is it in New York?", "America/New_York", "New York"),
    ("what time is it in new york city?", "America/New_York", "New York"),
    ("what time is it in Japan?", "Asia/Tokyo", "Japan"),
    ("what time is it in Paris, France?", "Europe/Paris", "Paris"),
    ("what time is it in Asia/Kolkata?", "Asia/Kolkata", "Kolkata"),
    ("what's the current time in Buenos Aires?", "America/Argentina/Buenos_Aires",
     "Buenos Aires"),
    ("what time is it in the UK?", "Europe/London", "Britain"),
    ("what time is it in South Korea?", "Asia/Seoul", "South Korea"),
)
#: What each zone's read prints, the abbreviation last.
_ABBREVIATION = {"Asia/Tokyo": "JST", "Europe/London": "GMT", "America/New_York": "EST",
                 "Europe/Paris": "CET", "Asia/Kolkata": "IST", "Asia/Seoul": "KST",
                 "America/Argentina/Buenos_Aires": "-03", "UTC": "UTC"}

#: Another place, and how the answer says it back to the person.
ELSEWHERE = (("on that server", "on that server"), ("on github", "on github"),
             ("on my other laptop", "on your other laptop"), ("at home", "at home"),
             ("in a container", "in a container"))
#: A question a table here answers for this machine in code, and that answer.
WITH_A_VALUE = (
    ("what's my hostname", "This machine's hostname is box."),
    ("what kernel am I running", "You're running kernel 6.18.0."),
    ("how long has the system been up", "This system has been up 3 hours."),
    ("how much free disk space do I have",
     "You have 220G free on the root filesystem (of 999G total)."),
    ("how much free memory do I have", "You have 27Gi of memory available (of 31Gi total)."),
    ("what's my ip", "Your internal IPv4 is 192.0.2.5."),
)
CLOCK_HERE = (("what time is it", "time", "It's currently 2:50 PM CST."),
              ("what's today's date", "date", "Today is Tuesday, November 3, 2026."))

_PRINTS = {
    "hostname": "box", "uname -r": "6.18.0", "uptime -p": "up 3 hours",
    "date '+%-I:%M %p %Z'": "2:50 PM CST", "date '+%A, %B %-d, %Y'": "Tuesday, November 3, 2026",
    "df -h --output=size,avail /": " Size Avail\n 999G  220G",
    "free -h": ("               total        used        free      shared  buff/cache   available\n"
                "Mem:            31Gi       4.0Gi        20Gi       100Mi       7.0Gi        27Gi\n"
                "Swap:          8.0Gi          0B       8.0Gi"),
    "/usr/sbin/ifconfig": ("eth0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST>  mtu 1500\n"
                           "        inet 192.0.2.5  netmask 255.255.255.0  broadcast 192.0.2.255\n"),
}


def _zone_read(zone: str, form: str) -> str:
    return f"env TZ={zone} date {form}"




def _the_clock_line(clock: str, said: str) -> str:
    return (f"I can only read the {clock} on this machine and in the places its time "
            f"zone database names, so I can't tell you the {clock} {said}.")


class _Elsewhere(_Case):
    """The account database's router, each read printing a value of its shape,
    a zone's read printing the zone's time or date."""

    zone_prints: dict = {}

    def _router(self, printed: dict | None = None) -> ConversationRouter:
        r = super()._router(printed)

        def _execute(call, *a, **kw):
            arguments = dict(call.arguments or {})
            self.dispatched.append((call.name, arguments))
            command = arguments.get("command", "")
            if command.startswith("env TZ="):
                zone = command.split()[1][len("TZ="):]
                abbreviation = self.zone_prints.get(zone, _ABBREVIATION.get(zone, "XST"))
                content = (f"9:40\nPM\n{abbreviation}\n" if command.endswith(TIME)
                           else f"Thursday,\nNovember\n5,\n2026\n{abbreviation}\n")
            else:
                content = _PRINTS.get(command, "a value")
            return ToolResult(call_id=call.call_id, name=call.name, success=True,
                              content=content, executed=True)

        r._tools.execute = _execute
        return r

    def _asked_once(self, question: str, **kw):
        return self._turn(self._router(), question)


class ATimeInAPlaceTheZoneDatabaseNamesIsReadThere(_Elsewhere):

    def test_each_place(self) -> None:
        for question, zone, said in ZONE_PLACES:
            with self.subTest(question=question):
                result = self._asked_once(question)
                self.assertEqual(self.dispatched,
                                 [("run_command", {"command": _zone_read(zone, TIME)})])
                self.assertEqual(self.asked, [])
                self.assertEqual(result.text,
                                 f"It's 9:40 PM {_ABBREVIATION[zone]} in {said} ({zone}).")

    def test_a_zone_with_no_place(self) -> None:
        result = self._asked_once("what time is it in UTC?")
        self.assertEqual(self.dispatched, [("run_command", {"command": _zone_read("UTC", TIME)})])
        self.assertEqual(result.text, "It's 9:40 PM UTC.")

    def test_the_date(self) -> None:
        result = self._asked_once("what's today's date in Tokyo?")
        self.assertEqual(self.dispatched,
                         [("run_command", {"command": _zone_read("Asia/Tokyo", DATE)})])
        self.assertEqual(self.asked, [])
        self.assertEqual(result.text, "It's Thursday, November 5, 2026 in Tokyo (Asia/Tokyo).")

    def test_both_surfaces(self) -> None:
        for question, _zone, _said in ZONE_PLACES[:3]:
            with self.subTest(question=question):
                delivered = self._asked_once(question)
                r = self._router()
                with mock.patch("subprocess.Popen", side_effect=OSError("refused")):
                    decided = r.route(question, decide_only=True)
                self.assertTrue(decided.handled)
                self.assertEqual(decided.text, delivered.text)
                self.assertEqual(self.asked, [])

    def test_a_zone_file_that_does_not_load_is_no_reading(self) -> None:
        # The date command reads a zone whose file does not load as UTC under the
        # zone's first word (measured: TZ=Nowhere/Fake date +%Z prints Nowhere).
        self.zone_prints = {"Asia/Tokyo": "Asia"}
        result = self._asked_once("what time is it in Tokyo?")
        self.assertEqual(self.asked, [])
        self.assertEqual(result.text, "I couldn't read the time in Tokyo (Asia/Tokyo) on this "
                                      "machine.")

    def test_a_country_with_several_zones_is_named_with_how_many(self) -> None:
        count = sum(1 for line in (ZONEINFO / "zone.tab").read_text().splitlines()
                    if line.startswith("US\t"))
        self.assertGreater(count, 1, "control: the database gives the country one zone")
        result = self._asked_once("what time is it in the United States?")
        self.assertEqual(self.asked, [])
        self.assertNotIn("env TZ=", " ".join(d[1].get("command", "") for d in self.dispatched))
        self.assertEqual(result.text,
                         f"United States spans {count} time zones in this machine's time zone "
                         f"database, so it has no single time; name a city there and I'll "
                         f"read its time.")


class AnyOtherPlaceIsToldItIsNotThisMachinesToRead(_Elsewhere):

    def test_a_question_with_this_machines_value(self) -> None:
        for ask, value in WITH_A_VALUE:
            here = self._asked_once(f"{ask}?")
            # The address answer here also names the external address it looks up.
            self.assertTrue(here.text.startswith(value.rstrip(".")),
                            f"control: the code answers it here: {here.text}")
            for place, said in ELSEWHERE:
                question = f"{ask} {place}?"
                with self.subTest(question=question):
                    result = self._asked_once(question)
                    self.assertEqual(self.asked, [])
                    self.assertEqual(result.text, f"This is this machine's answer; I didn't look anywhere else: {value}")
                    self.assertNotIn("dig", " ".join(
                        d[1].get("command", "") for d in self.dispatched))

    def test_the_clock_of_a_place_the_database_does_not_name(self) -> None:
        for ask, clock, value in CLOCK_HERE:
            for place, said in ELSEWHERE + (("in springfield", "in springfield"),):
                question = f"{ask} {place}?"
                with self.subTest(question=question):
                    result = self._asked_once(question)
                    self.assertEqual(self.asked, [])
                    self.assertEqual(result.text,
                                     ("This is this machine's clock; I read another place's only when the time zone "
                                      f"database names it: {value}") if place.split()[0] in ("for", "without") else
                                     ("This is this machine's clock; I couldn't resolve "
                                      + repr(place.split(" ", 1)[1]) + f" in the time zone database: {value}"))

    def test_a_question_whose_reading_here_needs_the_model(self) -> None:
        # The table reads the devices, and no template renders the listing: the
        # line stands alone, and no model renders this machine's.
        result = self._asked_once("what gpu do I have on github?")
        self.assertEqual(self.asked, [])
        self.assertEqual(held_place(result.text, "what gpu do I have on github?"), "on github",
                         result.text)


class TheKeywordStageAndTheSemanticPathSayTheSame(_Elsewhere):

    QUESTIONS = ("what's my hostname on that server?", "what time is it in Tokyo?",
                 "what kernel am I running on github?", "how much memory do I have at home?")

    def _semantic(self, r: ConversationRouter) -> None:
        r._semantic._match_embeddings = lambda text: MatchResult(
            intent_id="system_info", score=0.95, layer="semantic", tool_name="run_command")

    def test_the_same_answer_at_both(self) -> None:
        for question in self.QUESTIONS:
            with self.subTest(question=question):
                r = self._router()
                keyword = r._try_keyword_match(question)
                r = self._router()
                self._semantic(r)
                semantic = r._try_semantic_match(question)
                self.assertTrue(keyword.handled)
                self.assertTrue(semantic.handled)
                # The figures, not the words, may move between the two turns:
                # the memory is read live (measured: 12 GB used, then 13 GB).
                self.assertEqual(re.sub(r"\d+", "N", keyword.text),
                                 re.sub(r"\d+", "N", semantic.text))
                self.assertEqual(self.asked, [])

    def test_the_line_is_the_direct_answers(self) -> None:
        for question in self.QUESTIONS:
            with self.subTest(question=question):
                direct = self._asked_once(question).text
                keyword = self._router()._try_keyword_match(question).text
                self.assertEqual(keyword.split(": ", 1)[0],
                                 direct.split(": ", 1)[0])

    def test_the_state_fallback(self) -> None:
        result = self._router()._try_deterministic_fallback("what's my hostname on that server?")
        self.assertTrue(result.handled)
        self.assertTrue(result.text.startswith("This is this machine's answer; I didn't look anywhere else: "))
        self.assertEqual(self.asked, [])


class TheStateCacheSaysTheSame(_Elsewhere):
    """The daemon's state cache, warm with this machine's kernel: it claims a
    sentence by the value's word, so a question about another place it holds
    this machine's value for is answered there, by the code."""

    def _warm(self) -> ConversationRouter:
        from intergen import state_cache
        r = self._router()
        cache = state_cache.StateCache()
        cache._cache["kernel"] = state_cache.CachedValue(
            value="6.18.0", timestamp=time.monotonic(), command="uname -r", stale_after=3600.0)
        r._state_cache = cache
        return r

    def test_a_question_about_another_place(self) -> None:
        for question, said in (("kernel on github?", "on github"),
                               ("what kernel am I running on that server?", "on that server"),
                               ("kernel at home?", "at home")):
            with self.subTest(question=question):
                result = self._turn(self._warm(), question)
                self.assertEqual(self.asked, [], "the model was asked")
                self.assertEqual(result.text, "This is this machine's answer; I didn't look anywhere else: "
                                              f"You're running kernel 6.18.0.")

    def test_the_question_here_as_before(self) -> None:
        result = self._turn(self._warm(), "kernel?")
        self.assertEqual((result.source, result.text), ("cache", "You're running kernel 6.18.0."))
        self.assertEqual(self.asked, [])


class TheServiceTableReadsNothingHereForAnotherPlace(_Elsewhere):

    def test_a_status_and_the_list(self) -> None:
        r = self._router()
        build = r._extract_arguments
        self.assertEqual(build("manage_services", "is apparmor enabled?"),
                         {"action": "status", "service": "apparmor"})
        self.assertEqual(build("manage_services", "what services are running?"),
                         {"action": "list", "service": ""})
        # The unit named in the closing phrase is the question's object.
        self.assertEqual(build("manage_services", "status of cups"),
                         {"action": "status", "service": "cups"})
        self.assertEqual(build("manage_services", "is over running"),
                         {"action": "status", "service": "over"})
        for place, _said in ELSEWHERE:
            with self.subTest(place=place):
                self.assertIsNone(build("manage_services", f"is apparmor enabled {place}?"))
                self.assertIsNone(build("manage_services", f"what services are running {place}?"))

    def test_the_keyword_stage_answers_in_code(self) -> None:
        for place, said in ELSEWHERE:
            with self.subTest(place=place):
                result = self._router()._try_keyword_match(f"is apparmor enabled {place}?")
                self.assertTrue(result.handled)
                self.assertEqual(held_place(result.text, f"is apparmor enabled {place}?"), said,
                                 result.text)
                self.assertEqual(self.asked, [])


class TheDatabasesTablesAreReadNeverTrusted(unittest.TestCase):

    def test_a_row_that_names_no_zone_is_no_place(self) -> None:
        self.assertIsNotNone(_zone_places, "the router reads no time zone database")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Asia").mkdir()
            (root / "Asia" / "Tokyo").write_bytes(b"TZif")
            (root / "zone.tab").write_text("JP\t+3541+13946\tAsia/Tokyo\n"
                                           "XX\t+0000+00000\tAsia/Tokyo;touch\n"
                                           "YY\t+0000+00000\tAsia/Nowhere\n")
            (root / "zone1970.tab").write_text("")
            (root / "iso3166.tab").write_text("JP\tJapan\nXX\tTouchland\nYY\tNowhereland\n")
            places, several = _zone_places(tmp)
        self.assertEqual(places["tokyo"], ("Asia/Tokyo", "Tokyo"))
        self.assertEqual(places["japan"], ("Asia/Tokyo", "Japan"))
        self.assertFalse(any(";" in zone for zone, _name in places.values()))
        self.assertNotIn("nowhere", places)
        self.assertNotIn("nowhereland", places)
        self.assertEqual(several, {})

    def test_the_persons_words_never_reach_the_command(self) -> None:
        reads = []
        r = ConversationRouter.__new__(ConversationRouter)
        r._run_fixed_command = lambda command, **kw: reads.append(command) or "9:40\nPM\nJST"
        for words in ("tokyo; rm -rf ~", "$(reboot)", "../../etc/passwd", "tokyo rm"):
            with self.subTest(words=words):
                text, _linkage = r._another_place_answer(
                    f"what time is it in {words}?", f"in {words}", "time", lambda: None)
                self.assertEqual(held_place(text, f"what time is it in {words}?"), f"in {words}", text)
        self.assertEqual(reads, [])


class ThePlaceIsTakenOutOfTheQuestion(unittest.TestCase):

    def test_the_question_asked_of_this_machine(self) -> None:
        for question, here in (
                ("what's my hostname on that server?", "what's my hostname?"),
                ("what time is it in Tokyo right now?", "what time is it right now?"),
                ("how much space do I have on github in total, please?",
                 "how much space do I have in total, please?"),
                ("Is AppArmor enabled on my other laptop?", "Is AppArmor enabled?")):
            with self.subTest(question=question):
                self.assertEqual(_without(question), here)

    def test_a_question_about_this_machine_has_no_place_to_take_out(self) -> None:
        for question in ("what's my hostname?", "how much space is left on my disk in total?",
                         "what time is it here?"):
            with self.subTest(question=question):
                self.assertIsNone(_without(question))


class AQuestionAboutThisMachineIsAnsweredAsBefore(_Elsewhere):

    def test_each_question_here(self) -> None:
        for ask, value in WITH_A_VALUE + tuple((a, v) for a, _c, v in CLOCK_HERE):
            for tail in ("", " here", " on this machine", " right now"):
                question = f"{ask}{tail}?"
                with self.subTest(question=question):
                    result = self._asked_once(question)
                    self.assertEqual(self.asked, [])
                    self.assertFalse(result.text.startswith("I can only read"), result.text)

    def test_a_sentence_no_table_claims(self) -> None:
        for question in ("what's the capital of France?", "who won the game in Tokyo?",
                         "what is my favourite colour at home?"):
            with self.subTest(question=question):
                result = self._asked_once(question)
                self.assertEqual(self.dispatched, [])
                self.assertFalse((result.text or "").startswith("I can only read"))
                self.assertNotEqual(result.source, "direct_answer")


if __name__ == "__main__":
    unittest.main()
