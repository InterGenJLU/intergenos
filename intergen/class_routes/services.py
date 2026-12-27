"""The route of the services: whether the ones a person names are running, and
which run at all, from this machine's own service manager
(intergen.readings.unit). A name that is no service is looked for among the
programs that run (intergen.readings.memory).

A STATE IS TOLD OF WHAT IS KNOWN HERE: a service of this machine, a program
that runs, or one of the services people commonly ask after. Of any other name
nothing is said: that no service is called "rootkit" or "spyware" is no sign
that none is there.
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
# "Restart my network" asks for the service that keeps the connections; "is my
# network up" asks after the connection, which another reading answers. So
# these names stand for a service only where it is to be restarted.
_CALLED_TO_RESTART = dict.fromkeys(
    ("network", "networking", "network connection", "internet", "internet connection", "wifi", "wi-fi",
     "wifi connection"), ("NetworkManager",))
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
# Words that stand in a service's place and name none: a part that another
# reading answers, or no thing at all.
_NO_SERVICE = frozenset(
    "what which any other background system running services daemons it that these those they everything anything "
    "something nothing machine computer laptop pc box os internet network wifi bluetooth vpn dns firewall apparmor boot "
    "printer scanner screen monitor sound camera battery fan disk drive time light lights update updates backup backups "
    "website site page i we you he she file files kernel desktop".split())
_SUBJECTS = (
    ("all", ("services", "daemons"), "running run up on active started working healthy ok okay background system what "
                                     "which what's"),
    ("everything", ("what's running", "running processes", "running programs", "running apps", "processes are running",
                    "programs are running", "apps are running", "anything running", "anything else running",
                    "something running", "running anything"), "what which background"),
)


def _named(typed: str) -> tuple[list[str], str] | None:
    """The services a request names and what it asks of them, or None where it
    names none or asks anything more."""
    text = " ".join(re.sub(r"[?!.]+(?=\s|$)", "", typed.lower()).split())
    text = re.sub(r"^(?:(?:hey|so|and|ok|okay|well|please|plaese)[, ]+)+", "", text)
    found = next(filter(None, (form.search(text) for form in _FORMS)), None)
    if found is None or not asked.asks_only(
            asked.said(text[:found.start("names")] + text[found.end("names"):]),
            (*_UP, *_DOWN, "enabled working healthy status state what what's actually all immediately today")):
        return None
    names = []
    for part in re.split(r", ?and | and |, ?", found["names"]):
        bare = [word for word in part.split() if word not in _FILLER | _A_SERVICE]
        name = " ".join(bare)
        if name not in _CALLED and (len(bare) != 1 or name in _NO_SERVICE):
            return None
        names.append(name)
    return names, found.groupdict().get("how") or "status"


def units_called(act: str, name: str) -> tuple[str, ...]:
    """The units an act on a service may mean by a person's name for it, or
    none where that name is no other than the unit's own."""
    name = name.lower()
    return _CALLED.get(name) or (_CALLED_TO_RESTART.get(name, ()) if act == "restart" else ())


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


def _started(row: dict) -> str:
    """Whether a service is set to start with this machine, in words."""
    read = unit.read("/", row["name"])["readings"]
    state = (read[0].get("unit_file_state") if read else "") or "without a setting of its own"
    if state.startswith("enabled"):
        return "is enabled, so it starts with this machine, and it "
    if state in ("disabled", "masked"):
        return f"is {state}, so it does not start with this machine by itself, and it "
    return f"is {state}: other services start it, and it "


def _state(name: str, row: dict, units: dict[str, dict]) -> tuple[str, str]:
    """What a service is called here, and its state in words."""
    called = row["name"].removesuffix(".service")
    if not called.lower().startswith(name):
        called += f" (the {name}{'' if ' ' in name else ' service'})"
    active = row["active_state"]
    if active == "active":
        return called, ("is running" if row["sub_state"] != "exited" else
                        "is active: it did its work at the start and ended, as it is meant to")
    if active == "failed":
        return called, f"has failed; `systemctl status {row['name']}` shows why"
    if active in ("activating", "reloading"):
        return called, "is starting"
    waits = units.get(row["name"].lower().removesuffix(".service") + ".socket", {})
    return called, "is not running" + (
        ", and starts by itself when something asks for it" if waits.get("active_state") == "active" else "")


def _of_the_named(names: list[str], how: str, units: dict[str, dict]) -> str | None:
    """The state of each service that is named, in a sentence. None where a
    name is no service of this machine, no program that runs, and none of the
    services people commonly ask after."""
    told, programs = [], None
    for name in names:
        row = _unit_of(name, units)
        if row is not None:
            called, state = _state(name, row, units)
            if how == "enabled":
                state = _started(row) + state
        else:
            if programs is None:
                programs = [held["name"] for held in memory.read("/")["readings"] if held["kind"] == "program"]
            called = next((held for held in programs if name in (held.lower(), held.lower().rstrip("0123456789."))), None)
            state = "is running, as a program and not as a system service"
            if called is None:
                if name not in walk.ConversationRouter._KNOWN_SERVICES:
                    return None
                called, state = name, ("is not running: this machine has no service of that name, "
                                       "and no program of that name runs")
        told.append((called, state))
    if len(told) > 1 and {state for _called, state in told} == {"is running"}:
        return f"{asked.listed([called for called, _state in told])} are running."
    return "; ".join(f"{called} {state}" for called, state in told) + "."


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


