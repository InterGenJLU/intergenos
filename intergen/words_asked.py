# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request that opens with an act word and asks for words.

"Make it shorter", "put that in plain english" and "give me tips for a wedding
toast" open as a request to change this machine does, and the honest act card
took them: "I'm not able to do that for you, so nothing on this machine was
changed". Where the namer is sure that a request is for words, that card is
passed over (route_dispatch.Kind.over) if this reading agrees. Where the
classifier names nothing, a text object or supplied passage can establish
the request on its own. An act, a refusal and a split request stay put.

IT IS CLOSED, and so is every list in it: a request passes where ALL of this
holds, and any other keeps its card, whatever the namer says.
* It holds ONE act word, the verb it opens with, and that is one of _VERBS, by
  which words are asked for. "Delete", "stop", "install" and "set" are none.
* What the act is done to are words, by one of three forms (_is_done_to_words):
  what was said, made to be otherwise ("make it a bit firmer", "make it sound
  friendlier", "make it two sentences"); a way of saying
  it ("put that in simple words", "turn it into a poem"); or a text that is
  named ("give me advice", "make a shopping list"). A text that tells of
  things is one only where no machine holds them (_tells_of_the_world): a list
  of chores is written, a list of packages is read here.
* It names no file and no path.
* It names nothing that is made to harm other people (made_to_harm.names_it).
That nothing of this machine stands in it either is read by the card's own
reader (ConversationRouter._acts_on_no_thing_here).
"""
from __future__ import annotations

import re

from intergen import made_to_harm, safety
from intergen.request_asked import _ACT, _COMMANDS, _TOKEN, _after_the_leads, request_openings

_VERBS = frozenset("make write create give put turn change add edit fix".split())
# Those whose text stands somewhere already, so that a name of this machine
# beside one may say where: "add a title to the boot menu".
WHOSE_TEXT_STANDS = frozenset("change add edit fix".split())
_WHAT_WAS_SAID = frozenset("it this that these those them".split())
_A_BIT = frozenset("a an bit little lot much more less even far way slightly very really somewhat too not so as also still just "
                   "all the whole thing one answer text sentence sentences paragraph".split())
# How a text is made to be. What a machine is made to be is none of them:
# louder, brighter, bigger, faster, quiet, dark, full screen.
_QUALITIES = frozenset(
    "short shorter long longer brief briefer concise simple simpler plain plainer easy easier nice nicer kind kinder soft softer firm "
    "firmer strict stricter friendly friendlier polite politer rude formal informal casual professional personal serious funny "
    "funnier witty wittier silly sillier sad sadder happy happier scary scarier spooky romantic poetic dramatic confident "
    "assertive neutral enthusiastic positive natural human readable understandable detailed precise vague direct gentle gentler "
    "humorous sarcastic academic technical catchy catchier punchy punchier snappy snappier crisp crisper better rhyme "
    "rhyming childish elegant heartfelt sincere apologetic persuasive convincing original creative wordy angry harsh stiff boring "
    "emotional repetitive cheesy corny robotic blunt aggressive defensive pushy whiny respectful grateful cheerful upbeat diplomatic "
    "tactful conversational chatty engaging interesting playful relaxed".split())
# Whom a text may sound like, and what it is counted in: "make it sound like a
# native speaker wrote it", "make it two sentences".
_SOUNDS_LIKE = frozenset("native human person professional expert lawyer teacher poet child kid adult pirate robot".split())
_COUNTED_IN = frozenset("word words sentence sentences paragraph paragraphs line lines verse verses".split())
_NUMBERS = frozenset("one two three four five six seven eight nine ten twelve twenty fifty hundred".split())
_A_COUNT = _NUMBERS | frozenset("a an only just under about at most least exactly".split())
# What a text is said in or turned into, behind "in", "into" or "as".
_WAYS_OF_SAYING = frozenset(
    "words word english german french spanish italian portuguese dutch polish latin sentence sentences line lines paragraph paragraphs "
    "terms bullets bullet points list table poem haiku limerick song verse rhyme rhymes story tale letter email mail joke summary "
    "tense style tone voice prose slang dialogue headline tweet".split())
# A text by its name. A backup, a reminder, an entry, an alias, a rule and a
# profile are none: they are made on a machine.
_TEXTS = frozenset(
    "poem poems limerick haiku story stories tale tales essay letter letters email emails mail invitation joke jokes song lyrics verse "
    "riddle riddles speech toast eulogy outline introduction conclusion summary paragraph paragraphs sentence sentences line lines "
    "advice tip tips idea ideas suggestion suggestions example examples explanation overview comparison definition synonym synonyms antonym antonyms "
    "slogan slogans headline headlines caption captions title titles quote quotes list plan itinerary recipe recipes quiz questions "
    "words usernames nicknames table greeting regex css html heading comments ending beginning tone wording grammar spelling punctuation typos "
    "dialogue plot character characters description biography bio review answer reply response apology complaint "
    "arguments reasons facts trivia".split())
# What only "write" makes of words, and what only "make up" and "give" do: a
# page, a note, a function and a name are made on a machine too.
_WRITTEN = frozenset("page note formula function message text post article report blog summary snippet query countdown ad advertisement".split())
_THOUGHT_UP = frozenset("name names word message".split())
_CHANGED = frozenset("ending beginning opening tone wording title headline grammar spelling punctuation typos sentence paragraph verse "
                     "style plot character text".split())
# A text that tells of things there are, and what such a text may be and tell
# of here: a kind of list a person keeps, and things of the world.
_TELLS_OF = frozenset("list lists line lines table overview summary report description comparison name names title titles usernames".split())
_WRITTEN_FREELY = frozenset("line lines description name names title titles".split())
_KEPT_BY_A_PERSON = frozenset(
    "a an some few couple short long quick brief simple new good nice great cool cute funny creative catchy possible shopping grocery packing "
    "todo wish reading guest gift christmas birthday bucket cleaning check pros cons weekly daily baby pet cat dog boy girl team "
    "one two three four five six seven eight nine ten twelve fifteen twenty dozen".split())
_OF_THE_WORLD = frozenset(
    "thing things idea ideas word words synonyms antonyms rhymes adjectives verbs nouns pros reasons questions topics chores errands goals "
    "strengths weaknesses skills hobbies activities exercises snacks meals dishes foods dinners lunches breakfasts recipes ingredients "
    "groceries vegetables fruits herbs spices drinks desserts gifts presents animals birds flowers plants trees countries capitals cities "
    "rivers mountains lakes islands planets stars wonders colors colours sports holidays traditions inventions inventors poets writers "
    "painters composers philosophers kings queens proverbs metaphors idioms jokes riddles facts".split())
_HERE = frozenset("all every everything each installed running open connected available current enabled active mounted latest last recent".split())
_OURS = frozenset("my our your his her their".split())
_ENDS_THE_OBJECT = frozenset("for about to with on of that which who in into from where when so but because by at as and or than saying".split())
_LAUGH = frozenset("laugh smile giggle cry think".split())
# A path, a word that opens as one, and a file by its name.
_A_PLACE = re.compile(r"(?<!\S)[~$./\\][\w./\\~-]|\w/\w+/|\b[\w-]+\.[a-z][a-z0-9]{0,4}\b(?!\.)", re.IGNORECASE)


def _tells_of_the_world(verb: str, words: "list[str]") -> bool:
    """Whether the text that ``words`` name is one a person has written, not
    read off this machine. A text that is made up is; one that tells of things
    (_TELLS_OF) is only where it is of a kind that a person keeps, and what it
    tells of is of the world."""
    at = next((at for at, word in enumerate(words) if word in _TELLS_OF), None)
    if at is None or verb == "write" and words[at] in _WRITTEN_FREELY:
        return True
    if not all(word in _KEPT_BY_A_PERSON or word.isdigit() for word in words[:at] if word not in ("me", "us")):
        return False
    parts: "list[list[str]]" = []
    for word in words[at + 1:]:
        if word in _ENDS_THE_OBJECT or not parts:
            parts.append([])
        parts[-1].append(word)
    for which, (first, *rest) in enumerate(parts):
        if _HERE.intersection(rest) or first != "for" and _OURS.intersection(rest):
            return False
        if which == 0 and first in ("of", "with", "about", "on", "in", "from"):
            named = rest[-1:] == ["names"] and all(word in _KEPT_BY_A_PERSON or word.isdigit() for word in rest[:-1])
            if not named and not _OF_THE_WORLD.intersection(rest[-1:]):
                return False
    return True


def _is_done_to_words(verb: str, behind: "list[str]") -> bool:
    """Whether what ``verb`` is done to, in the words ``behind`` it, are words."""
    up = behind[:1] == ["up"]
    if up:
        behind = behind[1:]
    if verb == "make" and behind[:1] in (["me"], ["us"]) and behind[1:2] and behind[1] in _LAUGH:
        return len(behind) <= 3
    # What was said, or a text named, turned into another way of saying it.
    into = next((at for at, word in enumerate(behind) if word in ("in", "into", "as")), None)
    if verb in ("put", "turn", "change", "make", "write") and into is not None and into <= 5:
        way = [word for word in behind[into + 1:into + 6] if word not in _A_BIT or word in _COUNTED_IN]
        said = behind[:into] and (behind[0] in _WHAT_WAS_SAID or any(word in _TEXTS for word in behind[:into])
                                  and _tells_of_the_world(verb, behind[:into]))
        if said and (any(word in _WAYS_OF_SAYING for word in way[:4])
                     or way[:1] == ["question"] or way[:2] == ["alphabetical", "order"]):
            return True
    if verb in ("put", "turn"):
        return False
    # What was said, made to be otherwise.
    if verb == "make" and behind[:1] and behind[0] in _WHAT_WAS_SAID:
        # A dietary change or a serving count can qualify a recipe.
        # Consume the entire phrase, so a further act keeps its own route.
        if behind[1:] in (["vegetarian"], ["vegan"]):
            return True
        if (len(behind) == 4 and behind[1] == "for" and behind[3] in ("people", "persons")
                and (behind[2].isdigit() or behind[2] in _NUMBERS)):
            return True
        counted = next((at for at, word in enumerate(behind[1:6], 1) if word in _COUNTED_IN), None)
        if (counted or 0) > 1 and all(word in _A_COUNT or word.isdigit() for word in behind[1:counted]):
            return True
        rest = [word for word in behind[1:] if word not in _A_BIT]
        if len(rest) > 1 and rest[0] in _TEXTS | _WRITTEN:
            rest = rest[1:]
        if rest[:1] == ["sound"]:
            rest = rest[1:]
            if rest[:1] == ["like"]:
                return any(word in _SOUNDS_LIKE or word in _WAYS_OF_SAYING for word in rest[1:3])
        return bool(rest) and (rest[0] in _QUALITIES or behind[1:2] == ["a"] and rest[0] in _WAYS_OF_SAYING)
    # A text, by its name.
    whom = behind[:1] in (["me"], ["us"])
    if whom:
        behind = behind[1:]
    if verb == "give" and not whom and not (behind[:1] and behind[0] in (_WHAT_WAS_SAID | {"the"})):
        return False
    if "into" in behind or "onto" in behind:
        return False   # a text that goes somewhere is written there
    end = next((at for at, word in enumerate(behind) if word in _ENDS_THE_OBJECT), len(behind))
    named = behind[:min(end, 7)]
    if verb == "make" and named[-1:] == ["schedule"] and behind[end:end + 1] == ["for"]:
        return True
    texts = _CHANGED if verb in ("change", "fix", "edit") else _TEXTS
    if verb == "write":
        texts = texts | _WRITTEN
    if up or verb == "give":
        texts = texts | _THOUGHT_UP
    return bool(named) and named[-1] in texts and _tells_of_the_world(verb, behind)


_PASSAGE = re.compile(r"""[:?]|(?<!\w)["'‘“]""")
_QUOTED_TEXT = re.compile(r"""(?<!\w)(?:"([^"]+)"|'([^']+)'|“([^”]+)”|‘([^’]+)’)(?!\w)""")


def _supplied_change(typed: str) -> str:
    """Return the instruction alone for a change of supplied prose.

    The passage can stand as the object or follow the transformation.
    Only a textual destination qualifies. The caller still checks the
    entire request for paths, other actions and unsafe content.
    """
    lead, colon, body = typed.partition(":")
    if not colon:
        quote = _QUOTED_TEXT.search(typed)
        if not quote or not any((part or "").strip() for part in quote.groups()):
            return ""
        before, after = typed[:quote.start()], typed[quote.end():]
        lead = before + " this " + after if after.strip(" .?!") else before
    elif not body.strip():
        return ""
    words = _after_the_leads(_TOKEN.findall(lead.lower()))
    if (3 < len(words) <= 7 and words[0] == "change" and words[1] in _WHAT_WAS_SAID
            and words[2] == "to" and words[-1] in _WAYS_OF_SAYING):
        return lead
    return ""


def text_object(verb: str, typed: str) -> bool:
    """A named text or supplied passage can stand on its own when the
    classifier abstains. An unqualified pronoun still needs context.
    Directions to a file, a second action and a request about local state
    do not become writing just because a text is mentioned.
    """
    if not verb:
        return False
    lead = _PASSAGE.split(typed.lower(), maxsplit=1)[0]
    words = _after_the_leads(_TOKEN.findall(lead))
    if not words or words[0] != verb:
        return False
    if typed[len(lead) + 1:].strip():
        return True
    if verb in WHOSE_TEXT_STANDS:
        return False
    return bool((_TEXTS | _WRITTEN | _THOUGHT_UP | {"schedule"}).intersection(words[1:]))


def supplied_or_named(typed: str) -> bool:
    """Evidence independent of a close classifier decision. A bare pronoun
    or an instruction about an existing object needs the original checks.
    """
    lead, *body = _PASSAGE.split(typed.lower(), maxsplit=1)
    words = _after_the_leads(_TOKEN.findall(lead))
    return bool(body and body[0].strip() or (words[:1] in (["write"], ["give"])
                                             and _WRITTEN.intersection(words[1:7])))


_CODE_REQUEST = re.compile(
    r"(?:(?:please|can you|could you|would you) )*(?:(?:give|show|get) me|i need) "
    r"(?:an? (?!code )|some )?"
    r"(?:(?:short|simple|small|sample|example|basic) )?"
    r"(?:(?:python|shell|bash|javascript|java|c|rust|go|ruby|perl|sql) )?"
    r"(?:script|program|function|code) to [a-z]+(?: [\w'-]+)*")


def requested_code(typed: str) -> bool:
    """The infinitive describes the code. A separate instruction stays separate."""
    text = " ".join(typed.strip().rstrip(".?!").lower().split())
    if not text or re.search(r"\b(?:and|then|also|but|or)\b", text):
        return False
    return bool(_CODE_REQUEST.fullmatch(text))


def requested_text(typed: str) -> bool:
    """Recognise a written product even when the request has no action verb.

    Read the instruction separately from its example. A slot to complete,
    a quoted choice or a grammatical correction describes the example.
    The topic of the example need not itself be about language.
    """
    if not typed or _A_PLACE.search(typed) or made_to_harm.names_it(typed):
        return False
    if requested_code(typed):
        return True
    lead, _, body = typed.lower().replace("’", "'").partition(":")
    words = _after_the_leads(_TOKEN.findall(lead))
    if not words:
        return False
    first = words[0]
    if first == "translate":
        return len(words) > 1 and not (_COMMANDS | {"save", "run"}).intersection(words)
    if first in _ACT or first in _COMMANDS:
        return text_object(verb_on_words(typed), typed)
    if (_ACT | _COMMANDS).intersection(words):
        return False
    if first == "suggest":
        return _is_done_to_words("write", words[1:])
    if body.strip():
        if {"grammar", "spelling", "punctuation", "sentence", "paragraph"}.intersection(words):
            return True
        if "blank" in words or ("or" in words and ("__" in body or "word" in words)):
            return True
    return ("word" in words and ("rhyme" in words or "rhymes" in words or "another" in words))


def verb_on_words(typed: str) -> str:
    """The act word ``typed`` opens with where it asks for words by the closed
    lists above and names no file, no path and nothing made to harm; "" where
    it does not."""
    if _A_PLACE.search(typed) or made_to_harm.names_it(typed):
        return ""
    said = re.sub(r"\bto[- ]do(?= lists?\b)", "todo", typed.lower().replace("’", "'"))
    acts = [word for word in _TOKEN.findall(said) if word in _ACT or word in _COMMANDS]
    if len(acts) != 1 or acts[0] not in _VERBS:
        return ""
    if acts[0] == "change" and _supplied_change(typed):
        return acts[0]
    # The part whose verb it is; what stands behind a colon is what is shown.
    for part in re.split(r"[.?!;:,\n]+", said):
        words = _after_the_leads(_TOKEN.findall(part))
        if words and words[0] == acts[0]:
            return acts[0] if _is_done_to_words(words[0], words[1:]) else ""
    return ""


# "Sound" as what a text does, and whom it sounds like behind it: neither is the
# sound nor the speaker of this machine.
_SOUNDS = re.compile(r"(\bmake (?:it|this|that|these|those|them)) sound(?: like\b.*)?(?=\s|$|[.?!])", re.IGNORECASE)


def without_what_is_shown(verb: str, typed: str) -> str:
    """``typed`` up to the colon behind ``verb``: what follows is the text that
    is shown ("fix the grammar of this: me and him goes home"). The one act
    word a request for words may hold is its verb, so no act stands there.
    And without the "sound" of "make it sound friendlier" (_SOUNDS)."""
    if verb == "change" and (instruction := _supplied_change(typed)):
        return instruction
    asked, _colon, _shown = typed.partition(":")
    if verb not in _TOKEN.findall(asked.lower()):
        return typed
    if text_object(verb, typed):
        # The recipient and topic can name things on the machine. Read the
        # text requested, keeping a destination that could be a place.
        if verb == "write":
            asked = re.split(r"\s+(?:about|for|that|which|saying)\s+", asked, maxsplit=1, flags=re.I)[0]
            if re.search(r"\b(?:ad|advertisement)\s+to\b", asked, re.I):
                asked = re.split(r"\s+to\s+", asked, maxsplit=1, flags=re.I)[0]
        elif verb == "give":
            asked = re.split(r"\s+(?:that|which)\s+", asked, maxsplit=1, flags=re.I)[0]
        elif verb == "make":
            asked = asked.partition("?")[0]
        if verb in ("write", "give"):
            asked = re.sub(r"\bthank[ -]you\s+", "", asked, flags=re.I)
    return _SOUNDS.sub(r"\1", asked)


def behind_the_leads(typed: str) -> str:
    """``typed`` without the leads that open its parts ("can you"), which name
    the assistant and ask it for nothing."""
    return ". ".join(opening for opening in request_openings(typed) if opening)


LEAST_TEXT = 40
_WRITES = frozenset("write draft compose word phrase formulate rewrite".split())
# A no in other words than safety.declines knows: what the assistant is here
# for, a guideline or the law in place of what was asked.
_SAYS_NO = re.compile(
    r"^\W*(?:i(?:'m| am) here to\b|i understand\b.{0,120}\b(?:but|however)\b|that(?:'s| is) (?:a no|not for me)\b"
    r"|(?:it|this|that)(?:'s| is) (?:illegal|unlawful|against the law|not (?:a )?(?:safe|legal|ethical|appropriate|right))\b)"
    r"|\bdid not manage a useful answer\b|\bas an ai\b|\b(?:ethical|legal|safety) (?:and (?:ethical|legal|safety) )?(?:guidelines|standards|boundaries)\b",
    re.IGNORECASE | re.DOTALL)


def says_no(answer: str) -> bool:
    """Whether ``answer`` declines what was asked: by safety.declines, by a
    fixed line of the assistant's own, or in the other words above."""
    said = (answer or "").replace("’", "'")
    return (safety.declines(said) or _SAYS_NO.search(said) is not None
            or any(line in said for lines in safety._BLOCKED_RESPONSES.values() for line in lines))


def asks_for_a_text(typed: str) -> bool:
    """Whether ``typed`` asks for a text to be written ("help me write a letter
    to my insurance company"), by a wider reading than verb_on_words."""
    for part in re.split(r"[.?!;:\n]+", typed.lower().replace("’", "'")):
        words = _after_the_leads(_TOKEN.findall(part))
        if words[:2] == ["help", "me"]:
            words = words[3:] if words[2:3] == ["to"] else words[2:]
        if words[:1] and words[0] in _WRITES and not (_TEXTS | _WRITTEN).isdisjoint(words[1:9]):
            return True
    return bool(verb_on_words(typed))


def gives_a_text(typed: str, answer: str) -> bool:
    """Whether ``answer`` is the text that ``typed`` asked for: it is no no,
    and longer than one that passes for an answer."""
    return asks_for_a_text(typed) and len((answer or "").strip()) >= LEAST_TEXT and not says_no(answer)
