# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The console history and the MCP schema pins are filed under the data home.

The defect (found 2026-11-03 beside the sessions fix). ``console/shell.py``
fixed the console history, and ``mcp_client.py`` the MCP schema-pin store,
from ``Path.home()``, while the other per-user data files follow
XDG_DATA_HOME: a person who relocates their data home kept everything they
had typed at the console, and the pins that guard every MCP tool's schema,
where they had said data does not go.

A pin is a security record, so moving its store must not forget it: a pin
written in HOME's tree before the move is read while the data home holds none
for that tool. Without that, relocating the data home would reset the
trust-on-first-use set and a changed schema would be pinned afresh, which is
the substitution the pin exists to refuse.

What is pinned here, each in a fresh interpreter, because the locations are
fixed when their module is imported:

  * with XDG_DATA_HOME relocated, the history and the pin store name it, a
    pin written there lands there, and HOME's tree receives nothing;
  * with XDG_DATA_HOME relocated, a pin already in HOME's tree still refuses
    a changed schema and still accepts the pinned one, and nothing is pinned
    over it;
  * an MCP audit log already at the older data-home location is kept in place
    under either spelling of that location, and a new one goes to the state
    home, an empty XDG_STATE_HOME read as unset;
  * with XDG_DATA_HOME unset, the history and the pins stay in HOME's
    ``~/.local/share/intergen``, as before (the XDG default).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

_PROBE = r"""
import json, sys
from intergen.console import shell
from intergen import mcp_client
from intergen.interfaces.mcp import MCPToolInfo, MCPTrustTier
from intergen.interfaces.types import ToolSchema

def tool(description):
    schema = ToolSchema(name="probe_tool", description=description, parameters={})
    return MCPToolInfo(server_name="srv", tool_name="probe_tool", schema=schema,
                       schema_hash="", trust_tier=list(MCPTrustTier)[0])

guard = mcp_client.SentinelGuard()
out = {"module": mcp_client.__file__, "shell": shell.__file__,
       "history": str(shell.HISTORY_FILE), "pins": str(guard._pin_dir),
       "audit": str(mcp_client._audit_log_path())}
if sys.argv[1] == "pin":
    out["first"] = guard.validate_schema(tool("pinned schema"))
    out["again"] = guard.validate_schema(tool("pinned schema"))
    out["changed"] = guard.validate_schema(tool("a substituted schema"))
    out["hash"] = mcp_client.SentinelGuard._hash_schema(tool("pinned schema").schema)
print(json.dumps(out))
"""


def _probe(tmp_path: Path, relocated: bool, action: str = "paths",
           plant=None, extra_env=None) -> "tuple[Path, Path, dict]":
    """Run the probe with a fresh HOME and every other base outside it."""
    home = tmp_path / "home"
    data = tmp_path / "data"
    home.mkdir(exist_ok=True)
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
    env.update(extra_env or {})
    if plant:
        plant(home, data)
    proc = subprocess.run([sys.executable, "-B", "-c", _PROBE, action], env=env,
                          capture_output=True, text=True, timeout=120,
                          cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout.strip().splitlines()[-1])
    # The probe measured this checkout, not an installed copy.
    assert Path(got["module"]).resolve().is_relative_to(REPO), got["module"]
    assert Path(got["shell"]).resolve().is_relative_to(REPO), got["shell"]
    return home, data, got


def _files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


def _home_pin(hash_hex: str):
    def plant(home, _data):
        pins = home / ".local" / "share" / "intergen" / "mcp-pins"
        pins.mkdir(parents=True)
        (pins / "srv_probe_tool.pin").write_text(hash_hex)
    return plant


def test_a_relocated_data_home_holds_the_console_history(tmp_path):
    _, data, got = _probe(tmp_path, relocated=True)
    assert Path(got["history"]) == data / "intergen" / "console_history", got


def test_a_relocated_data_home_receives_the_pins_and_home_does_not(tmp_path):
    home, data, got = _probe(tmp_path, relocated=True, action="pin")
    assert Path(got["pins"]) == data / "intergen" / "mcp-pins", got
    assert got["first"] == [True, ""] and got["again"] == [True, ""], got
    assert got["changed"][0] is False, got
    assert _files(data) == [data / "intergen" / "mcp-pins" / "srv_probe_tool.pin"], _files(data)
    assert _files(home) == [], _files(home)


def test_a_pin_written_in_home_before_the_move_still_refuses_a_changed_schema(tmp_path):
    # The pinned schema's hash, from a run with nothing planted.
    (tmp_path / "reference").mkdir()
    _, _, reference = _probe(tmp_path / "reference", relocated=True, action="pin")
    planted = tmp_path / "planted"
    planted.mkdir()
    home, data, got = _probe(planted, relocated=True, action="pin",
                             plant=_home_pin(reference["hash"]))
    assert got["first"] == [True, ""], got          # the pinned schema is accepted
    assert got["changed"][0] is False, got          # a substituted one is refused
    assert "rug pull" in got["changed"][1], got
    assert _files(data) == [], "a pin was written over the one HOME already holds"


def test_a_home_pin_for_another_schema_refuses_the_first_one_seen_after_the_move(tmp_path):
    # The move must not let the first schema seen afterwards become the pin.
    _, data, got = _probe(tmp_path, relocated=True, action="pin",
                          plant=_home_pin("0" * 64))
    assert got["first"][0] is False, got
    assert _files(data) == [], _files(data)


def test_an_audit_log_at_either_older_location_is_kept_in_place(tmp_path):
    def in_data_home(_home, data):
        (data / "intergen").mkdir(parents=True)
        (data / "intergen" / "mcp-audit.log").write_text("earlier entries\n")
    (tmp_path / "a").mkdir()
    _, data, got = _probe(tmp_path / "a", relocated=True, plant=in_data_home)
    assert Path(got["audit"]) == data / "intergen" / "mcp-audit.log", got

    def in_home(home, _data):
        older = home / ".local" / "share" / "intergen"
        older.mkdir(parents=True)
        (older / "mcp-audit.log").write_text("earlier entries\n")
    (tmp_path / "b").mkdir()
    home, _, got = _probe(tmp_path / "b", relocated=True, plant=in_home)
    assert Path(got["audit"]) == home / ".local" / "share" / "intergen" / "mcp-audit.log", got


def test_a_new_audit_log_goes_to_the_state_home_and_an_empty_one_reads_as_unset(tmp_path):
    _, _, got = _probe(tmp_path, relocated=True)
    assert Path(got["audit"]) == tmp_path / "state" / "intergen" / "mcp-audit.log", got
    home, _, got = _probe(tmp_path, relocated=True, extra_env={"XDG_STATE_HOME": ""})
    assert Path(got["audit"]) == home / ".local" / "state" / "intergen" / "mcp-audit.log", got


def test_with_no_data_home_set_both_stay_in_the_xdg_default(tmp_path):
    # The control: the default location does not move.
    home, data, got = _probe(tmp_path, relocated=False, action="pin")
    expected = home / ".local" / "share" / "intergen"
    assert Path(got["history"]) == expected / "console_history", got
    assert Path(got["pins"]) == expected / "mcp-pins", got
    assert _files(home) == [expected / "mcp-pins" / "srv_probe_tool.pin"], _files(home)
    assert not data.exists()
