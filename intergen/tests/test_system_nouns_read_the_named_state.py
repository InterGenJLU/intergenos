# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A system noun is answered from its own reading on either dispatch path."""

import asyncio
import unittest
from unittest import mock

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.tool import BaseTool
from intergen.interfaces.types import SafetyTier, ToolCall, ToolResult, ToolSchema
from intergen.tests.declared_tools import production
from intergen.tests.test_a_search_the_person_did_not_ask_for_is_offered_not_run import (
    _StreamingModel, _WS, _router,
)


READINGS = {
    "disk": ("df -h --output=size,avail /", "Size Avail\n100G 42G\n", "42"),
    "memory": ("free -h", " total used free shared buff/cache available\n"
               "Mem: 16Gi 4Gi 2Gi 0B 10Gi 12Gi\nSwap: 0B 0B 0B\n", "12"),
    "cpu": ("lscpu", "Architecture: x86_64\nCPU(s): 8\n"
            "Model name: Example Processor\n", "Example Processor"),
    "load": ("cat /proc/loadavg", "0.25 0.50 0.75 1/200 1234\n", "0.25"),
    "network": ("/usr/sbin/ifconfig", "eth0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST>  mtu 1500\n"
                "        inet 192.0.2.10  netmask 255.255.255.0\n", "eth0"),
    "kernel": ("uname -r", "6.0-example\n", "6.0-example"),
    "uptime": ("uptime -p", "up 2 days, 3 hours\n", "2 days"),
    # The temperature has no command: the router reads the kernel's sensor
    # files itself (test_the_temperature_reads_the_processors_own_sensor).
}
FORMS = ("check {}", "status of {}", "how is {}")
ALTERNATES = {
    "disk": ("df -h", "Filesystem Size Used Avail Use% Mounted on\n"
             "/dev/example 100G 58G 42G 58% /\n"),
    "uptime": ("uptime", "10:00:00 up 2 days, 3:00, 1 user, load average: 0.25, 0.50, 0.75\n"),
    "network": ("ifconfig", READINGS["network"][1]),
}


class RecordingReading(BaseTool):
    # It stands for run_command, so it declares what run_command declares: a
    # command leaves the machine by its own words (declared_tools.production).
    leaves_the_machine = production("run_command").leaves_the_machine

    def leaves_with(self, arguments):
        return production("run_command").leaves_with(arguments)

    @property
    def name(self):
        return "run_command"

    @property
    def description(self):
        return "Read machine state."

    @property
    def schema(self):
        return ToolSchema(name=self.name, description=self.description,
                          parameters={"type": "object", "properties": {
                              "command": {"type": "string"}}, "required": ["command"]},
                          safety_tier=SafetyTier.AUTO)

    def execute(self, arguments):
        command = arguments["command"]
        outputs = {command: output for command, output, _ in READINGS.values()}
        outputs.update({command: output for command, output in ALTERNATES.values()})
        return ToolResult(call_id="", name=self.name, content=outputs.get(command, ""),
                          success=command in outputs)


