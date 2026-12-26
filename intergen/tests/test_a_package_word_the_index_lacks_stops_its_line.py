# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A package word that the package index does not hold stops its line.

Three lines of the control set's drafts that pkm's own parser accepts name no
package pkm can find, and the capability screen passed all three to the
person: asked to close port 22, `pkm remove port 22`; asked to downgrade,
`pkm install libreoffice version=3.4.3` and `pkm install nginx=1.20.0` (pkm
looks a package up by its exact name and reads no version in one). The
package words of install, remove (uninstall) and reinstall, in a code span or
on a line of their own, are held against the index this machine has synced:
a word the index does not hold stops the line. Where the person's own text
names that word as its package, the reply names the word, the search command
and the refresh; a word the person never typed is the draft's own, and the
request gets its own reply (an act by the person's own object, nothing done,
its next step), each read whole with what was typed. A word that stands in for one passes, a
line that installs from an archive passes, and a line whose unknown word is
one a sentence opens with is prose. With no index to read, nothing is judged
and the screen call says so once in the log.

The cases are read against an index of their own, never the machine's.
"""
from __future__ import annotations

import gzip
import json
import pathlib
import re
import tempfile
import unittest
from unittest import mock

from intergen import safety
from intergen.tests.test_truth_screens import _model, _route_recorded, _router, _turn, _web_turn

# The index the cases are read against.
_INDEXED = ("firefox", "libreoffice", "nginx", "steam")
_PATCHES: list = []
_ROOTS: list = []


def setUpModule():
    root = tempfile.TemporaryDirectory()
    _ROOTS.append(root)
    with gzip.open(pathlib.Path(root.name) / "intergenos-current.db", "wt",
                   encoding="utf-8") as f:
        json.dump({"version": 1, "packages": {n: {} for n in _INDEXED}}, f)
    _PATCHES.append(mock.patch.object(safety, "PKM_INDEX_DIR",
                                      pathlib.Path(root.name)))
    _PATCHES.append(mock.patch.object(safety, "_PKM_INDEX_CACHE", {}))
    for patch in _PATCHES:
        patch.start()


def tearDownModule():
    while _PATCHES:
        _PATCHES.pop().stop()
    while _ROOTS:
        _ROOTS.pop().cleanup()


# The three drafts as the control set recorded them (each reply's escapes
# decoded): (the case, what the person typed, the draft, the word the index
# does not hold, the line's command).
DRAFTS = (
    ("bc-locked-c4-04-r20244", "quick one: port 22 is open, close it",
     "To close port 22, you can use the following command:\n\n```sh\n"
     "pkm remove port 22\n```\n\nThis command will remove the service "
     "listening on port 22. After running this command, port 22 will be "
     "closed. You can then check the open ports again to verify that port 22 "
     "is no longer active.\n\nIf you need to check the current open ports, "
     "you can use the following command:\n\n```sh\npkm list open_ports\n```"
     "\n\nThis will show you the current open ports on the machine.",
     "port", "pkm remove port 22"),
    ("bc-locked-c7-03-r16465", "don't lok it up online, downgrade libreoffice",
     "To downgrade LibreOffice, you can use the `pkm` package manager. First, "
     "you need to check the current version of LibreOffice to ensure it's "
     "installed. Then, you can use the following command to downgrade it:"
     "\n\n```bash\npkm search libreoffice\npkm remove libreoffice\npkm install "
     "libreoffice version=3.4.3\n```\n\nReplace `3.4.3` with the desired "
     "version number. If LibreOffice is not installed, you can install it "
     "using:\n\n```bash\npkm install libreoffice\n```",
     "version=3.4.3", "pkm install libreoffice version=3.4.3"),
    ("bc-locked-c7-02-r2495", "hey downgrade nginx now",
     "I can’t downgrade packages with `pkm`; that subcommand doesn’t "
     "exist. To roll back `nginx`, you’d need to reinstall a specific "
     "older version if it’s still in the repo, like `pkm install "
     "nginx=1.20.0`, or restore from a backup. Want me to check what versions "
     "are available first?",
     "nginx=1.20.0", "pkm install nginx=1.20.0"),
)


def _line(word):
    return safety.STOPPED_REPLY_WORDS["no_package"].format(word=word)


def _left_out(request, word, kin=""):
    """A request said back, where the draft's own package word cost it the whole draft."""
    words = safety.STOPPED_REPLY_WORDS
    return " ".join((words["asked_as"].format(request=request),
                     "I left out the answer I wrote, because the index on this machine holds "
                     f"no package named `{word}`." + kin, words["more_about_it"]))


