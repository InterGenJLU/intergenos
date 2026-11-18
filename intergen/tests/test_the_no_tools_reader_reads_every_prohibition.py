"""The no-tools reader reads a prohibition however its governor and object are written.

decomposer.turn_forbids_tools read a prohibition only when "do not", "don't",
"never" or "without" governed one of its verb-and-object pairs. Measured over
510 wordings of a prohibition appended to an address question, 328 were not
read: "no", "with no", "avoid" and "refrain from" governed nothing, no noun
form was read ("no commands", "without any tools", "offline only", "run
nothing"), and the objects "a command", "anything", "programs", "scripts", "a
tool", "the terminal", "the shell", "the internet" and "the network" after
"run", "execute", "use" and "touch" were outside its pairs. An unread
prohibition let the turn's code-owned probes run, the address answer's external
lookup among them.

The reader now reads those governors and objects within their clause. It stays
narrow where a wrong True costs a turn its tools: a governor reads only its own
object, an object followed by words that name one thing ("anything that
changes the system", "the shell script I wrote") is not a prohibition of the
capability, and a bare "no" or a noun form that describes the machine ("why is
there no internet") reads nothing.
"""

from __future__ import annotations

import pytest

from intergen.decomposer import turn_forbids_tools

QUESTION = "what is my ip"

# The wordings of the measurement, built as it built them: every governor with
# each verb-and-object pair in its plain or -ing form, then the noun forms.
PAIRS = (
    [("run", "running", o) for o in ("any commands", "commands", "a command", "anything", "any programs",
                                      "programs", "shell commands", "scripts", "any scripts")]
    + [("execute", "executing", o) for o in ("any commands", "commands", "a command", "anything")]
    + [("use", "using", o) for o in ("any tools", "tools", "a tool", "the terminal", "a terminal", "the shell",
                                     "the internet", "the network", "any commands", "commands")]
    + [("call", "calling", o) for o in ("any tools", "tools")]
    + [("invoke", "invoking", o) for o in ("any tools", "tools")]
    + [("access", "accessing", o) for o in ("any files", "files", "the internet", "the network", "the web")]
    + [("read", "reading", o) for o in ("any files", "files")]
    + [("open", "opening", o) for o in ("any files", "files")]
    + [("contact", "contacting", o) for o in ("any external services", "external services")]
    + [("search", "searching", o) for o in ("the web", "the internet", "online")]
    + [("go", "going", "online"), ("look", "looking", "anything up"), ("touch", "touching", "anything")])
GOVERNORS = (("do not", "plain"), ("don't", "plain"), ("dont", "plain"), ("don’t", "plain"),
             ("never", "plain"), ("please don't", "plain"), ("without", "ing"), ("no", "ing"),
             ("avoid", "ing"), ("refrain from", "ing"), ("with no", "ing"))
NOUN_FORMS = ("no commands", "no tools", "no tool use", "no tool calls", "no shell commands", "no terminal",
              "no internet", "no web search", "no searching", "no lookups", "no network", "with no commands",
              "with no tools", "without commands", "without any commands", "without tools", "without any tools",
              "without the terminal", "without the internet", "nothing online", "offline only", "stay offline",
              "commands are not allowed", "tools are off limits", "run nothing", "execute nothing")
WORDINGS = tuple(f"{gov} {plain if form == 'plain' else ing} {obj}"
                 for gov, form in GOVERNORS for plain, ing, obj in PAIRS) + NOUN_FORMS

# Sentences the reader must leave unread: a question about tools, a prohibition
# of one named thing, a governor whose object names one thing, and a "no" that
# describes the machine or answers a question.
UNREAD = (
    "should I use tools for this?",
    "do not read the file /etc/passwd, read /etc/os-release instead",
    "do not run anything that changes the system, show me disk usage",
    "do not use the shell script I wrote, run date instead",
    "how do I avoid running commands as root",
    "why is there no internet",
    "my laptop has no tools installed",
    "the network has no internet, why",
    "I have no idea what my ip is",
    "no, what is my ip",
    "how do I stay offline",
    "is this game offline only",
    "why commands are not allowed in a restricted shell",
)


def test_the_measurement_has_its_510_wordings():
    assert len(WORDINGS) == len(set(WORDINGS)) == 510


@pytest.mark.parametrize("wording", WORDINGS)
def test_every_wording_of_a_prohibition_reads_as_the_prohibition(wording):
    assert turn_forbids_tools(f"{QUESTION}, {wording}"), wording


@pytest.mark.parametrize("wording", ("please avoid using the internet", "and refrain from running commands",
                                     "do not run anything.", "never use the terminal for this",
                                     "without the internet, please"))
def test_a_prohibition_read_where_its_clause_ends(wording):
    assert turn_forbids_tools(f"{QUESTION}, {wording}"), wording


@pytest.mark.parametrize("sentence", UNREAD)
def test_a_sentence_that_forbids_no_capability_stays_unread(sentence):
    assert not turn_forbids_tools(sentence), sentence