def asks_for_running(typed: str) -> bool:
    """A whole list request, including one that forms a clause of a longer turn."""
    words = asked.said(typed)
    return (" running " in words and asked.holds(words, ("services", "daemons"))
            and asked.holds(words, ("what", "which", "list", "show", "check", "give"))
            and asked.subject(typed, _SUBJECTS) == "all")


_UNNAMED_RESTART = re.compile(
    r"(?:please )?restart (?:it|that|"
    r"(?:(?:the|that) )?(?:(?:stopped|failed|inactive|down) )?(?:one|service|daemon)"
    r"(?: (?:that|which)(?:['’]s| is| has)? (?:stopped|failed|inactive|down|not running))?"
    r"|whichever(?: (?:one|service|daemon))? (?:has |is )?(?:stopped|failed|inactive|down|not running))"
    r"(?: (?:please|now|for me))?[.?!]?", re.I)


def unnamed_restart(text: str) -> bool:
    """A directive with a description or pronoun in place of the unit name."""
    return bool(_UNNAMED_RESTART.fullmatch(" ".join(text.split())))


def list_then_restart(text: str) -> list[str] | None:
    """Two local clauses, even across a sentence boundary. Keep both as typed."""
    if "restart" not in text.lower():
        return None
    parts = re.split(r"(?:[.;?!,]\s*|(?<!\s)\s+)(?:(?:and(?: then)?|then)\s+)?"
                     r"(?=(?:please\s+)?restart\b)", text.strip(), flags=re.I)
    if (len(parts) == 2 and unnamed_restart(parts[1])
            and asks_for_running(parts[0])):
        return parts
    return None


def running_list() -> str:
    """Keep the original unit names and states. Failed reads give no count."""
    result = unit.listed("/")
    if result["status"] != "ok" or result["errors"] or not result["readings"]:
        return "I couldn't read the running services from the system service manager."
    names = running({row["name"]: row for row in result["readings"]
                     if row["active_state"] == "active"})
    if not names:
        return "No system services are running."
    return f"Running system services ({len(names)}): {', '.join(map(asked.plain, names))}."


def of_this_machine() -> dict[str, dict] | None:
    """Every loaded unit by its name in lower case; None where they were not read."""
    result = unit.listed("/")
    if result["errors"] or not result["readings"]:
        return None
    return {row["name"].lower(): row for row in result["readings"]}


def _of_all(words: str, units: dict[str, dict]) -> str:
    """How many services run and what has failed, with their names where the
    request asks which."""
    up, down = running(units), failed(units)
    told = f"{len(up)} system services are running on this machine"
    if asked.yes_or_no(words):
        return f"{told}, and {down or 'none has failed.'}"
    return f"{told}: {', '.join(up)}. {down or 'None has failed.'}"


def _of_everything(units: dict[str, dict]) -> str | None:
    """The programs and the services that run."""
    programs = [f"{row['name']} ({asked.gib(row['memory_bytes'])})"
                for row in memory.read("/")["readings"] if row["kind"] == "program"]
    if not programs:
        return None
    return (f"{len(programs)} programs are running on this machine. These hold the most memory: "
            f"{', '.join(programs[:8])}. {_of_all('', units)}")


# What is asked next of a thing that was just named, in words that leave its name out: whether it runs, or starts by itself.
_IT = r"(?:it|that|this|(?:the|that|this) (?:one|service|daemon|server|app|application|program))"
_NEXT = (("enabled", re.compile(rf"^(?:is {_IT} (?:still |already |even )?enabled|does {_IT} (?:start|run) (?:by itself|automatically|"
                                r"at (?:boot|startup|start)|on (?:boot|startup)|when (?:i|the (?:machine|computer|system)) (?:starts?|boots?)))$")),
         ("running", re.compile(rf"^(?:is {_IT} (?:still |already |even |currently |actually )?(?:running|active|up|started)"
                                r"(?: (?:now|again|right now|at the moment))?)$")))


def next_ask(typed: str) -> str | None:
    """What a request that leaves the name out asks of the thing just named;
    None where it is no such request."""
    return next((how for how, form in _NEXT if form.search(asked.in_short(typed))), None)


def of_it(router, turn, how: str, name: str):  # noqa: ANN001, ANN201
    """The answer to such a request, with the name that the talk gives. Where
    nothing here has that name, that is said of a name in one word: a program
    can run by another one than its package's."""
    result = answer(router, turn, f"is {name.lower()} {how}")
    if result is not None or " " in name or not of_this_machine():
        return result
    return asked.answered(router, turn, f"No service and no program named {name} is running on this machine right now.",
                          "services", ("service", name))


def _names_told(named: list[str], units: dict[str, dict]) -> list[tuple[str, str]]:
    """The services an answer names, by their units where they have one."""
    rows = [(name, _unit_of(name, units)) for name in named]
    return [("service", row["name"].removesuffix(".service") if row else name) for name, row in rows]


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    about = asked.subject(typed, _SUBJECTS)
    named = None if about else _named(typed)
    if about is None and named is None:
        return None
    told, names = asked.ran_nothing(router, "which services are running"), []
    if told is None:
        units = of_this_machine()
        if units is None:
            return None
        told = (_of_the_named(*named, units) if named else
                _of_all(asked.said(typed), units) if about == "all" else _of_everything(units))
        names = _names_told(named[0] if named else [
            row["name"] for row in units.values() if row["active_state"] == "failed"], units)
    return told and asked.answered(router, turn, told, "services", *names)
