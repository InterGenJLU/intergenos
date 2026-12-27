"""A question about a documented fact gets its answer and the verified page."""

import hashlib
import json

import pytest

from intergen.howto import named_outright
from intergen.tests.test_a_question_for_the_manual_is_answered_from_its_page import (  # noqa: F401
    named_manual, walked)
from intergen.tests.test_truth_screens import _router
from intergen.tests.test_wiki_citations import _good_verify
from intergen.wiki_citations import WikiCitations


CASES = [
    ("Where should I file an ordinary InterGenOS bug report or feature request?",
     "github.com/InterGenJLU/intergenos/issues", "dev/contributing"),
    ("Would you check the manual for me and tell me which file holds the trusted key for the mirror index?",
     "/etc/pkm/trusted.gpg", "packages/repositories"),
    ("My app crashed: image-viewer[812] fatal signal 11 (core dumped). "
     "Which release field does the troubleshooting guide ask me to include with this report?",
     "PRETTY_NAME", "troubleshooting/methodology"),
    ("Which part of the one-page guide should I read to see if InterGenOS is right for me?",
     "5-minute version", "start-here/one-page"),
    ("What example of a binary input does the introduction give for the devices in my computer?",
     "firmware", "start-here/what-intergenos-is"),
    ("What package supplies the local copy of the full manual for offline use?",
     "intergenos-wiki", "sysadmin/offline"),
    ("Which file in the accounts guide holds local group definitions?",
     "/etc/group", "sysadmin/users-services"),
    ("After opting out of InterGen, which folder still holds the downloaded models?",
     "/var/lib/intergen/models/", "assistant/privacy"),
]


@pytest.fixture(scope="module", params=[True, False], ids=["locked", "native"])
def router(request, tmp_path_factory):
    root = tmp_path_factory.mktemp("wiki")
    pages = {}
    for _, body, name in CASES:
        page = root / (name + ".html")
        page.parent.mkdir(exist_ok=True)
        page.write_text(body)
        pages[name + ".html"] = hashlib.sha256(page.read_bytes()).hexdigest()
    (root / "pages-manifest.json").write_text(json.dumps({"manifest_version": 1, "pages": pages}))
    (root / "pages-manifest.json.asc").write_text("signature fixture")
    reader = _router(locked=request.param)
    reader._wiki_citations = WikiCitations(doc_root=root, gpg_verify=_good_verify)
    return reader


@pytest.mark.parametrize(("question", "fact", "page"), CASES)
def test_reference_question_gets_the_fact_and_its_own_page(router, question, fact, page):
    router.reset_conversation_state()
    result = router.route(question)
    assert result.source == "explain"
    assert fact in result.text
    assert page + ".html" in result.text
    assert not result.tool_calls
    assert not router._conv.pending_action_offer
    assert not router._conv.pending_search_offer


def test_a_new_question_changes_the_page(router):
    router.reset_conversation_state()
    assert "/etc/group" in router.route("Where are local groups defined?").text
    answer = router.route("Which package provides the offline manual?").text
    assert "intergenos-wiki" in answer
    assert "sysadmin/offline.html" in answer
    assert "/etc/group" not in answer


@pytest.mark.parametrize("question", [
    "Where do I report a security vulnerability in InterGenOS?",
    "Where do I file a Firefox bug report?",
    "Which file holds the private key for my own mirror index?",
    "Where can I find the private key for my company repository index?",
    "Check the mirror index signature for me.",
    "Which release field is set on this machine?",
    "Which section of the one-page guide explains the network?",
    "What is an example of a binary input device?",
    "What package supplies the offline manual for Python?",
    "Which file holds the list of my local groups?",
    "Show me the local groups and remove the one called test.",
    "Are my downloaded models still there after I disabled InterGen?",
    "Write a story about where the model files are kept after disabling InterGen.",
])
def test_related_words_do_not_choose_a_reference_answer(question):
    assert not named_outright(question).startswith("reference-")


@pytest.mark.parametrize(("question", "fact", "_"), CASES)
def test_the_fact_precedes_a_nearby_page_on_a_manual_turn(named_manual, question, fact, _):  # noqa: F811
    answer = named_manual.walker.route(question)
    assert answer.source == "explain"
    assert fact in answer.text
    assert not named_manual.handed
    assert not named_manual.manual.asked


@pytest.mark.parametrize(("question", "subject"), [
    ("Where do I report an InterGenOS bug?", "issues"),
    ("How can I request a feature for InterGenOS?", "issues"),
    ("Where is the mirror index public key stored?", "index-key"),
    ("Which version field goes in my report?", "report-field"),
    ("Please, which section of the one-page overview helps me decide if InterGenOS is for me?", "overview"),
    ("What would be an example of a binary input in InterGenOS?", "firmware"),
    ("Which package installs the local wiki?", "offline"),
    ("What file defines local groups?", "groups"),
    ("Where are the models stored if I disable InterGen?", "models"),
])
def test_plain_questions_have_the_same_subject(router, question, subject):
    router.reset_conversation_state()
    entry, _ = router._howto.retrieve(question)
    assert entry and entry.id == "reference-" + subject
    assert entry.answer in router.route(question).text


@pytest.mark.parametrize("index", ["mirror", "repository", "pkm", "package"])
def test_an_index_in_the_manual_is_not_a_market_index(router, index):
    router.reset_conversation_state()
    question = f"Where can I find the trusted key for the {index} index?"
    assert router._try_current_data_offer(question, 0) is None
    assert "/etc/pkm/trusted.gpg" in router.route(question).text
    assert not router._conv.pending_search_offer


@pytest.mark.parametrize("question", [
    "Where can I find the private key for the mirror index?",
    "Which file holds the private key for the mirror index?",
])
def test_the_private_signing_key_is_not_a_client_key(router, question):
    router.reset_conversation_state()
    assert router._try_current_data_offer(question, 0) is None
    result = router.route(question)
    assert "hardware token" in result.text and "/etc/pkm/trusted.gpg" not in result.text
    assert not result.tool_calls and not router._conv.pending_search_offer


@pytest.mark.parametrize("question", [
    "Which OS version field goes in a bug report?",
    "Which OS version field should I include in a crash report?",
    "According to the manual, which OS version field goes in a bug report?",
])
def test_report_field_in_a_document_is_not_a_live_reading(router, question):
    router.reset_conversation_state()
    answer = router.route(question)
    assert answer.source == "explain" and not answer.tool_calls
    assert "PRETTY_NAME" in answer.text
    assert "troubleshooting/methodology.html" in answer.text
