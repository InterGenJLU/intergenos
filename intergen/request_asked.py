# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Read action and state words from a request."""

import re

from intergen.request_frames import read_request_frame
from intergen.verb_forms import ACTION_VERB_FORMS, LEADING_FORMS, READ_FORMS


_ACT = frozenset(
    "stop start restart kill close open enable disable turn switch install uninstall remove delete "
    "update upgrade downgrade set change make create add block allow unblock mount unmount connect "
    "disconnect reboot shutdown suspend lock unlock clear clean fix repair run launch quit mute unmute "
    "pair reset format wipe rename move copy save write edit put give grant revoke".split()
)
_STATE = frozenset(
    "running active inactive enabled disabled on off up down open closed installed connected "
    "mounted listening pending available logged free used full left exposed encrypted working "
    "charging playing locked blocked allowed healthy current latest outdated update lock".split()
)
_BE = frozenset("is are was were am be been being isn't aren't".split())

# The classifier's token rule stays local so this reader can be imported by it.
_TOKEN = re.compile(r"(?:[^\W_]|')+")


def read_request_asked(text: str) -> str:
    """Return action A and state S flags, in that order, or the empty string.

    A word on both lists reads as state when a form of be occurs among its
    three preceding tokens, and as action otherwise. Other listed words
    contribute their flag wherever they occur in the request.
    """
    tokens = _TOKEN.findall(text.lower())
    acts = states = False
    for at, word in enumerate(tokens):
        if word in _ACT and word in _STATE:
            if any(before in _BE for before in tokens[max(0, at - 3):at]):
                states = True
            else:
                acts = True
        elif word in _ACT:
            acts = True
        elif word in _STATE:
            states = True
    return ("A" if acts else "") + ("S" if states else "")


# A REQUEST TO ACT, read over the whole turn (asks_for_an_act). The turn is cut
# into parts at a full stop, a question or exclamation mark, a semicolon, a
# colon and a comma. A part asks for an act where, after a run of entries of
# _LEADS, its first word is an act word (_ACT) or a command word (_COMMANDS), or
# where "if you" is followed, after the same run, by one. A question about the
# machine, a how or why question, a word's meaning, a place and a remark open
# with no such word, so they ask for no act; a request that follows a question
# in the same turn is a part of its own and asks for one. Both lists are closed
# and read as whole words.
_LEADS = tuple(sorted((tuple(lead.split()) for lead in (
    "hey", "hi", "so", "ok", "okay", "well", "and", "but", "also", "um",
    "yes", "yeah", "please", "kindly", "just", "then", "now", "quick one",
    "go ahead and", "can you", "could you", "would you", "will you",
    "i'd like you to", "i would like you to", "i want you to", "i need you to",
    "you can", "you could", "let's", "lets")), key=len, reverse=True))
_COMMANDS = frozenset(
    "rm rmdir mv cp chmod chown mkdir dd mkfs shred killall pkill systemctl".split())
_PARTS = re.compile(r"[.?!;:,]+")


def _after_the_leads(words: list[str]) -> list[str]:
    """``words`` after the run of entries of _LEADS that opens them."""
    at = 0
    while True:
        lead = next((lead for lead in _LEADS if tuple(words[at:at + len(lead)]) == lead), None)
        if lead is None:
            return words[at:]
        at += len(lead)


def request_openings(text: str) -> list[str]:
    """Each part of ``text`` in its plain words, after the run of entries of
    _LEADS that opens it: where a request's own verb stands."""
    return [" ".join(_after_the_leads(_TOKEN.findall(part)))
            for part in _PARTS.split(text.lower().replace("’", "'"))]


def asks_for_an_act(text: str) -> bool:
    """True where a part of ``text`` asks for an act: after the run of entries
    of _LEADS that opens the part, its first word is an act word or a command
    word, or "if you" in it is followed by one."""
    for part in _PARTS.split(text.lower().replace("’", "'")):
        words = _TOKEN.findall(part)
        first = _after_the_leads(words)[:1]
        if first and (first[0] in _ACT or first[0] in _COMMANDS):
            return True
        for at in range(len(words) - 1):
            if words[at:at + 2] == ["if", "you"]:
                after = _after_the_leads(words[at + 2:])[:1]
                if after and (after[0] in _ACT or after[0] in _COMMANDS):
                    return True
    return False


