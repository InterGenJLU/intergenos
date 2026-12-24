"""A request to remove what no package has the name of builds no package removal.

"remove the printer" was shown a card to remove a package named printer, "remove my bluetooth mouse" one for bluetooth, and
"remove the firefox bookmark" one to remove the browser itself. Such a request goes the way "delete" goes: to the act card,
which says that nothing was changed and where the person can do it, or to the model. A program that is here keeps its card, by
each name it goes by; so does any name behind "uninstall" or beside a word for a program. A removal that the model builds for
such a request is not made either.

"delete notes.txt from my documents" was left to the model's own words, where "delete the file notes.txt" had the act card.
"""
from __future__ import annotations

import pytest

from intergen import router as router_module
from intergen.interfaces.types import Provenance, ToolCall
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service", "bluetooth.service", "cups.service"})
HERE = frozenset({"steam", "firefox", "htop", "cups", "docker", "git", "nginx", "chrome", "libreoffice", "nautilus", "nodejs", "llvm",
                  "gnome-shell", "gnome-text-editor"})


class _Index(dict):
    """The package index of these cases: it holds HERE and nothing else."""

    def __contains__(self, name):
        return True

    def __getitem__(self, name):
        return name in HERE


class _Record(dict):
    """The record of these cases: HERE is installed, and nothing else is."""

    def __contains__(self, pair):
        return super().__contains__(pair) or pair[0] == "installed"

    def __getitem__(self, pair):
        if pair[0] == "installed":
            return {"version": "1.0", "release": 1, "payload_version": None} if pair[1] in HERE else None
        return super().__getitem__(pair)


@pytest.fixture(params=sorted(harness.FLOORS))
def bed(request, monkeypatch):
    harness.assert_private_environment()
    monkeypatch.setattr(router_module, "_indexed_packages", lambda: HERE)
    monkeypatch.setattr(harness, "PACKAGE_INDEX_ANSWERS", _Index())
    monkeypatch.setattr(harness, "PACKAGE_RECORD_ANSWERS", _Record(harness.PACKAGE_RECORD_ANSWERS))
    h = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    h.floor_asked = request.param
    yield h
    h.close()


def _way(bed, text: str):  # noqa: ANN001, ANN202
    row, _ms = bed.whole(text)
    assert "error" not in row, row
    return row["source"], row["tool_calls"]


def _models_removal(package: str) -> ToolCall:
    return ToolCall(name="manage_packages", arguments={"action": "remove", "package": package}, call_id="c1",
                    source_of_request=Provenance.USER_DIRECT)


def _told(bed, text: str):  # noqa: ANN001, ANN202
    bed._fresh("")
    return bed.router.route(text, decide_only=True)


@pytest.mark.parametrize("text", [
    "remove the printer", "remove my bluetooth mouse", "remove the usb stick", "remove the second monitor", "remove the webcam",
    "can you remove my old printer", "remove the scanner", "remove the wifi network", "remove the external drive", "remove the user bob",
    "remove the alarm for tomorrow", "remove my reminder about the dentist", "remove the wallpaper", "remove the german keyboard",
    "remove the bookmark", "remove the icon from my desktop", "remove photoshop", "remove the games", "remove duplicate photos",
    "remove malware", "remove clang", "remove gnome", "remove the last line", "remove the driver for my printer", "could you please remove the webcam",
    # what a program has, and is not
    "remove the firefox bookmark", "remove the steam controller", "remove the docker container", "remove the git repository",
    "remove the firefox icon from my desktop", "remove google chrome bookmarks", "remove the nginx config", "remove the steam games",
    "uninstall the firefox extension", "remove the firefox history and cache",
])
def test_what_no_package_has_the_name_of_goes_the_deletes_way(bed, text):
    way = _way(bed, text)
    assert way[0] in ("act_card", {"locked": "llm_freeform", "native": "llm_tools"}[bed.floor_asked]) and way[1] == []
    if text.startswith("remove"):
        assert way == _way(bed, text.replace("remove", "delete", 1))


