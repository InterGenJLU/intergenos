# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""One whole exchange through route() on a fixed machine, importing no test module.

A probe of how a question is answered on this machine walks each question
through ConversationRouter.route(), the console entry, on both floors and
in both route states, with the model's draft fixed, on one fixed machine.
This module gives that exchange in ordinary form: it imports the assistant's
own modules and no test module, and states here every reading it fixes.

* THE ROUTER: a real router (the tool registry, the intents and the how-to
  corpus) with no model behind it: a model call fails the exchange unless the
  exchange hands the model its draft. The locked floor is a TIER_1 router
  with its dispatch locked, whose model returns the draft at every
  regeneration; the native floor is a TIER_2 router whose model streams the
  draft and calls no tool.
* THE MACHINE: an AMD desktop's sensor files (THIS_MACHINE) under a scratch
  root, read by the router's own temperature reader; every program on the
  PATH; the package index holding git, wine and firefox; each read-only
  command printing PRINTS; the router's own readers their sentences (Secure
  Boot, the pending updates, the listening ports LISTENERS); and the probe of
  what takes the space DISK_USAGE.
* THE ROUTE STATE: net_diagnostics.has_default_route gives ``route``.
* The code's act on a turn that names a command
  (ConversationRouter._act_on_resolved) is declined, so where no reading
  answers a turn, the model's draft is what it answers with.

whole_exchange(question, draft, locked=..., route=...) returns route()'s
result: its source and its text are what the person gets.
"""
from __future__ import annotations

import os
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from intergen import net_diagnostics
from intergen import router as router_module
from intergen.howto import HowtoCorpus
from intergen.intents import register_all_intents
from intergen.interfaces.types import HardwareTierLevel
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry

CORPUS = Path(__file__).resolve().parents[1] / "data" / "howto"
#: The package index of this machine.
INDEX = frozenset({"git", "wine", "firefox"})
#: What each read-only command prints here.
PRINTS = {
    "free -h": "               total        used        free\nMem:            62Gi        21Gi       "
               "41Gi\nSwap:          8.0Gi       1.2Gi       6.8Gi",
    "uptime": " 14:02:11 up 3 days,  2:01,  2 users,  load average: 0.42, 0.38, 0.35",
    "uptime -s": "2026-11-28 12:01:09",
    "df -h /": "Filesystem      Size  Used Avail Use% Mounted on\n/dev/sda2       915G  843G   27G  97% /",
    "cat /etc/os-release": 'NAME="InterGenOS"\nVERSION="R001.4"\nPRETTY_NAME="InterGenOS R001.4"',
}
SECURE_BOOT = "Secure Boot is on: the firmware starts only a boot loader signed with a key it trusts."
UPDATES = "No updates were pending at the last update check (2026-12-01 12:35)."
#: The listening ports: (protocol, port, reachable from other machines).
LISTENERS = [("TCP", 22, True), ("TCP", 631, False)]
#: What the bounded probe of what takes the space answers here.
DISK_USAGE = ("/ holds 843 GiB of 915 GiB.\nThe largest in it: /home 610 GiB, /usr 41 GiB, "
              "/var 18 GiB.\nThis is a complete measurement within the probe's bounds.")
#: The sensor files, as the kernel lists them: (driver, [(label or None, millidegrees)]). An AMD desktop: no
#: thermal zone, the processor's k10temp at hwmon2.
THIS_MACHINE = {
    "hwmon": [("nvme", [("Composite", 46850)]),
              ("nvme", [("Composite", 50850), ("Sensor 1", 50850)]),
              ("k10temp", [("Tctl", 59875), ("Tccd1", 52250), ("Tccd2", 55750)]),
              ("nzxtsmart2", []),
              ("jc42", [(None, 45000)]), ("jc42", [(None, 47250)]),
              ("amdgpu", [("edge", 50000), ("junction", 46000), ("mem", 44000)])],
    "zones": []}


def with_default_route():
    """Give an offer test a route without depending on the host's network."""
    return mock.patch.object(net_diagnostics, "has_default_route", lambda: True)


def router_without_a_model(*, locked: bool) -> ConversationRouter:
    """A real router with no model behind it: every model call fails until the exchange gives the model its draft.
    The locked floor is TIER_1 with its dispatch locked; the native floor TIER_2."""
    tier = HardwareTierLevel.TIER_1 if locked else HardwareTierLevel.TIER_2
    registry = ToolRegistry()
    registry.discover_tools()
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    llm = LLMRouter(config=None)
    llm.chat = mock.Mock(side_effect=AssertionError("unexpected model call"))
    llm.stream_with_tools = mock.Mock(side_effect=AssertionError("unexpected model call"))
    with mock.patch.dict(os.environ, {"INTERGEN_HOWTO_DIR": str(CORPUS)}):
        router = ConversationRouter(tool_registry=registry, semantic_matcher=matcher, llm=llm,
                                    hardware_tier=tier, lock_dispatch=locked)
    router._howto = HowtoCorpus(embedder=None, data_dir=CORPUS)
    router._current_query_type = "general"
    return router


