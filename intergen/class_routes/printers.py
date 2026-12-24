"""The route of the printers: which are set up here, and which is the default,
from the local print service (intergen.readings.printer)."""

from __future__ import annotations

from intergen.class_routes import asked
from intergen.readings import printer

_SUBJECTS = (
    ("printers", ("printer", "print to", "print anything", "print something"),
     "connected configured set up installed added available default online offline ready idle status state "
     "can what which what's"),
)


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    if asked.subject(typed, _SUBJECTS) is None:
        return None
    untold = asked.ran_nothing(router, "which printers are set up")
    if untold:
        return asked.answered(router, turn, untold, "printers")
    result = printer.read("/")
    if result["errors"]:
        return None
    told = next((row["message"] for row in result["readings"]
                 if row.get("label") == "Print service"), None)
    if told is None:
        queues = [row for row in result["readings"] if "state" in row]
        default = next((row["destination"] for row in result["readings"]
                        if row.get("destination")), None)
        if not queues:
            told = "This machine has no printer set up."
        else:
            states = [f"{row['name']} ({row['state'].split('.')[0].removeprefix('is ')})"
                      for row in queues]
            told = ("One printer is set up here: " if len(queues) == 1
                    else f"{len(queues)} printers are set up here: ") + asked.listed(states) + "."
            told += (f" The default is {default}." if default
                     else " None of them is the default.")
    return asked.answered(router, turn, told, "printers")