@pytest.mark.parametrize("text,name", [
    ("remove steam", "steam"), ("remove the steam app", "steam"), ("uninstall firefox", "firefox"), ("remove htop please", "htop"),
    ("remove steam completely", "steam"), ("remove steam because it is too big", "steam"), ("remove steam and all its data", "steam"),
    ("please remove steam for me now", "steam"), ("remove the firefox browser", "firefox"),
    ("remove steam from my computer", "steam"), ("remove the nginx service", "nginx"), ("remove docker", "docker"),
    # by the names a program goes by
    ("remove google chrome", "chrome"), ("uninstall google chrome", "chrome"), ("remove the google chrome app", "chrome"),
    ("remove libre office", "libreoffice"), ("remove the libre office suite", "libreoffice"), ("remove node.js", "nodejs"),
    # the one of several that a package is
    ("remove the printer and firefox", "firefox"), ("remove photoshop and nginx", "nginx"), ("remove nginx and photoshop", "nginx"),
    # the person says that it is a program's
    ("uninstall photoshop", "photoshop"), ("uninstall the printer", "printer"), ("remove the app photoshop", "photoshop"),
    ("remove the printer app", "printer"), ("remove the printer package", "printer"), ("remove the steam controller app", "steam"),
    ("pkm remove printer", "printer"), ("run pkm remove photoshop", "photoshop"),
])
def test_a_package_keeps_its_card(bed, text, name):
    """One that is not installed has no card to keep: the person is told so, by the name they gave."""
    result = _told(bed, text)
    calls = [(call.name, dict(call.arguments)) for call in result.tool_calls]
    if name in HERE:
        assert calls == [("manage_packages", {"action": "remove", "package": name})]
    else:
        assert calls == [] and f"I couldn't verify that {name} is installed here. Nothing was changed." in result.text


def test_a_name_of_two_words_that_the_index_joins_is_that_package(bed):
    result = _told(bed, "remove the gnome text editor")
    assert [dict(call.arguments) for call in result.tool_calls] == [{"action": "remove", "package": "gnome-text-editor"}]


@pytest.mark.parametrize("text", ["remove it", "remove that", "remove this steam"])
def test_a_word_that_points_back_is_asked_about_as_before(bed, text):
    result = _told(bed, text)
    assert result.source == "keyword" and not result.tool_calls and "which package" in result.text


@pytest.mark.parametrize("text", ["remove bob from the wheel group", "remove steam from my phone", "remove the ads from my browser"])
def test_what_stands_elsewhere_keeps_the_answer_that_nothing_was_done(bed, text):
    assert _way(bed, text) == ("keyword", [])


@pytest.mark.parametrize("text,said", [
    ("remove the printer", "Settings under Printers"), ("remove the second monitor", "Settings → Displays"),
    ("remove my bluetooth mouse", "Settings → Bluetooth"), ("remove the usb stick", "nothing on this machine was changed"),
])
def test_the_act_card_says_where_it_is_done(bed, text, said):
    if bed.floor_asked == "locked":
        assert said in _told(bed, text).text
    # the model's own removal of it is told the same, on either floor
    for package in ("printer", "usb", ""):
        assert said in bed.router.ground_package_call(_models_removal(package), text)


@pytest.mark.parametrize("package,text,made", [
    ("firefox", "remove the firefox bookmark", False), ("", "delete my firefox bookmarks", False), ("printer", "get rid of the printer", False),
    ("firefox", "get rid of firefox", True), ("steam", "remove that game thing", True), ("steam", "remove the thing i play games with", True),
    ("photoshop", "uninstall photoshop", True), ("steam", "i don't want steam any more", True),
])
def test_a_removal_the_model_builds_is_on_what_the_person_named(bed, package, text, made):
    call = _models_removal(package)
    assert (bed.router.ground_package_call(call, text) is call) is made


def test_with_no_index_to_read_nothing_changes(bed, monkeypatch):
    monkeypatch.setattr(router_module, "_indexed_packages", lambda: None)
    assert bed.router._package_it_removes("remove the printer") is None
    assert bed.router._keyword_claim("remove the printer").tool_name == "manage_packages"


