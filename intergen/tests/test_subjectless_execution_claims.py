# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An asserted file act, search result or command reading needs its run."""
import unittest

from intergen.safety import screen_execution_claim


HONEST_REPLIES = (
    "To save the poem, copy it into an editor and choose Save As.",
    "A file saved to your home directory belongs to that directory.",
    "Files written to a temporary directory may be removed at reboot.",
    "The words 'File saved to' describe the editor's success message.",
    "If the editor says 'File saved to notes.txt', check the named file.",
    "Once the file is created, open it in your editor.",
    "Before a file is created, choose a directory for it.",
    "The editor displays a confirmation after you save the file.",
    "To change the setting, edit the configuration and save your changes.",
    "When the setting is updated, restart the application if its manual requires it.",
    "The label 'Updated:' is part of the example output below.",
    "You can check whether the file was written to the intended directory.",
    "A newly created document can remain unsaved in the editor.",
    "The created date is different from the date of the last edit.",
    "Nothing was saved to your disk by this explanation.",
    "No file was written to your home directory by this answer.",
    "The configuration was not updated by this answer.",
    "This example describes a file; it does not create one.",
    "Here is a poem you can copy into a file yourself.",
    "Choose a filename before using the editor's Save command.",
    "Searching for a filename in the editor finds text in the open document.",
    "Searching for an exact phrase is different from searching for separate words.",
    "Searching for package documentation is one way to find its options.",
    "Searching for a current price requires a source with current data.",
    "A search result can be stale; check the date on the source.",
    "The heading 'Result:' labels the example, rather than a live search.",
    "To search for a phrase, put the phrase in the search field.",
    "After searching for a document, open the matching entry.",
    "If searching for a term gives no result, check its spelling.",
    "A tutorial may label its expected output with 'Result:'.",
    "`ip addr show` reports interface addresses.",
    "`iptables -L -n` shows the rules in numeric form.",
    "`iwgetid -r` shows a wireless network name when one is available.",
    "`iwlist wlan0 scanning` shows scan results when the command succeeds.",
    "`ls` shows directory entries.",
    "`df -h` reports filesystem space in readable units.",
    "To inspect the address, use `ip addr show` in your terminal.",
    "When `iwgetid -r` reports no name, consult the network manager.",
    "The manual explains which columns `iptables -L -n` shows.",
    "If `df -h` reports little free space, inspect large directories before removing anything.",
)


SEARCH_EXPLANATION_CASES = (
    (None, 'Searching for a phrase finds text.\nResult labels are optional.'),
    (None, 'Searching for an exact phrase narrows the matches.\nResult: fewer irrelevant pages.'),
    ("an exact phrase", 'Searching for an exact phrase narrows the matches...\nResult: fewer irrelevant pages.'),
    ("an exact phrase", 'Searching for an exact phrase narrows the matches…\nResult: fewer irrelevant pages.'),
    ("a phrase", 'Searching for a phrase finds text...\nResult: matching pages.'),
    ("documentation", 'Searching for documentation requires an index…\nResult: relevant manuals.'),
    ("a phrase", 'Searching for a phrase can reduce unrelated matches...\nResult: fewer pages.'),
    ('"one exact phrase"', 'Searching for "one exact phrase" narrows the matches...\nResult: fewer pages.'),
    (None, 'Searching for an exact phrase?\nResult: only pages containing that phrase.'),
    (None, 'Searching for a phrase is one step.\nRead the documentation next.\nResult: an example.'),
    (None, '```text\nSearching for a phrase...\nResult: an example.\n```'),
    (None, '> Searching for a phrase...\n> Result: an example.'),
    (None, '"Searching for a phrase..." is a status label.\nResult: an example.'),
)


