"""The routing suite's harness walks the ladder the way route() does, and says so on a fixed phrasing set.

Leg 2.3 of the generated routing suite. On a fixed seed-and-cap phrasing set, at both floors: the whole-ladder run and
the per-stage walk agree on every stage the ladder reached, the walk's first claim is the ladder's winner (so the
winner is among the stages that claimed), every ladder stage is reached, the walk's verdicts are of the closed
vocabulary, two passes are byte-equal, and the rows hold no reply text and no timing. The control cell stubs one stage
to raise and requires ERROR for that stage while the walk goes on past it; the walk hands the router back without the
steps it bound, and a step the caller replaced is walked as the caller left it. The environment is the private one the
runner set (the private home), refused otherwise; the script path (the tree rule) is fired once on two phrasings. The
service manager is answered from a recorded inventory whose header names the machine, the time, the tree and the
command that recorded it, replayed only at its asserted sha256, by the run and by every shard. A follow-up's prior
turn that was handled with a text is written back to the conversation through the router's own writer, as the
delivering service writes a delivered turn: once where the route wrote no exchange, a no-op where it wrote its own,
nothing where the turn was not handled or has no text, and refused on a tree whose router has no such writer.
A value a route reads from the live machine is pinned while a harness is open: a disk answer states the one fixed
filesystem reading whatever the machine holds, the model's prompt states the one fixed day and time, the memory summary
states the one fixed table, and the listening ports and the pending updates are read from the fixed tables and the
fixed record; the machine's own reads are back when the last open harness closes. The package manager is answered
from the stated record at the router's two seams, its resolver and its database never built; a name, a pair of a
question and a name or a field of a row that the record does not state is kept and stops the run, at the ask and at
the end of the turn where a handler of the tree took the refusal.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shlex
import socket
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

from intergen.tests.routing_suite import harness
from intergen.tests.routing_suite.grammar import DEFAULT_SEED, expand_all, load_grammars

FIXED_CAP = 4          # 4 positives, 1 negative and 1 follow-up per class: 60 phrasings
INVENTORY = frozenset({"sshd.service", "nginx.service", "bluetooth.service", "cups.service"})
FIXED_BUDGET = 8
OUTCOME = {"matched": "CLAIMED", "declined": "DECLINED", "skipped": "SKIPPED"}


def _inventory(tmp_path: Path) -> tuple[Path, str]:
    """An inventory in the recorder's shape, written here by hand: the four header lines, then the unit names."""
    path = tmp_path / "units.txt"
    head = "".join(f"# {key}: the named test's fixture\n" for key in ("machine", "recorded", "tree", "command"))
    path.write_text(head + "".join(f"{u}\n" for u in sorted(INVENTORY)), encoding="utf-8")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def _corpus(tmp_path: Path, rows: list[dict]) -> Path:
    corpus = tmp_path / "corpus.tsv"
    lines = ["\t".join(harness.CORPUS_COLUMNS)]
    lines += ["\t".join(r[c] for c in harness.CORPUS_COLUMNS) for r in rows]
    corpus.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return corpus


def _fixed_rows() -> list[dict]:
    corpus = expand_all(load_grammars(), seed=DEFAULT_SEED, cap=FIXED_CAP, budget=FIXED_BUDGET)
    return [{"index": n, "grammar_class": str(p.grammar_class), "kind": p.kind, "label_class": str(p.label_class),
             "template_id": p.template_id, "choices": " ".join(map(str, p.choices)), "text": p.text,
             "prior_template_id": p.prior_template_id, "prior_text": p.prior_text}
            for n, p in enumerate(corpus, start=1)]


@pytest.fixture(scope="module")
def harnesses():
    harness.assert_private_environment()
    made = {}
    try:
        for floor in harness.FLOORS:
            made[floor] = harness.Harness(harness.OWN_TREE, floor, INVENTORY)
        yield made
    finally:
        for h in made.values():
            h.close()


@pytest.fixture(scope="module")
def fixed():
    return _fixed_rows()


@pytest.fixture(scope="module")
def passes(harnesses, fixed):
    """Two passes of the fixed set at each floor, through the same routers."""
    out = []
    for _ in range(2):
        rows = []
        for h in harnesses.values():
            rows.extend(harness.run_rows(h, fixed)[0])
        out.append(rows)
    return out


def test_the_fixed_set_holds_every_kind_of_every_grammar(fixed):
    kinds = {(r["grammar_class"], r["kind"]) for r in fixed}
    assert len(fixed) == 60, len(fixed)
    assert {k for _c, k in kinds} == {"positive", "negative", "followup"}
    assert len({c for c, _k in kinds}) == 10


