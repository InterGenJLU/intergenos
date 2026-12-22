"""tests/chronicle pytest configuration.

The Chronicle engine ships under assets/intergenos-backup/ (staged into the
package's generated source tarball), so `import chronicle` does not resolve from
the repo root the way pkm/intergen do. Insert the assets dir onto sys.path here
so every test in this directory imports the real, shipped engine. The
project-root conftest already isolates XDG state into a throwaway dir, so these
tests never touch production state.
"""

import os
import sys
from pathlib import Path

import pytest

_ASSETS = Path(__file__).resolve().parents[2] / "assets" / "intergenos-backup"
if str(_ASSETS) not in sys.path:
    sys.path.insert(0, str(_ASSETS))


@pytest.fixture
def real_mounts():
    """Asked for by a test whose question about mounts goes to the machine."""


@pytest.fixture(autouse=True)
def pulled(request, monkeypatch):
    """A test cannot mount a disk, so a folder stands for one while it exists
    and is not in this set: adding it pulls the disk out and leaves the folder.

    Only the question "is a disk mounted here" is answered in the disk's place;
    the mark the engine knows a disk by is the real one, written and read in
    the folder."""
    gone = set()
    if "real_mounts" in request.fixturenames:
        return gone
    from chronicle import paths

    def not_a_mounted_disk(folder):
        if not os.path.isdir(folder):
            return f"{folder} does not exist"
        if str(folder) in gone:
            return f"nothing is mounted at {folder}"
        return None

    monkeypatch.setattr(paths, "not_a_mounted_disk", not_a_mounted_disk,
                        raising=False)
    return gone


@pytest.fixture
def as_if_mounted():
    """The start of a command line that runs one of the tool's own programs in
    a process of its own, where a folder stands for a disk as it does here. The
    program is the shipped one; it has no switch that would do this, because
    the engine runs as root and must not have one."""
    return [sys.executable, "-c",
            "import runpy, sys\n"
            f"sys.path.insert(0, {str(_ASSETS)!r})\n"
            "from chronicle import paths\n"
            "paths.not_a_mounted_disk = lambda folder: None\n"
            "del sys.argv[0]\n"
            "runpy.run_path(sys.argv[0], run_name='__main__')\n"]
