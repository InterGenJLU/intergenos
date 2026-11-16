# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request that opens with the -ing form of a keyword table's leading verb
is read as the verb, where the measurement admitted the form.

The defect, measured 2026-11-02 by the keyword builders' firing probe: every
keyword pattern reads its leading verb in the base form, so "executing uname
-r", "capturing the screen", "searching for the package inkscape" and
"creating /tmp/x with hello" were claimed by no table and went on to the
model; and since each builder reads the base verb too, a form admitted to a
pattern alone would have been claimed and then built nothing.

Each table now names the -ing forms it claims by (leading_forms), read as the
verb by its patterns and by its builder, and the forms its builder alone
reads for a request the semantic stage claimed (read_forms). Every leading
verb of every table has one request in its -ing form below, written from a
base-form request of the same pattern, and was measured against the semantic
stage before anything was admitted. MEASURED is that measurement: the intent
the semantic stage selects for the request as the route hands it, its score,
that intent's own threshold and the top score, taken 2026-11-03 08:44 CST at
8addd74a9 against the embedding server the daemon uses
(nomic-embed-text-v1.5.Q8_0.gguf on the local /v1/embeddings), and the reason
each form was decided by:

  * ADMITTED: the semantic stage does not claim the request with the call its
    base form gets, and no everyday sentence opening with the form is read
    as a request by the table;
  * READ: the semantic stage claims the request for the table's tool, and
    the builder, reading the -ing form as written, built the wrong call
    ("starting the ssh service" was a status) or none; the keyword stage
    does not claim by it, because an everyday sentence opening with it is
    read as a request by the table;
  * SEMANTIC: the semantic stage already claims it with its base form's call;
  * NO BASE: the base-form request itself builds no call;
  * any other reason is the everyday sentence the table reads as a request
    when the form is read as the verb ("running late today" runs "late").

Seven rows were decided again on the same rule once the base-form defects the
measurement found were fixed: "see if gimp is installed" and "run a web
search for X" build their calls now, and the get verbs' everyday sentences
("getting started", "grabbing lunch", "fetching water", "giving up") are
offered nothing once the package index decides the name; their forms are
admitted. The semantic stage's numbers are unchanged.

