# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The deep scanner's fallback model is the model the shipped configuration names.

The daemon reads sentinel.scan.qwen_model with a fallback, used when a
configuration file has emptied the sentinel section. That fallback named a
model the catalog no longer carries, so the lookup behind it could only miss
and the scanner stayed on its rules floor. It now names the shipped default,
and this test keeps the two together.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from intergen import config as intergen_config
from intergen.dbus_daemon import InterGenDaemon


class _EmptiedSentinelSection:
    """A configuration whose sentinel section a configuration file emptied:
    every key answers with the caller's fallback."""

    def get(self, key, default=None):
        return default


class DeepScannerFallbackTests(unittest.TestCase):

    def test_the_fallback_is_the_model_the_shipped_configuration_names(self):
        asked: list[str] = []

        class _Catalog:
            def get_model_by_name(self, name):
                asked.append(name)
                return None

        daemon = SimpleNamespace(_config=_EmptiedSentinelSection(),
                                 _tools=mock.Mock())
        with mock.patch("intergen.model_manager.ModelManager", _Catalog):
            InterGenDaemon._attach_deep_scanner(daemon)

        shipped = intergen_config._DEFAULTS["sentinel"]["scan"]["qwen_model"]
        self.assertEqual(shipped, "InternVL3.5-2B")
        self.assertEqual(asked, [shipped])
        daemon._tools.attach_deep_scanner.assert_not_called()


if __name__ == "__main__":
    unittest.main()
