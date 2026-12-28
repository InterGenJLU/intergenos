"""Search fallbacks use only the results already in hand."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from intergen.interfaces.types import ToolResult
from intergen.router import ConversationRouter, RouteResult
from intergen.spotlighting import for_the_person, wrap_ingress_content
from intergen.tests.test_truth_screens import _router


LEAD = "The results give no plain answer."
MENU = "HOME\nFORECAST\nLocal\nGraphical\nAviation\nMarine\nNEWS\nSEARCH\nAll Offices"
FRAME = "Web search evidence v1: "


def evidence(page="", count=5):
    results = [{"url": f"https://example.org/{i}", "title": f"Result {i}",
                "snippet": f"Desk {i} opens at 09:30."} for i in range(count)]
    return dict(source=results[0]["url"], query="office hours", page=page, results=results)


def search(data, *, marked=False, tail=""):
    content = FRAME + json.dumps(data) + tail
    if marked:
        content = wrap_ingress_content(content, "hours", "web_search")
    return ToolResult(name="web_search", call_id="query", content=content)


def check(text):
    shown = for_the_person(text)
    assert shown.startswith(LEAD) and shown.count(LEAD) == 1
    assert FRAME not in shown and '"results":' not in shown
    assert "FORECAST" not in shown and "Aviation" not in shown
    for i in range(3):
        assert f"Result {i}" in shown
        assert shown.count(f"https://example.org/{i}") == 1
        assert f"Desk {i} opens at 09:30." in shown
    assert "Result 3" not in shown and "example.org/3" not in shown


@pytest.mark.parametrize("marked", [False, True])
def test_several_results_keep_prices_and_times_with_their_sources(marked):
    item = search(evidence(), marked=marked)
    text = ConversationRouter._content_result_answer(item)
    assert text
    check(text)
    route = RouteResult(text=text, source="llm_tools", full_output=item.content)
    check(ConversationRouter._with_the_other_links(route, SimpleNamespace(name="web_search")).text)


@pytest.mark.parametrize("marked", [False, True])
def test_a_rejected_summary_never_shows_the_frame_or_menu(marked):
    item = search(evidence(MENU), marked=marked, tail="\nSource: site\nPage excerpt:\n" + MENU)
    router = _router()
    check(router._tool_output_answer("web_search", item.content, succeeded=True))
    router._llm.chat.assert_not_called()


def test_a_single_readable_snippet_stays_exact():
    item = search(evidence(count=1))
    assert ConversationRouter._content_result_answer(item) == (
        "The page returned no readable text. From the search snippets:\n"
        "Desk 0 opens at 09:30.\n\nSource: https://example.org/0")


def test_only_a_title_and_a_real_link_can_be_shown_as_a_source():
    data = evidence()
    data["results"][0].update(title="[link](unsafe)\n## heading", snippet="One price is $32.")
    data["results"][1]["url"] = "file:///tmp/fiction"
    data["results"][2]["url"] = data["results"][0]["url"]
    item = search(data)
    text = ConversationRouter._content_result_answer(item)
    assert "[link]" not in text and "\n##" not in text and "file:" not in text
    assert "$32" in text and text.count("https://example.org/0") == 1


@pytest.mark.parametrize("output", [FRAME + '{"source":"incomplete', FRAME + "[]",
                                    FRAME + '{"page":1,"results":[null]}'])
def test_an_unreadable_frame_is_not_a_source(output):
    text = _router()._tool_output_answer("web_search", output, succeeded=True)
    assert text.startswith(LEAD) and FRAME not in text and "incomplete" not in text


def test_the_reason_for_withholding_still_comes_first():
    item = search(evidence())
    item.content_withheld = True
    item.withheld_reason = "Unavailable."
    assert ConversationRouter._content_result_answer(item) == (
        "The returned content was withheld. Unavailable.")


@pytest.mark.parametrize("draft", ["", "Here is the link.", FRAME + '{"page":"HOME"}', MENU])
def test_no_model_retry_after_rejection(draft):
    item = search(evidence(MENU))
    router = _router()
    router._llm.chat = Mock(return_value=SimpleNamespace(
        text=draft, quality_passed=bool(draft), semantic_flags=[]))
    text = router._synthesize_tool_result(
        "When does it open?", "web_search", "Summary", raw_output=item.content,
        success=True, tool_result=item)
    check(text)
    assert router._llm.chat.call_count <= 1


def test_a_short_answer_keeps_the_evidence_link():
    item = search(evidence("The office opens at 09:30."))
    router = _router()
    router._llm.chat = Mock(return_value=SimpleNamespace(
        text="The office opens at 09:30.", quality_passed=True, semantic_flags=[]))
    text = router._synthesize_tool_result(
        "When does it open?", "web_search", "Summary", raw_output=item.content,
        success=True, tool_result=item)
    assert text == "The office opens at 09:30.\n\nSource: https://example.org/0"
    router._llm.chat.assert_called_once()


def test_a_menu_does_not_take_the_prices_below_it_with_it():
    item = search(evidence(MENU + "\nAdmission is $14 for adults."))
    text = _router()._tool_output_answer("web_search", item.content, succeeded=True)
    check(text)
    assert "Admission is $14 for adults." in text


def test_a_menu_in_one_snippet_does_not_hide_the_next():
    data = evidence()
    data["results"][0]["snippet"] = "Home | About | Contact | Menu | Search"
    text = ConversationRouter._content_result_answer(search(data))
    assert "Home | About" not in text
    assert "Desk 1 opens at 09:30." in text


def test_search_data_repeated_by_a_model_is_not_an_answer():
    data = evidence("Local offices open at 09:30.")
    item = search(data)
    router = _router()
    router._llm.chat = Mock(return_value=SimpleNamespace(
        text=json.dumps(data), quality_passed=True, semantic_flags=[]))
    text = router._synthesize_tool_result(
        "When does it open?", "web_search", "Summary", raw_output=item.content,
        success=True, tool_result=item)
    check(text)
    assert router._synth_renderer(True) == "tool_content"
    router._llm.chat.assert_called_once()
