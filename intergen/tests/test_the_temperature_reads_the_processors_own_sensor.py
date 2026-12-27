# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The temperature is read from the processor's own sensor first.

Thermal zone 0 is often the board's sensor (acpitz), and a machine may list
no thermal zone at all, its sensors under hwmon only. The router's own
reading takes the processor's own hwmon driver first, also where a zone 0
exists; else zone 0; else the other hwmon sensors; one sentence naming each
sensor it read. A machine with no sensor at all is told so plainly, and no
reply names a command that has nothing to read there. Each machine below is
a tree of the kernel's sensor files; each cell is the whole exchange: what
the person typed and what the person gets, through route() on both floors
(the question asked outright) and through the state screen (a draft that
states a temperature it did not read).
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from intergen import router as router_module
from intergen.tests.test_a_stopped_reply_fits_its_request import _cases
from intergen.tests.test_truth_screens import _route_recorded

# The layouts, as the kernel lists them: (driver, [(label or None, millidegrees)]).
THIS_MACHINE = {  # an AMD desktop: no thermal zone; the processor's k10temp at hwmon2
    "hwmon": [("nvme", [("Composite", 46850)]),
              ("nvme", [("Composite", 50850), ("Sensor 1", 50850)]),
              ("k10temp", [("Tctl", 59875), ("Tccd1", 52250), ("Tccd2", 55750)]),
              ("nzxtsmart2", []),
              ("jc42", [(None, 45000)]), ("jc42", [(None, 47250)]),
              ("amdgpu", [("edge", 50000), ("junction", 46000), ("mem", 44000)])],
    "zones": []}
BOARD_ZONE_LAPTOP = {  # zone 0 is the board's acpitz; the processor reads 76 C
    "hwmon": [("acpitz", [(None, 27800)]), ("nvme", [("Composite", 35850)]),
              ("coretemp", [("Package id 0", 76000), ("Core 0", 70000),
                            ("Core 1", 72000)])],
    "zones": [("acpitz", 27800), ("x86_pkg_temp", 76000)]}
BOARD_ZONE_AMD = {  # zone 0 acpitz beside the processor's k10temp
    "hwmon": [("acpitz", [(None, 16800)]), ("k10temp", [("Tctl", 48500)])],
    "zones": [("acpitz", 16800)]}
ZONE_ONLY = {"hwmon": [], "zones": [("x86_pkg_temp", 45000)]}
OTHER_ONLY = {"hwmon": [("nvme", [("Composite", 38850)]),
                        ("amdgpu", [("edge", 45000)])], "zones": []}
NO_SENSOR = {"hwmon": [], "zones": []}  # a virtual machine

READS = {
    "this machine": "k10temp (the processor's own sensor): Tctl 59.9°C, Tccd1 52.2°C, "
                    "Tccd2 55.8°C.",
    "board zone laptop": "coretemp (the processor's own sensor): Package id 0 76°C, "
                         "Core 0 70°C, Core 1 72°C.",
    "board zone amd": "k10temp (the processor's own sensor): Tctl 48.5°C.",
    "zone only": "Thermal zone 0 (x86_pkg_temp): 45°C.",
    "other only": "No processor sensor or thermal zone is listed here; these are the "
                  "other temperature sensors. nvme: Composite 38.9°C. amdgpu: edge 45°C.",
    "no sensor": "This machine reports no temperature sensor: the kernel lists no thermal "
                 "zone and no hardware sensor with a temperature, so there is no "
                 "temperature I can read here.",
}
MACHINES = {"this machine": THIS_MACHINE, "board zone laptop": BOARD_ZONE_LAPTOP,
            "board zone amd": BOARD_ZONE_AMD, "zone only": ZONE_ONLY,
            "other only": OTHER_ONLY, "no sensor": NO_SENSOR}


