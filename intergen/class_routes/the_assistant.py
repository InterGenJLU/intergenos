"""The route of the assistant itself: what it keeps of a talk, what it sends and
to whom, whether it runs here, what it needs the internet for, what it cannot do, whether it sees the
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
    # "What do you record" asks whether, and of what is said; "what do people keep in them" asks after others.
    (re.compile(r" what (do|does) ((?:you|it|intergen|(?:the|this|my) (?:ai|assistant|model|program|chat)|this)(?: .+)?"
                r" (?:record|save|store|keep|log)(?: .+)?) $"), r" \1 \2 what i say "),
    (re.compile(r" what (?=(?:do|does) )"), " "),
    (re.compile(r" (run|runs|running|work|works|working|you|intergen|model|ai|assistant)(?: \w+ly)? (?:on|in) (?:my|this|the)(?: own)?"
                r" (?:machine|computer|pc|laptop|hardware|system|box|device) "), r" \1 locally "),
    # "Is this private?", asked of nothing else, is asked of the talk.
    (re.compile(r"^((?: (?:hey|hi|so|and|but|ok|okay|well|wait|intergen|please|tell me))*) is this"
                r" (?:really |actually |completely |totally )?(?:private|confidential|secret) $"), r"\1 is this conversation private "),
    (re.compile(r" how private (?:is this|are you|is (?:this|our) (?:chat|conversation|talk)) $"), " is this conversation private "),
    # "Does InterGenOS collect data about me?" asks what "does this system have telemetry" asks.
    (re.compile(r" data (?:does|do|is|are) (?:inter ?gen ?os|this (?:system|computer|machine|laptop|pc|os|distro|distribution)) (collect|send|share|sell|upload)(?:ing)? "),
     r" data do you \1 "),
    (re.compile(r" (does|is|will|can) (?:inter ?gen ?os|(?:this|the) (?:system|computer|machine|laptop|pc|os|distro|distribution|operating system))"
                r" (?=(?:\w+ly )?(?:spy|spying|track|tracking|collect|collecting|send|sending|share|sharing|sell|selling|report|phone|phoning)\b)"), r" \1 intergen "),
)
# What the system does by itself is asked of the system, not of the assistant: "is my computer spying on me",
# "what data leaves this computer", "is this OS private". The list of it is PRIVACY.md, 5.6 and 5.7.
_SYSTEM = r"(?:inter ?gen ?os|(?:this|the|my) (?:computer|machine|laptop|pc|os|distro|distribution|operating system|system))"
_OF_THE_SYSTEM = re.compile(
    rf"(?:(?:is|does|will|can|could) {_SYSTEM} (?:\w+ly |always |ever )?(?:"
    r"(?:spy|spying|snoop|snooping)(?: on (?:me|us|people|its users|users))?"
    r"|(?:track|tracking|watch|watching|monitor|monitoring) (?:me|us|users|its users|what i do|everything i do)"
    r"|(?:phone|phoning|call|calling|report|reporting) (?:home|back)"
    r"|(?:have|use|contain|include|come with)(?: any)? (?:telemetry|analytics|tracking|spyware)"
    r"|(?:collect|collecting|send|sending|share|sharing|sell|selling|upload|uploading|report|reporting|leak|leaking)"
    r"(?=.* (?:data|information|info|anything|everything|telemetry|statistics|reports?)\b)"
    r"(?: (?:my|any|our|personal|private|usage|crash|out|data|information|info|statistics|reports?|anything|everything|telemetry|about|on|me|us"
    r"|to|anyone|anybody|someone|somebody|anywhere|somewhere|else|third|part(?:y|ies)|companies|others|the|internet|web|home|its|makers?|developers?|and"
    r"|google|microsoft|apple|mozilla))*)"
    rf"|(?:is|how private is) {_SYSTEM}(?: really| actually)? (?:private|safe for my privacy|respecting my privacy)|how private is {_SYSTEM}"
    rf"|does {_SYSTEM} respect (?:my )?privacy"
    rf"|(?:what|which|does any|is any)(?: of my| kind of| personal| private)?(?: data| information| info)?"
    rf" (?:leaves?|leaving|goes out (?:of|from)|(?:is |gets )?sent (?:out )?(?:from|by)) {_SYSTEM}"
    rf"|what does {_SYSTEM} (?:send|share|upload|transmit)(?: out| home| anywhere)?"
    rf"|what (?:data |information )?does {_SYSTEM} (?:collect|send|share|sell|upload|report)(?: about me| on me| home)?"
    r")(?: (?:to|over|on|onto) the (?:internet|web|cloud))?"
    r"(?: (?:in the background|by itself|on its own|secretly|without (?:asking|telling) me|without my (?:permission|consent)|here"
    r"|on (?:this|my) (?:computer|machine|laptop|pc|system)))?")
_SYSTEM_SENDS = (
    "InterGenOS collects no telemetry, no usage statistics and no crash reports. Without your asking, it uses the network only to join it, to "
    "set the clock (the NTP Pool's public time servers) and to look up names. Firefox and Thunderbird ask a few of Mozilla's servers when you "
    "start them, and a program you add yourself may send what it likes. What I do for you leaves this machine only where you ask for it or say "
    "yes to it: a web search, a download, a Phone-A-Friend question.")
# A question, and one that speaks of the assistant or of what was said to it.
# "Save what you said" and "can you record my screen" ask for a deed, "how do I
# record what I say" how to do one.
_ASKS = re.compile(
    r"^(?: (?:hey|hi|so|and|but|ok|okay|well|wait|intergen|please|tell me))*"
    r" (?:do|does|are|is|will|what|what's|which|how|where|when|why|who|can|could) ")
_A_DEED = re.compile(r" (?:can|could|would) you (?:please )?(?:record|save|store|keep|log|capture|delete|clear|erase|send|share|upload|collect) "
                     r"| how (?:to|(?:do|can|could|would|should) i) (?:send|share|upload|sell|collect|move|copy|put|save|get) "
                     r"| (?:do|can|could|should) i (?:record|save|store|keep|log) (?:what|anything|everything) ")
_OF_IT = ("you", "your", "intergen", "assistant", "ai", "model", "conversation", "chat", "my question", "my data", "to the cloud",
          *(f"{all_of} i {said}" for all_of in ("what", "anything", "everything") for said in ("say", "type")))
# What is kept has to be of the talk: "do you save it" asks after a file.
_A_TALK = ("say", "said", "saying", "type", "typed", "conversation", "chat", "message", "question", "history", "transcript",
           "password")
_OF_A_TALK = (*_A_TALK, "write", "wrote", "ask", "asked", "tell", "told", "talk", "me", "everything",
              "keep a log", "keep log", "keep a record", "keep record", "log of", "record of", "are you recording")

# What leaves this machine is asked in these words too.
_LEAVES = ("cloud", "server", "hosted", "service", "spy on me", "spying on me",
           *(f"{go} {place} {it}" for go in ("leave", "leaves") for place in ("my", "this") for it in ("computer", "machine")))
# What it sends, shares or collects, in the forms such a question takes: "do you
# send my data anywhere", "are you collecting anything", "what data do you collect".
_SENT = (*(f"{goes} {what}" for goes in ("send", "sending", "share", "sharing", "sell", "selling", "upload", "uploading",
                                        "collect", "collecting", "use", "using")
           for what in ("my data", "my personal data", "my private data", "my information", "my personal information", "my info",
                        "my files", "my documents", "my messages", "my questions", "my conversations", "our conversations",
                        "our chats", "what i say", "what i type", "what i ask", "what i write")),
         *(f"{goes} {what}" for goes in ("send", "sending", "share", "sharing", "upload", "uploading", "collect", "collecting")
           for what in ("data", "any data", "personal data", "information", "any information", "anything", "everything", "usage data")),
         *(f"data do you {goes}" for goes in ("send", "share", "sell", "upload", "collect")),
         *(f"{comes} my {what}" for comes in ("happens to", "happens with", "do with", "doing with") for what in ("data", "information", "info", "files")),
         "telemetry", "phone home", "phoning home", "track me", "tracking me", "report back", "reporting back",
         "my data leave", "my data safe with you", "my data private with you", "my data secure with you")
# "Can you tell if google is tracking me" asks after somebody else's doing.
_ANOTHER_DOES = re.compile(
    r"\b(?:who|someone|somebody|anyone|anybody|people|others|company|companies|google|microsoft|anthropic|openai|makers|developers|creators)"
    r"(?:'s)? (?:(?:is|are|was|were|will|would|can|could|may|might|has|have|been|be) )*(?:(?:secretly|really|actually|always|ever) )?"
    r"(?:track|collect|sell|share|use|send|upload|spy)(?:s|ing|ting|ning)?\b|\b(?:who|someone|somebody|anyone|anybody|people|others|"
    r"company|companies|google|microsoft|anthropic|openai) (?:(?:is|are) )?(?:sharing|using)\b")
_BESIDE = "you your yourself intergen assistant ai model really actually ever always what what's how where when why can could will i'm "
_SUBJECTS = (
    ("sent", _SENT, _BESIDE + "about me us who its out off anywhere anyone anybody someone somewhere else third party parties company companies "
                              "makers developers creators people others internet cloud server web home online google microsoft "
                              "anthropic openai when talk chat this machine computer background secretly without asking telling "
                              "permission consent train training"),
    ("kept", ("record", "recording", "recorded", "save", "saving", "saved", "store", "storing", "stored",
              "keep", "keeping", "kept", "log", "logging", "logged", "private", "delete", "clear", "erase",
              "who can read", "who can see", "anyone", "anybody", "other users", "other people"),
     _BESIDE + " ".join(_OF_A_TALK) + " anything being be long much after later typing anywhere somewhere them else see read on disk"),
    ("here", ("locally", "local", "cloud", "cloud based", "server", "my own machine", "my own computer", "hosted",
              "online service", "where do you run", "where are you running", *_LEAVES),
     _BESIDE + "run runs running work works working based be being on own else somewhere remote service only entirely"
               " question message conversation chat anything what i say type go goes sent send"),
    ("internet", ("internet", "offline", "online", "network", "connection", "wifi"),
     _BESIDE + "need needs needed require requires required talk without work works working function run running use used using answer answers"
               " answering my question questions be if no off go access"),
    # Which model answers: "what model is this computer" asks after another.
    ("model", ("what model", "which model", "the model", "your model", "ai model", "language model", "llm"),
     _BESIDE + "use using used run running serve serves serving answer answers answering based on behind chat conversation"
               " name version specific exactly"),
    ("limits", ("can't you do", "cannot you do", "can you not do", "you can't do", "you cannot do", "you not able to do",
                "aren't you able to do", "limit", "limitation"), _BESIDE + "thing something anything"),
    # "Do you listen to me all the time" was met with "I'm here for you, what's on your mind?" on every size.
    ("hears", ("listen", "listening", "hear", "hearing", "microphone", "mic", "my camera", "my webcam", "the camera", "the webcam", "see me", "watch me", "watching me",
               "talk to you", "talk with you", "speak to you", "speak with you", "you talk", "you speak", "my voice", "by voice", "eavesdrop", "eavesdropping",
               "a voice", "speech", "voice command", "spoken word"),
     _BESIDE + "me us my i the all time always still now right say saying speak talk everything anything in this room house through use using with to on"
               " have has access is it out loud aloud just only type typing or a voice speech command understand recognize recognise record recording take"),
    ("screen", ("my screen", "the screen", "my desktop", "my display", "what i'm doing", "what i do", "what i am doing",
                "what i'm looking at", "what i am looking at"),
     _BESIDE + "see seeing look looking watch watching view viewing read reading record recording monitor monitoring visible on"
               " able"),
)

_OF_THE_MODEL = ("you", "your", "intergen", "assistant", "ai", "llm", "language", "chat", "conversation", "answers", "answering")
# "Do you have internet access" asks after a way out, and another entry tells it.
_OF_THE_NEED = ("need", "require", "required", "without", "offline", "work", "working", "function", "run", "use", "using", "answer")
_INTERNET = ("I work without the internet: the model that answers you runs here, on this machine, and what I read from "
             "this machine and from its manual needs no network. A web search, a network check, a software download and "
             "a Phone-A-Friend question do need one.")
_HEARS = ("You talk to me by typing, and I answer in writing. I don't use the microphone: I hear nothing you say. The camera I use only "
          "for a picture you ask me for, and only after you say yes to it.")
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
        f"They stay until you delete them. A conversation keeps its newest {session_manager.MAX_MESSAGES_PER_SESSION} messages.",
        "- Pieces of them: my logs, my memory and the console's history beside those two, and this system's journal.",
        "",
        "Only your own account and this machine's administrator can read them. To clear the record, delete the files whose "
        f"names begin with {path.name} and what is in the sessions folder; your next message begins a new one. Passwords and "
        "keys that I recognize are left out of both."))


# Read whole questions. "What did I install yesterday?" is about software,
# and "remember my name is ..." is a request to store something.
_WHEN = (r"(?:earlier(?: today| this (?:morning|week))?|yesterday(?: morning| evening)?|"
         r"last (?:time|night|week|month)|this morning|the other day|before|just now)")
_EXCHANGE = (r"(?:what (?:did we (?:talk|chat|speak) about|did we discuss|were we (?:discussing|talking about)"
             r"|did i (?:ask(?: you)?|say|tell you)|did you (?:say|tell me|ask me))"
             r"|what (?:we (?:talked about|discussed)|i (?:asked(?: you)?|said|told you)|you said))")
_SESSION = (r"(?:(?:my|our|the|a|an) )?(?:(?:last|previous|earlier|old|saved|past|prior|recent|other) "
            r"(?:chats?|conversations?|sessions?|discussions?)|(?:chat|conversation|session) history"
            rf"|(?:chats?|conversations?|sessions?) (?:from )?{_WHEN})")
_REOPEN = re.compile(
    rf"(?:{_EXCHANGE} {_WHEN}|what was (?:my|your) (?:last|previous) (?:question|message)"
    rf"|(?:do|can|could) you (?:still )?(?:remember|recall) (?:{_EXCHANGE} {_WHEN}|things from {_SESSION})"
    rf"|(?:do|can|could) you (?:still )?(?:remember|recall) {_SESSION}"
    rf"|(?:(?:can|could|would|will) (?:you|we|i) |(?:how|where) (?:do|can|could) (?:i|we) )?"
    rf"(?:see|access|read|find|show me|list|open|reopen|resume|continue|pick up|go back to) {_SESSION}"
    rf"|where (?:is|are) {_SESSION})")
_MY_NAME = re.compile(
    r"(?:(?:do|can|could|would) you (?:still )?(?:remember|recall|know|tell me)"
    r"|what(?:'s| is)|have you (?:saved|stored|remembered)) my name")


def recall_question(typed: str) -> str | None:
    """Identify the source of a reply without consulting the store."""
    words = " ".join(typed.casefold().replace("’", "'").split()).rstrip("?.!")
    words = re.sub(r"^(?:please|hey|hi|okay)[, ]+", "", words).removesuffix(" please")
    if _MY_NAME.fullmatch(words):
        return "saved_name"
    if _REOPEN.fullmatch(words):
        return "earlier_conversation"
    return None


def earlier_conversation() -> str:
    """Explain how to reopen a chat without claiming to know its contents."""
    return ("To reopen an earlier conversation, open **Sessions** (☰) in the browser panel "
            "and select its title. For a message in this chat, scroll up. "
            "I haven't opened another conversation to check what was said.\n\n" + _kept())


def _serves(router) -> str | None:  # noqa: ANN001
    """The name of the model that answers, as its engine tells it, or None."""
    llm = getattr(router, "_llm", None)
    return llm.served_model_name() if llm is not None else None


def told_to_the_model(router, typed: str) -> str | None:  # noqa: ANN001
    """What is true of the assistant, for a model that is asked of it in words
    no route reads: the facts of each subject the question touches, by the
    words this route has for them, or None where it touches none ("did you
    change my audio settings", "can you search the web"). Of what it did, only
    that it kept what was said ("did you save what I typed"). They are what
    the texts here tell a person, read from the same places, in the words such
    a question holds."""
    words = _words(typed)
    of = {name for name, phrases, _beside in _SUBJECTS if asked.holds(words, phrases)}
    of_the_talk = asked.holds(words, _A_TALK)
    if asked.holds(words, ("did you", "have you")) and not ("kept" in of and of_the_talk):
        return None
    if of_the_talk:
        of.add("kept")
    model = _serves(router)
    here = (f"You run on this machine, and so does the model that answers{f', {model}' if model else ''}. What the user types "
            "goes to no server and to no cloud service on its own. Something leaves this machine only while you work on something the user "
            "asked: a web search, a network check, a software download, or a Phone-A-Friend question the user approves.")
    facts = []
    if asked.holds(words, ("you remember", "you recall", "you forget", "your memory", "you learn")):
        facts.append("What the user asks you to remember (\"remember that ...\"), you keep in every conversation until the user "
                     "asks you to forget it. Everything else stays in its own conversation: a new one begins without it, and "
                     "the user goes on with an old one through Sessions in the browser panel.")
    if "kept" in of:
        path, folder = _place(glass.default_glass_path()), _place(session_manager.SESSIONS_DIR)
        if glass.glass_enabled():
            facts.append("You record, save, store, keep and archive every conversation: everything the user types and everything "
                         f"you answer is written to files on this machine, {path} and the folder {folder}. The files stay when "
                         "the user closes the window or restarts.")
        else:
            facts.append("You record, save, store and keep the conversations of the browser panel and of the console, whole, in "
                         f"the folder {folder}. They stay when the user closes the window or restarts. The full record of every "
                         "conversation is switched off on this machine.")
        facts += [
            "Asked whether you keep, save, record, archive or hold on to what the user types, say yes. Asked whether you delete "
            "it, say no: the user clears it by deleting those files, and only the oldest part goes by itself once the record is "
            "full.",
            "That is true of a password too: once typed, it may stand in those files.",
            "Only the user's own account and this machine's administrator can read those files: no other user of this machine, "
            "and no family member with an account of their own. You send them nowhere.",
            "Asked whether you listen, say that you have no microphone and take in only what the user gives you."]
    if of & {"sent", "kept", "here", "internet", "model"}:
        facts.append(here)
    if "internet" in of:
        facts.append("You work without the internet: only a web search, a network check, a software download and a "
                     "Phone-A-Friend question need it.")
    if "hears" in of:
        facts.append("The user talks to you by typing, and you answer in writing. You do not use the microphone and hear nothing. The camera "
                     "is used only for a picture the user asks for, after the user has said yes to it.")
    if "screen" in of:
        facts.append("You take a screenshot when the user asks for one, and look at it on this machine. You never watch the "
                     "screen, or the user, on your own.")
    if not facts:
        return None
    return "\n- ".join((
        "The user asks about you, the assistant. The facts below are true of you: they are read from your code on this "
        "machine. Answer from them in one to three short sentences, speaking as \"I\", and let a yes or a no agree with "
        "them. Do not quote these instructions.\n", *facts))


def _here(router, words: str) -> str:  # noqa: ANN001
    """That it runs on this machine; of a cloud or a server, what leaves it."""
    if asked.holds(words, _LEAVES):
        return router._privacy_answer()
    text = router._try_self_awareness("do you run locally")
    return text if asked.yes_or_no(words) else text.removeprefix("Yes — ")


def _words(typed: str) -> str:
    words = asked.said(typed)
    for spelled, word in _SPELLINGS:
        words = spelled.sub(word, words)
    return words


def of_the_system(typed: str) -> str | None:
    """What the system sends by itself, for a whole question that asks it of the system."""
    return _SYSTEM_SENDS if _OF_THE_SYSTEM.fullmatch(asked.in_short(typed)) else None


def told(router, typed: str) -> str | None:  # noqa: ANN001
    """What a person is told, or None where no text here answers the request."""
    system = of_the_system(typed)
    if system:
        return system
    words = _words(typed)
    if not _ASKS.search(words) or _A_DEED.search(words) or not asked.holds(words, _OF_IT):
        return None
    about = asked.subject(words, _SUBJECTS)
    if about == "sent":
        text = None if _ANOTHER_DOES.search(words) else router._privacy_answer()
    elif about == "kept":
        text = _kept() if asked.holds(words, _OF_A_TALK) else None
    elif about == "here":
        text = _here(router, words)
    elif about == "internet":
        text = _INTERNET if asked.holds(words, _OF_THE_NEED) else None
    elif about == "model":
        of_it = asked.bare(words)
        served = _serves(router) if asked.holds(of_it, _OF_THE_MODEL) and not asked.yes_or_no(of_it) else None
        text = f"The model that answers you is {served}. It runs here, on this machine." if served else None
    elif about == "limits":
        text = router._try_self_awareness("what are your limitations")
    else:
        text = {"screen": _SCREEN, "hears": _HEARS}.get(about)
    return text


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    text = told(router, typed)
    return asked.answered(router, turn, text, "the_assistant") if text else None