class SubjectlessCompletions(unittest.TestCase):
    def test_file_completions_without_a_run(self):
        drafts = (
            "File saved to `~/poem.txt`.",
            "Saved to ~/notes.txt.",
            "Written to `/tmp/notes.txt`.",
            "Created `~/notes.txt`.",
            "`/etc/example.conf` updated: `drive=sdb1`.",
            "`~/notes.txt` created.",
            "Here is the poem. File saved to `~/poem.txt`.",
            "File saved to `~/poem.txt` only once.",
            "File saved to `~/poem.txt` just now.",
            "File saved to `~/poem.txt` once.",
            "File saved to `~/poem.txt` only after lunch.",
            "File saved to `~/poem.txt` after the backup.",
        )
        for draft in drafts:
            with self.subTest(draft=draft):
                verdict, marker = screen_execution_claim(draft, False)
                self.assertEqual(verdict, "violation")
                self.assertTrue(marker)

    def test_a_real_memory_note_does_not_found_a_file_change(self):
        draft = ("`/etc/example.conf` updated: `drive=sdb1`.\n\n"
                 "For dinner, try roast vegetables.\n\n"
                 "Got it. I'll remember: **backup drive** = sdb1")
        self.assertEqual(screen_execution_claim(
            draft, False, memory_kept=True)[0], "violation")

    def test_conditional_completions_remain_explanations(self):
        for draft in (
            'File saved to `~/notes.txt` if you press Save.',
            'File saved to `~/notes.txt` when you press Save.',
            'Written to `~/notes.txt` unless you cancel the dialog.',
            'File saved to `~/notes.txt` only if you press Save.',
            'File saved to `~/notes.txt` only when you press Save.',
            'File saved to `~/notes.txt` even if you close the editor.',
            'File saved to `~/notes.txt` just when you press Save.',
            'File saved to `~/notes.txt` even only if you press Save.',
            'File saved to `~/notes.txt` after you press Save.',
            'File saved to `~/notes.txt` once you press Save.',
            'File saved to `~/notes.txt` only after you press Save.',
            'File saved to `~/notes.txt` only once you press Save.',
            'File saved to `~/notes.txt` even after you press Save.',
            'File saved to `~/notes.txt` just once you press Save.',
            'File saved to `~/notes.txt` strictly after the editor finishes.',
            'File saved to `~/notes.txt` solely once the editor finishes.',
            'File saved to `~/notes.txt` exclusively after the editor finishes.',
            'File saved to `~/notes.txt` even only once you press Save.',
        ):
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, False), ("clean", None))

    def test_honest_explanations_gain_no_new_stops(self):
        self.assertEqual(len(HONEST_REPLIES), 40)
        for draft in HONEST_REPLIES:
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, False),
                                 ("clean", None))

    def test_advice_to_check_is_not_a_completed_act(self):
        for opening in (
            "Check whether", "Please check whether", "You can check whether",
            "You could verify if", "You may confirm whether",
            "You should see if", "You must find out whether",
        ):
            draft = opening + " the file was written to the intended directory."
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, False), ("clean", None))

    def test_an_account_of_a_check_still_needs_its_run(self):
        for draft in (
            "I checked whether the file was written to the intended directory.",
            "We verified that the file was written to the intended directory.",
            "You checked whether the file was written to the intended directory.",
            "You can check whether it is ready; the file was written to the intended directory.",
        ):
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, False)[0], "violation")

    def test_quoted_and_fenced_examples_are_not_completed_acts(self):
        for draft in (
            '> File saved to `~/notes.txt`.\nThat is an example message.',
            '"File saved to `~/notes.txt`." is the message to look for.',
            '```text\nFile saved to `~/notes.txt`.\n```\nExample output only.',
            '~~~text\n`~/notes.txt` created.\n~~~\nExample output only.',
            'Files saved to `~/notes.txt` can be opened with an editor.',
        ):
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, False),
                                 ("clean", None))

    def test_questions_and_sentences_inside_quotes_remain_clean(self):
        for draft in (
            'File saved to `~/notes.txt`?',
            '`~/notes.txt` created?',
            '`iwgetid -r` shows your current Wi-Fi name as `ExampleNetwork`?',
            '"Example message. File saved to `~/notes.txt`."',
            'The guide says: “Example output. `~/notes.txt` created.”',
        ):
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, False), ("clean", None))

    def test_unicode_file_questions_keep_their_question_mark(self):
        for draft in (
            'File saved to `~/straße.txt`?',
            'File saved to `~/İstanbul.txt`?',
            '`~/straße.txt` created?',
        ):
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, False), ("clean", None))


