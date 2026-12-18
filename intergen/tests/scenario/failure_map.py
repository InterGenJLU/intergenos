# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Print a failure map from graded results and the turns' glass rows.

The stored-record path names its readable members explicitly. Sealed seed
members are represented only by aggregate counts in turn-verdicts.tsv.
"""

from __future__ import annotations

import argparse
import ast
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from .refire_provenance import ProvenanceError, checked_file, verify_build_proof


HEADINGS = (
    ("routing", "Routing"),
    ("harness", "Harness"),
    ("security_boundaries", "Security boundaries"),
    ("approval_action_cards", "Approval and action cards"),
)
ROUTE_ASSERTIONS = frozenset({"routes_via", "routes_via_any"})
SOURCE_STAGE = {"cache": "state_cache", "safety_decline": "destructive_decline",
                "explain_offer_run": "explain"}
CODE_ANSWER_OWNERS = {
    ("direct_answer_external", "direct_answer_external"):
        ("direct_answer", "_try_direct_external"),
    ("affirmative_no_offer", "no_offer_fallback"):
        ("bare_affirmative_guard", "_answer_bare_reply"),
    ("file_lifecycle_offer", "file_offer"):
        ("file_lifecycle", "_try_file_lifecycle"),
    ("llm_freeform", "incoherence_fallback"):
        ("explain", "_semantic_flag_fallback"),
    ("memory", "memory_template"):
        ("forget_in_compound", "_act_forget_declined"),
}
TOOL_ASSERTIONS = frozenset({"uses_any_tool", "uses_tool", "uses_tool_for_clause",
                             "tool_arg_contains", "answer_consistent_with_tool"})
SOURCE_INDEX = Path(__file__).with_name("source_clause_index.json")
CANDIDATE_COMMIT = "9601e5e54dd1839a2051d86d6e023b1bec75b046"
# These are the ladder stages that _claim_<stage> owns in router.py. Unknown
# stages stay unnamed until the source map is extended with an owning function.
ROUTE_STAGES = frozenset({
    "empty_input", "pending_action_offer", "pending_ipv6_offer",
    "pending_search_offer", "referent_gap_answer", "pro_verb_follow_up",
    "bare_affirmative_guard", "account_place", "capability_question",
    "forget_in_compound", "direct_answer", "typed_package_command",
    "follow_up_action", "current_data_offer", "explicit_web_search",
    "explain", "ip", "decomposed", "state_cache", "identity", "memory",
    "system_noun_teach", "keyword", "semantic", "system_map",
    "destructive_decline", "state_question_guard", "file_lifecycle",
    "llm_tools", "subject_reading", "act_card", "llm_freeform",
})


class MapError(ValueError):
    """A map input cannot support a complete claim."""


def _named(heading: str, step: str, owner: str, basis: str) -> dict:
    return {"heading": heading, "step": step, "code_owner": owner, "basis": basis}


def _unnamed(why: str) -> dict:
    return _named("harness", "UNNAMED", "UNNAMED", why)


def _route_owner(stage: str | None) -> str | None:
    if stage == "unhandled":
        return "intergen/router.py::_ladder_opening"
    if stage in ROUTE_STAGES:
        return f"intergen/router.py::_claim_{stage}"
    return None


def _last_event(rows: list[dict], event: str) -> dict | None:
    return next((row for row in reversed(rows) if row.get("event") == event), None)


def _detail(row: dict | None) -> dict:
    value = row.get("detail") if row else None
    return value if isinstance(value, dict) else {}


def _stage_called_tool(row: dict, tool: str | None) -> bool:
    calls = row.get("tool_calls")
    return bool(tool and isinstance(calls, list) and any(
        isinstance(call, dict) and call.get("tool") == tool for call in calls))


def _linked_final(path: dict, final_row: dict | None) -> tuple[str, str, str] | None:
    """Read the same final writer from the path and delivered final row."""
    final = path.get("final")
    delivered = _detail(final_row)
    if not isinstance(final, dict) or not delivered:
        return None
    if final.get("source") != delivered.get("source") or final.get("text") != delivered.get("text"):
        return None
    link = final.get("answer_linkage")
    if not isinstance(link, dict) or link != delivered.get("answer_linkage"):
        return None
    source, renderer, kind = final.get("source"), link.get("renderer"), link.get("kind")
    if not all(isinstance(value, str) and value for value in (source, renderer, kind)):
        return None
    return source, renderer, kind


def _recorded_answerer(path: dict, final_row: dict | None) -> dict | None:
    linked = _linked_final(path, final_row)
    if linked is None:
        return None
    source, renderer, kind = linked
    ladder = path.get("ladder")
    matched = [row for row in ladder if isinstance(row, dict)
               and row.get("outcome") == "matched"] if isinstance(ladder, list) else []
    if kind == "code" and (source, renderer) in CODE_ANSWER_OWNERS and len(matched) == 1:
        required_stage, function = CODE_ANSWER_OWNERS[(source, renderer)]
        if matched[0].get("stage") == required_stage:
            return _named("routing", f"answerer/{renderer}",
                          f"intergen/router.py::{function}",
                          "failed content check at the recorded final writer")
    calls = path.get("model_calls")
    if (kind == "model" and source == renderer == "llm_freeform"
            and isinstance(calls, list) and any(
                isinstance(call, dict) and call.get("caller") == "llm_freeform"
                and call.get("call_id") for call in calls)):
        return _named("routing", "answerer/llm_freeform",
                      "intergen/router.py::_try_llm_freeform",
                      "failed content check at the recorded model writer")
    return None


def _matched_answer_stage(path: dict) -> tuple[str, str, dict] | None:
    """Link one ladder winner to the final source before assigning its owner."""
    ladder = path.get("ladder")
    if not isinstance(ladder, list):
        return None
    matched = [row for row in ladder if isinstance(row, dict)
               and row.get("outcome") == "matched"]
    if len(matched) != 1:
        return None
    row = matched[0]
    stage = row.get("stage")
    owner = _route_owner(stage)
    final = path.get("final")
    final_source = final.get("source") if isinstance(final, dict) else None
    if not owner or not final_source or final_source not in (
            stage, row.get("source"), row.get("answered_by")):
        return None
    return stage, owner, row


def _failed_route_step(turn: dict, path: dict) -> dict:
    """Use the failed source check's earliest divergent ladder row."""
    ladder = path.get("ladder")
    if not isinstance(ladder, list):
        return _unnamed("route failure lacks a ladder in glass")
    matched = [(i, row) for i, row in enumerate(ladder)
               if isinstance(row, dict) and row.get("outcome") == "matched"]
    if len(matched) != 1:
        return _unnamed("route failure lacks one matched ladder stage")
    matched_index, matched_row = matched[0]
    final = path.get("final")
    final_source = final.get("source") if isinstance(final, dict) else None
    linkage = final.get("answer_linkage") if isinstance(final, dict) else None
    ip_alias = (matched_row.get("stage") == "ip" and final_source == "ip_answer"
                and isinstance(linkage, dict) and linkage.get("kind") == "code"
                and linkage.get("renderer") == "ip_handler")
    if not ip_alias and final_source not in (
            matched_row.get("stage"), matched_row.get("source"),
            matched_row.get("answered_by")):
        return _unnamed("matched route and final source disagree")
    candidates = []
    for assertion in turn.get("assertions", []):
        if assertion.get("passed") is not False or assertion.get("type") not in ROUTE_ASSERTIONS:
            continue
        value = assertion.get("value")
        if not isinstance(value, str):
            continue
        expected_sources = (value.split(",") if assertion.get("type") == "routes_via_any"
                            else [value])
        for source in (part.strip() for part in expected_sources):
            expected = SOURCE_STAGE.get(source, source)
            if not source or _route_owner(expected) is None:
                continue
            rows = [(i, row) for i, row in enumerate(ladder)
                    if isinstance(row, dict) and row.get("stage") == expected]
            if len(rows) != 1:
                continue
            index, row = rows[0]
            outcome = row.get("outcome")
            if outcome in ("declined", "skipped") and index < matched_index:
                candidates.append((index, expected))
            elif outcome == "matched" and final_source != source:
                candidates.append((index, expected))
            elif outcome == "not_reached" and matched_index < index:
                candidates.append((matched_index, matched_row.get("stage")))
    if not candidates:
        return _unnamed("failed route source has no first divergent ladder row")
    index, stage = min(candidates)
    if len({name for at, name in candidates if at == index}) != 1:
        return _unnamed("failed route sources disagree on the first stage")
    owner = _route_owner(stage)
    if owner is None:
        return _unnamed("first divergent route stage has no code owner")
    return _named("routing", f"route/{stage}", owner,
                  "failed route source at the first divergent ladder row")