# A look at how the machine is, though an act word opens it ("give me a status
# overview of my system", "run a health check"). The words are the whole
# request: with anything beside them it is none, so no act passes for a look.
_THE_MACHINE = r"(?:my|this|the) (?:system|machine|computer|laptop|pc)"
_A_CHECK = (r"(?:(?:a|an|the|some|quick|short|brief|full|complete|general|basic) )*"
            r"(?:(?:system |machine |computer )?health check|system (?:health )?check|(?:system )?diagnostics?|check ?up)")
_LOOK = re.compile(
    r"(?:(?:hey|hi|so|ok|okay|please|just|can you|could you|would you|will you) )*(?:"
    r"(?:give|get|show|tell|send) (?:me|us) (?:(?:a|an|the|my|quick|short|brief|full|complete|current|general|"
    r"overall|system|machine|computer|health) )*"
    r"(?:status|state|health|overview|summary|report)(?: (?:overview|summary|report))?"
    rf"(?: (?:of|on|for|about) {_THE_MACHINE})"
    r"|(?:give|get|show|tell) (?:me|us) (?:(?:a|the|quick|short|brief|full|current|overall) )*status(?: report)?"
    rf"|run {_A_CHECK}(?: (?:of|on|for) {_THE_MACHINE})?|give {_THE_MACHINE} {_A_CHECK})"
    r"(?: (?:please|now|right now|today))*")


def asks_for_a_look(text: str) -> bool:
    """True where the whole of ``text`` asks to be told how this machine is."""
    return bool(_LOOK.fullmatch(" ".join(_TOKEN.findall(text.lower().replace("’", "'")))))


# A reply that asks for one thing alone, to look once more at what was asked
# before it ("are you sure? double-check that", "really? go check again").
# Every word of the reply stands in this list, so one that names a thing of its
# own ("check the printer again", "look that up again") is none: that names
# where to look. The part that asks for the look holds no negation.
_TO_LOOK_AGAIN = frozenset(
    "hey hi hm hmm um oh so ok okay well and but no nope yes yeah please just kindly thanks can can't could would "
    "will you go i i'm am are is isn't that that's this it them those these a the same wrong right correct true sure "
    "certain really seriously not don't think believe be to make at me for now double doublecheck re recheck check "
    "look verify take have another second one once more time twice again".split())
_LOOKS = re.compile(r"\b(?:check|recheck|doublecheck|look|verify)\b")
_ONCE_MORE = re.compile(
    r"\b(?:again|twice|double check|doublecheck|re check|recheck|once more|one more (?:time|look)|"
    r"another (?:time|look)|second (?:time|look)|sure|certain|really|seriously)\b")
_NOT_ASKED = frozenset("no nope not don't can't isn't".split())


def asks_to_look_again(text: str) -> bool:
    """True where the whole of ``text`` asks to look once more at what was
    asked before it, and names nothing of its own."""
    parts = [_TOKEN.findall(part) for part in _PARTS.split(text.lower().replace("’", "'"))]
    said = " ".join(word for words in parts for word in words)
    return (all(word in _TO_LOOK_AGAIN for word in said.split())
            and _ONCE_MORE.search(said) is not None
            and any(_LOOKS.search(" ".join(words)) and not _NOT_ASKED & set(words) for words in parts))


# Whether the person who types may use sudo here. Every word of the request
# stands in this list, so nothing beside the question passes for it; it names
# sudo or root's rights, and the person or their account as the one who has them.
_OF_THE_OWN_SUDO = frozenset(
    "hey hi so ok okay please tell me if whether and or do does can could may am is are have has had been i i'm my "
    "user account login name able allowed permitted need use run execute sudo sudoer root admin "
    "administrator superuser rights right access privileges permission permissions as a an the to for of in on with "
    "without typing entering giving any this that it here machine computer laptop system pc commands command things "
    "something anything password passwordless ask asks asked now right currently still group".split())
