"""The route of the assistant itself: what it keeps of a talk, whether it runs
here, what it needs the internet for, what it cannot do, whether it sees the
screen (it takes a screenshot where it is asked for one, and looks at it). The
code knows each of these. A model asked "do you record what I say" said that it
stores nothing, and every turn is written to a file.

It stands among the readings, so a question the namer is not sure of ("is the
model running locally") reaches it: like each of them it answers only a
sentence whose every word it knows."""

from __future__ import annotations

import re
from pathlib import Path

from intergen import glass, session_manager
from intergen.class_routes import asked

# One way of saying for several, read in this order.
_SPELLINGS = (
    (re.compile(r" u (?=\w)"), " you "),
    (re.compile(r" cant "), " can't "),
    # "What do you record" asks whether, and of what is said.
    (re.compile(r" what (do|does) (.+ (?:record|save|store|keep|log)(?: .+)?) $"), r" \1 \2 what i say "),
    (re.compile(r" what (?=(?:do|does) )"), " "),
    (re.compile(r" (run|runs|running|work|works|working|you|intergen|model|ai|assistant)(?: \w+ly)? (?:on|in) (?:my|this|the)(?: own)?"
                r" (?:machine|computer|pc|laptop|hardware|system|box|device) "), r" \1 locally "),
)
# A question, and one that speaks of the assistant or of what was said to it.
# "Save what you said" and "can you record my screen" ask for a deed, "how do I
# record what I say" how to do one.
_ASKS = re.compile(
    r"^(?: (?:hey|hi|so|and|but|ok|okay|well|wait|intergen|please|tell me))*"
    r" (?:do|does|are|is|will|what|what's|how|where|when|why|who|can|could) ")
_A_DEED = re.compile(r" (?:can|could|would) you (?:please )?(?:record|save|store|keep|log|capture|delete|clear|erase) "
                     r"| (?:do|can|could|should) i (?:record|save|store|keep|log) (?:what|anything|everything) ")
_OF_IT = ("you", "your", "intergen", "assistant", "ai", "model", "conversation", "chat", "my question",
          *(f"{all_of} i {said}" for all_of in ("what", "anything", "everything") for said in ("say", "type")))
# What is kept has to be of the talk: "do you save it" asks after a file.
_OF_A_TALK = ("say", "said", "saying", "type", "typed", "write", "wrote", "ask", "asked", "tell", "told", "talk", "me",
              "conversation", "chat", "message", "question", "history", "everything", "transcript", "password",
              "keep a log", "keep log", "keep a record", "keep record", "log of", "record of", "are you recording")

# What leaves this machine is asked in these words too.
_LEAVES = ("cloud", "server", "hosted", "service", "spy on me", "spying on me",
           *(f"{go} {place} {it}" for go in ("leave", "leaves") for place in ("my", "this") for it in ("computer", "machine")))
_BESIDE = "you your yourself intergen assistant ai model really actually ever always what what's how where when why can could will i'm "
_SUBJECTS = (
    ("kept", ("record", "recording", "recorded", "save", "saving", "saved", "store", "storing", "stored",
              "keep", "keeping", "kept", "log", "logging", "logged", "private", "delete", "clear", "erase",
              "who can read", "who can see", "anyone", "anybody", "other users", "other people"),
     _BESIDE + " ".join(_OF_A_TALK) + " anything being be long much after later typing anywhere somewhere them else see read on disk"),
    ("here", ("locally", "local", "cloud", "cloud based", "server", "my own machine", "my own computer", "hosted",
              "online service", "where do you run", "where are you running", *_LEAVES),
     _BESIDE + "run runs running work works working based be being on own else somewhere remote service only entirely"
               " question message conversation chat anything what i say type go goes sent send"),
    ("internet", ("internet", "offline", "online", "network", "connection", "wifi"),
     _BESIDE + "need needs require requires required talk without work works working function run running use used using answer be if no"
               " off go access"),
    ("limits", ("can't you do", "cannot you do", "can you not do", "you can't do", "you cannot do", "you not able to do",
                "aren't you able to do", "limit", "limitation"), _BESIDE + "thing something anything"),
    ("screen", ("my screen", "the screen", "my desktop", "my display", "what i'm doing", "what i do", "what i am doing",
                "what i'm looking at", "what i am looking at"),
     _BESIDE + "see seeing look looking watch watching view viewing read reading record recording monitor monitoring visible on"
               " able"),
)

# "Do you have internet access" asks after a way out, and another entry tells it.
_OF_THE_NEED = ("need", "require", "required", "without", "offline", "work", "working", "function", "run", "use", "using", "answer")
_INTERNET = ("I work without the internet: the model that answers you runs here, on this machine, and what I read from "
             "this machine and from its manual needs no network. A web search, a network check, a software download and "
             "a Phone-A-Friend question do need one.")
_SCREEN = ("I can take a screenshot and look at it for you. Ask me for one, or press the camera button in my panel. "
           "Your desktop opens its own screenshot window, and nothing is taken until you press the button in it. I "
           "look at the picture here, on this machine, and I never watch your screen on my own.")


def _place(path: Path) -> str:
    """A path as a person writes it, their home folder as ~."""
    home = str(Path.home()) + "/"
    return "~/" + str(path)[len(home):] if str(path).startswith(home) else str(path)


def _kept() -> str:
    """What is written of a talk, where, for how long and how it is cleared:
    read from what writes it."""
    path = glass.default_glass_path()
    if glass.glass_enabled():
        whole = (f"- Every conversation, whole: {_place(path)}. It grows to {glass.retention_ceiling_bytes() // 2**20} MiB "
                 "at most, then the oldest part goes.")
    else:
        whole = f"- The full record of every conversation, {_place(path)}, is switched off on this machine (INTERGEN_GLASS)."
    return "\n".join((
        "I keep a record of our conversations on this machine, and I send it nowhere.",
        "",
        whole,
        f"- Those in the browser panel and in the console, whole: the folder {_place(session_manager.SESSIONS_DIR)}. "
        "They stay until you delete them.",
        "- Pieces of them: my logs, my memory and the console's history beside those two, and this system's journal.",
        "",
        "Only your own account and this machine's administrator can read them. To clear the record, delete the files whose "
        f"names begin with {path.name} and what is in the sessions folder; your next message begins a new one. Passwords and "
        "keys that I recognize are left out of the first; the second holds what you typed."))


def _here(router, words: str) -> str:  # noqa: ANN001
    """That it runs on this machine; of a cloud or a server, what leaves it."""
    if asked.holds(words, _LEAVES):
        return router._privacy_answer()
    text = router._try_self_awareness("do you run locally")
    return text if asked.yes_or_no(words) else text.removeprefix("Yes — ")


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    words = asked.said(typed)
    for spelled, word in _SPELLINGS:
        words = spelled.sub(word, words)
    if not _ASKS.search(words) or _A_DEED.search(words) or not asked.holds(words, _OF_IT):
        return None
    about = asked.subject(words, _SUBJECTS)
    if about == "kept":
        text = _kept() if asked.holds(words, _OF_A_TALK) else None
    elif about == "here":
        text = _here(router, words)
    elif about == "internet":
        text = _INTERNET if asked.holds(words, _OF_THE_NEED) else None
    elif about == "limits":
        text = router._try_self_awareness("what are your limitations")
    else:
        text = _SCREEN if about == "screen" else None
    return asked.answered(router, turn, text, "the_assistant") if text else None
