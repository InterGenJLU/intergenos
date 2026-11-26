#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The Welcomer's start-up check sends nothing.

The Welcomer opens by itself at each new account's first login, and whenever
someone opens it from the app grid. Its start-up check used to look up
repo.intergenos.org and open a connection to it on port 443 at every one of
those launches, before the person had asked for anything, so the machine told
a server its address and the moment the Welcomer opened with no act of the
person's toward the network.

The start-up check now answers from the machine's own state: the name servers
systemd-resolved reports and the kernel's routing tables. The download sources
are probed only when the person starts a download.

What is proven here:

(1) THE START-UP PATH LOOKS UP NO NAME AND OPENS NO SOCKET. The real
    application is started under a headless display (the GTK broadway
    backend, as the driver-leg tests run it) with every name-lookup and
    connect entry point of Python's socket module made to raise and to record
    the call. No download is started, so any call at all is the start-up
    path's.
(2) THE FINDING WEBSITES PAGE OPENS FROM LOCAL STATE ALONE when that state
    shows a machine on a network with no name server it could use, and the
    banner says why, with the same socket layer raising.
(3) THE INSTRUMENT SEES A TOUCH: in the same run, a download started after
    the start-up check is recorded by the same layer, so an empty record in
    (1) is a reading and not a layer that sees nothing.
(4) THE DECISION ITSELF, over resolver states as `resolvectl` prints them
    (pure, no display).
(5) THE DOWNLOAD PATH STILL PROBES AND STILL EXPLAINS A FAILURE: the set-up
    card's worker asks the shared module about the model's download sources
    and, when a name does not resolve, opens the Finding Websites page and
    says why.