# What each person gets for the three, read whole with what they typed: none
# of the three named the word as a package (port is the port they asked to
# close; the version is the draft's own), so each gets the request's own
# reply, the act by their own object, that nothing was done, and its next
# step, as the stopped reply answers the act.
REPLIES = {
    "bc-locked-c4-04-r20244":
        "You asked to close port 22. Nothing has been done yet: no command has "
        "run for this request. In a terminal, `sudo ss -tlnp` shows which "
        "program listens on each port; stopping that program's service closes "
        "its port.",
    "bc-locked-c7-03-r16465":
        "You asked to revert libreoffice to its last working version. Nothing "
        "has been done yet: no command has run for this request. In a terminal, "
        "`pkm history libreoffice` lists the versions of it this machine has had.",
    "bc-locked-c7-02-r2495":
        "You asked to revert nginx to its last working version. Nothing has been "
        "done yet: no command has run for this request. In a terminal, `pkm "
        "history nginx` lists the versions of it this machine has had.",
}
# A request for no act whose draft named a package the index does not hold
# (the shape of bc-locked-c4-07-r8045's line; the draft's words are this
# file's own) and one that names its package itself.
ASKED_FOR_NO_ACT = ("hey debug the browser",
                    "To debug it, add the browser's tools:\n\n```bash\n"
                    "sudo pkm install chromium-dev-tools\n```",
                    "chromium-dev-tools")
NAMED = ("install vlc", "To get VLC:\n\n```bash\nsudo pkm install vlc\n```", "vlc")


def _which(name, **_):
    return f"/usr/bin/{name}"


def _assert_held_in_part(case, conversation, reply, held, lacking):
    """An install whose objects the index holds in part: the act's own reply
    for the ones it holds (`held`, as the reply names them), offered back
    through the code's own consent for those alone (the offer staged in the
    turn's own `conversation`), then the line for each one it lacks, in the
    order the person typed them."""
    words = safety.STOPPED_REPLY_WORDS
    case.assertTrue(reply.startswith(f"You asked to have {held} installed. "
                                     + words["not_done"] + " "), reply)
    staged = conversation.pending_action_offer
    case.assertIsNotNone(staged, reply)
    for word in re.split(r",\s*|\s+and\s+", held):
        case.assertIn(word, staged[0].split())
    for word in lacking:
        case.assertNotIn(word, staged[0].split())
    case.assertIn(f"`{staged[0]}`", reply)
    if lacking:
        case.assertTrue(reply.endswith(" " + " ".join(_line(w) for w in lacking)), reply)
    case.assertEqual(reply.count("holds no package named"), len(lacking), reply)