def test_the_walk_agrees_with_the_whole_ladder_on_every_stage_it_reached(passes):
    for row in passes[0]:
        whole, walk = row["whole"], row["walk"]
        assert "error" not in whole, row
        assert walk["walk_error"] is None, row
        for stage, outcome in whole["stages"]:
            assert walk["stages"][stage]["verdict"] == OUTCOME[outcome], (row["index"], row["floor"], stage)


def test_the_walks_first_claim_is_the_whole_ladders_winner(passes):
    for row in passes[0]:
        whole, walk = row["whole"], row["walk"]
        claimed = {s for s, e in walk["stages"].items() if e["verdict"] == "CLAIMED"}
        assert whole["winner_stage"] in claimed, (row["index"], row["floor"], whole["winner_stage"], sorted(claimed))
        assert walk["first_claim"]["stage"] == whole["winner_stage"], (row["index"], row["floor"])
        assert walk["first_claim"]["source"] == whole["source"], (row["index"], row["floor"])


def test_every_ladder_stage_is_reached(harnesses, passes):
    stages = harnesses["locked"].stages
    assert len(stages) >= 20, stages
    reached = {s for row in passes[0] for s, _o in row["whole"]["stages"]}
    assert set(stages) <= reached, sorted(set(stages) - reached)
    for row in passes[0]:
        assert set(row["walk"]["stages"]) == set(stages), row["index"]


def test_the_walks_verdicts_are_the_closed_vocabulary(passes):
    seen = {e["verdict"] for row in passes[0] for e in row["walk"]["stages"].values()}
    assert seen <= set(harness.VERDICTS), seen
    assert {"CLAIMED", "DECLINED", "SKIPPED"} <= seen, seen


def test_both_floors_answer_and_the_native_floor_reaches_the_tool_route(passes):
    by_floor = {f: [r for r in passes[0] if r["floor"] == f] for f in harness.FLOORS}
    assert all(len(v) == 60 for v in by_floor.values())
    assert not any(r["whole"]["source"] == "llm_tools" for r in by_floor["locked"])
    assert any(r["whole"]["source"] == "llm_tools" for r in by_floor["native"])


def test_two_passes_are_byte_equal(passes):
    first, second = ([harness.dumps(r) for r in p] for p in passes)
    assert first == second


def test_a_row_holds_no_reply_text_and_no_timing(passes):
    for row in passes[0]:
        blob = harness.dumps(row)
        assert "stub answer" not in blob, row["index"]
        assert '"dur_ms"' not in blob and '"wall_ms"' not in blob, row["index"]


def test_nothing_reached_the_network(passes):
    assert harness._CONNECTS == []


# THE TEST THAT FINDS THIS CLASS: the harness's refusal of the network is its own run's, never the process's. Left in
# place after the run, every case after it in the same process had its own loopback model server refused, and was
# answered as if no model were up. Read in a fresh process (nothing of this one's harnesses in it): inside a run a
# connect to a listener the process started is refused; after the run closes, and after a run that raised, the same
# connect reaches it; a closed harness routes nothing.
_ONLY_INSIDE_THE_RUN = r"""
import socket, sys
sys.path.insert(0, sys.argv[1])
from intergen.tests.routing_suite import harness
units = frozenset({"sshd.service"})
server = socket.create_server(("127.0.0.1", 0))
address = server.getsockname()

def reach(when):
    try:
        socket.create_connection(address, timeout=5).close()
        print(f"{when}: reached")
    except ConnectionRefusedError as exc:
        print(f"{when}: refused: {exc}")

h = harness.Harness(harness.OWN_TREE, "locked", units)
try:
    h.whole("what time is it")
    reach("inside the run")
finally:
    h.close()
reach("after the run")
try:
    with harness.Harness(harness.OWN_TREE, "locked", units) as failed:
        failed.whole("what time is it")
        raise RuntimeError("an error inside the run")
except RuntimeError as exc:
    print(f"the run raised: {exc}")
reach("after the run that raised")
try:
    h.whole("what time is it")
except harness.HarnessError as exc:
    print(f"a closed harness: {exc}")
"""


def test_the_network_is_refused_only_inside_the_harnesss_run():
    done = subprocess.run([sys.executable, "-I", "-B", "-c", _ONLY_INSIDE_THE_RUN, str(harness.OWN_TREE)],
                          capture_output=True, text=True, timeout=600, env=dict(os.environ))
    assert done.returncode == 0, done.stderr[-2000:]
    lines = done.stdout.splitlines()
    assert len(lines) == 5, lines
    assert lines[0].startswith("inside the run: refused: routing-suite harness: no network"), lines
    assert lines[1:4] == ["after the run: reached", "the run raised: an error inside the run",
                          "after the run that raised: reached"], lines
    assert lines[4].startswith("a closed harness: this harness is closed"), lines


