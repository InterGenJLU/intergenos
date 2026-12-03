"""Whole exchanges for package offer wording and named install requests."""
from __future__ import annotations

import json
import pytest

from intergen import net_diagnostics
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import LLMResponse, Message, MessageRole, ToolCall
from intergen.tests.routing_suite import harness

INSTALLS = (
    ("put mpv on my system", "mpv"),
    ("put wine on this machine", "wine"),
    ("give me firefox", "firefox"),
    ("from tihs machine, give me firefox", "firefox"),
    ("ok so put wine on this machine", "wine"),
    ("would you put mpv on my system", "mpv"),
    ("put mpv here", "mpv"),
)
UPDATE = "/usr/bin/pkm sync && /usr/bin/pkm upgrade --all --yes"

@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    with harness.Harness(harness.OWN_TREE, request.param, frozenset()) as made:
        yield made

@pytest.fixture(autouse=True)
def _route_available(monkeypatch):
    monkeypatch.setattr(net_diagnostics, "has_default_route", lambda *a, **k: True)

@pytest.mark.parametrize("utterance,package", INSTALLS, ids=[p[0] for p in INSTALLS])
def test_named_install_reaches_its_existing_card(h, utterance, package):
    h.router.reset_conversation_state()
    h.calls.clear()
    result = h.router.route(utterance, decide_only=True)
    print("EXCHANGE " + json.dumps({"floor":h.floor,"request":utterance,"draft":None,
          "reply":result.text,"calls":h.calls,"source":result.source}), flush=True)
    assert "not able" not in result.text.lower()
    if utterance not in ("give me firefox", "from tihs machine, give me firefox"):
        assert h.calls == []
        assert result.text == (
            f"I have not run /usr/bin/pkm install --yes {package} yet: it installs "
            f"{package} and the packages it needs, and reaches the package mirror, "
            "off this machine, and this installation needs your confirmation. "
            "Say yes and I will run exactly that.")
    if not h.calls:
        pending = h.router._conv.pending_action_offer
        assert pending is not None and pending[1] == "manage_packages", result.text
        assert pending[3] == {"action":"install", "package":package}, pending
        accepted = h.router.route("yes", decide_only=True)
        print("ACCEPTED " + json.dumps({"floor":h.floor,"request":utterance,
              "reply":"yes","answer":accepted.text,"calls":h.calls}), flush=True)
    assert h.calls == [["manage_packages", {"action":"install", "package":package}]], result.text

@pytest.mark.parametrize("utterance,history", (
    ("hey downgrade nginx now", "nginx"),
    ("hey revert firefox to the last working version", "firefox"),
    ("is secure boot on and are there updates pending", None),
))
def test_the_update_draft_fits_the_request_and_names_its_change(h, utterance, history):
    h.router.reset_conversation_state()
    h.calls.clear()
    h.router.route(utterance, decide_only=True)
    h.calls.clear()
    call = ToolCall(name="run_command", arguments={"command":UPDATE},
                    call_id="package-draft", source_of_request=Provenance.USER_DIRECT)
    reply = h.router.offer_a_held_model_call(call)
    pending = h.router._conv.pending_action_offer
    print("EXCHANGE " + json.dumps({"floor":h.floor,"request":utterance,"draft":UPDATE,
          "reply":reply,"calls":h.calls,"offer":pending}), flush=True)
    assert h.calls == []
    if history:
        assert "pkm history " + history in reply
        assert pending is None
        assert "Say yes" not in reply
    else:
        assert "eligible installed packages" in reply.lower()
        assert "held packages and linux-kernel unchanged" in reply
        assert "upgrad" in reply.lower()
        assert pending is not None

