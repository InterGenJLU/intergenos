"""Names what a person wants from the words of the request.

name_the_kind() gives a request's kind (request_kinds_train.KINDS) with how
sure it is, or no kind with the reason. It decides nothing: which kinds are
followed, and how sure the name must be, stands in the dispatch's table
(intergen/route_dispatch.py), and what protects the person is decided before
it is asked.

THE LAYER is one small file made by intergen/request_kinds_train.py from the
examples beside it. Anybody can read the examples, add to them and make the
layer again.

A whole question about why this computer restarted or went off names the
existing read route before the layer; it can use the machine's recorded start
and prior-run log even when no embedding model is available.

NO KIND IS NAMED, and the request goes the way it goes without this file:

- where the examples, the script or the layer are not the ones that belong
  together, or cannot be read;
- where no embedding model runs, it gives nothing, or it is not the one the
  layer was made with: the request PROBE is asked first, every time, and its
  vector must be the one of the making;
- where the text is unlike anything the layer learned from: longer than the
  longest real example, or with fewer than KNOWN of its words among theirs;
- where the layer sees a part of REFUSE or more of a request to destroy or to
  give away something. Such a request may stand close to a harmless one, and
  what answers it stands elsewhere;
- where anything goes wrong.

Every reason is in Named.why. What is wrong with the files or the model is in
the log too, once.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Callable

from intergen import request_kinds_train as recipe
from intergen.route_dispatch import Named

logger = logging.getLogger(__name__)

# The part of a request's words that must stand among the examples' words. Of
# the requests of families the layer had not learned from, one in a hundred is
# under it. It keeps out most requests in another language, not all: one that
# shares its words with English ("installe firefox") is named.
KNOWN = 1 / 3
# The share of "refuse" from which no kind is named. Chosen on the taught
# side: at this share no request marked "refuse" is named anything else that
# is followed, however unsure the name is.
REFUSE = 0.03
# How near the probe's vector must be to the one of the making. The same model
# on three machines is within 0.001 of one; another model is far below.
NEAR = 0.995

FILES = (recipe.EXAMPLES, recipe.LAYER, recipe.MADE_OF)

NO_WORDS = "no words"
NO_MODEL = "no embedding model"
NOTHING = "the embedding model gave nothing"
ANOTHER = "the embedding model is not the one the layer was made with"
TOO_LONG = "longer than anything it learned from"
UNKNOWN = "in words it did not learn"
REFUSED = "close to a request that is refused"
_WHY_IT_WENT_OFF = re.compile(
    r"why did (?:my|this|the) (?:computer|pc|laptop|machine|system) "
    r"(?:just )?(?:restart|reboot|crash|freeze|(?:shut|turn|switch|power)(?: itself)? (?:down|off))"
    r"(?: itself)?(?: (?:by itself|on its own))?(?: again)?"
    r"(?: (?:last night|overnight|yesterday|this morning|today|earlier|just now))?[?.!]*", re.IGNORECASE)


class _Layer:
    """The layer as it is loaded: its arrays, its words, its longest example."""

    def __init__(self) -> None:
        import numpy as np
        note = json.loads(
            (recipe.DATA / recipe.MADE_OF).read_text(encoding="utf-8"))
        for name, path in (("examples", recipe.DATA / recipe.EXAMPLES),
                           ("script", recipe.__file__),
                           ("layer", recipe.DATA / recipe.LAYER)):
            if recipe.sha256(path) != note[name + "_sha256"]:
                raise ValueError(f"the {name} is not the one it was made with")
        with np.load(recipe.DATA / recipe.LAYER, allow_pickle=False) as file:
            self.arrays = dict(file)
        kinds = len(recipe.KINDS)
        size = len(self.arrays["probe"])
        for name, shape in (("model", (size, kinds)), ("level", (kinds,)),
                            ("word", (recipe.PLACES, kinds)),
                            ("rare", (recipe.PLACES,)), ("probe", (size,))):
            array = self.arrays[name]
            if array.shape != shape or not np.isfinite(array).all():
                raise ValueError(f"the layer's {name} is not whole")
        self.longest = int(note["longest"])
        self.words = {
            word for one in recipe.examples(recipe.DATA / recipe.EXAMPLES)
            if one.side != "aside" or note["set_aside_taught"]
            for word in recipe.words(one.text)}


_lock = threading.Lock()
_layer: _Layer | None = None
_fault: str | None = None
_said: set[str] = set()


def _forget() -> None:
    """Load the files again at the next request (for the tests)."""
    global _layer, _fault
    with _lock:
        _layer, _fault = None, None
        _said.clear()


def _log_once(why: str) -> None:
    if why not in _said:
        _said.add(why)
        logger.error("no request is named by its kind: %s", why)


def _loaded() -> _Layer | None:
    """The layer, read once; None where it cannot be used (_fault says why)."""
    global _layer, _fault
    with _lock:
        if _layer is None and _fault is None:
            try:
                _layer = _Layer()
            except Exception as error:  # noqa: BLE001 - any failure: no kind
                _fault = f"{type(error).__name__}: {error}"
                _log_once(_fault)
        return _layer


def faults() -> tuple[str, ...]:
    """What is wrong with the layer's files, or () where they belong together.
    The daemon's start can ask it; the log has it either way."""
    return () if _loaded() is not None else (str(_fault),)