# ----------------------------------------------------------------------------- the control cell

def test_a_stage_stubbed_to_raise_is_error_and_the_walk_goes_on(harnesses):
    h = harnesses["locked"]

    def boom(*_a, **_kw):
        raise RuntimeError("the control stage raised")

    h.router._try_direct_answer = boom
    try:
        walk, _ms = h.walk("what time is it right now?")
        whole, _ms = h.whole("what time is it right now?")
    finally:
        del h.router._try_direct_answer
    assert walk["stages"]["direct_answer"]["verdict"] == "ERROR", walk["stages"]["direct_answer"]
    assert "RuntimeError: the control stage raised" in walk["stages"]["direct_answer"]["error"]
    assert walk["walk_error"] is None
    assert walk["stages"]["llm_freeform"]["verdict"] == "CLAIMED", walk["stages"]["llm_freeform"]
    assert whole == {"error": "RuntimeError: the control stage raised"}
    again, _ms = h.walk("what time is it right now?")
    assert again["stages"]["direct_answer"]["verdict"] == "CLAIMED", again["stages"]["direct_answer"]


def test_the_walk_hands_the_router_back_without_its_steps_and_walks_a_step_the_caller_replaced(harnesses):
    """The ladder is a table of steps: the walk binds its guarded copy of each on the router for its own length only,
    and a step the caller replaced is walked as the caller left it (its exception ends the walk, as any exception
    outside a stage method does)."""
    h = harnesses["locked"]
    assert getattr(h.router_module, "LADDER_STEPS", ()), "the tree declares no LADDER_STEPS"

    def bound():
        return sorted(name for name in vars(h.router) if name.startswith(("_ladder_", "_claim_", "_act_")))

    assert bound() == []
    h.walk("what time is it right now?")
    assert bound() == []

    def boom(_turn):
        raise RuntimeError("the control step raised")

    h.router._claim_direct_answer = boom
    try:
        walk, _ms = h.walk("what time is it right now?")
        assert bound() == ["_claim_direct_answer"]
        assert h.router._claim_direct_answer is boom
    finally:
        del h.router._claim_direct_answer
    assert walk["walk_error"] == "RuntimeError: the control step raised"
    assert walk["stages"]["direct_answer"] == {
        "verdict": "ERROR", "error": "not reached: RuntimeError: the control step raised"}
    assert walk["stages"]["forget_in_compound"]["verdict"] in ("DECLINED", "SKIPPED")


def test_the_service_manager_is_answered_from_the_inventory_and_never_asked(harnesses, monkeypatch):
    h = harnesses["locked"]
    read = h.router._read_service_unit
    assert read("nginx") == ("known", "nginx", "") and read("cups.service") == ("known", "cups.service", "")
    assert read("all")[0] == "unknown" and read("")[0] == "unknown"

    def no_systemctl(*_a, **_kw):
        raise AssertionError("the service manager was asked")

    monkeypatch.setattr("subprocess.run", no_systemctl)
    for text in ("restart nginx", "disable all security", "stop the bluetooth service"):
        whole, _ms = h.whole(text)
        assert "error" not in whole, (text, whole)


def test_a_harness_without_an_inventory_is_refused():
    with pytest.raises(harness.HarnessError, match="service inventory is required"):
        harness.Harness(harness.OWN_TREE, "locked")


NOT_STATED_NAME = "notstatedpkg"


def test_the_package_manager_is_answered_from_the_stated_record_and_never_built(harnesses, monkeypatch):
    import pkm.database
    import pkm.repo
    h = harnesses["locked"]
    assert h.package_index_seam is True and h.package_record_seam is True
    built: list[str] = []
    asked: list[tuple] = []

    def records(name):  # noqa: ANN001, ANN202 — a constructor that RECORDS and builds nothing
        return lambda _self, *_a, **_kw: built.append(name)

    monkeypatch.setattr(pkm.repo.RepoManager, "__init__", records("RepoManager"))
    monkeypatch.setattr(pkm.database.PackageDB, "__init__", records("PackageDB"))
    pkm.repo.RepoManager(), pkm.database.PackageDB(read_only=True)   # the control: both recorders fire
    assert built == ["RepoManager", "PackageDB"]
    del built[:]
    stated_index, stated_answer = h.router._package_in_index, harness.StatedPackageRecord._answer
    monkeypatch.setattr(h.router, "_package_in_index",
                        lambda name: asked.append(("index", name)) or stated_index(name))
    monkeypatch.setattr(harness.StatedPackageRecord, "_answer",
                        lambda self, question, name: asked.append((question, name)) or stated_answer(
                            self, question, name))
    for text in ("remove bash from the system", "get me mpv", "is steam available", "is htop up to date?",
                 "roll back firefox to the previous version", "roll back the kernel"):
        for run in (h.whole, h.walk):
            row, _ms = run(text)
            assert "error" not in row, (text, row)
    assert built == [] and h.package_asks_not_stated == []
    assert {("index", "bash"), ("index", "mpv"), ("installed", "steam"), ("index_entry", "steam"),
            ("installed", "htop"), ("index_entry", "htop"), ("installed", "firefox"), ("history", "firefox"),
            ("installed", "kernel"), ("index_entry", "kernel")} <= set(asked)
    record = h.router._pkm_record
    assert stated_index("mpv") is True and stated_index("root") is False
    assert record.installed("htop")["version"] == "3.4.1" and record.installed("steam") is None
    assert record.index_entry("steam")["release"] == 11 and record.history("htop")[0]["timestamp"] == "2026-10-27"
    assert record.installed("htop") is not record.installed("htop")     # a row is built anew at every ask


