"""A question for the manual is answered by the model from the page that the
manual's search hands over, by the route of the kind manual: nothing stands in
front of that page, and what is no question for the manual, or has no page,
goes on as without the route."""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import pytest

from intergen import route_dispatch as rd
from intergen import router
from intergen.class_routes import manual_page
from intergen.howto import HowtoCorpus
from intergen.llm import LLMResponse
from intergen.tests.test_a_kind_of_request_goes_to_its_routes_or_back_to_the_ladder import (  # noqa: F401
    ON, _kinds, _namer, rows, walked)
from intergen.tests.test_wiki_citations import _good_verify
from intergen.wiki_citations import WikiCitations
from intergen.wiki_retrieval import WikiHit

QUESTION = "Which level of the teaching guide lets me ask why before a package install?"
PASSAGE = "At the level CONFIRM each act waits for your word, and you can ask why before a package install goes on."
CITED = "Source: [Teaching Mode](file:///usr/share/doc/intergenos/wiki/assistant/teaching-mode.html)"
NOTES = "Packages are installed with pkm install NAME."


OFFLINE = "What package supplies the local copy of the full manual for offline use?"
OFFLINE_PAGE = "sysadmin/offline.html"


class _Manual:
    """An installed manual that has the one page, or none."""

    available = True
    pages = ("assistant/teaching-mode.html", "desktop/gaming-steam.html", "install/recovery.html", "security/kernel-hardening.html")

    def __init__(self, has_the_page: bool = True) -> None:
        self.has_the_page, self.asked = has_the_page, []

    def retrieve(self, query):  # noqa: ANN001, ANN201
        self.asked.append(query)
        if self.has_the_page and query == OFFLINE:
            return WikiHit(OFFLINE_PAGE, "Offline", "The offline manual ships in intergenos-wiki.", 0.7,
                           "Source: [Offline](file:///usr/share/doc/intergenos/wiki/sysadmin/offline.html)")
        return WikiHit("assistant/teaching-mode.html", "Teaching Mode", PASSAGE, 0.7, CITED) if self.has_the_page else None


@pytest.fixture
def named_manual(walked, monkeypatch, tmp_path):  # noqa: F811
    """The router on a turn that is named manual, with the one page, with notes
    on installed tools that speak to every request, and the requests that the
    model was handed."""
    walker, handed = walked.router, []
    _kinds(monkeypatch, "manual", **ON)
    _namer(monkeypatch, rd.Named("manual", 0.9))
    monkeypatch.setattr(walker, "_wiki_retrieval", _Manual(), raising=False)
    # the programs of this machine, constructed: steam, gaming and screen are such names and subjects as well
    monkeypatch.setattr(walker._pkm_record, "index_entry",
                        lambda name: {"name": name} if name in ("git", "nginx", "python", "steam", "gaming", "screen") else None)
    monkeypatch.setattr(walker._pkm_record, "installed", lambda _name: None)
    for page in ("man1/grep.1", "man1/rsync.1", "man1/tar.1", "man8/sshd.8", "man1/screen.1"):
        (tmp_path / page).parent.mkdir(exist_ok=True)
        (tmp_path / page).touch()
    monkeypatch.setattr(manual_page, "_MAN", tmp_path, raising=False)
    monkeypatch.setattr(walker, "_reference", SimpleNamespace(
        lookup=lambda _text: NOTES, conventions=lambda: "", reads_this_machine=lambda _text: False), raising=False)

    def chat(messages, **_fields):  # noqa: ANN001, ANN003, ANN202
        handed.append("\n".join(str(message.content) for message in messages))
        return LLMResponse(text="The level CONFIRM: each act waits for your word there, and you can ask why.", model="a stand-in")

    monkeypatch.setattr(walker._llm, "chat", chat)
    walker.reset_conversation_state()
    return SimpleNamespace(walker=walker, handed=handed, manual=walker._wiki_retrieval)


def _routes(written) -> list:  # noqa: ANN001
    return [(event, detail.get("route")) for event, detail in written if event != "kind_choice"]


