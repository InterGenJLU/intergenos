# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Verify the build and routing evidence used by a stored-turn re-fire."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess


class ProvenanceError(ValueError):
    """A build proof does not cover the named input."""


# Stage 1's accepted source and test-tool files, by exact repository path.
STAGE1_FILES = frozenset({
    "intergen/bus_progress.py", "intergen/cloud/http_adapter.py",
    "intergen/dbus_daemon.py", "intergen/glass.py", "intergen/router.py",
    "intergen/tests/scenario/failure_map.py", "intergen/tests/scenario/live_run.py",
    "intergen/tests/scenario/trace.py", "intergen/tests/test_dbus_timing_glass.py",
    "intergen/tests/test_glass_build_identity.py",
    "intergen/tests/test_glass_code_owned_grading.py",
    "intergen/tests/test_glass_outbound_attempts.py",
    "intergen/tests/test_glass_review_card.py",
    "intergen/tests/test_glass_turn_lifecycle.py",
    "intergen/tests/test_glass_turn_page.py",
    "intergen/tests/test_scenario_failure_map.py",
    "intergen/tests/test_the_walk_asks_the_class_at_its_one_acting_place.py",
    "intergen/tests/test_wiki_citation_provenance.py",
    "intergen/tests/test_wiki_grounding_declares_its_index.py",
    "intergen/tools/web_search.py", "intergen/turn_wait.py", "intergen/web_server.py",
})
STEP2_COMMIT = "2840418eb9ccc52fd94c1a9005fe963505ad8fa4"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked_file(spec: dict) -> Path:
    if (not isinstance(spec, dict) or not isinstance(spec.get("path"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", str(spec.get("sha256")))):
        raise ProvenanceError("proof lacks a file path and SHA-256")
    path = Path(spec["path"])
    if file_sha256(path) != spec["sha256"]:
        raise ProvenanceError(f"proof file differs: {path}")
    return path


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["/usr/bin/git", "-C", str(repo), *args],
                                   stderr=subprocess.PIPE, timeout=30)


def _ancestor(repo: Path, earlier: str, later: str) -> bool:
    done = subprocess.run(["/usr/bin/git", "-C", str(repo), "merge-base",
                           "--is-ancestor", earlier, later],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30)
    return done.returncode == 0


def code_digest(repo: Path, commit: str) -> str:
    """Reproduce glass._build_identity from the committed package files."""
    members = []
    for item in _git(repo, "ls-tree", "-r", "-z", commit, "intergen").split(b"\0"):
        if not item:
            continue
        meta, name = item.split(b"\t", 1)
        mode, kind, blob = meta.split()
        relative = name.removeprefix(b"intergen/")
        parts = relative.split(b"/")
        if (kind != b"blob" or mode == b"120000" or b"tests" in parts
                or b"__pycache__" in parts):
            continue
        members.append((relative, blob.decode("ascii")))
    if not members:
        raise ProvenanceError("refire commit has no package files")
    digest = hashlib.sha256()
    for relative, blob in sorted(members):
        digest.update(relative)
        digest.update(b"\0")
        digest.update(hashlib.sha256(_git(repo, "cat-file", "blob", blob)).digest())
    return digest.hexdigest()


def _build_line(path: Path) -> str:
    matches = [row for row in path.read_text().splitlines()
               if row.startswith("SUPERVISOR_BUILD ")]
    if len(matches) != 1:
        raise ProvenanceError(f"stored run lacks one build record: {path}")
    return matches[0]


def _tree_line(path: Path) -> str:
    matches = [row for row in path.read_text().splitlines()
               if row.startswith("tree_head ")]
    if len(matches) != 1:
        raise ProvenanceError(f"routing run lacks one tree head: {path}")
    return matches[0].split(" ", 1)[1]


def verify_build_proof(proof_path: Path, record_root: Path, repo: Path,
                       candidate_commit: str) -> dict:
    """Check both recorded builds, the exact file delta and routing parity."""
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    if (not isinstance(proof, dict) or proof.get("candidate_commit") != candidate_commit
            or not re.fullmatch(r"[0-9a-f]{40}", str(proof.get("refire_commit")))):
        raise ProvenanceError("proof names another candidate or no re-fire commit")
    refire_commit = proof["refire_commit"]
    routing = proof.get("routing")
    if not isinstance(routing, dict) or routing.get("step2_commit") != STEP2_COMMIT:
        raise ProvenanceError("proof names another step 2 build")
    if not (_ancestor(repo, candidate_commit, STEP2_COMMIT)
            and _ancestor(repo, STEP2_COMMIT, refire_commit)):
        raise ProvenanceError("re-fire is not a stage 1 descendant of the candidate")

    expected_path = checked_file(proof["candidate_expected_build"])
    if expected_path.resolve() != (record_root / "provenance/candidate_expected_build.json").resolve():
        raise ProvenanceError("stored build proof is outside the selected record")
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    if expected.get("commit") != candidate_commit or not isinstance(expected.get("version"), str):
        raise ProvenanceError("stored build is not the review candidate")
    source_pins = expected.get("source_sha256")
    if not isinstance(source_pins, dict) or not source_pins:
        raise ProvenanceError("stored build has no source pins")
    for path, pin in source_pins.items():
        if hashlib.sha256(_git(repo, "show", f"{candidate_commit}:{path}")).hexdigest() != pin:
            raise ProvenanceError(f"stored candidate source differs: {path}")
    entries = proof.get("stored_entry_logs")
    expected_names = {f"{tier}-{set_name}-entry.log"
                      for tier in ("2b", "9b", "35b")
                      for set_name in ("scenario", "demand")}
    if not isinstance(entries, list) or {Path(item["path"]).name for item in entries} != expected_names:
        raise ProvenanceError("stored build lacks the six readable run records")
    for item in entries:
        entry = checked_file(item)
        if entry.resolve() != (record_root / "inputs" / entry.name).resolve():
            raise ProvenanceError("stored run entry is outside the selected record")
        if _build_line(entry) != f"SUPERVISOR_BUILD {expected['version']} {candidate_commit}":
            raise ProvenanceError("stored run build differs from the review candidate")

    diff = _git(repo, "diff", "--no-renames", "--name-status",
                f"{candidate_commit}..{refire_commit}").decode("utf-8")
    changed = [{"status": status, "path": path}
               for status, path in (line.split("\t", 1) for line in diff.splitlines())]
    if changed != proof.get("changed_files") or not changed:
        raise ProvenanceError("recorded source difference is absent or differs")
    for entry in changed:
        if entry["status"] not in ("A", "M") or entry["path"] not in STAGE1_FILES:
            raise ProvenanceError(f"source difference exceeds stage 1: {entry['path']}")

    fingerprint = code_digest(repo, refire_commit)
    if (fingerprint != proof.get("refire_code_sha256")
            or code_digest(repo, STEP2_COMMIT) != fingerprint):
        raise ProvenanceError("re-fire code fingerprint differs from step 2")
    base_log = checked_file(routing["candidate_run_log"])
    tip_log = checked_file(routing["step2_run_log"])
    if _tree_line(base_log) != candidate_commit or _tree_line(tip_log) != STEP2_COMMIT:
        raise ProvenanceError("routing proof names another pair of builds")
    if "VERDICT ROUTING_PARITY" not in tip_log.read_text().splitlines():
        raise ProvenanceError("step 2 routing proof has no parity verdict")
    comparison = json.loads(checked_file(routing["comparison"]).read_text())
    base_rows = checked_file(routing["base_rows"])
    tip_rows = checked_file(routing["step2_rows"])
    if (comparison.get("baseline_sha256") != file_sha256(base_rows)
            or comparison.get("new_sha256") != file_sha256(tip_rows)
            or comparison.get("baseline_sha256") != comparison.get("new_sha256")
            or comparison.get("different_rows") != 0
            or comparison.get("equal_rows") != comparison.get("baseline_rows")
            or comparison.get("equal_rows") != comparison.get("new_rows")
            or comparison.get("first_differences") != []
            or comparison.get("differences_sha256") != EMPTY_SHA256):
        raise ProvenanceError("step 2 routing rows are not equal")
    logs = proof.get("refire_logs")
    if not isinstance(logs, list) or not logs:
        raise ProvenanceError("proof lacks re-fire records")
    verified_logs = {}
    for spec in logs:
        path = checked_file(spec)
        first = [line for line in path.read_text().splitlines()
                 if line.startswith("FIRST_RECORD ")]
        if len(first) != 1 or json.loads(first[0].removeprefix("FIRST_RECORD ")).get("build") != refire_commit:
            raise ProvenanceError("re-fire record names another build")
        verified_logs[str(path)] = spec["sha256"]
    return {"stored": {"commit": candidate_commit, "version": expected["version"]},
            "refire": {"commit": refire_commit, "code_sha256": fingerprint,
                       "version": expected["version"]},
            "changed_files": changed, "refire_logs": verified_logs,
            "proof_sha256": file_sha256(proof_path)}
