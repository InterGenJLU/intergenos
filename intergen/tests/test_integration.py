# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Integration test — full InterGen stack on real hardware.

Run AFTER merging both branches (intergen-port + intergen-tools).
Validates: hardware detection → model loading → llama-server → tool
registry → router → tool execution → inference response.

Usage:
    python3 -m intergen.tests.test_integration

Requires:
    - llama-server installed (/usr/local/bin/llama-server)
    - At least one model downloaded (/var/lib/intergen/models/llm/)
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import unittest
import urllib.request

import pytest
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(name)s %(levelname)s %(message)s")
log = logging.getLogger("integration")

# On-hardware integration suite (see module docstring): it exercises a REAL
# llama-server against REAL downloaded models. On a host without the
# provisioned stack these tests used to FAIL under plain pytest collection —
# indistinguishable from genuine regressions (the 22-failure wall,
# 2026-07-06). Skip loudly instead; the suite runs in full on provisioned
# fleet hardware.
import shutil as _shutil

_LLAMA_BIN = (
    _shutil.which("llama-server")
    or next((p for p in ("/usr/local/bin/llama-server", "/usr/bin/llama-server")
             if Path(p).exists()), None)
)
_MODELS_DIR = Path("/var/lib/intergen/models/llm")
_HAVE_MODELS = _MODELS_DIR.is_dir() and any(_MODELS_DIR.glob("*.gguf"))
requires_provisioned_stack = unittest.skipUnless(
    _LLAMA_BIN and _HAVE_MODELS,
    "on-hardware integration suite: requires installed llama-server + "
    "downloaded models (run on a provisioned fleet box)",
)


@requires_provisioned_stack
class TestHardwareToModelPipeline(unittest.TestCase):
    """Test: hardware detect → model select → model exists."""

    def test_tier_to_model(self):
        from intergen.hardware import HardwareDetector
        from intergen.model_manager import ModelManager

        detector = HardwareDetector()
        tier = detector.detect()
        log.info("Hardware: Tier %d, %.1f GB RAM, GPU=%s",
                 tier.tier.value, tier.ram_gb, tier.gpu_vendor)

        mm = ModelManager()
        model = mm.get_model_for_tier(tier.tier)
        log.info("Recommended: %s %s (%.1f GB)", model.name, model.quant, model.size_gb)

        # At minimum Tier 1 model should be downloaded from pipeline test
        downloaded = mm.list_downloaded()
        self.assertGreater(len(downloaded), 0, "No models downloaded")
        log.info("Downloaded models: %d", len(downloaded))


