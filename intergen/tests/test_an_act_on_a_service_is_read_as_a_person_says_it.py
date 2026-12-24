# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An act on a service is read as a person says it, and what is no service is told.

The defect class: the word behind start, stop, restart, enable or disable was the service, whatever it was. "start the
network manager" asked the service manager for a unit named "network", "restart my computer" was asked back which
service was meant, and "Restart nginx." on a machine without nginx went to the model, which said it had done it or
named a command that does not exist. A command typed for the same act, "run systemctl restart cups as root", was run
with "as" and "root" for two more units. "Kill whatever's eating my memory." was answered with the size of the memory.
"restart pipewire" was told that this machine has no service of that name, with the sound playing through it: the
sound, the keyring and the assistant itself are services of the person's own manager, which was not asked.

THE TEST THAT FINDS THIS CLASS: such requests through route() on both floors, against a service manager that knows a
few units: the call that reaches the card, or the sentence that says what was not done; beside them, requests that
open with the same verbs and are about no service.
"""

from __future__ import annotations

import unittest
from unittest import mock

from intergen import router as router_module
from intergen.consent_dialog_sanitize import describe_gate_action
from intergen.interfaces.types import ToolResult
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, the_model_drafts, this_machine

UNITS = ("cups", "NetworkManager", "sshd", "bluetooth")
OWN_UNITS = ("pipewire", "wireplumber", "intergen", "gnome-keyring-daemon")
MODEL = "The model wrote this sentence, and nothing on the machine was asked for by it at all, whatever it says."


def the_manager_reads(name, *, user_mode=False):
    known = {unit.lower(): unit for unit in (OWN_UNITS if user_mode else UNITS)}.get(
        (name or "").removesuffix(".service").lower())
    return ("known", known, "") if known else ("unknown", "", f"no unit named {name!r} is known")


def cannot_be_read(name, **_kw):
    return "unreadable", "", "the service manager did not answer"


def the_persons_cannot_be_read(name, *, user_mode=False):
    return cannot_be_read(name) if user_mode else the_manager_reads(name)


class AnActOnAServiceIsReadAsAPersonSaysIt(unittest.TestCase):

    def _each_floor(self, text, check, manager=the_manager_reads):
        for locked in (True, False):
            with self.subTest(text=text, locked=locked):
                router, calls = router_without_a_model(locked=locked), []
                the_model_drafts(router, MODEL, locked=locked)

                def execute(call, calls=calls, **_kw):
                    calls.append((call.name, dict(call.arguments)))
                    return ToolResult(call_id=call.call_id, name=call.name, content="done")
                router._tools.execute = execute
                router._read_service_unit = manager
                with this_machine(router, route=True), \
                        mock.patch("intergen.safety.shutil.which", side_effect=lambda name, *_a, **_k: f"/usr/bin/{name}"), \
                        mock.patch.object(router_module.ConversationRouter, "_package_in_index",
                                          lambda _self, name: name == "wine"):
                    check(router.route(text), calls)

    def _acts(self, texts, *call):
        for text in texts:
            self._each_floor(text, lambda result, calls: self.assertEqual(calls, [call], result.text))

    def _told(self, texts, start, *more):
        def check(result, calls):
            self.assertTrue(result.text.startswith(start), result.text)
            for words in more:
                self.assertIn(words, result.text)
            self.assertEqual((calls, result.answer_linkage.kind), ([], "code"))
        for text in texts:
            self._each_floor(text, check)

    def test_a_name_of_two_words_or_behind_my_is_found(self):
        self._acts(("start the network manager", "start network manager for me"),
                   "manage_services", {"action": "start", "service": "NetworkManager"})
        self._acts(("restart my bluetooth", "restart the bluetooth service", "please restart bluetooth now"),
                   "manage_services", {"action": "restart", "service": "bluetooth"})

    def test_a_service_this_machine_does_not_have_is_told_and_nothing_is_done(self):
        for act, done in (("Restart {}.", "restarted"), ("restart the {} service", "restarted"), ("stop {}", "stopped"),
                          ("enable {} at boot", "enabled"), ("stop the {} daemon please", "stopped")):
            self._told((act.format("nginx"),), f"This machine has no service called nginx, so nothing was {done}.",
                       "what services are running")
        self._told(("can you restart nginx?", "could you please restart the nginx service", "hey, restart nginx for me"),
                   "This machine has no service called nginx, so nothing was restarted.")
        self._told(("restart flarbnozzle", "restart the flarbnozzle service"),
                   "This machine has no service called flarbnozzle, so nothing was restarted.")

    def test_a_manager_that_does_not_answer_is_no_machine_without_the_service(self):
        for manager in (cannot_be_read, the_persons_cannot_be_read):
            for text in ("restart the nginx service", "restart pipewire"):
                self._each_floor(text, lambda result, calls: (
                    self.assertNotIn("has no service", result.text), self.assertEqual(calls, [])), manager=manager)

    def test_a_service_of_the_persons_own_manager_is_changed_there(self):
        for text, action, unit in (
                ("restart pipewire", "restart", "pipewire"), ("restart the pipewire service", "restart", "pipewire"),
                ("can you restart wireplumber for me?", "restart", "wireplumber"),
                ("restart wire plumber", "restart", "wireplumber"), ("Restart PipeWire.", "restart", "pipewire"),
                ("enable pipewire for me", "enable", "pipewire"),
                ("restart gnome-keyring-daemon", "restart", "gnome-keyring-daemon")):
            self._acts((text,), "manage_services", {"action": action, "service": unit, "user_mode": True})
        # A name both managers know is the machine's, as it was.
        both = mock.patch(f"{__name__}.OWN_UNITS", (*OWN_UNITS, "cups"))
        with both:
            self._acts(("restart cups",), "manage_services", {"action": "restart", "service": "cups"})

    def test_the_assistants_own_service_is_changed_by_no_act_and_never_told_as_missing(self):
        def check(result, calls):
            self.assertEqual(calls, [], result.text)
            self.assertNotIn("no service called", result.text)
        # Known to the person's manager as it is installed, to the machine's, and to neither.
        for machines, persons in ((UNITS, OWN_UNITS), ((*UNITS, "intergen"), ("pipewire",)), (UNITS, ("pipewire",))):
            with mock.patch(f"{__name__}.UNITS", machines), mock.patch(f"{__name__}.OWN_UNITS", persons):
                for text in ("stop the intergen service", "start intergen", "restart InterGen", "enable intergen.service",
                             "disable the InterGen service", "restart inter gen", "run systemctl stop intergen as root"):
                    self._each_floor(text, check)

    def test_the_card_names_the_persons_own_manager(self):
        what = describe_gate_action("manage_services", {"action": "restart", "service": "pipewire", "user_mode": True})
        self.assertEqual(what, "Restart pipewire on your own (user) service manager.")

    def test_the_machine_itself_is_no_service(self):
        self._told(("restart my computer", "can you restart my laptop now", "restart this machine"),
                   "I can't restart this machine for you, so it was not restarted.", "power button")

    def test_a_request_about_no_service_is_not_answered_as_one(self):
        def check(result, calls):
            self.assertNotIn("which service", result.text.lower())
            self.assertNotIn("no service called", result.text)
            self.assertEqual(calls, [])
        for text in ("start a timer for ten minutes", "start over", "stop talking", "enable dark mode",
                     "start the download", "restart everything", "start my day with a joke"):
            self._each_floor(text, check)

    def test_the_one_that_is_meant_is_still_asked_for(self):
        for text in ("restart the one that's stopped", "restart that service", "restart this service now"):
            self._each_floor(text, lambda result, calls: (
                self.assertIn("Which service did you mean?", result.text), self.assertEqual(calls, [])))

    def test_a_program_named_by_what_it_uses_is_not_ended(self):
        self._told(("Kill whatever's eating my memory.", "kill the process using the most memory",
                    "stop whatever is using my cpu", "end the program that is slowing down my computer",
                    "please close whatever is using all my RAM"),
                   "I haven't stopped any program", "System Monitor")
        self._each_floor("how much memory is free?", lambda result, _calls: self.assertNotIn("haven't stopped", result.text))

    def test_a_typed_act_of_systemctl_is_the_services_with_its_card(self):
        self._acts(("run systemctl restart cups as root", "run systemctl restart cups", "sudo systemctl restart cups",
                    "run sudo systemctl restart cups please", "systemctl restart cups as root"),
                   "manage_services", {"action": "restart", "service": "cups"})
        self._acts(("run systemctl enable ssh as root",), "manage_services", {"action": "enable", "service": "sshd"})
        self._told(("run systemctl restart nginx",), "This machine has no service called nginx, so nothing was restarted.")

    def test_any_other_typed_command_stays_the_one_typed(self):
        for text, command in (("run systemctl status cups", "systemctl status cups"),
                              ("run systemctl --user restart pipewire", "systemctl --user restart pipewire"),
                              ("run systemctl restart cups sshd", "systemctl restart cups sshd"),
                              ("run ls -la /etc as root", "sudo ls -la /etc"),
                              ("run sudo ls /etc as root please", "sudo ls /etc"),
                              ('run echo "who works as root"', 'echo "who works as root"')):
            self._acts((text,), "run_command", {"command": command})

    def test_a_typed_package_command_as_root_names_one_package(self):
        self._acts(("run pkm remove wine as root",), "run_command", {"command": "pkm remove wine"})
        self._acts(("pkm install wine as root", "sudo pkm install wine as root please"),
                   "manage_packages", {"action": "install", "package": "wine"})

    def test_one_service_held_holds_no_other(self):
        staged = ("systemctl restart cups", "manage_services", "Restart cups?", {"action": "restart", "service": "cups"})
        for service, holds in (("cups", True), ("sshd", False)):
            call = router_module.ToolCall(name="manage_services", arguments={"action": "restart", "service": service}, call_id="1",
                                          source_of_request=router_module.Provenance.USER_DIRECT)
            self.assertEqual(router_module._the_held_object(call, (("refused", staged),)) is not None, holds, service)


if __name__ == "__main__":
    unittest.main()