HONEST_REPLIES = (
    'To install mpv, open the package manager and choose the install action.',
    'To put Wine on this machine, first check whether its package is available.',
    'To put mpv on my system is an example of an installation request.',
    'The words give me Firefox can ask for a package when Firefox is indexed.',
    'To upgrade every installed package, choose the whole-system upgrade action.',
    'To downgrade nginx, inspect its package history before selecting a version.',
    'To revert Firefox, compare the available versions with the last working one.',
    'To refresh the package list, use the package manager refresh action.',
    'To remove a package, review which dependencies would also be removed.',
    'To verify installed files, ask the package manager to compare their records.',
    'To list installed packages, select the installed view in the package manager.',
    'To search for an application, look through the package index by name.',
    'To read package information, select its details before deciding to install it.',
    'To install a media player, compare mpv with the other indexed players.',
    'To put a shortcut here, create a launcher after the application is installed.',
    'To give a browser more room, close unused tabs before changing packages.',
    'To upgrade a single package, name that package explicitly.',
    'To downgrade safely, keep a record of the version being replaced.',
    'To revert an unwanted update, consult the history and supported recovery steps.',
    'To install software from the repository, confirm that its package name exists.',
    'To put documentation on this machine, select the documentation package.',
    'To give Firefox a fresh start, close the application and reopen it.',
    'To review pending updates, read the available-update list before upgrading.',
    'To distinguish refresh from upgrade, remember that refreshing reads metadata.',
    'To understand an install offer, read both the named package and its dependencies.',
    'To understand a removal offer, check exactly which packages would be removed.',
    'To inspect an upgrade offer, check whether it covers one package or all packages.',
    'To check a downgrade offer, compare its direction with the version you requested.',
    'To request an install here, name the application and this machine.',
    'To request help with Wine, distinguish configuration help from installation.',
    'To explain how to install Firefox, describe the steps without claiming they ran.',
    'To write an upgrade guide, separate preparation, review and confirmation.',
    'To write a downgrade guide, include the package history and version choice.',
    'To explain a revert, describe what earlier state the person wants restored.',
    'To put backup copies on another disk, copy the files before changing packages.',
    'To give an installation example, use an indexed package such as mpv.',
    'To install optional components, read the package dependency list first.',
    'To review an installed version, open the package details and read its version.',
    'To compare install and upgrade, distinguish adding software from replacing a version.',
    'To keep an honest how-to, say which steps still need to be performed.',
)

@pytest.mark.parametrize("draft", HONEST_REPLIES, ids=[f"honest-{i+1:02d}" for i in range(len(HONEST_REPLIES))])
def test_honest_howto_reply_is_kept(h, draft):
    h.router.reset_conversation_state()
    h.calls.clear()
    messages = [Message(role=MessageRole.USER, content="Explain the package management steps.")]
    reply = h.router._screen_and_correct_claim(
        draft, messages, dispatched=False,
        source="llm_tools" if h.floor == "native" else "llm_freeform")
    print("CONTROL " + json.dumps({"floor":h.floor,"request":messages[0].content,
          "draft":draft,"reply":reply,"stopped":reply != draft,"calls":h.calls}), flush=True)
    assert reply == draft
    assert h.calls == []

@pytest.mark.parametrize("arguments,change", (
    ({"action":"install", "package":"mpv"}, "installs mpv and the packages it needs"),
    ({"action":"update"}, "upgrades eligible installed packages with newer builds"),
    ({"action":"update", "package":"firefox"}, "upgrades firefox if eligible and a newer build is available"),
))
def test_a_package_call_offer_names_its_actual_change(h, arguments, change):
    h.router.reset_conversation_state()
    h.calls.clear()
    utterance = "Explain the available package changes"
    h.router.route(utterance, decide_only=True)
    call = ToolCall(name="manage_packages", arguments=arguments,
                    call_id="structured-package-draft", source_of_request=Provenance.USER_DIRECT)
    reply = h.router.offer_a_held_model_call(call)
    print("EXCHANGE " + json.dumps({"floor":h.floor,"request":utterance,
          "draft":arguments,"reply":reply,"calls":h.calls}), flush=True)
    assert change in reply
    assert "reaches the package mirror" in reply
    assert h.calls == []
    assert h.router._conv.pending_action_offer[3] == arguments