@requires_provisioned_stack
class TestLlamaServerLifecycle(unittest.TestCase):
    """Test: start → health → inference → stop."""

    def setUp(self):
        from intergen.llama_manager import LlamaManager
        self.mgr = LlamaManager()

        # Find a downloaded LLM (not embedding model)
        from intergen.model_manager import ModelManager
        mm = ModelManager()
        models = mm.list_downloaded()
        llm_models = [m for m in models if "embed" not in m.name.lower()]
        self.assertGreater(len(llm_models), 0,
                           "No LLM models downloaded (embedding models can't serve chat)")

        # Use the smallest LLM
        self.model = min(llm_models, key=lambda m: m.size_gb)
        log.info("Using model: %s (%s)", self.model.name, self.model.local_path)

    # This case starts its OWN server on a free ephemeral port and polls that
    # server; it is not reaching for the machine's model server, which is the
    # thing intergen/tests/conftest.py exists to refuse. The marker is the
    # visible way to say so, and it is registered in pytest.ini.
    @pytest.mark.reaches_a_server_it_starts_itself
    def test_server_lifecycle(self):
        # Start — on a free ephemeral port: this box's resident daemon
        # legitimately holds 8080, and the manager's foreign-holder guard
        # correctly refuses it (decided 2026-07-24: the suite never assumes
        # exclusive ownership of the production port).
        from intergen.tests.test_llama_launch import _free_port
        success = self.mgr.start(
            self.model.local_path,
            port=_free_port(),
            context_size=2048,
            gpu_layers=0,
        )
        self.assertTrue(success, f"Server failed to start: {self.mgr._last_error}")

        try:
            # Health
            health = self.mgr.health()
            self.assertTrue(health.running)
            self.assertTrue(health.model_loaded)
            log.info("Health: running=%s, model_loaded=%s", health.running, health.model_loaded)

            # Inference
            endpoint = self.mgr.get_endpoint()
            req_data = json.dumps({
                "model": "test",
                "messages": [
                    {"role": "user", "content": "Say hello in exactly 3 words."}
                ],
                "max_tokens": 200,
                "temperature": 0.1,
            }).encode()

            req = urllib.request.Request(
                endpoint,
                data=req_data,
                headers={"Content-Type": "application/json",
                         **self.mgr.headers_for(endpoint)},
            )

            with urllib.request.urlopen(req, timeout=120) as resp:
                result = json.loads(resp.read())

            choices = result.get("choices", [])
            self.assertGreater(len(choices), 0, "No choices in response")

            msg = choices[0].get("message", {})
            content = msg.get("content", "")
            reasoning = msg.get("reasoning_content", "")

            # Qwen3.5 may put everything in reasoning_content
            has_output = bool(content.strip()) or bool(reasoning.strip())
            self.assertTrue(has_output, "Both content and reasoning_content are empty")

            usage = result.get("usage", {})
            log.info("Inference: %d prompt + %d completion tokens",
                     usage.get("prompt_tokens", 0),
                     usage.get("completion_tokens", 0))
            if content.strip():
                log.info("Response: %s", content.strip()[:100])
            if reasoning.strip():
                log.info("Reasoning: %s...", reasoning.strip()[:100])

        finally:
            # Always stop the server
            self.mgr.stop()
            self.assertFalse(self.mgr.is_running())
            log.info("Server stopped cleanly")


@requires_provisioned_stack
class TestToolExecution(unittest.TestCase):
    """Test all 7 tools execute correctly on real system."""

    def test_run_command(self):
        from intergen.tests.tool_process_fixture import the_program_is_started_here
        from intergen.tools.run_command import RunCommandTool
        tool = RunCommandTool()
        with the_program_is_started_here():
            result = tool.execute({"command": "uname -a"})
        self.assertTrue(result.success)
        self.assertIn("intergenos", result.content.lower())

    def test_read_file(self):
        from intergen.tools.read_file import ReadFileTool
        tool = ReadFileTool()
        result = tool.execute({"path": "/etc/os-release"})
        self.assertTrue(result.success)

    def test_write_file(self):
        from intergen.tools.write_file import WriteFileTool
        import tempfile
        tool = WriteFileTool()
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f:
            path = f.name
        try:
            result = tool.execute({"path": path, "content": "integration test\n"})
            self.assertTrue(result.success)
            self.assertEqual(Path(path).read_text(), "integration test\n")
        finally:
            Path(path).unlink(missing_ok=True)

    def test_manage_services(self):
        from intergen.tools.manage_services import ManageServicesTool
        tool = ManageServicesTool()
        result = tool.execute({"action": "is-active", "service": "NetworkManager"})
        self.assertTrue(result.success)

    def test_open_application_list(self):
        from intergen.tools.open_application import OpenApplicationTool
        tool = OpenApplicationTool()
        result = tool.execute({"list_apps": True})
        self.assertTrue(result.success)
        self.assertIn("Installed applications", result.content)

    def test_manage_packages_graceful_when_pkm_absent(self):
        # The pkm-absent guard must fail GRACEFULLY (clean message, success=False).
        # Mock absence so this is deterministic — pkm is a shipped InterGenOS
        # component now, so relying on the environment lacking it (the old test's
        # premise) goes red on every real install.
        from unittest.mock import patch
        from intergen.tools.manage_packages import ManagePackagesTool
        tool = ManagePackagesTool()
        with patch("intergen.tools.manage_packages.shutil.which", return_value=None):
            result = tool.execute({"action": "list"})
        self.assertFalse(result.success)
        self.assertIn("not installed", result.content.lower())

    def test_manage_packages_list_when_pkm_present(self):
        # When pkm IS present (the real InterGenOS state), `list` succeeds and
        # returns the package listing — never the absent-guard message.
        import shutil
        from intergen.tools.manage_packages import ManagePackagesTool
        if shutil.which("pkm") is None:
            self.skipTest("pkm not installed in this environment")
        result = ManagePackagesTool().execute({"action": "list"})
        self.assertTrue(result.success)
        self.assertNotIn("pkm is not installed", result.content.lower())


