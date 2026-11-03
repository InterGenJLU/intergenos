# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A conversation is filed under the data home, never in HOME's tree beside it.

The defect (measured 2026-11-03 on a development machine). A daemon run with
XDG_DATA_HOME at a scratch root and the account's own HOME wrote every
conversation of the run, 36 session files, into HOME's
``~/.local/share/intergen/sessions``: ``session_manager.py`` and ``setup.py``
fixed the sessions directory from ``Path.home()``, while the other per-user
data files (the memory database, the model-tier choice, the legal records)
follow XDG_DATA_HOME. A person who relocates their data home kept their
conversations where they had said data does not go, and a run isolated by its
data root was not isolated.

What is pinned here, each in a fresh interpreter, because both locations are
fixed when their module is imported:

  * with XDG_DATA_HOME relocated, the session the shipped default creates
    lands under it, and HOME's tree receives nothing;
  * setup's sessions location names the same directory;
  * with XDG_DATA_HOME unset, both are HOME's
    ``~/.local/share/intergen/sessions``, as before (the XDG default).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

_PROBE = r"""
import json
from intergen import session_manager, setup
sm = session_manager.SessionManager()      # no sessions_dir: the shipped default
s = sm.create(source_interface="web", title="probe")
print(json.dumps({"module": session_manager.__file__,
                  "file": str(sm._path_for(s["session_id"])),
                  "setup": str(setup.SESSIONS_DIR)}))
"""


def _probe(tmp_path: Path, relocated: bool) -> "tuple[Path, Path, dict]":
    """Run the probe with a fresh HOME and every other base outside it."""
    home = tmp_path / "home"
    data = tmp_path / "data"
    home.mkdir()
    env = {
        "HOME": str(home),
        "PATH": "/usr/bin:/bin",
        "PYTHONPATH": str(REPO),
        "LANG": "C.UTF-8",
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
    }
    if relocated:
        env["XDG_DATA_HOME"] = str(data)
    proc = subprocess.run([sys.executable, "-B", "-c", _PROBE], env=env,
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout.strip().splitlines()[-1])
    # The probe measured this checkout, not an installed copy.
    assert Path(got["module"]).resolve().is_relative_to(REPO), got["module"]
    return home, data, got


def _files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


def test_a_relocated_data_home_receives_the_session_and_home_does_not(tmp_path):
    home, data, got = _probe(tmp_path, relocated=True)
    filed = Path(got["file"])
    assert filed.parent == data / "intergen" / "sessions", got
    assert _files(data) == [filed], _files(data)
    assert _files(home) == [], _files(home)


def test_setup_names_the_same_sessions_directory(tmp_path):
    _, data, got = _probe(tmp_path, relocated=True)
    assert Path(got["setup"]) == data / "intergen" / "sessions", got
    assert Path(got["setup"]) == Path(got["file"]).parent, got


def test_with_no_data_home_set_the_sessions_stay_in_the_xdg_default(tmp_path):
    # The control: the default location does not move.
    home, data, got = _probe(tmp_path, relocated=False)
    expected = home / ".local" / "share" / "intergen" / "sessions"
    assert Path(got["file"]).parent == expected, got
    assert Path(got["setup"]) == expected, got
    assert _files(home) == [Path(got["file"])], _files(home)
    assert not data.exists()