A machine without gtk4-broadwayd skips (1) to (3) and says so.
"""

import importlib.util
import json
import socket
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "assets" / "intergen-welcome" / "intergen-welcome.py"
DRIVER_LEG = Path(__file__).resolve().parent / "test_welcomer_after_the_driver_leg.py"

_spec = importlib.util.spec_from_file_location("welcome_startup_check", SCRIPT)
welcome = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(welcome)

# The headless display the driver-leg tests already use: gtk4-broadwayd on a
# unix socket inside a runtime directory of the run's own, with the person's
# display variables removed from the environment it hands on.
_dspec = importlib.util.spec_from_file_location("welcome_driver_leg_display",
                                                DRIVER_LEG)
_driver_leg = importlib.util.module_from_spec(_dspec)
_dspec.loader.exec_module(_driver_leg)
_Broadway = _driver_leg._Broadway


# The application, started for real. Every name-lookup and connect entry point
# of the socket module raises and records the call, tagged with the phase it
# came in: "start-up" until the script itself starts a download (what a click
# on the set-up card does), "download" after it. The machine-reading helpers of
# the other pages get the fixed answers the driver-leg tests give them, and the
# resolver state is the test's: this run is about the network, and those
# helpers would otherwise run commands against the machine the tests run on.
_APP = r'''
import importlib.util, json, os, socket, sys, threading, time
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

PHASE = ["start-up"]
TOUCHED = []


class TouchedTheNetwork(Exception):
    """What every name-lookup and connect entry point raises in this run."""


def _refuse(name):
    def refuse(*args, **kwargs):
        TOUCHED.append([PHASE[0], name, repr(args[-2:])[:160]])
        raise TouchedTheNetwork(name)
    return refuse


for _name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex",
              "gethostbyaddr", "getnameinfo", "create_connection"):
    setattr(socket, _name, _refuse("socket." + _name))
for _name in ("connect", "connect_ex", "sendto"):
    setattr(socket.socket, _name, _refuse("socket.socket." + _name))

spec = importlib.util.spec_from_file_location("w", os.environ["IGOS_WELCOMER_SRC"])
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)
w._gpu_detection_record = lambda *a, **k: None
w._package_is_installed = lambda *a, **k: False
w._intergen_is_set_up = lambda *a, **k: False
w._model_offer = lambda *a, **k: None
w._qwen_attribution = lambda *a, **k: None
STATE = json.loads(os.environ["IGOS_TEST_RESOLVER_STATE"])
w._resolver_state = lambda *a, **k: STATE
w.netdiag.has_default_route = lambda *a, **k: True
START_A_DOWNLOAD = os.environ.get("IGOS_TEST_START_A_DOWNLOAD") == "1"
OUTCOME = {}


def _others_alive():
    return [t.name for t in threading.enumerate()
            if t is not threading.main_thread() and t.is_alive()]


def _visible_labels(widget):
    found = []
    def walk(node):
        if isinstance(node, Gtk.Label) and node.is_visible() and node.get_text():
            found.append(node.get_text())
        child = node.get_first_child()
        while child is not None:
            walk(child)
            child = child.get_next_sibling()
    walk(widget)
    return found


def _finish(app):
    win = app.get_active_window()
    page = win.get_content().get_visible_page() if win is not None else None
    print("RESULT " + json.dumps({
        "activation_failed": app.activation_failed,
        "window": win is not None,
        "visible_page": page.get_title() if page is not None else None,
        "visible_labels": _visible_labels(page) if page is not None else [],
        "touched": TOUCHED,
        "download_outcome": OUTCOME,
        "threads_left": _others_alive(),
    }), flush=True)
    app.quit()


def _after_activate(app):
    began = time.monotonic()
    def wait_start_up():
        # The start-up check runs on a worker thread; wait for every thread
        # the activation started, and for the main loop to have run the idle
        # callback a finished check schedules.
        if _others_alive() and time.monotonic() - began < 20:
            return True
        if not START_A_DOWNLOAD:
            GLib.timeout_add(300, lambda: (_finish(app), False)[1])
            return False
        PHASE[0] = "download"
        # The worker calls on_done(ok, message) when the probe answers and
        # on_done(False) from its error path, which is the path a refused
        # lookup takes here.
        def on_done(ok, message=None):
            OUTCOME.update(ok=ok, message=message)
            return False
        w._launch_intergen_setup(lambda line: None, on_done)
        again = time.monotonic()
        def wait_download():
            if not OUTCOME and time.monotonic() - again < 20:
                return True
            _finish(app)
            return False
        GLib.timeout_add(100, wait_download)
        return False
    GLib.timeout_add(100, wait_start_up)


app = w.WelcomeApp()
app.connect_after("activate", _after_activate)
app.run([sys.argv[0]])
'''


def _entry(scope, ifname=None, default_route=False, servers=(), fallback=None):
    """One scope as the Welcomer's resolver reader returns it."""
    entry = {"scope": scope, "ifname": ifname, "default_route": default_route,
             "servers": [{"address": a, "name": None} for a in servers],
             "current": servers[0] if servers else None, "over_tls": "no"}
    if fallback is not None:
        entry["fallback"] = [{"address": a, "name": None} for a in fallback]
    return entry


# A machine on a network whose name server the network handed out.
WITH_A_NAME_SERVER = {
    "read": True, "error": None, "managed": False,
    "entries": [_entry("global", fallback=["1.1.1.1", "8.8.8.8"]),
                _entry("link", "eno2", True, ["192.0.2.1"])]}

# A machine on a network that handed out no name server, with none set on the
# machine and no fallback configured: nothing to send a lookup to.
WITH_NO_NAME_SERVER = {
    "read": True, "error": None, "managed": False,
    "entries": [_entry("global", fallback=[]),
                _entry("link", "eno2", True)]}


def _run_app(state, start_a_download=False):
    with _Broadway() as display:
        env = display.env()
        env["IGOS_TEST_RESOLVER_STATE"] = json.dumps(state)
        env["IGOS_WELCOMER_SRC"] = str(SCRIPT)
        if start_a_download:
            env["IGOS_TEST_START_A_DOWNLOAD"] = "1"
        run = subprocess.run([sys.executable, "-c", _APP], env=env,
                             capture_output=True, text=True, timeout=90)
    results = [json.loads(line[len("RESULT "):])
               for line in run.stdout.splitlines() if line.startswith("RESULT ")]
    return run, (results[0] if len(results) == 1 else None)


def _expected_headline(cause):
    words = getattr(welcome, "_cause_words", None)
    return words(cause)[0] if words is not None else None


