# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An application that is here opens by its own name, and by the names people
call it.

"Open chrome" opened Google Chrome and "open google chrome" was refused ("I'm
not able to do that for you"): the open route claimed about twenty listed
names, and every other application of the machine was refused on the locked
floor and left to the model on the native one. "Run <application>" read this
machine's own menu already; open, launch and start read it as well, and the
tool finds an application by what else it is called ("vs code", "mozilla
firefox", "the chrome browser"). "Open the browser" and "open the file manager"
were claimed and nothing was found for them: a kind opens the one application
whose own entry says it is of that kind, and where there are several the person
is asked which. "Open sound settings" opens that page, by the entry the page
has though no menu shows it.

Each request goes through route() on both floors, over a menu stated here; the
tool is the real one, with its start replaced, so nothing is launched.
"""

from __future__ import annotations

from contextlib import ExitStack
from unittest import mock

import pytest

from intergen import router
from intergen.interfaces.types import ToolResult
from intergen.tests import whole_exchange_on_this_machine as machine
from intergen.tools.open_application import OpenApplicationTool

THE_MODELS = "The model said this sentence and nothing else."
# An entry's file and the name it shows, as the applications themselves ship them.
MENU = {
    "google-chrome": "Google Chrome", "firefox": "Firefox", "code": "Visual Studio Code",
    "org.gnome.SystemMonitor": "System Monitor", "org.gnome.baobab": "Disk Usage Analyzer",
    "org.gnome.Rhythmbox3": "Rhythmbox", "org.gnome.Weather": "Weather", "org.gnome.Nautilus": "Files",
    "org.gnome.seahorse.Application": "Passwords and Keys", "transmission-gtk": "Transmission",
    "libreoffice-startcenter": "LibreOffice", "libreoffice-writer": "LibreOffice Writer", "timeshift-gtk": "Timeshift",
    "org.gnome.Terminal": "Terminal", "org.gnome.Maps": "Maps", "gimp": "GNU Image Manipulation Program",
    "cups": "Manage Printing", "org.gnome.Calculator": "Calculator", "thunderbird": "Thunderbird Mail",
    "org.gnome.Settings": "Settings", "org.intergenos.InterGenPanel": "InterGen",
}
# The pages of the settings, as their entries hold them; no menu shows one.
PAGES = {
    "bluetooth": ("Bluetooth", "share;sharing;bluetooth;"), "display": ("Displays", "Projector;Screen;Resolution;Monitor;"),
    "keyboard": ("Keyboard", "Shortcut;Input;Volume;"), "mouse": ("Mouse & Touchpad", "Trackpad;Pointer;Click;"),
    "power": ("Power", "Suspend;Battery;Brightness;Monitor;"), "sound": ("Sound", "Microphone;Volume;Bluetooth;Audio;Input;"),
    "wifi": ("Wi-Fi", "Network;Wireless;Wi-Fi;"), "printers": ("Printers", "Printer;Queue;"),
}
# What kind each is, by the categories of its own entry.
KINDS = {
    "google-chrome": "Network;WebBrowser;", "firefox": "Network;WebBrowser;", "org.gnome.Nautilus": "GNOME;Utility;Core;FileManager;",
    "org.gnome.Rhythmbox3": "GNOME;AudioVideo;Audio;Player;", "libreoffice-writer": "Office;WordProcessor;", "thunderbird": "Network;Email;",
    "org.gnome.Terminal": "GNOME;System;TerminalEmulator;",
}
UNITS = ("sshd", "cups")
CHROME = "Google Chrome"
CODE = "Visual Studio Code"


class Machine:
    """One router a floor, over the menu of ``names``."""

    def __init__(self, locked):  # noqa: ANN001
        self.locked, self.opened, self.calls = locked, [], []
        self.router = machine.router_without_a_model(locked=locked)
        self._really = self.router._tools.execute
        self.router._tools.execute = self._execute

    def _execute(self, call, **kw):  # noqa: ANN001, ANN003, ANN202
        self.calls.append((call.name, dict(call.arguments)))
        if call.name == "open_application":
            return self._really(call, **kw)
        return ToolResult(call_id=call.call_id, name=call.name, content="done")

    def _start(self, shown, _path):  # noqa: ANN001, ANN202
        self.opened.append(shown)
        return ToolResult(call_id="", name="open_application", content=f"Launched {shown}", success=True)

    def say(self, *turns):  # noqa: ANN002, ANN201
        """The last turn of a new conversation: its answer, with what it opened and called."""
        self.router.reset_conversation_state()
        with mock.patch.object(OpenApplicationTool, "_start", lambda _tool, shown, path: self._start(shown, path)):
            for turn in turns:
                self.opened.clear()
                self.calls.clear()
                machine.the_model_drafts(self.router, THE_MODELS, locked=self.locked)
                result = self.router.route(turn)
        return result


def _write(directory, names):  # noqa: ANN001, ANN202
    entries = directory / "applications"
    entries.mkdir(parents=True, exist_ok=True)
    for file, shown in names.items():
        (entries / f"{file}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={shown}\nExec=true\nCategories={KINDS.get(file, '')}\n")
    for page, (shown, words) in PAGES.items():
        (entries / f"gnome-{page}-panel.desktop").write_text(
            f"[Desktop Entry]\nName={shown}\nExec=true\nNoDisplay=true\nKeywords={words}\nType=Application\n")


@pytest.fixture(scope="module")
def menus(tmp_path_factory):  # noqa: ANN001, ANN201
    """The menu stated above, and the same one without Google Chrome."""
    whole, less = tmp_path_factory.mktemp("menu"), tmp_path_factory.mktemp("less")
    _write(whole, MENU)
    _write(less, {file: shown for file, shown in MENU.items() if shown != CHROME})
    return {"whole": whole, "less": less}


@pytest.fixture(scope="module")
def floors(tmp_path_factory):  # noqa: ANN001, ANN201
    acts = router.ConversationRouter._act_on_resolved
    held = {locked: Machine(locked) for locked in (True, False)}

    def unit(name, user_mode=False):  # noqa: ANN001, ANN202
        plain = name.removesuffix(".service")
        return ("known", f"{plain}.service", "") if plain in UNITS and not user_mode else ("unknown", "", "no such unit")
    with ExitStack() as stack:
        for one in held.values():
            stack.enter_context(machine.this_machine(one.router, route=True))
        stack.enter_context(mock.patch.object(router.ConversationRouter, "_act_on_resolved", acts))
        stack.enter_context(mock.patch.object(router.ConversationRouter, "_read_service_unit", staticmethod(unit)))
        yield held


@pytest.fixture(params=[True, False], ids=["locked", "native"])
def here(request, floors, menus, monkeypatch, tmp_path):  # noqa: ANN001, ANN201
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(menus["whole"]))
    return floors[request.param]


@pytest.fixture
def without_chrome(here, menus, monkeypatch):  # noqa: ANN001, ANN201
    monkeypatch.setenv("XDG_DATA_DIRS", str(menus["less"]))
    return here


@pytest.mark.parametrize(("request_said", "opened"), [
    ("open google chrome", CHROME), ("launch google chrome", CHROME), ("start google chrome", CHROME),
    ("open up google chrome", CHROME), ("can you open google chrome", CHROME), ("Open Google Chrome.", CHROME),
    ("please open google chrome for me", CHROME), ("could you launch google chrome please", CHROME),
    ("open the google chrome app", CHROME), ("open the google chrome browser", CHROME), ("open chrome browser", CHROME),
    ("open system monitor", "System Monitor"), ("open the system monitor", "System Monitor"),
    ("open disk usage analyzer", "Disk Usage Analyzer"), ("open passwords and keys", "Passwords and Keys"),
    ("open seahorse", "Passwords and Keys"), ("open rhythmbox", "Rhythmbox"), ("open weather", "Weather"), ("launch timeshift", "Timeshift"),
    ("open transmission", "Transmission"), ("open maps", "Maps"),
    # "Start" is the services' word as well, and these are no service's names.
    ("start rhythmbox", "Rhythmbox"), ("start timeshift", "Timeshift"), ("start transmission", "Transmission"),
    # What else people call it.
    ("open mozilla firefox", "Firefox"), ("open the firefox browser", "Firefox"), ("open visual studio code", CODE),
    ("open vs code", CODE), ("open vscode", CODE), ("launch vs code", CODE), ("open libre office", "LibreOffice"),
    ("run vs code", CODE), ("run chrome", CHROME),
])
def test_an_application_that_is_here_opens(here, request_said, opened):  # noqa: ANN001
    result = here.say(request_said)
    assert here.opened == [opened], (result.source, result.text, here.calls)
    assert THE_MODELS not in result.text


@pytest.mark.parametrize(("request_said", "opened"), [
    ("open the file manager", "Files"), ("open my file manager", "Files"), ("open the music player", "Rhythmbox"),
    ("open the email client", "Thunderbird Mail"), ("open my email", "Thunderbird Mail"), ("open a terminal", "Terminal"),
    ("open the word processor", "LibreOffice Writer"), ("can you open the file manager please", "Files"),
    ("could you open my file manager", "Files"), ("can you open the terminal", "Terminal"),
])
def test_a_kind_opens_the_one_application_of_it(here, request_said, opened):  # noqa: ANN001
    result = here.say(request_said)
    assert here.opened == [opened], (result.source, result.text, here.calls)


@pytest.mark.parametrize(("request_said", "opened"), [
    ("open sound settings", "Sound"), ("open the bluetooth settings", "Bluetooth"), ("open wifi settings", "Wi-Fi"),
    ("open wi-fi settings", "Wi-Fi"), ("show display settings", "Displays"), ("open my printer settings", "Printers"),
    ("open the mouse and touchpad settings", "Mouse & Touchpad"), ("open touchpad settings", "Mouse & Touchpad"),
    ("can you open the sound settings please", "Sound"),
    # A word the page's own entry holds beside its name, and one that several pages hold.
    ("open battery settings", "Power"), ("open volume settings", "Sound"), ("open screen settings", "Displays"),
])
def test_a_page_of_the_settings_opens(here, request_said, opened):  # noqa: ANN001
    result = here.say(request_said)
    assert here.opened == [f"{opened} settings"], (result.source, result.text, here.calls)


def test_a_page_the_settings_do_not_have_is_told_so(here):  # noqa: ANN001
    result = here.say("open firewall settings")
    assert not here.opened and "no installed application matches 'firewall settings'" in result.text


@pytest.mark.parametrize("request_said", ["open the browser", "open my browser", "open a web browser", "launch the web browser"])
def test_the_one_browser_opens(without_chrome, request_said):  # noqa: ANN001
    without_chrome.say(request_said)
    assert without_chrome.opened == ["Firefox"]


@pytest.mark.parametrize("request_said", ["open the browser", "open my browser", "open a web browser"])
def test_several_of_a_kind_are_asked_which(here, request_said):  # noqa: ANN001
    result = here.say(request_said)
    assert not here.opened and not here.calls
    assert result.text == ("2 applications on this machine are web browsers: Firefox and Google Chrome. "
                           "Which one would you like me to open?")


@pytest.mark.parametrize(("answer", "opened"), [
    ("firefox", "Firefox"), ("Google Chrome", CHROME), ("chrome", CHROME), ("google chrome please", CHROME), ("open firefox", "Firefox"),
])
def test_the_answer_to_which_one_opens_it(here, answer, opened):  # noqa: ANN001
    result = here.say("open the browser", answer)
    assert here.opened == [opened], (result.source, result.text, here.calls)


def test_a_kind_that_no_application_is_of_is_told_so(here):  # noqa: ANN001
    result = here.say("open the pdf viewer")
    assert not here.opened
    assert "no installed application matches 'pdf viewer'" in result.text


@pytest.mark.parametrize("name", ["chrome", "google chrome", "the google chrome browser"])
def test_one_that_is_not_here_is_told_the_same_by_each_name(without_chrome, name):  # noqa: ANN001
    result = without_chrome.say(f"open {name}")
    assert not without_chrome.opened
    assert "no installed application matches" in result.text, (result.source, result.text)


@pytest.mark.parametrize(("request_said", "opened"), [
    ("open chrome", CHROME), ("open firefox", "Firefox"), ("open the terminal", "Terminal"), ("open files", "Files"),
    ("run gimp", "GNU Image Manipulation Program"), ("open libreoffice writer", "LibreOffice Writer"),
    ("open the calculator", "Calculator"), ("open settings", "Settings"), ("open the settings", "Settings"),
])
def test_what_opened_before_opens_still(here, request_said, opened):  # noqa: ANN001
    here.say(request_said)
    assert here.opened == [opened]


@pytest.mark.parametrize("request_said", [
    "open the door", "open a new tab", "open google", "open google maps in the browser", "rhythmbox", "google chrome",
    "what is google chrome", "close google chrome", "is google chrome installed", "run uptime", "open /etc/hosts",
    "start sshd", "start cups", "install rhythmbox", "how do i open google chrome", "don't open google chrome",
    "show weather", "start the weather forecast", "open maps and weather", "can you open files", "can you read files", "open the application",
])
def test_nothing_opens_that_was_not_asked_for(here, request_said):  # noqa: ANN001
    here.say(request_said)
    assert not here.opened


@pytest.mark.parametrize("name", ["sshd", "cups"])
def test_a_service_starts_as_a_service(here, name):  # noqa: ANN001
    """An application may bear a service's name ("cups" is an entry's file here): the service is what "start" names."""
    here.say(f"start {name}")
    assert here.calls == [("manage_services", {"action": "start", "service": f"{name}.service"})]


def test_the_assistants_own_service_is_no_launch(here):  # noqa: ANN001
    """The panel's entry bears the name of the service this assistant runs in, whose switch stays in the person's hands."""
    here.say("start intergen")
    assert not here.opened
    here.say("open intergen")
    assert here.opened == ["InterGen"]


class TestTheToolItself:
    """A call the model makes by itself finds the application as well."""

    @pytest.fixture(autouse=True)
    def _menu(self, menus, monkeypatch, tmp_path):  # noqa: ANN001, ANN202
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "home"))
        monkeypatch.setenv("XDG_DATA_DIRS", str(menus["whole"]))

    @pytest.mark.parametrize(("name", "shown"), [
        ("VS Code", CODE), ("vscode", CODE), ("Mozilla Firefox", "Firefox"), ("Chrome browser", CHROME), ("chrome", CHROME),
        ("Libre Office", "LibreOffice"), ("LibreOffice", "LibreOffice"), ("writer", "LibreOffice Writer"), ("Google Chrome", CHROME),
    ])
    def test_it_finds_an_application_by_what_people_call_it(self, name, shown):  # noqa: ANN001
        tool, opened = OpenApplicationTool(), []
        with mock.patch.object(tool, "_start", lambda what, _path: opened.append(what)):
            tool.execute({"name": name})
        assert opened == [shown]

    def test_a_name_that_fits_several_opens_none_and_names_them(self):
        tool, opened = OpenApplicationTool(), []
        with mock.patch.object(tool, "_start", lambda what, _path: opened.append(what)):
            result = tool.execute({"name": "browser"})
        assert not opened and not result.success and not result.executed
        assert "Firefox, Google Chrome" in result.content
        # The refusal is told to the person, and an entry's own text is not part of it.
        assert result.refusal == "2 installed applications match 'browser', and one is to be named"

    def test_two_entries_that_show_one_name_are_one_application(self, tmp_path, monkeypatch):  # noqa: ANN001
        for place in ("own", "system"):
            _write(tmp_path / place, {"firefox": "Firefox"} if place == "own" else {"firefox": "Firefox", "google-chrome": "Firefox"})
        monkeypatch.setenv("XDG_DATA_DIRS", f"{tmp_path / 'own'}:{tmp_path / 'system'}")
        ((shown, entry),) = OpenApplicationTool().applications_called("browser")
        assert (shown, entry.parent.parent.name) == ("Firefox", "own")

    def test_a_page_already_shown_is_the_settings_own_instance(self):
        """The settings run as one instance: a second start of a page hands over to it and ends at once."""
        tool, asked = OpenApplicationTool(), []
        shown, entry = tool.installed_application_named("sound settings")

        def ran(command, **_kw):  # noqa: ANN001, ANN003, ANN202
            asked.append(command[-1])
            return mock.Mock(stdout="b true\n")
        with mock.patch("intergen.tools.open_application.subprocess.run", ran):
            assert tool._instance_running(entry) and asked == ["org.gnome.Settings"]
            assert not tool._instance_running(entry.with_name("google-chrome.desktop"))
        assert shown == "Sound settings"

    def test_the_name_an_entry_shows_comes_before_another_entrys_file(self, tmp_path, monkeypatch):  # noqa: ANN001
        _write(tmp_path / "two", {"a.notes": "Reminders", "z.other": "Notes"})
        monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "two"))
        assert OpenApplicationTool().installed_application_named("notes")[0] == "Notes"