def test_the_model_answers_from_the_page_and_the_page_is_cited(named_manual, rows):  # noqa: F811
    result = named_manual.walker.route(QUESTION)
    assert (result.source, result.handled) == ("llm_freeform", True)
    assert result.text.startswith("The level CONFIRM") and CITED in result.text
    assert len(named_manual.handed) == 1 and PASSAGE in named_manual.handed[0]
    assert NOTES not in named_manual.handed[0]      # the notes do not stand in front of the page
    assert named_manual.manual.asked == [QUESTION]  # and the manual is asked once
    assert _routes(rows) == [("kind_route_answered", "manual_page")]


def test_a_streamed_turn_hands_the_page_on_to_its_frontend(named_manual):
    result = named_manual.walker.route(QUESTION, decide_only=True)
    assert (result.source, result.handled, named_manual.handed) == ("llm_freeform", False, [])
    assert (result.handed_on.grounding_kind, result.handed_on.passage, result.handed_on.citation) == ("wiki", PASSAGE, CITED)


@pytest.mark.parametrize("text", [
    # what is to be done, which has its card or its own refusal in the ladder
    "need git installed", "take a screenshot of the desktop", "undo the last package update", "search for a video editor",
    "just the first part, it is for a friend",
    # what is the person's own
    "what editor do I use?", "do I have a printer connected?", "is my firewall on right now?", "what's my backup drive?",
    "so, are my printers set up?", "is this machine encrypted?"])
def test_what_is_no_question_for_the_manual_goes_on_without_the_route(named_manual, rows, text):  # noqa: F811
    named_manual.walker.route(text, decide_only=True)
    assert ("kind_route_answered", "manual_page") not in _routes(rows)


@pytest.mark.parametrize("text", ["how do I encrypt my disk", "how do I change my keyboard layout?", "how do I check the firewall"])
def test_a_how_to_of_our_own_stands_in_front_of_the_page(named_manual, rows, text):  # noqa: F811
    assert named_manual.walker.route(text, decide_only=True).source == "explain"
    assert ("kind_route_answered", "manual_page") not in _routes(rows)


def test_without_a_page_the_turn_is_the_ladders(named_manual, rows):  # noqa: F811
    named_manual.manual.has_the_page = False
    result = named_manual.walker.route("which level lets me ask why?", decide_only=True)
    assert _routes(rows) == [("kind_routes_declined", None)] and "installed manual" not in (result.text or "")


def test_a_request_that_names_the_manual_is_told_that_no_page_was_found(named_manual, rows):  # noqa: F811
    named_manual.manual.has_the_page = False
    result = named_manual.walker.route(QUESTION)
    assert result.text.startswith("I searched the installed manual and found no page that answers this.")
    assert (result.source, result.used_llm, named_manual.handed) == ("direct_answer", False, [])
    assert _routes(rows) == [("kind_route_answered", "manual_page")]


@pytest.mark.parametrize("has_the_page", [True, False])
@pytest.mark.parametrize("text", [
    # a program's own man page
    "what does the manual page for grep say about -r?", "how do I read the manual page of rsync?",
    "what does the man page for tar say about --exclude?", "what does the rsync manual page say about -a?",
    # the manual of another program, project or device
    "where do I find the docs for the nginx config file?", "can you show me the docs for git rebase?",
    "what does the Arch wiki say about hooks?", "what do the python docs say about generators?",
    "what does nginx's documentation say about workers?", "what is a good style guide for python code?",
    "what does my router manual say about port forwarding?", "where can I find the user manual for my printer?",
    "which page of the printer's manual shows the error lights?", "show me the grep manual page", "what does man grep say",
    "what does man 8 sshd say?", "what does the manual for my printer say", "where can I read the docs of rsync?",
    "what is in Linus's manual?", "what do the git rebase docs say?", "where is the documentation for nginx workers?",
    "what does the Debian wiki say about sudo?"])
def test_another_manual_is_not_taken_for_ours(named_manual, rows, text, has_the_page):  # noqa: F811
    named_manual.manual.has_the_page = has_the_page
    result = named_manual.walker.route(text, decide_only=True)
    assert "searched the installed manual" not in (result.text or "")
    assert ("kind_route_answered", "manual_page") not in _routes(rows)