# THE ONE CONDITION UNDER WHICH THE DAEMON CASE BELOW DOES NOT RUN. It starts a
# second daemon, and that daemon loads the machine's model onto a card. When
# another engine already has layers on a card, the second engine shares that
# card's memory with it and, where the two do not fit, aborts at load and leaves
# a core dump, so the case would measure that contention rather than the
# daemon. It then skips by name, the holder in the reason. An engine that puts
# no layers on a card (--device none, or zero layers, as the daemon's own
# embedder runs) holds nothing and does not count, and a daemon configured to
# serve on the processor contends for no card. Cards are not told apart: on a
# machine with two, an engine on the other card skips the case too, by name,
# which costs coverage there and hides no failure.
_GPU_LAYER_OPTIONS = ("-ngl", "--gpu-layers", "--n-gpu-layers")
_DEVICE_OPTIONS = ("-dev", "--device")


def _option_value(argv: list[str], names: tuple[str, ...]) -> str | None:
    """The value ``argv`` gives the first of ``names`` it carries, or None."""
    for i, arg in enumerate(argv):
        for name in names:
            if arg == name and i + 1 < len(argv):
                return argv[i + 1]
            if arg.startswith(name + "="):
                return arg.split("=", 1)[1]
    return None


def _puts_layers_on_a_card(argv: list[str]) -> bool:
    """Whether an engine started with ``argv`` loads layers onto a card.

    --device none keeps every layer off every card. Otherwise the layer count
    decides, and an absent or non-numeric one ("auto", "all") is the engine's
    own default, which offloads whenever a card is present.
    """
    if (_option_value(argv, _DEVICE_OPTIONS) or "").strip().lower() == "none":
        return False
    try:
        return int(_option_value(argv, _GPU_LAYER_OPTIONS)) != 0
    except (TypeError, ValueError):
        return True


def _started_by_this_process(pid: int) -> bool:
    """Whether ``pid`` descends from this process: an engine this run started."""
    me = os.getpid()
    for _ in range(64):
        if pid == me:
            return True
        if pid <= 1:
            return False
        try:
            with open(f"/proc/{pid}/status") as status:
                pid = next(int(line.split()[1]) for line in status
                           if line.startswith("PPid:"))
        except (OSError, StopIteration, ValueError):
            return False
    return False


def engine_already_on_a_card() -> str | None:
    """A running engine this process did not start that has layers on a card,
    described, or None when there is none.

    Matched on the program name in each process's own argument list, never on
    a substring of a joined command line, so nothing here matches itself.
    """
    for entry in sorted(os.listdir("/proc")):
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = [a.decode(errors="replace")
                        for a in f.read().split(b"\0") if a]
        except OSError:
            continue
        if not argv or os.path.basename(argv[0]) != "llama-server":
            continue
        if not _puts_layers_on_a_card(argv) or _started_by_this_process(pid):
            continue
        return (f"llama-server pid {pid} ({argv[0]}, --n-gpu-layers "
                f"{_option_value(argv, _GPU_LAYER_OPTIONS) or 'unset'}, "
                f"--device {_option_value(argv, _DEVICE_OPTIONS) or 'unset'}) "
                f"has layers on a card")
    return None