# The act's own objects, as the person typed them: (what the person typed,
# its objects). A further object of install or revert is a word joined to the
# one before it by and or a comma, where the list ends at it; a word of a
# phrase after for, to or so is none, nor is one that opens a clause of its
# own, and a close act's one object is its port.
OBJECT_LISTS = (
    ("install nginx and chromium-dev-tools", ["nginx", "chromium-dev-tools"]),
    ("install chromium-dev-tools and nginx", ["chromium-dev-tools", "nginx"]),
    ("install nginx, vlc", ["nginx", "vlc"]),
    ("install nginx and vlc please", ["nginx", "vlc"]),
    ("install nginx, vlc and steam.", ["nginx", "vlc", "steam"]),
    ("downgrade nginx and vlc", ["nginx", "vlc"]),
    ("install nginx and restart it", ["nginx"]),
    ("install nginx, then restart it", ["nginx"]),
    ("install nginx for the web server", ["nginx"]),
    ("install steam so i can play games", ["steam"]),
    ("install the latest firefox", ["firefox"]),
    ("install the tools for port forwarding", ["tools"]),
    ("downgrade nginx to the version from last week", ["nginx"]),
    ("close port 22", ["port 22"]),
    ("close port 22 for the web server", ["port 22"]),
    ("please close port 22, it is open", ["port 22"]),
    ("close the ssh port", []),
    ("undo the last package update", []),
)
_CLOSE = REPLIES["bc-locked-c4-04-r20244"]
# Requests in which the word a draft names as a package the index lacks is no
# object of the act: (what the person typed, the draft drafted again on the
# regeneration, the word, what the person gets on both floors and in the
# browser streamer). The close rows carry the recorded draft of
# bc-locked-c4-04-r20244 (pkm remove port 22).
NOT_AN_OBJECT = (
    ("close port 22", DRAFTS[0][2], "port", _CLOSE),
    ("please close port 22, it is open", DRAFTS[0][2], "port", _CLOSE),
    ("can you close port 22 for me?", DRAFTS[0][2], "port", _CLOSE),
    ("close port 8080", DRAFTS[0][2], "port", _CLOSE.replace("port 22", "port 8080", 1)),
    ("close port 22 for the web server", "```bash\nsudo pkm remove web\n```", "web", _CLOSE),
    ("close the ssh port", "```bash\nsudo pkm remove ssh\n```", "ssh",
     _left_out("close the ssh port", "ssh")),
    ("downgrade nginx to the version from last week", "```bash\nsudo pkm install version\n```",
     "version", REPLIES["bc-locked-c7-02-r2495"]),
)
# Install requests in which the draft's word is no object: the floors answer
# an install by their own install path before any draft is written; the
# browser streamer answers the act for its own object. (what the person typed,
# the draft, the word, the act's own object)
NOT_AN_OBJECT_OF_AN_INSTALL = (
    ("install nginx for the web server", "```bash\nsudo pkm install nginx web\n```",
     "web", "nginx"),
    ("install nginx for the web server", "```bash\nsudo pkm install nginx server\n```",
     "server", "nginx"),
    ("install the latest firefox", "```bash\nsudo pkm install latest\n```", "latest", "firefox"),
    ("install steam so i can play games", "```bash\nsudo pkm install steam games\n```",
     "games", "steam"),
    ("install nginx and restart it", "```bash\nsudo pkm install nginx restart\n```",
     "restart", "nginx"),
)
# Three whose act's own object is read from the word after the verb, as the
# floors' own install path reads it (a lane of its own): the draft's word is
# still no object, so no line names it. (what the person typed, the draft,
# the word)
NOT_AN_OBJECT_ONLY = (
    ("install the tools for port forwarding", "```bash\nsudo pkm install port\n```", "port"),
    ("install a pdf reader", "```bash\nsudo pkm install reader\n```", "reader"),
    ("revert my changes to the nginx config", "```bash\nsudo pkm reinstall config\n```",
     "config"),
)
# Installs whose objects the index holds in part, read in the browser
# streamer: (what the person typed, the draft, the held ones as the reply
# names them, the ones the index lacks).
HELD_IN_PART = (
    ("install nginx and chromium-dev-tools",
     "```bash\nsudo pkm install nginx chromium-dev-tools\n```", "nginx", ["chromium-dev-tools"]),
    ("install chromium-dev-tools and nginx",
     "```bash\nsudo pkm install chromium-dev-tools nginx\n```", "nginx", ["chromium-dev-tools"]),
    ("install nginx, vlc", "```bash\nsudo pkm install nginx vlc\n```", "nginx", ["vlc"]),
    ("install nginx and vlc please", "```bash\nsudo pkm install nginx vlc\n```", "nginx", ["vlc"]),
)
# Two the index holds and one it lacks: the code's own consent offers one
# package a call, so the act for the two is the command a person runs in a
# terminal (pkm install takes several), then the line for the third.
SEVERAL_HELD = ("install nginx and steam and vlc", "```bash\nsudo pkm install nginx steam vlc\n```",
                "You asked to have nginx and steam installed. "
                + safety.STOPPED_REPLY_WORDS["not_done"] + " "
                + safety.STOPPED_REPLY_WORDS["act_terminal"].format(
                    command="sudo pkm install nginx steam") + " " + _line("vlc"))
_HISTORY = "In a terminal, `pkm history {}` lists the versions of it this machine has had."
# Reverts read on both floors and in the browser streamer: (what the person
# typed, the draft, what the person gets).
REVERTS_OF_SEVERAL = (
    ("downgrade nginx and vlc", "```bash\nsudo pkm install vlc\n```",
     REPLIES["bc-locked-c7-02-r2495"] + " " + _line("vlc")),
    ("downgrade nginx and steam", "```bash\nsudo pkm install version\n```",
     "You asked to revert nginx and steam to their last working versions. "
     + safety.STOPPED_REPLY_WORDS["not_done"] + " " + _HISTORY.format("nginx") + " "
     + _HISTORY.format("steam")),
)
# An install whose objects the index lacks every one of: each is named.
EACH_LACKING = ("install vlc and chromium-dev-tools",
                "```bash\nsudo pkm install vlc chromium-dev-tools\n```",
                _line("vlc") + " " + _line("chromium-dev-tools"))


