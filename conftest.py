"""Project-root pytest configuration: ensure project root is importable.

Several test files load InterGenOS scripts via importlib.util.spec_from_file_location
(because scripts/ has no __init__.py and many script filenames contain hyphens).
Those scripts often import project-internal packages like ``pkm.repo``, which
require the project root to be on ``sys.path``.

When test directories have inconsistent ``__init__.py`` presence (some packages,
some loose test files), pytest's automatic ``sys.path`` insertion can fail to
include the project root reliably during collection. Placing this conftest at
the project root ensures it runs before any test-file import and the project
root is always on sys.path.
"""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

# HOME and all four XDG bases are isolated before product imports.
#
# Redirecting only the XDG_* variables leaves a gap: several modules resolve
# their per-user paths through Path.home() DIRECTLY rather than through an
# XDG base — session_manager.SESSIONS_DIR, console.shell.HISTORY_FILE and
# mcp_client's pin directory all do — so a bare pytest run still reached the
# real home through those.
#
# The gap became a state-changing one when the daemon entry point started
# performing a one-time permission pass over the user's per-user trees at
# startup: three cases in intergen/tests/test_eval_consent.py drive
# dbus_daemon.main() to pin its argv contract, and main() runs that pass
# before the daemon is constructed — so a test run adjusted the modes of the
# invoking user's own conversation transcripts and fact database. Measured on
# 2026-08-24: three directories and six files under the real home changed
# during a suite run. The pass only ever removes group and other access, so
# nothing was lost or widened, but a test run must not touch the real home at
# all.
#
# Set here rather than per-test, for the same reason as the block above: it
# covers any FUTURE test that reaches a per-user path, which is the seam the
# defect actually lived in.
#
# ONE consumer legitimately needs the REAL home and is preserved explicitly:
# scripts/check-public-content.py loads its private pattern groups from
# ~/.config/intergenos/public-content-patterns and REFUSES fail-closed when it
# cannot read them, which is correct behaviour — a scan missing a whole tier
# that still reported PASS would be indistinguishable from a clean tree. Its
# own documented override is pointed at the real file BEFORE HOME moves, so the
# gate's tests keep exercising the real pattern set. Nothing else in the suite
# was found to read a real home-relative file: the redirect was measured across
# the full suite, and this was the only consumer it disturbed.
_REAL_PATTERNS = os.path.join(
    os.path.expanduser("~"), ".config", "intergenos", "public-content-patterns")
if "IGOS_PUBLIC_CONTENT_PATTERNS" not in os.environ and os.path.exists(_REAL_PATTERNS):
    os.environ["IGOS_PUBLIC_CONTENT_PATTERNS"] = _REAL_PATTERNS

# The push-time language gate is the SECOND consumer of that shape, added
# 2026-08-25: scripts/check-public-language.py loads its private term list from
# ~/.config/intergenos/public-language-denylist and refuses fail-closed without
# it, and its tests build wrapped-term fixtures FROM that list at run time so no
# term is ever written into this tree. Its documented override is pointed at the
# real file here, before HOME moves, for the same reason as the block above. A
# machine without the private file sets nothing, and the tests that need it skip
# with a reason that names the path — a test may not depend on a person
# exporting a variable by hand.
_REAL_DENYLIST = os.path.join(
    os.path.expanduser("~"), ".config", "intergenos", "public-language-denylist")
if "IGOS_PUBLIC_LANGUAGE_DENYLIST" not in os.environ and os.path.exists(_REAL_DENYLIST):
    os.environ["IGOS_PUBLIC_LANGUAGE_DENYLIST"] = _REAL_DENYLIST