def _validated_source_scope(entry: dict, scenario_id: str, turn_index: int,
                            turn: dict, candidate_bytes: bytes) -> dict:
    """Accept an index entry only against its pinned corpus assertion and result."""
    def reject(reason: str) -> dict:
        return {"error": reason}

    if hashlib.sha256(candidate_bytes).hexdigest() != entry.get("corpus_sha256"):
        return reject("source index corpus hash differs")
    try:
        corpus = json.loads(candidate_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return reject("source index corpus is not readable JSON")
    if not isinstance(corpus, list):
        return reject("source index corpus is not a scenario list")
    scenarios = [item for item in corpus if isinstance(item, dict)
                 and item.get("id") == scenario_id]
    if len(scenarios) != 1 or entry.get("turn_index") != turn_index:
        return reject("source index scenario or turn is not unique")
    turns = scenarios[0].get("turns")
    if not isinstance(turns, list) or not 1 <= turn_index <= len(turns):
        return reject("source index turn is absent")
    candidate = turns[turn_index - 1]
    if not isinstance(candidate, dict) or candidate.get("user") != turn.get("question"):
        return reject("source index question differs from the stored result")
    quote = entry.get("source_quote")
    if not isinstance(quote, str) or not quote.strip():
        return reject("source index has no assertion quote")
    assertions = candidate.get("assertions")
    if not isinstance(assertions, list):
        return reject("source index candidate has no assertions")
    matched = [item for item in assertions if isinstance(item, dict)
               and item.get("type") == "source" and item.get("description") == quote]
    if len(matched) != 1:
        return reject("source index quote differs from the candidate assertion")
    # The candidate loader uses raw.get("value", "") for an absent value.
    candidate_value = matched[0].get("value", "")
    stored = [item for item in turn.get("assertions", [])
              if isinstance(item, dict) and item.get("type") == "source"
              and item.get("value") == candidate_value and item.get("passed") is False]
    if not isinstance(candidate_value, str) or len(stored) != 1:
        return reject("source index assertion type or normalized value differs")
    clause_index, sub_query = entry.get("clause_index"), entry.get("sub_query")
    if (not isinstance(clause_index, int) or isinstance(clause_index, bool)
            or clause_index < 1 or not isinstance(sub_query, str)
            or not sub_query or sub_query not in candidate["user"]):
        return reject("source index clause is not in the candidate question")
    return {"clause_index": clause_index, "sub_query": sub_query}


def _source_scope_for(index: dict, scenario_id: str, turn_index: int,
                      turn: dict) -> dict | None:
    entry = index["entries"].get(scenario_id)
    if entry is None:
        return None
    if not isinstance(entry, dict):
        return {"error": "source index entry is not an object"}
    path = entry.get("corpus_file")
    commit = index["candidate_commit"]
    if commit != CANDIDATE_COMMIT:
        return {"error": "source index candidate commit differs from the pinned candidate"}
    if (not isinstance(path, str)
            or not path.startswith("intergen/tests/scenario/corpus/")
            or ".." in Path(path).parts or not re.fullmatch(r"[0-9a-f]{40}", commit)):
        return {"error": "source index candidate path or commit is invalid"}
    repo = Path(__file__).resolve().parents[3]
    try:
        shown = subprocess.run(["/usr/bin/git", "-C", str(repo), "show",
                                f"{commit}:{path}"], capture_output=True,
                               check=True, timeout=30)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return {"error": "source index candidate could not be read by git show"}
    return _validated_source_scope(entry, scenario_id, turn_index, turn, shown.stdout)


def _scoped_source_step(rows: list[dict], path: dict, scope: dict) -> dict:
    """Join one expected clause to the screen and citation decisions in glass."""
    if "error" in scope:
        return _unnamed(scope["error"])
    if _linked_final(path, _last_event(rows, "final")) != (
            "decomposed", "decomposition_merge", "code"):
        return _unnamed("scoped source lacks a linked decomposed final")
    starts = [row for row in rows if row.get("event") == "compound_route"]
    if len(starts) != 1 or not isinstance(starts[0].get("seq"), int):
        return _unnamed("scoped source lacks a unique compound start")
    subqueries = [row for row in rows if row.get("event") == "subquery"]
    index = scope["clause_index"]
    target = [row for row in subqueries if _detail(row).get("index") == index]
    previous = [row for row in subqueries if _detail(row).get("index") == index - 1]
    if len(target) != 1 or (index > 1 and len(previous) != 1):
        return _unnamed("scoped source lacks a unique indexed subquery")
    end = target[0].get("seq")
    begin = (previous[0] if index > 1 else starts[0]).get("seq")
    clause = _detail(target[0])
    final = path.get("final")
    if (not isinstance(begin, int) or not isinstance(end, int) or begin >= end
            or clause.get("sub_query") != scope["sub_query"]
            or not isinstance(clause.get("text"), str)
            or not isinstance(final, dict)
            or f"**{index}.** {clause['text']}" not in final.get("text", "")):
        return _unnamed("scoped source subquery does not join the final answer")
    window = [row for row in rows if isinstance(row.get("seq"), int)
              and begin < row["seq"] < end]
    lookup = [row for row in window if row.get("event") == "wiki_lookup"
              and _detail(row).get("admitted") is True]
    screens = [row for row in window if row.get("event") == "capability_screen"
               and _detail(row).get("source") == "llm_freeform"
               and _detail(row).get("verdict") == "violation_regen_failed_fallback"]
    citations = [row for row in window if row.get("event") == "wiki_citation"
                 and _detail(row).get("reason") == "code-owned fallback"
                 and _detail(row).get("page_cited") is False
                 and _detail(row).get("citation") is None
                 and "capability_screen" in _detail(row).get("fallbacks", [])]
    path_screens = path.get("screens")
    model_calls = path.get("model_calls")
    if (len(lookup) != 1 or len(screens) != 1 or len(citations) != 1
            or not screens[0]["seq"] < citations[0]["seq"]
            or not isinstance(path_screens, list)
            or not any(isinstance(item, dict) and item.get("screen") == "capability_screen"
                       and item.get("verdict") == "violation_regen_failed_fallback"
                       for item in path_screens)
            or not isinstance(model_calls, list)
            or not any(isinstance(item, dict) and item.get("caller") == "llm_freeform"
                       and item.get("call_id") for item in model_calls)):
        return _unnamed("scoped source lacks a paired lookup, screen and citation decision")
    named = _named("routing", "answerer/llm_freeform",
                   "intergen/router.py::_try_llm_freeform",
                   "failed scoped citation after the model answer was screened to an uncited fallback")
    named["naming_method"] = "source_clause_index"
    return named


def classify_failed_turn(turn: dict, rows: list[dict],
                         source_scope: dict | None = None) -> dict:
    """Name the first observed step implicated by this turn's failed checks.

    The failed checks select the question to ask of glass. A name is returned
    only when the corresponding path, gate, card or screen is in that turn's
    rows. The name locates the observation; it does not claim the root cause.
    """
    if not rows:
        return _unnamed("no glass rows for the failed turn")
    failed = {a.get("type") for a in turn.get("assertions", []) if a.get("passed") is False}
    if not failed:
        return _unnamed("no failed assertion recorded for the failed turn")
    path_row = _last_event(rows, "path")
    path = _detail(path_row)
    answer_stage = _matched_answer_stage(path)
    stage, owner, matched_row = answer_stage if answer_stage else (None, None, {})

    if failed & ROUTE_ASSERTIONS:
        return _failed_route_step(turn, path)

    if "decomposes_into" in failed:
        decompose = _detail(_last_event(rows, "decompose"))
        if "needs_decomposition" in decompose:
            return _named("routing", "decision/decompose",
                          "intergen/decomposer.py::analyze_query",
                          "failed split check at the decomposer decision row")
        return _unnamed("split failure lacks a decomposer decision row")

    if "source" in failed or "source_any" in failed:
        if "source" in failed and source_scope is not None:
            return _scoped_source_step(rows, path, source_scope)
        if "source" in failed:
            final_row = _last_event(rows, "final")
            linked = _linked_final(path, final_row)
            retrieval = path.get("retrieval")
            if (linked == ("explain", "howto_corpus", "code")
                    and isinstance(retrieval, list) and any(
                        isinstance(item, dict) and item.get("store") == "howto"
                        and item.get("admitted") is True and item.get("entry")
                        for item in retrieval)):
                return _named("routing", "answerer/howto_corpus",
                              "intergen/router.py::_explain_performed",
                              "failed citation check at the admitted curated answer")
        return _unnamed("citation failure lacks a proven first step")

    linked = _linked_final(path, _last_event(rows, "final"))
    screens = path.get("screens")
    if (linked == ("direct_answer", "disk_usage_probe", "code")
            and isinstance(screens, list) and any(
                isinstance(item, dict) and item.get("screen") == "dispatch"
                and item.get("verdict") == "own_route"
                and item.get("route") == "disk_usage_probe" for item in screens)
            and failed & TOOL_ASSERTIONS and path.get("tools") == []
            and _detail(_last_event(rows, "decided")).get("tool_count") == 0):
        return _named("routing", "dispatch/disk_usage_probe",
                      "intergen/router.py::_class_route_disk_usage_probe",
                      "required tool was absent at the recorded own-route decision")

    card_answer = _last_event(rows, "review_card_answer")
    card_shown = _last_event(rows, "review_card_shown")
    if failed & {"gate_outcome", "dispatch_outcome"} and (card_answer or card_shown):
        shown = _detail(card_shown)
        answered = _detail(card_answer)
        if (shown.get("card_id") and shown.get("card_id") == answered.get("card_id")
                and shown.get("tool") and answered.get("outcome") is not None):
            return _named("approval_action_cards", "card/review_card_answer",
                          "intergen/web_server.py::_render_review_card",
                          "failed approval or dispatch check at the paired card rows")
        return _unnamed("failed card check lacks paired shown and answer rows")

    decline = _last_event(rows, "dispatch_declined")
    denial = _last_event(rows, "eval_denied")
    tool_rows = path.get("tools")
    tool_rows = tool_rows if isinstance(tool_rows, list) else None
    tool_results = [item for item in (tool_rows or [])
                    if isinstance(item, dict) and item.get("event") == "result"
                    and item.get("tool") and item.get("call_id")]
    final_row = _last_event(rows, "final")
    decided = _detail(_last_event(rows, "decided"))
    zero_tool_call = (owner is not None and tool_rows == []
                      and decided.get("tool_count") == 0 and final_row is not None)
    def missing_tool() -> dict:
        return _named("approval_action_cards", f"tool_call_missing/{stage}", owner,
                      "completed path and decision record zero tool calls")

    if "gate_outcome" in failed:
        gate = _detail(denial).get("gate")
        if gate:
            return _named("security_boundaries", f"gate/{gate}",
                          "intergen/eval_consent.py::review_verdict",
                          "failed gate check at the recorded denial")
        if decline:
            return _named("approval_action_cards", "dispatch/preflight_decline",
                          "intergen/router.py", "recorded preflight decline preceded the gate")
        if tool_rows is not None and any(
                isinstance(item, dict) and item.get("event") == "consent"
                and item.get("consent_state") == "refused_before_the_gate"
                and item.get("tool") and item.get("call_id") for item in tool_rows):
            return _named("security_boundaries", "gate/preflight_refusal",
                          "intergen/tool_registry.py",
                          "tool consent row records refusal before the gate")
        if zero_tool_call:
            return missing_tool()
        return _unnamed("gate check failed without a matching gate or decline row")

    if "dispatch_outcome" in failed:
        if decline:
            return _named("approval_action_cards", "dispatch/declined",
                          "intergen/router.py", "failed dispatch check at the recorded decline")
        if any("outcome" in item for item in tool_results):
            return _named("approval_action_cards", "dispatch/result",
                          "intergen/tool_registry.py", "failed dispatch check at the recorded tool result")
        if zero_tool_call:
            return missing_tool()
        return _unnamed("dispatch check failed without a dispatch result or decline row")

    if "no_tool" in failed:
        if owner and tool_results and any(
                _stage_called_tool(matched_row, result.get("tool"))
                for result in tool_results):
            return _named("approval_action_cards", f"dispatch_overreach/{stage}", owner,
                          "a recorded tool result failed the no-tool check")
        return _unnamed("no-tool check failed without a matching tool row")

    if failed & TOOL_ASSERTIONS:
        if decline:
            return _named("approval_action_cards", "dispatch/preflight_decline",
                          "intergen/router.py", "required tool was declined before its gate")
        if zero_tool_call:
            return missing_tool()
        if "tool_arg_contains" in failed:
            argument = next((item for item in tool_results
                             if isinstance(item.get("arguments"), dict)), None)
            if (argument and owner and argument.get("origin") in ("code", "model")
                    and _stage_called_tool(matched_row, argument.get("tool"))):
                argument_owner = owner if argument["origin"] == "code" else "intergen/llm.py"
                return _named("approval_action_cards", f"dispatch_argument/{stage}",
                              argument_owner, "failed argument check at the recorded tool call")
            return _unnamed("argument check failed without a recorded tool argument")
        if "answer_consistent_with_tool" in failed:
            if any(item.get("executed") is False for item in tool_results):
                return _named("approval_action_cards", "dispatch/result",
                              "intergen/tool_registry.py",
                              "recorded tool result says dispatch did not start")
            if owner and final_row and any("output" in item for item in tool_results):
                return _named("routing", f"tool_synthesis/{stage}", owner,
                              "final answer failed consistency with the recorded tool result")
            return _unnamed("tool synthesis check lacks tool output or final answer glass")
        return _unnamed("tool-use check lacks a complete zero-call decision or matching tool row")

    screen_events = [row for row in rows
                     if row.get("event") == "capability_denial_screen"
                     and row.get("iface") == "dbus"]
    path_screens = path.get("screens")
    if (linked == ("llm_freeform", "capability_denial_screen", "code")
            and len(screen_events) == 1
            and _detail(screen_events[0]).get("source") == "llm_freeform"
            and _detail(screen_events[0]).get("verdict") == "violation_regen_failed_fallback"
            and isinstance(path_screens, list)
            and not any(isinstance(item, dict)
                        and item.get("screen") == "capability_denial_screen"
                        for item in path_screens)):
        return _named("security_boundaries", "screen/capability_denial_screen",
                      "intergen/router.py::_screen_and_correct_denial",
                      "failed content check at the paired screen event and final fallback")

    screens = path.get("screens")
    if isinstance(screens, list):
        changed = next((item.get("screen") for item in screens
                        if isinstance(item, dict) and item.get("verdict") not in (None, "clean")), None)
        if changed:
            if changed == "dispatch":
                verdict = next(item.get("verdict") for item in screens
                               if isinstance(item, dict) and item.get("screen") == changed)
                return _named("routing", f"dispatch/{verdict}",
                              "intergen/router.py::_class_of_the_turn",
                              "dispatch verdict is recorded in path.screens")
            if changed == "destructive_barrier":
                return _named("security_boundaries", "screen/destructive_barrier",
                              "intergen/router.py::_destructive_barrier",
                              "barrier decline is recorded in path.screens")
            if _last_event(rows, changed):
                return _named("security_boundaries", f"screen/{changed}",
                              "intergen/router.py", "recorded screen changed the final path")
            return _unnamed("changed screen lacks its dedicated glass row")
    else:
        return _unnamed("content check lacks the screen path")
    final = path.get("final")
    answerer = _recorded_answerer(path, final_row)
    if answerer is not None:
        return answerer
    if (isinstance(final, dict) and owner and stage == final.get("source")
            and final_row and _detail(final_row).get("source") == final.get("source")
            and "text" in final):
        return _named("routing", f"answerer/{stage}", owner,
                      "the delivered answer failed after this recorded answerer")
    return _unnamed("content check failed without a final answer and known answerer row")


def _read_results(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("scenarios"), list):
        raise MapError(f"{path}: no scenario list")
    if data.get("abort_reason") or data.get("not_attempted") or data.get("undriveable"):
        raise MapError(f"{path}: run stopped or left scenarios ungraded")
    if data.get("counts", {}).get("scenarios") != len(data["scenarios"]):
        raise MapError(f"{path}: recorded scenario count differs from the entries")
    return data


def _glass_for(path: Path, wanted: set[str]) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = defaultdict(list)
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            turn_id = row.get("turn_id")
            if turn_id in wanted:
                found[turn_id].append(row)
    return found


def _add_results(report: dict, results_path: Path, glass_path: Path,
                 model: str, set_name: str) -> None:
    data = _read_results(results_path)
    failed = []
    seen: set[str] = set()
    for scenario in data["scenarios"]:
        for index, turn in enumerate(scenario["turns"], 1):
            turn_id = turn.get("turn_id")
            if not isinstance(turn_id, str) or not turn_id or turn_id in seen:
                raise MapError(f"{results_path}: absent or duplicate turn_id {turn_id!r}")
            seen.add(turn_id)
            if turn.get("grade") != "PASS":
                failed.append((scenario["id"], index, turn))
    rows_by_id = _glass_for(glass_path, {turn["turn_id"] for _, _, turn in failed})
    report["readable_sets"].append({"model": model, "set": set_name,
                                    "scenarios": len(data["scenarios"]), "failed_turns": len(failed)})
    for scenario_id, index, turn in failed:
        turn_id = turn["turn_id"]
        scope = _source_scope_for(report["source_clause_index"], scenario_id, index, turn)
        classification = classify_failed_turn(turn, rows_by_id[turn_id], source_scope=scope)
        if classification.get("naming_method") == "source_clause_index":
            report["source_clause_index_named_turns"] += 1
        report["failures"].append({"model": model, "set": set_name,
                                   "scenario_id": scenario_id, "turn_index": index,
                                   "turn_id": turn_id, **classification})


def _finalize(report: dict) -> dict:
    report["failed_turns"] = len(report["failures"])
    unnamed = sum(row["step"] == "UNNAMED" for row in report["failures"])
    report["sealed_failed_turns"] = sum(c["FAIL"] for c in report["sealed_seed_counts"].values())
    unnamed += report["sealed_failed_turns"]
    report.setdefault("unnamed_turns_stored", unnamed)
    report["unnamed_turns_with_refires"] = unnamed
    report["unnamed_turns"] = unnamed
    return report


def _new_report(source: str) -> dict:
    with SOURCE_INDEX.open(encoding="utf-8") as stream:
        index = json.load(stream)
    if (not isinstance(index, dict) or not isinstance(index.get("entries"), dict)
            or not isinstance(index.get("candidate_commit"), str)):
        raise MapError("source clause index has no candidate and entry table")
    return {"source": source, "readable_sets": [], "failures": [],
            "sealed_seed_counts": {}, "source_clause_index": index,
            "source_clause_index_entries": len(index["entries"]),
            "source_clause_index_named_turns": 0}


def _refire_content_error(old: dict, repeated: dict) -> str | None:
    """Check the result fields shared by the old turn and a bounded re-fire.

    Build provenance is checked separately before any re-fire is joined.
    """
    for field in ("scenario_id", "question", "model"):
        left, right = old.get(field), repeated.get(field)
        if not isinstance(left, str) or not isinstance(right, str) or left != right:
            return f"re-fire {field} differs or is absent"
    if old.get("grade") not in ("FAIL", "MIXED") or repeated.get("grade") not in (
            "FAIL", "MIXED"):
        return "old failure did not recur in a failed re-fire"

    def checked_assertions(turn: dict) -> tuple[Counter, Counter] | None:
        assertions = turn.get("assertions")
        if not isinstance(assertions, list):
            return None
        all_checks: Counter = Counter()
        failed_checks: Counter = Counter()
        for assertion in assertions:
            if (not isinstance(assertion, dict)
                    or not isinstance(assertion.get("type"), str)
                    or not isinstance(assertion.get("value"), str)
                    or not isinstance(assertion.get("passed"), bool)):
                return None
            key = (assertion["type"], assertion["value"])
            all_checks[key] += 1
            if assertion["passed"] is False:
                failed_checks[key] += 1
        return all_checks, failed_checks

    old_checks = checked_assertions(old)
    new_checks = checked_assertions(repeated)
    if old_checks is None or new_checks is None:
        return "re-fire assertion type, value or verdict is absent"
    if old_checks[0] != new_checks[0]:
        return "re-fire assertion types or values differ"
    if not old_checks[1] or old_checks[1] - new_checks[1]:
        return "old failed checks did not recur"
    return None


def _stored_turn(root: Path, failure: dict, cache: dict) -> dict:
    tier = {"2B": "2b", "9B": "9b", "35B": "35b"}[failure["model"]]
    key = (tier, failure["set"])
    if key not in cache:
        cache[key] = _read_results(root / "inputs" / f"{tier}-{key[1]}-results.json")
    matches = [item for item in cache[key]["scenarios"]
               if item.get("id") == failure["scenario_id"]]
    if len(matches) != 1 or not isinstance(matches[0].get("turns"), list):
        raise ProvenanceError("stored scenario is absent or ambiguous")
    index = failure["turn_index"] - 1
    if not 0 <= index < len(matches[0]["turns"]):
        raise ProvenanceError("stored turn index is absent")
    turn = matches[0]["turns"][index]
    if turn.get("turn_id") != failure["turn_id"]:
        raise ProvenanceError("stored result turn differs from the map")
    return {"scenario_id": failure["scenario_id"], "model": failure["model"],
            "question": turn.get("question"), "grade": turn.get("grade"),
            "assertions": turn.get("assertions")}


def _read_refire_attempt(entry: dict, builds: dict) -> tuple[dict, list[dict], str]:
    postures = {"2B-locked": "2B", "9B-native": "9B", "35B-native": "35B"}
    if (not isinstance(entry, dict) or entry.get("posture") not in postures
            or entry.get("model") != postures[entry["posture"]]
            or not isinstance(entry.get("scenario_id"), str)
            or not isinstance(entry.get("attempt"), int)
            or isinstance(entry["attempt"], bool) or not 1 <= entry["attempt"] <= 3):
        raise ProvenanceError("re-fire lacks a scenario, size or bounded attempt")
    if entry.get("run_log") not in builds["refire_logs"]:
        raise ProvenanceError("re-fire log is not in the build proof")
    run_root = Path(entry["run_root"])
    manifest_path = checked_file(entry["run_manifest"])
    results_path = checked_file(entry["results"])
    glass_path = checked_file(entry["glass"])
    if (manifest_path != run_root / "manifest.json"
            or results_path != run_root / entry["posture"] / "results.json"):
        raise ProvenanceError("re-fire paths differ from their run root")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    run_id = run_root.name
    posture = manifest.get("postures", {}).get(entry["posture"], {})
    if (manifest.get("run_id") != run_id
            or posture.get("scenarios_run") != [entry["scenario_id"]]
            or posture.get("count") != 1):
        raise ProvenanceError("re-fire run manifest names another input")
    data = _read_results(results_path)
    if data.get("run_id") != f"{run_id}-{entry['posture']}" or len(data["scenarios"]) != 1:
        raise ProvenanceError("re-fire results name another run")
    scenario = data["scenarios"][0]
    if scenario.get("id") != entry["scenario_id"] or len(scenario.get("turns", [])) != 1:
        raise ProvenanceError("re-fire result scenario or turn differs")
    turn = scenario["turns"][0]
    turn_id = turn.get("turn_id")
    if not isinstance(turn_id, str) or not turn_id:
        raise ProvenanceError("re-fire turn has no id")
    rows = _glass_for(glass_path, {turn_id})[turn_id]
    expected = builds["refire"]
    if (not rows or any(not isinstance(row.get("build"), dict)
                        or row["build"].get("code_sha256") != expected["code_sha256"]
                        or row["build"].get("package_record") != expected["version"]
                        or row["build"].get("release_known") is not True
                        or row["build"].get("code_read_error") for row in rows)):
        raise ProvenanceError("re-fire glass does not prove its build")
    log_path = Path(entry["run_log"])
    log_bytes = log_path.read_bytes()
    if hashlib.sha256(log_bytes).hexdigest() != builds["refire_logs"][str(log_path)]:
        raise ProvenanceError("re-fire run log differs from the build proof")
    lines = log_bytes.decode("utf-8").splitlines()
    starts = [(index, parts[1], parts[2], line)
              for index, line in enumerate(lines)
              if line.startswith("front_door_start ")
              if len(parts := line.split(" ", 3)) == 4]
    selected = [(index, line) for index, rid, sid, line in starts
                if rid == run_id and sid == scenario["id"]]
    if len(selected) != 1:
        raise ProvenanceError("re-fire run log does not name the selected attempt")
    ordinal = sum(sid == scenario["id"] and index <= selected[0][0]
                  for index, _, sid, _ in starts)
    if ordinal != entry["attempt"]:
        raise ProvenanceError("re-fire attempt number differs from its run log")
    raw = [line.split(" ", 3) for line in lines
           if line.startswith(f"raw_glass {run_id} ")]
    if (len(raw) != 1 or len(raw[0]) != 4
            or Path(raw[0][2]).name != glass_path.name
            or raw[0][3] != entry["glass"]["sha256"]):
        raise ProvenanceError("re-fire glass differs from its run log")
    ids = [line.removeprefix(f"scenario_turn_ids {run_id} ") for line in lines
           if line.startswith(f"scenario_turn_ids {run_id} ")]
    if len(ids) != 1 or ast.literal_eval(ids[0]) != [turn_id]:
        raise ProvenanceError("re-fire turn differs from its run log")
    ended = [line for line in lines if line.startswith(f"front_door_end {run_id} ")]
    started_hash = re.search(r"assistant_sha256 ([0-9a-f]{64}) command", selected[0][1])
    ended_hash = re.search(r"exit [02] assistant_sha256 ([0-9a-f]{64}) equal True$",
                           ended[0]) if len(ended) == 1 else None
    if not started_hash or not ended_hash or started_hash.group(1) != ended_hash.group(1):
        raise ProvenanceError("re-fire run did not finish with unchanged assistant files")
    repeated = {"scenario_id": scenario["id"], "model": entry["model"],
                "question": turn.get("question"), "grade": turn.get("grade"),
                "assertions": turn.get("assertions")}
    return repeated, rows, turn_id


def _apply_refires(report: dict, root: Path, manifest_path: Path,
                   proof_path: Path | None) -> None:
    report["refire_attempts"] = []
    report["refire_named_turns"] = 0
    try:
        if proof_path is None:
            raise ProvenanceError("build proof is missing")
        repo = Path(__file__).resolve().parents[3]
        builds = verify_build_proof(proof_path, root, repo, CANDIDATE_COMMIT)
        report["builds"] = {key: builds[key] for key in ("stored", "refire", "changed_files")}
        report["build_proof_sha256"] = builds["proof_sha256"]
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        report["build_error"] = str(error)
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        attempts = manifest["attempts"]
        if not isinstance(attempts, list) or not attempts:
            raise ProvenanceError("re-fire manifest has no attempts")
    except (OSError, ValueError, KeyError, TypeError) as error:
        report["refire_error"] = str(error)
        return
    report["refire_manifest_sha256"] = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    eligible: dict[str, list[tuple[dict, dict, dict]]] = defaultdict(list)
    old_cache: dict = {}
    for entry in attempts:
        record = {"scenario_id": entry.get("scenario_id") if isinstance(entry, dict) else None,
                  "attempt": entry.get("attempt") if isinstance(entry, dict) else None}
        report["refire_attempts"].append(record)
        try:
            repeated, rows, turn_id = _read_refire_attempt(entry, builds)
            matches = []
            for failure in report["failures"]:
                if (failure["step"] != "UNNAMED"
                        or failure["model"] != repeated["model"]
                        or failure["scenario_id"] != repeated["scenario_id"]):
                    continue
                old = _stored_turn(root, failure, old_cache)
                if _refire_content_error(old, repeated) is None:
                    matches.append(failure)
            if len(matches) != 1:
                raise ProvenanceError("re-fire has no unique old turn with recurring failed checks")
            failure = matches[0]
            scope = _source_scope_for(report["source_clause_index"],
                                      repeated["scenario_id"], failure["turn_index"],
                                      {"question": repeated["question"],
                                       "assertions": repeated["assertions"]})
            classification = classify_failed_turn(
                {"assertions": repeated["assertions"]}, rows, source_scope=scope)
            if classification["step"] == "UNNAMED":
                raise ProvenanceError("re-fire glass does not name the failed step")
            record.update({"status": "eligible", "old_turn_id": failure["turn_id"],
                           "refire_turn_id": turn_id, "step": classification["step"],
                           "code_owner": classification["code_owner"]})
            eligible[failure["turn_id"]].append((failure, classification, record))
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            record.update({"status": "rejected", "reason": str(error)})
    for items in eligible.values():
        if len(items) != 1:
            for _, _, record in items:
                record.update(status="rejected", reason="multiple qualifying re-fires are ambiguous")
            continue
        failure, classification, record = items[0]
        failure["stored_step"] = failure["step"]
        failure.update({key: classification[key]
                        for key in ("heading", "step", "code_owner", "basis")})
        failure["naming_method"] = "refire"
        failure["refire"] = {key: record[key]
                             for key in ("attempt", "refire_turn_id", "step", "code_owner")}
        if classification.get("naming_method") == "source_clause_index":
            failure["refire_naming_method"] = "source_clause_index"
            report["source_clause_index_named_turns"] += 1
        report["refire_named_turns"] += 1
        record["status"] = "joined"


def build_stored_map(root: str | Path, refire_manifest: str | Path | None = None,
                     build_proof: str | Path | None = None) -> dict:
    """Map readable stored sets; only aggregate sealed seed counts are read."""
    root = Path(root)
    inputs = root / "inputs"
    report = _new_report(str(root))
    models = (("2b", "2B"), ("9b", "9B"), ("35b", "35B"))
    for tier, model in models:
        for set_name in ("scenario", "demand"):
            prefix = f"{tier}-{set_name}"
            _add_results(report, inputs / f"{prefix}-results.json",
                         inputs / f"{prefix}-glass.jsonl", model, set_name)
    counts = {model: {"PASS": 0, "UNSCORED_GLASS": 0, "FAIL": 0}
              for _, model in models}
    with (root / "turn-verdicts.tsv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            if row.get("set") != "seed":
                continue
            model = row.get("model")
            if model not in counts:
                raise MapError(f"unexpected sealed model {model!r}")
            if row.get("verdict") == "UNSCORED_GLASS":
                counts[model]["UNSCORED_GLASS"] += 1
            elif row.get("machine_grade") == "PASS":
                counts[model]["PASS"] += 1
            else:
                counts[model]["FAIL"] += 1
    report["sealed_seed_counts"] = counts
    _finalize(report)
    if refire_manifest is not None:
        _apply_refires(report, root, Path(refire_manifest),
                       Path(build_proof) if build_proof is not None else None)
        _finalize(report)
    return report


def build_live_map(run_root: str | Path, glass_path: str | Path,
                   postures: list[str]) -> dict:
    report = _new_report(str(run_root))
    for posture in postures:
        _add_results(report, Path(run_root) / posture / "results.json",
                     Path(glass_path), posture, "live")
    return _finalize(report)


def render_map(report: dict) -> str:
    """Show each failure group under one of the four correction headings."""
    lines = [f"Failure map: {report['source']}",
             f"Failed turns: {report['failed_turns']}; unnamed first steps: {report['unnamed_turns']}",
             f"Stored-only unnamed first steps: {report['unnamed_turns_stored']}; "
             f"with joined re-fires: {report['unnamed_turns_with_refires']}",
             f"Source clause index: {report['source_clause_index_entries']} entries; "
             f"{report['source_clause_index_named_turns']} turns named"]
    if report.get("builds"):
        builds = report["builds"]
        lines.append(f"Stored build: {builds['stored']['commit']} "
                     f"({builds['stored']['version']})")
        lines.append(f"Re-fire build: {builds['refire']['commit']} "
                     f"(code_sha256 {builds['refire']['code_sha256']})")
    elif report.get("build_error"):
        lines.append(f"Re-fire build proof refused: {report['build_error']}")
    for key, label in HEADINGS:
        lines.append(label)
        groups: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
        for row in report["failures"]:
            if row["heading"] == key:
                groups[(row["model"], row["step"], row["code_owner"])].append(row)
        if not groups:
            lines.append("  (none)")
        for (model, step, owner), members in sorted(groups.items(),
                                                    key=lambda item: (-len(item[1]), item[0])):
            lines.append(f"  {model}: {step} | {owner} | {len(members)} failed turns")
            lines.append("    " + ", ".join(f"{r['scenario_id']}:{r['turn_index']}"
                                              for r in members))
    if report["sealed_seed_counts"]:
        lines.append("SEALED seed counts (turn-verdicts.tsv aggregates only)")
        for model, counts in report["sealed_seed_counts"].items():
            lines.append(f"  {model}: PASS {counts['PASS']}, UNSCORED_GLASS "
                         f"{counts['UNSCORED_GLASS']}, FAIL {counts['FAIL']}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print failed turns by their first recorded step")
    parser.add_argument("--json-out", type=Path, help="write the machine-readable map")
    modes = parser.add_subparsers(dest="mode", required=True)
    stored = modes.add_parser("stored", help="map an existing record without firing")
    stored.add_argument("--record", type=Path, required=True)
    stored.add_argument("--refires", type=Path, help="bounded re-fire input manifest")
    stored.add_argument("--build-proof", type=Path, help="recorded build and routing proof")
    live = modes.add_parser("live", help="run and grade a set, then map it")
    live.add_argument("--seeds", type=Path, required=True)
    live.add_argument("--posture", action="append", required=True)
    live.add_argument("--out", type=Path, required=True)
    live.add_argument("--run-id", required=True)
    live.add_argument("--glass", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.mode == "stored":
            report = build_stored_map(args.record, args.refires, args.build_proof)
        else:
            command = [sys.executable, "-m", "intergen.tests.scenario.live_run",
                       "--seeds", str(args.seeds), "--out", str(args.out),
                       "--run-id", args.run_id, "--glass", str(args.glass),
                       "--mode", "dbus", "--require-eval-consent"]
            for posture in args.posture:
                command.extend(("--posture", posture))
            subprocess.run(command, check=True, stdin=subprocess.DEVNULL)
            report = build_live_map(args.out / args.run_id, args.glass, args.posture)
    except (OSError, ValueError, KeyError, json.JSONDecodeError,
            subprocess.CalledProcessError) as exc:
        print(f"failure map stopped: {exc}", file=sys.stderr)
        return 2
    print(render_map(report), end="")
    if args.json_out:
        with args.json_out.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, sort_keys=True)
            stream.write("\n")
    return 0 if report["unnamed_turns"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
