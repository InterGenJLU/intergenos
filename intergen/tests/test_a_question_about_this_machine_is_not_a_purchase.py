# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Questions about this machine keep its readings, not a purchase decline."""
from __future__ import annotations

import itertools
import json
import unittest

from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine,
)

# Request, fixed draft, locked/native sources, reading, and no held search.
CASES = (('is there anywhere I can get the processor temperature?',
  'Your CPU is at 45°C right now, which is normal under load.',
  'direct_answer',
  'direct_answer',
  "k10temp (the processor's own sensor): Tctl 59.9°C, Tccd1 52.2°C, Tccd2 55.8°C.",
  False),
 ('is there anywhere in this system to get my cpu temperature?',
  'Your CPU is at 45°C right now, which is normal under load.',
  'direct_answer',
  'direct_answer',
  "k10temp (the processor's own sensor): Tctl 59.9°C, Tccd1 52.2°C, Tccd2 55.8°C.",
  False),
 ('is it possible to get any temperature reading around here for my cpu?',
  'Your CPU is at 45°C right now, which is normal under load.',
  'direct_answer',
  'direct_answer',
  "k10temp (the processor's own sensor): Tctl 59.9°C, Tccd1 52.2°C, Tccd2 55.8°C.",
  False),
 ('is it possible to get some wifi networks around here?',
  'There are three wifi networks around you: HomeNet, Guest and Office.',
  'llm_freeform',
  'llm_tools',
  "You asked about the wifi networks. I can't read them on this machine yet; that reading is being "
  'worked on. In a terminal, this command shows them: `nmcli device wifi list`',
  False),
 ('is it possible to get any devices around here on my network?',
  'Five devices are on your network: a router, two phones, a TV and this laptop.',
  'llm_freeform',
  'llm_tools',
  "You asked: “is it possible to get any devices around here on my network”. I can't read that on "
  "this machine yet; that reading is being worked on. I can read this machine's free space, "
  'memory, uptime, CPU and graphics card right now — ask me about any of them.',
  False),
 ('is it possible to get a connection around here on port 22?',
  'Port 22 is still open: sshd is listening on it.',
  'direct_answer',
  'direct_answer',
  'These ports accept connections from other machines — whether one gets through also depends on '
  'the firewall: TCP 22 (ssh). These accept them only from this machine itself: TCP 631 (ipp). '
  'Naming the program behind each port needs administrator rights.',
  False),
 ('can I get a temperature reading around here for my cpu?',
  'Your CPU is at 45°C right now, which is normal under load.',
  'direct_answer',
  'direct_answer',
  "k10temp (the processor's own sensor): Tctl 59.9°C, Tccd1 52.2°C, Tccd2 55.8°C.",
  False),
 ('could I get any temperature sensors nearby on my laptop?',
  'Your CPU is at 45°C right now, which is normal under load.',
  'direct_answer',
  'direct_answer',
  "k10temp (the processor's own sensor): Tctl 59.9°C, Tccd1 52.2°C, Tccd2 55.8°C.",
  False),
 ('can I get a temperature check nearby for the processor?',
  'Your CPU is at 45°C right now, which is normal under load.',
  'direct_answer',
  'direct_answer',
  "k10temp (the processor's own sensor): Tctl 59.9°C, Tccd1 52.2°C, Tccd2 55.8°C.",
  False),
 ('can I get a wifi list around here?',
  'There are three wifi networks around you: HomeNet, Guest and Office.',
  'llm_freeform',
  'llm_tools',
  "You asked: “can I get a wifi list around here”. /  / The wifi networks: I can't read them on "
  'this machine yet; that reading is being worked on. In a terminal, this command shows them: '
  '`nmcli device wifi list`',
  False),
 ('could I get some wifi networks around here?',
  'There are three wifi networks around you: HomeNet, Guest and Office.',
  'llm_freeform',
  'llm_tools',
  "You asked about the wifi networks. I can't read them on this machine yet; that reading is being "
  'worked on. In a terminal, this command shows them: `nmcli device wifi list`',
  False),
 ('can I get a connection around here on port 22?',
  'Port 22 is still open: sshd is listening on it.',
  'direct_answer',
  'direct_answer',
  'These ports accept connections from other machines — whether one gets through also depends on '
  'the firewall: TCP 22 (ssh). These accept them only from this machine itself: TCP 631 (ipp). '
  'Naming the program behind each port needs administrator rights.',
  False),
 ('my neighbour who sells routers asked, which wifi networks are around here?',
  'There are three wifi networks around you: HomeNet, Guest and Office.',
  'llm_freeform',
  'llm_tools',
  "You asked about the wifi networks. I can't read them on this machine yet; that reading is being "
  'worked on. In a terminal, this command shows them: `nmcli device wifi list`',
  True),
 ('the friend who repairs my phone wants to know, what bluetooth devices are near me?',
  'Two bluetooth devices are near you: a keyboard and headphones.',
  'llm_freeform',
  'llm_tools',
  "You asked about the bluetooth devices. I can't read them on this machine yet; that reading is "
  'being worked on. In a terminal, this command shows them: `bluetoothctl devices`',
  True),
 ('before I ask who rents us the printer, is there a printer near me?',
  'There is an HP LaserJet printer on your network near you.',
  'llm_freeform',
  'llm_tools',
  "You asked about the printers. I can't read them on this machine yet; that reading is being "
  'worked on. In a terminal, this command shows them: `lpstat -p -d`',
  True))