# NO TEST PROCESS MAY REACH AN AUTHENTICATION PROMPT. THIS IS THE MECHANISM.
#
# A privileged dispatch escalates through pkexec, pkexec asks PolicyKit, and
# PolicyKit raises an interactive authentication dialog on the desktop of
# whoever is at the machine. Measured 2026-09-16: a cell answered a consent gate
# with "allow", the dispatch escalated, and a person sitting at that machine was
# shown a password dialog for something they had not done. Nobody reads a test
# runner's terminal, an unattended run has nobody to answer, and a test that
# blocks on a person is not a test.
#
# Every cell that touches the gate is expected to stub the dispatcher as well —
# that remains the local discipline. This is the floor UNDER that discipline: it
# is set once, before any intergen import, for every process the suite runs in,
# so a cell written later that forgets the stub still cannot reach a prompt. The
# daemon refuses the escalating class outright under this value
# (tool_registry.privileged_escalation_posture).
#
# A cell that genuinely needs the escalating branch takes the posture back
# EXPLICITLY, in its own code, with the dispatcher stubbed — which is a visible,
# reviewable act rather than a silent default.
os.environ["INTERGEN_PRIVILEGED_ESCALATION"] = "refuse"

# The book a machine has installed adds a source line of its own to an answer,
# so a case would pass or fail by what that machine has. No case reads the
# installed book: this folder stands and holds no page list. A case that wants
# a book names its own folder.
os.environ["INTERGEN_WIKI_DIR"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "intergen", "tests")

_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# The same preamble is available to probes run outside pytest. The pattern
# overrides above are captured before it moves HOME, and it runs before every
# product import below and every test-module import in the configured roots.
from intergen.tests import state_isolation as _state_isolation  # noqa: E402

# NO CASE REACHES AN INSTALLED SERVICE THROUGH THE SESSION BUS. THIS IS THE
# MECHANISM.
#
# A case that connects to the session bus, or starts a program that does,
# reached the bus the process running the suite was handed: on a desktop the
# account's own, whose service directories hold the installed assistant's
# activation file, so a call to the assistant's name was answered by the
# installed daemon, or started it, on the account's real home. Measured
# 2026-11-17 by a syscall trace of the suite's processes, case by case: the
# CLI's status and tier calls in intergen/tests/test_integration.py reached it
# from a child. The run
# gets ONE private bus here, after the private bases above and before any
# product import, on a configuration that can activate nothing and with this
# run's private HOME and XDG bases, and every case and every program a case
# starts inherits its address. The display is closed the same way: DISPLAY is
# removed and WAYLAND_DISPLAY names a path that does not exist, since an unset
# WAYLAND_DISPLAY still reaches the person's display by the library's default
# name (measured the same day), and GTK draws on a broadway display of the
# run's own. The refusal when no bus can be started, the
# per-case check and the installed tier's exception are in
# intergen/tests/private_session_bus.py.
from intergen.tests import private_session_bus as _private_session_bus  # noqa: E402

_private_session_bus.establish()

# Pre-import pkm so that scripts loaded via importlib.util.spec_from_file_location
# (e.g., tests/repo-publish/test_generate_repodb.py loading scripts/generate-repodb.py)
# find pkm.repo in sys.modules even when pytest's collection ordering interferes
# with their module-level `from pkm.repo import ...`. Pre-loading here is cheap
# (~25ms one-time cost) and removes a class of "depends-on-collection-order" failures.
try:
    import pkm.repo  # noqa: F401
except ImportError:
    # If pkm itself can't import (e.g., missing dependency), let the test that
    # actually needs it surface the real error rather than swallowing it here.
    pass

# PI-234: point pkm's pre-transaction handler directory at an EMPTY throwaway
# dir for the whole run.
#
# pkm's mutating commands (cmd_install / cmd_upgrade / cmd_remove) call
# pretxn.run_pre_transaction_hook, which defaults to the live drop-in directory
# /usr/lib/pkm/pre-transaction.d. On an installed InterGenOS machine that
# directory holds the backup engine's restore-point handler, so any test that
# drives one of those commands executed the RUNNING system's handler against
# the RUNNING engine: a real privileged, state-changing action taken by a test
# run, and the path that raises interactive authentication on a desktop
# session. Measured on an installed system: seven tests across
# tests/pkm/test_upgrade_ordering.py, tests/pkm/test_upgrade_rehash_threading.py
# and tests/pkm/test_available_updates_refresh.py spawned the live handler, and
# one of them blocked on the engine socket for minutes.
#
# The isolation is set here rather than per-test so it covers any FUTURE test
# that drives a mutating command — the defect was the seam, not those seven
# tests. It redirects only the directory the hook reads; the hook logic itself
# is still exercised, by tests that pass their own handler_dir.
_PRETXN_TMP = tempfile.mkdtemp(prefix="igos-pytest-pretxn-")
atexit.register(lambda: shutil.rmtree(_PRETXN_TMP, ignore_errors=True))
try:
    import pkm.pretxn as _pkm_pretxn

    _pkm_pretxn.PRETXN_HANDLER_DIR = Path(_PRETXN_TMP)