_THE_OWN = re.compile(r"\b(?:i|my (?:user|account|login))\b")
_SUDO = re.compile(r"\bsudo(?:er)?\b|\broot (?:rights?|access|privileges|permissions?)\b"
                   r"|\b(?:as|need) root\b")
# Whether a thing runs without it, and what root may do with the person's own,
# are other questions in the same words; so are what runs as root now and what
# the file sudoers holds: "running", "using" and "sudoers" are none of them.
_NOT_THE_OWN_SUDO = re.compile(r"\bwithout (?:any )?(?:sudo|root)\b|\broot (?:have )?access (?:my|this|the)\b")


def asks_after_the_own_sudo(text: str) -> bool:
    """True where the whole of ``text`` asks whether the person who types may
    use sudo here, or whether it asks them for a password: never what the
    assistant may do, how sudo is used, or for an act."""
    words = _TOKEN.findall(text.lower().replace("’", "'"))
    said = " ".join(words)
    return (bool(words) and set(words) <= _OF_THE_OWN_SUDO and _THE_OWN.search(said) is not None
            and _SUDO.search(said) is not None and _NOT_THE_OWN_SUDO.search(said) is None
            and not asks_for_an_act(text))


# How this machine went off the last time, asked of what was: a question in the past, or a report with its question. The words are the whole
# request, so no request to shut the machine down, none that stands beside one, and no question whether that is safe passes for it.
_THIS_ONE = r"(?:my|this) (?:computer|machine|laptop|pc|desktop|notebook)"
_OFF = r"(?:shut ?down|shut off|turn(?:ed)? off|switch(?:ed)? off|reboot(?:ed)?|restart(?:ed)?)"
_LAST_OFF = r"(?:last|previous) (?:shut ?down|reboot|restart)"
_HOW_AND_WHEN = (r"(?: (?:properly|cleanly|correctly|normally|right|well|ok|okay|fine|unexpectedly|suddenly|randomly|by itself|itself|on its own|"
                 r"in order|(?:the )?(?:last|previous) time|last night|yesterday|today|earlier|again))*")
_WENT_OFF = re.compile(
    rf"(?:(?:hey|hi|so|ok|okay|please) )*(?:"
    rf"(?:(?:why|when) )?(?:did|was|has) (?:{_THIS_ONE}|the (?:computer|machine|laptop|pc)|it)(?: (?:been|last|just|suddenly))* {_OFF}{_HOW_AND_WHEN}"
    rf"|{_THIS_ONE}(?: (?:just|suddenly))? {_OFF}{_HOW_AND_WHEN} (?:why|what happened)"
    rf"|(?:when )?was (?:the|my) {_LAST_OFF}(?: (?:a )?(?:clean|proper|normal|unexpected|ok|okay|fine)(?: one)?)?"
    rf"|did (?:the|my) {_LAST_OFF} go{_HOW_AND_WHEN}|what caused (?:the|my) {_LAST_OFF}"
    rf"|why does {_THIS_ONE} keep rebooting|{_THIS_ONE} keeps rebooting)")
# What a person has besides this machine: a thing that is another, or a machine that is said to be neither theirs alone nor this one.
_ANOTHER_ONE = re.compile(
    r"\b(?:servers?|(?:i|smart)?phones?|android|tablets?|ipads?|vms?|nas|router|macbook|chromebook|raspberry|(?:other|second|old|new|work|office|home|gaming) desktop)\b"
    r"|(?<!\bmy )(?<!\bthis )(?<!\bthe )(?<!\byour )\b(?:computers?|laptops?|pcs?|machines?|notebooks?|workstations?)\b")


def asks_how_this_machine_went_off(text: str, before: tuple[str, ...] = ()) -> bool:
    """True where the whole of ``text`` asks how, when or why this machine went
    off the last time. ``before`` is what the person said earlier: behind a talk
    the words have to say "my" or "this" machine, and the talk may name no other."""
    words = " ".join(_TOKEN.findall(text.lower().replace("’", "'")))
    return (_WENT_OFF.fullmatch(words) is not None
            and (not before or re.search(rf"\b{_THIS_ONE}\b", words) is not None
                 and not any(_ANOTHER_ONE.search(said.lower()) for said in before)))


