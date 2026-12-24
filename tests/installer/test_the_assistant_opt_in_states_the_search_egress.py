#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The installer's opt-in for the assistant says what leaves the machine.

Both installers, the graphical Packages screen and the text walk-through,
ended their description of the InterGen opt-in with "No data leaves your
machine." A web search sends its search words to the search service and then
fetches the first result's page, and a question goes to a cloud provider once
the person sets one up, so the sentence denied an egress the code performs.
Each now says the assistant runs on the machine and sends nothing in the
background, names the search and its page fetch as happening on the person's
word, the network check and the IP answer's resolver query with the conditions
they run under, and the cloud provider's condition, as the InterGen toggle's
disclosure does.

Both also said that the first use downloads "~4-5 GB on standard hardware",
a size no model has had for a long time. The sizes are read here from the
manifest that decides what set-up fetches, so a new model moves the sentence
or fails this test.

The texts are read from the installers' sources as Python reads them (adjacent
string literals joined), without importing GTK or running a walk-through.
"""
import ast
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GUI = REPO_ROOT / "installer/frontend/gui/screens/packages.py"
TUI = REPO_ROOT / "installer/frontend/tui.py"
MODELS = REPO_ROOT / "intergen/data/models-manifest.json"

_SAYS = (
    "sends nothing in the background",
    "a web search you ask for, or accept when it is offered",
    "sends its search words to the search service",
    "fetches the first result's page",
    "a question goes to a cloud provider only if you set one up",
    # The two other paths that leave the machine (the network check and the
    # IP answer's resolver query), worded as the toggle's disclosure is.
    "A network check such as ping or dig reaches the host it names",
    "runs without asking only when you ask for it directly and nothing from "
    "outside has been read in the conversation; otherwise the assistant asks "
    "you first",
    "Your IP address is looked up at a public DNS resolver only when you ask "
    "for it",
)


def _strings(path: Path) -> list[ast.AST]:
    return list(ast.walk(ast.parse(path.read_text(encoding="utf-8"))))


def _gui_subtitle() -> str:
    """The subtitle set on the InterGen switch row of the Packages screen."""
    found = []
    for node in _strings(GUI):
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "set_subtitle"
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "_intergen_switch"
                and node.args and isinstance(node.args[0], ast.Constant)):
            found.append(node.args[0].value)
    assert len(found) == 1, f"expected one InterGen subtitle, found {found}"
    return found[0]


def _tui_prompt() -> str:
    """The text walk-through's question for the InterGen opt-in."""
    found = [node.value for node in _strings(TUI)
             if isinstance(node, ast.Constant) and isinstance(node.value, str)
             and node.value.startswith("Enable the InterGen AI assistant? (default: NO)")]
    assert len(found) == 1, f"expected one InterGen prompt, found {found}"
    return found[0]


def test_neither_installer_denies_the_egress():
    for text in (_gui_subtitle(), _tui_prompt()):
        assert "No data leaves your machine" not in text


def test_each_installer_names_the_search_its_page_fetch_and_the_cloud_condition():
    for text in (_gui_subtitle(), _tui_prompt()):
        for words in _SAYS:
            assert words in text, (words, text)


def _first_downloads() -> list[int]:
    """What the first use fetches for each model size, in whole gigabytes: the
    model, its part for pictures and the small matching model all of them get."""
    entries = json.loads(MODELS.read_text(encoding="utf-8"))["entries"]
    shared = sum(e["size_bytes"] for e in entries if not e.get("tier"))
    sized = sorted((e for e in entries if e.get("tier")), key=lambda e: e["tier"])
    return [round((e["size_bytes"] + (e.get("mmproj_size_bytes") or 0) + shared) / 1e9)
            for e in sized]


def test_each_installer_states_the_download_sizes_the_manifest_gives():
    small, middle, large = _first_downloads()
    said = (f"(about {small} GB; about {middle} or {large} GB for the larger "
            "models a strong graphics card can run)")
    for text in (_gui_subtitle(), _tui_prompt()):
        assert said in text, (said, text)
        assert "standard hardware" not in text


def test_the_rest_of_each_description_stays():
    gui = _gui_subtitle()
    assert gui.startswith("Starts the InterGen AI assistant at first login.")
    assert gui.endswith("auto-enables the Local AI runtime below (the service "
                        "needs the binaries to run).")
    tui = _tui_prompt()
    assert "`intergen setup`" in tui
    assert "default: NO" in tui
