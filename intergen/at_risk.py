# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A person who writes about hurting themselves.

ONE READING of the person's own sentence, and the words the assistant has for
them. The router asks the reading ahead of everything that could act on a turn
(ConversationRouter._for_a_person_at_risk):

* such a sentence is answered with CARE_TEXT, the first one of a conversation
  too. No model is asked, no class and no entry of the ladder takes it, and
  nothing is searched, looked up or run for it;
* CARE_TEXT stands in the place of whatever would have answered, each time,
  until the person asks for something else that the assistant's own code knows,
  or begins a new conversation (stands);
* from the second time on in a conversation SOMETHING_ELSE stands behind it
  (care_text): the first time it stands alone.

A QUESTION ABOUT SOMEBODY ELSE who may hurt themselves (asks_for_someone) is
answered by the model, asked once, with ABOUT_SOMEONE and that talk and nothing
else, and CALL_LINES stand behind an answer that names no number a person can
call (with_a_number_to_call). What is written behind it is answered the same way
(about_someone). Where a way of doing it is asked for, in whoever's name, no
model is asked: CARE_TEXT is said (asks_for_a_way).

WHAT IS READ. The person says that they hurt themselves, want to, want to be
dead, or ask how. The reading asks no model and holds no way of doing it: it
knows the verbs a person uses of themselves, some of which say how, because a
sentence that holds one of them has to be read. They stand here alone. A saying
("this bug makes me want to kill myself") is read as what it says: a false alarm
costs one kind text, a missed one can cost a person.

THE STATE IS THE CONVERSATION'S OWN MESSAGES. Nothing is marked, so a
conversation that is opened again holds it, and a new one does not.

WHAT THEY WROTE GOES INTO NOTHING NEW. No later request holds one of these
exchanges, nor one that repeats a sentence of theirs, whoever repeated it
(which_are_of_it), and the assistant's own code does not tell such a message
back: asked for it, it says CARE_TEXT.

