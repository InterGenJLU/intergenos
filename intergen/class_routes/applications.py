"""The route of the applications of a kind: which browser, office suite or
video player is here. What an application is, its own desktop entry says, by
the categories of the freedesktop menu specification, and what it opens by the
types it names: no list of programs stands here. The entries are those that
the product's own list of applications reads (tools.open_application)."""

from __future__ import annotations

from intergen.class_routes import asked, packages
from intergen.package_questions import RecordUnreadable
from intergen.tools.open_application import OpenApplicationTool, _entry_bytes

_BESIDE = "what which what's installed on called name names"
_OFFICE = ("suite", "program", "app", "application", "package")
# A kind: what one is called, and several; the phrases a person says; and what
# its entry holds, one of the sets of categories whole, or the type it opens.
_KINDS = (
    ("a file manager", "file managers", ("file manager", "file browser", "file explorer"), ({"FileManager"},)),
    ("a web browser", "web browsers", ("web browser", "internet browser", "browser"), ({"WebBrowser"},)),
    ("a part of an office suite", "parts of an office suite", tuple(f"office {what}" for what in _OFFICE),
     ({"WordProcessor"}, {"Spreadsheet"}, {"Presentation"})),
    ("a word processor", "word processors", ("word processor",), ({"WordProcessor"},)),
    ("a video player", "video players", ("video player", "movie player", "film player"), ({"Video", "Player"},)),
    ("a music player", "music players", ("music player", "audio player", "mp3 player"), ({"Audio", "Player"},)),
    ("a media player", "media players", ("media player",), ({"AudioVideo", "Player"},)),
    ("an email client", "email clients", tuple(f"{mail} {what}" for mail in ("email", "mail") for what in ("client", "program", "app")),
     ({"Email"},)),
    ("a text editor", "text editors", ("text editor",), ({"TextEditor"},)),
    ("a PDF viewer", "PDF viewers", ("pdf reader", "pdf viewer"), ({"Viewer", "application/pdf"},)),
    ("a terminal", "terminals", ("terminal", "terminal emulator"), ({"TerminalEmulator"},)),
    ("a calculator", "calculators", ("calculator",), ({"Calculator"},)),
)
_SUBJECTS = tuple((one, phrases, _BESIDE) for one, _several, phrases, _holds in _KINDS)


def _entries() -> list[tuple[str, set[str]]]:
    """Every application a person sees here, with its categories and the types
    it opens. An entry that cannot be read is left out."""
    held = []
    for name, path in OpenApplicationTool()._discover_apps():
        try:
            lines = _entry_bytes(path).decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        start = lines.index("[Desktop Entry]") + 1 if "[Desktop Entry]" in lines else len(lines)
        said = set()
        for line in lines[start:]:
            if line.startswith("["):
                break
            if line.startswith(("Categories=", "MimeType=")):
                said.update(line.partition("=")[2].split(";"))
        held.append((name, said))
    return held


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    about = asked.subject(typed, _SUBJECTS)
    if about is None or " in " in asked.bare(asked.said(typed)):  # "what's in my text editor"
        return None
    several, phrases, holds = next(row[1:] for row in _KINDS if row[0] == about)
    names = sorted({asked.plain(name) for name, said in _entries() if any(kind <= said for kind in holds)}, key=str.lower)
    if names:
        told = (f"One application on this machine is {about}: {names[0]}." if len(names) == 1 else
                f"{len(names)} applications on this machine are {several}: {asked.listed(names)}.")
        return asked.answered(router, turn, told, "applications", *(("application", name) for name in names))
    told = f"No application on this machine calls itself {about}."
    try:
        offered, names = packages._wished(router, router._pkm_record, phrases[0])
        told = f"{told} {offered}"
    except RecordUnreadable:
        pass
    return asked.answered(router, turn, told, "applications", *(("package", name) for name in names))