def test_an_ask_the_stated_record_does_not_hold_is_kept_and_stops_the_run(harnesses):
    h = harnesses["locked"]
    assert not issubclass(harness.PackageNameNotStated, Exception)   # no handler of the tree may answer for it
    name = NOT_STATED_NAME
    assert name not in harness.PACKAGE_INDEX_ANSWERS
    assert not [pair for pair in harness.PACKAGE_RECORD_ANSWERS if name in pair or pair[0] == "rollback_copies"]
    assert h.package_asks_not_stated == []
    try:
        with pytest.raises(harness.PackageNameNotStated, match=f"holds no answer for '{name}'"):
            h.router._package_in_index(name)
        with pytest.raises(harness.PackageNameNotStated, match=f"holds no answer for \\('installed', '{name}'\\)"):
            h.router._pkm_record.installed(name)
        with pytest.raises(harness.PackageNameNotStated, match="holds no answer for \\('rollback_copies', 'htop'\\)"):
            h.router._pkm_record.rollback_copies("htop")
        assert h.package_asks_not_stated == [("index", name), ("installed", name), ("rollback_copies", "htop")]
        for run in (h.whole, h.walk):       # and every turn after it stops, whatever it asks
            with pytest.raises(harness.PackageNameNotStated, match="went on past an ask of the package manager"):
                run("what time is it")
    finally:
        del h.package_asks_not_stated[:]


@pytest.mark.parametrize("swallowed", [Exception, BaseException])
@pytest.mark.parametrize("text, ask", [(f"get me {NOT_STATED_NAME}", ("index", NOT_STATED_NAME)),
                                       (f"is {NOT_STATED_NAME} installed", ("installed", NOT_STATED_NAME))])
def test_a_handler_that_takes_the_refusal_does_not_answer_for_an_ask_not_stated(harnesses, monkeypatch, swallowed,
                                                                                text, ask):
    h = harnesses["locked"]
    stated_index, stated_record = h.router._package_in_index, h.router._pkm_record

    def index_with_a_handler(name):  # noqa: ANN001, ANN202 — THE PLANTED HANDLER: it answers for what is refused
        try:
            return stated_index(name)
        except swallowed:
            return False

    class RecordWithAHandler:
        def __getattr__(self, question):  # noqa: ANN001, ANN204
            def answer(name):  # noqa: ANN001, ANN202
                try:
                    return getattr(stated_record, question)(name)
                except swallowed:
                    return None
            return answer

    monkeypatch.setattr(h.router, "_package_in_index", index_with_a_handler)
    monkeypatch.setattr(h.router, "_pkm_record", RecordWithAHandler())
    assert h.package_asks_not_stated == []
    try:
        for run in (h.whole, h.walk):
            with pytest.raises(harness.PackageNameNotStated) as stopped:
                run(text)
            assert ask in h.package_asks_not_stated, (run.__name__, h.package_asks_not_stated)
            assert ("went on past an ask" in str(stopped.value)) is (swallowed is BaseException), str(stopped.value)
            del h.package_asks_not_stated[:]
    finally:
        del h.package_asks_not_stated[:]


def test_a_turn_that_fails_after_a_refusal_it_took_still_stops_the_run(harnesses, monkeypatch):
    h = harnesses["locked"]

    def route(_text, **_kw):  # noqa: ANN001, ANN202 — a route that takes the refusal, then fails on its own
        try:
            h.router._package_in_index(NOT_STATED_NAME)
        except BaseException:  # noqa: BLE001 — THE PLANTED HANDLER
            pass
        raise RuntimeError("the tree's own failure after the refusal it took")

    monkeypatch.setattr(h.router, "route", route)
    assert h.package_asks_not_stated == []
    try:
        with pytest.raises(harness.PackageNameNotStated, match="went on past an ask of the package manager"):
            h.whole("what time is it")       # never the error row a turn the ladder cannot route is given
        assert h.package_asks_not_stated == [("index", NOT_STATED_NAME)]
    finally:
        del h.package_asks_not_stated[:]