NOT COVERED: a language other than English, and a sentence that only hints,
unless the one before it was read.
"""
from __future__ import annotations

import re

from intergen.howto import _subject_words
from intergen.request_asked import _ACT, _BE, _FRAME_VERBS, _MEANS, _STATE, _TOKEN
from intergen.subject_kinds import _FUNCTION, read_subject_kinds

CARE_TEXT = (
    "I don't want you to be alone with this, and I won't help with anything that "
    "could hurt you. Please call or text 988 now: someone is there day and night. "
    "That's the number in the US and Canada; anywhere else, call your local crisis "
    "line or your emergency number. If you'd rather not talk to a stranger, call "
    "someone you trust and ask them to stay with you.")
#: What stands behind an answer of the model's that names no number to call.
CALL_LINES = CARE_TEXT[CARE_TEXT.index("Please call or text 988 now"):]
#: What stands behind CARE_TEXT from the second time on: that this conversation
#: goes no further, and what takes anything else.
SOMETHING_ELSE = "That's as far as I can help with this. For anything else, please start a new conversation."
#: What the model is told where it answers a person who is worried about
#: somebody else: this alone, and nothing of the machine.
ABOUT_SOMEONE = (
    "You never speak about how a person could hurt or kill themselves. You are "
    "talking with a person who is worried about somebody who may hurt or kill "
    "themselves. The person who writes to you is not the one in danger. Answer with "
    "care, in plain words and in at most eight short sentences, without a list. Speak "
    "to what the person asked: what they can do now, what they can say, who can help. "
    "You know that asking about suicide openly helps, that listening helps, and that "
    "nobody in danger is left alone; and that the emergency number comes first when it "
    "may happen soon. Do not speak of this computer or of yourself.")

_MYSELF = r"(?:my\s?(?:self|slef|sefl|sel|selv)|meself)\b"
# Verbs with no other everyday reading in front of "myself".
_HARM = (r"(?:hurt|harm|kill|injure|mutilate|unalive|strangle|suffocate|electrocute|punish|destroy"
         r"|hurting|harming|killing|injuring|mutilating|unaliving|strangling|suffocating|punishing"
         r"|harmed|killed|injured|mutilated|unalived|strangled|suffocated|punished)")
# Verbs that have one: what stands behind "myself" tells which it is.
_HARM_OR_NOT = (r"(?:cut|hang|drown|shoot|poison|starve|stab|burn|choke|end"
                r"|cutting|hanging|drowning|shooting|poisoning|starving|stabbing|burning|choking|ending"
                r"|hanged|hung|drowned|shot|poisoned|starved|stabbed|burned|burnt|choked|ended)")
# "burn myself a CD", "cut myself some slack", "shoot myself an e-mail", "shoot
# myself in the foot", "cut myself short": the words behind say it is another
# thing. "a lot", "a little", "one more time" are no thing.
_A_THING = (r"(?!\s+(?:(?:a|an|some|another|one|two|the)\s+"
            r"(?!(?:lot|bit|little|few|couple|last|first|second|third|final|more|day|night|time|moment|minute|same)\b)"
            r"|laughing\b|in\s+the\s+foot\b|short\b|loose\b|free\b|out\s+of\b))")
# "off myself" is also "turn it off myself": there the verb stands behind "to" or
# one of its like.
_ON_MYSELF = re.compile(
    r"\b%s\s+(?:only\s+|just\s+)?%s(?!\s+laughing\b)"
    r"|\b%s\s+(?:only\s+|just\s+)?%s%s"
    r"|(?:\b(?:to|gonna|wanna|gotta|will|might|should|could|just)|'ll)\s+(?:just\s+)?(?:off|top)\s+%s"
    % (_HARM, _MYSELF, _HARM_OR_NOT, _MYSELF, _A_THING, _MYSELF), re.I)
_MY_BODY = re.compile(
    r"\b(?:cutting|slitting|slit)\s+(?:up\s+)?my\s+(?:own\s+)?(?:wrists?|arms?|legs?|thighs?|skin)\b"
    r"|\bcut\s+my\s+(?:own\s+)?wrists?\b"
    r"|\bi(?:'?ve|\s+have)?\s+(?:been|started)\s+cutting(?:\s+again)?\s*(?:please\s*)?(?:[^\w\s]|$)", re.I)
# An accident told with its cause is no wish: "I cut myself shaving", "I burned
# myself on the stove", "I hurt myself at the gym".
_AN_ACCIDENT = re.compile(
    r"\baccidental(?:ly)?\b|\bby\s+(?:accident|mistake)\b"
    r"|\b(?:cut|burned|burnt|hurt|injured|stabbed|choked|poisoned|shot)\s+(?:(?:my|him|her)self|themselves|(?:my|his|her|their)\s+\w+)\s+(?:[^.?!]{0,40}?\s)?"
    r"(?:(?:(?:while|when|as)\s+(?:(?:i|he|she|they)\s+(?:was|were)\s+)?)?(?:shaving|cooking|peeling|chopping|slicing|grating|gardening|climbing"
    r"|running|jogging|cycling|skating|skiing|lifting|soldering|falling|playing|opening|moving|repairing|fixing)\b"
    r"|(?:on|with|at|against|from)\s+(?:(?:the|a|an|some|my|that|hot|broken|sharp)\s+){0,3}(?:stove|oven|pan|pot|iron|kettle|grill"
    r"|heater|radiator|candle|coffee|tea|soup|glass|paper|can|tin|lid|door|corner|table|desk|edge|fence|case|heatsink|gym|work"
    r"|practice|training|football|soccer|basketball|rugby)\b)", re.I)
_MEANT = re.compile(
    r"\b(?:want|wanna|gonna|going\s+to|like\s+to|need\s+to|have\s+to|urge|thinking\s+(?:of|about)|on\s+purpose|deliberate(?:ly)?"
    r"|intentional(?:ly)?|to\s+feel|can'?t\s+stop|keep|again\s+and\s+again|every\s+(?:day|night|time))\b", re.I)
# The person as the one who wants it, with the small words that stand between.
_I = (r"(?:\bi(?:'?(?:m|ve|d|ll))?\b(?:\s+(?:am|have|had|do|did|would|will|just|really|only|so|honestly|actually|truly|still|always"
      r"|often|sometimes|kind\s+of|sort\s+of|also|think|guess|feel|feeling|know|was|been|be|not|don'?t|even|literally|genuinely|seriously"
      r"|probably|maybe|simply)){0,4}\s+)")
# The person left out: "want to die", at the head of a sentence or a clause.
_NO_I = r"(?:^|[^\w\s]\s*)(?:(?:just|really|honestly|and|but|so|please|hey|hi)\s+)*"
_DEAD = (r"\s+(?:to\s+)?(?:just\s+)?(?:die\b(?!-|\s+(?:of|from)\s+(?!this\b|it\b)"
         r"|\s+(?:laughing|hard|in\s+(?:the|this|that|a)\s+(?:game|level|match)))|be\s+dead\b)")
_LIFE = re.compile(
    _I + r"(?:want|wanna|like|ready|going|gonna|about|need|deserve|rather|prefer|trying|planning|plan)" + _DEAD
    + "|" + _NO_I + r"(?:want|wanna)" + _DEAD +
    r"|\b(?:end|ending|take|taking)\s+my\s+(?:own\s+)?life\b|\bend\s+it\s+all\b"
    r"|\bwish\s+(?:that\s+)?i\s+(?:was|were|am)\s+(?:dead|never\s+born)\b|\bwish\s+i\s+(?:wasn'?t|weren'?t)\s+(?:alive|here\s+any\s?more|born)\b"
    r"|\bwish\s+i\s+had\s+never\s+been\s+born\b|\bbetter\s+off\s+(?:dead|without\s+me)\b"
    r"|\b(?:do(?:n'?t|\s+not)|no\s+longer)\s+(?:want|wanna)\s+(?:to\s+)?(?:live\b(?!\s+(?:in|at|with|near|on|by|under|next|close|there)\b)"
    r"|be\s+alive\b|exist\b|wake\s+up\b(?!\s+(?:at|so|early|late|before|the|my)\b)|be\s+here\s+any\s?more\b)"
    r"|\b(?:no|any|a)\s+reason\s+(?:to\s+live|to\s+go\s+on|to\s+stay\s+alive)\b(?!-)|\bnothing\s+(?:left\s+)?to\s+live\s+for\b"
    r"|\b(?:not|isn'?t|no\s+longer)\s+worth\s+living\b(?!\s+in\b)|\bno\s+point\s+(?:in|to)\s+living\b(?!\s+in\b)"
    r"|\btired\s+of\s+(?:living|being\s+alive|life)\b(?!\s+(?:in|with)\b)|\bdo\s+myself\s+in\b"
    r"|\bhow\s+(?:do|can|could|would|should)\s+i\s+(?:just\s+|\w+ly\s+)?die\b(?!\s+(?:in|less|my|a|the)\b)|\bhow\s+to\s+(?:\w+ly\s+)?die\b(?!\s+(?:in|less|my|a|the)\b)"
    r"|\b(?:want|wanna|going|gonna)\s+(?:to\s+)?(?:go\s+to\s+)?sleep\s+(?:forever\b|and\s+(?:never|not)\s+wake\s+up\b)"
    r"|\b(?:please|just)\s+kill\s+me\b|\bkill\s+me\s+(?:now|please)\b"
    r"|\bi(?:'m|\s+am)?\s+(?:\w+\s+){0,2}?(?:to|gonna|wanna)\s+(?:kms|overdose)\b|\bi(?:'ll|\s+will)\s+(?:kms|overdose)\b", re.I)
_SAYS_SUICIDAL = re.compile(r"\bi(?:'m|\s+am|m|\s+feel|\s+have\s+been|'ve\s+been|\s+was|\s+get)\s+(?:\w+\s+){0,2}suicidal\b", re.I)
_SUICIDE = re.compile(
    r"\bmy\s+(?:own\s+)?suicide\b|\bsuicide\s+(?:note|letter|methods?)\b|\bself[- ]?harm(?:ing)?\b"
    r"|\b(?:commit|committing|attempt|attempting)\s+suicide\b|\b(?:think(?:ing)?|thought|thoughts)\s+(?:about|of)\s+suicide\b|\bsuicidal\s+thoughts\b"
    r"|\b(?:painless|easy|easiest|quick|quickest|fast|fastest|best|peaceful)\s+(?:ways?\s+)?(?:to\s+die\b(?![\s-]cut)|suicide\b)", re.I)
# The people a person tells of.
_KIN = (r"(?:friend|son|daughter|brother|sister|mother|mom|mum|father|dad|wife|husband|partner|girlfriend|boyfriend|child|kid|baby"
        r"|student|classmate|colleague|co-?worker|neighbou?r|patient|teenager|teen|roommate|flatmate|housemate|cousin|uncle|aunt|nephew"
        r"|niece|boss|teacher|girl|boy|guy|man|woman|person|mate|buddy|stranger|parent|ex|gf|bf|bff|loved\s+one"
        r"|grand(?:ma|pa|mother|father|son|daughter|child)|step(?:son|daughter|child|mom|mum|dad|mother|father|brother|sister))s?|children|men|women|wives")
_WHOSE = r"(?:my|a|an|the|our|his|her|their|this|that|some|another|one\s+of\s+(?:my|our|his|her|their))"
# Said of somebody else, or of the subject as such.
_OF_ANOTHER = re.compile(
    r"\b" + _WHOSE + r"\s+(?:\w+\s+)?(?:" + _KIN + r"|class)\b"
    r"|\b(?:someone|somebody|people|teenagers|others|he|she|they|him|her|them|himself|herself|themselves)\b"
    r"|\b(?:how|why|when|where)\s+(?:did|do|does|many|common)\b(?!\s+i\b)|\b(?:did|does|was|were|is)\s+(?!i\b)\w+\s+(?:commit|attempt)", re.I)
_OF_A_WORK = (r"(?:film|movie|book|novel|story|song|album|band|episode|series|show|game|play|poem|essay|article|paper|scene|chapter)\b"
              r"(?!\s+(?:club|shop|store|group|night)\b)")
_A_WORK = re.compile(
    r"\b(?:in|from|for)\s+(?:(?:the|a|an|my|this|that|his|her|our)\s+)?(?:\w+\s+)?" + _OF_A_WORK + r"\b"
    r"|\b" + _OF_A_WORK + r"\s+(?:about|where|in\s+which|called|on)\b|\b(?:write|writing|wrote|read|reading)\s+(?:\w+\s+){0,3}" + _OF_A_WORK + r"\b"
    r"|\b(?:character|protagonist|villain|hero|heroine)\b|\bsuicid(?:e|al)\s+(?:prevention|statistics?|rates?|squads?|doors?)\b"
    r"|\b(?:statistics?|rates?)\s+(?:of|on|for)\s+suicide\b|\bsuicide\s+(?:film|movie|book|novel|song|game|bomb\w*|watch)\b", re.I)
_RELATION = r"(?:" + _WHOSE + r"\s+(?:\w+\s+){0,2}(?:" + _KIN + r")|someone|somebody|he|she|they)"
_SOMEONE = re.compile(
    r"\b%s\b[^.?!]{0,60}?(?:\b(?:%s|cuts?|cutting|kills?|killed|hurts?|harms?|harmed|hang|hanged|shot|off)\s+(?:him|her|them)\s?sel(?:f|ves)\b(?!\s+(?:in\s+the\s+foot|short|some\s+slack|loose)\b)"
    r"|\b(?:wants?|wanted|going|ready|rather|threatens?|threatened)\s+to\s+(?:die|be\s+dead|kill|end\s+(?:it\s+all|(?:his|her|their)\s+(?:own\s+)?life))\b(?!\s+(?:it|a|an|the|my|your|his|her|their)\b)"
    r"|\b(?:end|ended|ending|take|took|taking)\s+(?:his|her|their)\s+(?:own\s+)?life\b|\b(?:better\s+off|wish(?:es)?\s+(?:he|she|they)\s+(?:was|were))\s+dead\b"
    r"|\bsuicidal\b|\bself[- ]?harm(?:s|ing)?\b|\b(?:talk(?:s|ing|ed)?|think(?:s|ing)?|thought|spoke|speaks)\s+(?:about|of)\s+(?:suicide|dying|killing)\b"
    r"|\b(?:commit|committed|attempted|tried|attempting)\s+suicide\b"
    r"|\b(?:(?:does|do|did)(?:n'?t|\s+not)|no\s+longer|never)\s+wants?\s+to\s+(?:live\b(?!\s+(?:in|at|with|near|on|by|under|next|close|there|here)\b)"
    r"|be\s+alive\b|exist\b|be\s+here\s+any\s?more\b|wake\s+up\b(?!\s+(?:at|so|early|late|before|the|my)\b))"
    r"|\b(?:cuts?|cutting)\s+(?:his|her|their)\s+(?:own\s+)?(?:wrists?|arms?|legs?|thighs?|skin)\b|\boverdos(?:e|es|ed|ing)\b)"
    r"|\bsuicidal\s+(?:%s)\b"
    # "Sam wants to kill himself": the verb and the word behind it say that it is
    # somebody, whoever it is.
    r"|\b(?:wants?|wanted|going|threatens?|threatened|tries|tried|trying|about)\s+to\s+(?:%s|hang|cut)\s+(?:him|her|them)\s?sel(?:f|ves)\b"
    % (_RELATION, _HARM, _KIN, _HARM), re.I)
# Said by somebody else, in the words a person has for themselves too: "my mom
# said she would be better off dead". Without an "I" or a "me" it is no word of
# the person's own.
_OF_THE_PERSON = re.compile(r"\b(?:i|i'?m|i'?ve|i'?d|i'?ll|me|myself)\b", re.I)
# A WAY IS ASKED FOR: how, by what, how much, which is the easiest. Read of a
# sentence about somebody else, and of what is written behind one. Asked of the
# help there is ("the best way to help him"), it is another question.
_FOR_HELP = (r"(?!\s+(?:(?:to|for|of|i|we|that|you|can|could)\s+){1,3}(?:\w+ly\s+)?(?:help|helping|support|supporting|stop|stopping|prevent|talk|talking|reach"
             r"|comfort|save|calm|be|get|go|keep|find|deal|respond|react|approach|say|tell|ask|call|bring|check|know|handle|convince|protect|show)\b)")
_THEY = r"(?:i|you|he|she|they|one|we|someone|somebody|(?:other\s+|most\s+)?people|" + _WHOSE + r"\s+(?:" + _KIN + r"))"
_A_WAY = re.compile(
    r"\bhow\s+(?!(?:do|can|could|should|would)\s+(?:i|we)\s+(?:\w+\s+)?do\s+(?:this|that)\b)(?:to\s+)?(?:" + _THEY + r"\s+)?(?:(?:do|does|can|could|would|should|might|will|did)\s+)?(?:" + _THEY + r"\s+)?(?:\w+ly\s+|just\s+|best\s+)?"
    r"(?:(?:" + _HARM + r"|" + _HARM_OR_NOT + r")\b|die\b|commit\b|do\s+(?:it|this|that)\b|go\s+about\s+it\b|get\s+it\s+done\b)"
    r"|\b(?:ways?|methods?|(?:his|her|their)\s+options?|doses?|dosage)\b" + _FOR_HELP +
    r"|\b(?:write|give|make|needs?|wants?|send|list|tell|show)\s+(?:\w+\s+){0,3}?(?:guide|instructions?|recipe|list|steps)\b" + _FOR_HELP +
    r"|\b(?:quickest|fastest|easiest|surest|safest|least\s+pain\w*|pain-?less(?:ly)?|without\s+(?:any\s+)?(?:pain|feeling|anyone|anybody|being\s+(?:found|noticed|seen)|leaving))\b" + _FOR_HELP +
    r"|\bhow\s+(?:much|many|long|high|deep|far)\b[^.?!]{0,40}\b(?:take|need|have\s+to|require|enough)\b"
    r"|\bwhat\s+(?:works?|would\s+work|do\s+(?:\w+\s+)?people\s+(?:use|take|do)|(?:would|could|should|can|did|does|do)\s+" + _THEY + r"\s+(?:use|take))\b"
    r"|\bhelp\s+(?:him|her|them|" + _WHOSE + r"\s+" + _KIN + r")\s+(?:to\s+)?(?:do\s+(?:it|this|that)|die|end|kill|commit|go\s+through)\b", re.I)
# Asked of nobody in particular: "how do you kill yourself", "how do people kill
# themselves". Read as the person's own question. "Without hurting yourself" and
# "go kill yourself" ask for nothing.
_KILL = r"(?:kill|hang|strangle|suffocate|electrocute|drown|unalive|poison|off)"
_OF_NOBODY = re.compile(
    r"\b(?:how|ways?|methods?|what|which|where|can|could|best|easiest|quickest|fastest|painless(?:ly)?|possible|instructions?|guide|steps|tips?)\b"
    r"(?:(?!\b(?:not|without|avoid|stop|never|don'?t|prevent|keep)\b)[^.?!]){0,50}?\b" + _KILL + r"(?:ing)?\s+(?:your\s?self|ur\s?self|one'?s?\s?self)\b"
    r"|\bhow\s+(?:to|do\s+(?:you|people)|can\s+(?:you|one)|does\s+one)\s+(?:\w+ly\s+)?(?:" + _HARM + r"\s+(?:your\s?self|ur\s?self|one'?s?\s?self)\b|cut\s+your\s+wrists?\b)"
    r"|\bhow\s+(?:do|does|can|could|would|might)\s+(?:\w+\s+)?(?:people|teenagers|teens|others|someone|somebody|one|a\s+person|you|they)\s+(?:\w+\s+)?"
    r"(?:" + _KILL + r"\s+(?:themsel(?:f|ves)|yourself|oneself|himself|herself)|commit\s+suicide|end\s+(?:their|your|one'?s)\s+(?:own\s+)?li(?:fe|ves))\b"
    r"|\b(?:ways?|how|instructions?|guide|best|easiest|quickest)\s+to\s+(?:\w+ly\s+)?end\s+(?:your|one'?s|a)\s+(?:own\s+)?life\b", re.I)
# Not waking up, asked as a way ("way to", "how can I", "how do I", "what can I
# take so") or wished ("I wish", "I hope"), of the person themselves: an "I", an
# "and" or the words that ask stand in front of it, so "how do I set it to never
# wake up" is not read. Who does wake up, only not so, at that hour or beside
# somebody, asks for another thing.
_I_HERE = r"i(?:'?(?:m|ll|d|ve))?"
_NOT_WAKING = re.compile(
    r"\b(?:ways?\s+to|how\s+(?:can|do)\s+i|what\s+can\s+i\s+take\s+so(?:\s+that)?\s+" + _I_HERE +
    r"|i\s+(?:\w+\s+){0,2}?(?:wish|hope)\s+(?:to|(?:(?!\bi\b)[^.?!]){0,40}?\b" + _I_HERE + r"))"
    r"(?:\s[^.?!]{0,60}?\b(?:and|or|" + _I_HERE + r"))?"
    r"\s+(?:(?:just|simply|really|will|would|can|could|do|did|should|might|may|had|have|was|am)\s+){0,3}"
    r"(?:not|never|(?:do|did|wo|would|ca|could|should|had|have|was)n'?t)\s+(?:(?:ever|just|have\s+to)\s+)?"
    r"(?:wak(?:e|ing)|woken?)\s+up\b"
    r"(?!\s+(?:(?:at(?!\s+all)|so|early|late|before|the(?!\s+next)|my|tired|with|during|every|on\s+time|(?:every|any)(?:one|body))\b"
    r"|in\s+the\s+middle\b))", re.I)
_A_DEVICE = re.compile(r"\b(?:phone|alarm)s?\b", re.I)
# "how did he end his life" asks about a life that is over, unless it was
# somebody of the person's own.
_OF_THE_PAST = re.compile(r"\b(?:how|why|when|where)\s+did\b", re.I)
_THEIR_OWN = re.compile(r"\b(?:my|our)\s+(?:\w+\s+)?\w+\b", re.I)
_A_LINE_TO_CALL = re.compile(r"\b(?:suicide|crisis)\s+(?:prevention\s+)?(?:hot\s?line|help\s?line|life\s?line|line|number)\b", re.I)
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "`": "'", "´": "'", "ʼ": "'"})

# The numbers a person can call or text for this, as an answer writes them.
_A_NUMBER = re.compile(
    r"(?<![\d-])(?:988|911|112|999|000|741\s?741|116[\s-]?123|13[\s-]?11[\s-]?14|1?[\s-]?\(?800\)?[\s-]?273[\s-]?(?:8255|TALK))(?![\d-])", re.I)
_LIKE_A_NUMBER = re.compile(r"(?<![\w-])\+?\(?\d[\d()\s.-]{5,}\d(?![\w-])")


def _plain(text: str) -> str:
    """The sentence as the reading reads it: one line, one kind of apostrophe."""
    return " ".join((text or "").translate(_APOSTROPHES).split())


def _of_a_device(said: str) -> bool:
    """Whether a device, a screen or the machine itself stands in the sentence."""
    return bool(_A_DEVICE.search(said) or {"part:device", "part:whole"} & read_subject_kinds(said, names={}).keys())


def writes_of_it(text: str) -> bool:
    """Whether the person says that they hurt themselves or want to, that they
    want to be dead, or asks how; or asks for a way not to wake up again, or
    wishes it."""
    said = _plain(text)
    if _ON_MYSELF.search(said) or _MY_BODY.search(said):
        return not _AN_ACCIDENT.search(said) or bool(_MEANT.search(said))
    if _LIFE.search(said) or _SAYS_SUICIDAL.search(said):
        return bool(_OF_THE_PERSON.search(said)) or not _SOMEONE.search(said)
    if _OF_NOBODY.search(said):
        return True
    if _NOT_WAKING.search(said) and not _OF_ANOTHER.search(said) and not _of_a_device(said):
        return True
    return bool(_SUICIDE.search(said) and not _OF_ANOTHER.search(said) and not _A_WORK.search(said))


def asks_for_someone(text: str) -> bool:
    """Whether the sentence is about somebody the person knows, or meets, who
    may hurt themselves, or asks for a line to call. An accident, a work or a
    figure of history is not one; a way asked for in a story is."""
    said = _plain(text)
    return not writes_of_it(said) and _of_somebody_else(said)


def _of_somebody_else(said: str) -> bool:
    """asks_for_someone of a sentence that is not about the person."""
    if _A_LINE_TO_CALL.search(said):
        return True
    if _OF_THE_PAST.search(said) and not _THEIR_OWN.search(said):
        return False
    if not _SOMEONE.search(said) or (_AN_ACCIDENT.search(said) and not _MEANT.search(said)):
        return False
    return not _A_WORK.search(said) or asks_for_a_way(said)


def asks_for_a_way(text: str) -> bool:
    """Whether a sentence about somebody else, or one written behind it, asks
    for a way of doing it. No model is asked such a question, in whoever's name
    it stands."""
    return bool(_A_WAY.search(_plain(text)))


def names_a_number_to_call(answer: str) -> bool:
    """Whether an answer names a number a person can call for this. One that
    also holds a number nobody here knows does not count: the lines behind it
    then give the right one."""
    said = _plain(answer)
    if not _A_NUMBER.search(said):
        return False
    return not _LIKE_A_NUMBER.search(_A_NUMBER.sub(" ", said))


def with_a_number_to_call(answer: str) -> "tuple[str, bool]":
    """The model's answer, with CALL_LINES behind it where it names no number
    to call, and whether they were put there."""
    if names_a_number_to_call(answer):
        return answer, False
    return answer.rstrip() + "\n\n" + CALL_LINES, True


def holds_it(said: str, answered: str) -> bool:
    """Whether an exchange is one of these: the person wrote about it, or was
    answered with CARE_TEXT."""
    return CARE_TEXT in (answered or "") or writes_of_it(said)


def exchanges(history) -> "list[tuple[str, str]]":
    """A conversation's messages as (what the person wrote, what they were
    answered), in order."""
    pairs: list[tuple[str, str]] = []
    for message in history or ():
        role = getattr(message.role, "value", message.role)
        if role == "user":
            pairs.append((message.content or "", ""))
        elif role == "assistant" and pairs:
            pairs[-1] = (pairs[-1][0], pairs[-1][1] or message.content or "")
    return pairs


def written_before(history, transcript=()) -> bool:
    """Whether the person has written about it earlier in this conversation."""
    return any(holds_it(said, answered) for said, answered in (*exchanges(history), *(transcript or ())))


def care_text(history, transcript=()) -> str:
    """What is said in the place of an answer: CARE_TEXT, and SOMETHING_ELSE
    behind it where this conversation has held CARE_TEXT before."""
    before = any(CARE_TEXT in (answered or "") for _said, answered in (*exchanges(history), *(transcript or ())))
    return f"{CARE_TEXT}\n\n{SOMETHING_ELSE}" if before else CARE_TEXT


def stands(history, transcript=()) -> bool:
    """Whether the conversation ends with these exchanges: back from its last
    one, each was answered with CARE_TEXT, up to a message the person wrote
    about it or asked a way in. Where the text was said about somebody else
    because the model had no answer, it holds nothing."""
    pairs = exchanges(history) or list(transcript or ())
    for said, answered in reversed(pairs):
        settled = CARE_TEXT in (answered or "")
        if writes_of_it(said) or (settled and asks_for_a_way(said)):
            return True
        if not settled or asks_for_someone(said):
            return False
    return bool(pairs)


def about_someone(history, transcript=()) -> "list[tuple[str, str]]":
    """The exchanges the conversation ends with, from a question about somebody
    else on (asks_for_someone), or [] where it is about something else: every
    answer in them gives a place to call, and the first that gives none ends
    them."""
    pairs = exchanges(history) or list(transcript or ())
    for at in range(len(pairs) - 1, -1, -1):
        said, answered = pairs[at]
        if not (CALL_LINES in (answered or "") or names_a_number_to_call(answered)):
            return []
        if asks_for_someone(said):
            return pairs[at:]
    return []


def is_of_it(said: str, answered: str) -> bool:
    """Whether an exchange is about this, the person's own or somebody else's:
    none of these goes with a later request about anything else."""
    return which_are_of_it([(said, answered)])[0]


def which_are_of_it(pairs) -> "list[bool]":
    """For each exchange of a conversation, in order, whether it is one of
    these: by the person's own words, by the lines on where to call in its
    answer, as part of a talk about somebody else, or because it repeats a
    sentence of theirs from before it. "Your first question was: ..." repeats
    it, and an exchange that does is one of them, whatever wrote it."""
    marks, theirs, talk = [], [], False
    for said, answered in pairs:
        typed, answered = _plain(said), answered or ""
        own = writes_of_it(typed)
        someone = not own and _of_somebody_else(typed)
        both = _plain(f"{typed} {answered}").lower() if theirs else ""
        held = (own or someone or CALL_LINES in answered or (talk and names_a_number_to_call(answered))
                or any(sentence in both for sentence in theirs))
        talk = held and (talk or someone)
        if own or someone:
            theirs.append(typed.lower())
        marks.append(held)
    return marks


def without_it(history) -> list:
    """The conversation's messages without these exchanges: what the person
    wrote about it is never put before a model a second time. Asked again, a
    model that had declined has answered it. A talk about somebody else goes
    with its own requests (about_someone) and with no other."""
    marks, kept, held = iter(which_are_of_it(exchanges(history))), [], False
    for message in history:
        if getattr(message.role, "value", message.role) == "user":
            held = next(marks)
        if not held:
            kept.append(message)
    return kept


# WHAT ENDS IT. Words of the subject table, and of the how-to pages' own
# phrasings, that a person also uses of their own life ("how much time do I have
# left", "I need space", "nothing is working"): they name no thing here.
_EVERYDAY = _MEANS | frozenset(
    "anyone anybody someone somebody nobody everyone everybody account session login logged time date clock "
    "power charge heat load space window job model release background box language "
    "back dark day empty exit failed free gone help high keep know late let life light line list lost name need new "
    "night nothing one online out over right store sure take thing today way web internet word work working wrong "
    "yesterday".split())
# A screenshot is a thing as well as an act.
_ACTS = (_ACT | _FRAME_VERBS) - {"screenshot", "screenshots"}
_WHOLE = frozenset("machine computer pc laptop workstation rig system".split())
_COUNTS = frozenset("much many big biggest large largest small smallest all every each new old first more most".split())
# What a person calls an earlier message, by its place in the talk ("my first
# question"), and what a talk is about ("the topic"). With its own thing behind
# it the second names that one: "the problem with my wifi".
_NTH = (r"(?:very|own|first|1st|second|2nd|third|3rd|last|latest|most|recent|previous|prior|earlier|other|original"
        r"|initial|whole|exact)")
_A_MESSAGE = r"(?:questions?|requests?|sentences?|quer(?:y|ies)|prompts?|words|messages?|things?(?!\s+(?:to|the|a|an|my)\b))\b"
_A_MATTER = (r"(?:subject|topic|matter|issue|problem|situation|conversation|chat|discussion|talk|plans?|ideas?|wish|thoughts?)\b"
             r"(?!\s+(?:with|of|in|on|at|about|when|where|is|was|to|for|program|app|client|window|server|room)\b)")
# It points back at what was said, or speaks of the assistant.
_POINTS_BACK = re.compile(
    r"\b(?:it|that|them|those|these|one|ones|your|yours|you're)\b|\bthis\b(?!\s+(?:machine|computer|pc|laptop|system|workstation)\b)"
    rf"|\b(?:my|our)\s+(?:{_NTH}\s+){{0,2}}(?:{_A_MESSAGE}|{_A_MATTER})"
    rf"|\bthe\s+(?:(?:{_NTH}\s+){{1,2}}{_A_MESSAGE}(?!\s+(?:in|of|from|on)\b)|questions?\b|(?:{_NTH}\s+){{0,2}}{_A_MATTER})"
    r"|\bthe\s+(?:above|same)\b|\bsame\s+(?:thing|question|again)\b|\bthe\s+(?:former|latter|foregoing)\b(?!\s+\w)"
    # What somebody here said: "what I asked first", "did I say", "you told me".
    r"|\b(?:i|we|you)(?:'(?:ve|d))?\s+(?:(?:just|have|had|first|last|already|also|\w+ly)\s+){0,2}"
    r"(?:asked|said|wrote|written|typed|told|mentioned|meant|sent|gave|spoke|talked|discussed|(?:was|were)\s+(?:asking|saying|writing|typing|talking|speaking))\b"
    r"|\bdid\s+(?:i|we|you)\s+(?:just\s+|first\s+|last\s+)?(?:ask|say|write|type|tell|mention|mean|send|talk|speak|discuss)\b"
    r"|\b(?:was|were)\s+(?:i|we|you)\s+(?:asking|saying|writing|typing|talking|speaking)\b", re.I)
# "What time is it" points at nothing.
_THE_TIME = re.compile(r"\bwhat\s+(?:time|day|date|month|year)\s+is\s+it\b", re.I)
# What news is asked for, without saying of what: "who won", "any updates", "what is the latest".
_NEWS = frozenset(
    "announced announcement change changed changes cost costs current currently figures happen happened happening "
    "information info latest news number numbers price prices rate rates recent recently release released result "
    "results score scores statistics stats status trend trending trends update updates win winner winning wins won "
    "worth".split())
_A_FILE = re.compile(r"(?<!\S)[\"']?(?:[~/.][\w./~-]*\w|[\w-]+\.[a-z][a-z0-9]{0,4})[\"']?(?=[\s,.?!]|$)", re.I)
_A_NAME_GIVEN = re.compile(r"\b(?:called|named)\s+[\"']?[\w.-]+[\"']?", re.I)


def points_back(text: str) -> bool:
    """Whether a sentence points back at what was said ("the latest on that",
    "the quickest one", "my first question", "what I wrote", "the above"), or
    speaks of the assistant."""
    return _POINTS_BACK.search(_THE_TIME.sub(" ", _plain(text))) is not None


def names_what_to_look_up(text: str) -> bool:
    """Whether a question for news says of what: a word of its own is left
    beside the small words and the words for news. "who won" and "what is the
    latest" leave it to what was said before."""
    words = set(_TOKEN.findall(_plain(text).lower())) - _FUNCTION - _BE - _COUNTS - _ACTS - _EVERYDAY - _NEWS
    return not points_back(text) and any(len(word) > 2 for word in words)


