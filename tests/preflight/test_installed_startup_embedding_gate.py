# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The start-up embedding check of an installed machine, proved both ways.

tests/installed/ runs on an installed machine alone. What its check of the
start-up index reads is proved here, in the ordinary suite: against stand-ins
with the defect it must report it, against the current tree it must not.
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


def _detectors():
    """Load the gate tier's shared readers by path.

    By path rather than by import, because tests/installed/ is a gate tier with
    its own conftest, not an importable package, and because the file the gates
    actually use is the file this test must measure.
    """
    here = Path(__file__).resolve()
    root = here.parents[2]
    path = root / "tests" / "installed" / "_shape_detectors.py"
    if not path.is_file():
        raise AssertionError(
            f"{path} does not exist. Gates 6 and 7 each carry their own private "
            "copy of the shape readers, so a change to the shape has to be "
            "mirrored into two files by hand and neither copy is proved against "
            "a known-defective input.")
    spec = importlib.util.spec_from_file_location("_igos_shape_detectors", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tree_root() -> Path:
    return Path(__file__).resolve().parents[2]


class TheStartupIndexIsMeasuredAtTheEmbedder(unittest.TestCase):
    """The start-up embedding gate's reader, proved both ways."""

    def test_the_current_tree_sends_its_passages_in_bounded_requests(self):
        from intergen import wiki_retrieval
        sizes = _detectors().embedding_request_sizes(wiki_retrieval)
        self.assertEqual(sum(sizes), 200)
        self.assertGreater(len(sizes), 1)
        self.assertLessEqual(max(sizes), wiki_retrieval._EMBED_BATCH)

    def test_one_request_for_the_whole_corpus_is_reported_however_it_is_written(self):
        from intergen import wiki_retrieval

        class Whole(wiki_retrieval.WikiRetrieval):
            def _embed_pass(self, budget_s, *, at_startup):
                everything = [c.text for c in self._chunks]
                self._embedder(everything)

        stand_in = type("module", (), {"WikiRetrieval": Whole})
        self.assertEqual(_detectors().embedding_request_sizes(stand_in), [200])

    def test_an_index_that_asks_for_nothing_is_not_called_healthy(self):
        from intergen import wiki_retrieval

        class Silent(wiki_retrieval.WikiRetrieval):
            def _embed_pass(self, budget_s, *, at_startup):
                return

        shape = _detectors()
        with self.assertRaises(shape.ShapeNotRecognised):
            shape.embedding_request_sizes(type("module", (), {"WikiRetrieval": Silent}))

    def test_repeating_one_passage_does_not_cover_the_others(self):
        from intergen import wiki_retrieval

        class Repeated(wiki_retrieval.WikiRetrieval):
            def _embed_pass(self, budget_s, *, at_startup):
                for _ in range(10):
                    self._embedder([self._chunks[0].text] * 20)

        shape = _detectors()
        with self.assertRaises(shape.ShapeNotRecognised):
            shape.embedding_request_sizes(type("module", (), {"WikiRetrieval": Repeated}))


class StartupJournal(unittest.TestCase):
    """Run both installed checks with isolated journal and install-date inputs."""

    indexed = "wiki-retrieval: indexed 200 passage(s) from 200 verified page(s)"
    ready = "Web server listening on http://localhost:9000"
    written = "wiki-retrieval: index cache written under /cache (200 passages, key abc…)"
    loaded = ("wiki-retrieval: index loaded from the on-disk cache "
              "(200 passages, key abc…); no embedding request made")
    pending = "wiki-retrieval: index progress written under /cache: 32 of 200 passage(s) embedded"
    resumed = "Wiki index finished embedding between turns — wiki answers are grounded again"
    warning = ("wiki-retrieval: embedding request for passages 0-31 returned nothing usable; "
               "0 of 200 embedded so far, keyword fallback serves until the rest are embedded")
    absent = ("embedding model not present on disk yet (first-boot provisioning window?) — "
              "the embed watchdog holds and brings Layer-2 up the moment the model lands")

    def read(self, *events):
        import json
        import subprocess
        from unittest.mock import patch

        path = _tree_root() / "tests/installed/test_gate_startup_embedding_load.py"
        spec = importlib.util.spec_from_file_location("_startup_gate", path)
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)

        def journal(command, **kwargs):
            self.assertEqual(command[0], "journalctl")
            lines = []
            for event in events:
                start, pid, text = event if isinstance(event, tuple) else ("a", "4", event)
                # Journal order is significant even within a single second.
                if "json" in command:
                    lines.append(json.dumps({"_SYSTEMD_INVOCATION_ID": start, "_PID": pid,
                                             "__REALTIME_TIMESTAMP": "1000000", "MESSAGE": text}))
                else:
                    lines.append(f"2026-12-28T12:00:01-0600 host intergen[{pid}]: {text}")
            return subprocess.CompletedProcess(command, 0, "\n".join(lines), "")

        with patch.object(gate, "installed_release_install_date", return_value=0), \
                patch.object(gate.subprocess, "run", journal):
            records = gate.startups.__wrapped__()
        gate.test_the_documentation_index_is_populated_after_every_start(records)
        gate.test_the_interface_does_not_accept_turns_while_an_embedding_backlog_drains(records)

    def test_a_full_load_write_or_completed_resume_counts(self):
        self.read(self.indexed, self.loaded, self.ready)
        self.read(self.indexed, self.written, self.ready)
        self.read(self.indexed, self.pending, self.ready, self.resumed)

    def test_an_indexed_count_does_not_prove_complete_vectors(self):
        for event in (self.warning, self.pending, self.loaded.replace("200", "199"),
                      self.written.replace("200", "201"), ""):
            with self.subTest(event=event), self.assertRaises(AssertionError):
                self.read(self.indexed, event, self.ready)

    def test_the_thread_start_is_not_a_listener(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.loaded, "Web server thread started; it binds http://localhost")

    def test_a_timeout_after_listening_fails_even_in_the_same_second(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.written, self.ready, "embed() request failed: timeout")

    def test_a_listener_without_an_index_is_not_hidden_by_an_earlier_good_start(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.loaded, self.ready, ("b", "4", self.ready))

    def test_the_current_warning_invalidates_a_report_of_success(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.written, self.warning, self.ready)

    def test_another_start_cannot_supply_the_missing_evidence(self):
        for start, pid in (("b", "4"), ("a", "5")):
            with self.subTest(start=start, pid=pid), self.assertRaises(AssertionError):
                self.read(self.indexed, self.ready, (start, pid, self.loaded))
            with self.subTest(start=start, pid=pid), self.assertRaises(AssertionError):
                self.read(self.indexed, self.loaded, (start, pid, self.ready))

    def test_the_first_start_cannot_complete_the_second_one(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.loaded, self.ready, self.indexed, self.ready)

    def test_a_start_before_the_models_are_there_is_not_held_against_the_next_one(self):
        self.read(self.absent, self.indexed, self.warning, self.ready,
                  *(("b", "5", text) for text in (self.indexed, self.loaded, self.ready)))

    def test_a_machine_that_was_never_set_up_has_shown_nothing(self):
        with self.assertRaises(AssertionError):
            self.read(self.absent, self.indexed, self.warning, self.ready)

    def test_a_model_gone_after_a_complete_start_is_not_excused(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.loaded, self.ready,
                      *(("b", "5", text) for text in (
                          self.absent, self.indexed, self.warning, self.ready)))

    def test_a_missing_model_excuses_its_own_start_alone(self):
        with self.assertRaises(AssertionError):
            self.read(self.absent, self.indexed, self.warning, self.ready,
                      *(("b", "5", text) for text in (self.indexed, self.warning, self.ready)))
