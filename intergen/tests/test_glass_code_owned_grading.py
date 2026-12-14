# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A code-owned reply reaches the grading trace from a served turn."""

import urllib.error
import urllib.request
from unittest import mock

from intergen import glass
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.scenario.live_run import build_trace_lookup, load_glass_rows
from intergen.tests.scenario.trace import TraceView
from intergen.tests.scenario.transport import TurnResult
from intergen.tests.test_truth_screens import _OneHit, _router


def test_code_owned_delivery_is_read_by_the_live_grading_trace(tmp_path, monkeypatch):
    log = glass.GlassLogger(log_dir=str(tmp_path))
    monkeypatch.setattr(glass, "_glass", log)
    router = _router(tier=HardwareTierLevel.TIER_1, locked=True)
    del router._llm.chat, router._llm.stream_with_tools
    router._wiki_retrieval = _OneHit(None)
    turn_id = "planted-code-owned-turn"
    down = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    with mock.patch.object(urllib.request, "urlopen", side_effect=down):
        with glass.turn(turn_id, "test"):
            result = router.route("compose a poem about autumn")
    assert (result.answer_linkage.kind, result.answer_linkage.renderer) == (
        "code", "model_server_down")

    path = tmp_path / "glass.jsonl"
    all_rows = list(glass.read_rows(path))
    loaded = load_glass_rows(path)
    direct = TraceView.from_glass_rows(all_rows, trace_id=turn_id)
    live = build_trace_lookup(glass_path=path)(TurnResult(
        text=result.text, source=result.source, trace_id=turn_id))
    observed = {
        "raw_name": getattr(direct, "code_owned_delivery_name", None),
        "filter_kept_row": any(r.get("event") == "code_owned_delivery"
                               for r in loaded),
        "live_name": getattr(live, "code_owned_delivery_name", None),
    }
    print("planted_code_owned_trace", observed)
    assert observed == {"raw_name": "model_server_down",
                        "filter_kept_row": True,
                        "live_name": "model_server_down"}
