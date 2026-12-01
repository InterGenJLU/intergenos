# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Private per-user bases for tests and in-process probes.

Import this module before product modules. It establishes HOME and all four
XDG bases once, and a GnuPG home (below); assert_private_state checks later
environments without repairing them. A refusal is a BaseException so a
product's best-effort error handler cannot turn a failed isolation check into an
ordinary tool result.

THE GNUPG HOME. GnuPG finds a home's agent by a path built from the uid, never
from XDG_RUNTIME_DIR: the default home's (HOME/.gnupg, whatever HOME is) at
/run/user/<uid>/gnupg/S.gpg-agent, and any other home's under
/run/user/<uid>/gnupg/d.<a hash of the home's path>. Measured 2026-11-17 with
GnuPG 2.5.17: with HOME private and GNUPGHOME unset, gpgconf names
/run/user/<uid>/gnupg/S.gpg-agent, the person's own agent's socket; and removing
a home ends its agent but leaves its socket directory behind. So the run gets a
home of its own in GNUPGHOME, and at exit its agent is ended and its socket
directory removed by the home's name.
"""

from __future__ import annotations

import atexit
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys
import tempfile

import pytest

PER_USER_BASES = (("XDG_STATE_HOME", "state"), ("XDG_DATA_HOME", "data"),
                 ("XDG_CACHE_HOME", "cache"), ("XDG_CONFIG_HOME", "config"),
                 ("HOME", "home"))
ACCOUNT_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()
ACCOUNT_BASES = tuple((ACCOUNT_HOME / name).resolve() for name in
                      (".local/state", ".local/share", ".cache", ".config"))


class StateIsolationError(pytest.fail.Exception):
    """A test or probe would use an account's per-user state.

    Not an Exception, so no broad handler turns it into an ordinary result;
    pytest's own failure outcome, so pytest names every case it stops, a
    class's setup included (measured: as a bare BaseException raised in a
    unittest class's setUpClass it named the first case only, and pytest
    reported every later case with an AssertionError of its own).
    """


def base_is_private(value: str | None) -> bool:
    """A set, absolute base that neither contains nor enters account state.

    A private scratch directory below the account home is allowed. Symlinks
    and whole path components are resolved before comparison.
    """
    if not value or not Path(value).is_absolute():
        return False
    path = Path(value).resolve()
    return all(path != base and base not in path.parents and path not in base.parents
               for base in ACCOUNT_BASES)


def assert_private_state(context: str) -> None:
    """Refuse an unsafe environment, naming its case or import boundary."""
    for variable, _ in PER_USER_BASES:
        value = os.environ.get(variable)
        if not base_is_private(value):
            raise StateIsolationError(
                f"{context}: {variable}={value!r} does not name private state. "
                "Give the test or probe its own HOME and four XDG bases before "
                "importing the product; do not restore the account's bases.")


def _make_private_bases() -> Path:
    # Check configured candidates before tempfile probes them with a write.
    for value in (tempfile.tempdir, *(os.environ.get(k) for k in ("TMPDIR", "TEMP", "TMP"))):
        if value is not None and not base_is_private(os.fsdecode(value)):
            raise StateIsolationError(f"temporary directory {value!r} reaches account state")
    parent = tempfile.gettempdir()
    if not base_is_private(parent):
        raise StateIsolationError(f"temporary directory {parent!r} reaches account state")
    root = Path(tempfile.mkdtemp(prefix="intergen-private-state-", dir=parent))
    atexit.register(shutil.rmtree, root, ignore_errors=True)
    for variable, name in PER_USER_BASES:
        directory = root / name
        directory.mkdir(mode=0o700)
        os.environ[variable] = str(directory)
    gnupg = root / "gnupg"
    gnupg.mkdir(mode=0o700)
    os.environ["GNUPGHOME"] = str(gnupg)
    # The package manager's synced index is the machine's own record, and the
    # screens read it by IGOS_PKM_INDEX_DIR (intergen/safety.py, at import): a
    # case that read the machine's would take its verdict from the box it runs
    # on. It is named at a path that does not exist, so a case sees no index
    # unless it builds one of its own and patches safety.PKM_INDEX_DIR to it.
    os.environ["IGOS_PKM_INDEX_DIR"] = str(root / "no-package-index")
    # Registered after the tree's removal, so it runs first, while the home is there.
    atexit.register(_end_gnupg_home, gnupg)
    assert_private_state("state preamble")
    return root


def _end_gnupg_home(home: Path) -> None:
    """End the agent of the run's GnuPG home and remove its socket directory."""
    gpgconf = shutil.which("gpgconf")
    if gpgconf is None:
        return
    for verb in (("--kill", "all"), ("--remove-socketdir",)):
        try:
            done = subprocess.run([gpgconf, "--homedir", str(home), *verb],
                                  capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"state_isolation: gpgconf {' '.join(verb)} for the run's GnuPG home "
                  f"{home} did not finish: {exc}", file=sys.stderr)
            continue
        if done.returncode != 0:
            print(f"state_isolation: gpgconf {' '.join(verb)} for the run's GnuPG home "
                  f"{home} exited {done.returncode}: {done.stderr.strip()}", file=sys.stderr)


if "intergen.router" in sys.modules:
    raise StateIsolationError(
        "state_isolation must be imported before intergen.router; its state "
        "cannot be isolated retroactively")

ROOT = _make_private_bases()


class _CheckRouterImport:
    """Check immediately before the normal finder can load the router.

    This finder is installed only in processes that import the preamble. A
    probe that omits it has not opted into the guard; production imports do
    not load this module or change their paths.
    """

    def find_spec(self, fullname, path=None, target=None):
        if fullname == "intergen.router":
            assert_private_state("import intergen.router")
        return None


sys.meta_path.insert(0, _CheckRouterImport())