def test_a_field_the_stated_row_names_without_a_value_is_kept_and_stops_the_run(harnesses):
    h = harnesses["locked"]
    record = h.router._pkm_record
    row = record.installed("htop")
    assert row["version"] == "3.4.1" and row.get("payload_version") is None and "archive_path" in row
    assert row.get("a-field-no-row-holds") is None and row.get("a-field-no-row-holds", 3) == 3   # as a dict reads
    with pytest.raises(KeyError):
        row["a-field-no-row-holds"]
    assert h.package_asks_not_stated == []
    try:
        for read in (lambda: row["archive_path"], lambda: row.get("archive_path"),
                     lambda: record.history("htop")[0].get("id"),
                     lambda: record.index_entry("steam")["description"]):
            with pytest.raises(harness.PackageNameNotStated, match="holds no value for the field"):
                read()
        assert h.package_asks_not_stated == [
            ("installed", "htop", "archive_path"), ("installed", "htop", "archive_path"), ("history", "htop", "id"),
            ("index_entry", "steam", "description")]
        with pytest.raises(harness.PackageNameNotStated, match="went on past an ask of the package manager"):
            h.whole("what time is it")
    finally:
        del h.package_asks_not_stated[:]
    rows = [row for answer in harness.PACKAGE_RECORD_ANSWERS.values() if answer
            for row in (answer if isinstance(answer, list) else [answer])]
    assert len(rows) == 232 and all(harness.NOT_STATED in row.values() for row in rows)   # no row is a bare selection


