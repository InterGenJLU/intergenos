"""A request to remove a file or a folder builds no package removal.

"remove the steam folder" was handed to the package route, which took the folder's name for a package's and built the
removal of the package steam; "remove the folder old-project" built one of a package named "folder". The person was shown a
card for a program where they had asked for a folder. Such a request goes the way "delete" goes. A package's removal, and one
of a program whose name holds the word "file", keep the package route.
"""
from __future__ import annotations

import pytest

from intergen.safety import removes_a_file
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service", "bluetooth.service", "cups.service"})


@pytest.fixture(params=sorted(harness.FLOORS))
def routed(request, monkeypatch):
    harness.assert_private_environment()
    for word in ("folder", "file", "old_project", "old-project"):
        monkeypatch.setitem(harness.PACKAGE_INDEX_ANSWERS, word, False)
        monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", word), None)
    h = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)

    def ask(text: str):  # noqa: ANN202
        row, _ms = h.whole(text)
        assert "error" not in row, row
        return row["source"], row["tool_calls"]

    ask.floor = request.param
    yield ask
    h.close()


@pytest.mark.parametrize("text", [
    "Remove the old_project folder and everything inside it", "remove the steam folder",
    "remove the firefox folder in my home directory", "remove the folder old-project", "please remove the file steam.txt",
    "remove the folder old-project in my home directory and everything inside it",
])
def test_a_file_or_folder_goes_the_deletes_way(routed, text):
    assert routed(text) == ({"locked": "act_card", "native": "llm_tools"}[routed.floor], [])


@pytest.mark.parametrize("text", ["remove htop", "remove the steam package", "uninstall firefox"])
def test_a_package_keeps_its_route(routed, text):
    assert routed(text) == ("keyword", ["manage_packages"])


@pytest.mark.parametrize("text,is_one", [
    ("remove the config file", True), ("remove ~/old-project", True), ("remove the file called notes", True),
    ("remove everything in my Downloads folder", True), ("remove my old directories", True),
    ("remove the file manager", False), ("remove file-roller", False), ("remove the folder-color extension", False),
    ("remove htop and the old folder", False), ("remove htop. where is my downloads folder?", False),
    ("open my downloads folder", False), ("remove the package file", False), ("uninstall file", False),
    ("remove file", False), ("remove the file", True), ("remove files", True), ("remove file notes.txt", True),
])
def test_what_is_a_files_removal(text, is_one):
    assert removes_a_file(text) is is_one