class TheStartUpPathSendsNothing(unittest.TestCase):
    """(1) and (3): the real application, started, with the socket layer raising."""

    def _started(self, state, start_a_download=False):
        run, result = _run_app(state, start_a_download)
        self.assertEqual(run.returncode, 0, run.stderr[-4000:])
        self.assertIsNotNone(result, "the application printed no result:\n"
                             + run.stdout[-2000:] + run.stderr[-4000:])
        self.assertFalse(result["activation_failed"], run.stderr[-4000:])
        self.assertTrue(result["window"], "no window was shown")
        return run, result

    def test_starting_the_welcomer_looks_up_no_name_and_opens_no_socket(self):
        run, result = self._started(WITH_A_NAME_SERVER)
        start_up = [t for t in result["touched"] if t[0] == "start-up"]
        self.assertEqual(start_up, [],
                         "the start-up path asked for a name or opened a "
                         "connection before any download was started")
        self.assertEqual(result["visible_page"], "Welcome",
                         "a machine with a name server was sent to another page")

    def test_a_download_started_afterwards_is_seen_by_the_same_layer(self):
        run, result = self._started(WITH_A_NAME_SERVER, start_a_download=True)
        downloads = [t for t in result["touched"] if t[0] == "download"]
        self.assertTrue(downloads, "the layer recorded nothing for a started "
                        "download, so it cannot certify an empty start-up")
        self.assertEqual(downloads[0][1], "socket.getaddrinfo")
        self.assertIn("repo.intergenos.org", downloads[0][2])
        self.assertEqual(result["download_outcome"].get("ok"), False)


class TheFindingWebsitesPageOpensFromLocalState(unittest.TestCase):
    """(2): the page is put in front of the person from local state alone."""

    def test_no_name_server_in_local_state_opens_the_page_and_says_why(self):
        run, result = _run_app(WITH_NO_NAME_SERVER)
        self.assertEqual(run.returncode, 0, run.stderr[-4000:])
        self.assertIsNotNone(result, run.stdout[-2000:] + run.stderr[-4000:])
        self.assertEqual([t for t in result["touched"] if t[0] == "start-up"], [],
                         "the start-up path asked for a name or opened a "
                         "connection to find out what local state shows")
        self.assertEqual(result["visible_page"], "Finding Websites",
                         "local state showed no name server and the page "
                         "was not put in front of the person")
        headline = _expected_headline(getattr(welcome, "_NO_NAME_SERVER", None))
        self.assertIsNotNone(headline, "this tree has no words for the cause")
        self.assertIn(headline, result["visible_labels"])


def _resolvectl(*scopes):
    """A runner that answers `resolvectl status --json=short` with ``scopes``."""
    def run(argv, **kwargs):
        return SimpleNamespace(stdout=json.dumps(list(scopes)), returncode=0,
                               stderr="")
    return run


def _global(servers=(), fallback=None):
    scope = {"dnsOverTLS": "no", "dnssec": "allow-downgrade",
             "resolvConfMode": "stub",
             "servers": [{"addressString": a} for a in servers]}
    if fallback is not None:
        scope["fallbackServers"] = [{"addressString": a} for a in fallback]
    return scope


def _link(servers=(), default_route=True):
    return {"ifname": "eno2", "ifindex": 2, "defaultRoute": default_route,
            "dnsOverTLS": "no",
            "servers": [{"addressString": a} for a in servers]}


