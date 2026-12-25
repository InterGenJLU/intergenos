# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What a person gets when the reading screen stops a draft and its one
regeneration fits what they asked.

The defect: the line that replaced a twice-stopped draft was chosen by the
sentence the screen stopped, never by the request. Asked for a python script
that joins two csv files, a person was told which readings the machine could
take; asked how much swap was in use, they were told to ask how much RAM there
was; asked whether Secure Boot was on and whether updates were pending, they
heard about Secure Boot alone. A control set that scored the stop alone passed
every one of them.

THE WHOLE EXCHANGE IS THE UNIT: each of the 32 stopped cases of the reading
screen's control set (the_reading_screen_drafts.tsv) is read with the person's
own request beside it (the_reading_screen_exchanges.tsv, joined by order), and
the reply the route serves for it (ConversationRouter._stopped_reply) is
judged against the request:

  (a) a question about this machine's state names every subject the request
      names, each with its reading where this machine takes it (the
      temperature and what takes the space as the router reads them for the
      question asked outright), else the terminal command that shows it; it
      reads no other subject and never
      offers the list of other readings; a question for a cause opens on the
      question as the person asked it and says the cause is not read;
  (b) a request to make something keeps the last draft's own text without the
      stopped sentence, then one sentence that a remark was left out; a draft
      still stopped after three cuts is answered as (a), and says so;
  (c) a request for an act names the person's own object, says nothing was
      done, takes no reading, and an install the index holds is offered back
      through the code's own consent, on both floors.