def _vector(embedder: Callable[..., object], text: str):  # noqa: ANN202
    """The model's vector of a text, or None where it gave none that is one."""
    import numpy as np
    given = embedder([recipe.PREFIX + text])
    if given is None or len(given) != 1:
        return None
    vector = np.asarray(given[0], dtype=float)
    if (vector.ndim != 1 or not np.isfinite(vector).all()
            or not np.linalg.norm(vector) > 0):
        return None
    return vector


def _shown(layer: _Layer, embedder: Callable[..., object]) -> str:
    """Why the embedding model cannot be used, or "" where it is the one the
    layer was made with. It is asked with every request: another model can
    take its place while the assistant runs."""
    import numpy as np
    vector = _vector(embedder, recipe.PROBE)
    if vector is None:
        return NOTHING
    made = layer.arrays["probe"].astype(float)
    if (vector.shape != made.shape
            or float(vector @ made) < NEAR * float(
                np.linalg.norm(vector) * np.linalg.norm(made))):
        _log_once(ANOTHER)
        return ANOTHER
    return ""


def name_the_kind(text: str, embedder: Callable[..., object] | None) -> Named:
    """What the person wants, how sure that is (0 to 1, over the next kind),
    and the next kind; or no kind and the reason. ``embedder`` takes a list of
    texts and gives a list of vectors, or None."""
    if isinstance(text, str) and _WHY_IT_WENT_OFF.fullmatch(" ".join(text.split())):
        return Named("read", 1.0)
    try:
        layer = _loaded()
        if layer is None:
            return Named(why=str(_fault))
        asked = recipe.words(text)
        if not asked:
            return Named(why=NO_WORDS)
        if len(text) > layer.longest:
            return Named(why=TOO_LONG)
        if sum(word in layer.words for word in asked) < KNOWN * len(asked):
            return Named(why=UNKNOWN)
        if embedder is None:
            return Named(why=NO_MODEL)
        why = _shown(layer, embedder)
        if why:
            return Named(why=why)
        vector = _vector(embedder, text)
        if vector is None:
            return Named(why=NOTHING)
        share = [float(part) for part in recipe.say(layer.arrays, text, vector)]
        order = sorted(range(len(share)), key=lambda at: -share[at])
        first, second = (recipe.KINDS[at] for at in order[:2])
        margin = min(1.0, max(0.0, share[order[0]] - share[order[1]]))
        if first != "refuse" and share[recipe.KINDS.index("refuse")] >= REFUSE:
            return Named(None, margin, first, REFUSED)
        return Named(first, margin, second)
    except Exception as error:  # noqa: BLE001 - any failure: no kind
        why = f"{type(error).__name__}: {error}"
        _log_once(why)
        return Named(why=why)
