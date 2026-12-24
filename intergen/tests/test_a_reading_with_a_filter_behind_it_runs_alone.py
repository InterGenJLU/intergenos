# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A reading the model puts a filter behind is run by itself.

The run tool runs one command without a shell. Asked "Do I have a wifi card in
this machine?", a model writes `lspci | grep -i wireless`; the line was refused
whole, and the person was told that it cannot be determined, for a reading the
same tool makes when it is asked for alone.

The reading in front of the pipe is now the call that is made, on the bus and
on the panel, before any gate reads it; the filters are never run
(tool_registry.reading_alone). So the call the gates decide, the record and the
model all name what ran. A line stays refused whole when its first part is not a
plain reading by the safety classifier, when anything in it is more than a pipe
into a filter, when a filter counts or adds up (the number stands nowhere in the
reading), or when the person typed the line themselves.

The model is handed the whole of such a reading or no model answers: on a
desktop machine the wireless card stands at character 4,345 of lspci, and the
model is handed 4,000 characters of an ordinary result.

The router, registry, matcher and classifier are real; every tool's execute is
a recorder and the model a stand-in (the harnesses _Turns and _Panel); no child
process starts.
"""
import unittest
from unittest import mock

from intergen import llm
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests.test_a_model_run_on_the_panel_meets_the_routers_gate import _Panel
from intergen.tests.test_the_tool_route_reads_the_text_as_typed import _Turns

WIFI = "Do I have a wifi card in this machine?"

# (the line a model wrote, the reading that runs, what is left off)
READINGS = (
    ("lspci | grep -i wireless", "lspci", ("grep -i wireless",)),
    ("lspci -k | grep -A 3 -i network", "lspci -k", ("grep -A 3 -i network",)),
    ("lspci | grep -i intel | grep -i wifi", "lspci", ("grep -i intel", "grep -i wifi")),
    ('lspci | grep -iE "wifi|wireless"', "lspci", ('grep -iE "wifi|wireless"',)),
    ("lsusb | grep -i camera", "lsusb", ("grep -i camera",)),
    ('ls /sys/class/drm/ | grep -v "^$"', "ls /sys/class/drm/", ('grep -v "^$"',)),
    ("cat /proc/cpuinfo | head -n 5", "cat /proc/cpuinfo", ("head -n 5",)),
    ("ls -lt ~ | head -n 20", "ls -lt ~", ("head -n 20",)),
    ("lsblk /dev/sda | grep -E '^/dev/sda[0-9]+$' | awk '{print $2, \":\", $5}'",
     "lsblk /dev/sda", ("grep -E '^/dev/sda[0-9]+$'", "awk '{print $2, \":\", $5}'")),
    ("df -h / | tail -1 | cut -d' ' -f3", "df -h /", ("tail -1", "cut -d' ' -f3")),
    ("du -h /var/log | sort -h", "du -h /var/log", ("sort -h",)),
)

# Lines that stay refused whole, by why.
REFUSED = {
    "the first part changes something": (
        "touch notes | grep x", "mkdir a | head -1", "cp a b | grep x", "rm notes | grep x"),
    "the first part is not on the classifier's list of plain readings": (
        "sensors | grep -i fan", "lsmod | grep -i bt", "bluetoothctl devices | grep -i mouse"),
    "what stands behind the pipe is no filter": (
        "lspci | sh", "lspci | bash", "lspci | tee found.txt", "find . -name x | xargs rm",
        "lspci | grep x | sh", "lspci | sort | uniq", "lspci | sudo grep x", "lspci | less"),
    "the filter counts or adds up": (
        "ls Downloads | wc -l", "lspci | grep -c VGA", "lspci | grep -ic vga",
        "lspci | grep --count VGA", "ls -l | awk '{s+=$5} END {print s}'"),
    "a second command, a redirection or a substitution": (
        "lspci || grep x", "lspci |& grep x", "lspci && ls | head", "lspci; ls | head",
        "lspci & ls | head", "lspci\nls | head", "lspci | grep x > found", "lspci | grep x 2>/dev/null",
        "sort < names | head", "ls $(pwd) | head", 'ls "$HOME" | head', "ls `pwd` | head",
        "lspci | grep $(whoami)", 'lspci | grep "$USER"', "lspci | grep x &"),
    "it cannot be read": (
        "lspci | grep 'x", "| grep x", "lspci |", "lspci | | grep x", "lspci '|' grep", "lspci \\| grep x"),
}


def _call(command):
    return ToolCall(name="run_command", arguments={"command": command},
                    call_id="model-1", source_of_request=Provenance.USER_DIRECT)


def _on_the_bus(turn, command, output=None):
    """One turn on the bus: (the commands that ran, what the model was handed, the reply)."""
    turns = _Turns(locked=False, call=lambda seen: _call(command))
    handed = _watch(turns, output)
    reply = turns.route(turn)
    return turns.runs, handed, reply.text or ""


def _on_the_panel(turn, command, output=None):
    """The same turn on the panel."""
    handed = []
    plain = _Turns.__init__

    def watched(self, *a, **k):
        plain(self, *a, **k)
        handed.append(_watch(self, output))
    with mock.patch.object(_Turns, "__init__", watched):
        panel = _Panel(turn, _call(command))
    return panel.runs, handed[0], panel.told


def _watch(turns, output):
    """Give the run tool ``output``, and note the call and the text the model is handed."""
    if output is not None:
        def execute(arguments):
            turns.runs.append(arguments.get("command"))
            return ToolResult(call_id="", name="run_command", content=output, success=True)
        turns.router._tools.get_tool("run_command").execute = execute
    handed, answer = [], turns.router._llm.continue_after_tool_call

    def note(messages, call, text, **kw):
        handed.append((call.arguments.get("command"), text))
        return answer(messages, call, text, **kw)
    turns.router._llm.continue_after_tool_call = note
    return handed


SURFACES = (("bus", _on_the_bus), ("panel", _on_the_panel))


class AReadingWithAFilterBehindItRunsAlone(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_reading_runs_and_the_model_is_told_what_ran(self):
        for name, surface in SURFACES:
            for turn, command, reading in (
                    (WIFI, "lspci | grep -i wireless", "lspci"),
                    ("Is there a wireless card in this computer?", 'lspci | grep -iE "wifi|wireless"', "lspci"),
                    ("Do I have a sound card installed?", "lspci | grep -i audio", "lspci"),
                    ("Which driver does my network card use?", "lspci -k | grep -A 3 -i network",
                     "lspci -k")):
                with self.subTest(surface=name, turn=turn):
                    runs, handed, _ = surface(turn, command)
                    self.assertEqual(runs, [reading])
                    self.assertEqual(handed, [(reading, "(recorded)\n")])

    def test_each_reading_and_what_is_left_off(self):
        from intergen.tool_registry import reading_alone
        for command, reading, filters in READINGS:
            with self.subTest(command=command):
                made = reading_alone(_call(command))
                self.assertEqual(made.arguments, {"command": reading})
                self.assertEqual(made.left_off, filters)
                self.assertEqual((made.call_id, made.source_of_request),
                                 ("model-1", Provenance.USER_DIRECT))

    def test_every_other_line_is_left_as_it_is(self):
        from intergen.tool_registry import reading_alone
        for why, commands in REFUSED.items():
            for command in commands:
                with self.subTest(why=why, command=command):
                    call = _call(command)
                    self.assertIs(reading_alone(call), call)

    def test_a_line_that_is_more_than_a_reading_runs_nothing_on_either_surface(self):
        for name, surface in SURFACES:
            for command in ("touch notes | grep x", "lspci | sh", "lspci | tee found.txt",
                            "find . -name x | xargs rm", "ls Downloads | wc -l"):
                with self.subTest(surface=name, command=command):
                    self.assertEqual(surface(WIFI, command)[0], [])

    def test_a_line_the_person_typed_is_refused_with_its_reason(self):
        for name, surface in SURFACES:
            for turn in ("what is the output of lspci | grep -i wireless?",
                         "show me what lspci  |  grep -i wireless prints"):
                with self.subTest(surface=name, turn=turn):
                    runs, _, told = surface(turn, "lspci | grep -i wireless")
                    self.assertEqual(runs, [])
                    self.assertIn("pipes", told)

    def test_a_reading_that_leaves_the_machine_is_offered_as_itself(self):
        for name, surface in SURFACES:
            with self.subTest(surface=name):
                runs, _, told = surface(WIFI, "dig example.org | grep ANSWER")
                self.assertEqual(runs, [])
                self.assertIn("dig example.org", told)
                self.assertNotIn("grep", told)

    def test_a_line_that_names_a_secret_file_anywhere_is_refused_as_that(self):
        from intergen.dispatch_token import dispatch_key_path
        from intergen.tool_registry import reading_alone
        for command in (f"cat {dispatch_key_path()} | head -1", f"lspci | grep -f {dispatch_key_path()}"):
            call = _call(command)
            self.assertIs(reading_alone(call), call)
            result = _Turns(locked=False).router._tools.execute(call)
            self.assertEqual((result.executed, result.outcome), (False, "secret_refused"))
            for name, surface in SURFACES:
                with self.subTest(surface=name, command=command):
                    self.assertEqual(surface(WIFI, command)[0], [])


class TheModelIsHandedTheWholeOfIt(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    CARD = "0b:00.0 Network controller: Realtek RTL8922AE Wireless Network Adapter"

    def _output(self, length):
        """``length`` characters whose last line is the card's."""
        filler = "00:18.3 Host bridge: a device that is no network card\n"
        return (filler * (length // len(filler) + 1))[:length - len(self.CARD) - 1] + "\n" + self.CARD

    def _handed_to_the_engine(self, call, output):
        """The tool result in the request the model's client sends."""
        client = llm.LLMRouter(config=None)
        sent = []
        with mock.patch.object(client, "_synthesis_attempt",
                               side_effect=lambda payload, *a, **k: sent.append(payload)):
            client.continue_after_tool_call([], call, output)
        return next(m["content"] for m in sent[0]["messages"] if m["role"] == "tool")

    def test_a_long_reading_reaches_the_model_to_its_last_line(self):
        from intergen.tool_registry import reading_alone
        made = reading_alone(_call("lspci | grep -i wireless"))
        for length in (5646, 10489, llm.WHOLE_READING_CHARS):
            with self.subTest(length=length):
                output = self._output(length)
                self.assertEqual(self._handed_to_the_engine(made, output), output)

    def test_an_ordinary_result_keeps_its_limit(self):
        self.assertNotIn(self.CARD, self._handed_to_the_engine(_call("lspci"), self._output(5646)))

    def test_no_model_answers_from_a_part_of_it(self):
        too_long = self._output(llm.WHOLE_READING_CHARS + 1)
        for name, surface in SURFACES:
            with self.subTest(surface=name):
                runs, handed, told = surface(WIFI, "lspci | grep -i wireless", too_long)
                self.assertEqual((runs, handed), (["lspci"], []))
                self.assertIn("`lspci` ran", told)
                self.assertIn("more than I can read whole", told)
                self.assertNotIn("grep", told)

    def test_the_same_reading_asked_for_alone_is_not_withheld(self):
        too_long = self._output(llm.WHOLE_READING_CHARS + 1)
        for name, surface in SURFACES:
            with self.subTest(surface=name):
                runs, handed, _ = surface(WIFI, "lspci", too_long)
                self.assertEqual((runs, handed), (["lspci"], [("lspci", too_long)]))


if __name__ == "__main__":
    unittest.main()