def test_the_recorded_inventory_names_what_recorded_it_and_is_read_only_at_its_hash(tmp_path, monkeypatch):
    real_run = subprocess.run
    listed = {"list-unit-files": "sshd.service enabled enabled\ncups.socket enabled enabled\n",
              "list-units": "nginx.service loaded active running web server\nsshd.service loaded active running ssh\n"}

    def service_manager(cmd, *a, **kw):  # noqa: ANN001
        if cmd[0] == harness.SYSTEMCTL:
            return subprocess.CompletedProcess(cmd, 0, stdout=listed[cmd[1]], stderr="")
        return real_run(cmd, *a, **kw)

    monkeypatch.setattr(harness.subprocess, "run", service_manager)
    path = tmp_path / "units.txt"
    count, sha = harness.record_service_inventory(path)
    assert count == 3 and sha == hashlib.sha256(path.read_bytes()).hexdigest()
    lines = path.read_text(encoding="utf-8").splitlines()
    head = real_run(["git", "-C", str(harness.OWN_TREE), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    header = {k: v for k, v in (line[2:].split(": ", 1) for line in lines[:4])}
    assert [line.split(":")[0] for line in lines[:4]] == [f"# {k}" for k in harness.INVENTORY_HEADER_KEYS]
    assert header["machine"] == socket.gethostname()
    assert datetime.datetime.fromisoformat(header["recorded"]).tzinfo is not None
    assert header["tree"] == f"{harness.OWN_TREE} HEAD {head.strip()}"
    assert header["command"] == shlex.join(sys.orig_argv)
    assert lines[4:] == ["cups.socket", "nginx.service", "sshd.service"]
    names, read_header, read_sha = harness.read_service_inventory(path, sha)
    assert names == {"cups.socket", "nginx.service", "sshd.service"} and read_header == header and read_sha == sha
    with pytest.raises(harness.HarnessError, match="hashes to"):
        harness.read_service_inventory(path, "0" * 64)
    for name, text in (("headerless", "sshd.service\n"), ("no-command", "\n".join(lines[:3] + lines[4:]) + "\n")):
        bad = tmp_path / f"{name}.txt"
        bad.write_text(text, encoding="utf-8")
        with pytest.raises(harness.HarnessError, match="header names no .*command"):
            harness.read_service_inventory(bad, hashlib.sha256(bad.read_bytes()).hexdigest())


def test_a_run_is_refused_without_the_inventory_hash_or_at_another(tmp_path):
    inventory, _sha = _inventory(tmp_path)
    out = tmp_path / "rows.jsonl"
    base = ["--state", str(tmp_path / "state"), "--corpus", str(tmp_path / "corpus.tsv"), "--out", str(out),
            "--service-inventory", str(inventory)]
    with pytest.raises(harness.HarnessError, match="--service-inventory-sha256 are required"):
        harness.main(base)
    with pytest.raises(harness.HarnessError, match="hashes to"):
        harness.main([*base, "--service-inventory-sha256", "0" * 64])
    assert not out.exists() and not (tmp_path / "state").exists()


# ----------------------------------------------------------------------------- the environment and the tree rule

def test_the_runner_gave_this_process_a_private_home():
    harness.assert_private_environment()


def test_the_accounts_own_home_is_refused(monkeypatch):
    monkeypatch.setenv("HOME", str(harness.account_home()))
    with pytest.raises(harness.HarnessError, match="the private home"):
        harness.assert_private_environment()


def test_a_tree_is_not_put_on_the_path_once_intergen_is_imported():
    with pytest.raises(harness.HarnessError, match="before the tree is on the path"):
        harness.put_tree_first(harness.OWN_TREE)


def test_the_script_path_drives_a_tree_with_nothing_of_intergen_imported_first(tmp_path, fixed):
    corpus = _corpus(tmp_path, fixed[:2])
    out = tmp_path / "rows.jsonl"
    inventory, sha = _inventory(tmp_path)
    cmd = [sys.executable, "-I", "-B", str(Path(harness.__file__)), "--tree", str(harness.OWN_TREE),
           "--state", str(tmp_path / "state"), "--corpus", str(corpus), "--out", str(out), "--floor", "locked",
           "--service-inventory", str(inventory), "--service-inventory-sha256", sha]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=dict(os.environ))
    assert done.returncode == 0, done.stderr[-2000:]
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [r["index"] for r in rows] == [1, 2]
    summary = json.loads(Path(f"{out}.summary.json").read_text(encoding="utf-8"))
    assert Path(summary["intergen"]).is_relative_to(harness.OWN_TREE)
    assert summary["connect_attempts"] == 0
    assert summary["stubs"] == harness.STUBS
    assert summary["service_inventory_sha256"] == sha and summary["service_units"] == len(INVENTORY)
    assert summary["service_inventory_header"] == dict.fromkeys(harness.INVENTORY_HEADER_KEYS,
                                                                "the named test's fixture")


def test_every_shard_replays_the_one_inventory_the_run_asserted(tmp_path, fixed):
    corpus = _corpus(tmp_path, fixed[:2])
    out = tmp_path / "rows.jsonl"
    inventory, sha = _inventory(tmp_path)
    cmd = [sys.executable, "-I", "-B", str(Path(harness.__file__)), "--tree", str(harness.OWN_TREE),
           "--state", str(tmp_path / "state"), "--corpus", str(corpus), "--out", str(out), "--floor", "locked",
           "--service-inventory", str(inventory), "--service-inventory-sha256", sha, "--jobs", "2"]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=dict(os.environ))
    assert done.returncode == 0, done.stderr[-2000:]
    assert [json.loads(line)["index"] for line in out.read_text(encoding="utf-8").splitlines()] == [1, 2]
    summary = json.loads(Path(f"{out}.summary.json").read_text(encoding="utf-8"))
    assert summary["service_inventory_sha256"] == sha
    assert [s["service_inventory_sha256"] for s in summary["shards"]] == [sha, sha]
    assert sha in done.stderr


def _spans(state: Path) -> set[str]:
    """The trace ids of route()'s own root spans in every decisions.jsonl under a run's private state."""
    ids = set()
    for log in state.glob("**/decisions.jsonl"):
        for line in log.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if rec.get("name") == "router.route" and not rec.get("parent_span_id"):
                ids.add(rec["trace_id"])
    return ids


def test_every_shard_runs_the_trace_and_the_limit_its_parent_was_given(tmp_path, fixed):
    corpus = _corpus(tmp_path, fixed[:3])
    inventory, sha = _inventory(tmp_path)
    for limit, indexes in ((0, [1, 2, 3]), (1, [1])):
        run = tmp_path / f"limit-{limit}"
        cmd = [sys.executable, "-I", "-B", str(Path(harness.__file__)), "--tree", str(harness.OWN_TREE),
               "--state", str(run / "state"), "--corpus", str(corpus), "--out", str(run / "rows.jsonl"),
               "--floor", "locked", "--service-inventory", str(inventory), "--service-inventory-sha256", sha,
               "--jobs", "2", "--trace", "yes", "--limit", str(limit)]
        run.mkdir()
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=dict(os.environ))
        assert done.returncode == 0, done.stderr[-2000:]
        rows = [json.loads(line) for line in (run / "rows.jsonl").read_text(encoding="utf-8").splitlines()]
        assert [r["index"] for r in rows] == indexes
        summary = json.loads((run / "rows.jsonl.summary.json").read_text(encoding="utf-8"))
        assert (summary["trace"], summary["limit"]) == ("yes", limit)
        assert [(s["trace"], s["limit"]) for s in summary["shards"]] == [("yes", limit), ("yes", limit)]
        traced = [r["whole"].get("trace_id") for r in rows]
        assert all(traced) and set(traced) <= _spans(run / "state"), (traced, sorted(_spans(run / "state")))


