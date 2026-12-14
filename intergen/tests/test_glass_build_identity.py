# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A served turn records the running code and installed package identity."""

import hashlib
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import intergen
from intergen import glass, package_record
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.test_truth_screens import _OneHit, _router


def _code_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if ("tests" in relative.parts or "__pycache__" in relative.parts
                or path.is_symlink() or not path.is_file()):
            continue
        digest.update(str(relative).encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def test_every_row_of_a_planted_turn_carries_its_build(tmp_path, monkeypatch):
    database = tmp_path / "pkm.db"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE installed (name TEXT, version TEXT, "
                           "release INTEGER, superseded_by TEXT)")
        connection.execute("INSERT INTO installed VALUES (?, ?, ?, NULL)",
                           ("intergen", intergen.__version__, 374))
    monkeypatch.setattr(package_record, "PKM_DB", database)
    assert package_record.version_status() == (
        f"{intergen.__version__}-374", True, package_record.READ_RECORD)

    log = glass.GlassLogger(log_dir=str(tmp_path / "glass"))
    monkeypatch.setattr(glass, "_glass", log)
    router = _router(tier=HardwareTierLevel.TIER_1, locked=True)
    del router._llm.chat, router._llm.stream_with_tools
    router._wiki_retrieval = _OneHit(None)
    turn_id = "planted-build-identity-turn"
    down = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    with mock.patch.object(urllib.request, "urlopen", side_effect=down):
        with glass.turn(turn_id, "test"):
            router.route("compose a poem about autumn")

    rows = [row for row in glass.read_rows(tmp_path / "glass/glass.jsonl")
            if row["turn_id"] == turn_id]
    assert rows
    builds = [row["build"] for row in rows]
    assert all(build == builds[0] for build in builds)
    expected = {
        "package_record": f"{intergen.__version__}-374",
        "package_record_state": package_record.READ_RECORD,
        "release_known": True,
        "code_path": str(Path(intergen.__file__).resolve()),
        "code_sha256": _code_digest(Path(intergen.__file__).resolve().parent),
    }
    print("planted_build_identity", builds[0], "rows", len(rows))
    assert builds[0] == expected