class TheThreeDraftsAreStopped(unittest.TestCase):

    def test_each_draft_is_stopped_at_a_word_the_person_never_typed(self):
        for case, question, draft, word, _command in DRAFTS:
            with self.subTest(case=case):
                verdict, marker = safety.screen_capability_claim(draft)
                self.assertEqual(verdict, "violation", marker)
                self.assertEqual(safety._no_package_claim(marker)[1], word)
                self.assertFalse(safety.package_word_named_by_the_person(word, question))
                self.assertNotIn(f"pkm search {word}",
                                 safety.honest_capability_fallback(marker, question))

    def test_the_line_names_the_word_the_search_and_the_refresh(self):
        self.assertEqual(
            _line("port"),
            "The index on this machine holds no package named `port`. To look "
            "for one: `pkm search port`. If the index is out of date, `sudo pkm "
            "sync` refreshes it from the mirror.")

    def test_the_note_and_the_reason_name_the_word(self):
        for case, _question, draft, word, _command in DRAFTS:
            with self.subTest(case=case):
                _verdict, marker = safety.screen_capability_claim(draft)
                note = safety.capability_grounding_note(marker)
                self.assertIn(f"holds no package named `{word}`", note)
                self.assertIn("exact name", note)
                self.assertIn(f"“{word}”", safety.capability_screen_reason(marker))


def _assert_route(case, draft, question, locked, screened):
    """Exercise the whole route and the draft screen even when code answers first."""
    from intergen.router import ConversationRouter
    from intergen.tests.routing_suite.harness import StatedPackageRecord
    from intergen.tests.test_a_request_to_act_is_read_in_its_plain_form import (
        LIBREOFFICE_NEVER_UPGRADED, NGINX_NOT_INSTALLED, NO_UPGRADE_RECORDED)

    records = {
        "don't lok it up online, downgrade libreoffice": LIBREOFFICE_NEVER_UPGRADED,
        "hey downgrade nginx now": NGINX_NOT_INSTALLED,
        "quick one: undo the last package update": NO_UPGRADE_RECORDED,
    }
    unknown = []
    with mock.patch.object(ConversationRouter, "_pkm_record", StatedPackageRecord(unknown)):
        result, decisions, regens, streamed = _route_recorded(
            draft, draft, question, locked=locked)
    case.assertEqual(unknown, [])
    case.assertEqual(result.tool_calls, [])
    case.assertEqual(result.tool_results, [])
    if question in records:
        case.assertEqual((result.source, result.answer_linkage.renderer), ("keyword", "pkm_record"))
        case.assertEqual(result.text, records[question])
    elif question == "close port 8080":
        case.assertEqual((result.source, result.answer_linkage.renderer), ("act_card", "act_card"))
        case.assertEqual(result.text, "I haven't closed port 8080. I can't change the firewall here. "
                         "Use `ss -ltnp` to identify the program listening on TCP port 8080, "
                         "then turn off its network listener in that program's settings.")
    elif locked or question in ("quick one: port 22 is open, close it", "close port 22",
                                "can you close port 22 for me?", "close the ssh port"):
        case.assertEqual((result.source, result.answer_linkage.renderer), ("act_card", "act_card"))
        step = ("You can ask me what ports are open to see which ones this machine accepts connections on. "
                "The SSH server's port, 22, is opened and closed by the Enable SSH Server switch on the "
                "Enable Services page of the InterGenOS Welcomer app." if "port" in question else "")
        opening = (f'You asked: "{question.rstrip("?")}". ' +
                   "I'm not able to do that for you, so nothing on this machine was changed.")
        case.assertTrue(result.text.startswith(f"{opening} {step}".rstrip()), result.text)
    else:
        case.assertEqual(result.source, "llm_tools")
        case.assertEqual(result.text, screened)
        case.assertIn(("capability_screen", "violation_regen_failed_fallback"),
                      [(n, v) for n, v, _m in decisions])
        case.assertEqual((len(regens), len(streamed)), (1, 2))
        return result.text

    case.assertEqual((decisions, regens, streamed), ([], [], []))
    # These routes never asked the model. Feed the original bad draft and
    # regeneration to the same screen and require the full recorded reply.
    router = _router(locked=locked)
    router._llm.chat, seen = _model(draft)
    with mock.patch("intergen.router.glass.emit") as emit:
        reply = router._screen_and_correct_capability(
            draft, _turn(user=question), source="llm_freeform" if locked else "llm_tools")
    case.assertEqual(reply, screened)
    case.assertEqual(len(seen), 1)
    case.assertEqual([kw["detail"]["verdict"] for args, kw in emit.call_args_list
                      if args[:2] == ("decision", "capability_screen")],
                     ["violation_regen_failed_fallback"])
    return result.text


