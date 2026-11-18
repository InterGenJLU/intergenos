# SPDX-License-Identifier: GPL-3.0-or-later
"""GATE — pkm's unit reads get their answers from this machine's own manager.

The two not-a-mock cases of tests/pkm/test_daemon_reload_advisory.py, run
here through the installed pkm. On a suite run they skip: the suite's floor
gives every run a system bus of its own, whose manager is the stand-in in
intergen/tests/system_manager_double.py. This tier measures the installed
system, where the run's system bus is the machine's, so the cases read the
manager they exist to read. A run whose system bus is any other bus skips and
says which bus it was handed.

The repository-root conftest imports pkm from the checkout before this tier
takes the checkout off sys.path (conftest.py here does that for intergen
only), so the module sets the checkout's pkm aside while it runs, imports the
installed one, fails if pkm resolved anywhere else, and puts the checkout's
back afterwards.
"""

import importlib
import os
import sys
from pathlib import Path

import pytest

MACHINE_SYSTEM_BUS = "unix:path=/run/dbus/system_bus_socket"


def _pkm_modules():
    return [name for name in sys.modules if name == "pkm" or name.startswith("pkm.")]


def _shadows_pkm(entry):
    return bool(entry) and "/site-packages" not in entry and (
        Path(entry) / "pkm" / "__init__.py").is_file()


@pytest.fixture(scope="module")
def services():
    saved_modules = {name: sys.modules.pop(name) for name in _pkm_modules()}
    saved_path = list(sys.path)
    sys.path[:] = [entry for entry in sys.path if not _shadows_pkm(entry)]
    try:
        installed = importlib.import_module("pkm.services")
        where = str(Path(installed.__file__).resolve())
        if not (where.startswith("/usr/lib/") and "/site-packages/pkm/" in where):
            pytest.fail(f"pkm.services resolved to {where}, not the installed package")
        address = os.environ.get("DBUS_SYSTEM_BUS_ADDRESS") or MACHINE_SYSTEM_BUS
        if address != MACHINE_SYSTEM_BUS:
            pytest.skip(f"the run's system bus is not the machine's: {address}")
        yield installed
    finally:
        for name in _pkm_modules():
            del sys.modules[name]
        sys.modules.update(saved_modules)
        sys.path[:] = saved_path


@pytest.mark.usefixtures("require_installed_intergenos")
class TestPkmReadsTheRunningManager:
    def test_the_reader_returns_a_real_answer_from_the_running_manager(self, services):
        answer = services.daemon_reload_needed("systemd-journald.service", "system")
        if answer is None:
            pytest.skip("no reachable system manager on this host")
        assert answer in (True, False)
        assert services.daemon_reload_needed("a-template@.service", "system") is None

    def test_the_listing_comes_from_the_running_manager(self, services):
        loaded = services.loaded_units("system")
        if loaded is None:
            pytest.skip("no reachable system manager on this host")
        assert "-.slice" in loaded
        instances = sorted(n for n in loaded
                           if "@" in n and not services.is_template_unit(n))
        if not instances:
            pytest.skip("no template instance is loaded on this host")
        assert services.daemon_reload_needed(instances[0], "system") in (True, False)
