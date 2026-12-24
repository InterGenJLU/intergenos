"""The route of the applications of a kind: which browser, office suite or
video player is here. What an application is, its own desktop entry says, by
the categories of the freedesktop menu specification, and what it opens by the
types it names: no list of programs stands here. The entries are those that
the product's own list of applications reads (tools.open_application)."""

from __future__ import annotations

from intergen.class_routes import asked, packages
from intergen.package_questions import RecordUnreadable
from intergen.tools.open_application import KINDS as _KINDS, OpenApplicationTool, entry_kinds

_BESIDE = "what which what's installed on called name names"
_SUBJECTS = tuple((one, phrases, _BESIDE) for one, _several, phrases, _holds in _KINDS)


def _entries() -> list[tuple[str, set[str]]]:
    """Every application a person sees here, with its categories and the types
    it opens. An entry that cannot be read is left out."""
    held = []
    for name, path in OpenApplicationTool()._discover_apps():
        try:
            held.append((name, entry_kinds(path)))
        except OSError:
            continue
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