@requires_provisioned_stack
class TestDBusDaemon(unittest.TestCase):
    """Test D-Bus daemon initializes all subsystems."""

    # Same as the lifecycle case above: this one brings up its own daemon on a
    # per-run bus name and asks that daemon for its health, so its requests are
    # its own. Marked rather than exempted by file name, and registered in
    # pytest.ini.
    @pytest.mark.reaches_a_server_it_starts_itself
    def test_daemon_startup(self):
        # A unique per-run bus name: the resident production daemon owns
        # com.intergenos.InterGen on this box, and the single-instance guard
        # correctly refuses a duplicate (decided 2026-07-24: the suite never
        # assumes exclusive ownership of the production bus name). The guard
        # itself stays under test — it is the refusal path the resident daemon
        # exercised when this test collided with it.
        import os
        import socket
        from unittest import mock
        from intergen import dbus_daemon as dd
        from intergen.config import Config
        test_name = f"com.intergenos.InterGenTest{os.getpid()}"

        # The skip, by name, before anything is started (see
        # engine_already_on_a_card above).
        if str(Config().get("llama_server.gpu_layers", "auto")).strip() != "0":
            holder = engine_already_on_a_card()
            if holder is not None:
                reason = (f"another engine already holds the GPU: {holder}. A "
                          f"second engine loading the model onto a card that "
                          f"is already serving aborts at load where the two do "
                          f"not fit, so this case runs where no other engine "
                          f"has layers on a card.")
                log.warning("test_daemon_startup skipped: %s", reason)
                self.skipTest(reason)

        # The SAME reasoning as the bus name, applied to the SERVING PORTS.
        # start_service step 3 launches the model servers on the FIXED
        # llama_server.port / .embedding_port (8080/8081) — the ports the
        # resident daemon serves on. Standing a second daemon up on them made
        # this test contend for the live serving sockets: measured on a box
        # running a persistence battery, the resident daemon's restarts then hit
        # "port 8080 not yet bindable — a prior socket has not released" and came
        # up model-degraded. Handing the test daemon two ephemeral ports keeps it
        # a REAL daemon start (nothing is mocked away) while making the test
        # incapable of disturbing whatever is serving on the box.
        def _free_port() -> int:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                return s.getsockname()[1]

        chat_port, embed_port = _free_port(), _free_port()
        # And the panel's port, for the same reason: web_server.port is shipped
        # as 8089, where the resident daemon's panel listens. A daemon bound
        # there met that panel and served nothing of its own, and on a machine
        # with no resident daemon it would serve the real panel port for as
        # long as the case ran.
        panel_port = _free_port()
        real_get = Config.get

        def _get(self, key, default=None):
            if key == "llama_server.port":
                return chat_port
            if key == "llama_server.embedding_port":
                return embed_port
            if key == "web_server.port":
                return panel_port
            return real_get(self, key, default)

        with mock.patch.object(dd, "SERVICE_NAME", test_name), \
                mock.patch.object(Config, "get", _get):
            daemon = dd.InterGenDaemon()
            # Stopped however the case ends, and registered before the start so
            # a start that raises part-way is stopped too. The stop used to be
            # the case's last line, so a failed assertion left the daemon
            # running with its watchdog, which relaunches a down engine every
            # half minute for the rest of the run.
            self.addCleanup(daemon.stop_service)
            daemon.start_service()

            status = json.loads(daemon.status())
            self.assertTrue(status["running"])
            self._assert_the_engine_came_up(status, "Status")
            self.assertIsNotNone(status["tier"])
            # Tier is HARDWARE-RESOLVED — a hardcoded expected level encodes
            # one box class (the old ==2 was false on any serving-class host).
            # Assert the two reporting surfaces agree and the level is valid.
            tier_info = json.loads(daemon.get_tier())
            self.assertIn("level", tier_info)
            self.assertIn("ram_gb", tier_info)
            self.assertIn(status["tier"]["level"], (1, 2, 3))
            self.assertEqual(status["tier"]["level"], tier_info["level"])

            self._assert_the_panel_serves(daemon, panel_port)

            # Ask returns skeleton response
            response = json.loads(daemon.ask("test"))
            self.assertIn("response", response)

            # The direct calls above never cross the bus, so they cannot
            # prove the registered dispatch path. Round-trip Status over the
            # bus so on_method_call -> invocation.return_value is exercised —
            # the surface register_object_with_closures2 owns. The call MUST
            # be async under a running main loop: the daemon registered from
            # this thread, so its dispatch fires only when this thread's main
            # context iterates — a call_sync here blocks that context and
            # deadlocks to a client-side timeout (measured, first wedge run).
            import time
            import warnings
            import gi
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib
            bus = Gio.bus_get_sync(Gio.BusType.SESSION)
            holder = {}

            def _on_reply(source, res):
                try:
                    holder["reply"] = source.call_finish(res)
                except Exception as e:  # noqa: BLE001 — surfaced via assert
                    holder["error"] = e

            bus.call(
                test_name, dd.OBJECT_PATH, dd.INTERFACE_NAME, "Status",
                None, GLib.VariantType("(s)"),
                Gio.DBusCallFlags.NONE, 5000, None, _on_reply,
            )
            # Pump the default context until the reply lands. The timeout
            # source is the anti-hang guard — it wakes a blocked iteration so
            # the deadline is always re-checked, and the assertion reports
            # the failure instead of wedging the run.
            #
            # Scoped third-party warning disposition, NOT a mask of our own
            # surface: PyGObject's GLib override consults the asyncio
            # event-loop policy on every iteration; that API is deprecated on
            # Python 3.14 (removal slated 3.16), so gi/events.py and
            # gi/_ossighelper.py emit DeprecationWarnings that are
            # PyGObject's to fix upstream. Only those two gi modules are
            # filtered; a warning from intergen code still surfaces.
            GLib.timeout_add_seconds(8, lambda: False)
            ctx = GLib.MainContext.default()
            deadline = time.monotonic() + 8
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore", category=DeprecationWarning,
                    module=r"gi\.(events|_ossighelper)")
                while not holder and time.monotonic() < deadline:
                    ctx.iteration(True)
            self.assertIn(
                "reply", holder,
                f"bus round-trip failed: {holder.get('error', 'no reply')}")
            bus_status = json.loads(holder["reply"].unpack()[0])
            self.assertTrue(bus_status["running"])
            self._assert_the_engine_came_up(bus_status, "Status over the bus")

            self._assert_the_stop_is_clean(daemon)

    def _assert_the_engine_came_up(self, status: dict, where: str) -> None:
        """The daemon's chat engine is serving, as `intergen status` reads it.

        status["running"] is the daemon PROCESS, and it is True for a daemon
        whose engine never started. This case used to stop there, so on a
        machine whose engine aborts at model load it passed with every start
        attempt aborted behind it. The two fields asserted here are the ones
        `intergen status` turns into "Running: DEGRADED" and "[-] llama_server".
        """
        self.assertIsNone(
            status.get("model_server_down"),
            f"{where}: the daemon is up but its chat engine is not: "
            f"{status.get('model_server_down')}")
        self.assertTrue(
            status.get("components", {}).get("llama_server"),
            f"{where}: the daemon reports no running chat engine")

    def _assert_the_panel_serves(self, daemon, port: int) -> None:
        """The daemon's panel answers on the port the case handed it, and the
        daemon's status says the panel is serving.

        The panel binds on its own thread, so the page is polled until it
        answers or the deadline passes; the answer is the panel's own page,
        not merely a socket that accepts."""
        deadline = time.monotonic() + 15
        answer = None
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/",
                                            timeout=5) as page:
                    answer = page.status
                break
            except OSError as e:
                answer = e
                time.sleep(0.2)
        self.assertEqual(
            answer, 200,
            f"the daemon's panel did not answer on 127.0.0.1:{port}: {answer}")
        status = json.loads(daemon.status())
        self.assertIn("panel_down", status)
        self.assertIsNone(status["panel_down"])
        self.assertTrue(status["components"].get("panel"))

    def _assert_the_stop_is_clean(self, daemon) -> None:
        """The daemon stops with nothing logged as an error, and its panel's
        thread has ended.

        The stop used to race the panel's bind watchdog: after a refused bind
        the watchdog's next retry made a site on the runner the stop had just
        cleaned up and logged "Web server thread crashed (RuntimeError: Call
        runner.setup() before making a site)"; after a bind that held, nothing
        stopped the thread's event loop, so the stop waited out its join and
        left the thread running."""
        thread = daemon._web_thread
        with self.assertNoLogs("intergen.dbus_daemon", level="ERROR"):
            daemon.stop_service()
            ended_with_the_stop = thread is None or not thread.is_alive()
            # What the thread still does after the stop returns is part of the
            # stop, so it is given time to do it while the log is watched.
            if thread is not None:
                thread.join(15)
        self.assertTrue(ended_with_the_stop,
                        "the daemon's panel thread was still running when its "
                        "stop returned")