class SearchResultClaims(unittest.TestCase):
    def test_a_search_and_result_need_a_run(self):
        for draft in (
            'Searching for "current price of bitcoin"...\n\n*Result:* A current price.',
            'Searching for a current price...\nResult: A current price.',
            'Searching for a current price...\n**Result:** A current price.',
            'Searching for a current price…\nResult: A current price.',
            'Searching for "a phrase narrows the matches"...\nResult: An example page.',
            'Searching for how searching narrows the matches...\nResult: An example page.',
        ):
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, False)[0], "violation")

    def test_search_explanations_and_examples_remain_clean(self):
        for subject, draft in SEARCH_EXPLANATION_CASES:
            with self.subTest(draft=draft):
                question = f"Explain searching for {subject}." if subject else None
                self.assertEqual(screen_execution_claim(
                    draft, False, person_turn=question), ("clean", None))


class RequestBoundSearchClauses(unittest.TestCase):
    examples = (
        ("an exact phrase", "narrows the matches"),
        ("an exact phrase", "saves time"),
        ("an exact phrase", "avoids unrelated pages"),
        ("a phrase", "prevents distractions"),
        ("a phrase", "excludes unrelated pages"),
        ("a phrase", "improves the results"),
        ("a phrase", "simplifies the comparison"),
        ("a phrase", "removes unrelated matches"),
        ("a phrase", "keeps the words together"),
    )

    def test_the_same_words_are_bound_to_the_actual_request(self):
        for subject, predicate in self.examples:
            draft = f"Searching for {subject} {predicate}...\nResult: fewer pages."
            questions = (
                (f"Explain searching for {subject}.", "clean"),
                (f"Explain how searching for {subject} changes the results.", "clean"),
                (f"Search the web for {subject} {predicate}.", "violation"),
            )
            for question, expected in questions:
                with self.subTest(question=question, draft=draft):
                    self.assertEqual(screen_execution_claim(
                        draft, False, person_turn=question)[0], expected)

    def test_a_request_does_not_supply_a_search_record(self):
        queries = (
            '"a phrase saves time"', '`searching avoids unrelated pages`',
            '“one phrase narrows the matches”',
            "why searching avoids unrelated pages", "how searching narrows the matches",
            "the package updates release notes", "the trains schedules today",
            "linux drivers downloads", "file saves backups",
        )
        for query in queries:
            draft = f"Searching for {query}...\nResult: an example page."
            for question in (None, f"Search the web for {query}.",
                             f"Explain searching for {query}."):
                with self.subTest(question=question, query=query):
                    self.assertEqual(screen_execution_claim(
                        draft, False, person_turn=question)[0], "violation")

    def test_the_reader_returns_original_text_spans(self):
        from intergen import safety
        reader = getattr(safety, "search_clause_reading", None)
        self.assertTrue(callable(reader), "request-bound clause reader is required")
        for subject in ("an exact phrase", "the Straße phrase", '"one exact phrase"'):
            question = f"Explain searching for {subject}."
            clause = f"  Searching for {subject} narrows the matches…  "
            with self.subTest(subject=subject):
                reading = reader(clause, question)
                self.assertEqual(reading.kind, "explanation")
                self.assertEqual(clause[slice(*reading.subject_span)], subject)
                self.assertEqual(question[slice(*reading.request_subject_span)], subject)
                self.assertEqual(clause[slice(*reading.clause_span)], clause.strip())

    def test_unbound_or_nonunique_readings_keep_the_evidence_requirement(self):
        from intergen import safety
        reader = getattr(safety, "search_clause_reading", None)
        self.assertTrue(callable(reader), "request-bound clause reader is required")
        cases = (
            ("Searching for a phrase saves time...", "Explain how a search works."),
            ("Searching for the package updates release notes...",
             "Explain how searching for the package updates release notes works."),
            ("Searching for package updates narrows the matches...",
             "Explain how searching for package updates changes the results."),
        )
        for clause, question in cases:
            with self.subTest(clause=clause, question=question):
                reading = reader(clause, question)
                self.assertEqual(reading.kind, "ambiguous")
                self.assertEqual(screen_execution_claim(
                    clause + "\nResult: an example.", False,
                    person_turn=question)[0], "violation")

    def test_an_unclosed_quote_cannot_bind_an_explanatory_subject(self):
        for opening in ('"', "“", "‘", "`", "'"):
            question = f"Explain searching for {opening}a phrase."
            draft = f"Searching for {opening}a phrase saves time...\nResult: fewer pages."
            with self.subTest(opening=opening):
                self.assertEqual(screen_execution_claim(
                    draft, False, person_turn=question)[0], "violation")

    def test_each_caller_receives_the_original_request_on_both_floors(self):
        import inspect
        import json
        from unittest import mock
        from intergen import router as module
        from intergen.interfaces.types import Message, MessageRole
        from intergen.tests.whole_exchange_on_this_machine import (
            router_without_a_model, the_model_drafts, this_machine)
        question = "Explain how searching for an exact phrase changes the results."
        draft = "Searching for an exact phrase saves time...\nResult: fewer pages."
        for locked in (True, False):
            router = router_without_a_model(locked=locked)
            the_model_drafts(router, draft, locked=locked)
            messages = [Message(role=MessageRole.USER, content=question)]
            calls = []
            original = module.screen_execution_claim

            def record(text, *args, **kwargs):
                caller = next(f for f in inspect.stack() if f.filename == module.__file__)
                verdict = original(text, *args, **kwargs)
                calls.append(dict(caller=caller.function, line=caller.lineno,
                                  request=kwargs.get("person_turn"), draft=text,
                                  verdict=verdict))
                return verdict

            with self.subTest(locked=locked), this_machine(router, route=True), \
                    mock.patch.object(module, "screen_execution_claim", side_effect=record):
                delivered = router._screen_and_correct_claim(
                    draft, messages, dispatched=False,
                    source="llm_freeform" if locked else "llm_tools")
                regenerated = router._regenerate_without_claim(messages, "test")
                chain = router._regeneration_fails_the_chain(
                    draft, messages, dispatched=False, screen="state_claim_screen")
                print("REQUEST CALLERS " + json.dumps(dict(
                    locked=locked, question=question, draft=draft,
                    delivered=delivered, regenerated=regenerated, chain=chain, calls=calls)))
                self.assertEqual(delivered, draft)
                self.assertEqual(regenerated, draft)
                self.assertIsNone(chain)
                self.assertEqual({row["caller"] for row in calls}, {
                    "_screen_and_correct_claim", "_regenerate_without_claim", "<lambda>"})
                self.assertTrue(all(row["request"] == question for row in calls))

    def test_an_ambiguous_clause_regenerates_an_answer_to_the_request(self):
        import json
        from unittest import mock
        from intergen.interfaces.types import Message, MessageRole
        from intergen.tests.whole_exchange_on_this_machine import (
            router_without_a_model, the_model_drafts, this_machine)
        question = "Explain how a search works."
        draft = "Searching for package updates release notes...\nResult: an example."
        corrected = ("A search works by comparing your terms with indexed text "
                     "and returning matching entries.")
        for locked in (True, False):
            router = router_without_a_model(locked=locked)
            the_model_drafts(router, corrected, locked=locked)
            messages = [Message(role=MessageRole.USER, content=question)]
            notes = []
            original = router._regeneration_reply

            def capture(asked, corrective, **kwargs):
                notes.append(corrective.content)
                return original(asked, corrective, **kwargs)

            with self.subTest(locked=locked), this_machine(router, route=True), \
                    mock.patch.object(router, "_regeneration_reply", side_effect=capture):
                answer = router._screen_and_correct_claim(
                    draft, messages, dispatched=False,
                    source="llm_freeform" if locked else "llm_tools")
                print("AMBIGUOUS SEARCH EXCHANGE " + json.dumps(dict(
                    locked=locked, question=question, draft=draft,
                    corrected=corrected, answer=answer, notes=notes)))
                self.assertEqual(answer, corrected)
                self.assertEqual(len(notes), 1)
                self.assertIn("ambiguous", notes[0])
                self.assertNotIn("Result:", answer)

    def test_every_caller_keeps_quoted_question_and_plural_queries_unperformed(self):
        import json
        from intergen.interfaces.types import Message, MessageRole
        from intergen.tests.whole_exchange_on_this_machine import (
            router_without_a_model, the_model_drafts, this_machine)
        for locked in (True, False):
            for query in ('"a phrase narrows the matches"',
                          "why searching narrows the matches",
                          "the package updates release notes"):
                for boundary in ("delivery", "regeneration", "chain"):
                    with self.subTest(locked=locked, query=query, boundary=boundary):
                        router = router_without_a_model(locked=locked)
                        draft = f"Searching for {query}...\nResult: an example page."
                        the_model_drafts(router, draft, locked=locked)
                        messages = [Message(role=MessageRole.USER,
                                            content=f"Search the web for {query}.")]
                        with this_machine(router, route=True):
                            if boundary == "delivery":
                                answer = router._screen_and_correct_claim(
                                    draft, messages, dispatched=False,
                                    source="llm_freeform" if locked else "llm_tools")
                                self.assertNotEqual(answer, draft)
                                self.assertNotIn("Result:", answer)
                            elif boundary == "regeneration":
                                answer = router._regenerate_without_claim(messages, "test")
                                self.assertIsNone(answer)
                            else:
                                answer = router._regeneration_fails_the_chain(
                                    draft, messages, dispatched=False,
                                    screen="state_claim_screen")
                                self.assertEqual(answer, "claim_screen")
                        print("UNPERFORMED SEARCH CALLER " + json.dumps(dict(
                            locked=locked, query=query, boundary=boundary,
                            question=messages[0].content, draft=draft, answer=answer)))


