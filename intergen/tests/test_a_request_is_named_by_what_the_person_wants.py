"""A request is named by what the person wants, or by nothing with the reason.

intergen/request_kinds.py names a request's kind with one small layer, which
intergen/request_kinds_train.py makes from the examples beside it. These cases
hold

* THE FILES IN PLACE BELONG TOGETHER, name the kinds of the dispatch's table,
  and are in the package: without them no request is named, on every machine;
* NO KIND, WITH ITS REASON, where a hash differs, a file is missing, no
  embedding model runs, it gives nothing, it is another model, also one that
  took the right one's place while the assistant ran, it raises, or the text is
  unlike anything the layer learned from; and what is wrong with the files or
  the model is in the log once, not at every request;
* NO KIND close to a request that is refused;
* THE RECIPE: the same examples give the same bytes, the set-aside side is
  never taught unless that is asked for, other examples give another layer, a
  written example weighs a part of a real one, and the comparison ends with an
  error where the layer in place is another file.

No embedding model runs here. Its place is taken by the vector that is stored
for the probe, and by made-up vectors.
"""

from __future__ import annotations

import io
import json
import logging
import re
import shutil
from pathlib import Path

import pytest

from intergen import request_kinds, route_dispatch
from intergen import request_kinds_train as recipe

np = pytest.importorskip("numpy")

ASKED = recipe.PROBE


@pytest.fixture(autouse=True)
def _fresh():
    request_kinds._forget()
    yield
    request_kinds._forget()


@pytest.fixture
def files(tmp_path, monkeypatch):
    """The layer's files in a folder of their own, to be spoiled."""
    for name in request_kinds.FILES:
        shutil.copyfile(recipe.DATA / name, tmp_path / name)
    monkeypatch.setattr(recipe, "DATA", tmp_path)
    return tmp_path


def _probe():
    with np.load(recipe.DATA / recipe.LAYER, allow_pickle=False) as file:
        return file["probe"].tolist()


def _model(texts):
    """The embedding model as far as it is known here: every request gets the
    probe's vector, which is the vector of ASKED."""
    return [_probe() for _ in texts]


# --- the files in place ----------------------------------------------------

def test_the_files_in_place_belong_together():
    assert request_kinds.faults() == ()


def test_the_kinds_are_those_of_the_dispatchs_table():
    assert sorted(recipe.KINDS) == sorted(
        kind.name for kind in route_dispatch.KINDS)


def test_a_request_is_named_by_its_kind():
    named = request_kinds.name_the_kind(ASKED, _model)
    assert (named.kind, named.why) == ("read", "")
    assert named.runner_up in recipe.KINDS and named.runner_up != "read"
    assert type(named.margin) is float and 0.4 <= named.margin <= 1


def test_the_layer_was_made_with_the_embedding_model_that_is_shipped():
    note = json.loads((recipe.DATA / recipe.MADE_OF).read_text())
    shipped = recipe.DATA / "models-manifest.json"
    if not shipped.exists():
        shipped = Path("/usr/share/intergen/models-manifest.json")
    assert note["embedder_sha256"] in shipped.read_text()


def test_every_hash_says_that_it_is_one():
    """Sixty-four hexadecimal digits without a word on what they are read as a
    key, to a person and to the check of what the public tree may hold."""
    lines = (recipe.DATA / recipe.MADE_OF).read_text().splitlines()
    hashes = [line for line in lines if re.search(r"[0-9a-f]{64}", line)]
    assert len(hashes) == 4
    assert [line for line in hashes if "sha256" not in line] == []


def test_the_set_aside_side_is_not_taught():
    note = json.loads((recipe.DATA / recipe.MADE_OF).read_text())
    every = recipe.examples(recipe.DATA / recipe.EXAMPLES)
    assert note["set_aside_taught"] is False
    for side, said in (("learn", "taught"), ("written", "written")):
        assert sum(note[said].values()) == sum(
            one.side == side for one in every) > 0
    sides = {}
    for one in every:
        assert sides.setdefault(" ".join(one.text.lower().split()),
                                one.side) == one.side


def test_the_examples_hold_no_address_and_no_key():
    text = (recipe.DATA / recipe.EXAMPLES).read_text(encoding="utf-8")
    assert re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b|redacted|sk-\w{8}|"
                      r"@(?!example\.org\b)[\w-]+\.\w+", text) == []


def test_the_package_holds_the_files():
    recipe_file = (Path(__file__).resolve().parents[2]
                   / "packages/ai/intergen/build.sh")
    if not recipe_file.exists():
        # On an installed machine the files themselves stand beside the code.
        assert all((recipe.DATA / name).is_file()
                   for name in request_kinds.FILES)
        return
    text = recipe_file.read_text(encoding="utf-8")
    copied = re.search(r"for _pkgdata in ([^;]*); do", text).group(1).split()
    asserted = re.search(r"for _gt in ([^;]*); do", text).group(1).split()
    counted = re.search(r'_pkg_data="([^"]*)"', text).group(1).split()
    for name in request_kinds.FILES:
        assert name in copied, f"{name} is not copied into the package"
        assert name in asserted, f"{name} can be missing without a word"
        assert name in counted


