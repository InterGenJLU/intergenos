"""The routes of the kinds of request, one file a route.

A ROUTE answers one kind of request from the place that knows the answer. It
is one file here, named in ROUTES, with one function:

    answer(router, turn, typed) -> RouteResult | None

``router`` is the conversation's router, ``turn`` the turn as the ladder's
entries share it, ``typed`` its text as it was typed. A route's answer is
given, written to the conversation and recorded as every answer of the walk
is. None says it has no answer, and is always open to it: the walk goes on
without it. So a route that has done anything for a turn answers it, and what
a route runs passes the gates of the router's own dispatch. The files are
loaded with the dispatch's table, behind the router, so a file may import
from it.

WHEN A ROUTE IS ASKED stands in the dispatch's table: a row of a kind
(route_dispatch.KINDS) or of a class (route_dispatch.TABLE) names it.

TO ADD A ROUTE: write its file, name it in ROUTES, and name it in its kind's
row, which stays switched off until the kind is measured on requests that
nobody tuned it on.

THE NAMER is loaded here too: the module route_dispatch.NAMER names, with one
function:

    name_the_kind(text, embedder) -> route_dispatch.Named

``text`` is the turn's text as it was typed, ``embedder`` the product's own (a
list of texts to a list of vectors), or None where none runs.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any

# The routes, a name a file.
ROUTES: tuple[str, ...] = ("disk_usage_probe", "attached_devices", "connection",
                           "printers", "services", "machine_state", "memory_use",
                           "processor_use", "logins", "this_system", "applications", "packages", "account", "web_offer", "manual_page", "files",
                           "disks", "the_assistant", "earlier_run", "crashes")


def _function(module: str, name: str) -> Callable[..., Any]:
    found = getattr(importlib.import_module(module), name, None)
    if not callable(found):
        raise TypeError(f"{module} holds no function {name}")
    return found


def answerer(route: str) -> Callable[..., Any]:
    """The function of a route's file. A name outside ROUTES is refused."""
    if route not in ROUTES:
        raise LookupError(f"{route!r} is no route")
    return _function(f"{__name__}.{route}", "answer")


def namer(module: str) -> Callable[..., Any]:
    """The namer's function, of the module the dispatch's table names."""
    return _function(module, "name_the_kind")


def faults() -> tuple[str, ...]:
    """The routes whose file cannot be loaded; () where all can. A file may
    raise anything as it is loaded."""
    return tuple(filter(None, (_fault(f"the route {route}", answerer, route)
                               for route in ROUTES)))


def namer_fault(module: str | None) -> str | None:
    """Why the namer's module cannot be loaded; None where it can, or where
    none is set. It is no fault of the table: the classes are named without
    it, and only no kind is followed."""
    return None if module is None else _fault(f"the namer {module}", namer, module)


def _fault(said: str, load: Callable[[str], Any], name: str) -> str | None:
    try:
        load(name)
    except Exception as error:  # noqa: BLE001
        return f"{said} cannot be loaded: {type(error).__name__}: {error}"
    return None