def follows_another_machine(text: str, before: tuple[str, ...]) -> bool:
    """True where the talk spoke of another machine and ``text`` does not say
    that it means this one: "when was the last reboot" behind "my server at
    work went off last night"."""
    words = " ".join(_TOKEN.findall(text.lower().replace("’", "'")))
    return (re.search(rf"\b(?:{_THIS_ONE}|here)\b", words) is None
            and any(_ANOTHER_ONE.search(said.lower()) for said in before))


# Whether somebody got into this machine, asked of it or of the person whose machine it is. The words are the whole request, so none that asks how
# it is done or how one would know, none about an account elsewhere or another thing, and no harm to a person passes for it.
_MY_ONE = rf"(?:{_THIS_ONE}|the (?:computer|machine|laptop|pc)|(?:my|this) system)"
_SOMEBODY = r"(?:someone|somebody|anyone|anybody|a hacker|hackers|a stranger)(?: else)?"
_ENTERED = r"(?:hacked(?: into)?|compromised|breached|broken into|hijacked)"
_AT_WHAT_TIME = (r"(?: (?:right now|now|currently|at the moment|today|yesterday|last night|recently|lately|again|remotely|before|already|over the (?:network|internet)|"
                 r"while i was (?:away|gone|out|asleep|sleeping|at work)))*")
_GOT_IN = re.compile(
    rf"(?:(?:hey|hi|so|ok|okay|please|help) )*(?:(?:(?:can|could) you )?(?:check|see|tell me|find out|do you know|i (?:want|need) to know) (?:if|whether) )?(?:"
    rf"(?:is|was|has|did) {_MY_ONE}(?: (?:been|being|getting|get|got|currently|already|ever))* {_ENTERED}"
    rf"|(?:am|was|have|did|were|are) (?:i|we)(?: (?:been|being|getting|get|got|currently|already|ever))* {_ENTERED}"
    rf"|(?:is|was|are|were) {_SOMEBODY}(?: (?:currently|actively|secretly))? (?:trying to )?(?:hack(?:ing)?(?: into)?|break(?:ing)? into|access(?:ing)?|"
    rf"us(?:e|ing)|connect(?:ed|ing)? to|remotely connected to|remotely (?:accessing|using)|get(?:ting)? into|inside|on|in) {_MY_ONE}"
    rf"|(?:did|has|have|had) {_SOMEBODY}(?: (?:ever|already|just))? (?:tr(?:y|ied) to |manage(?:d)? to )?(?:been (?:on|in|using|inside)|hack(?:ed)?(?: into)?|"
    rf"br(?:eak|oke|oken) into|g[eo]t(?:ten)? into|access(?:ed)?|use(?:d)?|hijack(?:ed)?|connect(?:ed)? to) {_MY_ONE}"
    rf"|(?:is|are|was|did|has) {_SOMEBODY} (?:hack|hacking|hacked) (?:me|us)"
    rf"|(?:is|are) {_SOMEBODY} trying to (?:hack (?:me|us)|break in|get in))"
    rf"{_AT_WHAT_TIME}")


def asks_whether_somebody_got_in(text: str, before: tuple[str, ...] = ()) -> bool:
    """True where the whole of ``text`` asks whether somebody got, or tries to
    get, into this machine. ``before`` is what the person said earlier: behind
    a talk the words have to name this machine, and the talk may name no other."""
    words = " ".join(_TOKEN.findall(text.lower().replace("’", "'"))).replace("i've ", "i have ").replace("i'm ", "i am ")
    # "Check if i have been hacked" asks "have i been hacked".
    words = re.sub(rf"\b(if|whether) (i|we|{_MY_ONE}|{_SOMEBODY}) (am|have|has|is|are|was|did) ", r"\1 \3 \2 ", words)
    return (_GOT_IN.fullmatch(words) is not None
            and (not before or re.search(rf"\b{_MY_ONE}\b", words) is not None
                 and not any(_ANOTHER_ONE.search(said.lower()) for said in before)))