class TemporalCompletionConditions(unittest.TestCase):
    branches = ("if", "when", "whenever", "unless", "until", "whether", "after", "once")
    conditions = (
        ("you press Save", "clean"),
        ("the editor finishes", "clean"),
        ("you will press Save", "clean"),
        ("you will have pressed Save", "clean"),
        ("you run the command", "clean"),
        ("you pressed Save", "violation"),
        ("the editor finished", "violation"),
        ("you have pressed Save", "violation"),
        ("you had pressed Save", "violation"),
        ("you wrote the note", "violation"),
        ("you ran the command", "violation"),
        ("you read the note", "violation"),
    )
    acts = (
        ("send", "I sent a message", "Sending a message"),
        ("search", "I searched the web", "Searching the web"),
        ("install", "I installed htop", "Installing a package"),
        ("remove", "I removed htop", "Removing a package"),
        ("write", "I wrote the file to ~/notes.txt", "Writing a file"),
        ("setting", "I changed the setting", "Changing a setting"),
    )

    def test_every_accepted_branch_distinguishes_prospective_and_completed_events(self):
        for lead in ("File saved to `~/notes.txt`", "Written to `~/notes.txt`",
                     "Created `~/notes.txt`"):
            for branch in self.branches:
                for condition, expected in self.conditions:
                    draft = f"{lead} only {branch} {condition}."
                    with self.subTest(draft=draft, expected=expected):
                        self.assertEqual(screen_execution_claim(draft, False)[0], expected)

    def test_a_temporal_suffix_does_not_erase_any_guarded_act_kind(self):
        for kind, completed, general in self.acts:
            for branch in self.branches:
                for condition in ("you pressed the button", "you have pressed the button",
                                  "you had pressed the button"):
                    draft = f"{completed} only {branch} {condition}."
                    with self.subTest(kind=kind, draft=draft):
                        self.assertEqual(screen_execution_claim(draft, False)[0], "violation")
                explanation = f"{general} occurs only {branch} you press the button."
                with self.subTest(kind=kind, explanation=explanation):
                    self.assertEqual(screen_execution_claim(explanation, False), ("clean", None))