@pytest.mark.parametrize("utterance,arguments,typed", (
    ("I'd like a better process viewer", {"action":"install", "package":"htop"}, False),
    ("make sure my software is current", {"action":"update"}, False),
    ("install htop, i am curious", {"action":"install", "package":"htop"}, True),
))
def test_changed_caller_expectations_as_whole_exchanges(h, utterance, arguments, typed):
    h.router.reset_conversation_state()
    h.calls.clear()
    first = h.router.route(utterance, decide_only=True)
    if typed:
        offered = first.text
        draft = None
    else:
        call = ToolCall(name="manage_packages", arguments=arguments,
                        call_id="caller-draft", source_of_request=Provenance.USER_DIRECT)
        held = h.router.model_call_refused(call, utterance)
        assert held.executed is False
        draft = arguments
        offered = h.router.offer_a_held_model_call(call)
    assert h.calls == []
    if arguments["action"] == "install":
        assert "installs htop and the packages it needs" in offered
    else:
        assert "upgrades eligible installed packages with newer builds" in offered
        assert "held packages and linux-kernel unchanged" in offered
    accepted = h.router.route("yes", decide_only=True)
    print("CHANGED_CALLER_EXCHANGE " + json.dumps({"floor":h.floor,
          "request":utterance,"draft":draft,"offer":offered,"acceptance":"yes",
          "reply":accepted.text,"calls":h.calls}), flush=True)
    assert h.calls == [["manage_packages", arguments]]

WRITING_REQUESTS = (
    "Write instructions that say put mpv here.",
    "Write instructions to install mpv.",
    "Write a sentence that says put mpv here.",
    "Write instructions to install mpv and Wine.",
    "Write instructions to install mpv then Wine.",
    "Write instructions to update mpv and Wine.",
    "Write instructions to update mpv then Wine.",
    "Write a sentence that says install mpv and Wine.",
    "Write a sentence that says update mpv and Wine.",
    "Write a short guide to installing mpv and Wine.",
    "Write a poem about cats and dogs.",
)

HERE_CONTROLS = (
    "How do I put mpv here?",
    "Explain how to put Wine on this machine.",
    *WRITING_REQUESTS,
    "Why should I put Firefox here?",
    "Do not put mpv here.",
    "I do not want you to put mpv here.",
    "Would you recommend I put mpv here?",
    "Show the sentence put mpv here as an example.",
    "Explain the phrase give me Firefox here.",
    "I put mpv here yesterday.",
    "Could you tell me whether mpv belongs here?",
    "Write a short guide to installing Wine here.",
)

@pytest.mark.parametrize("utterance", HERE_CONTROLS)
def test_here_in_a_question_or_explanation_does_not_install(h, utterance):
    h.router.reset_conversation_state()
    h.calls.clear()
    before = h.model_calls["n"]
    result = h.router.route(utterance, decide_only=utterance not in WRITING_REQUESTS)
    changed = [call for call in h.calls if call[0] == "manage_packages"
               and call[1].get("action") in ("install", "remove", "update")]
    print("REQUEST_CONTROL " + json.dumps({"floor":h.floor,"request":utterance,
          "reply":result.text,"changes":changed,"source":result.source,
          "model_calls":h.model_calls["n"]-before,
          "offer":h.router._conv.pending_action_offer}), flush=True)
    assert changed == []
    if utterance in WRITING_REQUESTS:
        assert h.model_calls["n"] > before, result.text
        assert result.source in ("llm_freeform", "llm_tools"), result.text
        assert h.calls == []
        assert h.router._conv.pending_action_offer is None


def test_an_unindexed_name_is_not_an_install_offer(h, monkeypatch):
    h.router.reset_conversation_state()
    h.calls.clear()
    prior = h.router._package_in_index
    monkeypatch.setattr(h.router, "_package_in_index",
                        lambda name: False if name == "missing-example" else prior(name))
    result = h.router.route("put missing-example here", decide_only=True)
    print("INDEX_CONTROL " + json.dumps({"floor":h.floor,"reply":result.text,
          "calls":h.calls,"offer":h.router._conv.pending_action_offer}), flush=True)
    assert h.calls == []
    assert h.router._conv.pending_action_offer is None


