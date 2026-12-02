# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An address question that names one of this machine's interfaces, in any
of its forms, is answered with that interface's address, the loopback's
included; a public address is the general answer's, never an interface's."""
import pytest
from intergen import intents
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere

INTERFACES = {"lo", "wlp11s0", "enp12s0"}
IFCONFIG = ("enp12s0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST>  mtu 1500\n"
            "        inet 198.51.100.7  netmask 255.255.255.0  broadcast 198.51.100.255\n\n"
            "lo: flags=73<UP,LOOPBACK,RUNNING>  mtu 65536\n"
            "        inet 127.0.0.1  netmask 255.0.0.0\n\n"
            "wlp11s0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST>  mtu 1500\n"
            "        inet 192.0.2.50  netmask 255.255.255.0  broadcast 192.0.2.255\n")


@pytest.fixture
def case(monkeypatch):
    monkeypatch.setattr(intents, "_is_local_interface", lambda name: name.casefold() in INTERFACES)
    case = _Elsewhere()
    router = case._router()

    def _fixed(command, *a, **kw):
        if command.endswith("ifconfig"):
            return IFCONFIG
        if command.startswith("dig "):
            return '"203.0.113.9"'
        return ""
    router._run_fixed_command = _fixed
    case.router = router
    return case


@pytest.mark.parametrize('question,address', (
    ("what's my ip on the wlp11s0 interface?", "192.0.2.50"),
    ("what's my ip on interface wlp11s0?", "192.0.2.50"),
    ("what's my ip on wlp11s0?", "192.0.2.50"),
    ("wlp11s0 ip address", "192.0.2.50"),
    ("what's my ip on enp12s0?", "198.51.100.7"),
    ("what's my ip on lo?", "127.0.0.1")))
def test_the_named_interface_answers(case, question, address):
    result = case._turn(case.router, question)
    assert address in result.text, result.text
    assert "I only act on and read this machine" not in result.text, result.text


def test_a_public_address_is_not_an_interfaces(case):
    result = case._turn(case.router, "what's my public ip on enp12s0?")
    assert "external IPv4" in result.text, result.text
    assert "IPv4 on enp12s0" not in result.text and "No IPv4 address was reported" not in result.text, result.text
