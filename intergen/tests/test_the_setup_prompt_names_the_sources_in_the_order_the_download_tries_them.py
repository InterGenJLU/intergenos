# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The setup prompt names the download's sources in the order it tries them.

`intergen setup` asked the person to agree to the model download under
"Source: Hugging Face (<repository>)", while the download tries the InterGenOS
mirror first and Hugging Face only when the mirror does not serve a file
matching the pin, and the reachability check before the prompt contacts the
mirror first as well: the person agreed believing another party receives the
request. The prompt now prints the model manager's own list of sources, in its
order, and what the check contacted. The check stops at the first host that
answers, so the prompt says the second host is contacted only if the first
did not answer, never that both were reached.
"""

from __future__ import annotations

import io
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlparse

from intergen import model_choice, net_diagnostics
from intergen.interfaces.types import HardwareTierLevel
from intergen.model_manager import ModelManager


class _Manager:
    """The setup flow's model manager: a real ModelManager for every source
    and address, with the choice, the license and the install stood in."""

    def __init__(self, real, model):
        self._real, self._model = real, model

    def __getattr__(self, name):
        return getattr(self._real, name)

    def get_model_by_name(self, name):
        return self._model

    def get_model_for_tier(self, tier):
        return self._model

    def resolve_for_detected(self, tier):
        return self._model

    def check_license_acceptance(self, model):
        return True

    def record_license_acceptance(self, model, *, accepted_by=""):
        pass

    def provision_model(self, model, *, progress_callback=None):
        raise AssertionError("the download was declined; nothing installs")


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "llm").mkdir()
        self.real = ModelManager(model_dir=self.root / "llm",
                                 manifest_path=self.root / "m.json",
                                 pins_path=self.root / "pins.json")
        self.model = self.real.get_model_for_tier(HardwareTierLevel.TIER_2)

    def attempted(self) -> list[str]:
        """The addresses a download of the model tries, in order, when no
        source serves a file matching its pin."""
        tried: list[str] = []
        self.model.sha256 = "ab" * 32
        with mock.patch.object(self.real, "check_license_acceptance",
                               return_value=True), \
             mock.patch.object(self.real, "_fetch_and_verify",
                               side_effect=lambda url, *a, **k:
                               tried.append(url) or False):
            self.assertFalse(self.real.download_model(self.model))
        return tried

    def prompt(self) -> str:
        """What setup prints from the recommended model to the question."""
        from intergen import setup as setup_mod
        detector = mock.Mock()
        detector.detect.return_value = SimpleNamespace(
            tier=HardwareTierLevel.TIER_2, ram_gb=32.0, gpu_vendor="amd",
            gpu_model="Test Card", gpu_vram_mb=8192,
            recommended_model=self.model.name)
        buf = io.StringIO()
        with mock.patch("intergen.hardware.HardwareDetector",
                        return_value=detector), \
             mock.patch("intergen.model_manager.ModelManager",
                        return_value=_Manager(self.real, self.model)), \
             mock.patch("intergen.setup._is_discrete_for", return_value=True), \
             mock.patch("intergen.model_choice.detect_driver_state",
                        return_value=model_choice.GpuDriverState(
                            nvidia_present=False, driver="amdgpu")), \
             mock.patch("intergen.setup._invoking_user",
                        return_value=(self.root, 1000, 1000)), \
             mock.patch("intergen.setup._chown_user"), \
             mock.patch("builtins.input", side_effect=["", "n"]), \
             mock.patch("intergen.setup._generate_auth_token"), \
             mock.patch("intergen.setup._generate_dispatch_key"), \
             mock.patch("intergen.setup._probe_model_sources",
                        return_value=net_diagnostics.ProbeResult(
                            True, net_diagnostics.REACHABLE, True, True)), \
             mock.patch("intergen.setup._restart_user_daemon",
                        return_value=True), \
             redirect_stdout(buf):
            self.assertTrue(setup_mod.run_setup())
        out = buf.getvalue()
        return out[out.index("Recommended model:"):]


class ThePromptTests(_Case):
    def test_the_printed_sources_are_the_ones_the_download_tries_in_order(self):
        attempted = self.attempted()
        self.assertEqual(len(attempted), 2)
        self.assertEqual(re.findall(r"https://\S+", self.prompt()), attempted)

    def test_each_source_is_named_with_when_it_is_used(self):
        lines = self.prompt().splitlines()
        first = next(line for line in lines if "1. " in line)
        second = next(line for line in lines if "2. " in line)
        self.assertIn("Downloaded from:", first)
        self.assertIn("InterGenOS mirror", first)
        self.assertIn("Hugging Face", second)
        self.assertIn("only if the one above fails", second)
        self.assertNotIn("Source:          Hugging Face", self.prompt())

    def test_the_check_is_told_as_it_contacts_the_hosts(self):
        hosts = [urlparse(url).netloc for url in self.attempted()]
        self.assertIn(f"setup contacted {hosts[0]} to see that a source can "
                      f"be reached, and {hosts[1]} only if {hosts[0]} did not "
                      f"answer.", self.prompt())


class TheCheckStopsAtTheFirstHostThatAnswers(_Case):
    def _contacted(self, answering):
        contacted: list[str] = []

        def resolve(host, port):
            contacted.append(host)
            return [(2, 1, 6, "", (host, port))]

        def connect(family, socktype, proto, sockaddr, timeout):
            return sockaddr[0] in answering

        hosts = [urlparse(url).netloc for url in self.attempted()]
        result = net_diagnostics.probe_hosts(
            hosts, resolve=resolve, connect=connect, route_check=lambda: True)
        return hosts, result, contacted

    def test_a_mirror_that_answers_is_the_only_host_contacted(self):
        hosts, result, contacted = self._contacted({"repo.intergenos.org"})
        self.assertTrue(result.reachable)
        self.assertEqual(contacted, [hosts[0]])

    def test_hugging_face_is_contacted_only_when_the_mirror_does_not_answer(self):
        hosts, result, contacted = self._contacted({"huggingface.co"})
        self.assertTrue(result.reachable)
        self.assertEqual(contacted, hosts)
        self.assertEqual(hosts[0], "repo.intergenos.org")


if __name__ == "__main__":
    unittest.main()