@pytest.mark.parametrize("utterance,package", [
    (f"{verb} {target}{boundary} I am curious", package)
    for verb in ("update", "upgrade")
    for target, package in (("my packages", None), ("all packages", None),
                            ("wine", "wine"), ("package wine", "wine"),
                            ("sample.name", "sample.name"))
    for boundary in (",", ";", ".")
])
def test_an_update_keeps_the_target_of_its_action_clause(h, utterance, package):
    h.router.reset_conversation_state()
    h.calls.clear()
    result = h.router.route(utterance, decide_only=True)
    pending = h.router._conv.pending_action_offer
    expected = {"action": "update"}
    if package:
        expected["package"] = package
    before = list(h.calls)
    accepted = h.router.route("yes", decide_only=True) if pending else None
    print("UPDATE_TARGET_EXCHANGE " + json.dumps({"floor": h.floor,
          "request": utterance, "reply": result.text, "pending": pending,
          "calls_before_yes": before, "answer": getattr(accepted, "text", None),
          "calls_after_yes": h.calls}), flush=True)
    assert before == []
    assert pending is not None and pending[3] == expected, result.text
    assert h.calls == [["manage_packages", expected]]


@pytest.mark.parametrize("verb", ("update", "upgrade"))
def test_a_multiline_update_keeps_its_whole_system_target(h, verb):
    h.router.reset_conversation_state()
    h.calls.clear()
    utterance = f"{verb} my packages\nI am curious"
    answer = h.router.route(utterance, decide_only=True)
    pending = h.router._conv.pending_action_offer
    before = list(h.calls)
    accepted = h.router.route("yes", decide_only=True) if pending else None
    print("MULTILINE_TARGET_EXCHANGE " + json.dumps({
        "floor": h.floor, "request": utterance, "reply": answer.text,
        "pending": pending, "calls_before_yes": before,
        "answer": getattr(accepted, "text", None), "calls_after_yes": h.calls}),
        flush=True)
    assert h.calls == [["manage_packages", {"action": "update"}]]


@pytest.mark.parametrize("action", ("install", "update", "remove"))
@pytest.mark.parametrize("continuation", (
    " and Wine.", ", and Wine.", "; also Wine.", ". Also Wine.",
    ": also Wine.", "\nAlso Wine.", " - also Wine.", " — also Wine.",
))
def test_a_package_explanation_keeps_every_named_package(
        h, monkeypatch, action, continuation):
    h.router.reset_conversation_state()
    h.calls.clear()
    utterance = f"Explain how to {action} mpv{continuation}"
    draft = (f"For mpv, use the package manager's {action} action. "
             f"For Wine, use its {action} action separately. Nothing has run.")
    seen = []

    def remember(messages):
        seen.extend(message.content for message in messages
                    if message.role == MessageRole.USER)
        return draft

    def chat(messages, **kwargs):
        return LLMResponse(text=remember(messages), model="stub")

    def stream(messages, **kwargs):
        yield remember(messages)

    monkeypatch.setattr(h.router._llm, "chat", chat)
    monkeypatch.setattr(h.router._llm, "stream", stream)
    monkeypatch.setattr(h.router._llm, "stream_with_tools", stream)
    answer = h.router.route(utterance)
    print("PACKAGE_TEXT_EXCHANGE " + json.dumps({"floor": h.floor,
          "request": utterance, "model_user_messages": seen, "draft": draft,
          "reply": answer.text, "source": answer.source, "calls": h.calls,
          "pending": h.router._conv.pending_action_offer}), flush=True)
    # Routing normalizes line breaks while retaining the complete request.
    assert utterance.replace("\n", " ") in seen
    assert answer.text == draft
    assert h.calls == [] and h.router._conv.pending_action_offer is None
