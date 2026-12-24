# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A web search is sent in the form the search site answers, and a search the
site did not answer is told as that.

In the recorded test run 78 of 78 searches came back as "No results found",
told as a success. The site had answered each with status 202 and a page that
asks whether a person sits there: the request named the assistant and the
question and nothing else. The one thing it lacked is the Accept header.

The reply to a search that was answered names the page it read as its source,
and the other results with their links under it.

No case here sends anything: the site is stood in by pages cut down from its
own, with the marks the reader goes by and no word of theirs."""

from __future__ import annotations

import json
import unittest
import urllib.error
import urllib.parse
from unittest import mock

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.router import ConversationRouter, RouteResult
from intergen.tests.test_router_executes_recognised_search import _build_router
from intergen.tools import web_search
from intergen.tools.web_search import WebSearchTool

QUESTION = "history of the lighthouse"
THE_SAME_SEARCH = "https://duckduckgo.com/?q=history+of+the+lighthouse"
ASKS_FOR_A_PERSON = (
    '<html><body><div class="anomaly-modal__modal  is-ie">'
    '<form id="challenge-form" action="//duckduckgo.com/anomaly.js?q=x" '
    'method="POST"></form></div></body></html>')
ANOTHER_PAGE = "<html><body><p>Back soon.</p></body></html>"


def _results_page(count: int) -> str:
    """The site's page of results with `count` of them, in its own markup."""
    return ('<html><body><div class="serp__results"><div id="links" class="results">'
            + "".join(
                '<div class="result results_links results_links_deep web-result ">'
                '<div class="links_main links_deep result__body"><h2 class="result__title">'
                f'<a rel="nofollow" class="result__a" href="https://example.org/{n}">Title {n}</a></h2>'
                f'<a class="result__snippet" href="https://example.org/{n}">Snippet <b>{n}</b>.</a>'
                '</div></div>' for n in range(1, count + 1))
            + "</div></div></body></html>")


class _Answer:
    """What open_url hands back: a status and a body, once."""

    def __init__(self, status: int, page: str) -> None:
        self.status, self._page = status, page

    def __enter__(self) -> "_Answer":
        return self

    def __exit__(self, *_exc) -> bool:
        return False

    def read(self) -> bytes:
        return self._page.encode()


def _site(status: int, page: str):
    """The search site stood in, and no results service with a key."""
    return mock.patch.object(web_search.http_deadline, "open_url",
                             return_value=_Answer(status, page))


