"""The forms of a verb that the keyword tables read, written in one place.

Each table but one maps a form as a person writes it (the -ing form of a verb)
to the verb; ACTION_VERB_FORMS maps each action verb to every form a person
writes it in, and the router reads it. A registration in intents.py hands its tables to the matcher from here
and writes none of its own; any other reader of a verb's forms imports this
module too. It imports nothing of the package, so every module of the package
can read it without an import cycle. Every table is a read-only mapping.

LEADING_FORMS and READ_FORMS name, for each tool, the table its registration
hands to the matcher: the forms a table claims by where they lead a request,
and the forms read as the verb for a request another stage claimed.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

# The forms the run_command table claims by, each read as its verb.
RUN_COMMAND_LEADING_FORMS: Mapping[str, str] = MappingProxyType({
    "executing": "execute",
    "finding": "find",
    "putting": "put",
    "copying": "copy",
    "moving": "move",
})

# The forms the read_file table claims by, each read as its verb.
READ_FILE_LEADING_FORMS: Mapping[str, str] = MappingProxyType({
    "showing": "show",
    "reading": "read",
    "displaying": "display",
    "printing": "print",
    "viewing": "view",
})

# The forms the write_file table claims by, each read as its verb.
WRITE_FILE_LEADING_FORMS: Mapping[str, str] = MappingProxyType({
    "writing": "write",
    "saving": "save",
    "appending": "append",
    "creating": "create",
})

# The forms the manage_packages table claims by, each read as its verb.
PACKAGE_LEADING_FORMS: Mapping[str, str] = MappingProxyType({
    "checking": "check",
    "seeing": "see",
    "finding": "find",
    "getting": "get",
    "grabbing": "grab",
    "fetching": "fetch",
    "giving": "give",
})

# The forms the manage_packages table reads as the verb, and does not claim by.
MANAGE_PACKAGES_READ_FORMS: Mapping[str, str] = MappingProxyType({
    "updating": "update",
})

# The forms the take_screenshot table claims by, each read as its verb.
TAKE_SCREENSHOT_LEADING_FORMS: Mapping[str, str] = MappingProxyType({
    "capturing": "capture",
    "getting": "get",
    "screenshotting": "screenshot",
    "using": "use",
})

# The forms the manage_services table reads as the verb, and does not claim by.
MANAGE_SERVICES_READ_FORMS: Mapping[str, str] = MappingProxyType({
    "starting": "start",
    "enabling": "enable",
    "disabling": "disable",
})

# The forms the web_search table claims by, each read as its verb.
WEB_SEARCH_LEADING_FORMS: Mapping[str, str] = MappingProxyType({
    "looking": "look",
    "finding": "find",
    "doing": "do",
    "running": "run",
    "performing": "perform",
    "making": "make",
    "showing": "show",
})

# The forms the web_search table reads as the verb, and does not claim by.
WEB_SEARCH_READ_FORMS: Mapping[str, str] = MappingProxyType({
    "searching": "search",
})

# The forms the open_application table claims by, each read as its verb.
OPEN_APPLICATION_LEADING_FORMS: Mapping[str, str] = MappingProxyType({
    "opening": "open",
    "launching": "launch",
    "starting": "start",
    "running": "run",
    "showing": "show",
})

# The forms the analyze_file table claims by, each read as its verb.
ANALYZE_FILE_LEADING_FORMS: Mapping[str, str] = MappingProxyType({
    "explaining": "explain",
    "analyzing": "analyze",
    "diagnosing": "diagnose",
    "summarizing": "summarize",
    "describing": "describe",
    "checking": "check",
})

# The action verbs a follow-up can carry, each with every form a person writes
# it in: the one table here that maps a verb to its forms. The router reads it.
ACTION_VERB_FORMS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "install": ("install", "installing", "installed", "installs"),
    "remove": ("remove", "removing", "removed", "removes"),
    "uninstall": ("uninstall", "uninstalling", "uninstalled", "uninstalls"),
    "update": ("update", "updating", "updated", "updates"),
    "upgrade": ("upgrade", "upgrading", "upgraded", "upgrades"),
    "run": ("run", "running", "ran", "runs"),
    "execute": ("execute", "executing", "executed", "executes"),
    "start": ("start", "starting", "started", "starts"),
    "stop": ("stop", "stopping", "stopped", "stops"),
    "restart": ("restart", "restarting", "restarted", "restarts"),
    "enable": ("enable", "enabling", "enabled", "enables"),
    "disable": ("disable", "disabling", "disabled", "disables"),
    "open": ("open", "opening", "opened", "opens"),
    "launch": ("launch", "launching", "launched", "launches"),
    "do": ("do", "doing", "did", "does", "done"),
    "try": ("try", "trying", "tried", "tries"),
})

LEADING_FORMS: Mapping[str, Mapping[str, str]] = MappingProxyType({
    "analyze_file": ANALYZE_FILE_LEADING_FORMS,
    "manage_packages": PACKAGE_LEADING_FORMS,
    "open_application": OPEN_APPLICATION_LEADING_FORMS,
    "read_file": READ_FILE_LEADING_FORMS,
    "run_command": RUN_COMMAND_LEADING_FORMS,
    "take_screenshot": TAKE_SCREENSHOT_LEADING_FORMS,
    "web_search": WEB_SEARCH_LEADING_FORMS,
    "write_file": WRITE_FILE_LEADING_FORMS,
})

READ_FORMS: Mapping[str, Mapping[str, str]] = MappingProxyType({
    "manage_packages": MANAGE_PACKAGES_READ_FORMS,
    "manage_services": MANAGE_SERVICES_READ_FORMS,
    "web_search": WEB_SEARCH_READ_FORMS,
})
