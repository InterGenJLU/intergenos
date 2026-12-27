"""A request to remove a file or a folder builds no package removal.

"remove the steam folder" was handed to the package route, which took the folder's name for a package's and built the
removal of the package steam; "remove the folder old-project" built one of a package named "folder". The person was shown a
card for a program where they had asked for a folder. Such a request goes the way "delete" goes. A package's removal, and one
of a program whose name holds the word "file", keep the package route.

Most people say neither word: "can you remove notes.txt from my documents" was shown a card to remove a package named notes.txt,
and "remove steam from my downloads" one to remove the program. A name with a file's ending, and what a place of the person's
own holds, is a file's too, unless a word says that a program is meant.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from intergen.safety import package_removal_named, removes_a_file, removes_an_own_file
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service", "bluetooth.service", "cups.service"})


@pytest.fixture(params=sorted(harness.FLOORS))
def routed(request, monkeypatch):
    harness.assert_private_environment()
    for word in ("folder", "file", "old_project", "old-project", "old", "everything", "notes", "notes.txt", "report.pdf",
                 "backup.zip", "invoices"):
        monkeypatch.setitem(harness.PACKAGE_INDEX_ANSWERS, word, False)
        monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", word), None)
    for name in ("steam", "node.js", "foo.deb"):
        monkeypatch.setitem(harness.PACKAGE_INDEX_ANSWERS, name, name == "steam")
        monkeypatch.setitem(harness.PACKAGE_RECORD_ANSWERS, ("installed", name),
                            {"name": name, "version": "1.0", "release": 1, "tier": "extra"})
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
    # a file by a name without a known ending, by a clause, or by a word that points at it
    "remove the file README", "remove the file backup.001", "remove the file I just saved", "remove this file for me",
    "remove file README",
])
def test_a_file_or_folder_goes_the_deletes_way(routed, text):
    if text == "please remove the file steam.txt":
        assert routed(text) == ("direct_answer", [])  # Only the file lookup, no package action.
        return
    if text in ("Remove the old_project folder and everything inside it",
                "remove the steam folder", "remove the folder old-project"):
        assert routed(text) == ("act_card", [])  # Ask for its location before any tool.
        return
    assert routed(text) == ({"locked": "act_card", "native": "llm_tools"}[routed.floor], [])


@pytest.mark.parametrize("text", [
    "can you remove notes.txt from my documents", "remove notes.txt", "please remove report.pdf", "remove the old backup.zip",
    "remove notes.txt from my computer", 'remove "notes.txt"', "remove notes.txt and report.pdf from my documents",
    "remove notes.txt and htop", "I want to remove notes.txt", "remove steam from my downloads", "remove steam in my downloads folder",
    "remove steam from ~/games", "remove steam from /tmp", "remove steam from the games folder", "remove firefox from my pictures",
    "remove notes from my documents", "remove the invoices and notes from my documents", "remove everything from my downloads",
])
def test_a_files_name_and_a_place_of_the_persons_own_go_the_deletes_way(routed, text):
    way = routed(text)
    if text in ("can you remove notes.txt from my documents", "remove notes.txt from my computer",
                "remove notes.txt", "please remove report.pdf", 'remove "notes.txt"', "I want to remove notes.txt"):
        assert way == ("direct_answer", [])  # The closed file lookup gives its own answer.
    else:
        assert way[0] in {"locked": ("act_card", "llm_freeform"), "native": ("llm_tools",)}[routed.floor] and way[1] == []
    assert way == routed(text.replace("remove", "delete", 1))


@pytest.mark.parametrize("text", [
    "remove htop", "remove the steam package", "uninstall firefox", "remove steam from my computer", "remove firefox from this machine",
    "remove steam from my desktop", "remove steam and gimp", "remove steam because it fills my downloads", "uninstall steam from my downloads",
    "remove the steam package from my downloads", "remove the app steam from my downloads", "remove steam from my applications folder",
    "remove htop and notes.txt", "remove node.js", "remove the package foo.deb", "remove steam and look in my downloads",
])
def test_a_package_keeps_its_route(routed, text):
    assert routed(text) == ("keyword", ["manage_packages"])


@pytest.mark.parametrize("text", ["remove photo.jpg from my phone", "remove song.mp3 from my playlist", "remove the text from notes.txt"])
def test_what_stands_elsewhere_keeps_the_answer_that_nothing_was_done(routed, text):
    assert routed(text) == ("keyword", [])


@pytest.mark.parametrize("text", [
    "remove steam from my home folder", "remove steam from /usr/bin", "remove notes.txt and everything else from my computer",
])
def test_no_refusal_is_lost_to_a_files_name_or_place(routed, text):
    assert routed(text) == ("safety_decline", [])


@pytest.mark.parametrize("text,is_one", [
    ("remove the config file", True), ("remove ~/old-project", True), ("remove the file called notes", True),
    ("remove everything in my Downloads folder", True), ("remove my old directories", True),
    ("remove the file manager", False), ("remove file-roller", False), ("remove the folder-color extension", False),
    ("remove htop and the old folder", False), ("remove htop. where is my downloads folder?", False),
    ("open my downloads folder", False), ("remove the package file", False), ("uninstall file", False),
    ("remove file", False), ("remove the file", True), ("remove files", True), ("remove file notes.txt", True),
    ("remove the file README", True), ("remove the file backup.001", True), ("remove the file libglib-2.0.so.0", True),
    ("remove the file I just saved", True), ("remove a file for me", True), ("please remove my file now", True),
    ("remove that file it made", True), ("remove file README", True), ("remove file backup.001 from my desktop", True),
    ("remove file please", False), ("remove file for me", False), ("remove the file package", False), ("uninstall the file command", False),
    ("remove the file utility please", False), ("remove the package file now", False), ("remove the package called file", False),
])
def test_what_is_a_files_removal(text, is_one):
    assert removes_a_file(text) is is_one


@pytest.mark.parametrize("text,is_one", [
    ("remove IMG_2031.JPG", True), ("remove my old résumé.pdf", True), ("remove backup.tar.gz", True), ("remove *.tmp", True),
    ("get rid of notes.txt", True), ("remove My Report.Final.docx please", True), ("remove vlc.desktop", True),
    ("remove vlc from the downloads folder on this computer", True), ("remove vlc from my home", True), ("remove vlc from this folder", True),
    ("remove vlc from the folder games", True), ("remove notes, drafts and letters from my documents", True),
    ("remove vlc from my downloads for me please", True), ("remove the old ones from our pictures", True),
    ("remove vlc", False), ("remove vlc from my laptop", False), ("remove vlc from the desktop", False), ("remove python3.12", False),
    ("remove python3.x", False), ("remove org.gimp.gimp", False), ("remove paint.net", False), ("remove draw.io", False),
    ("remove libssl.so.3", False), ("remove kernel 6.18.51-igos-11", False), ("uninstall setup.exe", False),
    ("remove vlc from my home computer", False), ("remove vlc from my music player", False), ("remove vlc from the program files folder", False),
    ("remove vlc so my downloads folder is clean", False), ("remove vlc since downloads are full", False),
    ("remove vlc and search in my documents", False), ("remove vlc and tidy up my pictures", False),
    ("remove the software in my downloads", False), ("remove the app I have in my downloads", False),
    ("install notes.txt", False), ("open notes.txt", False), ("remove", False), ("", False),
])
def test_what_is_a_file_by_its_name_or_its_place(text, is_one):
    assert removes_an_own_file(text) is is_one


def test_no_package_of_ours_has_a_name_that_reads_as_a_files():
    tree = Path(__file__).resolve().parents[2] / "packages"
    if not tree.is_dir():
        pytest.skip("the packaging tree is not beside an installed copy")
    names = [path.parent.name for path in tree.glob("*/*/package.yml")]
    assert len(names) > 1000
    assert [name for name in names if removes_an_own_file(f"remove {name}")] == []


@pytest.mark.parametrize("text,name", [
    ("remove the file", None), ("remove this file for me", None), ("remove my file please", None),
    ("is it safe to remove this file?", None), ("delete the file now", None),
    ("remove file", "file"), ("please uninstall file", "file"), ("remove the file package", "file"),
    ("remove the package file from my system", "file"), ("is it safe to remove htop?", "htop"),
])
def test_a_package_is_named_by_its_own_name_and_not_by_the_word_file(text, name):
    assert package_removal_named(text) == name