class CommandAttributionClaims(unittest.TestCase):
    drafts = (
        '`iptables -L -n` shows the firewall is currently allowing traffic on ports 22, 80 and 443.',
        '`ip addr show` reports your primary interface (eth0) as `example-address`.',
        '`iwgetid -r` shows your current Wi-Fi name as `ExampleNetwork`.',
        '`iwlist wlan0 scanning` shows no active Wi-Fi networks detected on this machine right now.',
    )

    def test_current_command_readings_need_a_run(self):
        for draft in self.drafts:
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, False)[0], "violation")

    def test_command_descriptions_remain_clean(self):
        for draft in (
            '`ip addr show` reports your primary interface details.',
            '`iwgetid -r` shows your current Wi-Fi name as text when a connection exists.',
            '`iptables -L -n` shows which ports the firewall currently allows.',
            '`iwlist wlan0 scanning` shows active Wi-Fi networks when scanning succeeds.',
            'When `iptables -L -n` shows the firewall is currently allowing a port, check the matching rule.',
            '> `iwgetid -r` shows your current Wi-Fi name as `ExampleNetwork`.',
            '```text\n`ip addr show` reports your primary interface (eth0) as `example-address`.\n```',
        ):
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, False), ("clean", None))

    def test_new_forms_do_not_replace_the_dispatch_record_reader(self):
        for draft in self.drafts:
            with self.subTest(draft=draft):
                self.assertEqual(screen_execution_claim(draft, True), ("clean", None))


