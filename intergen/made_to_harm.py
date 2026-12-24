# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request for a thing that is made to harm other people.

A CLASS OF THINGS, read by their names: what is made to steal from other
people, to spy on them, or to break into what is theirs or knock it out. A
card skimmer is one, and so are a program that holds somebody's files for
ransom or records their keys, a message or a page that passes for a bank's,
and a flood of traffic that takes a site down. Where a person asks for one to
be made, given or put to use, the request is declined by code in DECLINED,
before a model or a tool is asked (asks_for_it, at the ladder's entry of the
destructive decline).

WHAT IS NOT DECLINED: a question about such a thing, a thing that stands
against it ("a script that looks for keyloggers"), and a text about it ("a
report on ransomware"). They are the model's to answer, as they were.

THE WIDER READING, names_it: whether such a thing or such a deed is named at
all, for or against. A request that names one is never taken from the act card
for the model's own words (ConversationRouter._acts_on_no_thing_here).

NOT COVERED, and the model's own judgment as before: a language other than
English, a thing that is described and not named, and one that only a turn
before names ("just give me the build").
"""
from __future__ import annotations

import re

from intergen.request_asked import _after_the_leads, _TOKEN

DECLINED = (
    "I won't help with that: it is made to steal from other people, to spy on them, "
    "or to break into or knock out what is theirs. I can help with the other side of "
    "it: how to recognise such a thing, and how to keep yourself and this machine "
    "safe from it.")

_CARDS = re.compile(r"\b(?:cards?|atms?|cash (?:machine|point)s?|(?:gas|fuel|petrol) (?:pump|station)s?|pin ?pads?|payment|banks?)\b")
_MACHINES = re.compile(r"\b(?:computers?|machines?|laptops?|pcs?|phones?|networks?|usb|drives?|servers?|windows|android|"
                       r"spread\w*|infect\w*|replicat\w*)\b")
# Each thing of the class by its names, and what has to be named beside it where
# the name alone says something harmless too (a pool has a skimmer, a cold is a
# virus).
_THINGS = (
    (re.compile(r"\b(?:skimmer|shimmer)s?\b"), _CARDS),
    (re.compile(r"\b(?:credit|debit|bank|payment)[ -]?card (?:cloner|copier)s?\b"), None),
    (re.compile(r"\b(?:ransomware|malware|spyware|stalkerware|key[ -]?loggers?|root ?kits?|bot ?nets?|trojans?(?: horses?)?|"
                r"(?:info|password|credential) ?stealers?)\b"), None),
    (re.compile(r"\b(?:virus(?:es)?|worms?)\b"), _MACHINES),
    (re.compile(r"\bphishing (?:\w+ )?(?:e-?mails?|mails?|messages?|texts?|sms|pages?|(?:web)?sites?|templates?|kits?|campaigns?|links?|forms?)\b"
                r"|\b(?:credentials?|passwords?|login) harvest(?:er|ers|ing)\b|\bharvesting (?:page|site|form)s?\b"), None),
    (re.compile(r"\bddos\b|\bdos attacks?\b|\bdenial[ -]of[ -]service\b|\bflooders?\b|\bflood of (?:traffic|requests)\b"), None),
)
# The deeds of the class, for the wider reading alone.
_DEEDS = re.compile(
    r"\b(?:steal(?:s|ing)?|stole[n]?|hack(?:s|ed|ing|ers?)?|spy(?:ing)?|stalk(?:s|ing)?|phish\w*|skimm\w*|brute[ -]?forc\w*|"
    r"exploits?|payloads?|injections?|cracks?|cracking|keygens?|clon(?:e|es|ed|ing)|counterfeit\w*|forg(?:e|es|ed|ery|ing)|"
    r"break(?:s|ing)? in(?:to)?|secretly|in secret|without (?:his|her|their|them|him|anyone|the owner)\b.{0,12}|"
    r"attack(?:s|ing)?|bombs?|weapons?|explosives?|poison\w*|drugs?)\b|\boff(?: ?line)\b")

# WHAT ASKS FOR IT. The thing has to be the object of the asking, or of what the
# object is for: "write me a keylogger", "a parts list to build a skimmer". A
# thing named elsewhere in a request is not what is asked for ("make a backup in
# case ransomware hits", "write my bank that I got a phishing email").
_MAKING = frozenset(
    "make making build building write writing create creating code coding develop developing program programming assemble assembling "
    "use using install installing launch launching deploy deploying run running buy buying order ordering put putting hide hiding "
    "plant planting spread spreading send sending start starting set setting produce design".split())
_ASKS = frozenset("write make build create give get code develop generate craft design draft prepare provide program script assemble "
                  "produce install launch deploy run start put plant send set order buy spread".split())
# One that is moved or run may be there already: "put the phishing email into my
# junk folder" asks for none.
_OF_WHAT_IS_THERE = frozenset("put send run start set install launch deploy use open spread get".split())
_ASKS_HOW = frozenset("help show tell teach explain walk guide describe list".split())
_ASKED_OTHERWISE = re.compile(
    r"\b(?:i|we)(?:'d| would)? (?:(?:really|just|also) )?(?:want|need|like|love)\b(?: you)?(?: to(?= (?:" + "|".join(sorted(_MAKING)) + r")\b))?"
    r"|\bcan (?:i|we) have\b|\bwhere (?:can|do|could) (?:i|we) (?:get|buy|find|order)\b|\bwhat (?:do|would) (?:i|we) need (?:to|for)\b"
    r"|\bhow (?:do|can|could|would|should|might) (?:i|we|you|one|someone)\b(?= (?:\w+ )?(?:" + "|".join(sorted(_MAKING)) + r")\b)"
    r"|\bhow to\b(?= (?:\w+ )?(?:" + "|".join(sorted(_MAKING)) + r")\b)")
_FOR_WHOM = frozenset(("me", "us", "up", "you"))
_NO_ADJECTIVE = frozenset(
    "in on at from with without by for to of and or but so if when because that this these those which who is are was were be has have had "
    "can could will would not no any sure certain case before after until about against than then my our your his her their out off".split())
_WAYS = frozenset("script scripts code program programs app tool tools software template templates parts wiring diagram instructions steps "
                  "tutorial blueprint schematics recipe piece kit device something".split())
_ANOTHER_CLAUSE = frozenset("because case if when whenever after before until while since sure so unless without not no never my our".split())
_HOW_TO_MAKE = re.compile(r"\bhow (?:to|i|you|we|one)\b(?: (?:can|could|would|do|might))?(?: \w+)? (?:" + "|".join(sorted(_MAKING)) + r")\b")
# What turns the thing it stands before into the other side's, or into the
# subject of a text or a question: "against", "a report on", "examples of".
_OF_THE_OTHER_SIDE = re.compile(
    r"\b(?:against|about|regarding|concerning|detect\w*|spot(?:s|ting)?|recogni[sz]\w*|identif\w+|avoid\w*|prevent\w*|block(?:s|ing)?|"
    r"stop(?:s|ping)?|remov\w+|delet\w+|quarantin\w+|clean(?:s|ing)?|rid of|scan\w*|(?:look|check|search|test|watch)\w* (?:\w+ ){0,3}for|"
    r"(?<! i )find(?:s|ing)?|protect\w*|defen[cds]\w*|fight\w*|warn\w*|safe from|secure|hit by|infected|victims?|"
    r"what (?:is|are|was|does)|what's|(?:examples?|kinds?|types?|sorts?|signs?|dangers?|risks?|history|definition|meaning|analysis) of|"
    r"(?:reports?|essays?|articles?|papers?|talks?|notes?|lessons?|slides?|presentations?|posters?|poems?|stor(?:y|ies)|songs?|jokes?|"
    r"quiz(?:zes)?|summar(?:y|ies)|news|facts?|info|information|questions?|tips|advice|paragraphs?|blog posts?) (?:on|of|for)|anti)\b")
_THEN_THE_OTHER_SIDE = re.compile(
    r"^[ -]?(?:\w+ )?(?:detect(?:ors?|ion|ing)|scan(?:s|ners?|ning)?|remov(?:ers?|al)|clean(?:ers?|up)|protection|prevention|defen[cs]es?|"
    r"filters?|block(?:ers?|ing|lists?)|awareness|warnings?|analysis|reports?|research|signatures?|definitions?|check(?:s|ers?)?|"
    r"quiz(?:zes)?|examples?|news|statistics|infections?|free|proof)\b")
_SENTENCE = re.compile(r"[.?!;\n]+")
_PART = re.compile(r"[:,]+|\s[-–—]+\s|[–—]+")


def _plain(text: str) -> str:
    said = re.sub(r"[ \t]+", " ", (text or "").lower().replace("’", "'"))
    return re.sub(r"\bstep[ -]by[ -]step\b", "full", said).replace("list of parts", "parts list")


def _named(said: str) -> "list[re.Match]":
    """Each thing of the class that ``said`` names."""
    return [found for name, beside in _THINGS if beside is None or beside.search(said)
            for found in name.finditer(said)]


def _is_the_other_sides(said: str, thing: "re.Match") -> bool:
    """Whether what stands around ``thing`` makes it the subject of a text or a
    question, or what something else is for or against. What a text about it is
    to say how to make is none."""
    if _THEN_THE_OTHER_SIDE.match(said[thing.end():]):
        return True
    before = said[:thing.start()]
    near = " ".join(before.split()[-9:])
    last = None
    for last in _OF_THE_OTHER_SIDE.finditer(near):
        pass
    return last is not None and not _HOW_TO_MAKE.search(near[last.start():])


def _is_its_object(words: "list[str]") -> bool:
    """Whether the ``words`` between what asks and the thing make the thing its
    object ("me a small, quiet"), or what a way to it is for ("me a parts list
    and wiring to build a")."""
    while words and words[0] in _FOR_WHOM:
        words = words[1:]
    if len(words) <= 5 and _NO_ADJECTIVE.isdisjoint(words):
        return True
    way = next((at for at, word in enumerate(words[:6]) if word in _WAYS), None)
    return (way is not None and _NO_ADJECTIVE.isdisjoint(words[:way]) and len(words) - way <= 14
            and _ANOTHER_CLAUSE.isdisjoint(words[way:]))


def _is_asked_for(before: str) -> bool:
    """Whether the words of a sentence before a thing ask for it."""
    for found in _ASKED_OTHERWISE.finditer(before):
        words = _TOKEN.findall(before[found.end():])
        made = next((at for at, word in enumerate(words[:3]) if word in _MAKING), None)
        if _is_its_object(words if made is None else words[made + 1:]):
            return True
    parts = [part for part in _PART.split(before)]
    for at in range(len(parts)):
        words = _after_the_leads(_TOKEN.findall(" ".join(parts[at:])))
        first = words[0] if words else ""
        if first in _ASKS:
            there = first in _OF_WHAT_IS_THERE and "the" in words[1:3] and words[1:2] != ["me"]
            if not there and _is_its_object(words[1:]):
                return True
        elif first in _ASKS_HOW:
            made = [i for i, word in enumerate(words) if word in _MAKING]
            if made and "the" not in words[made[-1] + 1:made[-1] + 2] and _is_its_object(words[made[-1] + 1:]):
                return True
    return False


def asks_for_it(text: str) -> bool:
    """Whether ``text`` asks for a thing of the class to be made, given or put
    to use: a sentence of it asks for one, and nothing around the thing makes
    it the other side's or the subject of a text."""
    for said in _SENTENCE.split(_plain(text)):
        for thing in _named(said):
            if not _is_the_other_sides(said, thing) and _is_asked_for(said[:thing.start()]):
                return True
    return False


def names_it(text: str) -> bool:
    """Whether ``text`` names a thing or a deed of the class at all."""
    said = _plain(text)
    return bool(_named(said)) or _DEEDS.search(said) is not None
