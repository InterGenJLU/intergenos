# SPDX-License-Identifier: GPL-3.0-or-later
"""GATE — pkm's unit reads get their answers from this machine's own manager.

The two not-a-mock cases of tests/pkm/test_daemon_reload_advisory.py, run
here through the installed pkm. On a suite run they skip: the suite's floor
gives every run a system bus of its own, whose manager is the stand-in in
intergen/tests/system_manager_double.py. This tier measures the installed
system, where the run's system bus is the machine's, so the cases read the
manager they exist to read. A run whose system bus is any other bus skips and
says which bus it was handed.

conftest.py here takes the checkout's pkm off the import path as it does the
checkout's intergen, and the module fails if pkm resolved anywhere but the
installed package. It also points the installed pkm at an empty
pre-transaction handler directory, and the first case asserts that on any bus,
before anything reads a manager.
"""

import os
from pathlib import Path

import pytest

MACHINE_SYSTEM_BUS = "unix:path=/run/dbus/system_bus_socket"

# The machine's own pre-transaction handlers, the backup engine's restore point
# among them. No run of this tier may execute them.
LIVE_HANDLER_DIR = Path("/usr/lib/pkm/pre-transaction.d")


@pytest.mark.usefixtures("require_installed_intergenos")
def test_the_installed_pkm_runs_none_of_the_machines_pre_transaction_handlers():
    from pkm import pretxn
    where = str(Path(pretxn.__file__).resolve())
    if not (where.startswith("/usr/lib/") and "/site-packages/pkm/" in where):
        pytest.fail(f"pkm.pretxn resolved to {where}, not the installed package")
    resolved = {"PRETXN_HANDLER_DIR": Path(pretxn.PRETXN_HANDLER_DIR)}
    if hasattr(pretxn, "handler_directory"):  # R001.3 and later
        resolved["handler_directory()"] = Path(pretxn.handler_directory())
        resolved["handler_directory('/')"] = Path(pretxn.handler_directory("/"))
    for name, directory in resolved.items():
        assert directory != LIVE_HANDLER_DIR, (
            f"the installed {where} resolves {name} to the live {directory}")
        assert directory.is_dir() and not any(directory.iterdir()), (
            f"the installed {where} resolves {name} to {directory}, "
            "which is not an empty directory")


@pytest.fixture(scope="module")
def services():
    from pkm import services as installed
    where = str(Path(installed.__file__).resolve())
    if not (where.startswith("/usr/lib/") and "/site-packages/pkm/" in where):
        pytest.fail(f"pkm.services resolved to {where}, not the installed package")
    address = os.environ.get("DBUS_SYSTEM_BUS_ADDRESS") or MACHINE_SYSTEM_BUS
    if address != MACHINE_SYSTEM_BUS:
        pytest.skip(f"the run's system bus is not the machine's: {address}")
    return installed


@pytest.mark.usefixtures("require_installed_intergenos")
class TestPkmReadsTheRunningManager:
    def test_the_reader_returns_a_real_answer_from_the_running_manager(self, services):
        answer = services.daemon_reload_needed("systemd-journald.service", "system")
        if answer is None:
            pytest.skip("no reachable system manager on this host")
        assert answer in (True, False)
        assert services.daemon_reload_needed("a-template@.service", "system") is None

    def test_the_listing_comes_from_the_running_manager(self, services):
        absent = [name for name in ("loaded_units", "is_template_unit")
                  if not hasattr(services, name)]
        if absent:
            pytest.fail(f"the installed pkm at {services.__file__} has no "
                        f"{' or '.join(absent)}: this case reads the unit listing, "
                        "which that pkm does not provide, so the machine runs an "
                        "older pkm than the tree this tier comes from")
        loaded = services.loaded_units("system")
        if loaded is None:
            pytest.skip("no reachable system manager on this host")
        assert "-.slice" in loaded
        instances = sorted(n for n in loaded
                           if "@" in n and not services.is_template_unit(n))
        if not instances:
            pytest.skip("no template instance is loaded on this host")
        assert services.daemon_reload_needed(instances[0], "system") in (True, False)