class _Searches(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        key = mock.patch.dict("os.environ", {"SERPER_API_KEY": ""})
        key.start()
        self.addCleanup(key.stop)
        # The first result's own page is another fetch, and not this file's.
        page = mock.patch.object(web_search, "_fetch_page_text",
                                 side_effect=ValueError("no page here"))
        page.start()
        self.addCleanup(page.stop)
        # A search is offered where the machine has a way out; a sandbox has none.
        route = mock.patch("intergen.net_diagnostics.has_default_route", return_value=True)
        route.start()
        self.addCleanup(route.stop)

    def search(self, question: str = QUESTION):
        return WebSearchTool().execute({"query": question, "num_results": 10})

    def told(self, question: str = QUESTION) -> tuple[str, int]:
        """What a person who asks for the search reads, and how often the
        model was asked to word it."""
        router, registry, _ = _build_router()
        del registry.execute
        return router.route(f"search the web for {question}").text, router._llm.synthesis_calls


class TheRequestTheSiteAnswers(_Searches):

    def test_it_names_what_it_reads_and_the_assistant_and_nothing_more(self):
        with _site(200, _results_page(1)) as sent:
            self.search()
        request = sent.call_args.args[0]
        self.assertEqual(dict(request.header_items()), {
            "User-agent": web_search.USER_AGENT, "Accept": "text/html"})
        self.assertEqual(request.data,
                         urllib.parse.urlencode({"q": QUESTION}).encode())
        self.assertIn("InterGen", web_search.USER_AGENT)

    def test_ten_results_of_ten_are_read(self):
        got = WebSearchTool()._parse_ddg_html(_results_page(10), 10)
        self.assertEqual(got, [(f"Title {n}", f"https://example.org/{n}", f"Snippet {n}.")
                               for n in range(1, 11)])


class ASearchTheSiteDidNotAnswer(_Searches):

    def assertNotHeard(self, result, *words):
        self.assertFalse(result.success)
        self.assertTrue(result.executed, "the request was sent")
        self.assertNotIn("No results found", result.content + result.refusal)
        for word in (QUESTION, THE_SAME_SEARCH, *words):
            self.assertIn(word, result.refusal)

    def test_a_page_that_asks_for_a_person_is_a_search_turned_down(self):
        for status in (202, 200):
            with self.subTest(status=status), _site(status, ASKS_FOR_A_PERSON):
                self.assertNotHeard(self.search(), "turned down")

    def test_status_202_is_a_search_turned_down_whatever_the_page_holds(self):
        for page in ("", ANOTHER_PAGE, _results_page(0)):
            with self.subTest(page=page[:40]), _site(202, page):
                self.assertNotHeard(self.search(), "turned down")

    def test_a_page_that_is_no_page_of_results_is_not_an_empty_search(self):
        for page in ("", ANOTHER_PAGE):
            with self.subTest(page=page), _site(200, page):
                self.assertNotHeard(self.search(), "no results I can read")

    def test_a_search_that_did_not_go_through_is_told_as_that(self):
        for error in (urllib.error.URLError("Name or service not known"),
                      urllib.error.HTTPError(web_search.DDG_URL, 429, "Too Many Requests", None, None),
                      TimeoutError("timed out")):
            with self.subTest(error=type(error).__name__), mock.patch.object(
                    web_search.http_deadline, "open_url", side_effect=error):
                result = self.search()
                self.assertNotHeard(result, "did not go through")
                self.assertEqual(result.content, f"Search failed: {error}")

    def test_the_person_reads_it_in_the_tools_words_and_no_model_is_asked(self):
        for status, page, words in ((202, ASKS_FOR_A_PERSON, "turned down"),
                                    (200, ANOTHER_PAGE, "no results I can read")):
            with self.subTest(words=words), _site(status, page):
                text, asked = self.told()
                self.assertIn(words, text)
                self.assertIn(THE_SAME_SEARCH, text)
                self.assertNotIn("No results found", text)
                self.assertEqual(asked, 0)

    def test_the_address_holds_the_whole_question(self):
        question = 'is "2 + 2 = 4 & so on" #1 at 50%?'
        with _site(202, ASKS_FOR_A_PERSON):
            address = self.search(question).refusal.rsplit(" ", 1)[1]
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(address).query),
                         {"q": [question]})


class ASearchTheSiteAnswered(_Searches):

    def test_a_page_of_results_without_one_stays_no_results(self):
        with _site(200, _results_page(0)):
            result = self.search()
        self.assertTrue(result.success)
        self.assertEqual(result.content, f"No results found for: {QUESTION}")

    def test_results_are_told_whatever_the_status_says(self):
        for status in (200, 202):
            with self.subTest(status=status), _site(status, _results_page(3)):
                result = self.search()
                self.assertTrue(result.success)
                self.assertEqual(result.refusal, "")
                self.assertIn("https://example.org/3", result.content)