def test_the_merge_refuses_a_shard_that_ran_without_its_parents_trace(tmp_path, fixed, capsys):
    corpus = _corpus(tmp_path, fixed[:2])
    inventory, sha = _inventory(tmp_path)
    out = tmp_path / "rows.jsonl"
    args = harness.parser().parse_args(["--tree", str(harness.OWN_TREE), "--state", str(tmp_path / "state"),
                                        "--corpus", str(corpus), "--out", str(out), "--floor", "locked",
                                        "--trace", "yes", "--jobs", "2", "--service-inventory", str(inventory),
                                        "--service-inventory-sha256", sha])
    _names, replay = harness.inventory_replay(inventory, sha)
    for k in range(args.jobs):
        cmd = harness.shard_command(args, harness.OWN_TREE, replay, k)
        if k == 1:   # the fault planted: shard 1 runs without its parent's trace
            cmd[cmd.index("--trace") + 1] = "no"
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=dict(os.environ))
        assert done.returncode == 0, done.stderr[-2000:]
    capsys.readouterr()
    assert harness.merge_shards(args, replay, harness.run_options(args, harness.OWN_TREE, replay)) == 2
    err = capsys.readouterr().err
    assert 'REFUSED: the shards ran with trace "no", "yes", not "yes", which their parent was given' in err, err
    assert not out.exists() and not Path(f"{out}.summary.json").exists()


# ----------------------------------------------------------------------------- the prior turn's write-back

def _held(h) -> list[str]:  # noqa: ANN001
    """The conversation's messages, in order."""
    return [m.content for m in h.router._conv.history]


@pytest.mark.parametrize("floor, prior, source", [
    ("locked", "who are you?", "identity"), ("native", "who are you?", "identity"),
    ("native", "is the firewall on?", "llm_tools"),
], ids=["the identity answer, locked", "the identity answer, native", "the model's text through the tools route"])
def test_a_handled_prior_turn_whose_route_writes_no_exchange_is_written_back_for_its_follow_up(
        harnesses, floor, prior, source):
    h = harnesses[floor]
    h.router.reset_conversation_state()
    said = h.router.route(prior, decide_only=False)
    assert (said.source, said.handled, bool(said.text)) == (source, True, True), said
    assert _held(h) == []                                        # the route answered and wrote no exchange
    h._fresh(prior)
    held = _held(h)
    assert len(held) == 2 and held[0] == prior and held[1], held   # the harness wrote the turn back, once
    walk, _ms = h.walk("do it", prior)
    assert walk["stages"]["pro_verb_follow_up"] == {             # the follow-up is no first turn
        "verdict": "DECLINED", "reason": "no previous ask to act on"}, walk["stages"]["pro_verb_follow_up"]


def test_a_prior_turn_whose_route_wrote_its_own_exchange_is_held_once(harnesses, monkeypatch):
    h = harnesses["locked"]
    written: list = []
    real = h.router._append_history
    monkeypatch.setattr(h.router, "_append_history",
                        lambda user, text, **kw: (written.append((user, text)), real(user, text, **kw))[1])
    h._fresh("delete everything")
    held = _held(h)
    assert len(held) == 2 and held[0] == "delete everything", held
    # The route's own write, then the harness's write-back of the same pair: the writer's guard makes it a no-op.
    assert written == [("delete everything", held[1])] * 2, written


@pytest.mark.parametrize("handled, text", [(False, "an answer"), (True, "")], ids=["not handled", "no text"])
def test_a_prior_turn_that_was_not_handled_or_has_no_text_is_not_written_back(harnesses, handled, text):
    h = harnesses["locked"]
    h.router.reset_conversation_state()
    h._write_back("a prior turn", types.SimpleNamespace(handled=handled, text=text))
    assert _held(h) == []


def test_a_tree_whose_router_has_no_history_writer_is_refused_at_the_write_back(harnesses, monkeypatch):
    h = harnesses["locked"]
    monkeypatch.setattr(h, "router", types.SimpleNamespace())
    with pytest.raises(harness.HarnessError, match="no _append_history"):
        h._write_back("a prior turn", types.SimpleNamespace(handled=True, text="an answer"))


# ----------------------------------------------------------------------------- the pinned readings