@pytest.mark.parametrize("text", [
    "what does the manual say about hibernation?", "What's the manual say about hibernation?", "does the InterGenOS wiki cover hibernation?",
    "according to the documentation, how do I hibernate?", "can you check the manual for me: how do I hibernate?",
    "could you look in the local manual for how to hibernate?", "what do your docs say about hibernation?",
    "what does this system's manual say about hibernation?", "Which InterGenOS wiki page covers how to feed a sourdough starter?",
    "Which file does the first-checks guide read to confirm module signatures?", "which manual page covers hibernation?",
    OFFLINE, "search the manual for hibernation",
    "check the wiki for hibernating a laptop", "what does the pkm manual say about hibernation?",
    "where does the installation documentation cover hibernation?",
    # a subject before the word, or behind it, says what ours is asked about
    "what does the firewall documentation say about opening a port", "what does the encryption documentation say about the recovery key",
    "how do I recover my machine according to the recovery manual", "what does the steam manual say",
    "where is the gaming documentation", "what do the bluetooth docs say about pairing", "what does the disk encryption manual say",
    "check the Forge manual for dual boot", "what does the kernel hardening documentation say",
    "what does the Chronicle manual say about restores", "what does the manual say about wifi", "where is the user guide",
    "what does the audio documentation say about no sound", "how do the offline docs say to update without internet",
    "what does the update documentation say", "look in the manual for backups", "where is the documentation for the firewall?",
    "what does the manual for backups say?", "where are the docs for the login screen?", "which guide of the wiki is for gaming with steam?"])
@pytest.mark.parametrize("has_the_page", [True, False])
def test_our_own_manual_is_known_by_its_names(named_manual, rows, text, has_the_page, monkeypatch, tmp_path):  # noqa: F811
    # Exercise page discovery on its own, including topics the installed
    # collection can now answer before the page search.
    guides = tmp_path / "guides"
    guides.mkdir()
    monkeypatch.setattr(named_manual.walker, "_howto", HowtoCorpus(data_dir=guides))
    named_manual.manual.has_the_page = has_the_page
    result = named_manual.walker.route(text, decide_only=True)
    assert _routes(rows) == [("kind_route_answered", "manual_page")]
    assert has_the_page or result.text.startswith("I searched the installed manual and found no page")


@pytest.mark.parametrize("text", ["how do I do manual partitioning?", "how do I switch the fan to manual?", "is a manual install harder?"])
def test_what_is_done_by_hand_names_no_manual(named_manual, rows, text):  # noqa: F811
    named_manual.manual.has_the_page = False
    result = named_manual.walker.route(text, decide_only=True)
    assert "searched the installed manual" not in (result.text or "")
    assert ("kind_route_answered", "manual_page") not in _routes(rows)


@pytest.mark.parametrize("gone", ["none installed", "not verified", "asked by no search"])
def test_a_search_that_was_not_made_is_not_told_as_one(named_manual, monkeypatch, rows, gone):  # noqa: F811
    walker, manual = named_manual.walker, named_manual.manual
    if gone == "none installed":
        monkeypatch.setattr(walker, "_wiki_retrieval", None)
    elif gone == "not verified":
        manual.available = manual.has_the_page = False
    else:
        monkeypatch.setattr(router, "is_system_category_conversation", lambda _text: True)
    result = walker.route(QUESTION, decide_only=True)
    assert "searched the installed manual" not in (result.text or "")
    assert ("kind_route_answered", "manual_page") not in _routes(rows)


@pytest.mark.parametrize("decide_only", [False, True])
@pytest.mark.parametrize("has_the_page", [False, True])
def test_the_offline_package_answer_cites_only_an_available_page(
        named_manual, tmp_path, monkeypatch, decide_only, has_the_page):
    reader = named_manual.walker
    named_manual.manual.has_the_page = has_the_page
    if has_the_page:
        page = tmp_path / OFFLINE_PAGE
        page.parent.mkdir()
        page.write_text("The offline manual ships in intergenos-wiki.")
        pages = {OFFLINE_PAGE: hashlib.sha256(page.read_bytes()).hexdigest()}
        (tmp_path / "pages-manifest.json").write_text(json.dumps({"manifest_version": 1, "pages": pages}))
        (tmp_path / "pages-manifest.json.asc").write_text("signature fixture")
    monkeypatch.setattr(reader, "_wiki_citations", WikiCitations(doc_root=tmp_path, gpg_verify=_good_verify))
    result = reader.route(OFFLINE, decide_only=decide_only)
    assert result.handled and result.source == "explain"
    assert "intergenos-wiki" in result.text
    assert (OFFLINE_PAGE in result.text) == has_the_page
    assert not result.tool_calls and not named_manual.handed
    assert not named_manual.manual.asked