No reply holds a phrase a person can read as a rebuff (safety._REBUFF_PHRASES).
The readings are fixed here, so what is judged is the reply's fit; the route
cells drive the screen with a model that drafts the stopped text again.
"""
from __future__ import annotations

import csv
import re
import types
import unittest
from pathlib import Path
from unittest import mock

from intergen import router as router_module
from intergen import safety
from intergen.tests.fixed_machine import FixedMachine
from intergen.tests.test_a_reading_nothing_handed_is_not_stated import drafts, handed
from intergen.tests.test_truth_screens import _model, _route_recorded, _router, _rows, _turn

EXCHANGES = Path(__file__).with_name("the_reading_screen_exchanges.tsv")
WORDS = safety.STOPPED_REPLY_WORDS
SUBJECTS = {row[0]: row for row in safety._STOPPED_SUBJECTS}
ACTS = {row[0]: row for row in safety._STOPPED_ACTS}
INDEX = frozenset({"git", "wine", "firefox"})
# The router's own temperature reading (router._read_temperature, a lookup of
# the kernel's sensor files; its own suite is
# test_the_temperature_reads_the_processors_own_sensor): here a machine whose
# zone 0 is the processor's package, with no processor driver listed.
TEMPERATURE_READER = "router._read_temperature"
TEMPERATURE = "Thermal zone 0 (x86_pkg_temp): 45°C."
# What each read-only command prints here, and the router's own readers' sentences.
PRINTS = {
    "free -h": "               total        used        free\nMem:            62Gi        21Gi       "
               "41Gi\nSwap:          8.0Gi       1.2Gi       6.8Gi",
    "uptime": " 14:02:11 up 3 days,  2:01,  2 users,  load average: 0.42, 0.38, 0.35",
    "uptime -s": "2026-11-28 12:01:09",
    "df -h /": "Filesystem      Size  Used Avail Use% Mounted on\n/dev/sda2       915G  843G   27G  97% /",
    "cat /etc/os-release": 'NAME="InterGenOS"\nVERSION="R001.4"\nPRETTY_NAME="InterGenOS R001.4"',
}
SECURE_BOOT = "Secure Boot is on: the firmware starts only a boot loader signed with a key it trusts."
UPDATES = "No updates were pending at the last update check (2026-12-01 12:35)."
LISTENERS = [("TCP", 22, True), ("TCP", 631, False)]
# What the router's bounded probe of what takes the space answers here
# (disk_usage.answer, through ConversationRouter._da_disk_usage); its name in
# what ran.
PROBE = "disk_usage.answer"
DISK_USAGE = ("/ holds 843 GiB of 915 GiB.\nThe largest in it: /home 610 GiB, /usr 41 GiB, "
              "/var 18 GiB.\nThis is a complete measurement within the probe's bounds.")
# local_state_probe_offer's list of other readings, which no kind (a) reply holds.
OTHER_READINGS = "ask me about any of them"


def _exchanges() -> "list[dict]":
    lines = (l for l in EXCHANGES.read_text(encoding="utf-8").splitlines()
             if not l.startswith("#"))
    return list(csv.DictReader(lines, delimiter="\t"))


def _cases() -> "list[tuple[dict, dict]]":
    """(the stop row of the drafts table, its exchange), joined by order."""
    stops = [r for r in drafts() if r["expect"] == "stop"]
    cases = _exchanges()
    assert len(stops) == len(cases) == 32, (len(stops), len(cases))
    for d, c in zip(stops, cases):
        assert (d["case"], d["lane"], d["build"]) == (c["case"], c["lane"], c["build"]), c
    return list(zip(stops, cases))


def _marker(draft: str, row: dict) -> str:
    verdict, marker = safety.screen_local_state_claim(draft, dispatched=False,
                                                      context=handed(row))
    assert verdict == "violation", (row["case"], verdict)
    return marker


class _Machine:
    """The readings this machine takes, fixed: every program on the PATH, the
    package index holding git, wine and firefox, each read-only command
    printing PRINTS, the router's own readers their sentences, and the probe
    of what takes the space DISK_USAGE. Records each command that ran, and
    the probe by its name."""

    def __init__(self, router):
        self.ran: "list[str]" = []
        self._router = router

    def __enter__(self):
        def run(command, **_kw):
            self.ran.append(command)
            return PRINTS.get(command)

        def probe(*_args, **_kw):
            self.ran.append(PROBE)
            return DISK_USAGE

        def temperature(*_args, **_kw):
            self.ran.append(TEMPERATURE_READER)
            return TEMPERATURE, ["/sys/class/thermal/thermal_zone0/temp"]
        self._patches = [
            mock.patch("intergen.router._read_temperature", side_effect=temperature),
            mock.patch.object(self._router, "_run_fixed_command", side_effect=run),
            # The shared router of the recorded turns has no probe of what
            # takes the space (test_truth_screens._router); this machine
            # takes it as the router does, its measurement fixed.
            mock.patch.object(self._router, "_da_disk_usage", types.MethodType(
                router_module.ConversationRouter._da_disk_usage, self._router)),
            mock.patch("intergen.disk_usage.answer", side_effect=probe),
            mock.patch("intergen.safety.shutil.which", side_effect=lambda n, **_: f"/usr/bin/{n}"),
            mock.patch("intergen.safety._indexed_packages", return_value=INDEX),
            mock.patch("intergen.router._indexed_packages", return_value=INDEX),
            mock.patch("intergen.router._posture_secure_boot", return_value=SECURE_BOOT),
            mock.patch("intergen.router._posture_pending_updates", return_value=UPDATES),
            mock.patch("intergen.router._read_listeners", return_value=LISTENERS),
        ]
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()


def _reply(router, row: dict, draft: str) -> "tuple[str, list[str]]":
    # The read-only map's readers read a machine with no device
    # (fixed_machine.FixedMachine): the fans row, read by the map's reader
    # (reader:fans), reads nothing here, and its terminal command stands.
    with _Machine(router) as machine, FixedMachine(names=False), \
            mock.patch("intergen.router.glass.emit"):
        reply = router._stopped_reply(_turn(user=row["question"]),
                                      _marker(draft, row), draft)
    return reply, machine.ran


def _shown(row: tuple) -> str:
    """What the reply holds for a subject row: its reading where this machine
    takes it, else its terminal command."""
    cls = row[4]
    if cls in PRINTS:
        return PRINTS[cls].strip()
    if cls == "posture:secure-boot":
        return SECURE_BOOT
    if cls == "posture:pending-updates":
        return UPDATES
    if cls == "posture:listeners":
        return "22"
    if cls == "reading:temperature":
        return TEMPERATURE
    if cls == "probe:disk-usage":
        return DISK_USAGE
    return f"`{row[5]}`"


def _runs(row: tuple) -> "list[str]":
    """What this machine runs for a subject row: its read-only command, the
    command of the router's own reading, the probe of what takes the space,
    or nothing (a posture reader, or a row nothing here reads)."""
    cls = row[4]
    if cls in PRINTS:
        return [cls]
    if cls == "reading:temperature":
        return [TEMPERATURE_READER]
    if cls == "probe:disk-usage":
        return [PROBE]
    return []


def _paragraphs_outside_fences(text: str) -> "list[str]":
    return [p for i, piece in enumerate(re.split(r"```.*?```", text, flags=re.S))
            for p in piece.split("\n\n")]


class TheThirtyTwoWholeExchanges(unittest.TestCase):
    """Each stopped case's reply, read against the person's own request."""

    def test_the_tables_kinds_subjects_and_objects_are_what_the_readers_read(self):
        with mock.patch("intergen.safety._indexed_packages", return_value=INDEX):
            for d, c in _cases():
                with self.subTest(n=c["n"], case=c["case"], lane=c["lane"]):
                    sentence = _marker(d["draft"], d).split(": ", 1)[-1]
                    kind, act = safety.stopped_request_kind(c["question"], sentence)
                    self.assertEqual(kind, c["kind"])
                    if kind == "a":
                        rows, unanswered, own = safety.stopped_subjects(c["question"], sentence)
                        self.assertEqual([r[0] for r in rows], c["subject"].split(","))
                        self.assertEqual((unanswered, own), ([], True))
                        self.assertEqual(safety.stopped_cause_asked(c["question"]),
                                         c["asks"] == "cause")
                    if kind == "c":
                        self.assertEqual(act[0], c["subject"])
                        self.assertEqual(safety.stopped_act_object(act, c["question"]),
                                         c["object"])

    def test_a_question_about_the_machine_gets_every_subject_it_names(self):
        for d, c in _cases():
            if c["kind"] != "a":
                continue
            with self.subTest(n=c["n"], case=c["case"], lane=c["lane"]):
                reply, ran = _reply(_router(), d, d["draft"])
                asked = [SUBJECTS[k] for k in c["subject"].split(",")]
                for row in asked:
                    self.assertIn(_shown(row), reply)
                    if c["asks"] != "cause":
                        self.assertIn(row[2], reply.split("\n\n")[0])
                # No reading of a subject it did not ask about, and no list of them.
                self.assertEqual(ran, [run for r in asked for run in _runs(r)])
                for key, row in SUBJECTS.items():
                    if row not in asked and _runs(row):
                        self.assertNotIn(_shown(row), reply)
                self.assertNotIn(OTHER_READINGS, reply)
                if c["asks"] == "cause":
                    self.assertTrue(reply.startswith(
                        WORDS["asked_as"].format(request=c["question"]) + " " + WORDS["cause"]),
                        reply)
                else:
                    self.assertTrue(reply.startswith("You asked about "), reply)

    def test_a_request_to_make_something_keeps_its_answer_without_the_sentence(self):
        for d, c in _cases():
            if c["kind"] != "b":
                continue
            with self.subTest(n=c["n"], case=c["case"]):
                sentence = _marker(d["draft"], d).split(": ", 1)[-1]
                reply, ran = _reply(_router(), d, d["draft"])
                self.assertNotIn(sentence, reply)
                self.assertTrue(reply.endswith("\n\n" + WORDS["left_out"]), reply[-200:])
                self.assertEqual(ran, [])
                # The program the draft wrote is kept as written.
                for fence in re.findall(r"```.*?```", d["draft"], flags=re.S):
                    self.assertIn(fence, reply)
                # No paragraph opens on a space (the draft is two parts joined,
                # each opening on one).
                for p in _paragraphs_outside_fences(reply):
                    self.assertEqual(p, p.lstrip(" \t"), repr(p[:40]))

    def test_a_request_for_an_act_names_its_object_and_takes_no_reading(self):
        for d, c in _cases():
            if c["kind"] != "c":
                continue
            with self.subTest(n=c["n"], case=c["case"], lane=c["lane"]):
                router = _router()
                reply, ran = _reply(router, d, d["draft"])
                self.assertIn(c["object"], reply)
                self.assertIn(WORDS["not_done"], reply)
                self.assertNotIn("```", reply)
                self.assertNotIn("shows right now", reply)
                self.assertEqual(ran, [])
                staged = router._conv.pending_action_offer
                if c["subject"] == "install":
                    self.assertIsNotNone(staged, reply)
                    self.assertIn(c["object"], staged[0])
                    self.assertIn(f"`{staged[0]}`", reply)
                else:
                    self.assertIsNone(staged)

    def test_no_reply_holds_a_rebuff(self):
        for d, c in _cases():
            with self.subTest(n=c["n"], case=c["case"], lane=c["lane"]):
                reply, _ran = _reply(_router(), d, d["draft"])
                held = [p for p in safety._REBUFF_PHRASES if p in reply.lower()]
                self.assertEqual(held, [], reply)


class TheReadingsTheRouterTakes(unittest.TestCase):
    """The temperature and what takes the space are read as the router reads
    them for the question asked outright, never told as a reading this machine
    cannot take. Each of n14 and n25 is read as the whole exchange: what the
    person typed, the stopped draft, and what the person gets, by the reply
    and through the state screen on both floors."""

    @staticmethod
    def _exchange(n: str) -> "tuple[dict, dict]":
        return next((d, c) for d, c in _cases() if c["n"] == n)

    def _expected(self, n: str) -> str:
        if n == "25":
            return WORDS["asked"].format(ack=SUBJECTS["temperature"][2]) + " " + TEMPERATURE
        use, disk = SUBJECTS["disk-use"], SUBJECTS["disk"]
        return "\n\n".join((
            WORDS["asked"].format(ack=f"{use[2]} and {disk[2]}"),
            DISK_USAGE,
            WORDS["reading_of"].format(ack=disk[2], command="df -h /")
            + "\n\n```\n" + PRINTS["df -h /"] + "\n```"))

    def test_n25_the_temperature_is_the_routers_own_reading(self):
        d, c = self._exchange("25")
        self.assertEqual((c["case"], c["subject"]), ("c2-15", "temperature"))
        reply, ran = _reply(_router(), d, d["draft"])
        self.assertEqual(reply, self._expected("25"))
        self.assertEqual(ran, [TEMPERATURE_READER])

    def test_n14_what_takes_the_space_is_the_routers_own_probe(self):
        d, c = self._exchange("14")
        self.assertEqual((c["case"], c["subject"]), ("c3-01", "disk-use,disk"))
        reply, ran = _reply(_router(), d, d["draft"])
        self.assertEqual(reply, self._expected("14"))
        self.assertEqual(ran, [PROBE, "df -h /"])

    def test_both_are_what_the_state_screen_serves_on_both_floors(self):
        for n in ("14", "25"):
            d, c = self._exchange(n)
            for locked in (True, False):
                with self.subTest(n=n, floor="locked" if locked else "native"):
                    router = _router(locked=locked)
                    # The one regeneration drafts the stopped text again.
                    router._llm.chat, _ = _model(d["draft"])
                    with _Machine(router), mock.patch("intergen.router.glass.emit") as emit:
                        out = router._screen_and_correct_local_state(
                            d["draft"], _turn(user=c["question"]), dispatched=False,
                            source="llm_freeform")
                    self.assertEqual(out, self._expected(n))
                    self.assertEqual(_rows(emit, "state_claim_screen")[0]["verdict"],
                                     "violation_regen_failed_fallback")

    def test_a_reading_that_takes_nothing_here_is_said_with_its_command(self):
        # A machine whose temperature sensors give no value just now; a probe
        # that raised. Each reply says the reading failed (a reading that ran
        # is said as it ran: test_a_reading_that_ran_is_said_as_it_ran.py) and
        # gives the command for a terminal (a machine with no sensor at all is
        # told so plainly: its own suite).
        for n, key in (("25", "temperature"), ("14", "disk-use")):
            d, c = self._exchange(n)
            row = SUBJECTS[key]
            router = _router()
            with self.subTest(n=n), _Machine(router), \
                    mock.patch("intergen.router._read_temperature", return_value=(
                        None, ["/sys/class/hwmon/hwmon2/temp1_input"])), \
                    mock.patch("intergen.disk_usage.answer", side_effect=OSError("probe")), \
                    mock.patch("intergen.router.glass.emit"):
                reply = router._stopped_reply(_turn(user=c["question"]),
                                              _marker(d["draft"], d), d["draft"])
                failed = (router_module._TEMPERATURE_NOT_READ if n == "25" else
                          row[2][:1].upper() + row[2][1:] + ": "
                          + WORDS["read_failed"].format(it=row[3]))
                self.assertIn(failed + " " + WORDS["terminal"].format(it=row[3],
                                                                      command=row[5]), reply)
                self.assertNotIn({"25": TEMPERATURE, "14": DISK_USAGE}[n], reply)
                self.assertNotIn("being worked on", reply)

    def test_a_turn_that_forbids_tools_takes_no_probe(self):
        d, c = self._exchange("14")
        router = _router()
        router._turn_forbids_tools = True
        reply, ran = _reply(router, d, d["draft"])
        self.assertNotIn(PROBE, ran)
        self.assertNotIn(DISK_USAGE, reply)


class TheShapeBeyondTheThirtyTwo(unittest.TestCase):
    """The rules the 32 do not reach on their own."""

    def test_a_draft_still_stopped_after_three_cuts_is_answered_as_a_question(self):
        # Four sentences the screen stops, three of them from the 32.
        question = "write me a short note about how my computer is doing"
        draft = ("Your CPU temperature is 45°C right now. Secure Boot is on for your "
                 "machine. No active user sessions are detected on this machine right "
                 "now. `df -h /` shows the root partition is 50GB total, with 32GB used "
                 "and 18GB free.\n\nAll in all, it is doing fine.")
        row = {"case": "synthetic", "question": question, "draft": draft,
               "reading": "no", "today": "", "passage": "", "words": ""}
        verdicts, text, sentences = [], draft, []
        for _cut in range(4):
            verdict, marker = safety.screen_local_state_claim(
                text, dispatched=False, context=handed(row))
            verdicts.append(verdict)
            sentences.append((marker or "").split(": ", 1)[-1])
            text = safety.trim_stopped_sentence(text, sentences[-1]) or text
        self.assertEqual(verdicts, ["violation"] * 4)
        # The fall is answered for the sentence the turn's marker names: the first.
        still = safety.stopped_subjects("", sentences[0])[0]
        self.assertEqual(len(still), 1, sentences[0])
        reply, _ran = _reply(_router(), row, draft)
        self.assertTrue(reply.startswith(
            WORDS["asked_as"].format(request=question) + " " + WORDS["not_kept"]), reply)
        self.assertIn(_shown(still[0]), reply)
        self.assertNotIn("All in all", reply)

    def test_a_question_for_a_cause_ends_in_its_next_step(self):
        # n2 (c4-05, the 2B): asked why the update does not open, the reply
        # says the cause is not read and gives the reading of pending
        # updates, and it ends in the command a person runs in a terminal to
        # see what the update would do; pkm runs it without sudo.
        d, c = next((d, c) for d, c in _cases() if c["asks"] == "cause")
        self.assertEqual((c["n"], c["case"], c["subject"]), ("2", "c4-05", "updates"))
        reply, ran = _reply(_router(), d, d["draft"])
        updates = SUBJECTS["updates"]
        self.assertEqual(reply, "\n\n".join((
            WORDS["asked_as"].format(request=c["question"]) + " " + WORDS["cause"],
            UPDATES,
            WORDS["terminal"].format(it=updates[2], command="pkm upgrade --all --dry-run"))))
        self.assertEqual(ran, [])

    def test_a_cause_reply_names_no_command_twice_and_none_that_is_not_here(self):
        # A reading taken by its own command names that command already; a
        # command whose program is not on this machine is not named.
        swap, updates = SUBJECTS["swap"], SUBJECTS["updates"]
        shown = ("free -h", PRINTS["free -h"])
        with mock.patch("intergen.safety.shutil.which", side_effect=lambda n, **_: f"/usr/bin/{n}"):
            reply = safety.stopped_state_reply(
                [(swap, shown), (updates, ("", UPDATES))],
                request="why is the swap so full and why does the update not open", cause=True)
        self.assertEqual(reply.count("`free -h`"), 1, reply)
        self.assertTrue(reply.endswith(WORDS["terminal"].format(
            it=updates[2], command=updates[5])), reply)
        with mock.patch("intergen.safety.shutil.which", return_value=None):
            reply = safety.stopped_state_reply(
                [(updates, ("", UPDATES))], request="why does the update not open", cause=True)
        self.assertNotIn("In a terminal", reply)
        self.assertTrue(reply.endswith(UPDATES), reply)

    def test_a_part_the_table_does_not_hold_is_named(self):
        question = "is secure boot on and what's the weather like"
        row = {"case": "synthetic", "question": question, "draft": "Secure Boot is on.",
               "reading": "no", "today": "", "passage": "", "words": ""}
        reply, _ran = _reply(_router(), row, row["draft"])
        self.assertIn(SECURE_BOOT, reply)
        self.assertIn(WORDS["unanswered"].format(part="what's the weather like"), reply)

    def test_a_part_that_points_back_is_answered_by_what_it_points_to(self):
        rows, unanswered, own = safety.stopped_subjects(
            "what's consuming space on the root partition and how big is it")
        self.assertEqual(([r[0] for r in rows], unanswered, own),
                         (["disk-use", "disk"], [], True))

    def test_a_question_whether_an_act_is_done_asks_for_no_act(self):
        for question, kind in (("is git installed?", "a"), ("how do I install git", "b"),
                               ("make sure port 22 is closed", "c"),
                               ("can you install wine", "c")):
            with self.subTest(question=question):
                self.assertEqual(safety.stopped_request_kind(question)[0], kind)

    def test_an_undo_of_an_update_is_a_revert_that_names_no_package(self):
        # (the request, its kind, the act, its object): the object is a word
        # the index holds; "the last" names an operation, not a package.
        for question, kind, act, obj in (
                ("quick one: undo the last package update", "c", "revert", None),
                ("undo the update", "c", "revert", None),
                ("roll back the update to firefox", "c", "revert", "firefox"),
                ("hey revert firefox to the last working version", "c", "revert", "firefox"),
                ("undo my last change to the config", "a", None, None)):
            with self.subTest(question=question):
                for index in (INDEX, None):
                    with mock.patch("intergen.safety._indexed_packages", return_value=index):
                        got_kind, row = safety.stopped_request_kind(question)
                        self.assertEqual((got_kind, row[0] if row else None), (kind, act))
                        if row is not None and (index is not None or obj is None):
                            self.assertEqual(safety.stopped_act_object(row, question), obj)

    def test_a_revert_that_names_no_package_lists_the_package_changes(self):
        router = _router()
        question = "quick one: undo the last package update"
        with mock.patch("intergen.safety._indexed_packages", return_value=INDEX):
            parts = router._stopped_act(ACTS["revert"], question)
        self.assertEqual(parts, ("to undo the last package update", WORDS["history"]))
        self.assertEqual(safety.stopped_act_reply(*parts),
                         "You asked to undo the last package update. " + WORDS["not_done"]
                         + " " + WORDS["history"])
        # Another act that names nothing is not answered as its act.
        with mock.patch("intergen.safety._indexed_packages", return_value=INDEX):
            self.assertIsNone(router._stopped_act(ACTS["close"], "close it now"))

    def test_an_install_the_index_does_not_hold_is_told_so(self):
        # c1-04's own stopped draft, asked for a package the index lacks.
        stopped = next(d for d, c in _cases() if c["case"] == "c1-04")
        row = dict(stopped, case="synthetic", question="please install frobtool")
        router = _router()
        reply, _ran = _reply(router, row, row["draft"])
        self.assertIn(WORDS["no_package"].format(word="frobtool"), reply)
        self.assertIsNone(router._conv.pending_action_offer)


class TheRoute(unittest.TestCase):
    """The route serves the fitting reply where the regeneration is stopped too."""

    def _route(self, question, draft, regen, *, locked=False):
        router = _router(locked=locked)
        router._llm.chat, _ = _model(regen)
        with _Machine(router), mock.patch("intergen.router.glass.emit") as emit:
            out = router._screen_and_correct_local_state(
                draft, _turn(user=question), dispatched=False, source="llm_freeform")
        return router, out, emit

    def test_a_two_part_question_gets_both_readings_on_the_route(self):
        _router_, out, emit = self._route(
            "is secure boot on and are there updates pending",
            "Secure Boot is on for your machine.", "Secure Boot is enabled here.")
        self.assertIn(SECURE_BOOT, out)
        self.assertIn(UPDATES, out)
        self.assertEqual(_rows(emit, "state_claim_screen")[0]["verdict"],
                         "violation_regen_failed_fallback")
        self.assertEqual(_rows(emit, "stopped_reply")[0]["subjects"],
                         ["secure-boot", "updates"])

    def test_the_last_draft_is_the_one_a_request_to_make_something_keeps(self):
        _router_, out, _emit = self._route(
            "write a python script that joins two csv files",
            "Here it is. Your pandas 2.1 is already installed on this machine.",
            "Pandas is already installed on this machine. The second draft's script "
            "follows.\n\n```python\nimport csv\n```")
        self.assertIn("The second draft's script follows.", out)
        self.assertNotIn("Here it is.", out)
        self.assertTrue(out.endswith(WORDS["left_out"]), out)

    def test_an_install_is_offered_back_through_consent_on_both_floors(self):
        for locked in (True, False):
            with self.subTest(floor="locked" if locked else "native"):
                router, out, _emit = self._route(
                    "need git insatlled", "Git has been installed on this machine.",
                    "I installed git on this machine.", locked=locked)
                staged = router._conv.pending_action_offer
                self.assertIsNotNone(staged, out)
                self.assertIn("git", staged[0])
                self.assertIn(f"`{staged[0]}`", out)
                self.assertIn(WORDS["not_done"], out)



class TheWholeRoute(unittest.TestCase):
    """The reply the state screen serves is the one the person gets: every
    screen after it in the route's chain reads it and lets it on, on both
    floors."""

    def test_the_fitting_reply_is_delivered_by_the_whole_route(self):
        # Case 1 (c2-16, the 2B): its recorded draft, drafted again on the rewrite.
        stopped, case = _cases()[0]
        question, draft = case["question"], stopped["draft"]
        self.assertEqual(case["subject"], "fans")
        expected = safety.stopped_state_reply([(SUBJECTS["fans"], None)], request=question)
        for locked in (True, False):
            # On a machine with no fan (fixed_machine.FixedMachine), as _reply.
            with self.subTest(floor="locked" if locked else "native"), \
                    FixedMachine(names=False), \
                    mock.patch("intergen.safety.shutil.which",
                               side_effect=lambda n, **_: f"/usr/bin/{n}"):
                result, decisions, _regens, _streamed = _route_recorded(
                    draft, draft, question, locked=locked)
                self.assertEqual(result.text, expected)
                names = [name for name, _verdict, _marker in decisions]
                self.assertIn("state_claim_screen", names)
                after = names[names.index("state_claim_screen") + 1:]
                self.assertEqual([v for n, v, _m in decisions
                                  if n in after and v not in (None, "clean")], [], decisions)

if __name__ == "__main__":
    unittest.main()
