# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A case's environment is judged after its fixtures and before its body.

The child cases never write through a product writer. Their only possible write
is a marker in the parent case's temporary directory, so a missing guard is
observable without touching the account's state.
"""

from __future__ import annotations

import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys

import pytest


def _case(tmp_path, variable=None):
    directory = tmp_path / "child"
    directory.mkdir()
    shutil.copyfile(Path(__file__).with_name("conftest.py"), directory / "conftest.py")
    marker = directory / "case-body-ran"
    account = Path(pwd.getpwuid(os.getuid()).pw_dir)
    value = account if variable == "HOME" else account / ".local" / "state"
    setup = (f"monkeypatch.setenv({variable!r}, {str(value)!r})"
             if variable else "pass")
    cell = directory / "test_environment.py"
    cell.write_text(
        "from pathlib import Path\nimport pytest\n"
        "@pytest.fixture\n"
        "def environment(_per_user_bases_of_the_case, monkeypatch):\n"
        f"    {setup}\n"
        "def test_the_case_environment(environment):\n"
        f"    Path({str(marker)!r}).write_text('body ran')\n")
    tree = Path(__file__).resolve().parents[2]
    environment = {**os.environ, "PYTHONPATH": str(tree)}
    result = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
         f"--confcutdir={directory}", f"--basetemp={directory / 'temporary'}", str(cell)],
        cwd=directory, env=environment, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
    return result, marker


@pytest.mark.parametrize("variable", [
    "HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME",
])
def test_a_case_pointing_into_account_state_is_named_and_refused(tmp_path, variable):
    result, marker = _case(tmp_path, variable)
    assert result.returncode != 0, result.stdout
    assert "StateIsolationError" in result.stdout, result.stdout
    assert "test_the_case_environment" in result.stdout, result.stdout
    assert variable in result.stdout, result.stdout
    assert not marker.exists(), "the case body ran under the account's state"


def test_a_case_with_its_private_environment_runs(tmp_path):
    result, marker = _case(tmp_path)
    assert result.returncode == 0, result.stdout
    assert marker.read_text() == "body ran"