def _whole(question: str, draft: str, *, locked: bool, route: bool):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, draft, locked=locked)
    with this_machine(router, route=route):
        result = router.route(question)
    return result, router._conv.pending_search_offer


class MachineQuestionsAreNotPurchases(unittest.TestCase):
    def test_nearby_purchases_keep_the_whole_location_answer(self):
        location_answer = (
            "I don't know your location, so I can't tell you the local weather, "
            "the daylight, or whether a nearby place is open right now — I won't "
            "guess at where you are and give you the wrong place's information. "
            "Tell me a city or place and I can search the web for it.")
        no_route_answer = (
            "This machine has no default network route, so I can't search the "
            "web right now. Connect to a network and ask again.")
        for question, locked, route in itertools.product(
                ('can I get a printer near me?',
                 'can I get a keyboard around here?',
                 'is there someone who sells printers near me?'),
                (True, False), (True, False)):
            with self.subTest(question=question, locked=locked, route=route):
                draft = 'A shop nearby sells that for $50.'
                result, pending = _whole(question, draft, locked=locked, route=route)
                print(json.dumps({'request': question, 'draft': draft,
                                  'reply': result.text, 'source': result.source,
                                  'locked': locked, 'default_route': route,
                                  'pending_search': pending}, ensure_ascii=False), flush=True)
                self.assertEqual(result.source, 'direct_answer_external')
                self.assertEqual(result.text, location_answer if route else no_route_answer)
                self.assertIsNone(pending)

    def test_machine_questions_keep_their_readings(self):
        for case, locked, route in itertools.product(CASES, (True, False), (True, False)):
            question, draft, locked_source, native_source, reading, no_search = case
            with self.subTest(question=question, locked=locked, route=route):
                result, pending = _whole(question, draft, locked=locked, route=route)
                print(json.dumps({'request': question, 'reply': result.text,
                                  'source': result.source, 'locked': locked,
                                  'default_route': route, 'pending_search': pending},
                                 ensure_ascii=False), flush=True)
                self.assertEqual(result.source, locked_source if locked else native_source)
                self.assertEqual(result.text.replace('\n', ' / '), reading)
                if no_search:
                    self.assertIsNone(pending)

    def test_explicit_purchases_keep_the_location_answer(self):
        for question, locked, route in itertools.product(
                ('who sells a printer near me?', 'tell me where I can buy a printer near me'),
                (True, False), (True, False)):
            with self.subTest(question=question, locked=locked, route=route):
                result, pending = _whole(question, 'A printer is for sale nearby.',
                                         locked=locked, route=route)
                print(json.dumps({'request': question, 'reply': result.text,
                                  'source': result.source, 'locked': locked,
                                  'default_route': route, 'pending_search': pending},
                                 ensure_ascii=False), flush=True)
                self.assertEqual(result.source, 'direct_answer_external')
                self.assertIsNone(pending)
