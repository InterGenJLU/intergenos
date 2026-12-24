"""The route of the assistant itself: what it keeps of a talk, whether it runs
here, what it needs the internet for, what it cannot do, whether it sees the
screen. The code knows each of these. A model asked "do you record what I say"
said that it stores nothing, and every turn is written to a file."""

from __future__ import annotations

import re
from pathlib import Path

from intergen import glass
from intergen.class_routes import asked

# A question, and one that speaks of the assistant or of what was said to it.
# "Save what you said" and "can you record my screen" ask for a deed.
_ASKS = re.compile(
    r"^(?: (?:hey|hi|so|and|but|ok|okay|well|wait|intergen))*"
    r" (?:do|does|are|is|will|what|what's|how|where|when|why|can|could) ")
_A_DEED = re.compile(r" (?:can|could|will|would) you (?:please )?(?:record|save|store|keep|log|capture) ")
_OF_IT = ("you", "your", "intergen", "assistant", "ai", "model", "conversation", "chat", "what i say", "what i type")
# What is kept has to be of the talk: "do you save it" asks after a file.
_OF_A_TALK = ("say", "said", "saying", "type", "typed", "write", "wrote", "ask", "asked", "tell", "told", "talk", "me",
              "conversation", "chat", "message", "question", "history", "everything", "transcript",
              "keep a log", "keep log", "keep a record", "keep record", "are you recording")

_BESIDE = "you your yourself intergen assistant ai model really actually ever always what how where when why can could will i'm "
_SUBJECTS = (
    ("kept", ("record", "recording", "recorded", "save", "saving", "saved", "store", "storing", "stored",
              "keep", "keeping", "kept", "log", "logging", "logged"),
     _BESIDE + " ".join(_OF_A_TALK) + " anything being be long much after later typing"),
    ("here", ("locally", "local", "cloud", "cloud based", "server", "my own machine", "my own computer"),
     _BESIDE + "run runs running work works working based hosted be being on own else somewhere remote"),
    ("internet", ("internet", "offline", "online", "network", "connection", "wifi"),
     _BESIDE + "need needs require requires without work works working function run running use used using answer be if no"),
    ("limits", ("can't you do", "cannot you do", "can you not do", "you can't do", "you cannot do", "you not able to do",
                "aren't you able to do", "your limit", "your limitation"), _BESIDE + "thing something anything"),
    ("screen", ("my screen", "the screen", "my desktop", "my display", "what i'm doing", "what i do", "what i am doing"),
     _BESIDE + "see seeing look looking watch watching view viewing read reading record recording on able what's"),
)

_INTERNET = ("I work without the internet: the model that answers you runs here, on this machine, and what I read from "
             "this machine and from its manual needs no network. A web search, a network check, a software download and "
             "a Phone-A-Friend question do need one.")
_SCREEN = ("I can't see your screen. When you ask me for a screenshot, your desktop opens its own screenshot window, and "
           "nothing is taken until you press the button in it.")


def _kept() -> str:
    """What is written of a talk, and where: read from what writes it."""
    path = glass.default_glass_path()
    folder = str(path.parent)
    home = str(Path.home())
    if folder.startswith(home + "/"):
        folder = "~" + folder[len(home):]
    pieces = "Short pieces of what was said also stand in my other logs there, in my memory and in this system's journal."
    if not glass.glass_enabled():
        return (f"The full record of our conversations is switched off on this machine (INTERGEN_GLASS). {pieces} "
                f"The folder is {folder}. I send none of it anywhere.")
    return (f"I keep a record of our conversations on this machine, and I send it nowhere. What you write and what I answer "
            f"stand whole in {folder}/{path.name}, which only your own account and this machine's administrator can read. It "
            f"grows to {glass.retention_ceiling_bytes() // 2**20} MiB at most, then the oldest part goes, and you can delete "
            f"it whenever you want. Passwords and keys that I recognize are left out. {pieces}")


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    words = asked.said(typed)
    if not _ASKS.search(words) or _A_DEED.search(words) or not asked.holds(words, _OF_IT):
        return None
    about = asked.subject(typed, _SUBJECTS)
    if about == "kept":
        text = _kept() if asked.holds(words, _OF_A_TALK) else None
    elif about == "here":
        text = (router._try_self_awareness("do you run locally") if asked.holds(words, ("locally", "local"))
                else router._privacy_answer())
    elif about == "limits":
        text = router._try_self_awareness("what are your limitations")
    else:
        text = {"internet": _INTERNET, "screen": _SCREEN}.get(about)
    return asked.answered(router, turn, text, "the_assistant") if text else None