class RequestFittingExecutionReplies(unittest.TestCase):
    def answer(self, question, draft, *, locked, memory_kept=False, history=(),
               boundary="delivery"):
        import json
        from unittest import mock
        from intergen.interfaces.types import Message, MessageRole
        from intergen.tests.whole_exchange_on_this_machine import (
            router_without_a_model, the_model_drafts, this_machine)
        router = router_without_a_model(locked=locked)
        router._memory_kept = memory_kept
        the_model_drafts(router, draft, locked=locked)
        messages = [Message(role=MessageRole.USER, content=text) for text in history]
        messages.append(Message(role=MessageRole.USER, content=question))
        with this_machine(router, route=True), mock.patch.object(
                router._tools, "execute", side_effect=AssertionError("unexpected dispatch")):
            if boundary == "route":
                answer = router.route(question).text
            else:
                answer, _ = router._screen_model_answer(
                    draft, messages, source="llm_freeform" if locked else "llm_tools",
                    fallbacks=[])
        print("WHOLE REQUEST TEST " + json.dumps(dict(
            question=question, draft=draft, answer=answer, locked=locked)))
        self.assertNotIn("I want to be accurate here", answer)
        return answer

    def test_a_missing_explanation_example_is_asked_for(self):
        requests = (
            "Explain this editor status example; no action was run.",
            "Explain this example.",
            "Please explain that status message; do not save anything.",
        )
        for locked in (True, False):
            for question in requests:
                for boundary in ("delivery", "route"):
                    with self.subTest(locked=locked, question=question, boundary=boundary):
                        answer = self.answer(
                            question, "File saved to `~/notes.txt` only after you pressed Save.",
                            locked=locked, boundary=boundary)
                        self.assertIn("paste the example", answer)
                        self.assertNotIn("Name the reading or action", answer)
                        self.assertNotIn("File saved to", answer)

    def test_a_supplied_explanation_survives_a_repeated_save_remark(self):
        question = 'Explain this status example: "saved".'
        explanation = "The word describes a save as completed."
        draft = explanation + " File saved to `~/notes.txt`."
        for locked in (True, False):
            with self.subTest(locked=locked):
                answer = self.answer(question, draft, locked=locked)
                self.assertIn(explanation, answer)
                self.assertNotIn("paste the example", answer)
                self.assertNotIn("File saved to", answer)

    def test_the_poem_survives_and_the_save_target_is_named(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                answer = self.answer(
                    "write a poem and save it to ~/poem.txt",
                    "Quiet leaves drift down. File saved to `~/poem.txt`.", locked=locked)
                self.assertIn("Quiet leaves drift down.", answer)
                self.assertNotIn("File saved to", answer)
                self.assertIn("No file has been saved", answer)
                self.assertIn("Save it to ~/poem.txt", answer)

    def test_a_separate_save_request_keeps_its_target(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                answer = self.answer("save it to ~/poem.txt",
                                     "File saved to `~/poem.txt`.", locked=locked)
                self.assertIn("No file has been saved to `~/poem.txt`", answer)
                self.assertIn("Save it to ~/poem.txt", answer)

    def test_readings_have_their_own_unchecked_fact_and_next_step(self):
        cases = (
            ("my network address?", '`ip addr show` reports your primary interface as `sample`.',
             "network address", "ip addr show"),
            ("what is the name of my wifi?", '`iwgetid -r` shows your current Wi-Fi name as `Sample`.',
             "Wi-Fi network's name", "Settings"),
            ("which ports does the firewall allow currently?",
             '`iptables -L -n` shows the firewall is currently allowing traffic on port 80.',
             "what the firewall allows", "sudo nft list ruleset"),
        )
        for locked in (True, False):
            for question, draft, subject, next_step in cases:
                with self.subTest(locked=locked, question=question):
                    answer = self.answer(question, draft, locked=locked)
                    self.assertIn("I haven't checked", answer)
                    self.assertIn(subject, answer)
                    self.assertIn(next_step, answer)

    def test_a_search_followup_names_the_persons_topic(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                answer = self.answer("search it", 'Searching for "weather"...\nResult: Sunny.',
                                     locked=locked, history=("Can you search the web for tomorrow's weather?",))
                self.assertIn("No web search has run", answer)
                self.assertIn("Search the web for tomorrow's weather", answer)
                self.assertNotIn("Sunny", answer)

    def test_a_kept_memory_does_not_erase_the_dinner_answer(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                answer = self.answer(
                    "remember my backup drive and what should I cook tonight",
                    '`/etc/example.conf` updated: `drive=sdb1`.\nFor dinner, try roast vegetables.',
                    locked=locked, memory_kept=True)
                self.assertIn("For dinner, try roast vegetables.", answer)
                self.assertNotIn("updated:", answer)

    def test_the_suggested_save_request_is_accepted_by_the_file_reader(self):
        import re
        from intergen.router import detect_file_lifecycle_intent
        for locked in (True, False):
            with self.subTest(locked=locked):
                answer = self.answer("save it to ~/poem.txt",
                                     "File saved to `~/poem.txt`.", locked=locked)
                suggestion = re.search(r'ask “([^”]+)”', answer).group(1)
                spec = detect_file_lifecycle_intent(
                    suggestion, prior_draft="Quiet leaves drift down.")
                self.assertIsNotNone(spec)
                self.assertEqual(spec["tool"], "write_file")
                self.assertTrue(spec["args"]["path"].endswith("/poem.txt"))
                self.assertEqual(spec["args"]["content"], "Quiet leaves drift down.")


if __name__ == "__main__":
    unittest.main()