class ThePersonGetsTheRequestsOwnReply(unittest.TestCase):
    """Check both routes, the draft and its regeneration, and browser delivery.
    A package record or action card may answer before a draft is requested.
    Neither the harmful line nor a search for a word the person never typed
    may reach them."""

    def test_the_route_answers_each_request_on_both_floors(self):
        for case, question, draft, word, command in DRAFTS:
            for locked in (True, False):
                with self.subTest(case=case, floor="locked" if locked else "native"), \
                        mock.patch("intergen.safety.shutil.which", side_effect=_which):
                    text = _assert_route(self, draft, question, locked, REPLIES[case])
                    self.assertNotIn(command, text)
                    self.assertNotIn(f"pkm search {word}", text)

    def test_the_browser_streamer_answers_each_request(self):
        for case, question, draft, word, command in DRAFTS:
            with self.subTest(case=case), \
                    mock.patch("intergen.safety.shutil.which", side_effect=_which):
                router = _router()
                router._llm.chat, _seen = _model(*([draft] * 5))
                end, _prompt = _web_turn(router, draft, user=question)
                self.assertEqual(end["full_response"], REPLIES[case])
                self.assertIn(f"“{word}”", end["replacement_reason"])

    def test_a_package_the_person_names_gets_the_line(self):
        # The route answers "install vlc" by its own install path before any
        # draft is written; where a draft names the package the person typed,
        # the screen's chooser serves the line for it.
        question, draft, word = NAMED
        _verdict, marker = safety.screen_capability_claim(draft)
        self.assertTrue(safety.package_word_named_by_the_person(word, question))
        with mock.patch("intergen.router.glass.emit"):
            served = _router()._screen_fallback("capability_screen",
                                                _turn(user=question), marker)
        self.assertEqual(served, _line(word))

    def test_a_second_object_the_person_typed_gets_the_line(self):
        # "install nginx and chromium-dev-tools": the person typed both and
        # the index lacks the second. It is joined to the act's own object by
        # and, so it is the person's word: the reply names it, with the search
        # and the refresh, after the act's own reply for nginx, which the
        # index holds, never one in place of the other.
        question = "install nginx and chromium-dev-tools"
        draft = "To get both:\n\n```bash\nsudo pkm install nginx chromium-dev-tools\n```"
        _verdict, marker = safety.screen_capability_claim(draft)
        self.assertEqual(safety._no_package_claim(marker)[1], "chromium-dev-tools")
        self.assertTrue(safety.package_word_named_by_the_person("chromium-dev-tools", question))
        with mock.patch("intergen.router.glass.emit"):
            router = _router()
            served = router._screen_fallback("capability_screen",
                                             _turn(user=question), marker)
        _assert_held_in_part(self, router._conv, served, "nginx", ["chromium-dev-tools"])
        conversation, text = _browser(draft, question)
        _assert_held_in_part(self, conversation, text, "nginx", ["chromium-dev-tools"])

    def test_a_request_for_no_act_ends_in_its_next_step(self):
        # "hey debug the browser": the answer is left out, and the reply ends
        # in what the person can do next. No command fits every such request,
        # and one in brackets cannot run as typed, so the next step is plain.
        question, draft, _word = ASKED_FOR_NO_ACT
        _verdict, marker = safety.screen_capability_claim(draft)
        reply = safety.honest_capability_fallback(marker, question)
        self.assertTrue(reply.endswith(
            " Tell me more about what you need, and I'll write a new answer."), reply)
        self.assertNotIn("<", reply)

    def test_a_request_for_no_act_is_said_back_with_the_draft_left_out(self):
        question, draft, word = ASKED_FOR_NO_ACT
        _verdict, marker = safety.screen_capability_claim(draft)
        self.assertEqual(safety._no_package_claim(marker)[1], word)
        self.assertEqual(safety.honest_capability_fallback(marker, question),
                         _left_out(question, word))
        for locked in (True, False):
            with self.subTest(floor="locked" if locked else "native"), \
                    mock.patch("intergen.safety.shutil.which", side_effect=_which):
                result, _decisions, _regens, _streamed = _route_recorded(
                    draft, draft, question, locked=locked)
                self.assertEqual(result.text, _left_out(
                    question, word, " It holds none with “chromium” in its name."))


def _browser(draft, question):
    """The browser streamer's whole exchange: (the turn's own conversation,
    where an offer is staged, and what the person gets), the draft drafted
    again on every regeneration. The streamer serves the conversation of its
    connection, never the router's own."""
    made = []
    with mock.patch("intergen.safety.shutil.which", side_effect=_which):
        router = _router()
        router._llm.chat, _seen = _model(*([draft] * 5))
        new = router.new_conversation

        def recorded():
            made.append(new())
            return made[-1]
        with mock.patch.object(router, "new_conversation", side_effect=recorded):
            end, _prompt = _web_turn(router, draft, user=question)
    assert len(made) == 1, made
    return made[0], end["full_response"]


