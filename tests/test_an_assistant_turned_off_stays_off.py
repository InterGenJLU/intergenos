#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An assistant the person turned off stays off.

The Enable InterGen AI application turned the assistant off with
``systemctl --user disable --now intergen.service`` and printed that command as
the way to turn it off. A disable leaves the unit's D-Bus activation open: the
assistant ships an activation file (SystemdService=intergen.service), and two
status reads called its name with no flags, so a call started the unit again:
the panel extension's readiness poll (at start and every 20 seconds) and the
Welcomer's engine probe while its InterGen page is open.

The off now holds:

- the toggle's OFF masks the unit (``systemctl --user mask``, read back, then
  a stop it does not wait for), which
  closes every start of it, its activation and the installer's global
  enablement among them; its ON unmasks before it enables or hands over to
  setup, and says so when the unmask fails; its status read reads a masked
  unit as off;
- the two status reads pass NO_AUTO_START (Gio.DBusCallFlags' own flag), so
  a read never starts what it reads;
- the game launch monitor's pause and resume calls pass NO_AUTO_START too.
  They named DO_NOT_AUTO_START, which is Gio.DBusProxyFlags' flag and not a
  member of Gio.DBusCallFlags: GJS reads it as undefined and passes it as 0,
  a plain call, so every game launch asked the bus to start the assistant.

The toggle runs with its systemctl calls recorded (nothing reaches a manager).
The status reads and the monitor's call run against a private bus this test
starts in its own directory, whose one activation file, the shipped file's
Name and SystemdService with a stand-in Exec, records that it was started: the
Welcomer's own probe is called on it, and so are calls with the flags the
panel's and the monitor's sources pass, each name resolved against Gio (a name
that is not a member counts as 0, as GJS passes it). A plain call on the same
bus starts the stand-in: the instrument is shown to see a start before it is
trusted to see none.
"""
import importlib.util
import io
import os
import re
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gio, GLib  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
TOGGLE = REPO_ROOT / "packages/desktop/intergen-toggle/assets/intergen-toggle.py"
WELCOME = REPO_ROOT / "assets/intergen-welcome/intergen-welcome.py"
PANEL = REPO_ROOT / "intergen/panel/extension/extension.js"
LAUNCH_MONITOR = (REPO_ROOT / "assets/intergenos-launch-monitor"
                  / "intergenos-launch-monitor@intergenos.org/extension.js")
BUS_NAME = "com.intergenos.InterGen"
BUS_PATH = "/com/intergenos/InterGen"
UNIT = "intergen.service"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


toggle = _load("intergen_toggle_off", TOGGLE)
welcome = _load("intergen_welcome_off", WELCOME)


class _Switch:
    def __init__(self, active):
        self._active = active

    def get_active(self):
        return self._active


class _Window:
    """What the toggle's handler reads of its window."""

    def __init__(self):
        self.errors = []

    def _show_error(self, message):
        self.errors.append(message)

    def _refresh_status_once(self):
        return False


class TheTogglesOffHolds(unittest.TestCase):

    def toggled(self, active, *, model, fail=()):
        """The toggle's switch moved to ``active``: the systemctl calls it
        made, the calls made before setup was handed the terminal (None when
        it was not), and the errors it showed. A call whose verb is in
        ``fail`` answers rc 1."""
        calls = []
        handed = []

        def systemctl_user(*args):
            calls.append(args)
            if args[0] in fail:
                return (1, "", f"{args[0]} refused for this test")
            return (1, "masked\n", "") if args[0] == "is-enabled" else (0, "", "")

        def spawn():
            handed.append(list(calls))
            return True

        window = _Window()
        with mock.patch.object(toggle, "systemctl_user", systemctl_user), \
                mock.patch.object(toggle, "model_present", lambda: model), \
                mock.patch.object(toggle, "spawn_setup_in_terminal", spawn), \
                mock.patch.object(toggle.GLib, "timeout_add_seconds", lambda *a, **k: 0):
            toggle.IntergenToggleApp._on_toggled(window, _Switch(active), None)
        return calls, (handed[0] if handed else None), window.errors

    def test_the_off_masks_the_unit_and_stops_it(self):
        calls, _handed, errors = self.toggled(False, model=True)
        self.assertEqual(calls, [("mask", UNIT), ("is-enabled", UNIT), ("stop", "--no-block", UNIT)])
        self.assertEqual(errors, [])

    def test_an_on_unmasks_before_it_enables(self):
        calls, _handed, errors = self.toggled(True, model=True)
        self.assertEqual(calls, [("unmask", UNIT), ("enable", "--now", UNIT)])
        self.assertEqual(errors, [])

    def test_an_on_with_no_model_unmasks_and_enables_before_setup_is_handed_the_unit(self):
        # Setup restarts the unit when the model lands and enables nothing
        # (intergen/setup.py), so the ON enables it first: the on holds past
        # the session.
        calls, handed, errors = self.toggled(True, model=False)
        self.assertEqual(calls, [("unmask", UNIT), ("enable", UNIT)])
        self.assertEqual(handed, [("unmask", UNIT), ("enable", UNIT)],
                         "setup was handed a unit still masked or not enabled")
        self.assertEqual(errors, [])

    def test_an_unmask_that_fails_is_told_and_nothing_is_enabled(self):
        calls, handed, errors = self.toggled(True, model=True, fail=("unmask",))
        self.assertEqual(calls, [("unmask", UNIT)])
        self.assertIsNone(handed)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("unmask", errors[0])

    def test_a_masked_unit_reads_as_off(self):
        answers = {"is-enabled": ("masked", 1), "is-active": ("inactive", 3)}

        def run(argv, **_kwargs):
            out, rc = answers[argv[2]]
            return subprocess.CompletedProcess(argv, rc, stdout=out + "\n", stderr="")

        with mock.patch.object(toggle.subprocess, "run", run):
            self.assertEqual(toggle.service_status(), ("disabled", False))


class _SlowStopManager:
    """subprocess.run for the toggle's systemctl calls, against a manager whose
    stop outlasts the toggle's wait: a daemon stopped while it loads its model
    took 24 s and 33 s to stop in a real firing. The mask's unit-file change is
    made at once, as systemd makes it; a call that waits for the stop job (mask
    --now, a plain stop) runs into the caller's timeout; a --no-block stop
    queues the job and returns."""

    def __init__(self, *, mask_rc=0, mask_takes=True):
        self.mask_rc, self.mask_takes = mask_rc, mask_takes
        self.masked = self.stop_queued = False
        self.calls = []

    def run(self, argv, timeout=None, **_kwargs):
        args = tuple(argv[2:])
        self.calls.append(args)
        if args[0] == "mask":
            if self.mask_rc:
                return subprocess.CompletedProcess(argv, self.mask_rc, "", "mask refused for this test")
            self.masked = self.mask_takes
            if "--now" in args:
                raise subprocess.TimeoutExpired(argv, timeout)
            return subprocess.CompletedProcess(argv, 0, "", "")
        if args == ("is-enabled", UNIT):
            word = "masked" if self.masked else "enabled"
            return subprocess.CompletedProcess(argv, 1 if self.masked else 0, word + "\n", "")
        if args[0] == "stop":
            if "--no-block" not in args:
                raise subprocess.TimeoutExpired(argv, timeout)
            self.stop_queued = True
            return subprocess.CompletedProcess(argv, 0, "", "")
        raise AssertionError(f"not modelled by the stand-in manager: {argv}")


class TheTogglesOffNeverReadsAsAFailure(unittest.TestCase):
    """An OFF that took effect never reads as a failure: the toggle applies the
    mask and reads it back, which is instant, and queues the stop without
    waiting for it; the error path names only a mask that failed."""

    def off(self, manager):
        window = _Window()
        with mock.patch.object(toggle.subprocess, "run", manager.run), \
                mock.patch.object(toggle.GLib, "timeout_add_seconds", lambda *a, **k: 0):
            toggle.IntergenToggleApp._on_toggled(window, _Switch(False), None)
        return window.errors

    def test_the_stand_in_s_waiting_stop_runs_into_the_toggle_s_wait(self):
        # The instrument: through the toggle's own helper, a waiting stop
        # answers as the real firing did (-1, timed out after 15 seconds).
        manager = _SlowStopManager()
        with mock.patch.object(toggle.subprocess, "run", manager.run):
            rc, _out, err = toggle.systemctl_user("mask", "--now", UNIT)
        self.assertEqual(rc, -1)
        self.assertIn("timed out after 15 seconds", err)
        self.assertTrue(manager.masked)

    def test_an_off_whose_stop_outlasts_the_wait_reads_as_done(self):
        manager = _SlowStopManager()
        errors = self.off(manager)
        self.assertEqual(errors, [])
        self.assertTrue(manager.masked)
        self.assertTrue(manager.stop_queued, manager.calls)

    def test_a_mask_that_fails_is_told_as_the_mask_and_nothing_is_stopped(self):
        manager = _SlowStopManager(mask_rc=1)
        errors = self.off(manager)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("mask", errors[0])
        self.assertFalse(manager.stop_queued)

    def test_a_mask_that_does_not_read_back_is_told_as_the_mask(self):
        manager = _SlowStopManager(mask_takes=False)
        errors = self.off(manager)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("mask", errors[0])
        self.assertFalse(manager.stop_queued)


class _Setup:
    """The setup process the Welcomer's button runs: one line, then its exit."""

    def __init__(self, *_args, **_kwargs):
        self.stdout = iter(["InterGen is ready\n"])
        self.returncode = 0

    def wait(self):
        return self.returncode


class _NowThread:
    """A thread whose work runs at its start, so the worker's calls are read
    in order."""

    def __init__(self, target=None, **_kwargs):
        self._target = target

    def start(self):
        self._target()


class TheWelcomersSetupTurnsTheAssistantOn(unittest.TestCase):

    def setup_ran(self, fail=()):
        """The Welcomer's setup button, its setup succeeding: the systemctl
        calls it then made, and what it reported done. A call whose verb is
        in ``fail`` answers rc 1."""
        calls, done = [], []

        def run(argv, **_kwargs):
            calls.append(tuple(argv[2:]))
            rc = 1 if argv[2] in fail else 0
            return subprocess.CompletedProcess(
                argv, rc, stdout="", stderr=f"{argv[2]} refused for this test" if rc else "")

        probe = type("Probe", (), {"reachable": True, "cause": None})()
        with mock.patch.object(welcome, "_probe_download_sources", lambda *a, **k: probe), \
                mock.patch.object(welcome, "_intergen_setup_argv", lambda *a, **k: ["intergen", "setup"]), \
                mock.patch.object(welcome.subprocess, "Popen", _Setup), \
                mock.patch.object(welcome.subprocess, "run", run), \
                mock.patch.object(welcome.GLib, "idle_add", lambda fn, *args: fn(*args)), \
                mock.patch("threading.Thread", _NowThread):
            welcome._launch_intergen_setup(lambda _line: None,
                                           lambda ok, *reason: done.append((ok,) + reason))
        return calls, done

    def test_a_setup_that_succeeds_unmasks_before_it_enables(self):
        calls, done = self.setup_ran()
        self.assertEqual(calls, [("unmask", "intergen"), ("enable", "--now", "intergen")])
        self.assertEqual(done, [(True,)])

    def test_an_unmask_that_fails_is_told_and_nothing_is_enabled(self):
        calls, done = self.setup_ran(fail=("unmask",))
        self.assertEqual(calls, [("unmask", "intergen")])
        self.assertEqual(len(done), 1, done)
        self.assertFalse(done[0][0])
        self.assertIn("unmask", " ".join(str(part) for part in done[0][1:]))


def _code_only(js):
    """``js`` without its comments, so a flag named in prose is not read as
    the flag a call passes."""
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    return "\n".join(line.split("//", 1)[0] for line in js.splitlines())


def _panel_status_flags():
    """The Gio.DBusCallFlags the panel's readiness read (_checkReady) passes."""
    code = _code_only(PANEL.read_text(encoding="utf-8"))
    body = code.split("\n  _checkReady() {", 1)[1].split("\n  }\n", 1)[0]
    return set(re.findall(r"Gio\.DBusCallFlags\.(\w+)", body))


def _launch_monitor_call_flags():
    """The Gio.DBusCallFlags the game launch monitor's daemon call
    (_callDaemon, its pause and its resume) passes."""
    code = _code_only(LAUNCH_MONITOR.read_text(encoding="utf-8"))
    body = code.split("\n    _callDaemon(", 1)[1].split("\n    }\n", 1)[0]
    return set(re.findall(r"Gio\.DBusCallFlags\.(\w+)", body))


def _as_gjs_passes(names):
    """The flags value GJS passes for ``names``: a name that is not a member
    of Gio.DBusCallFlags reads as undefined there, which a flags argument
    takes as 0 (fired on a private bus: a call with it starts the unit)."""
    flags = Gio.DBusCallFlags.NONE
    for name in names:
        flags |= getattr(Gio.DBusCallFlags, name, Gio.DBusCallFlags.NONE)
    return flags


class _ActivatingBus:
    """A private bus started in a directory of its own, whose one activation
    file names the assistant's bus with a stand-in Exec that records each
    start in a file and exits without claiming the name."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="off-bus-")
        services = os.path.join(self.dir, "services")
        os.mkdir(services)
        self.started = os.path.join(self.dir, "started")
        with open(os.path.join(services, f"{BUS_NAME}.service"), "w", encoding="utf-8") as fh:
            fh.write("[D-BUS Service]\n"
                     f"Name={BUS_NAME}\n"
                     f"Exec=/usr/bin/touch {self.started}\n"
                     f"SystemdService={UNIT}\n")
        config = os.path.join(self.dir, "bus.conf")
        with open(config, "w", encoding="utf-8") as fh:
            fh.write('<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"\n'
                     ' "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">\n'
                     "<busconfig>\n  <type>session</type>\n"
                     f"  <listen>unix:path={self.dir}/bus</listen>\n"
                     f"  <servicedir>{services}</servicedir>\n"
                     '  <policy context="default">\n'
                     '    <allow send_destination="*" eavesdrop="true"/>\n'
                     '    <allow eavesdrop="true"/>\n    <allow own="*"/>\n'
                     "  </policy>\n</busconfig>\n")
        self.daemon = subprocess.Popen(
            ["dbus-daemon", f"--config-file={config}", "--nofork", "--print-address=1"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        address = self.daemon.stdout.readline().strip()
        if not address:
            self.close()
            raise RuntimeError("the private bus printed no address")
        self.connection = Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
            | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)

    def status(self, flags):
        """A Status call to the assistant's name with ``flags``: its error, or
        None when it answered."""
        try:
            self.connection.call_sync(BUS_NAME, BUS_PATH, BUS_NAME, "Status", None,
                                      GLib.VariantType("(s)"), flags, 5000, None)
        except GLib.Error as exc:
            return exc
        return None

    def was_started(self):
        return os.path.exists(self.started)

    def close(self):
        connection = getattr(self, "connection", None)
        if connection is not None:
            connection.close_sync(None)
        self.daemon.terminate()
        self.daemon.communicate(timeout=10)


class AStatusReadStartsNothing(unittest.TestCase):

    def setUp(self):
        self.bus = _ActivatingBus()
        self.addCleanup(self.bus.close)

    def test_a_plain_call_starts_the_stand_in(self):
        # The instrument sees a start: the activation file is live.
        self.bus.status(Gio.DBusCallFlags.NONE)
        self.assertTrue(self.bus.was_started(), "the bus never ran the stand-in")

    def test_the_panels_readiness_read_starts_nothing(self):
        names = _panel_status_flags()
        failed = self.bus.status(_as_gjs_passes(names))
        self.assertFalse(self.bus.was_started(),
                         f"the panel's read, with {sorted(names)}, started the assistant")
        self.assertIsNotNone(failed)
        missing = sorted(n for n in names if not hasattr(Gio.DBusCallFlags, n))
        self.assertEqual(missing, [], "not members of Gio.DBusCallFlags (GJS passes them as 0)")
        self.assertEqual(names, {"NO_AUTO_START"},
                         f"the panel's Status call passes {names or 'no'} flags")

    def test_the_launch_monitors_game_call_starts_nothing(self):
        names = _launch_monitor_call_flags()
        failed = self.bus.status(_as_gjs_passes(names))
        self.assertFalse(self.bus.was_started(),
                         f"the launch monitor's call, with {sorted(names)}, started the assistant")
        self.assertIsNotNone(failed)
        missing = sorted(n for n in names if not hasattr(Gio.DBusCallFlags, n))
        self.assertEqual(missing, [], "not members of Gio.DBusCallFlags (GJS passes them as 0)")
        self.assertEqual(names, {"NO_AUTO_START"},
                         f"the launch monitor's call passes {names or 'no'} flags")

    def test_the_welcomers_probe_starts_nothing_and_reads_down(self):
        with mock.patch.object(welcome.Gio, "bus_get_sync", lambda *a, **k: self.bus.connection):
            state = welcome._intergen_engine_state_blocking()
        self.assertFalse(self.bus.was_started(), "the Welcomer's probe started the assistant")
        self.assertEqual(state, "down")


class SetupTurnsTheAssistantOn(unittest.TestCase):
    """``intergen setup`` ends by turning the assistant on: it unmasks the unit
    (an OFF masks it, and a masked unit refuses a restart), enables it, then
    restarts it so it loads the model, each step as the invoking user and in
    that order; a step that fails is told and nothing after it runs."""

    def turn_on(self, fail=()):
        from intergen import setup
        calls = []

        def run(cmd, **kwargs):
            calls.append(tuple(cmd[2:]))
            return subprocess.CompletedProcess(cmd, 1 if cmd[2] in fail else 0)

        out = io.StringIO()
        user = (Path(tempfile.gettempdir()), os.getuid(), os.getgid())
        with mock.patch.object(setup, "_invoking_user", lambda: user), \
                mock.patch.object(setup, "subprocess",
                                  SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired)), \
                redirect_stdout(out):
            ok = setup._restart_user_daemon()
        return ok, calls, out.getvalue()

    def test_setup_unmasks_and_enables_before_it_restarts(self):
        ok, calls, _out = self.turn_on()
        self.assertTrue(ok)
        self.assertEqual(calls, [("unmask", "intergen"), ("enable", "intergen"),
                                 ("restart", "intergen")])

    def test_a_step_that_fails_is_told_and_nothing_after_it_runs(self):
        ok, calls, out = self.turn_on(fail=("unmask",))
        self.assertFalse(ok)
        self.assertEqual(calls, [("unmask", "intergen")])
        self.assertIn("systemctl --user unmask intergen", out)

    def test_under_root_each_step_drops_root_s_groups_with_its_ids(self):
        # Run as root for another person (pkexec or sudo), each step runs as
        # that person's uid and gid with no supplementary group: a child given
        # only user= and group= keeps root's groups.
        from intergen import setup
        calls = []

        def run(cmd, **kwargs):
            calls.append((tuple(cmd[2:]), kwargs.get("user"), kwargs.get("group"),
                          kwargs.get("extra_groups", "not passed")))
            return subprocess.CompletedProcess(cmd, 0)

        user = (Path(tempfile.gettempdir()), 4242, 4343)
        with mock.patch.object(setup, "_invoking_user", lambda: user), \
                mock.patch.object(setup.os, "geteuid", lambda: 0), \
                mock.patch.object(setup, "subprocess",
                                  SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired)), \
                redirect_stdout(io.StringIO()):
            ok = setup._restart_user_daemon()
        self.assertTrue(ok)
        self.assertEqual(calls, [((verb, "intergen"), 4242, 4343, [])
                                 for verb in ("unmask", "enable", "restart")])


# Every command in the tree that runs `intergen setup`, by the file it is in and
# the call as written. Setup turns the assistant on, so each must be a person's
# own act; the one automatic read returns before the turn-on.
SETUP_CALLERS = {
    ("assets/intergen-welcome/intergen-welcome.py", "['intergen', 'setup', '--show-offer']"):
        "automatic, on the Welcomer's AI page: --show-offer returns before run_setup",
    ("assets/intergen-welcome/intergen-welcome.py", "['intergen', 'setup', '--yes']"):
        "the person's click on Set up InterGen now (_on_setup_clicked)",
    ("packages/desktop/intergen-toggle/assets/intergen-toggle.py",
     "['gnome-terminal', '--', 'intergen', 'setup']"):
        "the person's ON in Enable InterGen AI, with no model yet",
    ("intergen/cli.py", "run_setup("): "intergen setup, typed by the person",
    ("intergen/setup.py", "run_setup("): "python3 -m intergen.setup, typed by the person",
}
_SKIP_DIRS = {".git", "tests", "docs", "__pycache__", "node_modules"}
_ARGV = re.compile(r"\[[^\]\n]*['\"](?:/usr/bin/)?intergen['\"]\s*,\s*['\"]setup['\"][^\]\n]*\]")
_CALL = re.compile(r"(?m)^[^#\n]*?(?<!def )\b(?P<call>run_setup|setup\.main)\(")
# A shell line that runs it, not one that only prints its name.
_LINE = re.compile(r"(?m)^(?!\s*(?:echo|printf)\b)[^#\n]*\bintergen setup\b")


def _setup_callers():
    found = set()
    for top, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for name in files:
            path = os.path.join(top, name)
            rel = os.path.relpath(path, REPO_ROOT)
            if name.endswith((".md", ".txt", ".json", ".jsonl", ".1")) or os.path.islink(path):
                continue
            try:
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            except (UnicodeDecodeError, OSError):
                continue
            for m in _ARGV.finditer(text):
                found.add((rel, re.sub(r"\s+", " ", m.group(0).replace('"', "'"))))
            if name.endswith(".py") or text.startswith("#!/usr/bin/env python") or \
                    text.startswith("#!/usr/bin/python"):
                for m in _CALL.finditer(text):
                    found.add((rel, m.group("call") + "("))
            elif name.endswith((".sh", ".service", ".desktop", ".timer", ".path")) or \
                    text.startswith("#!/bin/sh") or text.startswith("#!/bin/bash"):
                for m in _LINE.finditer(text):
                    found.add((rel, m.group(0).strip()))
    return found


class EveryCallerOfSetupIsAPersonsAct(unittest.TestCase):
    """A caller this table does not name fails here until it is read: an
    automatic caller must not reach setup's turn-on, which would undo the
    person's OFF."""

    def test_the_callers_of_setup_are_the_ones_read(self):
        self.assertEqual(_setup_callers(), set(SETUP_CALLERS))


if __name__ == "__main__":
    unittest.main()