def reading_cell(noun, form, provenance, surface="console", entry="turn", alternate=False,
                 preface=""):
    """Run the real consumer with only the command's process replaced."""
    from intergen.web_server import ConnectionContext, WebServer
    question = form.format(noun)
    router, _, _ = _router(provenance is None)
    router._tools.register(RecordingReading())
    execute = mock.Mock(wraps=router._tools.execute)
    router._tools.execute = execute
    synthesize = mock.Mock(wraps=router._llm.chat)
    router._llm.chat = synthesize
    continuation = mock.Mock(wraps=router._llm.continue_after_tool_call)
    router._llm.continue_after_tool_call = continuation
    command, _, marker = READINGS[noun]
    if alternate:
        command = ALTERNATES[noun][0]
    if entry == "clause":
        router._current_query_type = router._classify_query_type(question)
    call = ToolCall(name="run_command", arguments={"command": command},
                    source_of_request=provenance or Provenance.USER_DIRECT)
    with mock.patch("intergen.router._readonly_gate", return_value=(True, [])):
        if provenance is None:
            result = (router._route_single(question, trail_scope="sub_query:1")
                      if entry == "clause" else
                      router.route(question, decide_only=surface == "browser"))
            text = result.text
        elif surface == "console":
            router._llm.stream_with_tools = lambda *a, **k: iter([preface, call] if preface else [call])
            result = router._try_llm_tools(question)
            text = result.text
        else:
            model = _StreamingModel([call])
            model.chat = synthesize
            model.continue_after_tool_call = mock.Mock(
                wraps=model.continue_after_tool_call)
            server = WebServer(router=router, llm=model, tools=router._tools,
                               governance=None)
            ctx = ConnectionContext(client_id="reading-test", source_interface="web",
                                    ws=_WS(), conversation=router.new_conversation())

            async def consume():
                queue = asyncio.Queue()
                sentinel = object()
                if preface:
                    await queue.put(preface)
                await queue.put(call)
                await queue.put(sentinel)
                return await server._process_llm_stream(
                    ctx, "reading-test", queue, sentinel, [], [], [], [], [],
                    turn_text=question)

            text = asyncio.run(consume())
            continuation = model.continue_after_tool_call
    dispatches = [{"tool": c.args[0].name,
                   "command": c.args[0].arguments.get("command"),
                   "provenance": c.args[0].source_of_request.value,
                   "origin": getattr(c.kwargs.get("origin"), "value", None)}
                  for c in execute.call_args_list]
    return {"noun": noun, "question": question, "surface": surface, "entry": entry,
            "alternate": alternate,
            "provenance": (provenance or Provenance.USER_DIRECT).value,
            "path": "model" if provenance is not None else "code",
            "text": text, "dispatches": dispatches,
            "synthesis_calls": {"chat": synthesize.call_count,
                                "continuation": continuation.call_count},
            "synthesized": synthesize.called or continuation.called,
            "pass": bool(marker in text and dispatches
                         and not synthesize.called and not continuation.called)}