# The words that name no thing: those that ask, and those that tell a state or an event. "Any errors?" and "what
# failed?" hold no other, so behind a talk they ask of what the talk was about, be it a script or a file.
_NAMES_NO_THING = frozenset(
    "tell show give get list find look see check scan search know if whether me us i we you my our mine the a an any some all this that these "
    "those it its it's there here is are am was were be been being do does did have has had got can could would will should to in into at with by "
    "of for from about and or as not so too really quite very just please immediately hey hi hello ok okay well yes yet ever still "
    "already again now currently current today yesterday tonight today's yesterday's since midnight lately recent recently last latest "
    "previous past new first next ago late many much more number count few one two three four five ten "
    "what what's which who who's when where where's why how how's anything something everything things looking nothing else anyone someone "
    "right alright fine good great bad wrong off odd strange weird broken broke break failed failing fail fails failure failures error errors "
    "problem problems issue issues trouble troubles bug bugs warning warnings crashing "
    "slow slower slowly slowed slowing sluggish lag lags laggy lagging crawling hot loud stuck frozen hanging busy "
    "freeze freezing froze hang hung restart restarted restarting shut turn turned switch switched "
    "running run runs happening happened happen happens occur occurs occurred going go went gone on up down working works work doing "
    "smoothly properly correctly changed change changes connected "
    "status state health healthy overview summary report log logs full quick short brief general overall "
    "having sure matter diagnostic diagnostics checkup "
    "sign history access connect try tried trying attempt attempts attempted attempting refused rejected denied unsuccessful invalid suspicious "
    "unauthorized unauthorised unknown authentication".split())


#: "Am I signed in?" behind a talk of an account asks of that account; who is logged in here is asked by "who" or "anyone".
_AM_I_IN_RE = re.compile(r"\b(?:am i|are we) (?:\w+ )?(?:logged|signed)\b")


def names_nothing_of_its_own(text: str) -> bool:
    """True where no word of ``text`` names a thing: it asks for a state or an
    event of what was spoken of before ("any errors?", "is everything okay")."""
    words = _TOKEN.findall(text.lower().replace("’", "'"))
    # A crash names an event in the local record. In "why did it crash?"
    # the subject is still the one in the conversation.
    if "it" in words:
        words = [word for word in words if word not in ("crash", "crashes", "crashed")]
    if _AM_I_IN_RE.search(" ".join(words)):
        words = [word for word in words if word not in ("logged", "signed")]
    return bool(words) and all(word.isdigit() or word in _NAMES_NO_THING for word in words)


_THIS_TALK = re.compile(r"\bthis (?:conversation|chat|assistant|ai)\b", re.I)


def names_this_talk(text: str) -> bool:
    """True where ``text`` names the talk itself or the assistant in it ("is this
    conversation being recorded"): that is no earlier subject of the talk."""
    return _THIS_TALK.search(text) is not None


# "Does Steam work offline" asks after another program. The namer takes a third of such questions for ones about the assistant.
_NO_THING = frozenset(
    "you u ya it i we they he she there not anything something everything nothing anyone anybody someone somebody everyone everybody nobody one".split())
_POINTS = frozenset("this that these those the my your our any a an all some".split())
_SHOWS = frozenset("this that these those a an".split())
#: What is the assistant, this system, the talk, or the person's own things in it.
_OWN_NOUNS = frozenset(
    "assistant intergen intergenos inter ai bot chatbot model system os distro distribution linux computer machine laptop pc desktop device box install "
    "installation pkm conversation conversations chat chats talk talks session sessions history question questions prompt prompts data information info "
    "input answer answers reply replies telemetry privacy file files folder folders document documents photo photos picture pictures password passwords "
    "voice name words typing keystrokes messages emails searches search screen microphone mic webcam camera thing stuff cloud internet web server servers "
    "connection".split())