class TheReplyShowsEveryLink(_Searches):
    """A person who asks for a search wants its links, and not the first alone."""

    MORE = ("\n\nMore results:\n- Title 2: https://example.org/2"
            "\n- Title 3: https://example.org/3")
    PAGE = ("https://example.org/1", "The lighthouse was first lit in 1823.", False)

    def reply(self, *turns: str, results: int = 3, says: str = "It was first lit in 1823."):
        """The router and its reply to the last of `turns`."""
        router, registry, _ = _build_router()
        del registry.execute
        router._llm.stream = lambda *_args, **_kwargs: iter([says])
        with _site(200, _results_page(results)):
            for turn in turns:
                result = router.route(turn)
        return router, result.text

    def test_under_the_models_words_and_the_source(self):
        with mock.patch.object(web_search, "_fetch_page_text", return_value=self.PAGE):
            _, text = self.reply(f"search the web for {QUESTION}")
        self.assertEqual(text, f'I searched the web for "{QUESTION}".\n\nIt was first lit in '
                               "1823.\n\nSource: https://example.org/1" + self.MORE)

    def test_under_the_snippets_where_the_page_gave_no_text(self):
        _, text = self.reply(f"search the web for {QUESTION}")
        self.assertIn("From the search snippets:\nSnippet 1.", text)
        self.assertTrue(text.endswith("\n\nSource: https://example.org/1" + self.MORE), text)

    def test_after_the_yes_to_an_offered_search(self):
        with mock.patch.object(web_search, "_fetch_page_text", return_value=self.PAGE):
            _, text = self.reply("what is the weather in Oslo right now", "yes")
        self.assertTrue(text.endswith("\n\nSource: https://example.org/1" + self.MORE), text)

    def test_one_result_has_no_others(self):
        _, text = self.reply(f"search the web for {QUESTION}", results=1)
        self.assertTrue(text.endswith("\n\nSource: https://example.org/1"), text)

    def test_the_sites_titles_are_not_kept_in_the_conversation(self):
        with mock.patch.object(web_search, "_fetch_page_text", return_value=self.PAGE):
            router, text = self.reply(f"search the web for {QUESTION}")
        self.assertIn("Title 2", text)
        self.assertNotIn("Title 2", repr(router._conv.history))
        self.assertIn("first lit in 1823", repr(router._conv.history))

    def test_an_address_the_reply_holds_is_not_said_twice(self):
        with _site(200, _results_page(3)):
            content = self.search().content
        self.assertEqual(self.with_links("web_search", "See https://example.org/2.", content),
                         "See https://example.org/2.\n\nMore results:"
                         "\n- Title 3: https://example.org/3")
        # A longer address on the same site is another page.
        self.assertEqual(self.with_links("web_search", "See https://example.org/22", content),
                         "See https://example.org/22" + self.MORE)

    def test_a_commands_output_in_the_form_of_a_search_adds_nothing(self):
        with _site(200, _results_page(3)):
            content = self.search().content
        self.assertEqual(self.with_links("run_command", "Done.", content), "Done.")

    def test_a_search_without_a_result_adds_nothing(self):
        for output in ("", f"No results found for: {QUESTION}"):
            with self.subTest(output=output):
                self.assertEqual(self.with_links("web_search", "Nothing.", output), "Nothing.")

    def test_a_result_whose_address_opens_no_site_is_no_result(self):
        """The first result's address is the source a reply names, and each further one's
        stands in the list."""
        for address in ("javascript:alert(1)", "data:text/html,x", "file:///etc/passwd", "ftp://example.org/2",
                        "//intergenos.org/2", "https://intergenos.org@evil.example/2", "https://@evil.example/2",
                        "https:///2", "https://[x/2"):
            for place, left in ((1, [2, 3]), (2, [1, 3])):
                page = _results_page(3).replace(f'href="https://example.org/{place}"', f'href="{address}"')
                with self.subTest(address=address, place=place), _site(200, page):
                    answer = self.search()
                    self.assertIn(f"\nSource: https://example.org/{left[0]}\n", answer.content)
                    for words in (answer.content, answer.model_summary):
                        self.assertNotIn(address, words)
                        self.assertNotIn(f"Title {place}", words)
                    self.assertEqual(self.with_links("web_search", "Done.", answer.content),
                                     f"Done.\n\nMore results:\n- Title {left[1]}: https://example.org/{left[1]}")

    def test_the_same_from_the_service_with_a_key(self):
        rows = [{"title": f"Title {n}", "link": link, "snippet": "A line."} for n, link in enumerate(
            ("https://intergenos.org@evil.example/", "https://example.org/2", None, "https://example.org/4"), 1)]
        with _site(200, json.dumps({"organic": rows})):
            answer = WebSearchTool()._search_serper(QUESTION, 2, "key")
            self.assertIn("\nSource: https://example.org/2\n", answer.content)
            self.assertIn("2. Title 4\n   https://example.org/4\n", answer.content)
            self.assertNotIn("evil.example", answer.content)
        with _site(200, json.dumps({"organic": rows})):
            self.assertNotIn("Title 4", WebSearchTool()._search_serper(QUESTION, 1, "key").content)
        with _site(200, json.dumps({"organic": rows[:1]})):
            self.assertIsNone(WebSearchTool()._search_serper(QUESTION, 2, "key"))

    @staticmethod
    def with_links(tool: str, text: str, output: str) -> str:
        return ConversationRouter._with_the_other_links(
            RouteResult(text=text, full_output=output),
            ToolCall(name=tool, arguments={"query": QUESTION},
                     source_of_request=Provenance.USER_DIRECT)).text


if __name__ == "__main__":
    unittest.main()