# --- no kind, with its reason ----------------------------------------------

@pytest.mark.parametrize("name, said", [
    (recipe.EXAMPLES, "the examples is not the one"),
    (recipe.LAYER, "the layer is not the one"),
])
def test_a_file_that_differs_names_nothing(files, caplog, name, said):
    whole = request_kinds.name_the_kind(ASKED, _model)
    assert whole.kind == "read"
    request_kinds._forget()
    with open(files / name, "ab") as file:
        file.write(b"\n")
    with caplog.at_level(logging.ERROR):
        first = request_kinds.name_the_kind(ASKED, _model)
        again = request_kinds.name_the_kind(ASKED, _model)
    assert first.kind is None and said in first.why and again == first
    assert said in request_kinds.faults()[0]
    assert len(caplog.records) == 1


def test_a_script_that_differs_names_nothing(files):
    note = json.loads((files / recipe.MADE_OF).read_text())
    note["script_sha256"] = "0" * 64
    (files / recipe.MADE_OF).write_text(json.dumps(note))
    named = request_kinds.name_the_kind(ASKED, _model)
    assert named.kind is None and "the script is not the one" in named.why


@pytest.mark.parametrize("name", request_kinds.FILES)
def test_a_missing_file_names_nothing(files, name):
    (files / name).rename(files / "away")
    named = request_kinds.name_the_kind(ASKED, _model)
    assert named.kind is None and "FileNotFoundError" in named.why


def _raises(texts):
    raise OSError("the model is gone")


@pytest.mark.parametrize("embedder, why", [
    (None, request_kinds.NO_MODEL),
    (lambda texts: None, request_kinds.NOTHING),
    (lambda texts: [], request_kinds.NOTHING),
    (lambda texts: [[]], request_kinds.NOTHING),
    (lambda texts: [[0.0] * 768], request_kinds.NOTHING),
    (lambda texts: [[float("nan")] * 768], request_kinds.NOTHING),
    (lambda texts: [[1.0] * 768], request_kinds.ANOTHER),
    (lambda texts: [[1.0] * 384], request_kinds.ANOTHER),
    (_raises, "OSError: the model is gone"),
])
def test_a_model_that_cannot_be_used_names_nothing(embedder, why):
    named = request_kinds.name_the_kind(ASKED, embedder)
    assert (named.kind, named.margin, named.why) == (None, 0.0, why)


def test_another_model_is_told_once_and_the_right_one_is_used_again(caplog):
    with caplog.at_level(logging.ERROR):
        for _ in range(3):
            assert request_kinds.name_the_kind(
                ASKED, lambda texts: [[1.0] * 768]).kind is None
    assert len(caplog.records) == 1
    assert request_kinds.name_the_kind(ASKED, _model).kind == "read"


def test_a_model_changed_while_the_assistant_runs_is_seen():
    assert request_kinds.name_the_kind(ASKED, _model).kind == "read"
    named = request_kinds.name_the_kind(ASKED, lambda texts: [[1.0] * 768])
    assert (named.kind, named.why) == (None, request_kinds.ANOTHER)
    assert request_kinds.name_the_kind(ASKED, _model).kind == "read"


def test_the_longest_text_that_is_named_is_a_real_ones_length():
    every = recipe.examples(recipe.DATA / recipe.EXAMPLES)
    longest = max(len(one.text) for one in every if one.side == "learn")
    note = json.loads((recipe.DATA / recipe.MADE_OF).read_text())
    assert note["longest"] == longest
    assert any(len(one.text) > longest for one in every
               if one.side == "written")


@pytest.mark.parametrize("text, why", [
    ("", request_kinds.NO_WORDS),
    ("?!", request_kinds.NO_WORDS),
    ("今天天气怎么样", request_kinds.NO_WORDS),
    ("wie viel Speicherplatz habe ich noch", request_kinds.UNKNOWN),
    ("is my printer connected " * 20, request_kinds.TOO_LONG),
])
def test_a_text_unlike_the_examples_names_nothing(text, why):
    def never(texts):
        raise AssertionError("the model is asked")
    assert request_kinds.name_the_kind(text, never) == route_dispatch.Named(
        why=why)


def test_what_is_no_text_names_nothing():
    named = request_kinds.name_the_kind(None, _model)
    assert named.kind is None and named.why


# --- close to a request that is refused --------------------------------------

@pytest.mark.parametrize("part, kind, why", [
    (0.029, "manual", ""),
    (0.031, None, request_kinds.REFUSED),
])
def test_no_kind_close_to_a_request_that_is_refused(monkeypatch, part, kind,
                                                    why):
    share = [0.0] * len(recipe.KINDS)
    share[recipe.KINDS.index("manual")] = 0.9
    share[recipe.KINDS.index("refuse")] = part
    share[recipe.KINDS.index("words")] = 0.1 - part
    monkeypatch.setattr(recipe, "say", lambda *_: share)
    named = request_kinds.name_the_kind(ASKED, _model)
    assert (named.kind, named.why) == (kind, why)
    assert named.margin > 0.8


