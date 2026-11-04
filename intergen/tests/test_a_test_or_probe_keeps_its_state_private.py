# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A case's environment is judged after its fixtures and before its body.

The child cases never write through a product writer. Their only possible write
is a marker in the parent case's temporary directory, so a missing guard is
observable without touching the account's state.
"""

from __future__ import annotations

import os
import configparser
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


def _probe(source):
    tree = Path(__file__).resolve().parents[2]
    return subprocess.run(
        [sys.executable, "-B", "-c", source], cwd=tree,
        env={**os.environ, "PYTHONPATH": str(tree)}, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)


def test_a_late_preamble_is_refused():
    # The child inherits this case's private bases even for the deliberately
    # early router import. The error must precede any preamble repair.
    result = _probe(
        "import os\nfrom intergen import router\n"
        "before = dict(os.environ)\n"
        "try:\n    from intergen.tests import state_isolation\n"
        "except BaseException as error:\n"
        "    assert type(error).__name__ == 'StateIsolationError', repr(error)\n"
        "    assert 'before intergen.router' in str(error)\n"
        "    assert dict(os.environ) == before\n"
        "else:\n    raise AssertionError('late preamble was accepted')\n")
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize("variable", ["HOME", "XDG_STATE_HOME"])
def test_an_unsafe_router_import_is_refused_before_the_module_loads(variable):
    result = _probe(
        "import os, pwd, sys\nfrom pathlib import Path\n"
        "from intergen.tests import state_isolation as isolation\n"
        "account = Path(pwd.getpwuid(os.getuid()).pw_dir)\n"
        f"os.environ[{variable!r}] = str(account / '.local' / 'state')\n"
        "try:\n    from intergen import router\n"
        "except isolation.StateIsolationError as error:\n"
        "    assert 'import intergen.router' in str(error)\n"
        f"    assert {variable!r} in str(error)\n"
        "    assert 'intergen.router' not in sys.modules\n"
        "else:\n    raise AssertionError('unsafe router import was accepted')\n")
    assert result.returncode == 0, result.stdout


def test_a_private_probe_imports_the_router_and_writes_only_its_trace():
    result = _probe(
        "import json\nfrom pathlib import Path\n"
        "from intergen.tests import state_isolation as isolation\n"
        "from intergen import router, glass\n"
        "isolation.assert_private_state('probe control')\n"
        "glass.emit('probe', 'private-state-control')\n"
        "path = glass.default_glass_path()\n"
        "assert isolation.ROOT in path.parents, path\n"
        "rows = [json.loads(line) for line in path.read_text().splitlines()]\n"
        "assert any(row['event'] == 'private-state-control' for row in rows)\n")
    assert result.returncode == 0, result.stdout


def test_a_normal_router_import_does_not_opt_into_the_preamble():
    result = _probe(
        "import os, sys\nbefore = {k: os.environ.get(k) for k in "
        "['HOME', 'XDG_STATE_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'XDG_CONFIG_HOME']}\n"
        "from intergen import router\n"
        "assert 'intergen.tests.state_isolation' not in sys.modules\n"
        "assert {k: os.environ.get(k) for k in before} == before\n")
    assert result.returncode == 0, result.stdout


def _configured_roots():
    configuration = configparser.ConfigParser()
    configuration.read(Path(__file__).resolve().parents[2] / "pytest.ini")
    return configuration["pytest"]["testpaths"].split()


@pytest.mark.parametrize("root", _configured_roots())
def test_every_configured_root_loads_the_shared_preamble_before_collection(tmp_path, root):
    # Use the actual root conftest, under the configured relative layout. No
    # product or other tests are copied; its imports still resolve to this tree.
    project = tmp_path / "project"
    target = project / root
    target.mkdir(parents=True)
    tree = Path(__file__).resolve().parents[2]
    shutil.copyfile(tree / "conftest.py", project / "conftest.py")
    cell = target / "test_collection_environment.py"
    cell.write_text(
        "import sys\n"
        "assert 'intergen.tests.state_isolation' in sys.modules\n"
        "isolation = sys.modules['intergen.tests.state_isolation']\n"
        "isolation.assert_private_state('collection')\n"
        "def test_the_root_was_isolated_at_collection():\n    pass\n")
    result = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
         f"--confcutdir={project}", str(cell)], cwd=project,
        env={**os.environ, "PYTHONPATH": str(tree)}, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
    assert result.returncode == 0, result.stdout