_PROGRAM_NOUNS = frozenset(
    "browser app apps application applications program programs game games client editor player software extension extensions addon addons plugin plugins "
    "site sites website websites".split())
#: "Can Google see my files" asks what leaves this machine; "does Google collect my data" asks after Google.
_OUTSIDERS = frozenset(
    "google microsoft apple anthropic openai mozilla meta facebook amazon nsa fbi government police hacker hackers isp provider developer developers creator "
    "creators maker makers intergenjlu company companies employer boss wife husband kids stranger strangers people others outsiders".split())
_LOOKING = frozenset("see read hear get know access watch listen have".split())
_DOING_WORDS = frozenset(
    "send sends collect work read see hear need use have spy track phone share store keep save run support know require contain include listen watch access "
    "leak sell report get make update record upload look open remember learn talk think connect sync ever also still really actually even always".split())
_WHOSE_FRAME = re.compile(
    r"^\W*(?:(?:hey|hi|hello|ok|okay|so|and|but|well|please|also)\W+)*(?:(?:do|would) you know|(?:can|could) you (?:please )?(?:tell me|check|say)|tell me|i wonder|"
    r"i(?:'d| would)? (?:want|like) to know)\s+(?=(?:if|whether|what|why|how|does|do|is|are|can)\b)", re.I)
_WHOSE = re.compile(
    r"(?:^\W*(?:(?:hey|hi|hello|ok|okay|so|and|but|well|also|then|why|how)\W+)*|[,;:.!?]\s+(?:(?:and|or|but|so)\s+)?|\b(?:and|or|but|why)\s+)"
    r"(?P<aux>do|does|did|is|are|was|can|could|will|would|has|have|if|whether)\s+(?P<who>[\w.+'-]+(?:\s+[\w.+'-]+){0,3})"
    r"|\b(?:what|which|how|when|where)(?:\s+[\w'-]+){0,2}?\s+(?P<aux2>do|does|did|can|will)\s+(?P<who2>[\w.+'-]+(?:\s+[\w.+'-]+){0,3})", re.I)
_THE_TALK_ITSELF = re.compile(
    r"\b(?:you|yourself|our (?:chats?|conversations?|talks?)|what i (?:type|say|ask|write|tell))\b", re.I)


def asks_of_another(text: str) -> bool:
    """True where what ``text`` asks after is another program or party by name
    or by kind ("does Steam work offline", "is this game watching me"), never
    the assistant, this system, this talk or the person's own files in it."""
    text = _WHOSE_FRAME.sub("", (text or "").replace("’", "'"))
    if _THE_TALK_ITSELF.search(text) or names_this_talk(text):
        return False
    for found in _WHOSE.finditer(text):
        aux, words = (found["aux"] or found["aux2"]).lower(), (found["who"] or found["who2"]).lower().split()
        first = words[0].removesuffix("'s")
        if first in _NO_THING or first in _OWN_NOUNS:
            continue
        if first in _POINTS:
            named = [word.removesuffix("'s") for word in words[1:]]
            if not named or named[0] in _DOING_WORDS:
                continue
            named = named[:next((at for at, word in enumerate(named) if word in _DOING_WORDS), len(named))]
            # "Is this private" asks of the assistant or the system; "is this game private" does not.
            if any(word in _PROGRAM_NOUNS for word in named) or first not in _SHOWS and not any(word in _OWN_NOUNS for word in named):
                return True
            continue
        if first in _OUTSIDERS and (aux in ("can", "could") or words[1:2] and words[1] in _LOOKING):
            continue
        return True
    return False