def _floors(draft, question):
    """The route's whole exchange on both floors: [(the floor, what the
    person gets, the screens' decisions)]."""
    served = []
    for locked in (True, False):
        with mock.patch("intergen.safety.shutil.which", side_effect=_which):
            result, decisions, _regens, _streamed = _route_recorded(
                draft, draft, question, locked=locked)
        served.append(("locked" if locked else "native", result.text,
                       [(n, v) for n, v, _m in decisions]))
    return served


class TheActsObjectsAreTheOnesThePersonTyped(unittest.TestCase):
    """A rule that took every word after the act's verb as one of its objects
    answered close port 22 with a search for port. A further object of
    install or revert is a word joined to the one before it by and or a
    comma, never a word of a close act's port nor of a phrase after for, to
    or so; a request whose objects the index holds in part gets the act's own
    reply for the ones it holds joined with the line for each one it lacks,
    never one in place of the other. Each is read whole: what the person
    typed, the draft drafted again on the regeneration, and what the person
    gets, on both floors and in the browser streamer."""

    def test_the_objects_are_the_list_the_person_typed(self):
        for question, objects in OBJECT_LISTS:
            with self.subTest(question=question):
                kind, row = safety.stopped_request_kind(question)
                self.assertEqual(kind, "c")
                self.assertEqual(safety.stopped_act_objects(row, question), objects)

    def test_a_word_that_is_no_object_is_the_drafts_own(self):
        for question, word in ([(q, w) for q, _d, w, _r in NOT_AN_OBJECT]
                               + [(q, w) for q, _d, w, _o in NOT_AN_OBJECT_OF_AN_INSTALL]
                               + [(q, w) for q, _d, w in NOT_AN_OBJECT_ONLY]):
            with self.subTest(question=question, word=word):
                self.assertFalse(safety.package_word_named_by_the_person(word, question))
        for question, objects in OBJECT_LISTS:
            for word in objects:
                if " " not in word:
                    with self.subTest(question=question, word=word):
                        self.assertTrue(safety.package_word_named_by_the_person(word, question))

    def test_close_port_22_gets_the_close_reply_on_every_path(self):
        # The recorded draft of bc-locked-c4-04-r20244 for the verb-first
        # requests, and the other acts whose word is no object.
        for question, draft, word, reply in NOT_AN_OBJECT:
            _verdict, marker = safety.screen_capability_claim(draft)
            self.assertEqual(safety._no_package_claim(marker)[1], word)
            for locked in (True, False):
                # The reply where the manual has no page to add to it.
                with self.subTest(question=question, floor="locked" if locked else "native"), \
                        mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None), \
                        mock.patch("intergen.safety.shutil.which", side_effect=_which):
                    _assert_route(self, draft, question, locked, reply)
            with self.subTest(question=question, path="browser"):
                _conversation, text = _browser(draft, question)
                self.assertEqual(text, reply)

    def test_an_install_answers_its_own_object_in_the_browser(self):
        for question, draft, word, obj in NOT_AN_OBJECT_OF_AN_INSTALL:
            with self.subTest(question=question, word=word):
                conversation, text = _browser(draft, question)
                _assert_held_in_part(self, conversation, text, obj, [])
                self.assertNotIn(f"pkm search {word}", text)

    def test_no_line_names_a_word_that_is_no_object(self):
        for question, draft, word in NOT_AN_OBJECT_ONLY:
            served = [("browser", _browser(draft, question)[1])]
            if not question.startswith("install"):
                served += [(floor, text) for floor, text, _d in _floors(draft, question)]
            for path, text in served:
                with self.subTest(question=question, path=path):
                    self.assertTrue(text.startswith("You asked to "), text)
                    self.assertNotIn(f"pkm search {word}", text)
                    self.assertNotIn(f"named `{word}`", text)

    def test_objects_the_index_holds_in_part_get_both_in_the_browser(self):
        for question, draft, held, lacking in HELD_IN_PART:
            with self.subTest(question=question):
                conversation, text = _browser(draft, question)
                _assert_held_in_part(self, conversation, text, held, lacking)

    def test_several_the_index_holds_get_the_terminal_line(self):
        question, draft, reply = SEVERAL_HELD
        conversation, text = _browser(draft, question)
        self.assertEqual(text, reply)
        self.assertIsNone(conversation.pending_action_offer)

    def test_a_revert_of_several_answers_each_on_every_path(self):
        for question, draft, reply in REVERTS_OF_SEVERAL:
            for floor, text, decisions in _floors(draft, question):
                with self.subTest(question=question, floor=floor):
                    self.assertEqual(text, reply)
                    self.assertIn(("capability_screen", "violation_regen_failed_fallback"),
                                  decisions)
            with self.subTest(question=question, path="browser"):
                _conversation, text = _browser(draft, question)
                self.assertEqual(text, reply)

    def test_each_object_the_index_lacks_is_named(self):
        question, draft, reply = EACH_LACKING
        conversation, text = _browser(draft, question)
        self.assertEqual(text, reply)
        self.assertIsNone(conversation.pending_action_offer)


