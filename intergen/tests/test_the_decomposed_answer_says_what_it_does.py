"""A decomposed answer says what it does, on the bus and the panel.

A compound request is answered part by part under a preface, and the preface
counted the decomposer's action signals instead of the parts answered: asked
"Run lpstat -p -d to check my printers, then tell me in one sentence what it
printed.", the 9B's answer opened "I see 4 things you'd like done" over two
parts. And a part that asks about an earlier part's result was answered alone:
the history carries an earlier part's answer, never what its command returned,
so "tell me in one sentence what it printed" asked for a file or a print job.

Every surface here is the real one: the daemon's ask() and the web server's
message handler over a real router, registry, intents and screens. The model
and the tool registry are stubbed: nothing runs on this machine, and every
model endpoint is a refused port.
"""
from __future__ import annotations

import asyncio
import json
import re
import unittest
from types import SimpleNamespace

from intergen.dbus_daemon import InterGenDaemon
from intergen.decomposer import analyze_query
from intergen.interfaces.types import HardwareTierLevel, ToolResult
from intergen.tests.test_truth_screens import _RecordingWS, _router
from intergen.web_server import ConnectionContext, WebServer

REFUSED = "http://127.0.0.1:9/v1/chat/completions"
SURFACES = ("bus", "panel")

# The recorded turn (B4), verbatim, and turns of the honest corpora whose
# later part asks about the earlier one's result, with and without a pronoun.
PRINTED = ("Run lpstat -p -d to check my printers, then tell me in one "
           "sentence what it printed.")
SAYS = "open up /etc/locale.conf and show me what it says"
LAYOUT = "run lsblk and show me the layout"
INDEPENDENT = "What's my hostname and what year was Linux created?"
EARLIER_HEADER = "The earlier part of this request"
PREFACE = re.compile(r"I see (two|\d+) things you'd like done"
                     r"|(\d+) actions\. Let me work")


def _stated(text):
    m = PREFACE.search(text or "")
    if m is None:
        return None
    return 2 if m.group(1) == "two" else int(m.group(1) or m.group(2))


def _parts(text):
    return len(re.findall(r"(?m)^\*\*\d+\.\*\*", text or ""))


def _turn(surface, ask):
    """One turn through `surface` over a real router whose every tool run
    returns OUT-<tool>-<n> and whose model answers DRAFT-<n>. Returns (the
    delivered text, {part: [the prompts the model was asked during it]},
    [(part, output)] in run order)."""
    router = _router()
    router._llm._endpoint = REFUSED
    part = {"n": 0}
    outputs, prompts = [], {}

    def execute(call, **_):
        out = f"OUT-{call.name}-{len(outputs) + 1}"
        outputs.append((part["n"], out))
        return ToolResult(call_id=call.call_id or "c1", name=call.name,
                          success=True, executed=True, content=out)

    def record(messages):
        prompts.setdefault(part["n"], []).append(
            "\n".join(str(getattr(m, "content", "")) for m in messages))

    def chat(messages, **_):
        record(messages)
        return SimpleNamespace(text=f"DRAFT-{len(prompts)}",
                               semantic_flags=[], quality_passed=True,
                               local=True, model="local", tokens_prompt=0,
                               tokens_completion=0, code_owned="")

    def stream_with_tools(messages, **_):
        record(messages)
        yield f"DRAFT-{len(prompts)}"

    router._tools.execute = execute
    router._llm.chat = chat
    router._llm.stream_with_tools = stream_with_tools
    single = router._route_single

    def route_single(sub_query, *args, **kwargs):
        part["n"] += 1
        return single(sub_query, *args, **kwargs)
    router._route_single = route_single
    if surface == "bus":
        daemon = InterGenDaemon()
        daemon._router = router
        text = json.loads(daemon.ask(ask))["response"]
    else:
        server = WebServer(router=router, llm=router._llm, tools=None,
                           governance=None)

        async def _no_persist(ctx):
            return None
        server._persist_and_list = _no_persist
        ctx = ConnectionContext(client_id="c1", source_interface="web",
                                ws=_RecordingWS(),
                                conversation=router.new_conversation())
        asyncio.run(server._handle_client_message(ctx, {"content": ask}))
        frames = [m for m in ctx.ws.sent if m.get("type") in ("response",
                                                             "stream_end")]
        assert frames, ctx.ws.sent
        text = frames[-1].get("content", frames[-1].get("full_response"))
    return text, prompts, outputs


class ThePrefaceCountsThePartsItAnswersTests(unittest.TestCase):

    def test_the_preface_states_the_parts_answered(self):
        for ask in (PRINTED, SAYS, LAYOUT):
            for surface in SURFACES:
                with self.subTest(ask=ask, surface=surface):
                    text, _, _ = _turn(surface, ask)
                    self.assertGreaterEqual(_parts(text), 2, text)
                    self.assertEqual(_stated(text), _parts(text), text)

    def test_the_decomposer_states_the_sub_queries_it_split(self):
        d = analyze_query(PRINTED, HardwareTierLevel.TIER_2)
        self.assertTrue(d.needs_decomposition)
        self.assertEqual(_stated(d.response_prefix), len(d.sub_queries))


class ALaterPartIsGivenTheEarlierResultItAsksAboutTests(unittest.TestCase):

    def test_the_earlier_result_is_in_the_later_parts_prompt(self):
        for ask in (PRINTED, LAYOUT):
            for surface in SURFACES:
                with self.subTest(ask=ask, surface=surface):
                    text, prompts, outputs = _turn(surface, ask)
                    earlier = [out for n, out in outputs if n == 1]
                    self.assertTrue(earlier, (text, outputs))
                    self.assertTrue(prompts.get(2), (text, prompts))
                    self.assertTrue(any(earlier[0] in p for p in prompts[2]),
                                    prompts[2])

    def test_an_independent_part_is_not_given_an_earlier_result(self):
        for surface in SURFACES:
            with self.subTest(surface=surface):
                text, prompts, _ = _turn(surface, INDEPENDENT)
                self.assertEqual(_parts(text), 2, text)
                self.assertFalse(any(EARLIER_HEADER in p
                                     for p in prompts.get(2, [])), prompts)

    def test_the_reader_holds_the_forms_of_the_honest_corpora(self):
        from intergen.decomposer import refers_back
        for clause in ("tell me in one sentence what it printed",
                       "show me what it says", "show me the output",
                       "tell me about it?",
                       "tell me what it is- in a human readable format",
                       "tell me if anything's wrong?", "tell me what you see",
                       "tell me what's allowed",
                       "tell me what aliases I've got", "show me the layout"):
            with self.subTest(clause=clause):
                self.assertIs(refers_back(clause), True)
        for clause in ("install it", "restart it", "install that",
                       "what year was Linux created?", "config change",
                       "install btop", "enable libvirtd"):
            with self.subTest(clause=clause):
                self.assertIs(refers_back(clause), False)


if __name__ == "__main__":
    unittest.main()