@requires_provisioned_stack
@pytest.mark.reaches_the_session_bus
class TestCLI(unittest.TestCase):
    """Test CLI commands work."""

    # The status and tier commands ask the assistant over the session bus. They
    # ask a bus of this class's own, which can activate nothing, where the
    # TREE's daemon holds the assistant's name; never the bus the run was
    # handed, where the installed daemon answered, or was started by the call.
    # See intergen/tests/private_session_bus.py and
    # intergen/tests/the_trees_daemon_on_its_bus.py.
    @classmethod
    def setUpClass(cls):
        from unittest import mock
        from intergen.tests import private_session_bus
        from intergen.tests.the_trees_daemon_on_its_bus import TheTreesDaemon

        cls._bus = private_session_bus.PrivateSessionBus()
        try:
            cls._daemon = TheTreesDaemon(cls._bus)
        except BaseException:
            cls._bus.close()
            raise
        cls._address = mock.patch.dict(
            os.environ, {"DBUS_SESSION_BUS_ADDRESS": cls._bus.address})
        cls._address.start()

    @classmethod
    def tearDownClass(cls):
        cls._address.stop()
        cls._daemon.close()
        cls._bus.close()

    def test_status(self):
        import subprocess
        repo_root = Path(__file__).resolve().parents[2]
        # The bound is an anti-hang guard, NOT a latency contract. `status` calls
        # the live daemon over D-Bus with cli.try_dbus's own 5s budget; when the
        # daemon is busy serving, that whole budget is spent before the CLI
        # prints its (correct, loud) "daemon is busy" banner and exits 0. Add
        # interpreter start + the intergen.cli import chain (~1.4s measured idle)
        # and a 10s bound leaves under 5s of headroom — which a full-suite run on
        # a live box, driving the same daemon from other tests, does not have.
        # The assertions below are what this test actually guarantees; only the
        # arbitrary wall bound moved.
        result = subprocess.run(
            [sys.executable, "-m", "intergen.cli", "status"],
            capture_output=True, text=True, timeout=60,
            cwd=str(repo_root),
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("InterGen Status", result.stdout)

    def test_tier(self):
        import subprocess
        repo_root = Path(__file__).resolve().parents[2]
        result = subprocess.run(
            [sys.executable, "-m", "intergen.cli", "tier"],
            capture_output=True, text=True, timeout=10,
            cwd=str(repo_root),
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("Hardware Tier", result.stdout)

    def test_tools(self):
        import subprocess
        repo_root = Path(__file__).resolve().parents[2]
        result = subprocess.run(
            [sys.executable, "-m", "intergen.cli", "tools"],
            capture_output=True, text=True, timeout=10,
            cwd=str(repo_root),
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("run_command", result.stdout)


if __name__ == "__main__":
    print("=" * 60)
    print("InterGen Integration Test Suite")
    print("Running on real InterGenOS hardware")
    print("=" * 60)
    print()
    unittest.main(verbosity=2)