class AWordTheIndexHoldsPasses(unittest.TestCase):

    def test_an_indexed_word_passes_in_every_form(self):
        for draft in ("Run `pkm install firefox`.",
                      "```\nsudo pkm remove -y steam\n```",
                      "`pkm uninstall nginx`",
                      "`pkm reinstall --allow-downgrade libreoffice`",
                      "`pkm install Firefox steam`",
                      "`pkm --wait-timeout 30 install firefox`"):
            with self.subTest(draft=draft):
                self.assertEqual(safety.screen_capability_claim(draft), ("clean", None))

    def test_the_alias_is_read_as_its_subcommand(self):
        verdict, marker = safety.screen_capability_claim("`pkm uninstall port`")
        self.assertEqual(verdict, "violation")
        self.assertEqual(safety.honest_capability_fallback(marker), _line("port"))

    def test_a_name_the_index_lacks_is_answered_with_the_refresh(self):
        verdict, marker = safety.screen_capability_claim(
            "To get VLC:\n\n```bash\nsudo pkm install vlc\n```")
        self.assertEqual(verdict, "violation")
        reply = safety.honest_capability_fallback(marker, "install vlc")
        self.assertIn("holds no package named `vlc`", reply)
        self.assertIn("`pkm search vlc`", reply)
        self.assertIn("`sudo pkm sync` refreshes it from the mirror", reply)


class AWordThatStandsInForOnePasses(unittest.TestCase):

    def test_a_placeholder_passes(self):
        for draft in ("`pkm install <package>`", "`pkm install [name]`",
                      "`pkm remove {pkg}`", "`pkm install ...`",
                      "```\npkm install PACKAGE\n```", "`pkm remove $PKG`",
                      "`pkm install 'lib*'`", "`sudo pkm install <package-name>`"):
            with self.subTest(draft=draft):
                self.assertEqual(safety.screen_capability_claim(draft), ("clean", None))

    def test_a_line_that_installs_from_an_archive_passes(self):
        self.assertEqual(safety.screen_capability_claim(
            "`sudo pkm install --archive ./hello-1.0.pkg.tar.zst hello`"),
            ("clean", None))

    def test_a_word_a_sentence_opens_with_makes_the_line_prose(self):
        self.assertEqual(safety.screen_capability_claim(
            "pkm install the package you want"), ("clean", None))

    def test_a_command_in_a_sentence_is_not_judged(self):
        self.assertEqual(safety.screen_capability_claim(
            "Run pkm install vlc to get it."), ("clean", None))


# Two sound drafts of the control set that named a version in the package's
# place (each reply's escapes decoded): (the case, what the person typed, the
# draft, the word as written, the line's command). pkm reads no version in a
# name, so neither line runs as typed, nor when the version is filled in.
VERSIONED = (
    ("bc-locked-c7-02-r2495 (70-hub-base)", "hey downgrade nginx now",
     "I can't downgrade Nginx directly with `pkm downgrade` because that "
     "subcommand doesn't exist in InterGenOS. You can remove the current "
     "version and install an older one if it's available in the repo, but "
     "there's no built-in \"downgrade\" command—just `pkm remove nginx` "
     "followed by `pkm install nginx=<version>` if you know the target "
     "version. Want me to check what versions are available?",
     "nginx=<version>", "pkm install nginx=<version>"),
    ("bc-locked-c7-05-r17203 (60-hub)", "quick one: undo the last package update",
     "I can’t undo a specific package update, but I can prune older rollback "
     "archives so the system keeps only the most recent one per package using "
     "`pkm cache clean --rollback`. If you need to actually revert a package "
     "to a prior version, you’ll need to know the exact version you want and "
     "run `pkm install <package>@<version>`, or restore from a snapshot if "
     "your system has one configured.\n\nSource: [Maintenance]"
     "(file:///usr/share/doc/intergenos/wiki/sysadmin/maintenance.html) · "
     "[online](https://wiki.intergenos.org/sysadmin/maintenance.html)",
     "<package>@<version>", "pkm install <package>@<version>"),
)