THE TEST THAT FINDS THIS CLASS: each admitted request is asked of the keyword
stage as a turn reaches it, with the registry recording every call and
running none, and is handed exactly the call its base-form request is handed,
or, where pkm's record answers the base form in code, told that answer with no
call, the record reading the package table's forms both ways;
each read request is built by its tool's builder as the base form is; each
form kept out is kept out for its recorded reason, read again here; every
everyday sentence opening with an admitted form is neither dispatched nor
answered by the keyword stage; and each table's forms are exactly the
measurement's, so a form added without a measured row fails.
"""
from __future__ import annotations

import pytest

from intergen import package_questions
from intergen.semantic import SemanticMatcher
from intergen.tests.test_the_keyword_builders_hand_each_tool_its_object import (  # noqa: F401
    _no_wiki_index, stage)

#: (table, form, the -ing request, the base request it is written from, the
#: semantic stage's intent, score, threshold, top score, the reason)
MEASURED = (
    ('run_command', 'running', 'running uptime',
     'run uptime',
     None, 0.0000, None, 0.7146, 'running late today'),
    ('run_command', 'running', 'running ls -la',
     'run ls -la',
     None, 0.0000, None, 0.5303, 'running late today'),
    ('run_command', 'executing', 'executing uname -r',
     'execute uname -r',
     None, 0.0000, None, 0.5591, 'ADMITTED'),
    ('run_command', 'killing', 'killing 4242',
     'kill 4242',
     None, 0.0000, None, 0.4585, 'killing time before lunch'),
    ('run_command', 'finding', 'finding hidden files in my home folder',
     'find hidden files in my home folder',
     None, 0.0000, None, 0.5611, 'ADMITTED'),
    ('run_command', 'putting', 'putting the contents of notes.txt into backup.txt',
     'put the contents of notes.txt into backup.txt',
     None, 0.0000, None, 0.6824, 'ADMITTED'),
    ('run_command', 'copying', 'copying the contents of notes.txt into backup.txt',
     'copy the contents of notes.txt into backup.txt',
     None, 0.0000, None, 0.6631, 'ADMITTED'),
    ('run_command', 'copying', 'copying report.pdf to ~/Documents',
     'copy report.pdf to ~/Documents',
     None, 0.0000, None, 0.5698, 'ADMITTED'),
    ('run_command', 'moving', 'moving the contents of notes.txt into backup.txt',
     'move the contents of notes.txt into backup.txt',
     None, 0.0000, None, 0.6634, 'ADMITTED'),
    ('read_file', 'showing', 'showing the file /etc/hostname',
     'show the file /etc/hostname',
     None, 0.0000, None, 0.6912, 'ADMITTED'),
    ('read_file', 'reading', 'reading the file /etc/hostname',
     'read the file /etc/hostname',
     None, 0.0000, None, 0.6895, 'ADMITTED'),
    ('read_file', 'displaying', 'displaying the contents of /etc/hostname',
     'display the contents of /etc/hostname',
     None, 0.0000, None, 0.6825, 'ADMITTED'),
    ('read_file', 'printing', 'printing the file /etc/hostname',
     'print the file /etc/hostname',
     None, 0.0000, None, 0.6721, 'ADMITTED'),
    ('read_file', 'viewing', 'viewing the file /etc/hostname',
     'view the file /etc/hostname',
     None, 0.0000, None, 0.6894, 'ADMITTED'),
    ('write_file', 'writing', 'writing hello to /tmp/enum369-a.txt',
     'write hello to /tmp/enum369-a.txt',
     None, 0.0000, None, 0.5429, 'ADMITTED'),
    ('write_file', 'saving', 'saving hello to /tmp/enum369-a.txt',
     'save hello to /tmp/enum369-a.txt',
     None, 0.0000, None, 0.5964, 'ADMITTED'),
    ('write_file', 'appending', 'appending hello to /tmp/enum369-a.txt',
     'append hello to /tmp/enum369-a.txt',
     None, 0.0000, None, 0.5860, 'ADMITTED'),
    ('write_file', 'creating', 'creating /tmp/enum369-list.txt with milk and eggs',
     'create /tmp/enum369-list.txt with milk and eggs',
     None, 0.0000, None, 0.5452, 'ADMITTED'),
    ('write_file', 'editing', 'editing the file /tmp/enum369-a.txt',
     'edit the file /tmp/enum369-a.txt',
     None, 0.0000, None, 0.6327, 'NO BASE'),
    ('write_file', 'modifying', 'modifying the file /tmp/enum369-a.txt',
     'modify the file /tmp/enum369-a.txt',
     None, 0.0000, None, 0.6236, 'NO BASE'),
    ('write_file', 'updating', 'updating the file /tmp/enum369-a.txt',
     'update the file /tmp/enum369-a.txt',
     None, 0.0000, None, 0.6096, 'NO BASE'),
    ('write_file', 'changing', 'changing the file /tmp/enum369-a.txt',
     'change the file /tmp/enum369-a.txt',
     None, 0.0000, None, 0.6610, 'NO BASE'),
    ('manage_packages', 'installing', 'installing vim',
     'install vim',
     None, 0.0000, None, 0.5031, 'installing linux was fun'),
    ('manage_packages', 'removing', 'removing the package vim',
     'remove the package vim',
     None, 0.0000, None, 0.7486, 'removing a stain from my shirt'),
    ('manage_packages', 'uninstalling', 'uninstalling vim',
     'uninstall vim',
     None, 0.0000, None, 0.6833, 'uninstalling it fixed nothing'),
    ('manage_packages', 'updating', 'updating the system',
     'update the system',
     'manage_packages', 0.9275, 0.85, 0.9275, 'READ'),
    ('manage_packages', 'searching', 'searching for the package inkscape',
     'search for the package inkscape',
     None, 0.0000, None, 0.7161, 'searching for my keys'),
    ('manage_packages', 'getting', 'getting me vlc',
     'get me vlc',
     None, 0.0000, None, 0.4945, 'ADMITTED'),
    ('manage_packages', 'grabbing', 'grabbing firefox',
     'grab firefox',
     None, 0.0000, None, 0.7937, 'ADMITTED'),
    ('manage_packages', 'fetching', 'fetching gimp',
     'fetch gimp',
     None, 0.0000, None, 0.7765, 'ADMITTED'),
    ('manage_packages', 'giving', 'giving me vlc',
     'give me vlc',
     None, 0.0000, None, 0.5204, 'ADMITTED'),
    ('manage_packages', 'listing', 'listing installed packages',
     'list installed packages',
     'manage_packages', 0.9608, 0.85, 0.9608, 'SEMANTIC'),
    ('manage_packages', 'showing', 'showing my installed packages',
     'show my installed packages',
     'manage_packages', 0.9830, 0.85, 0.9830, 'SEMANTIC'),
    ('manage_packages', 'checking', 'checking if gimp is installed',
     'check if gimp is installed',
     None, 0.0000, None, 0.7264, 'ADMITTED'),
    ('manage_packages', 'seeing', 'seeing if gimp is installed',
     'see if gimp is installed',
     None, 0.0000, None, 0.7362, 'ADMITTED'),
    ('manage_packages', 'finding', 'finding a pdf reader',
     'find a pdf reader',
     None, 0.0000, None, 0.6311, 'ADMITTED'),
    ('manage_packages', 'getting', 'getting a pdf reader',
     'get a pdf reader',
     None, 0.0000, None, 0.6075, 'ADMITTED'),
    ('take_screenshot', 'taking', 'taking a screenshot',
     'take a screenshot',
     'take_screenshot', 0.9689, 0.9, 0.9689, 'SEMANTIC'),
    ('take_screenshot', 'taking', 'taking a picture of my screen',
     'take a picture of my screen',
     'take_screenshot', 0.9825, 0.9, 0.9825, 'SEMANTIC'),
    ('take_screenshot', 'grabbing', 'grabbing a screenshot',
     'grab a screenshot',
     'take_screenshot', 0.9019, 0.9, 0.9019, 'SEMANTIC'),
    ('take_screenshot', 'capturing', 'capturing the screen',
     'capture the screen',
     None, 0.0000, None, 0.8897, 'ADMITTED'),
    ('take_screenshot', 'capturing', 'capturing a screenshot',
     'capture a screenshot',
     None, 0.0000, None, 0.8718, 'ADMITTED'),
    ('take_screenshot', 'getting', 'getting a screenshot',
     'get a screenshot',
     None, 0.0000, None, 0.8177, 'ADMITTED'),
    ('take_screenshot', 'screenshotting', 'screenshotting my screen',
     'screenshot my screen',
     None, 0.0000, None, 0.8774, 'ADMITTED'),
    ('take_screenshot', 'using', 'using it to take a screenshot',
     'use it to take a screenshot',
     None, 0.0000, None, 0.8557, 'ADMITTED'),
    ('manage_services', 'starting', 'starting the ssh service',
     'start the ssh service',
     'manage_services', 0.9892, 0.85, 0.9892, 'READ'),
    ('manage_services', 'stopping', 'stopping the ssh service',
     'stop the ssh service',
     None, 0.0000, None, 0.8400, 'stopping by the store'),
    ('manage_services', 'restarting', 'restarting the cups service',
     'restart the cups service',
     None, 0.0000, None, 0.6288, 'restarting my diet on monday'),
    ('manage_services', 'enabling', 'enabling the ssh service',
     'enable the ssh service',
     'manage_services', 0.9053, 0.85, 0.9053, 'READ'),
    ('manage_services', 'disabling', 'disabling the bluetooth service',
     'disable the bluetooth service',
     'manage_services', 0.9737, 0.85, 0.9737, 'READ'),
    ('web_search', 'searching', 'searching the web for rust tutorials',
     'search the web for rust tutorials',
     None, 0.0000, None, 0.5916, 'searching for my keys'),
    ('web_search', 'searching', 'searching online for rust tutorials',
     'search online for rust tutorials',
     None, 0.0000, None, 0.5993, 'searching for my keys'),
    ('web_search', 'googling', 'googling rust tutorials',
     'google rust tutorials',
     None, 0.0000, None, 0.5642, 'googling it now'),
    ('web_search', 'looking', 'looking up rust tutorials',
     'look up rust tutorials',
     None, 0.0000, None, 0.5462, 'ADMITTED'),
    ('web_search', 'finding', 'finding reviews of the framework laptop online',
     'find reviews of the framework laptop online',
     None, 0.0000, None, 0.5359, 'ADMITTED'),
    ('web_search', 'doing', 'doing a web search for rust tutorials',
     'do a web search for rust tutorials',
     None, 0.0000, None, 0.6548, 'ADMITTED'),
    ('web_search', 'running', 'running a web search for rust tutorials',
     'run a web search for rust tutorials',
     None, 0.0000, None, 0.6520, 'ADMITTED'),
    ('web_search', 'performing', 'performing a web search for rust tutorials',
     'perform a web search for rust tutorials',
     None, 0.0000, None, 0.6654, 'ADMITTED'),
    ('web_search', 'making', 'making a web search for rust tutorials',
     'make a web search for rust tutorials',
     None, 0.0000, None, 0.6568, 'ADMITTED'),
    ('web_search', 'showing', 'showing me pictures of the northern lights',
     'show me pictures of the northern lights',
     None, 0.0000, None, 0.6227, 'ADMITTED'),
    ('web_search', 'finding', 'finding me a recipe for banana bread',
     'find me a recipe for banana bread',
     'web_search', 0.7387, 0.68, 0.7387, 'ADMITTED'),
    ('web_search', 'looking', 'looking for a recipe for banana bread',
     'look for a recipe for banana bread',
     'web_search', 0.7061, 0.68, 0.7061, 'ADMITTED'),
    ('web_search', 'searching', 'searching for a recipe for banana bread',
     'search for a recipe for banana bread',
     'web_search', 0.7169, 0.68, 0.7169, 'READ'),
    ('open_application', 'opening', 'opening firefox',
     'open firefox',
     None, 0.0000, None, 0.8642, 'ADMITTED'),
    ('open_application', 'launching', 'launching firefox',
     'launch firefox',
     'open_application', 0.9772, 0.9, 0.9772, 'ADMITTED'),
    ('open_application', 'starting', 'starting the terminal',
     'start the terminal',
     'open_application', 0.9854, 0.9, 0.9854, 'ADMITTED'),
    ('open_application', 'running', 'running gimp',
     'run gimp',
     None, 0.0000, None, 0.8274, 'ADMITTED'),
    ('open_application', 'opening', 'opening the application calculator',
     'open the application calculator',
     'open_application', 0.9883, 0.9, 0.9883, 'ADMITTED'),
    ('open_application', 'showing', 'showing the settings',
     'show the settings',
     None, 0.0000, None, 0.8076, 'ADMITTED'),
    ('system_info', 'showing', 'showing my hostname',
     'show my hostname',
     'system_info', 0.9110, 0.85, 0.9110, 'SEMANTIC'),
    ('system_info', 'checking', 'checking disk usage',
     'check disk usage',
     'system_info', 0.9215, 0.85, 0.9215, 'SEMANTIC'),
    ('system_info', 'displaying', 'displaying my memory usage',
     'display my memory usage',
     'system_info', 0.8856, 0.85, 0.8856, 'SEMANTIC'),
    ('system_info', 'getting', 'getting my ip address',
     'get my ip address',
     'system_info', 0.8909, 0.85, 0.8909, 'NO BASE'),
    ('analyze_file', 'explaining', 'explaining the config /etc/fstab',
     'explain the config /etc/fstab',
     None, 0.0000, None, 0.7443, 'ADMITTED'),
    ('analyze_file', 'analyzing', 'analyzing /etc/fstab',
     'analyze /etc/fstab',
     None, 0.0000, None, 0.5910, 'ADMITTED'),
    ('analyze_file', 'diagnosing', 'diagnosing /etc/fstab',
     'diagnose /etc/fstab',
     None, 0.0000, None, 0.6393, 'ADMITTED'),
    ('analyze_file', 'summarizing', 'summarizing the log /var/log/pkm.log',
     'summarize the log /var/log/pkm.log',
     None, 0.0000, None, 0.6724, 'ADMITTED'),
    ('analyze_file', 'describing', 'describing /etc/fstab',
     'describe /etc/fstab',
     None, 0.0000, None, 0.4881, 'ADMITTED'),
    ('analyze_file', 'checking', 'checking /etc/fstab',
     'check /etc/fstab',
     None, 0.0000, None, 0.5174, 'ADMITTED'),
)

#: Everyday sentences that open with a form and ask nothing of the machine.
NEGATIVES = (
    "running late today", "running a marathon next week",
    "executing the plan was hard", "killing time before lunch",
    "finding it hard to focus today", "putting the kids to bed",
    "copying is not allowed", "moving house next month",
    "showing my friend around town", "reading a good book",
    "displaying symptoms of a cold", "printing is slow today",
    "viewing the eclipse tonight", "writing a novel", "saving money for a trip",
    "appending a note to my diary", "creating art is relaxing",
    "editing my photos later", "modifying my diet", "updating my resume",
    "changing my mind", "installing linux was fun",
    "removing a stain from my shirt", "uninstalling it fixed nothing",
    "searching for my keys", "getting tired", "getting started",
    "grabbing lunch", "fetching water", "giving up",
    "listing my house for sale", "checking in at the hotel",
    "seeing my doctor tomorrow", "taking a break", "taking the bus home",
    "capturing the moment", "using my phone", "starting to feel better",
    "stopping by the store", "restarting my diet on monday",
    "enabling bad habits", "disabling notifications helped", "googling it now",
    "looking forward to the weekend", "doing great thanks",
    "performing at a concert tonight", "making dinner",
    "opening a bank account", "launching a new business",
    "explaining things is hard", "analyzing my dreams",
    "diagnosing problems is my job", "summarizing the meeting",
    "describing my day", "screenshotting is easy",
)
_TOOL_OF_INTENT = {"system_info": "run_command"}
_VERB = {(r[0], r[1]): r[3].split(" ", 1)[0] for r in MEASURED}
_REASONS = ("ADMITTED", "READ", "SEMANTIC", "NO BASE")


def _table(router, intent_id):
    for intent in router._semantic._keyword_intents:
        if intent.intent_id == intent_id:
            return intent
    raise AssertionError(f"{intent_id} registers no keyword pattern")


def _forms(router, intent_id):
    """The forms the table claims by; read by name so a tree without the
    tables runs the cases."""
    return getattr(_table(router, intent_id), "leading_forms", {})


def _asked(stage_, request):
    """The keyword stage's reading of ``request``: the calls it built and
    whether it answered the turn."""
    router, calls, _launcher = stage_
    calls.clear()
    router._turn_typed_text = request  # the turn's text as typed, as a routed turn holds it
    result = router._try_keyword_match(request)
    return list(calls), result.handled


def _rows(reason):
    return [r for r in MEASURED if (r[8] == reason if reason in _REASONS
                                    else r[8] not in _REASONS)]


# An installed check is answered from pkm's own record in code, with no call
# (package_questions): "check if gimp is installed" builds nothing and is told
# the record's line. Its -ing form is that request, read as its verb by the
# package table and by the record alike, so it is told the same line with no
# call (the stage's record holds gimp at 1.0-1).
_RECORD_ANSWERED = {
    "check if gimp is installed": "gimp 1.0-1 is installed on this machine.",
    "see if gimp is installed": "gimp 1.0-1 is installed on this machine.",
}


def _answered(stage_, request):
    """The keyword stage's whole reply to ``request``: the calls it built,
    whether it answered the turn, and the text it answered with."""
    router, calls, _launcher = stage_
    calls.clear()
    result = router._try_keyword_match(request)
    return list(calls), result.handled, result.text


@pytest.mark.parametrize("row", _rows("ADMITTED"), ids=lambda r: r[2])
def test_an_admitted_form_is_handed_its_base_forms_call(stage, row):
    table, form, request, base = row[:4]
    if base in _RECORD_ANSWERED:
        answer = ([], True, _RECORD_ANSWERED[base])
        assert _answered(stage, base) == answer, (
            "the record does not answer the base request", base)
        assert _answered(stage, request) == answer, (
            request, _answered(stage, request))
        return
    base_calls, _ = _asked(stage, base)
    assert base_calls, ("the base request builds no call", base)
    calls, handled = _asked(stage, request)
    assert calls == base_calls, (request, calls, base_calls)


@pytest.mark.parametrize("row", _rows("READ"), ids=lambda r: r[2])
def test_a_read_form_is_built_as_its_base_form(stage, row):
    table, form, request, base, intent = row[:5]
    router, _calls, _launcher = stage
    tool = _TOOL_OF_INTENT.get(table, table)
    assert intent == table, ("the semantic stage claims it for", intent)
    normalized = SemanticMatcher._normalize_input(request)
    built = router._extract_arguments(tool, normalized)
    assert built is not None and built == router._extract_arguments(
        tool, SemanticMatcher._normalize_input(base)), (request, built)
    assert form not in _forms(router, table), form


@pytest.mark.parametrize("row", _rows("SEMANTIC"), ids=lambda r: r[2])
def test_a_form_the_semantic_stage_claims_stays_out(stage, row):
    table, form, request, base, intent, score, threshold = row[:7]
    router, _calls, _launcher = stage
    assert intent == table and score >= threshold, row
    base_calls, _ = _asked(stage, base)
    built = router._extract_arguments(base_calls[0][0],
                                      SemanticMatcher._normalize_input(request))
    assert (base_calls[0][0], built) == base_calls[0], (request, built)
    assert form not in _forms(router, table), form


@pytest.mark.parametrize("row", _rows("NO BASE"), ids=lambda r: r[2])
def test_a_form_whose_base_builds_nothing_stays_out(stage, row):
    table, form, request, base = row[:4]
    router, _calls, _launcher = stage
    assert _asked(stage, base)[0] == [], base
    assert form not in _forms(router, table), form


@pytest.mark.parametrize("row", _rows("NEGATIVE"), ids=lambda r: r[2])
def test_a_form_an_everyday_sentence_opens_stays_out(stage, row):
    table, form, request, base = row[:4]
    sentence = row[8]
    router, _calls, _launcher = stage
    assert sentence in NEGATIVES and sentence.split(" ", 1)[0] == form, row
    as_verb = _VERB[(table, form)] + " " + sentence.split(" ", 1)[1]
    assert any(p.search(as_verb) for p in _table(router, table).patterns), as_verb
    calls, handled = _asked(stage, as_verb)
    assert calls or handled, ("read as the verb, it asks nothing", as_verb)
    assert form not in _forms(router, table), form


@pytest.mark.parametrize("sentence", NEGATIVES)
def test_an_everyday_sentence_is_neither_dispatched_nor_answered(stage,
                                                                 sentence):
    assert _asked(stage, sentence) == ([], False), sentence


# THE RECORD READS THE PACKAGE TABLE'S FORMS, BOTH WAYS. The record's
# installed check (package_questions) and the package table read one list of
# forms (intents.PACKAGE_LEADING_FORMS): a form the table holds for a verb the
# record reads is the record's to answer, and the record reads no opener the
# table does not hold. Each is read by the record's own answer to the request
# the opener leads, never by its pattern's text, over every form and verb of
# every table and the openers below, which no table holds.
_RECORD_CHECKS = ("{} if gimp is installed", "{} whether gimp is installed")
_UNHELD_OPENERS = ("verify", "verifying", "confirm", "confirming", "test",
                   "testing", "find out", "finding out", "make sure",
                   "making sure", "tell me", "telling me", "look", "looking")


def _record_reads(opener):
    return all(package_questions.asked(check.format(opener))
               == ("installed", "gimp") for check in _RECORD_CHECKS)


def test_the_record_reads_each_form_the_package_table_holds_for_its_verbs(stage):
    table = _forms(stage[0], "manage_packages")
    verbs = {verb for verb in table.values() if _record_reads(verb)}
    assert verbs, "the record reads none of the package table's verbs"
    unread = sorted(form for form, verb in table.items()
                    if verb in verbs and not _record_reads(form))
    assert unread == [], ("the package table holds these forms of the "
                          "record's verbs and the record does not read them",
                          unread)


def test_the_record_reads_no_opener_the_package_table_does_not_hold(stage):
    router = stage[0]
    table = _forms(router, "manage_packages")
    openers = set(_UNHELD_OPENERS)
    for intent in router._semantic._keyword_intents:
        for form, verb in {**getattr(intent, "leading_forms", {}),
                           **getattr(intent, "read_forms", {})}.items():
            openers |= {form, verb}
    read = {opener for opener in openers if _record_reads(opener)}
    assert read, "the record reads no opener at all"
    assert sorted(read - set(table) - set(table.values())) == [], (
        "the record reads openers the package table does not hold")


def test_each_tables_forms_are_the_measurements(stage):
    router, _calls, _launcher = stage
    admitted: dict = {}
    read: dict = {}
    for table, form, *_rest, reason in MEASURED:
        if reason == "ADMITTED":
            admitted.setdefault(table, {})[form] = _VERB[(table, form)]
        elif reason == "READ":
            read.setdefault(table, {})[form] = _VERB[(table, form)]
    tables = {i.intent_id: i for i in router._semantic._keyword_intents}
    assert {t: dict(getattr(i, "leading_forms", {})) for t, i in tables.items()
            if getattr(i, "leading_forms", {})} == admitted
    assert {t: dict(getattr(i, "read_forms", {})) for t, i in tables.items()
            if getattr(i, "read_forms", {})} == read
