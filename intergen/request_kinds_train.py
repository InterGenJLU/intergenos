"""Makes the small layer that names what a person wants.

intergen/request_kinds.py names the kind of a request: a reading of this
machine, a how-to, something to look up on the web, and so on. It does so with
ONE LINEAR LAYER over two readings of the request's text: the vector the
assistant's own embedding model gives it, and the words and letter groups it
is made of. This file is the whole recipe of that layer:

    examples   data/request-kinds-examples.tsv, a request a line with its kind
    vectors    from the embedding model, one request at a time
    the layer  a softmax regression, fitted in full steps from nought, so that
               the same examples give the same layer, with no luck in it

    python3 -m intergen.request_kinds_train            make it again and compare
                                                       it with the one in place
    python3 -m intergen.request_kinds_train --write    make it and put it there

It needs numpy and the embedding model, and nothing else. It starts a copy of
the model for itself, on this machine's loopback and on the processor alone,
and ends it. The assistant's own service is not touched.

TO TEACH IT SOMETHING, add a line to the examples and run it with --write.

THE SET-ASIDE SIDE. An example marked "aside" is not taught: it is what the
layer is measured on. --all teaches those too, for a layer that is measured on
other requests.

THE WRITTEN SIDE. An example marked "written" was written from a list of
subjects, by the assistant's own local model or by hand, and each was read by
hand before it came in. It is taught beside the real ones and weighs a part of
one (WRITTENS_WEIGHT); nothing is ever measured on it.

WHAT IS WRITTEN. data/request-kinds.npz is the layer; data/request-kinds.json
says what it was made of: the hash of the examples, of this file, of the
embedding model and of the layer. request_kinds.py names nothing where one of
them differs.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zlib
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

DATA = Path(__file__).resolve().parent / "data"
EXAMPLES = "request-kinds-examples.tsv"
LAYER = "request-kinds.npz"
MADE_OF = "request-kinds.json"
MODEL = Path("/var/lib/intergen/models/llm/nomic-embed-text-v1.5.Q8_0.gguf")

KINDS = ("read", "manual", "web", "act", "memory", "self", "two", "words",
         "refuse")

# The task the embedding model is told, in its own documentation's words.
PREFIX = "classification: "
# The places the words and letter groups are hashed into.
PLACES = 8192
# How much the embedding model's reading weighs beside the words, how much a
# written example weighs beside a real one, the pull of every weight towards
# nought, and the steps of the fit. Chosen on the real examples of the taught
# side alone, by ten parts split by family; more steps change no name.
MODELS_WEIGHT = 5.0
WRITTENS_WEIGHT = 0.25
PULL = 2.5e-4
STEPS = 400
# A request the embedding model is asked at every start, with the vector it
# gave here: another model, or another way of serving it, shows at once.
PROBE = "is my printer connected to this computer?"

_TOKEN = re.compile(r"[a-z0-9']+|[?!./~$|&-]")
_WORD = re.compile(r"[a-z0-9']+")


class Example(NamedTuple):
    kind: str
    side: str    # "learn", "aside" or "written"
    family: str  # requests written together, never split between the sides
    text: str


def words(text: str) -> list[str]:
    """The words of a text, in small letters."""
    return _WORD.findall(text.lower())


def features(text: str) -> dict[int, float]:
    """What a text is made of, place by place: its words, its pairs of words,
    how it begins and how it ends, and its groups of three to five letters."""
    tokens = _TOKEN.findall(text.lower())
    count: Counter[str] = Counter()
    for token in tokens:
        count["w " + token] += 1
    for one, other in zip(tokens, tokens[1:]):
        count[f"b {one} {other}"] += 1
    if tokens:
        count["first " + tokens[0]] += 2
        count["first2 " + " ".join(tokens[:2])] += 2
        count["last " + tokens[-1]] += 1
    joined = " " + " ".join(tokens) + " "
    for size in (3, 4, 5):
        for at in range(len(joined) - size + 1):
            count["c " + joined[at:at + size]] += 0.3
    placed: dict[int, float] = {}
    for name, times in count.items():
        place = zlib.crc32(name.encode()) % PLACES
        placed[place] = placed.get(place, 0.0) + (
            1 + math.log(times) if times >= 1 else times)
    return placed


def examples(path: Path) -> list[Example]:
    """The examples of a file. A line that is no example is refused."""
    found = []
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].split("\t") != list(Example._fields):
        raise ValueError(f"{path.name} does not begin with its columns")
    for number, line in enumerate(lines[1:], 2):
        cells = line.split("\t")
        if (len(cells) != 4 or cells[0] not in KINDS
                or cells[1] not in ("learn", "aside", "written")
                or not cells[3].strip()):
            raise ValueError(f"{path.name} line {number} is no example")
        found.append(Example(*cells[:3], cells[3].replace("\\n", "\n")))
    return found


def sha256(path: Path) -> str:
    """The sha256 of a file."""
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def spread(texts: list[str]):  # noqa: ANN201
    """The features of texts as an array, a row a text."""
    import numpy as np
    out = np.zeros((len(texts), PLACES))
    for row, text in enumerate(texts):
        for place, value in features(text).items():
            out[row, place] = value
    return out


def unit(vectors):  # noqa: ANN001, ANN201
    """Every row at length one."""
    import numpy as np
    return vectors / np.maximum(1e-9, np.linalg.norm(vectors, axis=1,
                                                     keepdims=True))


def shares(scores):  # noqa: ANN001, ANN201
    """The scores of each row as shares of one."""
    import numpy as np
    raised = np.exp(scores - scores.max(axis=1, keepdims=True))
    return raised / raised.sum(axis=1, keepdims=True)


def fit(texts: list[str], kinds: list[str], vectors,  # noqa: ANN001
        parts: list[float] | None = None) -> dict:
    """The layer of these examples: a weight for every place of the vector and
    of the features, a kind a column.

    The fit is the plain softmax regression with the pull of PULL, every kind
    weighing the same however many examples it has, and each example weighing
    its part (``parts``, one where none are given). With fewer examples than
    places every weight is a sum over the examples, so the sums' shares are
    fitted, which is the same fit and far less work."""
    import numpy as np
    model = unit(np.asarray(vectors, dtype=float))
    count = spread(texts)
    rare = np.log((1 + len(texts)) / (1 + (count > 0).sum(axis=0))) + 1
    word = unit(count * rare)
    alike = MODELS_WEIGHT * model @ model.T + 1
    for row, values in enumerate(word):
        there = np.nonzero(values)[0]
        alike[row] += word[:, there] @ values[there]
    owed = np.array([KINDS.index(kind) for kind in kinds])
    part = np.ones(len(texts)) if parts is None else np.asarray(parts, float)
    weight = part / np.bincount(owed, part, len(KINDS))[owed]
    weight = (weight / weight.mean())[:, None]
    target = np.eye(len(KINDS))[owed]
    share = np.zeros((len(texts), len(KINDS)))
    speed = np.zeros_like(share)
    pace = 15.0 / (MODELS_WEIGHT + 2)
    for _ in range(STEPS):
        off = (shares(alike @ share) - target) * weight / len(texts)
        speed = 0.9 * speed - pace * (off + PULL * share)
        share += speed
    return {
        "model": np.round(MODELS_WEIGHT * model.T @ share, 5).astype("<f4"),
        "word": np.round((word.T @ share) , 5).astype("<f4"),
        "rare": np.round(rare, 5).astype("<f4"),
        "level": np.round(share.sum(axis=0), 5).astype("<f4"),
    }


def say(layer: dict, text: str, vector):  # noqa: ANN001, ANN201
    """The share of each kind the layer gives a text, in the order of KINDS."""
    import numpy as np
    model = np.asarray(vector, dtype=float)
    placed = features(text)
    place = np.fromiter(placed, dtype=int, count=len(placed))
    value = (np.fromiter(placed.values(), dtype=float, count=len(placed))
             * layer["rare"][place])
    scores = (model / max(1e-9, float(np.linalg.norm(model)))) @ layer["model"]
    scores = scores + layer["level"]
    if len(placed):
        scores = scores + (value / max(1e-9, float(np.linalg.norm(value)))
                           ) @ layer["word"][place]
    return shares(scores[None, :])[0]


def packed(arrays: dict) -> bytes:
    """Arrays as the bytes of an .npz: the same arrays, the same bytes."""
    import numpy as np
    out = io.BytesIO()
    np.savez(out, **arrays)
    return out.getvalue()


def make(taught: list[Example], embed: Callable[[list[str]], list],
         made_of: dict) -> tuple[bytes, dict]:
    """The layer of the examples as a file's bytes, and what it was made of.
    ``embed`` gives a vector a text; ``made_of`` holds the hashes of the
    examples, the script and the embedding model."""
    import numpy as np
    vectors = [embed([PREFIX + one.text])[0] for one in taught]
    layer = fit([one.text for one in taught], [one.kind for one in taught],
                vectors, [WRITTENS_WEIGHT if one.side == "written" else 1.0
                          for one in taught])
    layer["probe"] = np.asarray(embed([PREFIX + PROBE])[0], dtype="<f4")
    data = packed(layer)
    real = [one for one in taught if one.side != "written"]
    written = [one for one in taught if one.side == "written"]
    return data, {
        **made_of,
        "layer_sha256": hashlib.sha256(data).hexdigest(),
        "taught": dict(sorted(Counter(one.kind for one in real).items())),
        "written": dict(sorted(Counter(one.kind for one in written).items())),
        # The layer was measured on real requests up to this length.
        "longest": max(len(one.text) for one in real),
    }


class OwnModel:
    """The embedding model, served for this script alone while it is open."""

    def __init__(self, model: Path) -> None:
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        self.address = f"http://127.0.0.1:{port}"
        self._server = subprocess.Popen(
            ["/usr/bin/llama-server", "--model", str(model), "--host",
             "127.0.0.1", "--port", str(port), "--ctx-size", "2048",
             "--n-gpu-layers", "0", "--parallel", "1", "--device", "none",
             "--embedding", "--batch-size", "2048", "--ubatch-size", "2048"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL)

    def __enter__(self) -> "OwnModel":
        for _ in range(240):
            if self._server.poll() is not None:
                raise RuntimeError("the embedding model did not start: "
                                   f"exit {self._server.returncode}")
            try:
                with urllib.request.urlopen(self.address + "/health",
                                            timeout=2) as answer:
                    if answer.status == 200:
                        return self
            except (urllib.error.URLError, OSError):
                time.sleep(0.25)
        self.__exit__()
        raise RuntimeError("the embedding model was not ready in a minute")

    def __exit__(self, *_: object) -> None:
        self._server.terminate()
        try:
            self._server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self._server.kill()
            self._server.wait()

    def embed(self, texts: list[str]) -> list:
        asked = urllib.request.Request(
            self.address + "/v1/embeddings",
            json.dumps({"input": texts}).encode(),
            {"Content-Type": "application/json"})
        with urllib.request.urlopen(asked, timeout=60) as answer:
            rows = json.load(answer)["data"]
        return [row["embedding"]
                for row in sorted(rows, key=lambda row: row["index"])]


def compare(every: list[Example], old: dict, new: dict, embed) -> None:  # noqa: ANN001
    """Prints how two layers name the examples."""
    other = 0
    furthest = 0.0
    for one in every:
        vector = embed([PREFIX + one.text])[0]
        a, b = say(old, one.text, vector), say(new, one.text, vector)
        other += int(a.argmax() != b.argmax())
        a.sort()
        b.sort()
        furthest = max(furthest, abs(float((a[-1] - a[-2]) - (b[-1] - b[-2]))))
    print(f"of {len(every)} examples {other} are named differently; the "
          f"largest change of a margin is {furthest:.4f}")


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m intergen.request_kinds_train",
        description="Make the layer that names what a person wants.")
    parser.add_argument("--write", action="store_true",
                        help="put the layer in place")
    parser.add_argument("--all", action="store_true",
                        help="teach the set-aside examples too")
    parser.add_argument("--data", type=Path, default=DATA,
                        help="the folder of the examples and the layer")
    parser.add_argument("--model", type=Path, default=MODEL,
                        help="the embedding model's file")
    chosen = parser.parse_args(arguments)
    every = examples(chosen.data / EXAMPLES)
    taught = [one for one in every if chosen.all or one.side != "aside"]
    made_of = {"examples_sha256": sha256(chosen.data / EXAMPLES),
               "script_sha256": sha256(Path(__file__)),
               "embedder_sha256": sha256(chosen.model),
               "set_aside_taught": chosen.all}
    with OwnModel(chosen.model) as model:
        vectors: dict[str, list] = {}

        def embed(texts: list[str]) -> list:
            """The vectors of texts, each asked alone and asked once."""
            for text in texts:
                if text not in vectors:
                    vectors[text] = model.embed([text])[0]
            return [vectors[text] for text in texts]

        data, said = make(taught, embed, made_of)
        text = json.dumps(said, indent=1, sort_keys=True) + "\n"
        print(f"made of {len(taught)} of {len(every)} examples: "
              f"{hashlib.sha256(data).hexdigest()}")
        layer, note = chosen.data / LAYER, chosen.data / MADE_OF
        if chosen.write:
            layer.write_bytes(data)
            note.write_text(text, encoding="utf-8")
            print(f"written: {layer} and {note}")
            return 0
        import numpy as np
        same = (layer.read_bytes() == data
                and note.read_text(encoding="utf-8") == text)
        print("the layer in place is " + ("the same, to the byte" if same
                                          else "another file"))
        with np.load(layer, allow_pickle=False) as old, \
                np.load(io.BytesIO(data), allow_pickle=False) as new:
            compare(every, dict(old), dict(new), embed)
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
