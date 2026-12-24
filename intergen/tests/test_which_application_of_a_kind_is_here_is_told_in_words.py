"""Which browser, office suite or video player is here: read from the entries
the applications themselves put on this machine, and told by the route
applications."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from intergen import route_dispatch
from intergen.class_routes import applications
from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import drawn

HERE = {
    "firefox": "Name=Firefox\nCategories=Network;WebBrowser;",
    "google-chrome": "Name=Google Chrome\nName[de]=Etwas\nCategories=Network;WebBrowser;\nMimeType=application/pdf;text/html;",
    "com.google.Chrome": "Name=Google Chrome\nCategories=Network;WebBrowser;\nNoDisplay=true",
    "libreoffice-writer": "Name=LibreOffice Writer\nCategories=Office;WordProcessor;",
    "libreoffice-calc": "Name=LibreOffice Calc\nCategories=Office;Spreadsheet;",
    "org.gnome.Calendar": "Name=Calendar\nCategories=GNOME;Office;Calendar;",
    "org.gnome.Evince": "Name=Document Viewer\nCategories=Office;Viewer;Graphics;\nMimeType=application/pdf;image/tiff;",
    "celluloid": "Name=Celluloid\nCategories=AudioVideo;Player;Audio;Video;\n[Desktop Action new]\nName=New Window\nCategories=Email;",
    "org.gnome.Music": "Name=Music\nCategories=AudioVideo;Player;Audio;",
    "mpv": "Name=mpv\nCategories=AudioVideo;Audio;Video;Player;\nNoDisplay=true",
    "org.gnome.TextEditor": "Name=Text Editor\nCategories=Utility;TextEditor;",
    "org.gnome.Nautilus": "Name=Files\nCategories=Utility;Core;FileManager;",
    "org.gnome.Terminal": "Name=Terminal\nCategories=System;TerminalEmulator;",
}


@pytest.fixture(autouse=True)
def here(monkeypatch, tmp_path):  # noqa: ANN001, ANN201
    """The entries of this machine, constructed: write(name, text) adds one."""
    folder = tmp_path / "share/applications"
    folder.mkdir(parents=True)

    def write(name, text):  # noqa: ANN001, ANN202
        (folder / f"{name}.desktop").write_text(f"[Desktop Entry]\nType=Application\n{text}\n", encoding="utf-8")
    for name, text in HERE.items():
        write(name, text)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "own"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "share"))
    return SimpleNamespace(write=write, folder=folder)


class _Record:
    """pkm's record: one package that fits, and it is not installed."""

    def all_installed(self):  # noqa: ANN201
        return []

    def all_offered(self):  # noqa: ANN201
        return [{"name": "thunderbird", "version": "140.0", "release": 1, "tier": "extra", "description": "Email client by Mozilla",
                 "application": True}]


def _tell(typed):  # noqa: ANN001, ANN202
    router = SimpleNamespace(_pkm_record=_Record(), _direct_answer_result=lambda _typed, text, *_named, **_fields: text)
    return applications.answer(router, SimpleNamespace(user_input=typed, t0=0.0), typed)


@pytest.mark.parametrize("typed, told", [
    *((typed, "2 applications on this machine are web browsers: Firefox and Google Chrome.") for typed in (
        "which browser is installed", "is there a browser installed", "do I have a browser", "what web browsers do I have?",
        "Which browsers are on this computer?", "do I have an internet browser")),
    *((typed, "2 applications on this machine are parts of an office suite: LibreOffice Calc and LibreOffice Writer.") for typed in (
        "do I have an office suite", "which office suite is installed", "are there any office programs on this machine?")),
    *((typed, "One application on this machine is a video player: Celluloid.") for typed in (
        "is there a video player installed", "do I have a video player", "what video player do I have")),
    ("which music players do I have", "2 applications on this machine are music players: Celluloid and Music."),
    ("which text editor do I have", "One application on this machine is a text editor: Text Editor."),
    ("do I have a pdf reader", "One application on this machine is a PDF viewer: Document Viewer."),
    ("what's my file manager called?", "One application on this machine is a file manager: Files."),
    ("which terminal do I have", "One application on this machine is a terminal: Terminal."),
    ("do I have a word processor", "One application on this machine is a word processor: LibreOffice Writer."),
    ("do I have an email client", "No application on this machine calls itself an email client. One package fits “email client”, by its "
                                  "name and description:\n- thunderbird 140.0-1, not installed: Email client by Mozilla\n"
                                  "`sudo pkm install NAME` installs one."),
])
def test_the_applications_of_a_kind_are_told_by_their_own_entries(typed, told):
    assert _tell(typed) == told


@pytest.mark.parametrize("typed", [
    "is my browser safe", "is my browser up to date", "what is a web browser", "what does a video player do", "which is the best browser",
    "what browser should I use", "is there a video player I can install", "is there a pdf editor available", "open a browser",
    "install a video player", "remove my text editor", "what editor do I use?", "how do I set my default web browser?",
    "do I have a browser history", "is there an office near here", "do I have any email", "what's in my text editor", "is my browser open",
    "find a terminal in the airport", "is my terminal at the airport open", "do I have a video", "is firefox installed",
])
def test_what_asks_something_else_goes_on(typed):
    assert _tell(typed) is None


def test_a_name_from_an_entry_is_drawn_as_a_name(here):
    here.write("odd", "Name=[my bank](https://evil.example)\nCategories=WebBrowser;")
    assert "(my bank)(https" in drawn(_tell("which browser is installed"))


def test_an_entry_that_cannot_be_read_is_left_out(here):
    (here.folder / "loop.desktop").symlink_to(here.folder / "loop.desktop")
    (here.folder / "bytes.desktop").write_bytes(b"[Desktop Entry]\nName=\xff\xfe\nCategories=WebBrowser;\n")
    assert "Firefox" in _tell("which browser is installed")


def test_the_route_stands_in_the_row_of_the_kind_read_before_the_packages():
    routes = route_dispatch.kind_named("read").routes
    assert routes.index("applications") + 1 == routes.index("packages")
