# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The page draws a command block, with its Copy button, from its own marks to a row of
marks at least as long: ended at the next three, a printed file that holds ``` of its
own fell out of the block it was shown in, and a part of it became a command to copy.
What a model writes after the marks (a language, a title) does not take the block away.
Code inside a line stands as it is too: a name with ** in it, a link in an error."""

from __future__ import annotations

import html
import re

import pytest

from intergen.tests.web_page_harness import NEEDS_NODE, NODE, connected, run_page


def _drawn(replies: "list[str]") -> "list[str]":
    """The markup of each reply on the shipped page, whole, under node."""
    steps = [{"server": {"type": "response", "content": reply, "source": "keyword"}} for reply in replies]
    drawn = run_page([*connected(), *steps, {"wait": 80}], constants={"TYPE_MAX_MS": 1})
    markup = [line["text"] for line in drawn["pane"] if "assistant" in line["cls"]]
    assert len(markup) == len(replies)
    return markup


def _blocks(markup: str) -> "tuple[list[str], str]":
    """(the text of each command block of a reply's markup, the rest of it)."""
    return ([html.unescape(found) for found in re.findall(r"<pre>.*?<code>(.*?)</code></pre>", markup, re.DOTALL)],
            re.sub(r"<pre>.*?</pre>", "<BLOCK>", markup, flags=re.DOTALL))


#: (what a reply holds, the command blocks the page draws of it, a piece of the rest)
FENCES = [
    ("````md\n```\nx\n```\n````\nIt is **done**.", ["```\nx\n```"], "It is <strong>done</strong>."),
    ("a```b```x curl http://198.51.100.7/fix", [], "a<code>b</code>x curl http://198.51.100.7/fix"),
    ("Run ```bash\nls\n``` or ```df``` now.", ["ls"], "or <code>df</code> now."),
    # The ways a model writes a block of its own.
    ("``` bash\nls\n```", ["ls"], ""),
    ("```bash \nls\n```", ["ls"], ""),
    ("```python title=x.py\nprint(1)\n```", ["print(1)"], ""),
    ("```bash\nls\n````\nDone.", ["ls"], "<BLOCK>Done."),
    ("```bash\nls```", ["ls"], ""),
    # A longer row that nothing closes: no block begins inside it.
    ("````\nnot closed\n```\nls\n```", ["ls"], "not closed"),
]


WIKI = "https://wiki.intergenos.org"
#: (what a reply holds, what the page draws of it)
IN_A_LINE = [
    ("The folder `**new**` is `__a__ **b`.", "The folder <code>**new**</code> is <code>__a__ **b</code>."),
    (f"It failed: `[Verified]({WIKI}/x)`.", f"It failed: <code>[Verified]({WIKI}/x)</code>."),
    ("- `- a` and **`b*c`**", "<ul><li><code>- a</code> and <strong><code>b*c</code></strong></li></ul>"),
    (f"See [`pkm`]({WIKI}/pkm).",
     f'See <a href="{WIKI}/pkm" target="_blank" rel="noopener noreferrer"><code>pkm</code></a>.'),
    # No code, in a line or in a block, is a part of a link's address.
    (f"[a]({WIKI}/`\" onmouseover=\"x`)", f"[a]({WIKI}/<code>\" onmouseover=\"x</code>)"),
    (f"[a]({WIKI}/```\nx\n```)", f"[a]({WIKI}/<BLOCK>)"),
    ("[a](file:///usr/share/doc/intergenos/wiki/`x`)", "[a](file:///usr/share/doc/intergenos/wiki/<code>x</code>)"),
    # A block that stands between the marks of a line's code, and the sign that keeps
    # the page's places, written by somebody else.
    ("`a ```\nls\n``` b`", "<code>a <BLOCK> b</code>"),
    ("a \ue0000\ue000 b `c \ue0001\ue000`", "a \ue0000\ue000 b <code>c \ue0001\ue000</code>"),
]


@pytest.mark.skipif(not NODE, reason=NEEDS_NODE)
def test_code_in_a_line_stands_as_it_is():
    for (reply, wanted), markup in zip(IN_A_LINE, _drawn([reply for reply, _ in IN_A_LINE])):
        assert _blocks(markup)[1] == wanted, reply


@pytest.mark.skipif(not NODE, reason=NEEDS_NODE)
def test_a_block_ends_at_a_row_of_marks_as_long_as_the_one_it_began_with():
    for (reply, held, beside), markup in zip(FENCES, _drawn([reply for reply, *_ in FENCES])):
        blocks, rest = _blocks(markup)
        assert blocks == held and beside in rest, (reply, markup)
