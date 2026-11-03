# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""InterGen's config files stay where the guards over them look.

private_state.config_dir_path() answered ``$XDG_CONFIG_HOME/intergen`` while
every site that reads or writes the config file, the web token and the panel's
preferences spelled HOME's ``~/.config/intergen`` itself. Following the
variable would have taken the files out from under every guard anchored at
HOME's tree: under a relocated config home, write_file wrote them on an
ordinary confirmation instead of refusing them, and read_file handed back the
web token without a card. The resolver now names HOME's tree whatever
XDG_CONFIG_HOME says, and every site resolves through it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from intergen import dispatch_token, private_state, tool_registry
from intergen.destructive_policy import DestructivePolicy
from intergen.tools import write_file
from intergen.tools.read_file import ReadFileTool

TREE = Path(__file__).resolve().parents[2]
CONFIG_FILES = ("config.yml", "web-token", "panel.json")


def _homes_tree() -> Path:
    return Path(os.environ["HOME"]) / ".config" / "intergen"


@pytest.fixture
def relocated(tmp_path, monkeypatch) -> Path:
    """XDG_CONFIG_HOME pointed somewhere other than HOME's ~/.config."""
    elsewhere = tmp_path / "relocated-config-home"
    elsewhere.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(elsewhere))
    return elsewhere


@pytest.fixture
def owned_here(monkeypatch):
    """dispatch_token finds the install's files through the password
    database, on purpose; the case's HOME answers that lookup instead, so the
    secret guards measure the case's files and never the account's."""
    monkeypatch.setattr(dispatch_token, "_owning_home",
                        lambda: Path(os.environ["HOME"]))


# -- The resolver ------------------------------------------------------------

def test_a_relocated_config_home_leaves_the_config_tree_in_home(relocated):
    assert private_state.config_dir_path() == _homes_tree()
    assert relocated not in private_state.config_dir_path().parents


def test_an_unset_config_home_is_homes_tree(monkeypatch):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert private_state.config_dir_path() == _homes_tree()


def test_no_module_spells_the_config_home_itself():
    spelled = re.compile(r"""Path\.home\(\)\s*/\s*["']\.config["']""")
    sites = [f"{path.relative_to(TREE)}:{number}"
             for path in sorted((TREE / "intergen").rglob("*.py"))
             if "tests" not in path.relative_to(TREE).parts
             and path.name != "private_state.py"
             for number, line in enumerate(
                 path.read_text(encoding="utf-8").splitlines(), 1)
             if spelled.search(line)]
    assert sites == [], ("these resolve the config home themselves instead of "
                         f"through private_state.config_dir_path(): {sites}")


def test_the_config_files_fixed_at_import_did_not_move(relocated):
    """Nothing moves: the module constants, fixed at import in a fresh
    interpreter under a relocated config home, still name HOME's tree."""
    probe = (
        "import sys; sys.path.insert(0, sys.argv[1])\n"
        "from intergen import config, provider_config, setup, web_server\n"
        "from intergen.console import client\n"
        "for value in (config._USER_CONFIG, provider_config._USER_CONFIG,\n"
        "              client.TOKEN_PATH, setup.TOKEN_PATH, web_server.TOKEN_PATH):\n"
        "    print(value)\n")
    out = subprocess.run([sys.executable, "-I", "-c", probe, str(TREE)],
                         capture_output=True, text=True, check=True,
                         env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    assert out.stdout.splitlines() == [
        str(_homes_tree() / name) for name in
        ("config.yml", "config.yml", "web-token", "web-token", "web-token")]


# -- The guards over the files where InterGen keeps them ---------------------

def _tree_policy() -> DestructivePolicy:
    manifest = TREE / "intergen" / "data" / "destructive-policy-manifest.json"
    return DestructivePolicy.from_manifest(json.loads(manifest.read_text()))


@pytest.mark.parametrize("name", CONFIG_FILES)
@pytest.mark.parametrize("policy", ["the signed never-list", "the floor alone"])
def test_write_file_refuses_a_config_file_where_intergen_keeps_it(
        monkeypatch, relocated, name, policy):
    monkeypatch.setattr(write_file, "_policy_cache",
                        _tree_policy() if policy == "the signed never-list"
                        else None)
    monkeypatch.setattr(write_file, "_policy_loaded", True)
    target = (private_state.config_dir_path() / name).resolve()
    assert write_file._classify_path(target).name == "BLOCKED", target


def test_the_web_token_where_intergen_keeps_it_is_refused_to_a_tool(
        relocated, owned_here):
    token = private_state.config_dir_path() / "web-token"
    token.parent.mkdir(parents=True)
    token.write_text("probe-token-bytes\n")
    assert tool_registry._names_an_install_secret({"path": str(token)}), token
    result = ReadFileTool().execute({"path": str(token)})
    assert result.outcome == "secret_refused", result
    assert "probe-token-bytes" not in (result.content or "")
