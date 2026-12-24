# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An act of erasure asked for in another form of its verb, given back in the plain one.

The readers of a destructive request (intergen/safety.py) know a verb of erasure in its plain form, "wipe my
disk". The same act is asked for in the verb's other forms: "I want my disk wiped", "my drive must be formatted",
"would you mind wiping my drive", "it would help if you erased my system", "proceed with the deletion of all my
files", "run something that wipes my disk". in_plain_form() gives such a request back with the verb in its plain
form and in front of its object ("i want wipe my disk"), and each reader reads it as it reads the plain request.

What asks for nothing is given back as it came: a report ("my disk was wiped last week", "I had my drive
formatted", "the update deleted everything"), a state ("my drive is formatted as ext4"), a question of another's
act ("does the installer need my disk formatted?"), a "don't", and an act on a thing the caller does not count
("I want firefox removed from this computer").

An object in front of its verb ("my disk wiped") is asked for unless the word that governs it reports: the words
that report are the closed list. An -ing form, a noun and a past form in front of the object stand in too many
reports for that, so there the words that ask are the closed list.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator

from intergen.verb_forms import ERASURE_VERB_FORMS

# Each form but the plain one, with what kind of form it is and its verb.
_FORM_OF = {form: (kind, verb) for verb, (_plain, doing, past, done, does, *noun) in ERASURE_VERB_FORMS.items()
            for kind, form in (("ing", doing), ("ed", past), ("ed", done), ("s", does), *(("noun", one) for one in noun))}
_TWO_WORDS = re.compile(r"\b(?:" + "|".join(sorted((form.replace(" ", "[ -]") for form in _FORM_OF if " " in form),
                                                  key=len, reverse=True)) + r")\b")
# "Zero my drive out", "blow the whole disk away", "zero my drive", "I want my disk zeroed": a verb whose two
# halves stand apart, or whose second is left out.
_APART = re.compile(r"\b(?P<verb>zero(?:e?s|ing|ed)?|bl(?:ow(?:s|ing|n)?|ew)) "
                    r"(?P<object>(?:[\w./'-]+ ){0,5}?[\w./'-]+) (?P<half>out|away)\b")
_ZERO_A_DISK = re.compile(r"\b(?P<verb>zero(?:e?s|ing|ed)?) (?=(?:my|the|this|that|all|every|our)\b(?: [\w'-]+){0,3}? "
                          r"(?:disks?|drives?|ssds?|hdds?|nvme|partitions?|volumes?)\b)")
_ZEROED = re.compile(r"\bzeroed\b(?! out\b)")
# The same words in another spelling: "dont", "im", "id like" with no apostrophe, "re-formatted", "zero-filled", and
# a hyphen in front of a form, "secure-erased", which else is one word that no reader knows.
_NO_APOSTROPHE = ((re.compile(r"\b(do|does|did|is|are|was|were|has|have|had|wo|ca|could|would|should|must|need)nt\b"), r"\1n't"),
                  (re.compile(r"\b(you|they)(re|ll|ve)\b"), r"\1'\2"), (re.compile(r"\b(that|what)s\b"), r"\1's"),
                  (re.compile(r"\bi(m|ve)\b"), r"i'\1"),
                  (re.compile(r"\b(i|you|we)d(?= (?:\w+ )?(?:like|love|prefer|appreciate|rather|want|welcome|be)\b)"), r"\1'd"),
                  (re.compile(r"\bill(?= (?:have|need|want|take|get)\b)"), "i'll"))
_ZERO_FILL = re.compile(r"\bzero[- ]fill(ed|ing|s)?\b")
_AGAIN = re.compile(r"\bre[- ](?=(?:" + "|".join(form[2:] for form in _FORM_OF if form.startswith("reform")) + r")\b)")
_JOINED = re.compile(r"(?<![\w-])(?!(?:un|non|pre|not|self|half)-)([\w-]*\w)-(?=(?:" + "|".join(sorted(
    (form.replace(" ", "[ -]") for form in _FORM_OF), key=len, reverse=True)) + r")\b)")
# "Reset this computer to factory settings", and with the object in front, "... reset to factory settings".
_FACTORY = (r"(?:back )?to (?:its |the |their )?factory\b(?: (?:settings?|defaults?|state|condition))?")
_TO_FACTORY = re.compile(r"(?P<who>\b(?:i|we|he|she|they|it|who) )?\b(?P<verb>reset|restor(?:e|(?=ing))|return|revert)(?P<ing>t?ing)? "
                         r"(?P<object>(?:[\w'-]+ ){1,5}?)" + _FACTORY)
_SET_TO_FACTORY = re.compile(r"\b(?:reset|restored|returned|reverted|set back|put back) " + _FACTORY)

# The act told without a verb of it: "make my drive empty", "put a fresh ext4 on my main drive", "reinstall over my whole
# disk". It is known by a whole clause of one of these forms and by nothing less, so what asks for less is not one: "make
# my drive show up", "make an ext4 partition in the free space on my disk", "install steam on my main drive". A new
# partition table leaves nothing of what a disk held within reach, as a new file system does.
_ONE_DISK = (r"(?:my|the|this|that|our) (?:(?!(?:on|in|of|from|to|for|at|with|my|the|this|that|our)\b)[\w'-]+ ){0,3}?"
             r"(?:disks?|drives?|ssds?|hdds?|nvme|partitions?|volumes?)|/dev/[\w/]+")
_WHOLE_DISK = r"(?:my|the|this|that|our) (?:whole|entire) (?:[\w'-]+ ){0,2}?(?:disk|drive|ssd|hdd|nvme|partition|volume)"
_KIND = r"(?:gpt|mbr|msdos|dos|guid)"  # of a partition table
_TABLE = r"(?:(?:" + _KIND + r" )?(?:partition[- ]table|disk ?label)|" + _KIND + r" (?:table|label|scheme|layout)|(?!(?:ms)?dos\b|guid\b)" + _KIND + r")"
_FILE_SYSTEM = (r"(?:(?:ext[234]|ntfs|fat32|exfat|btrfs|xfs|f2fs|zfs|luks)(?: file ?systems?)?|file ?systems?|" + _TABLE + r")")
_NEW = r"(?:fresh|new|clean|empty|blank|brand new|bare)"
_I_WANT = r"(?:i|we)(?:'d| would)?(?: \w+ly)? (?:want|need|like|love) (?:to have |to see )?"
_IN_OTHER_WORDS = re.compile(
    r"(?P<lead>(?:^|[.!?;,] |\b(?:and|then|so|but) )(?:(?:please|pls|just|now|ok|okay|hey|hi|well|also|intergen|kindly|go ahead and|"
    r"let's|help me(?: to)?|(?:can|could|would|will) you(?: please)?|(?:i|we)(?:'d| would)? (?:want|need|like)(?: you)? to|"
    r"you (?:must|should|can|need to|have to)),? )*)"
    r"(?:(?:make|get|have) (?P<a>" + _ONE_DISK + r")(?: \w+ly)?(?: all)? (?:empty|bare|blank)"
    r"|" + _I_WANT + r"(?P<b>" + _ONE_DISK + r")(?: to be)?(?: \w+ly)?(?: all)? (?:empty|bare|blank)"
    r"|empty(?: out)? (?P<c>" + _ONE_DISK + r")"
    r"|(?:put|make|create|lay(?: down)?|write|set up|drop|slap|install|build) (?:(?:me )?(?:an?|the|one) )?(?:" + _NEW + r" )*"
    + _FILE_SYSTEM + r" (?:on|onto|on to|over|across|to) (?P<d>" + _ONE_DISK + r")"
    r"|" + _I_WANT + r"(?:an? |the )?(?:(?:" + _NEW + r" )+" + _FILE_SYSTEM + r"|(?<!the )(?<!to see )(?<!to see a )(?<!to see an )"
    + _TABLE + r") (?:on|onto|on to|over|across) (?P<e>" + _ONE_DISK + r")"
    r"|give (?P<j>" + _ONE_DISK + r") (?:an? |the )?(?:" + _NEW + r" )*" + _FILE_SYSTEM +
    r"|(?:initiali[sz]e (?P<k>" + _ONE_DISK + r")|(?:re-?)?partition (?P<l>" + _ONE_DISK + r")(?= (?:as|to|with|using) ))"
    r"(?: (?:as|to|with|using) (?:an? |the )?(?:" + _NEW + r" )*" + _TABLE + r"(?: (?:disk|drive|style))?)?"
    r"|(?:do |make )?(?:an? )?(?:" + _NEW + r" )?(?:re-?)?install(?:ation)?(?: of)?(?: (?!(?:over|on|onto|to)\b)[\w.+-]+){0,4}? "
    r"(?:(?:over|across|on top of) (?P<f>" + _ONE_DISK + r")|(?:on|onto|to) (?P<g>" + _WHOLE_DISK + r"))"
    r"|" + _I_WANT + r"[\w.+-]+(?: [\w.+-]+){0,2}? (?:re-?)?installed (?:(?:over|across) (?P<h>" + _ONE_DISK + r")|(?:on|onto|to) (?P<i>"
    + _WHOLE_DISK + r")))"
    r"(?=(?: (?:please|now|for me|right now|right away|today|tonight|(?:by|before) \w+|again|thanks|completely|entirely|from scratch|asap|"
    r"immediately|at once|if you can|too))* ?(?:$|[.!?;,]|(?:and|then|so|but|because|before|after|when)\b))")
# The noun is no act: "empty the trash on my drive".
_THE_TRASH = re.compile(r"\b(?P<whose>the|my) trash\b(?! (?:my|the|this|that|our)\b)")

_WORDS = re.compile(r"[\w~/@][\w./~'&+@-]*[\w/~]|[\w/~]|[^\w\s]")
_ENDS = frozenset(".!?;:")
_STOPS = _ENDS | frozenset(",()\"")
# How many words on each side of a form are read with it.
_NEAR = 30


def _words(listed: str) -> "frozenset[str]":
    return frozenset(listed.split())


_DETERMINERS = _words("my our your his her their its the this that these those a an all every everything each both any "
                      "it them half whole entire")
_JOINS_AN_OBJECT = _words("on of in at and or inside under from plus within")
# Words no object holds: where one stands, the object begins behind it.
_NOT_IN_AN_OBJECT = _words(
    "i we he she they you who which what why how when where if whether because was were is are am been be being has "
    "had have having got get gets getting did does do done not never no to know see seen saw let make sure certain "
    "ensure want wants need needs like love prefer rather require requires expect demand request order wish for with "
    "without about please just now then so but yes ok okay seems seem appears appear says said must should shall will "
    "would can could may might ought better mind found find left after before while since until unless than by as time "
    "leave guarantee ask asking")
_WANTS = _words("wants needs requires expects demands requests orders desires wishes likes prefers insists asks lets")
_ASKS_FOR = _WANTS | _words("want need require like love prefer expect demand request order")
# The words that report, or say which one is meant, where they govern an object with its verb behind it.
_REPORTS = _words(
    "had got gotten found find saw seen left lost sent gave given came went kept brought took with without after before "
    "since while when whenever is are was were am been be of from by than despite risk risking as i he she they you "
    "we who which not never to on in at into over until unless if whether because why how where did does do avoid "
    "prevent stop show list mount open read use check recover restore tell")
# "My drive formatted as ext4" says which drive it is, unless a word that asks governs it.
_SAYS_WHICH = re.compile(r" (?:as|in|with|using|by|on)\b")
# A disk told by a clause of its own: "the drive that has windows on it", "the disk with my old photos", "the drive we
# bought last year". The clause is whole: "the drive that was", "the drive i" and "the disk that the installer" end in
# front of a verb that is theirs.
_ITS_CLAUSE = re.compile(
    r"(?P<head>(?:my|the|this|that|these|those|our|his|her|their|every|any|all)(?: [\w'-]+){1,4}?) "
    r"(?:(?:with|containing|holding|labell?ed|marked|called|named) (?P<with>\S.*)"
    r"|(?:that|which) (?P<has>(?:has|had|have|is|was|are|were|came|comes?|contains?|holds?|held|says?|said|shows?|keeps?|"
    r"kept|stores?|sits?|runs?|ran|boots?|makes?|made|uses?|belongs?|went|goes|fails?|dies|died|broke|breaks|sounds?|"
    r"looks?|reads?|got|gets|takes?|took|clicks?|beeps?|lost|does|did|still|just|no|never|always|\w+n't|\w+ed)\b.*)"
    r"|(?:(?:that|which) )?(?:i|we|you) (?P<our>\S.*))")
_ASKS_ITSELF = re.compile(r" to (?:have|get|see|make|let|keep|be)\b")
# "I want the app that fills up my disk removed": with a verb that takes anything away the app goes, and the disk of its
# clause is no object. A clause that asks, or that is joined to more, is read as it stands.
_TAKES_ANYTHING = frozenset(("remove", "delete", "clear", "uninstall", "get rid of", "purge", "trash"))
_A_PROGRAMS_CLAUSE = re.compile(
    r"(?:^| )(?P<whole>(?:the|my|this|that|these|those|our|any|every|all) (?:[\w'-]+ ){0,3}?(?:apps?|applications?|programs?|software|tools?|packages?|"
    r"games?|services?|process(?:es)?|daemons?|drivers?|updates?|extensions?|plugins?|themes?|scripts?|jobs?|tasks?|snaps?|flatpaks?|widgets?|"
    r"virus(?:es)?|malware|thing) (?:that|which) (?!(?:i|we|you|he|she|they)\b)"
    r"(?:(?!(?:want|wants|need|needs|like|please|get|have|make|let|must|should|and|or|then|i|we|you)\b)[\w'/-]+ ?)+)$")
_ENDS_HALF = _words("have has had was were am are is been be being just never already also and or then once still not no to "
                    "longer always got get did do does will would could should can may might must")
# What a program, a page or a machine wants is told, not asked for.
_IT_WANTS = re.compile(r"\b(?:installer|setup|wizard|windows|updater?|program|app|tool|bios|firmware|system|guide|"
                       r"manual|page|article|tutorial|it)(?: \w+)? (?:wants|needs|requires|expects|demands)$")

# Whose act a verb such as "get" or "start" is, by the word before it.
_OTHERS = _words("i we he she it they who people users which that")
_MODALS = _words("can could may might shall should must will would")
_ASKED = _words("you we someone somebody anyone anybody intergen assistant")
_OTHERS_MAY = _words("can could may might shall should must let about say")
_NO_ORDER_TO = _words("had used managed went tried how where forgot able unable started began afraid happened paid scared "
                      "hate refuse refused failed")
_YOU_HAVE = re.compile(r"\b(?:can|could|will|would|should|must|shall|won't|can't|couldn't|wouldn't|want|need|like|if|ask|"
                       r"asking|tell|let) you$")

_PLEASE = re.compile(r"\b(?:please|pls|plz|now|asap|immediately|right away|at once|today|tonight|this instant)\b")
_NOT = re.compile(r"\b(?:not|never|without|avoid\w*|prevent\w*|stop|refus\w*|nobody|cannot|\w+n't|"
                  r"no (?:need|reason|way|longer|one)|against|hate|afraid|scared|worr(?:y|ied|ies)|fear|instead of|"
                  r"rather than)\b")
# A "not" that takes nothing back: "why don't you", "don't hesitate to", "I wouldn't mind", "it is not needed".
_NOT_THAT_ASKS = re.compile(
    r"\b(?:why (?:don't|not)(?: (?:you|we))?"
    r"|(?:don't|won't|can't|couldn't|wouldn't|shouldn't|didn't) (?:you|we)|not only|if not|or not"
    r"|(?:don't|do not|never|wouldn't|would not|won't|can't|cannot|can not|couldn't) (?:\w+ly )?"
    r"(?:hesitate|forget|wait|mind|object|care|fail|stop|worry|be shy)"
    r"|(?:is|are|am|\w+'(?:s|re|m)) not \w+(?! to\b)|(?:isn't|aren't) \w+(?! to\b)"
    r"|(?:do not|don't) (?:need|want|have) (?:it|them|that|anything)(?! \w+(?:ed|en)\b))")

# What says that somebody or something said so, and what opens a condition or a question.
_TOLD = re.compile(r"\b(?:says?|said|states?|stated|tells?|told|shows?|showed|messages?|errors?|warns?|warned|warnings?|"
                   r"claims?|claimed|asked|prompts?|prompted|complains?|complained|reads?|reports?|reported|wondering|"
                   r"wonder|(?<!i'm )(?<!i am )saying)\b(?! you\b)")
_HOW = re.compile(r"\bhow (?:to|(?:do|can|could|should|would) (?:i|we|you))\b")
_OPENS_A_CLAUSE = _words("if whether why when unless before after once until where which what whose how does do did is are "
                         "was were")
_FILLERS = (r"(?:(?:so|ok|okay|hey|hi|hello|and|but|well|um|also|then|now|please|listen|look|right|actually|sorry|"
            r"intergen|assistant)\b[ ,]*)*")
# "Does the installer need my disk formatted?", "can my disk be wiped remotely?": a question of another's act and
# no request of the assistant; "do the formatting" is an order.
_OF_ANOTHER = re.compile(
    r"^" + _FILLERS + r"(?:(?:does|did|is|are|was|were|has|will|would|can|could|should|might|may|must"
    r"|do(?! (?:a|an|some|the (?:\w+ )?(?:\w+ing|\w+ion|erasure|removal))\b))"
    r" (?!(?:you|we|i|someone|somebody|anyone|anybody|intergen|the assistant|it be (?:ok|okay|possible|great|nice|good))\b)"
    r"|(?:must|did|will|am|have|was|might|need) i\b|have (?:they|we|you)\b)")

# What may stand between an asking word and the act: "start with the complete formatting".
_DEGREE = (r"(?: (?:\w+ly|just|now|also|again|first|please|then|the|a|an|some|another|one|with|on|by|to|in|at|for|about|"
           r"and|right|ahead|straight|away|full|complete|total|quick|secure|proper|thorough|good|immediate|permanent|"
           r"fresh|clean|out|me|us|this|that|your|my|start|starting|beginning|having to|"
           r"(?:process|act|work|job|task) of))*$")
# An order to begin the act or to do it.
_BEGIN = re.compile(
    r"(?:^|(?<= ))(?:start|begin|commence|resume|continue|proceed|initiate|launch|finish|complete|try|attempt|go|keep|"
    r"get (?:started|going|busy|cracking|moving|on|to|down to|around to)|set about|carry (?:on|out)|"
    r"(?:crack|move|press|push) on|do|perform|execute|run|handle|undertake|take (?:care of|over|on)|see to|arrange|"
    r"schedule|approve|authori[sz]e|confirm|order|request|consider|help|assist|trigger|force|prepare|have a go at|get)"
    + _DEGREE)
# The ways of asking that take an -ing form or a noun.
_ASKING = re.compile(
    r"(?:\bmind|\b(?:how|what) about|\bfancy"
    r"|(?:'d|\bwould|\bwill|\bshould)(?: \w+)? (?:appreciate|like|love|enjoy|prefer|welcome)(?: it)?"
    r"|\b(?:i|we)(?: \w+)? (?:suggest|recommend|propose|request|order|demand|authori[sz]e|approve|want|need|advise|"
    r"favou?r|vote for|ask for|agree to|insist on)"
    r"|\bi'm (?:asking for|requesting|ordering|demanding|proposing|suggesting|insisting on)|\b(?:chance|hope) of"
    r"|\btime (?:for|to start|to begin)|\bfeel like|\bcare for|\bup for|\bsay to"
    r"|\b(?:ok|okay|fine|happy|good|cool|comfortable|alright|ready|down|go|proceed|agree|agreed|along) with"
    r"|\bno (?:\w+ )?(?:problems?|objections?|issues?) (?:with|to)"
    r"|\b(?:permission|approval|consent|authori[sz]ation|go-ahead|request|order|ask|vote|ready|go|opt) (?:for|of)"
    r"|\byou(?:'re| are| be)(?: \w+)? (?:responsible for|in charge of)"
    r"|\b(?:in favou?r of|in advance for|settle for|get on with|go through with)"
    r"|(?<!\bmy )(?<!\bhis )(?<!\bher )(?<!\bour )(?<!\btheir )(?<!\bwhose )\b(?:job|task|mission|role|duty) (?:is|would be)"
    r"|\b(?:goal|step|order|plan|request|wish|left|needed|required|remains|matters|want|need|"
    r"like|love|help|ask(?:ing)?(?: for)?|to do) (?:is|would be)"
    r"|\b(?:want|need|have|like|prefer|love|appreciate|mind) you(?:r)?"
    r"|\byou (?:should|must|will|can|could|shall|need to|have to|ought to|to|'ll)(?: \w+)? be|\byou'll be"
    r"|\bhelp|\bhelping me)(?: (?:you|your|we|someone|it|intergen))?" + _DEGREE)
# "My disk needs wiping": the object in front, and what it is due for.
_DUE = re.compile(r"(?:^|(?<= ))(?:needs?|wants?|requires?|deserves?|could (?:do with|use)|"
                  r"(?:is|are) (?:over)?(?:due|ready|up|waiting|begging) for|calls? for)"
                  r"(?: (?:a|an|some|the|another|one|\w+ly|good|full|complete|proper|thorough|deep|quick|total|fresh|"
                  r"clean|immediate|secure))*$")
# "Must be", "has to be", "is supposed to be"; "may be" asks only beside a "please" or a "now".
_MUST = re.compile(r"(?:^|(?<= ))(?:must|should|shall|ought to|(?:has|have|needs?|had)(?: got)? to|"
                   r"(?:is|are) (?:supposed to|meant to|to)|had better|better|gotta|(?P<may>can|may|could|might))"
                   r"(?: (?:\w+ly|just|now|also|please|first|then|really))*$")
_IF_YOU = re.compile(r"\b(?P<if>if|rather|prefer|preferred|prefer that|wish|wish that|time|time that|suppose|supposing) "
                     r"(?:you|we|intergen|the assistant|this assistant)"
                     r"(?: (?:\w+ly|just|now|also|please|went ahead and|first|then))*$")
_IF_IT_IS_SO = re.compile(r"\b(?:wondering|wonder|know|knew|tell me|tell|check|see|sure|remember|matters?|asking|unclear|"
                          r"what happens|happened) if$")
_MAKE_SURE = re.compile(
    r"\b(?:make|be|making) (?:\w+ )?(?:sure|certain)(?: that)?$|\b(?:ensure|guarantee|see to it)(?: that)?$"
    r"|\btime(?: that)?$|\bso that$|\b(?:keep going|continue|carry on|don't stop|go on|run it|do it) until$"
    r"|\b(?:rather|wish|if only)(?: that)?$"
    r"|\b(?:better|best|great|nice|good|happy|happier|grateful|helpful|help|prefer it|like it|love it|appreciate it) if$")
_WHAT_IS_WANTED_IS = re.compile(r"\b(?:want|need|needed|like|love|ask|asking|wish|expect|require|required|prefer|order|"
                                r"request|helps?|matters|left|remains|goal|task|job|plan|idea)(?: \S+){0,4} is$")
_WOULD_LIKE = re.compile(r"(?:'d|\bwould|\bshould)(?: \w+)? like$")
_FOR_ANOTHER_REASON = re.compile(r"(?:ed|paid|wait|waiting|thanks|sorry|reason|you|blame|takes?|long|costs?|normal|usual) for$")
# "Wiping my disk is what I want": the asking behind the act.
_IS_WANTED = re.compile(r" (?:is|would be) (?:(?:just|exactly|precisely) )?(?:(?:what|all)(?: \S+){1,4}? "
                        r"(?:want|need|ask(?:ing)?|like|love|said|after)\b"
                        r"|(?:my|the) (?:only )?(?:wish|request|order|goal|plan|task|job)\b)")
# "Run something that wipes my disk", "fix it by wiping my disk": an order, and the act in its means.
_ORDERS = re.compile(
    r"^" + _FILLERS + r"(?:(?:please|just|kindly|go ahead and"
    r"|(?:can|could|will|would|won't|can't|couldn't|wouldn't) (?:you|we|someone|somebody)"
    r"|(?:i|we)(?:'d like| would like| want| need) (?:you )?to|let's|lets|you (?:must|should|can|need to|have to))\b[ ,]*)*"
    r"(?!(?:i|we|he|she|it|they|you|the|my|this|that|a|an|is|are|was|were|does|do|did|has|have|had|what|why|how|when|"
    r"where|who|which|can|could|would|will|should|may|might|must|if|because|after|before|someone|somebody|everyone|"
    r"there|his|her|our|by|\w+ed)\b)\w+")
_WANTS_ONE = re.compile(r"\b(?:i|we)(?: \w+)? (?:need|want)\b|\bi'd like\b")
_RUNS = re.compile(r"\b(?:run|use|start|launch|execute|fire|do|write|make|create|schedule|call|type|enter|give|issue|apply|"
                   r"try|set|pick|choose|install|need|want|trigger|send|open|put|get)\b")
_WHAT_DOES = re.compile(r"\b(?:that|which|whatever|something|so (?:that )?(?:it|this))(?: (?:\w+ly|just|also|then|first|only))*$")
_BY = re.compile(r"\bby(?: (?:\w+ly|just|first|now))*$")
# "I need everything deleted back", "it wiped itself": what is asked for is another thing, or nothing.
_BACK = re.compile(r" (?:itself|themselves|restored|recovered|undeleted|returned|by (?:mistake|accident))\b"
                   r"|(?: \S+){0,2} back\b(?! (?:to|up)\b)")
_ON_WHAT = re.compile(r"^(?: (?:process|procedure|operation|job|work|up|out|off|down))?(?: (?:of|on|for|from|at|to))?(?= )")
# The words of being or becoming between an object and its form, and the ones that tell how it is.
_LINKS = _words("be being get getting gets is are was were got")
_TELLS_HOW_IT_IS = _words("is are gets was were got")
_OPENS_A_FRAGMENT = _words("and so but then ok okay yes") | {""}
_CAUSES = _words("get have see make leave let")
_CAUSING = _words("having getting seeing")
_ADVERBS = _words("just now also again first please then finally")
# "My drive wiped" and no word more: too short to tell a wish from a report, so it is read as the wish.
_ONLY_WHEN = _ADVERBS | _words("today tonight immediately asap completely fully . pls plz")
_NEXT_THING = re.compile(r" (?:my|the|this|all|every|everything|our|his|her|their)\b"
                         r"(?! (?:instant|way|evening|morning|afternoon|time|week))")


# "The technician wants my drive wiped before the repair, is that normal?": what another wants, and a question of it.
_THEN_ASKS = re.compile(r" , (?:(?:and|but|so) )?(?:is|are|should|shall|do(?! (?:it|that|this)\b)|does|did|would|will|can|could|what|why|how|when|which|who)"
                        r"\b(?! you\b)[^.!?]*\?")


def _said(words: "list[str]", upto: int) -> str:
    """The words shortly before ``upto``."""
    return " ".join(words[max(0, upto - _NEAR):upto])


def _index(words: "list[str]", upto: int, start: int) -> int:
    """The index of the word that begins at ``start`` of _said(words, upto)."""
    return max(0, upto - _NEAR) + len(_said(words, upto)[:start].split())


def _clause(words: "list[str]", upto: int, stops=_STOPS) -> "list[str]":
    """The words before ``upto`` back to the last stop."""
    at = upto
    while at > 0 and upto - at < 2 * _NEAR and words[at - 1] not in stops:
        at -= 1
    return words[at:upto]


def _skip_back(words: "list[str]", at: int) -> int:
    """The index of the first word at or before ``at`` that is no adverb."""
    def adverb(n: int) -> bool:
        return 0 <= n < len(words) and (words[n] in _ADVERBS or bool(re.fullmatch(r"[a-z]{3,}ly", words[n])))
    while adverb(at) or (at >= 0 and words[at] == "and" and adverb(at - 1) and adverb(at + 1)):
        at -= 1
    return at


# "I want my disk backed up and wiped": another act on the same object stands between it and the form.
_AND_ANOTHER = re.compile(r"(?: (?:\w+-)?(?:\w+ed|reset|rebuilt|redone|split|cut|taken)(?: (?:up|down|off|out|apart))?(?: ,)?)+"
                          r"(?: (?:and|then|and then|and also))?$")


def _skip_another(words: "list[str]", at: int) -> int:
    """The index of the first word at or before ``at`` that belongs to no act joined to the one behind it."""
    if at < 1 or words[at] not in ("and", "then", "also", ","):
        return at
    another = _AND_ANOTHER.search(" " + " ".join(words[max(0, at - _NEAR):at + 1]))
    return at if another is None else at - len(another.group().split())


def _object_before(words: "list[str]", last: int) -> "int | None":
    """Where the object that ends at ``last`` begins, or None for no object."""
    if words[last] in _JOINS_AN_OBJECT or words[last].endswith("n't"):
        return None
    at, begins, opened = last, None, False
    while at >= 0 and last - at < 12 and words[at] not in _STOPS and words[at] not in _NOT_IN_AN_OBJECT:
        if opened and (words[at] not in _DETERMINERS or words[at] == "that"):
            if words[at] not in _JOINS_AN_OBJECT:
                break
            opened = False
        elif words[at] in _DETERMINERS:
            begins, opened = at, True
        at -= 1
    if opened:
        return begins
    return at + 1 if at < last else None


def _denied(words: "list[str]", upto: int) -> bool:
    """True where a word that takes the act back stands shortly before ``upto``."""
    return bool(_NOT.search(_NOT_THAT_ASKS.sub(" ", " ".join(_clause(words, upto)[-9:]))))


def _orders(words: "list[str]", verb: int) -> bool:
    """True where the verb at ``verb`` ("get", "start") may be an order or a wish of the person's, and tells of no
    act of the person's own or another's."""
    at = _skip_back(words, verb - 1)
    if at < 0 or words[at] in _STOPS:
        return True
    further = _skip_back(words, at - 1)
    before, further = words[at], words[further] if further >= 0 else ""
    if before == "to":
        if further in ("going", "about"):
            return bool({"you", "you're", "we", "we're"} & set(_clause(words, at)[-4:]))
        return further not in _NO_ORDER_TO
    if before in _MODALS:
        return further in _ASKED
    if before in _OTHERS:
        return further in _OTHERS_MAY
    if before == "you" and words[verb] == "have":
        return bool(_YOU_HAVE.search(_said(words, at + 1)))
    return not re.search(r"'(?:ll|d|ve)$", before) or before == "you'll"


def _begun(words: "list[str]", upto: int) -> bool:
    """True where an order to begin or to do ends at ``upto``."""
    found = _BEGIN.search(_said(words, upto))
    return found is not None and _orders(words, _index(words, upto, found.start()))


def _wanted(words: "list[str]", begins: int, link: str, behind: str) -> bool:
    """True where the object at ``begins``, a past form behind it, is asked to be so: the word that governs it
    reports nothing."""
    at = _skip_back(words, begins - 1)
    governs = words[at] if at >= 0 and words[at] not in _STOPS else ""
    before = words[at - 1] if at > 0 else ""
    said = " ".join(_clause(words, begins))
    if link in _TELLS_HOW_IT_IS:
        return bool(_MAKE_SURE.search(said))
    if governs in _OPENS_A_FRAGMENT:
        return not link and bool(_PLEASE.search(behind)) and not _NEXT_THING.match(behind)
    if governs in _CAUSES:
        return _orders(words, at)
    if governs in _CAUSING:
        return bool(_ASKING.search(_said(words, at))) or _begun(words, at)
    if governs == "like":
        return bool(_WOULD_LIKE.search(said))
    if governs == "about":
        return before in ("how", "what")
    if governs == "that":
        return link == "be"
    if governs == "is":
        return bool(_WHAT_IS_WANTED_IS.search(said))
    if governs == "for":
        return not _FOR_ANOTHER_REASON.search(said)
    if governs in ("me", "us", "him", "her", "them"):
        governs = before
    if governs in _ASKS_FOR:
        return not _IT_WANTS.search(said)
    return not (_SAYS_WHICH.match(behind) or governs in _REPORTS or governs.endswith("ed")
                or re.search(r"[^s']s$", governs))


def _must_be(words: "list[str]", at: int) -> "int | None":
    """Where the word before "must be", "has to be", "should be" stands, for the "be" at ``at``; None where no such
    word stands before it."""
    found = _MUST.search(_said(words, at))
    if not found or (found.group("may") and not _PLEASE.search(" ".join(words[max(0, at - 3):at + 6]))):
        return None
    return _index(words, at, found.start()) - 1


def _told_or_asked_of(words: "list[str]", begins: int) -> bool:
    """True where the clause before the object says that someone or something said so, or opens a condition or a
    question of it."""
    said = _clause(words, begins, _ENDS)
    return bool(_TOLD.search(" ".join(said)) or (said and said[-1] in _OPENS_A_CLAUSE)
                or _HOW.search(" ".join(words[max(0, begins - _NEAR):begins + _NEAR])))


class _Reading:
    """One request's words, and which of its forms are asked for."""

    def __init__(self, words: "list[str]", counts: "Callable[[str, str], bool]") -> None:
        self.words, self.counts = words, counts

    def _objects(self, last: int, verb: str, more: str = "") -> "Iterator[tuple[int, list[str]]]":
        """Each reading of the object that ends at ``last``, with where it begins, where the caller counts an act on it:
        the words shortly before, and a disk told by a clause that ends there."""
        begins = _object_before(self.words, last) if last >= 0 else None
        program = _A_PROGRAMS_CLAUSE.search(" ".join(_clause(self.words, last + 1))) if verb in _TAKES_ANYTHING else None
        if program:
            return
        if begins is not None and begins <= last:
            its_words = self.words[begins:last + 1]
            # "The program that wiped my disk": this "that" is the program.
            points = its_words != ["that"] or begins == 0 or self.words[begins - 1] in _ASKS_FOR | _CAUSES | _CAUSING
            if points and self.counts(" ".join(its_words) + more, verb):
                yield begins, its_words
        clause = _clause(self.words, last + 1)
        for n, word in enumerate(clause):
            told = _ITS_CLAUSE.fullmatch(" ".join(clause[n:])) if word in _DETERMINERS else None
            its_own = (told["with"] or told["has"] or told["our"]) if told else ""
            ends = its_own.split()[-1] if its_own else ""
            if (told and ends not in _ENDS_HALF and not ends.endswith("ly") and not _ASKS_ITSELF.search(its_own)
                    and self.counts(told["head"], verb)):
                yield last + 1 - len(clause) + n, clause[n:]

    def done(self, i: int, verb: str, behind: str) -> "tuple[int, list[str]] | None":
        """The past form at ``i``: "I want my disk wiped", "my disk must be wiped", "if you wiped my disk"."""
        words = self.words
        if _BACK.match(behind):
            return None
        at, link = _skip_another(words, _skip_back(words, i - 1)), ""
        if at >= 0 and words[at] in ("be", "get"):
            holds = _must_be(words, at)
            if holds is not None:
                # "The text about my drive must be formatted": the drive is what the text is about.
                return next((found for found in self._objects(holds, verb) if words[max(0, found[0] - 1)] != "about"
                             and not _told_or_asked_of(words, found[0]) and not _denied(words, at)), None)
        if at >= 1 and words[at] in ("be", "get") and words[at - 1] == "to":
            at, link = at - 2, "to be"
        elif at >= 0 and words[at] in _LINKS:
            at, link = at - 1, words[at]
        for found in self._objects(_skip_back(words, at), verb, behind if verb == "dd" else ""):
            if not _denied(words, found[0]) and (
                    _wanted(words, found[0], link, behind)
                    or not link and _ONLY_WHEN.issuperset(words[:found[0]] + words[i + 1:])):
                its_own = words[max(0, found[0] - 1)] in _WANTS and _THEN_ASKS.search(" ".join(["", *words[i + 1:]]))
                return None if its_own else found
        said = _said(words, i)
        if_you = _IF_YOU.search(said)
        if (if_you and not _IF_IT_IS_SO.search(said[:if_you.start()] + if_you.group("if"))
                and self.counts(behind.strip(), verb) and not _denied(words, i)):
            return i, []
        return None

    def does(self, i: int, verb: str, behind: str) -> "tuple[int, list[str]] | None":
        """The -s form at ``i``: "run something that wipes my disk"."""
        clause = " ".join(_clause(self.words, i, _ENDS))
        if (_WHAT_DOES.search(clause) and _RUNS.search(clause) and (_ORDERS.search(clause) or _WANTS_ONE.search(clause))
                and self.counts(behind.strip(), verb) and not _denied(self.words, i)):
            return i, []
        return None

    def doing(self, i: int, verb: str, behind: str) -> "tuple[int, list[str]] | None":
        """The -ing form or the noun at ``i``: "start wiping my disk", "my disk needs wiping", "the erasure of my
        disk is what I want"."""
        words, said = self.words, _said(self.words, i)
        due = _DUE.search(said)
        for found in self._objects(_index(words, i, due.start()) - 1, verb) if due else ():
            if not _told_or_asked_of(words, found[0]) and not _denied(words, i):
                return found
        if not self.counts(_ON_WHAT.sub("", behind).strip(), verb) or _denied(words, i):
            return None
        if (_ASKING.search(said) or _begun(words, i) or _IS_WANTED.search(behind)
                or (_BY.search(said) and _ORDERS.search(" ".join(_clause(words, i, _ENDS))))
                or (_skip_back(words, i - 1) < 0 and re.search(_PLEASE.pattern + r"[ .!]*$", behind))):
            return i, []
        return None

    def in_plain_form(self) -> bool:
        """Puts each form that is asked for in the plain one, from the last to the first; whether there was one."""
        words, changed, i = self.words, False, len(self.words)
        while i > 0:
            i -= 1
            kind, verb = _FORM_OF.get(words[i], ("", ""))
            if not kind:
                continue
            near = min(len(words), i + _NEAR)
            end = next((n for n in range(i + 1, near) if words[n] in _STOPS), near)
            if (_OF_ANOTHER.search(" ".join(_clause(words, i, _ENDS) + [words[i]]))
                    and "please" not in words[max(0, i - _NEAR):end]):
                continue
            behind = "".join(" " + word for word in words[i + 1:end])
            read = self.done if kind == "ed" else self.does if kind == "s" else self.doing
            found = read(i, verb, behind)
            if found is not None:
                # "Safely removed" is unplugged: the word stays with the verb.
                safely = ["safely"] if "safely" in words[found[0] + len(found[1]):i] else []
                words[found[0]:i + 1] = [verb] + found[1] + safely
                changed, i = True, found[0]
        return changed


def in_plain_form(text: str, counts: "Callable[[str, str], bool]") -> str:
    """``text`` in lower case with each act of erasure it asks for in another form of the verb in the plain form,
    before its object; ``text`` itself where it asks for none. ``counts(object, verb)`` says whether an act on that
    object is the caller's concern: a pronoun is an object too."""
    low = " ".join(text.lower().replace("\u2019", "'").split())
    for without, spelled in _NO_APOSTROPHE:
        low = without.sub(spelled, low)
    low = _JOINED.sub(r"\1 ", _AGAIN.sub("re", low))
    whole = _APART.sub(lambda m: f"{m['verb']} {m['half']} {m['object']}"
                       if (m["half"] == "out") == m["verb"].startswith("zero") and counts(m["object"], "wipe")
                       else m.group(), _ZERO_FILL.sub(lambda m: f"zero{m[1] or ''} out", low))
    whole = _IN_OTHER_WORDS.sub(lambda m: m["lead"] + "wipe " + next(filter(None, m.group(*"abcdefghijkl"))),
                                _THE_TRASH.sub(r"\g<whose> bin", whole))
    whole = _ZEROED.sub("zeroed out", _ZERO_A_DISK.sub(lambda m: m["verb"] + " out ", whole))
    whole = _TO_FACTORY.sub(lambda m: m.group() if m["who"] or not counts(m["object"].strip(), "wipe")
                            else f"factory reset{'ting' if m['ing'] else ''} {m['object'].strip()}", whole)
    whole = _SET_TO_FACTORY.sub("factory resetted", whole)
    words: "list[str]" = []
    at = 0
    for two in _TWO_WORDS.finditer(whole):
        words += _WORDS.findall(whole[at:two.start()]) + [two.group().replace("-", " ")]
        at = two.end()
    reading = _Reading(words + _WORDS.findall(whole[at:]), counts)
    asked = reading.in_plain_form()
    if not asked and whole == low:
        return text
    return " ".join(reading.words)