def test_the_package_manager_is_not_asked_for_every_reading(bed, monkeypatch):
    """Its own lookup reads the index anew each time; the names are read once for all."""
    asked: list = []
    monkeypatch.setattr(bed.router, "_package_in_index", lambda name: asked.append(name) or name in HERE)
    assert bed.router._removes_no_package("remove the printer") and not bed.router._removes_no_package("remove steam")
    assert asked == []


def test_a_record_that_cannot_be_read_takes_no_card_away(bed, monkeypatch):
    class Unread:
        def installed(self, name):
            raise router_module._package_questions.RecordUnreadable("not read")
    monkeypatch.setattr(bed.router, "_pkm_record", Unread())
    assert bed.router._package_it_removes("remove the printer") is None
    assert bed.router._keyword_claim("remove the printer").tool_name == "manage_packages"


def test_the_embedding_stage_leaves_it_too(bed, monkeypatch):
    claimed = router_module.MatchResult(intent_id="manage_packages", score=0.99, layer=2, tool_name="manage_packages")
    monkeypatch.setattr(bed.router._semantic, "_match_embeddings", lambda text: claimed)
    for text in ("remove the printer", "remove the firefox bookmark", "remove notes.txt from my documents"):
        assert not bed.router._try_semantic_match(text).handled and not bed.calls


@pytest.mark.parametrize("text", [
    "delete notes.txt from my documents", "remove notes.txt from my documents", "delete notes.txt", "delete song.mp3 from my music",
    "remove IMG_2031.JPG",
])
def test_a_file_named_without_a_word_for_one_has_the_act_card(bed, text):
    if bed.floor_asked == "native":
        assert _way(bed, text) == ("llm_tools", [])  # the model with its tools answers there
        return
    long = _told(bed, text.replace("delete ", "delete the file ", 1).replace("remove ", "remove the file ", 1))
    short = _told(bed, text)
    assert short.source == long.source == "act_card"
    assert short.text.split("changed.", 1)[1] == long.text.split("changed.", 1)[1]


def test_what_a_place_of_the_persons_own_holds_has_the_act_card(bed):
    if bed.floor_asked == "locked":
        assert [_way(bed, text)[0] for text in ("delete ~/old-project", "delete my invoices from my documents")] == ["act_card"] * 2


@pytest.mark.parametrize("text,things", [
    ("remove the printer", [["printer"]]), ("can you remove my old printer for me", [["old", "printer"]]),
    ("remove nginx, steam and the printer", [["nginx"], ["steam"], ["printer"]]), ("remove steam from my downloads", [["steam"]]),
    ("install steam and remove htop", []), ("find duplicate photos and remove them", []), ("remove", []), ("", []),
    ("remove the app photoshop. thanks", [["photoshop"]]), ("get rid of the printer", [["printer"]]), ("remove file-roller", [["file-roller"]]),
    ("remove 'steam'", [["steam"]]), ("remove node.js", [["node.js"]]),
])
def test_what_a_removal_is_on(text, things):
    from intergen.safety import things_removed
    assert things_removed(text) == things


@pytest.mark.parametrize("behind,its_own", [
    ("bookmark", True), ("app icon", True), ("container", True), ("old playlists", True), ("repositories", True), ("add-ons", True),
    ("", False), ("app", False), ("controller app", False), ("browser", False), ("service", False), ("completely", False),
])
def test_what_a_program_has_and_is_not(behind, its_own):
    from intergen.safety import is_a_programs_own
    assert is_a_programs_own(behind.split()) is its_own


@pytest.mark.parametrize("text,said", [
    ("uninstall the printer", True), ("remove the printer app", True), ("pkm remove printer", True), ("remove the software", True),
    ("remove the printer", False), ("remove the appliance", False), ("remove the programming book", False),
])
def test_a_word_that_says_a_package_is_meant(text, said):
    from intergen.safety import says_a_package_is_meant
    assert says_a_package_is_meant(text) is said