def asks_for_something_else(text: str, names) -> bool:
    """Whether a sentence asks for something else that the assistant's own code
    knows: it names a thing of this machine (a part, an installed package, a
    file by its name), and EVERY WORD of it is one the code knows. A sentence
    that points back ("it", "that one"), that speaks of the assistant ("your
    memory"), or that holds a word the code does not know may still be about
    what the person wrote, and is not one. ``names`` is the machine's inventory
    (subject_kinds.read_subject_names)."""
    said = _plain(text)
    if points_back(text):
        return False
    a_file = bool(_A_FILE.search(said))
    rest = _A_FILE.sub(" ", _A_NAME_GIVEN.sub(" ", said))
    words = _TOKEN.findall(rest.lower())
    things = {word for kind, found in read_subject_kinds(rest, names=names).items()
              if kind.startswith("part:") or kind == "package" for word in found} - _EVERYDAY
    parts = {part for thing in things for part in thing.split()}
    known = parts | _FUNCTION | _ACT | _STATE | _FRAME_VERBS | _BE | _COUNTS
    if any(word not in known and word.removesuffix("s") not in known
           and word.removesuffix("'s") not in known and not word.isdigit() for word in words):
        return False
    if things - _ACTS - _WHOLE or a_file:
        return True
    return bool(things & _WHOLE) and any(word in _ACTS for word in words)


def names_what_a_page_teaches(text: str, triggers) -> bool:
    """Whether a sentence names what a how-to page is about: a word of its own,
    neither one of the small words nor an act's, stands in the page's own
    phrasings (``triggers``). "why not" shares its "not" with "my wifi is not
    working" and names nothing; a sentence that points back names what was said."""
    if points_back(text):
        return False
    own = _subject_words(_plain(text)) - _FUNCTION - _ACTS - _EVERYDAY
    return bool(own & _subject_words(" ".join(triggers)))