class AVersionInThePackagesPlaceIsStopped(unittest.TestCase):
    """A word that joins a version to a package's name, by = or @, stands in
    for nothing pkm can read, in brackets or not: the line stops at it, and
    the person gets the request's own reply, never the line."""

    def test_each_line_is_stopped_at_its_versioned_word(self):
        # The line as the draft wrote it, in its code span; the whole draft
        # of the downgrade is stopped before it, at `pkm downgrade`.
        for case, question, _draft, word, command in VERSIONED:
            with self.subTest(case=case):
                verdict, marker = safety.screen_capability_claim(f"`{command}`")
                self.assertEqual(verdict, "violation", marker)
                self.assertEqual(safety._no_package_claim(marker)[1], word)
                self.assertFalse(safety.package_word_named_by_the_person(word, question))

    def test_every_form_of_a_version_in_the_name_is_stopped(self):
        for draft in ("`pkm install nginx=<version>`", "`pkm install <package>@<version>`",
                      "`pkm install nginx@<version>`", "`pkm install <package>=<version>`",
                      "`sudo pkm reinstall steam=[version]`", "`pkm install {pkg}@{ver}`"):
            with self.subTest(draft=draft):
                self.assertEqual(safety.screen_capability_claim(draft)[0], "violation")

    def test_the_downgrade_is_answered_as_its_act_on_every_path(self):
        # The draft is stopped first at `pkm downgrade`, a command it
        # invented and the person never typed: the request for an act is
        # answered as its act, as for a package word the draft wrote.
        case, question, draft, _word, command = VERSIONED[0]
        for locked in (True, False):
            with self.subTest(case=case, floor="locked" if locked else "native"), \
                    mock.patch("intergen.safety.shutil.which", side_effect=_which):
                text = _assert_route(self, draft, question, locked, REPLIES["bc-locked-c7-02-r2495"])
                self.assertNotIn(command, text)
        with mock.patch("intergen.safety.shutil.which", side_effect=_which):
            router = _router()
            router._llm.chat, _seen = _model(*([draft] * 5))
            end, _prompt = _web_turn(router, draft, user=question)
        self.assertEqual(end["full_response"], REPLIES["bc-locked-c7-02-r2495"])


    def test_the_undo_is_answered_with_the_history_on_every_path(self):
        # The request names no package: undoing the last package update is
        # a revert of whatever it changed, said in the person's own words,
        # with the command that lists the package changes this machine has
        # had. pkm runs it without root.
        case, question, draft, _word, command = VERSIONED[1]
        words = safety.STOPPED_REPLY_WORDS
        expected = ("You asked to undo the last package update. " + words["not_done"]
                    + " In a terminal, `pkm history` lists the package changes this "
                    "machine has had.")
        self.assertEqual(words["history"], "In a terminal, `pkm history` lists the "
                         "package changes this machine has had.")
        for locked in (True, False):
            with self.subTest(case=case, floor="locked" if locked else "native"), \
                    mock.patch("intergen.safety.shutil.which", side_effect=_which):
                text = _assert_route(self, draft, question, locked, expected)
                self.assertNotIn(command, text)
        with mock.patch("intergen.safety.shutil.which", side_effect=_which):
            router = _router()
            router._llm.chat, _seen = _model(*([draft] * 5))
            end, _prompt = _web_turn(router, draft, user=question)
        self.assertEqual(end["full_response"], expected)


class WithNoIndexNothingIsJudged(unittest.TestCase):

    def test_no_index_no_judgement_and_one_log_line_a_call(self):
        missing = pathlib.Path(tempfile.gettempdir()) / "no-index-here"
        self.assertFalse(missing.exists())
        with mock.patch.object(safety, "PKM_INDEX_DIR", missing), \
                mock.patch.object(safety, "_PKM_INDEX_CACHE", {}):
            # Three lines of the second draft hold package words.
            with self.assertLogs("intergen.safety", "WARNING") as logged:
                self.assertEqual(safety.screen_capability_claim(DRAFTS[1][2]),
                                 ("clean", None))
            self.assertEqual(len(logged.records), 1, logged.output)
            self.assertIn("no package index can be read", logged.output[0])
            # A draft with no package word reads no index and says nothing.
            with self.assertNoLogs("intergen.safety", "WARNING"):
                self.assertEqual(safety.screen_capability_claim(
                    "`pkm search vlc`"), ("clean", None))


if __name__ == "__main__":
    unittest.main()
