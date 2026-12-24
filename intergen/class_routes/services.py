"""The route of the services: whether the ones a person names are running, and
which run at all, from this machine's own service manager
(intergen.readings.unit). A name that is no service is looked for among the
programs that run (intergen.readings.memory).
"""

from __future__ import annotations

import re

from intergen import router as walk
from intergen.class_routes import asked
from intergen.readings import memory, unit
from intergen.tools.manage_services import canonical_service

# What a person calls a service, where it is not the unit's name.
_CALLED = {"print spooler": ("cups",), "spooler": ("cups",), "print": ("cups",),
           "printing": ("cups",), "network manager": ("NetworkManager",),
           "cron": ("cron", "crond", "fcron")}
_UP = ("running", "up", "active", "on", "started", "alive")
_DOWN = ("down", "stopped", "dead", "failed", "inactive")
_HOW = f"(?P<how>{'|'.join((*_UP, *_DOWN, 'enabled', 'working', 'healthy', 'okay', 'ok'))})(?: and running)?"
_THINGS = r"(?P<names>[a-z0-9][\w.@:+-]*(?:(?:, ?and |, ?| )[a-z0-9][\w.@:+-]*){0,9}?)"
_WHEN = (r"(?: (?:right now|now|immediately|currently|at the moment|here|today|please"
         r"|(?:on|in) (?:my|this|the) (?:machine|computer|system|laptop|pc|box)))*$")
_FORMS = tuple(re.compile(form) for form in (
    rf"(?:^|\b(?:if|whether) )(?:is|are) {_THINGS} (?:currently |still |actually |all )?{_HOW}{_WHEN}",
    rf"\b(?:if|whether) {_THINGS} (?:is|are) {_HOW}{_WHEN}",
    rf"^{_THINGS} (?:is|are) {_HOW}{_WHEN}",
    rf"\b(?:status|state) of {_THINGS}{_WHEN}",
    rf"^check (?:on )?{_THINGS}{_WHEN}"))
_FILLER = frozenset("my the a an this your both all of".split())
_A_SERVICE = frozenset("service daemon server".split())
_SERVICES = frozenset("services daemons".split())
# Beside the word services these name none of them: every service is meant.
_EVERY = frozenset("what which any other background system running".split())
# Words that stand in a service's place and name none: a part that another
# reading answers, or no thing at all.
_NO_SERVICE = _EVERY | _SERVICES | frozenset(
    "it that these those they everything anything something nothing machine computer laptop pc box os "
    "internet network wifi bluetooth vpn dns firewall apparmor boot printer scanner screen monitor sound "
    "camera battery fan disk drive time light lights update updates backup backups website site page i we "
    "you he she file files kernel desktop".split())
_LISTED = ("running services", "services running", "active services", "list services", "my services")
_AT_ALL = ("what's running", "whats running", "what is running", "running processes", "running programs",
           "running apps", "processes are running", "programs are running", "apps are running")
_ANOTHER = ("port", "container", "gpu", "graphics card", "start", "stop", "restart", "failed", "failing")


def _named(typed: str) -> tuple[list[tuple[str, bool]], str] | None:
    """The services a request names, each with whether it is called a service,
    and what it asks of them; no name where it means every service. None where
    it asks after none."""
    text = " ".join(re.sub(r"[?!.]+(?=\s|$)", "", typed.lower()).split())
    text = re.sub(r"^(?:(?:hey|so|and|ok|okay|well|please|plaese)[, ]+)+", "", text)
    found = next(filter(None, (form.search(text) for form in _FORMS)), None)
    if found is None:
        return None
    names = []
    for part in re.split(r", ?and | and |, ?", found["names"]):
        words = [word for word in part.split() if word not in _FILLER]
        bare = [word for word in words if word not in _A_SERVICE | _SERVICES]
        name = " ".join(bare)
        if _SERVICES & set(words) and set(bare) <= _EVERY:
            return [], "all"
        if name not in _CALLED and (len(bare) != 1 or name in _NO_SERVICE):
            return None
        names.append((name, len(bare) < len(words)))
    return names, found.groupdict().get("how") or "status"


def _unit_of(name: str, units: dict[str, dict]) -> dict | None:
    """The service of a name as the manager has it, or None where it has none:
    by the name itself, or with the d or the word daemon such names end in."""
    for first in _CALLED.get(name, (canonical_service(name),)):
        for ending in ("", "d", "-daemon"):
            wanted = f"{first.removesuffix('.service')}{ending}.service"
            row = units.get(wanted.lower())
            if row is not None and row["load_state"] != "not-found":
                return row
            result = unit.read("/", wanted)
            if result["errors"]:
                raise ValueError(f"{wanted}: {result['errors'][0]['error']}")
            if result["readings"]:
                return result["readings"][0]
    return None