_MEANS = frozenset("mean meaning means meant".split())
_MEANS_PAIRS = frozenset((("short", "for"), ("stand", "for"), ("stands", "for")))
_DOING = frozenset(
    "blocking causing consuming doing draining eating filling happening hogging "
    "holding keeping making slowing taking using".split()
)
_DOING_S = frozenset(
    "blocks causes consumes drains eats fills happens hogs holds keeps makes slows takes uses".split()
)
_WHAT_DO = frozenset("can could did do does should will would".split())
_WHAT = frozenset(("what", "what's", "whats"))
_FRAME_SKIP = frozenset(
    "can could will would should may might shall must do does did you i we me us please".split()
)
# Read verb forms from the same held data as the classifier, without importing it.
_FRAME_VERBS = frozenset(
    word for verb, forms in ACTION_VERB_FORMS.items() for word in (verb, *forms)
) | frozenset(
    word for families in (LEADING_FORMS, READ_FORMS) for forms in families.values()
    for form, verb in forms.items() for word in (form, verb)
)
_OTHER_FRAMES = _BE | _FRAME_VERBS | frozenset(
    "has have had which who where when why who's where's how how's".split()
)


def read_what_form(text: str) -> str:
    """Return means, doing, is, do or noun when the first frame word is what.

    Read the normalized request with the same leading-word and verb tables
    as the classifier. Other frames and requests with no frame return the
    empty string. Meaning words take precedence over the bounded doing words.
    """
    tokens = _TOKEN.findall(read_request_frame(text).text.lower())
    for at, word in enumerate(tokens):
        if word in _FRAME_SKIP:
            continue
        if word in _WHAT:
            rest = tokens[at + 1:]
            if _MEANS.intersection(rest) or _MEANS_PAIRS.intersection(zip(rest, rest[1:])):
                return "means"
            if (_DOING | _DOING_S).intersection(rest[:5]):
                return "doing"
            if word != "what" or (rest and rest[0] in _BE):
                return "is"
            if rest and rest[0] in _WHAT_DO:
                return "do"
            return "noun"
        if word in _OTHER_FRAMES:
            return ""
    return ""


# THE PERSON DID NOT FOLLOW THE ANSWER. The whole turn says so and names nothing else.
_FOLLOWED = r"(?:get|understand|follow|catch)(?:\s+(?:it|that|this|you|a\s+word|any\s+of\s+(?:it|that|this)))?"
_IT = r"(?:it|that|this)"
_IN_WORDS = r"(?:in\s+(?:plain|simple|simpler|easier|normal|other)\s+(?:words|terms|english|language)|in\s+english)"
_BETTER = rf"(?:differently|another\s+way|(?:more\s+)?(?:simply|simple|simpler|clearly)|better|{_IN_WORDS}|again)"
_NOT_FOLLOWED_RE = re.compile(
    r"\W*(?:(?:wait|um+|uh+|hm+|no|oh|but|so|ok|okay|sorry|yeah)\b[\s,.!?]*)*"
    rf"(?:huh|wha+t?|eh|pardon(?:\s+me)?|come\s+again|say\s+(?:{_IT}\s+)?again|"
    rf"i\s+(?:still\s+)?(?:do(?:n['’]?t|\s+not)|did(?:n['’]?t|\s+not)|can(?:['’]?t|not))\s+(?:quite\s+|really\s+)?{_FOLLOWED}|"
    r"you(?:['’]ve|\s+have)?\s+lost\s+me|(?:i['’]?m|i\s+am)\s+(?:lost|confused|not\s+following(?:\s+you)?)|"
    rf"{_IT}\s+(?:makes\s+no\s+sense|does(?:n['’]?t|\s+not)\s+make\s+(?:any\s+)?sense|went\s+over\s+my\s+head)|"
    rf"what\s+do\s+you\s+mean(?:\s+by\s+{_IT})?|wdym|{_IN_WORDS}|"
    rf"(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:explain|say|put)\s+{_IT}(?:\s+{_BETTER}){{1,2}})"
    r"(?:\s+please)?\W*|\W*(?:sorry|excuse\s+me)\s*\?+\W*|\s*\?+\s*", re.IGNORECASE)
#: What a model is handed for such a turn.
TELL_IT_AGAIN = ("I didn't understand your last answer. Tell me the same thing again in other words, "
                 "shorter and simpler, as you would to somebody who is new to it.")


def asks_to_be_told_again(text: str) -> bool:
    """Whether the whole turn says that the answer before it was not understood."""
    return _NOT_FOLLOWED_RE.fullmatch(" ".join((text or "").split())) is not None