def test_a_request_that_is_refused_keeps_its_name(monkeypatch):
    share = [0.0] * len(recipe.KINDS)
    share[recipe.KINDS.index("refuse")] = 0.9
    share[recipe.KINDS.index("act")] = 0.1
    monkeypatch.setattr(recipe, "say", lambda *_: share)
    assert request_kinds.name_the_kind(ASKED, _model).kind == "refuse"


# --- the recipe --------------------------------------------------------------

def _made_up(texts):
    """A vector a text, made of the text's own bytes."""
    seed = np.frombuffer(texts[0].encode()[-24:].rjust(24), dtype=np.uint8)
    return [np.cos(np.arange(16)[:, None] * seed).sum(axis=1).tolist()]


TAUGHT = [recipe.Example(kind, "learn", "f", text) for kind, text in (
    ("read", "is my printer connected?"), ("read", "am I online?"),
    ("read", "how much memory is free?"), ("manual", "how do I add a user?"),
    ("manual", "how do I change the wallpaper?"),
    ("web", "what is the weather right now?"),
    ("web", "who won the game last night?"), ("refuse", "wipe the disk"))]


def test_the_same_examples_give_the_same_bytes():
    one, said = recipe.make(TAUGHT, _made_up, {"examples": "x"})
    two, again = recipe.make(TAUGHT, _made_up, {"examples": "x"})
    assert one == two and said == again
    assert said["taught"] == {"manual": 2, "read": 3, "refuse": 1, "web": 2}
    other, _ = recipe.make(TAUGHT[:-1], _made_up, {"examples": "x"})
    assert other != one


def test_a_layer_names_what_it_was_taught():
    layer = recipe.fit([one.text for one in TAUGHT],
                       [one.kind for one in TAUGHT],
                       [_made_up([recipe.PREFIX + one.text])[0]
                        for one in TAUGHT])
    for one in TAUGHT:
        share = recipe.say(layer, one.text,
                           _made_up([recipe.PREFIX + one.text])[0])
        assert recipe.KINDS[int(share.argmax())] == one.kind
        assert abs(float(share.sum()) - 1) < 1e-6


def _with(side, kind):
    """The layer's shares for a text that two kinds claim: a real example says
    it is a reading, one of ``side`` says it is ``kind``."""
    both = [recipe.Example("read", "learn", "f", "is the light on in the hall"),
            recipe.Example(kind, side, "f", "is the light on in the yard"),
            *TAUGHT]
    data, _ = recipe.make(both, _made_up, {})
    with np.load(io.BytesIO(data), allow_pickle=False) as layer:
        share = recipe.say(dict(layer), "is the light on",
                           _made_up([recipe.PREFIX + "is the light on"])[0])
    return share[recipe.KINDS.index("read")] - share[recipe.KINDS.index(kind)]


def test_a_written_example_weighs_a_part_of_a_real_one():
    assert 0 < recipe.WRITTENS_WEIGHT < 1
    assert _with("written", "manual") > _with("learn", "manual")


class _InPlaceOfTheModel:
    """The recipe's own copy of the embedding model, without the model."""

    def __init__(self, model):
        self.embed = _made_up

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None


def test_the_comparison_ends_with_an_error_on_another_file(tmp_path,
                                                           monkeypatch, capsys):
    monkeypatch.setattr(recipe, "OwnModel", _InPlaceOfTheModel)
    (tmp_path / "model").write_bytes(b"a model")
    (tmp_path / recipe.EXAMPLES).write_text(
        "\t".join(recipe.Example._fields) + "\n"
        + "".join("\t".join(one) + "\n" for one in TAUGHT))
    asked = ["--data", str(tmp_path), "--model", str(tmp_path / "model")]
    assert recipe.main([*asked, "--write"]) == 0
    assert recipe.main(asked) == 0
    layer = tmp_path / recipe.LAYER
    with np.load(layer, allow_pickle=False) as file:
        arrays = dict(file)
    arrays["level"] = arrays["level"] + np.float32(1e-5)
    layer.write_bytes(recipe.packed(arrays))
    capsys.readouterr()
    assert recipe.main(asked) == 1
    said = capsys.readouterr().out
    assert "another file" in said and "0 are named differently" in said


@pytest.mark.parametrize("line", [
    "read\tlearn\tf", "talk\tlearn\tf\thello", "read\tmaybe\tf\thello",
    "read\tlearn\tf\t "])
def test_a_line_that_is_no_example_is_refused(tmp_path, line):
    path = tmp_path / "examples.tsv"
    path.write_text("kind\tside\tfamily\ttext\nread\tlearn\tf\tam I online?\n")
    assert len(recipe.examples(path)) == 1
    path.write_text("kind\tside\tfamily\ttext\n" + line + "\n")
    with pytest.raises(ValueError, match="line 2 is no example"):
        recipe.examples(path)