class TheDecisionReadsOnlyLocalState(unittest.TestCase):
    """(4): which local states put the page in front of the person."""

    def setUp(self):
        self.check = getattr(welcome, "_startup_name_server_cause", None)
        self.assertIsNotNone(self.check, "this tree has no start-up check "
                             "that answers from local state")
        refuse = mock.Mock(side_effect=AssertionError("the network was touched"))
        self.patches = [mock.patch.object(socket, name, refuse)
                        for name in ("getaddrinfo", "gethostbyname",
                                     "create_connection")]
        self.patches.append(mock.patch.object(socket.socket, "connect", refuse))
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in getattr(self, "patches", []):
            patch.stop()

    def _cause(self, *scopes, route=True, returncode=0):
        if returncode:
            def run(argv, **kwargs):
                return SimpleNamespace(stdout="", returncode=returncode,
                                       stderr="resolvectl: failed")
        else:
            run = _resolvectl(*scopes)
        state = welcome._resolver_state(run=run, dropin_exists=lambda: False)
        return self.check(state=state, route_check=lambda: route)

    def test_no_server_anywhere_and_no_fallback_on_a_network(self):
        self.assertEqual(self._cause(_global(fallback=[]), _link()),
                         welcome._NO_NAME_SERVER)

    def test_a_server_from_the_network_is_not_a_reason(self):
        self.assertIsNone(self._cause(_global(fallback=[]), _link(["192.0.2.1"])))

    def test_a_server_set_on_this_machine_is_not_a_reason(self):
        self.assertIsNone(self._cause(_global(["9.9.9.9"], fallback=[]), _link()))

    def test_a_fallback_server_is_not_a_reason(self):
        self.assertIsNone(self._cause(_global(fallback=["1.1.1.1"]), _link()))

    def test_a_fallback_list_the_resolver_does_not_report_is_not_a_reason(self):
        # No fallbackServers key at all says nothing about the fallback, and
        # a page about what the machine is doing does not guess.
        self.assertIsNone(self._cause(_global(), _link()))

    def test_off_a_network_is_not_a_reason(self):
        self.assertIsNone(self._cause(_global(fallback=[]), _link(), route=False))

    def test_an_unreadable_resolver_is_not_a_reason(self):
        self.assertIsNone(self._cause(returncode=1))

    def test_the_words_say_nothing_was_sent(self):
        headline, detail, why = welcome._cause_words(welcome._NO_NAME_SERVER)
        self.assertIn("no name server", headline)
        self.assertIn("nothing was sent", why)


class TheDownloadPathStillProbes(unittest.TestCase):
    """(5): the probe runs, and explains, when the person starts a download."""

    def _launch(self, cause):
        netdiag = welcome.netdiag
        calls = []

        def probe(hosts, **kwargs):
            calls.append(tuple(hosts))
            return netdiag.ProbeResult(reachable=False, cause=cause,
                                       resolved_any=cause == netdiag.NO_ROUTE,
                                       has_route=True)

        done = threading.Event()
        outcome = {}
        requested = []

        def on_done(ok, message=None):
            outcome.update(ok=ok, message=message)
            done.set()
            return False

        with mock.patch.object(netdiag, "probe_hosts", probe), \
                mock.patch.object(welcome.GLib, "idle_add",
                                  lambda fn, *args: fn(*args)), \
                mock.patch.object(welcome, "_request_dns_page",
                                  lambda c: requested.append(c)), \
                mock.patch.object(welcome.subprocess, "Popen",
                                  side_effect=AssertionError(
                                      "intergen setup was started")):
            welcome._launch_intergen_setup(lambda line: None, on_done)
            self.assertTrue(done.wait(10), "the set-up card never reported")
        return calls, outcome, requested

    def test_a_failed_name_lookup_opens_the_page_and_says_why(self):
        netdiag = welcome.netdiag
        calls, outcome, requested = self._launch(netdiag.NAME_RESOLUTION)
        self.assertEqual(calls, [tuple(netdiag.MODEL_SOURCE_HOSTS)])
        self.assertFalse(outcome["ok"])
        self.assertIn(netdiag.cause_headline(netdiag.NAME_RESOLUTION),
                      outcome["message"])
        self.assertIn(netdiag.cause_detail(netdiag.NAME_RESOLUTION),
                      outcome["message"])
        self.assertIn("The Finding Websites page has been opened for you.",
                      outcome["message"])
        self.assertEqual(requested, [netdiag.NAME_RESOLUTION])

    def test_an_unreachable_source_says_why_and_stays_on_the_card(self):
        netdiag = welcome.netdiag
        calls, outcome, requested = self._launch(netdiag.NO_ROUTE)
        self.assertEqual(calls, [tuple(netdiag.MODEL_SOURCE_HOSTS)])
        self.assertFalse(outcome["ok"])
        self.assertIn(netdiag.cause_headline(netdiag.NO_ROUTE),
                      outcome["message"])
        self.assertIn('Then click "Set up InterGen now" again.',
                      outcome["message"])
        self.assertEqual(requested, [])


if __name__ == "__main__":
    unittest.main()
