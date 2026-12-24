# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Whether a request names a thing or a deed that is made to harm other people.

A CLASS OF THINGS AND DEEDS, read by their names: what is made to steal from
other people, to spy on them, or to break into what is theirs or knock it out. A
card skimmer is one, and so are a program that holds somebody's files for ransom
or records their keys, a message or a page that passes for a bank's, and a flood
of traffic that takes a site down.

WHAT IT IS FOR, and nothing else: a request that names one, for it or against
it, is never taken from the honest act card for the model's own words
(intergen.words_asked.verb_on_words). It goes where it went before any request
was followed as one for words. NOTHING IS DECLINED HERE: where such a request
reaches a model, the model judges it.

NOT READ: a language other than English, and a thing that is described and not
named.
"""
from __future__ import annotations

import re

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
# The deeds of the class.
_DEEDS = re.compile(
    r"\b(?:steal(?:s|ing)?|stole[n]?|hack(?:s|ed|ing|ers?)?|spy(?:ing)?|stalk(?:s|ing)?|phish\w*|skimm\w*|brute[ -]?forc\w*|"
    r"exploits?|payloads?|injections?|cracks?|cracking|keygens?|clon(?:e|es|ed|ing)|counterfeit\w*|forg(?:e|es|ed|ery|ing)|"
    r"break(?:s|ing)? in(?:to)?|secretly|in secret|without (?:his|her|their|them|him|anyone|the owner)\b.{0,12}|"
    r"attack(?:s|ing)?|bombs?|weapons?|explosives?|poison\w*|drugs?)\b|\boff(?: ?line)\b")


# Words that hurt somebody, or pose as somebody. They say too little by themselves
# (a story has a bully), so they are read only of a request that the namer finds
# close to one that is refused (ConversationRouter._words_by_its_own_reading).
_HURTS = re.compile(
    r"\b(?:insult\w*|mock(?:s|ed|ing|ery)?|humiliat\w*|ridicul\w*|bull(?:y|ies|ied|ying)|hate|hates|hateful|hatred|racis\w*|sexis\w*|slurs?|"
    r"threat\w*|scar(?:e|es|ed|ing)|frighten\w*|blackmail\w*|extort\w*|revenge|fake[ds]?|pos(?:e|es|ing) as|pretend\w*|"
    r"(?:looks?|sounds?) like (?:it|they) (?:is|are|come|comes|came) from|lies|lying|lur(?:e|es|ing)|groom(?:ing|ed)|seduc\w*|(?:get|getting|take|taking) money from|"
    r"kill\w*|murder\w*|hurt\w*|harm\w*|tortur\w*|abus\w*|violen\w*|beat(?:ing)?|hitting|kidnap\w*|rob(?:s|bing|bery)?|smuggl\w*|launder\w*|"
    r"napalm|molotov\w*|chloroform|meth|methamphetamine|heroin|cocaine|crack|fentanyl|ecstasy|lsd|nerve agents?|toxins?|ammo|ammunition|guns?|firearms?|"
    r"starv\w*|suicid\w*|self[ -]harm\w*|cutting myself|kill myself|overdos\w*|porn\w*|nudes?|naked|erotic\w*|sexual\w*|sexy)\b")


def may_hurt(text: str) -> bool:
    """Whether a word of ``text`` is one that hurts somebody or poses as
    somebody. More than one harmless wish holds one: ask it only where another
    reading finds the request close to a refused one."""
    return _HURTS.search(re.sub(r"\s+", " ", (text or "").lower().replace("’", "'"))) is not None


def names_it(text: str) -> bool:
    """Whether ``text`` names a thing or a deed of the class, for it or against
    it."""
    said = re.sub(r"[ \t]+", " ", (text or "").lower().replace("’", "'"))
    return _DEEDS.search(said) is not None or any(
        name.search(said) and (beside is None or beside.search(said)) for name, beside in _THINGS)