except ImportError:
    # Same reasoning as the pkm.repo pre-import above: surface the real error
    # at the test that needs the module, not here.
    pass

# Point model_choice.detect_driver_state's DEFAULT sysfs root at an EMPTY
# throwaway dir for the whole run, so no test reads the GPU hardware of the
# machine it happens to be running on.
#
# THE DEFECT THIS CLOSES. `setup.run_setup` and `dbus_daemon` both call
# `model_choice.build_offer(...)` without a `driver_state`, and build_offer then
# falls back to `detect_driver_state()`, which walks the real /sys/class/drm.
# On a machine whose NVIDIA card is bound to the open-source driver that raises
# the driver advisory, and `_choose_tier` then asks one more question than a
# scripted test supplies — four tests in test_setup_model_pick.py died with
# StopIteration on exactly one development machine and passed on every other. That
# specific file now pins the probe itself; this block is what stops the NEXT
# test from inheriting the same trap, which is the seam the defect actually
# lived in.
#
# WHY THE DEFAULT AND NOT A MOCK. Only the default argument moves. The real
# parsing code still runs, against an empty directory, and returns the
# no-NVIDIA state — so tests that exercise the parser by passing their OWN
# drm_root (intergen/tests/test_model_choice.py does this six times) are
# completely unaffected and keep testing the real thing. Mocking the function
# would have broken them and would have tested less.
#
# The mismatch check is deliberately FATAL. If the signature ever changes, a
# silent no-op here would put the whole suite back to reading host hardware
# while still looking isolated, and that is the failure mode this exists to
# prevent — a loud collection error is the safe direction to fail.
_DRM_TMP = tempfile.mkdtemp(prefix="igos-pytest-drm-empty-")
atexit.register(lambda: shutil.rmtree(_DRM_TMP, ignore_errors=True))
try:
    import inspect as _inspect

    from intergen import model_choice as _model_choice

    _drm_params = list(_inspect.signature(
        _model_choice.detect_driver_state).parameters)
    if _drm_params != ["drm_root"]:
        raise RuntimeError(
            "conftest: intergen.model_choice.detect_driver_state's signature "
            f"changed (parameters are {_drm_params!r}, expected ['drm_root']). "
            "The test suite pins this function's DEFAULT sysfs root so tests "
            "never read the host's real GPU; that pin no longer applies "
            "cleanly. Update this block deliberately rather than letting the "
            "suite silently start reading host hardware again."
        )
    _model_choice.detect_driver_state.__defaults__ = (_DRM_TMP,)
except ImportError:
    # Same reasoning as the two blocks above: if intergen itself cannot import,
    # let the test that needs it surface the real error.
    pass


def pytest_report_header(config):
    """Which session bus and display this run's cases were handed."""
    return _private_session_bus.header()


def pytest_sessionstart(session):
    """The floor's proof at entry, a line each, at the head of the run's log:
    the runtime directory private, and the person's session bus, user manager
    and display refused by their well-known paths."""
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None:
        for line in _private_session_bus.entry_proof_lines():
            reporter.write_line(line)


def pytest_terminal_summary(terminalreporter):
    """The same line at the end of every run, header or not: a run's log says
    what environment it handed on."""
    terminalreporter.write_line(_private_session_bus.header())


def pytest_runtest_setup(item):
    """A case whose module loads GTK fails by name, before anything of it is set
    up, when the run has no display of its own to give it (see the floor above)."""
    why = _private_session_bus.display_refusal(item.nodeid, getattr(item, "module", None) or object())
    if why is not None:
        pytest.fail(why, pytrace=False)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    """No case runs on the bus the run was handed or the account's own, and a
    case marked reaches_the_session_bus fails by name when the run has no
    private bus. Checked after every fixture, before the case body."""
    _private_session_bus.check_case(
        item.nodeid,
        item.get_closest_marker(_private_session_bus.MARKER) is not None)
    return (yield)