def the_model_drafts(router: ConversationRouter, draft: str, *, locked: bool) -> None:
    """The model's draft: the locked floor's model returns ``draft`` at every regeneration (six); the native floor's
    model streams it and calls no tool."""
    drafts = [draft] * 6

    def chat(messages, **_):  # noqa: ANN001, ANN202
        return SimpleNamespace(text=drafts.pop(0), semantic_flags=[], quality_passed=True, local=True,
                               tokens_prompt=0, tokens_completion=0)
    router._llm.chat = chat
    if not locked:
        router._llm.stream_with_tools = lambda messages, **_: iter([draft])


def _sensor_files(root: Path, layout: dict) -> "dict[str, Path]":
    """The layout's sensor files under ``root``, as the kernel lays them out; the two roots by their real names."""
    hwmon, thermal = root / "hwmon", root / "thermal"
    hwmon.mkdir()
    thermal.mkdir()
    (thermal / "cooling_device0").mkdir()
    for n, (name, sensors) in enumerate(layout["hwmon"]):
        d = hwmon / f"hwmon{n}"
        d.mkdir()
        (d / "name").write_text(name + "\n")
        (d / "fan1_input").write_text("1200\n")
        for i, (label, value) in enumerate(sensors, 1):
            (d / f"temp{i}_input").write_text(str(value) + "\n")
            if label is not None:
                (d / f"temp{i}_label").write_text(label + "\n")
    for n, (kind, value) in enumerate(layout["zones"]):
        z = thermal / f"thermal_zone{n}"
        z.mkdir()
        (z / "type").write_text(kind + "\n")
        (z / "temp").write_text(str(value) + "\n")
    return {"/sys/class/hwmon": hwmon, "/sys/class/thermal": thermal}


@contextmanager
def this_machine(router: ConversationRouter, *, route: bool):
    """The fixed machine around ``router`` and the route state ``route``, for the length of the block."""
    with tempfile.TemporaryDirectory() as scratch, ExitStack() as stack:
        roots = _sensor_files(Path(scratch), THIS_MACHINE)

        def cat(command, **_kw):  # noqa: ANN001, ANN202
            """A fixed command that reads a sensor file, answered from the scratch root as cat would answer."""
            words = command.split()
            if words[:1] != ["cat"]:
                return None
            out = []
            for word in words[1:]:
                for real, here in roots.items():
                    if word.startswith(real + "/"):
                        path = here / word[len(real) + 1:]
                        if not path.is_file():
                            return None
                        out.append(path.read_text())
            return "".join(out) or None

        def prints(command, **_kw):  # noqa: ANN001, ANN202
            return PRINTS.get(command)

        for patch in (
            # The sensor files: the router's two roots at the scratch root, a sensor file read as cat reads it.
            mock.patch.object(router_module, "_HWMON_DIR", roots["/sys/class/hwmon"], create=True),
            mock.patch.object(router_module, "_THERMAL_DIR", roots["/sys/class/thermal"], create=True),
            mock.patch.object(ConversationRouter, "_run_fixed_command",
                              lambda _self, command, **kw: cat(command, **kw)),
            mock.patch("intergen.router._readonly_gate", return_value=(True, [])),
            # The machine's readings: this router's read-only commands print PRINTS; every program is on the PATH.
            mock.patch.object(router, "_run_fixed_command", side_effect=prints),
            mock.patch("intergen.disk_usage.answer", return_value=DISK_USAGE),
            mock.patch("intergen.safety.shutil.which", side_effect=lambda name, **_: f"/usr/bin/{name}"),
            mock.patch("intergen.safety._indexed_packages", return_value=INDEX),
            mock.patch("intergen.router._indexed_packages", return_value=INDEX),
            mock.patch("intergen.router._posture_secure_boot", return_value=SECURE_BOOT),
            mock.patch("intergen.router._posture_pending_updates", return_value=UPDATES),
            mock.patch("intergen.router._read_listeners", return_value=LISTENERS),
            # The model answers the turn: the code's act on a turn that names a command is declined.
            mock.patch.object(ConversationRouter, "_act_on_resolved", lambda self, *a, **k: None),
            # The route state, and no record written.
            mock.patch.object(net_diagnostics, "has_default_route", return_value=route),
            mock.patch("intergen.router.glass.emit"),
        ):
            stack.enter_context(patch)
        yield


def whole_exchange(question: str, draft: str, *, locked: bool, route: bool):
    """One turn through route() on this machine: the locked floor's model drafts ``draft`` at every regeneration, the
    native floor's model streams it and calls no tool; ``route`` is the route state. Returns route()'s result."""
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, draft, locked=locked)
    with this_machine(router, route=route):
        return router.route(question)