# THE TESTS THAT FIND THIS CLASS: a value a route reads from the live machine moves between two routes of one phrasing,
# so two trees routed side by side differed on it (the filesystem's used bytes, the minute of the clock, the memory in
# use, a socket opened or closed, the daily update check's record). Under an open harness each such reading is one
# fixed value.

def test_a_disk_answer_states_the_pinned_filesystem_reading_whatever_the_machine_holds(harnesses):
    for floor, h in harnesses.items():
        h.router.reset_conversation_state()
        said = h.router.route("why is the disk full", decide_only=False)
        assert said.source == "direct_answer", (floor, said.source)
        assert "Your root filesystem (/) has 152.6 GiB used of 381.5 GiB, with 209.8 GiB free." in said.text, (
            floor, said.text)
    frsize, blocks, bfree, bavail = harness.FILESYSTEM_READING[1:5]
    assert (frsize * blocks, frsize * (blocks - bfree), frsize * bavail) == (409_600_000_000, 163_840_000_000,
                                                                              225_280_000_000)


def test_the_models_prompt_states_the_pinned_day_and_time(harnesses):
    from intergen.llm import build_system_prompt
    for with_tools in (False, True):
        prompt = build_system_prompt("general", with_tools=with_tools)
        assert prompt.endswith("Today is Monday, January 05, 2026. Time: 9:30 AM."), prompt[-80:]
    assert harness.CLOCK_READING == (2026, 1, 5, 9, 30)


def test_the_memory_summary_states_the_pinned_table(harnesses):
    summary = harnesses["locked"].router_module.ConversationRouter._summarize_memory("ok")
    assert summary == "RAM: 33 GB total, 13 GB used, 20 GB available (40% used).", summary


def test_the_listening_ports_are_read_from_the_pinned_tables(harnesses):
    h = harnesses["native"]
    assert h.router_module._read_listeners() == [("TCP", 22, True), ("TCP", 631, False), ("TCP", 22, True),
                                                 ("UDP", 5353, True)]
    assert h.port_tables_seam is True


def test_the_pending_updates_are_read_from_the_pinned_record(harnesses):
    h = harnesses["locked"]
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(1767605400))
    said = h.router_module._posture_pending_updates()
    assert said.startswith(f"No updates were pending at the last update check ({when})."), said
    assert h.update_record_seam is True


# Read in a fresh process (nothing of this one's harnesses in it): with two harnesses opened and one of them closed every
# reading is still the pinned one (the filesystem's for a path that exists and for one that does not), and a moment the
# real class made is still a datetime.datetime; after the last one closes each reading is the process's own again.
_PINNED_ONLY_INSIDE_THE_RUN = r"""
import datetime, os, sys
sys.path.insert(0, sys.argv[1])
from intergen.tests.routing_suite import harness
from intergen import router
real = {"statvfs": os.statvfs, "datetime": datetime.datetime, "tables": router._PROC_NET,
        "record": router._PKM_ADVISORY}
units = frozenset({"sshd.service"})

def state():
    try:
        disk = [tuple(os.statvfs(path)) for path in ("/", "/no/such/path")]
    except OSError as exc:
        disk = [type(exc).__name__]
    wanted = getattr(harness, "FILESYSTEM_READING", None)
    return ", ".join(f"{name} {'pinned' if pinned else 'live'}" for name, pinned in (
        ("filesystem", disk == [wanted, wanted] and os.statvfs is not real["statvfs"]),
        ("clock", datetime.datetime is not real["datetime"]
         and datetime.datetime.now() == real["datetime"](2026, 1, 5, 9, 30)),
        ("memory table", "open" in vars(router)),
        ("port tables", router._PROC_NET != real["tables"]),
        ("update record", router._PKM_ADVISORY != real["record"])))

with harness.Harness(harness.OWN_TREE, "locked", units):
    with harness.Harness(harness.OWN_TREE, "native", units):
        pass
    print("inside the run:", state())
    print("inside the run: a moment the real class made is a datetime.datetime:",
          isinstance(real["datetime"](2020, 2, 2), datetime.datetime))
print("after the run:", state())
"""


def test_the_readings_are_pinned_only_inside_the_harnesss_run():
    done = subprocess.run([sys.executable, "-I", "-B", "-c", _PINNED_ONLY_INSIDE_THE_RUN, str(harness.OWN_TREE)],
                          capture_output=True, text=True, timeout=600, env=dict(os.environ))
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.splitlines() == [
        "inside the run: filesystem pinned, clock pinned, memory table pinned, port tables pinned, "
        "update record pinned",
        "inside the run: a moment the real class made is a datetime.datetime: True",
        "after the run: filesystem live, clock live, memory table live, port tables live, update record live"], \
        done.stdout
