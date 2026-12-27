# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An operand typed for a tool reaches the tool as typed, on every request
frame its keyword grammar reads and on the embedding stage: Layer 0's
corrections serve matching only.

Layer 0 (SemanticMatcher._normalize_input) corrects words and collapses
whitespace in the text every stage reads, so the operand a tool's builder cut
from it reached the tool altered: "read "/srv/x   y"" was handed /srv/x y. The
builder now builds the call again from the turn's text as typed, and a call
that is not the one reading of that text is not made: the person is told what
was read.
"""
from types import SimpleNamespace

from intergen.router import RouteResult, _LadderTurn
from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase

# What Layer 0 changes in an operand: blanks collapsed, a tab and a newline
# made a blank, a misspelling corrected, a contraction restored, a word's case.
CONTENTS = ("x   y", "x\ty", "x memroy y", "x dont y", "x\ny", "x Whats Y")


class _TypedOperandCase(TypedCommandCase):
    def _stand_in_the_embedding_stage(self, instance, tool):
        instance._try_keyword_match = lambda *a, **k: RouteResult(handled=False)
        instance._semantic._match_embeddings = lambda q: SimpleNamespace(
            intent_id=tool, tool_name=tool, score=0.99)

    def _dispatches(self, tool, ask, expected):
        """``ask`` dispatches ``expected`` on the keyword stage and on the
        embedding stage alike."""
        for path in ("keyword", "semantic"):
            with self.subTest(ask=ask, path=path):
                instance = self._router()
                if path == "semantic":
                    self._stand_in_the_embedding_stage(instance, tool)
                self._turn(instance, ask)
                self.assertEqual(self.dispatched, expected)

    def _refused_with_no_text_as_typed(self, tool, clause, instance=None):
        """A stage called on a router that routed no turn has no text as typed
        to read the operand against: the call is not made, and the refusal
        says so."""
        instance = instance or self._router()
        call, result = instance._execute_tool_for_intent(tool, clause)
        self.assertEqual(self.dispatched, [])
        self.assertEqual(call.name, tool)
        self.assertEqual(result.outcome, "not_as_typed")
        self.assertFalse(result.executed)
        self.assertIn("there was no text as you typed it to check it against",
                      result.refusal)


class AReadPathReachesTheReadToolAsTyped(_TypedOperandCase):
    FORMS = ("read {o}", "what is in {o}", "show me the contents of {o}")

    def test_a_quoted_path_is_handed_as_typed(self):
        for form in self.FORMS:
            for content in CONTENTS:
                for quote in ('"', "'"):
                    path = "/srv/" + content
                    self._dispatches("read_file", form.format(o=quote + path + quote),
                                     [("read_file", {"path": path})])

    def test_a_path_with_no_quotes_is_handed_as_typed(self):
        for form in self.FORMS:
            for word in ("memroy", "dont", "Whats"):
                path = "/srv/" + word
                self._dispatches("read_file", form.format(o=path),
                                 [("read_file", {"path": path})])

    def test_with_no_text_as_typed_the_read_is_refused(self):
        self._refused_with_no_text_as_typed("read_file", 'read "/srv/x y"')


class AnAnalyzePathReachesTheAnalyzeToolAsTyped(_TypedOperandCase):
    def test_a_quoted_path_is_handed_as_typed(self):
        for content in CONTENTS:
            path = "/srv/" + content
            for ask in (f'analyze "{path}"', f"analyze '{path}'", f'what\'s wrong with "{path}"'):
                self._dispatches("analyze_file", ask, [("analyze_file", {"path": path})])

    def test_a_path_with_no_quotes_is_handed_as_typed(self):
        for word in ("memroy", "dont", "Whats"):
            for form in ("analyze {o}", "what's wrong with {o}"):
                path = "/srv/" + word
                self._dispatches("analyze_file", form.format(o=path),
                                 [("analyze_file", {"path": path})])

    def test_with_no_text_as_typed_the_analysis_is_refused(self):
        self._refused_with_no_text_as_typed("analyze_file", 'analyze "/srv/x y"')



class AnApplicationNameReachesTheOpenToolAsTyped(_TypedOperandCase):
    # The keyword stage claims a launch only for an application it knows; the
    # embedding stage stands in for the rest, and hands the name it reads.
    def _opens(self, ask, name):
        instance = self._router()
        self._stand_in_the_embedding_stage(instance, "open_application")
        self._turn(instance, ask)
        self.assertEqual(self.dispatched, [("open_application", {"name": name})])

    def test_a_name_is_handed_as_typed(self):
        for name in ("memroy", "dont", "Whats", '"x   y"', "'x\ty'", '"x memroy y"', '"x\ny"'):
            with self.subTest(name=name):
                self._opens("open " + name, name)

    def test_with_no_text_as_typed_the_launch_is_refused(self):
        self._refused_with_no_text_as_typed("open_application", "open memroy")


class AWriteReachesTheWriteToolAsTyped(_TypedOperandCase):
    def test_the_text_to_write_is_handed_as_typed(self):
        for form in ("write {o} to ~/out.txt", "write the following to ~/out.txt: {o}"):
            for content in CONTENTS:
                for quote in ('"', "'"):
                    self._dispatches("write_file", form.format(o=quote + content + quote),
                                     [("write_file", {"path": "~/out.txt", "content": content})])
            for word in ("memroy", "dont", "Whats"):
                self._dispatches("write_file", form.format(o=word),
                                 [("write_file", {"path": "~/out.txt", "content": word})])

    def test_the_path_to_write_is_handed_as_typed(self):
        for content in CONTENTS:
            for quote in ('"', "'"):
                if quote == "'" and content in ("x dont y", "x Whats Y"):
                    # The apostrophe Layer 0 restores closes the quote, so the
                    # write grammar reads no path and no call is built, before
                    # and after this change: nothing is handed over.
                    continue
                path = "~/" + content
                ask = f"write hello to {quote}{path}{quote}"
                if "\t" in content or "\n" in content:
                    for stage in ("keyword", "semantic"):
                        with self.subTest(ask=ask, path=stage):
                            instance = self._router()
                            if stage == "semantic":
                                self._stand_in_the_embedding_stage(instance, "write_file")
                            refusal = self._turn(instance, ask)
                            self.assertEqual(self.dispatched, [])
                            self.assertIn("file name with a line break or control character", refusal.text)
                            self.assertIn("Nothing was written", refusal.text)
                else:
                    self._dispatches("write_file", ask, [("write_file", {"path": path, "content": "hello"})])
        for word in ("memroy", "dont", "Whats"):
            self._dispatches("write_file", f"write hello to ~/{word}",
                             [("write_file", {"path": "~/" + word, "content": "hello"})])

    def test_with_no_text_as_typed_the_write_is_refused(self):
        self._refused_with_no_text_as_typed("write_file", 'write hello to "~/x y"')


class APackageReachesThePackageToolAsTyped(_TypedOperandCase):
    def _router(self, printed=None):
        instance = super()._router(printed)
        # Only the original spellings are installed, never their corrections.
        instance._installed_here = {"memroy", "dont", "whats"}.__contains__
        return instance

    # verb -> the act the package builder reads for it
    VERBS = {"install": "install", "remove": "remove", "uninstall": "remove",
             "upgrade": "update", "update": "update"}

    def test_a_package_is_handed_as_typed(self):
        # The builder reads a package name in lower case, as it always has;
        # what Layer 0 corrected is the person's again.
        for verb, action in self.VERBS.items():
            for word in ("memroy", "dont", "Whats"):
                self._dispatches("manage_packages", f"{verb} {word}",
                                 [("manage_packages", {"action": action,
                                                       "package": word.lower()})])

    def test_an_upgrade_of_one_package_is_not_widened_to_every_package(self):
        # Layer 0 made the name a contraction, which no package name holds,
        # and the update was read as one of the whole system.
        for verb in ("upgrade", "update"):
            for word in ("dont", "Whats"):
                self._dispatches("manage_packages", f"{verb} {word}",
                                 [("manage_packages", {"action": "update",
                                                       "package": word.lower()})])

    def test_with_no_text_as_typed_the_package_act_is_refused(self):
        self._refused_with_no_text_as_typed("manage_packages", "install memroy")


class AServiceReachesTheServiceToolAsTyped(_TypedOperandCase):
    # The service manager is stood in where the builder asks it about a unit:
    # it knows the units named, and no other.
    def _router_knowing(self, *units):
        instance = self._router()
        instance._read_service_unit = lambda name, *a, **k: (
            ("known", name, "") if name in units else ("unknown", "", f"{name!r} is not known"))
        return instance

    def test_a_service_is_handed_as_typed(self):
        # The manager knows the unit typed and the one Layer 0 reads, so the
        # call is built from either; the unit typed is the one handed on. (A
        # restored contraction is no unit name, so "restart dont" builds no
        # call before or after this change.)
        for word, corrected in (("memroy", "memory"),):
            for path in ("keyword", "semantic"):
                with self.subTest(word=word, path=path):
                    instance = self._router_knowing(word, corrected)
                    if path == "semantic":
                        self._stand_in_the_embedding_stage(instance, "manage_services")
                    self._turn(instance, f"restart {word}")
                    self.assertEqual(self.dispatched, [("manage_services", {"action": "restart",
                                                                            "service": word})])

    def test_a_unit_the_manager_knows_only_as_corrected_is_not_restarted(self):
        # Layer 0 made memroy memory, and the manager knows memory: the unit
        # typed is not one it knows, so nothing is restarted, and the person
        # is told what was read.
        instance = self._router_knowing("memory")
        result = self._turn(instance, "restart memroy")
        self.assertEqual(self.dispatched, [])
        self.assertIn("I read the service as `memory`", result.text)

    def test_with_no_text_as_typed_the_service_act_is_refused(self):
        self._refused_with_no_text_as_typed("manage_services", "restart memroy",
                                            self._router_knowing("memroy"))


class ASearchReachesTheSearchToolAsTyped(_TypedOperandCase):
    def test_the_explicit_lookup_searches_as_typed(self):
        # The explicit lookup's entry hands the search on itself (its act,
        # _act_explicit_search_run), before the keyword stage and the
        # embedding stage, so it is asked on its own path.
        for query in ("memroy", "dont", "Whats", '"x   y"', '"x memroy y"', "x\ty"):
            with self.subTest(query=query):
                router = self._router()
                if query == "dont":
                    # A negator, even as the very word searched for, holds an
                    # explicit search (router._ask_held_by_its_words): nothing
                    # is sent on its turn, and one yes sends it as typed.
                    from unittest import mock as _mock
                    from intergen import net_diagnostics
                    with _mock.patch.object(net_diagnostics, "has_default_route", return_value=True):
                        self._turn(router, "search the web for " + query)
                        self.assertEqual(self.dispatched, [])
                        self._turn(router, "yes")
                else:
                    self._turn(router, "search the web for " + query)
                self.assertEqual(self.dispatched, [("web_search", {"query": query})])

    def test_with_no_text_as_typed_the_search_is_refused(self):
        self._refused_with_no_text_as_typed("web_search", "find memroy online")

    def test_with_no_text_as_typed_the_explicit_lookup_is_refused(self):
        # The explicit lookup's own hand-over (_typed_search), asked of the
        # entry's claim and act on a router that routed no turn: the search
        # is not made, and the refusal says so.
        router = self._router()
        turn = _LadderTurn("search the web for memroy", decide_only=False,
                           review_callback=None)
        turn.t0, turn.original_input, turn.forget_in_compound = 0.0, turn.user_input, False
        result = router._act(turn, router._claim_explicit_web_search(turn))
        self.assertEqual(self.dispatched, [])
        self.assertEqual([r.outcome for r in result.tool_results], ["not_as_typed"])
        self.assertIn("there was no text as you typed it to check it against", result.text)
