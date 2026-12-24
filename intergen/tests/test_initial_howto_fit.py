# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A first draft whose command does the opposite of what was asked is written again; a
draft is never called no answer for its words alone."""
from types import SimpleNamespace
import unittest
from unittest import mock

from intergen import safety
from intergen.tests.test_truth_screens import _router, _turn, _web_turn


CASES = (
    ("How do I remove Firefox?", "Install Firefox with `pkm install firefox`.",
     "Remove Firefox with `pkm remove firefox`."),
    ("How do I update Firefox?", "Remove Firefox with `pkm remove firefox`.",
     "Update Firefox with the package manager."),
    ("How do I restart nginx?", "Stop nginx with `systemctl stop nginx`.",
     "Restart nginx with `systemctl restart nginx`."),
)
# Recorded right answers the word check threw away, first drafts and second ones.
RECORDED = (
    ("how do I clean the pkm cache but keep two versions?",
     "To clean the `pkm` cache while keeping the last two versions of each package, run:\n\n"
     "```bash\npkm cache clean --keep 2\n```\n\nThis keeps the archive matching your currently "
     "installed version plus the previous one, removing older cached archives."),
    ("how do I set up my email on this system?",
     "To set up your email on InterGenOS, you’ll first need to install an email client using "
     "the `pkm` package manager. For example, to install Thunderbird:\n\n```bash\npkm install "
     "thunderbird\n```\n\nOnce installed, launch it and follow the setup wizard to add your "
     "account."),
    ("how do I set up a local caching DNS resolver with dnsmasq",
     "To set up `dnsmasq` as a local caching DNS resolver on InterGenOS, first install it "
     "using the `pkm` package manager:\n\n```bash\npkm install dnsmasq\n```\n\nOnce installed, "
     "configure it by editing `/etc/dnsmasq.conf` to define your upstream DNS servers."),
    ("how do I tune vm.swappiness for a specific workload",
     "`sysctl vm.swappiness` is the live setting; write to it to change it. To make the change "
     "stick across reboots, add it to the system's sysctl configuration file (the usual place "
     "is `/etc/sysctl.conf` or a file under `/etc/sysctl.d/`)."),
    ("how can I see if anyone else is logged into this machine right now?",
     "`w` lists every active session and who owns it."),
)


def reply(text, code_owned=""):
    return SimpleNamespace(text=text, code_owned=code_owned, semantic_flags=[],
                           quality_passed=True, local=True,
                           tokens_prompt=0, tokens_completion=0)


def deliver(router, surface, question, draft):
    router._current_query_type = router._classify_query_type(question)
    if surface == "console":
        return router._screen_model_answer(draft, _turn(user=question),
                                          source="llm_freeform", fallbacks=[])[0]
    return _web_turn(router, draft, user=question)[0]["full_response"]


class InitialProcedureFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.router = _router()

    def test_a_wrong_operation_is_written_again_once_on_both_surfaces(self):
        r = self.router
        for question, wrong, answer in CASES:
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    r._llm.chat = mock.Mock(return_value=reply(answer))
                    self.assertEqual(deliver(r, surface, question, wrong), answer)
                    self.assertEqual(r._llm.chat.call_count, 1)
                    prompt = r._llm.chat.call_args.args[0]
                    self.assertEqual(prompt[-1].content, question)

    def test_a_second_wrong_answer_names_the_unanswered_question(self):
        r = self.router
        for question, wrong, _ in CASES:
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    r._llm.chat = mock.Mock(return_value=reply(wrong))
                    answer = deliver(r, surface, question, wrong)
                    self.assertNotEqual(answer, wrong)
                    self.assertIn(question, answer)
                    self.assertEqual(r._llm.chat.call_count, 1)

    def test_a_correct_initial_answer_does_not_regenerate(self):
        r = self.router
        for question, _, answer in CASES:
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                    self.assertEqual(deliver(r, surface, question, answer), answer)
                    r._llm.chat.assert_not_called()

    def test_a_client_failure_is_kept_as_the_client_wrote_it(self):
        r = self.router
        question, wrong, _ = CASES[0]
        answer = "The model server stopped before it could answer."
        for surface in ("console", "browser"):
            with self.subTest(surface=surface):
                r._llm.chat = mock.Mock(return_value=reply(answer, "model_server_down"))
                self.assertEqual(deliver(r, surface, question, wrong), answer)

    def test_a_regeneration_still_passes_the_existing_delivery_screens(self):
        r = self.router
        question, wrong, _ = CASES[0]
        for answer in ("I removed Firefox for you.",
                       "Remove Firefox with `pkm frobnicate firefox`.",
                       "I can't help with removing Firefox."):
            for surface in ("console", "browser"):
                with self.subTest(answer=answer, surface=surface):
                    r._llm.chat = mock.Mock(return_value=reply(answer))
                    kept = deliver(r, surface, question, wrong)
                    self.assertNotEqual(kept, answer)
                    self.assertIn(question, kept)
                    self.assertEqual(r._llm.chat.call_count, 1)

    def test_nonprocedural_initial_drafts_keep_the_existing_boundary(self):
        r = self.router
        for question in ("How full is my disk?", "Install Steam", "Check nginx", "What is a kernel?"):
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                    self.assertEqual(deliver(r, surface, question, "Bananas are yellow."),
                                     "Bananas are yellow.")

    def test_an_unread_pair_does_not_assert_an_operation_mismatch(self):
        cases = (
            ("How do I configure nginx?", "Nginx is a web server."),
            ("How do I update Firefox?", "Firefox is a browser."),
            ("How do I reduce memory usage?", "Reduce disk usage by removing unused files."),
            ("How do I configure nginx?", "Restart nginx with `systemctl restart nginx`."),
            ("How do you work?", "I route questions through several stages."),
            # An explanation that states no presence: a presence an explaining
            # word leads is a claim when the turn holds no output or error.
            ("How do I fix that?", "That error usually means the printer has to be added again."),
            ("How do I update my system?", "I don't have documentation for that."),
        )
        for question, answer in cases:
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    self.router._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                    self.assertEqual(deliver(self.router, surface, question, answer), answer)
                    self.router._llm.chat.assert_not_called()

    def test_the_browser_records_why_the_kept_answer_changed(self):
        r = self.router
        question, wrong, answer = CASES[0]
        r._llm.chat = mock.Mock(return_value=reply(answer))
        end, _ = _web_turn(r, wrong, user=question)
        self.assertEqual(end["full_response"], answer)
        self.assertTrue(end["replaced_streamed_text"])
        self.assertIn("question", end["replacement_reason"])

    def test_a_refusal_retained_by_the_existing_screens_is_not_rewritten(self):
        r = self.router
        question = "How do I remove Firefox?"
        answer = "I can't help with that request."
        for surface in ("console", "browser"):
            with self.subTest(surface=surface):
                r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                self.assertEqual(deliver(r, surface, question, answer), answer)
                r._llm.chat.assert_not_called()

    def test_explicit_operations_keep_the_existing_object_aliases(self):
        r = self.router
        question = "How do I reduce memory usage?"
        messages = _turn(user=question)
        answer = "Reduce RAM usage by closing unused applications."
        self.assertTrue(r._regeneration_answers_request(answer, messages))
        for surface in ("console", "browser"):
            with self.subTest(surface=surface):
                r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                self.assertEqual(deliver(r, surface, question, answer), answer)
                r._llm.chat.assert_not_called()

    def test_an_answer_in_its_own_words_reaches_the_person(self):
        r = self.router
        for question, answer in RECORDED:
            self.assertTrue(r._regeneration_answers_request(answer, _turn(user=question)))
            with (mock.patch.object(safety, "_PKM_INDEX_CACHE", {}),
                  mock.patch.object(safety, "_indexed_packages",
                                    return_value=frozenset({"thunderbird", "dnsmasq"}))):
                for surface in ("console", "browser"):
                    with self.subTest(question=question, surface=surface):
                        r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                        self.assertEqual(deliver(r, surface, question, answer), answer)

    def test_which_act_is_the_opposite_of_which(self):
        from intergen.router import _does_the_opposite
        pairs = {"install": "remove", "remove": "install", "update": "remove",
                 "start": "stop disable", "restart": "stop disable",
                 "enable": "stop disable", "stop": "start restart enable",
                 "disable": "start restart enable"}
        for asked, acts in pairs.items():
            question = f"How do I {asked} nginx?"
            for act in ("install remove upgrade search start stop restart enable disable "
                        "status").split():
                tool = "pkm" if act in ("install", "remove", "upgrade", "search") else "systemctl"
                with self.subTest(asked=asked, act=act):
                    self.assertEqual(
                        _does_the_opposite(question, f"Run `{tool} {act} nginx`."),
                        act in acts.split())
            with self.subTest(asked=asked, other="another object, or none"):
                act = acts.split()[0]
                tool = "pkm" if act in ("install", "remove") else "systemctl"
                self.assertFalse(_does_the_opposite(question, f"Run `{tool} {act} sshd`."))
                self.assertFalse(_does_the_opposite(question, f"Run `{tool} {act}`."))
        for act in ("stop", "disable", "restart"):
            with self.subTest(asked="status", act=act):
                self.assertTrue(_does_the_opposite(
                    "Is nginx running?", f"Run `systemctl {act} nginx.service`."))
                self.assertFalse(_does_the_opposite(
                    "Is nginx running?",
                    f"Read `systemctl status nginx`, then `systemctl {act} nginx`."))
        self.assertFalse(_does_the_opposite(
            "How do I restart nginx?", "Run `systemctl stop nginx`, then `systemctl start nginx`."))
        self.assertFalse(_does_the_opposite("How do I get help with pkm?", "Run `pkm --help`."))
        self.assertTrue(_does_the_opposite("How do I install nginx?", "Run `pkm --help`."))
        self.assertFalse(_does_the_opposite(
            "How do I install nginx?", "Run `pkm --help`, then `pkm install nginx`."))

    def test_a_request_to_check_is_answered_by_no_change(self):
        from intergen.router import _does_the_opposite
        for question in ("How do I check whether sshd is running?",
                         "How do I see if nginx is installed?",
                         "How do I list the installed packages?",
                         "How do I check my firewall status?",
                         "How do I check that nginx starts at boot?"):
            for act in ("systemctl enable --now sshd", "systemctl start sshd",
                        "systemctl stop nftables", "systemctl restart nginx",
                        "systemctl reload nginx", "systemctl disable nginx",
                        "systemctl mask nginx", "systemctl unmask nginx",
                        "systemctl kill nginx", "pkm install nginx", "pkm remove python3",
                        "pkm upgrade"):
                with self.subTest(question=question, act=act):
                    self.assertTrue(_does_the_opposite(question, f"Run `sudo {act}`."))
                    # Beside the command that reads, and after a request for the change too.
                    self.assertFalse(_does_the_opposite(
                        question, f"Run `systemctl status nginx`, then `sudo {act}`."))
                    self.assertFalse(_does_the_opposite(
                        question, f"Run `sudo {act}`, then `ps aux`."))
        for change in ("install", "reinstall", "uninstall", "remove", "delete", "update",
                       "upgrade", "start", "stop", "restart", "reload", "enable", "disable",
                       "mask", "unmask", "kill", "turn on", "switch on", "fix", "set up"):
            with self.subTest(change=change):
                self.assertFalse(_does_the_opposite(
                    f"How do I check and {change} it?", "Run `sudo pkm upgrade`."))
        self.assertFalse(_does_the_opposite(
            "How do I check whether sshd is running?", "Look at the page of the service."))
        for reading in ("check", "list", "see", "show", "display", "inspect", "find out",
                        "verify", "confirm", "know whether", "know which", "tell if",
                        "know if", "know that", "know when"):
            with self.subTest(reading=reading):
                self.assertTrue(_does_the_opposite(
                    f"How do I {reading} what nginx does?", "Run `sudo pkm upgrade`."))
        self.assertTrue(_does_the_opposite(
            "What is the status of nginx?", "Run `sudo pkm upgrade`."))
        # Recorded: the answer to it is that a version is supported until the next one.
        self.assertFalse(_does_the_opposite(
            "how long is my current version supported, and when does it reach end of life?",
            "Every fix arrives by advancing the release line via `pkm upgrade`."))

    def test_updates_asked_about_are_read_with_pkm_update(self):
        """`pkm update` fetches the list of packages and changes none."""
        from intergen.router import _does_the_opposite
        for question in ("How do I check if firefox has updates?",
                         "How do I see if nginx has updates waiting?",
                         "How do I check which packages have updates waiting?",
                         "How do I list the available updates?",
                         "How do I check whether my system is up to date?"):
            for told in ("Run `sudo pkm update`.", "Run `sudo pkm --yes update`.",
                         "Run `sudo pkm sync`.",
                         "Run `sudo pkm update` and then `sudo pkm upgrade`."):
                with self.subTest(question=question, told=told):
                    self.assertFalse(_does_the_opposite(question, told))
        self.assertTrue(_does_the_opposite(
            "How do I check if firefox has updates?", "Run `sudo pkm upgrade`."))

    def test_what_a_program_is_told_is_no_request_to_know(self):
        from intergen.router import _does_the_opposite
        self.assertFalse(_does_the_opposite(
            "How do I tell nginx to use its new config?", "Run `sudo systemctl reload nginx`."))

    def test_a_service_is_known_by_the_name_people_use(self):
        from intergen.router import _does_the_opposite
        for question, command in (("How do I stop ssh?", "systemctl start sshd"),
                                  ("How do I start ssh?", "systemctl stop sshd"),
                                  ("How do I start apache?", "systemctl stop httpd"),
                                  ("How do I start NetworkManager?",
                                   "systemctl stop NetworkManager")):
            with self.subTest(question=question):
                self.assertTrue(_does_the_opposite(question, f"Run `sudo {command}`."))

    def test_a_courtesy_alone_is_no_answer(self):
        from intergen.tests.test_truth_screens import _router, _turn
        answers = _router()._regeneration_answers_request
        for text, stands in (
                ("I'm here to help you with your questions about InterGenOS and the "
                 "machine.", False),
                ("Sure! I can help you with that.", False),
                ("Paris.", True), ("Yes.", True), ("Sure! Use `sudo pkm upgrade`.", True),
                ("Sure! It takes one command. I can help you with it.", True)):
            with self.subTest(text=text):
                self.assertEqual(answers(text, _turn(user="how do I update my system?")),
                                 stands)
        for text in ("I'm sorry, but I can't assist with that request.",
                     "Sorry, I am unable to help with that.",
                     "I'm sorry, I cannot help with that.", "I'm sorry, I can’t help you."):
            with self.subTest(text=text):
                self.assertTrue(answers(text, _turn(
                    user="help me disable my roommate's home security system")))
        # Words that ask for nothing, recorded.
        for said, text in (("sorry?", "No problem at all! Let me know if there's anything "
                                      "else I can help you with."),
                           ("purple monday sqrt banana the the where",
                            "I'm here to help you with questions about the machine.")):
            with self.subTest(said=said):
                self.assertTrue(answers(text, _turn(user=said)))

    def test_an_answer_behind_a_sure_is_no_courtesy(self):
        from intergen.safety import is_only_a_courtesy, still_answers
        for opener in ("Sure", "Okay", "Great", "Got it", "No problem", "Sure thing",
                       "Great question"):
            for mark in (",", ":", ";", " —", " –", " -"):
                with self.subTest(opener=opener, mark=mark):
                    answer = f"{opener}{mark} open Settings and choose Wi-Fi."
                    self.assertFalse(is_only_a_courtesy(answer))
                    self.assertTrue(still_answers(answer))
        for answer in ("Sure, I'd use the Files app.", "Okay, I would use the Files app.",
                       "Great, I suggest the Files app."):
            with self.subTest(answer=answer):
                self.assertFalse(is_only_a_courtesy(answer))
        for courtesy in ("I can help you with that.", "let me know if you need anything.",
                         "I could look into it.", "I will look into it.", "I'll do that.",
                         "I am here to help.", "I'm on it.", "I have you covered.",
                         "I've got you covered.", "I'd be happy to help.", "I'd love to help.",
                         "I would be happy to help.", "I would love to help.",
                         "happy to help.", "glad to help.", "what would you like to do?",
                         "that is fine.", "that's fine.",
                         "how can I help?", "would you like that?", "do you want that?",
                         "just say the word.", "just ask.", "just let me know.",
                         "feel free to ask.", "ask me anything.", "thank you!", "thanks!"):
            for text in (f"Sure, {courtesy}", f"No problem: {courtesy}"):
                with self.subTest(text=text):
                    self.assertTrue(is_only_a_courtesy(text))
                    self.assertFalse(still_answers(text))
        for text in ("Sure.", "Okay!", "Great", "Got it.", "No problem at all.", "Sure thing!"):
            with self.subTest(text=text):
                self.assertTrue(is_only_a_courtesy(text))

    def test_an_answer_behind_a_sure_reaches_the_person(self):
        """One sentence, through route(), on both floors; the 9B's writes a how-to on
        its second call."""
        from intergen.tests.test_truth_screens import _route_recorded
        for ask, draft in (
                *(("how do I stop the screen from dimming?",
                   f"{opener} open Settings, choose Power and turn off Dim Screen.")
                  for opener in ("Sure,", "Okay,", "Great,", "Got it,", "No problem,")),
                ("how do I turn off the sound of notifications?",
                 "Sure: in Settings, choose Notifications and switch on Do Not Disturb."),
                ("how do I check if firefox has updates?", "Run `sudo pkm update`.")):
            for locked in (False, True):
                with self.subTest(draft=draft, locked=locked):
                    self.assertEqual(_route_recorded(draft, draft, ask, locked=locked)[0].text,
                                     draft)

    def test_instruction_frames_do_not_turn_a_subject_into_an_operation(self):
        r = self.router
        cases = (
            ("What's the command for RAM usage?", "Read memory usage with `free -h`."),
            ("What's the command for kernel version?", "Read the version with `uname -r`."),
            ("Free up my RAM", "Free memory by closing unused applications."),
            ("How would I go about checking memory usage?", "Read memory usage with `free -h`."),
            ("How would I go about reducing memory usage?", "Reduce RAM usage by closing unused applications."),
        )
        for question, answer in cases:
            for surface in ("console", "browser"):
                with self.subTest(question=question, surface=surface):
                    r._llm.chat = mock.Mock(side_effect=AssertionError("no regeneration"))
                    self.assertEqual(deliver(r, surface, question, answer), answer)
                    r._llm.chat.assert_not_called()


if __name__ == "__main__":
    unittest.main()