def _started(row: dict) -> tuple[bool | None, str]:
    """Whether a service is set to start with this machine, in words."""
    read = unit.read("/", row["name"])["readings"]
    state = (read[0].get("unit_file_state") if read else "") or "without a setting of its own"
    if state.startswith("enabled"):
        return True, "is enabled, so it starts with this machine, and "
    if state in ("disabled", "masked"):
        return False, f"is {state}, so it does not start with this machine by itself, and "
    return None, f"is {state}: other services start it, and "


def _state(name: str, row: dict, units: dict[str, dict]) -> tuple[bool, str, str]:
    """Whether a service runs, what it is called here, and its state in words."""
    called = row["name"].removesuffix(".service")
    if not called.lower().startswith(name):
        called += f" (the {name}{'' if ' ' in name else ' service'})"
    active = row["active_state"]
    if active == "active":
        return True, called, ("is running" if row["sub_state"] != "exited" else
                              "is active: it did its work at the start and ended, as it is meant to")
    if active == "failed":
        return False, called, f"has failed; `systemctl status {row['name']}` shows why"
    if active in ("activating", "reloading"):
        return False, called, "is starting"
    waits = units.get(row["name"].lower().removesuffix(".service") + ".socket", {})
    return False, called, "is not running" + (
        ", and starts by itself when something asks for it" if waits.get("active_state") == "active" else "")


def _of_the_named(names: list[tuple[str, bool]], how: str, units: dict[str, dict]) -> str | None:
    """The state of each service that is named, in a sentence. None where a
    name is no service, no program that runs, and not called a service."""
    good, told, programs = [], [], None
    for name, called_a_service in names:
        row = _unit_of(name, units)
        if row is not None:
            runs, called, state = _state(name, row, units)
            if how == "enabled":
                runs, starts = _started(row)
                state = starts + "it " + state
        else:
            if programs is None:
                programs = [held["name"] for held in memory.read("/")["readings"] if held["kind"] == "program"]
            called = next((held for held in programs if name in (held.lower(), held.lower().rstrip("0123456789."))), None)
            runs, state = called is not None, "is running, as a program and not as a system service"
            if called is None:
                if not (called_a_service or how == "running"
                        or name in walk.ConversationRouter._KNOWN_SERVICES):
                    return None
                called, state = name, ("is not running: this machine has no service of that name, "
                                       "and no program of that name runs")
        good.append(runs)
        told.append((called, state))
    opening = ""
    if len(set(good)) == 1 and good[0] is not None and how in (*_UP, *_DOWN, "enabled"):
        opening = "Yes. " if good[0] != (how in _DOWN) else "No. "
    if len(told) > 1 and {state for _called, state in told} == {"is running"}:
        return f"{opening}{asked.listed([called for called, _state in told])} are running."
    return opening + "; ".join(f"{called} {state}" for called, state in told) + "."


def failed(units: dict[str, dict]) -> str:
    """A sentence on the units the manager marks as failed; empty where none is."""
    names = [row["name"] for row in units.values() if row["active_state"] == "failed"]
    if not names:
        return ""
    if len(names) == 1:
        return f"{names[0]} has failed; `systemctl status {names[0]}` shows why."
    return f"{len(names)} have failed: {asked.listed(names)}; `systemctl status NAME` shows why."


def running(units: dict[str, dict]) -> list[str]:
    """The services that run, by name."""
    return [row["name"].removesuffix(".service") for row in units.values()
            if row["name"].endswith(".service") and row["sub_state"] == "running"]


def of_this_machine() -> dict[str, dict] | None:
    """Every loaded unit by its name in lower case; None where they were not read."""
    result = unit.listed("/")
    if result["errors"] or not result["readings"]:
        return None
    return {row["name"].lower(): row for row in result["readings"]}


def _of_all(words: str, units: dict[str, dict]) -> str:
    """Whether the services run, or which do."""
    up, down = running(units), failed(units)
    told = f"{len(up)} services are running on this machine"
    if asked.yes_or_no(words):
        return f"Not all of them: {told}, and {down}" if down else f"Yes: {told}, and none has failed."
    return f"{told}: {', '.join(up)}. {down or 'None has failed.'}"


def _of_everything(units: dict[str, dict]) -> str | None:
    """The programs and the services that run."""
    programs = [f"{row['name']} ({asked.gib(row['memory_bytes'])})"
                for row in memory.read("/")["readings"] if row["kind"] == "program"]
    if not programs:
        return None
    return (f"{len(programs)} programs are running on this machine. These hold the most memory: "
            f"{', '.join(programs[:8])}. {_of_all('', units)}")


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    words = asked.open_words(typed)
    if words is None:
        return None
    named = _named(typed)
    if named is None:
        if asked.holds(words, _ANOTHER):
            return None
        if asked.holds(words, _LISTED):
            named = [], "all"
        elif asked.holds(words, _AT_ALL):
            named = [], "running"
        else:
            return None
    told = asked.ran_nothing(router, "which services are running")
    if told is None:
        units = of_this_machine()
        if units is None:
            return None
        names, how = named
        told = (_of_the_named(names, how, units) if names else
                _of_all(words, units) if how == "all" else _of_everything(units))
    return told and asked.answered(router, turn, told, "services")