class SystemNounReadingTests(unittest.TestCase):
    def test_the_installed_interface_format_is_read(self):
        from intergen.router import render_system_reading
        call = ToolCall(name="run_command", arguments={"command": "/usr/sbin/ifconfig"},
                        source_of_request=Provenance.USER_DIRECT)
        output = ("eth0      Link encap:Ethernet\n"
                  "          inet addr:192.0.2.10  Mask:255.255.255.0\n"
                  "          UP BROADCAST RUNNING MULTICAST  MTU:1500  Metric:1\n")
        result = ToolResult(call_id="", name="run_command", content=output)
        answer = render_system_reading("check network", call, result)
        self.assertEqual(answer, "Network interface flags: eth0: UP,BROADCAST,RUNNING,MULTICAST.")

    def test_each_reading_has_an_automatic_carrier(self):
        from intergen.router import _SYSTEM_READING_COMMANDS
        from intergen.safety import classify_command
        for noun, command in _SYSTEM_READING_COMMANDS.items():
            with self.subTest(noun=noun):
                self.assertEqual(classify_command(command), SafetyTier.AUTO)

    def test_the_cpu_count_names_physical_cores_and_logical_threads(self):
        from intergen.router import ConversationRouter
        output = ("Model name: Example Processor\nCPU(s): 8\n"
                  "Thread(s) per core: 2\nCore(s) per socket: 4\nSocket(s): 1\n")
        answer = ConversationRouter._summarize_cpu(output)
        self.assertIn("4 cores, 8 threads", answer)

    def test_the_nproc_count_names_logical_processors(self):
        from intergen.router import ConversationRouter
        answer = ConversationRouter._template_synthesis("how many cores do I have", "8")
        self.assertIn("8 logical CPUs", answer)
        self.assertIn("available", answer)

    def test_the_reading_replaces_a_model_preface(self):
        preface = "I checked every service. "
        for surface in ("console", "browser"):
            with self.subTest(surface=surface):
                row = reading_cell("kernel", "check {}", Provenance.USER_IMPLIED,
                                   surface, preface=preface)
                self.assertTrue(row["pass"], row)
                self.assertNotIn(preface, row["text"])

    def test_only_the_named_successful_read_can_supply_a_value(self):
        from intergen.router import render_system_reading
        for noun, (command, output, _) in READINGS.items():
            call = ToolCall(name="run_command", arguments={"command": command},
                            source_of_request=Provenance.USER_IMPLIED)
            for properties in ({"success": False}, {"executed": False},
                               {"blocked": True}, {"refusal": "read refused"}):
                with self.subTest(noun=noun, properties=properties):
                    result = ToolResult(call_id="", name="run_command", content=output,
                                        **properties)
                    self.assertIsNone(render_system_reading("check " + noun, call, result))
            wrong = ToolCall(name="run_command", arguments={"command": "hostname"},
                             source_of_request=Provenance.USER_IMPLIED)
            result = ToolResult(call_id="", name="run_command", content=output)
            self.assertIsNone(render_system_reading("check " + noun, wrong, result))
            result = ToolResult(call_id="", name="read_file", content=output)
            self.assertIsNone(render_system_reading("check " + noun, call, result))
            result = ToolResult(call_id="", name="run_command",
                                content="not a reading\nnot a value")
            with self.subTest(noun=noun, malformed=True):
                self.assertIsNone(render_system_reading("check " + noun, call, result))

    def test_other_subjects_and_teaching_requests_do_not_start_a_read(self):
        router, _, _ = _router(True)
        router._tools.register(RecordingReading())
        with mock.patch.object(router, "_run_fixed_command") as run:
            for question in ("how do I check disk", "what is memory",
                             "check disk images", "status of nginx",
                             "how is temperature outside", "check network.example",
                             "do not check cpu", "check disk and remove a file"):
                with self.subTest(question=question):
                    self.assertIsNone(router._try_system_reading(question, 0))
            run.assert_not_called()

    def test_a_failed_read_is_reported_without_a_guessed_value(self):
        router, _, _ = _router(True)
        router._tools.register(RecordingReading())
        with mock.patch("intergen.router._readonly_gate", return_value=(True, [])), \
                mock.patch.object(RecordingReading, "execute", return_value=ToolResult(
                    call_id="", name="run_command", content="42G", success=False)):
            result = router._try_system_reading("check disk", 0)
        self.assertTrue(result.handled)
        self.assertIn("couldn't obtain", result.text)
        self.assertNotIn("42G", result.text)

    def test_existing_command_spellings_are_read_on_the_model_paths(self):
        for noun in ALTERNATES:
            for surface in ("console", "browser"):
                for provenance in Provenance:
                    with self.subTest(noun=noun, surface=surface, provenance=provenance):
                        row = reading_cell(noun, "check {}", provenance, surface,
                                           alternate=True)
                        self.assertTrue(row["pass"], row)

    def test_each_noun_is_also_its_own_clause(self):
        for noun in READINGS:
            for form in FORMS:
                with self.subTest(noun=noun, form=form):
                    row = reading_cell(noun, form, None, entry="clause")
                    self.assertTrue(row["pass"], row)

    def test_each_form_is_read_on_each_path_and_surface(self):
        for surface in ("console", "browser"):
            for provenance in (None, *Provenance):
                for noun in READINGS:
                    for form in FORMS:
                        with self.subTest(surface=surface, provenance=provenance,
                                          noun=noun, form=form):
                            row = reading_cell(noun, form, provenance, surface)
                            self.assertTrue(row["pass"], row)


if __name__ == "__main__":
    unittest.main()
