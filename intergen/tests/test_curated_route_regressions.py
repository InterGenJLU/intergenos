# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Previously curated questions keep their route with deterministic probe data.

The table retains the original row identifiers and route labels. The router
and shipped teaching corpus execute normally on the keyword retrieval path;
only the system probes are replaced. Row 97 replays the networking entry present
in its recorded answer because keyword retrieval differs at that boundary.
BASE_ROUTE records the result of this same fixture at the input revision.
Row 97 is the named correction: its weak local-address candidate is refused
and generation is deferred. The current-state questions in rows 33, 36, 39
and 148 now use the identity, live-reading and direct-answer paths; their
probe and rendering boundaries are checked explicitly. Other rows retain the
recorded route.
Live embedding selection and the correctness of the recorded answer are not
measured by this route regression.
"""
import csv
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from intergen.interfaces.types import ToolResult
from intergen.tests.test_compound_howto_routing import router


ROWS = list(csv.DictReader(
    Path(__file__).with_name("curated_route_regressions.tsv").open(), delimiter="\t"))


def test_regression_table_population():
    assert len(ROWS) == 148
    assert len({row["IDX"] for row in ROWS}) == 148


CURATED = {"explain", "keyword", "cache", "direct_answer", "ip_answer", "identity"}
# Row 39, "check my memory": a check, status or how-is request about this
# machine's state is answered by a fixed read-only command rendered in code,
# here free -h's available and total memory.
CURRENT_STATE_ROUTES = {"33": "identity", "36": "keyword", "39": "direct_answer",
                        "148": "keyword"}
CPU_COMMAND = "ps -eo pcpu,pmem,comm --sort=-pcpu --no-headers"
CPU_READING = "90.0 1.0 example-worker\n"


def route_row(router, row):
    router._state_cache = SimpleNamespace(
        matches_state_keyword=lambda q: "kernel" in q.lower(),
        lookup_for_query=lambda q: "6.12-example" if "kernel" in q.lower() else None,
        get_system_map_data=lambda q: None,
    )
    outputs = {
        "hostname": "example",
        "uptime -p": "up 3 hours",
        "df -h --output=size,avail /": "Size Avail\n250G 118G",
        "free -h": "               total used free shared buff/cache available\n"
                   "Mem:           16Gi 4Gi 8Gi 0Gi 4Gi 12Gi\nSwap: 0B 0B 0B",
        "uname -r": "6.12-example",
        "uname -m": "x86_64",
        CPU_COMMAND: CPU_READING,
        "cat /etc/os-release": 'PRETTY_NAME="InterGenOS example"\nNAME="InterGenOS"\nVERSION="example"\nID=intergenos',
        "lscpu": "Architecture: x86_64\nCPU(s): 8\nModel name: Example CPU",
        "nproc": "8",
        "df -h": "Filesystem Size Used Avail Use% Mounted on\n/dev/example 250G 132G 118G 53% /",
        "lspci": "00:02.0 VGA compatible controller: Example Graphics",
    }

    def execute(call, **kwargs):
        command = call.arguments.get("command", "")
        return ToolResult(call_id=call.call_id, name=call.name,
                          content=outputs.get(command, "example probe output"),
                          success=True)

    router._tools.execute = mock.Mock(side_effect=execute)
    if row["IDX"] == "97":
        chosen = next(e for e in router._howto._entries if e.id == "net-status")
        router._howto._embeddings = object()
        router._howto._retrieve_embedding = mock.Mock(return_value=(chosen, 0.757, False))
    return router.route(row["QUERY"], decide_only=row["IDX"] == "97")


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row["IDX"])
def test_recorded_curated_route(router, row, request):
    result = route_row(router, row)
    request.node.user_properties.extend([
        ("row_idx", row["IDX"]), ("captured_route", row["ROUTE"]),
        ("observed_route", result.source), ("used_llm", str(result.used_llm)),
    ])
    assert not result.used_llm
    if row["IDX"] == "97":
        assert result.source == "llm_freeform"
        assert not result.handled
    else:
        assert result.source in CURATED
        expected = CURRENT_STATE_ROUTES.get(row["IDX"], row["BASE_ROUTE"])
        assert result.source == expected, (row["IDX"], result.source, result.text)
    if row["IDX"] == "33":
        assert "InterGenOS" in result.text
        assert result.tool_calls == []
    elif row["IDX"] == "36":
        assert [c.arguments["command"] for c in result.tool_calls] == ["uname -m"]
        assert "x86_64" in result.text
    elif row["IDX"] == "39":
        assert [c.args[0].arguments["command"]
                for c in router._tools.execute.call_args_list] == ["free -h"]
        router._llm.chat.assert_not_called()
        assert result.text == "You have 12Gi of memory available (of 16Gi total)."
    elif row["IDX"] == "148":
        assert [c.arguments["command"] for c in result.tool_calls] == [CPU_COMMAND]
        router._llm.chat.assert_not_called()
        assert "example-worker" in result.text
        assert "90% CPU" in result.text
        assert "1% memory" in result.text
