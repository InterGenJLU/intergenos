# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Each of the suite's refusals is pytest's own failure outcome.

A refusal is deliberately no Exception, so a product's broad handler cannot
turn it into an ordinary result. Raised as a bare BaseException in a unittest
class's setUpClass, though, pytest named the first case of the class only and
reported every later case with an AssertionError of its own (measured
2026-11-17 for the private bus's refusal). As pytest's failure outcome it is
kept and re-raised for each case, so every case it stops is named with its
reason. The private bus's refusal was made one (private_session_bus.py); the
same holds here for the state preamble's and the three in conftest.py, and a
child run shows the difference with the state preamble's own refusal.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import textwrap
from xml.etree import ElementTree

import pytest

from intergen.tests import state_isolation

_TREE = Path(__file__).resolve().parents[2]

# The three in this directory's conftest, read from the module pytest loaded:
# the run imports conftests by path (--import-mode=importlib), so importing it
# again by name would run its module code a second time.
IN_CONFTEST = ("ModelServerReachedInAUnitTest", "ALaunchReadAsNotStartedInACaseThatDoesNotSaySo",
               "AStandInStartedAProgramWithAHomeOutsideTheScratchRoot")


def _loaded_conftest(config):
    path = str(Path(__file__).with_name("conftest.py"))
    for plugin in config.pluginmanager.get_plugins():
        if getattr(plugin, "__file__", None) == path:
            return plugin
    pytest.fail(f"{path} is not loaded in this run")


@pytest.mark.parametrize("name", ("StateIsolationError",) + IN_CONFTEST)
def test_each_refusal_is_a_failure_pytest_names_and_no_exception(name, request):
    module = state_isolation if name == "StateIsolationError" else _loaded_conftest(request.config)
    refusal = getattr(module, name)
    assert issubclass(refusal, pytest.fail.Exception), refusal.__mro__
    assert not issubclass(refusal, Exception), refusal.__mro__
    assert str(refusal("a reason")) == "a reason"


_HELD = '''
import importlib.util, os, unittest
spec = importlib.util.spec_from_file_location(
    "state_isolation_under_test", os.path.join(os.environ["IGOS_TREE"], "intergen/tests/state_isolation.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Held(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raise module.StateIsolationError("the reason the class's setup gave")

    def test_one(self):
        pass

    def test_two(self):
        pass

    def test_three(self):
        pass
'''


def test_a_refusal_in_a_class_setup_names_every_case_it_stops(tmp_path):
    # A child pytest of the module above alone: no conftest of this tree
    # applies to it (its root is tmp_path), and state_isolation is loaded from
    # its file, so the refusal it raises is the one this tree ships.
    (tmp_path / "test_held.py").write_text(textwrap.dedent(_HELD))
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    junit = tmp_path / "report.xml"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={junit}",
         f"--rootdir={tmp_path}", "-c", str(tmp_path / "pytest.ini"), str(tmp_path / "test_held.py")],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "IGOS_TREE": str(_TREE)})
    assert done.returncode != 0 and junit.is_file(), done.stdout + done.stderr
    said = {}
    for case in ElementTree.parse(junit).getroot().iter("testcase"):
        outcome = case.find("error") if case.find("error") is not None else case.find("failure")
        said[case.get("name")] = "" if outcome is None else (outcome.get("message") or "") + (outcome.text or "")
    assert sorted(said) == ["test_one", "test_three", "test_two"], said
    for case, words in sorted(said.items()):
        assert "the reason the class's setup gave" in words and "AssertionError" not in words, (case, words)