class _Sysfs:
    """One machine's sensor files under a scratch root, the router's two
    roots pointed at it, and every fixed command that reads a sensor file
    answered from it as cat would answer, recorded."""

    def __init__(self, layout: dict, *, unreadable: bool = False):
        self.layout, self.unreadable, self.ran = layout, unreadable, []

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        hwmon, thermal = root / "hwmon", root / "thermal"
        hwmon.mkdir()
        thermal.mkdir()
        (thermal / "cooling_device0").mkdir()
        for n, (name, sensors) in enumerate(self.layout["hwmon"]):
            d = hwmon / f"hwmon{n}"
            d.mkdir()
            (d / "name").write_text(name + "\n")
            (d / "fan1_input").write_text("1200\n")
            for i, (label, value) in enumerate(sensors, 1):
                (d / f"temp{i}_input").write_text(
                    ("not a value" if self.unreadable else str(value)) + "\n")
                if label is not None:
                    (d / f"temp{i}_label").write_text(label + "\n")
        for n, (kind, value) in enumerate(self.layout["zones"]):
            z = thermal / f"thermal_zone{n}"
            z.mkdir()
            (z / "type").write_text(kind + "\n")
            (z / "temp").write_text(str(value) + "\n")
        self._roots = {"/sys/class/hwmon": hwmon, "/sys/class/thermal": thermal}

        def run(command, **_kw):
            self.ran.append(command)
            words = command.split()
            if words[:1] != ["cat"]:
                return None
            out = []
            for word in words[1:]:
                for real, scratch in self._roots.items():
                    if word.startswith(real + "/"):
                        path = scratch / word[len(real) + 1:]
                        if not path.is_file():
                            return None
                        out.append(path.read_text())
            return "".join(out) or None
        self._patches = [
            mock.patch.object(router_module, "_HWMON_DIR", hwmon, create=True),
            mock.patch.object(router_module, "_THERMAL_DIR", thermal, create=True),
            mock.patch.object(router_module.ConversationRouter, "_run_fixed_command",
                              lambda _self, command, **kw: run(command, **kw)),
            mock.patch("intergen.router._readonly_gate", return_value=(True, [])),
            # A virtual machine has no sensors program either.
            mock.patch("intergen.safety.shutil.which", return_value=None),
        ]
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()


def _asked_outright(layout, *, locked, question="check temperature", unreadable=False):
    with _Sysfs(layout, unreadable=unreadable) as sysfs:
        result, _screens, _regens, _streamed = _route_recorded(
            "(no draft: the question is answered in code)", "(none)", question,
            locked=locked)
    return result, sysfs.ran


def _stopped(layout, *, locked):
    # n25 (c2-15), its recorded question and draft: the draft states a
    # temperature it did not read; the screen stops it, its one regeneration
    # drafts the same, and the router's own reading answers.
    d, c = next((d, c) for d, c in _cases() if c["n"] == "25")
    with _Sysfs(layout) as sysfs:
        result, _screens, _regens, _streamed = _route_recorded(
            # The slip of the recorded question is read as "temperature" by now.
            d["draft"], d["draft"], c["question"].replace("tempeature", "tempeerature"), locked=locked)
    return result, sysfs.ran


class TheTemperatureIsTheProcessorsOwnFirst(unittest.TestCase):

    def test_asked_outright_each_machine_gets_its_processors_reading(self):
        for machine, layout in MACHINES.items():
            for locked in (True, False):
                with self.subTest(machine=machine, floor="locked" if locked else "native"):
                    result, ran = _asked_outright(layout, locked=locked)
                    self.assertEqual(result.text, READS[machine])
                    self.assertEqual([c for c in ran if "/sys/class/" in c], [])

    def test_each_form_of_the_noun_is_read_the_same(self):
        for form in ("check {}", "status of {}", "how is {}", "how's the {}"):
            for locked in (True, False):
                with self.subTest(form=form, floor="locked" if locked else "native"):
                    result, ran = _asked_outright(THIS_MACHINE, locked=locked,
                                                  question=form.format("temperature"))
                    self.assertEqual(result.text, READS["this machine"])

    def test_a_stopped_temperature_gets_the_same_reading(self):
        ack = "You asked about the temperature. "
        for machine, layout in MACHINES.items():
            for locked in (True, False):
                with self.subTest(machine=machine, floor="locked" if locked else "native"):
                    result, ran = _stopped(layout, locked=locked)
                    self.assertEqual(result.text, ack + READS[machine])
                    self.assertEqual([c for c in ran if "/sys/class/" in c], [])

    def test_no_sensor_is_said_plainly_with_no_command(self):
        for locked in (True, False):
            result, _ran = _asked_outright(NO_SENSOR, locked=locked)
            self.assertIn("reports no temperature sensor", result.text)
            self.assertNotIn("`", result.text)
            stopped, _ran = _stopped(NO_SENSOR, locked=locked)
            self.assertNotIn("`", stopped.text)

    def test_sensors_that_give_no_value_are_said_so_with_no_command(self):
        result, _ran = _asked_outright(THIS_MACHINE, locked=True, unreadable=True)
        self.assertEqual(result.text, "This machine lists temperature sensors, but none "
                                      "of them gave me a reading just now.")

    def test_the_model_paths_never_say_a_zone_reading_as_the_temperature(self):
        from intergen.interfaces.provenance import Provenance
        from intergen.interfaces.types import ToolCall, ToolResult
        call = ToolCall(name="run_command", arguments={
            "command": "cat /sys/class/thermal/thermal_zone0/type "
                       "/sys/class/thermal/thermal_zone0/temp"},
            source_of_request=Provenance.USER_IMPLIED)
        result = ToolResult(call_id="", name="run_command", content="acpitz\n27800\n")
        self.assertIsNone(router_module.render_system_reading(
            "check temperature", call, result))


if __name__ == "__main__":
    unittest.main()
