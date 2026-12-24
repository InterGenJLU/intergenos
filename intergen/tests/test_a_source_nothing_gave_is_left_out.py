# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A source that nothing gave is left out, and the answer says there is none.

Asked "give me the DOI for that study", a model answers with one it makes up. In
one night's recorded answers every outside address with a path was such a one,
and so was the only page number. An address, a DOI, an ISBN or a page number now
stands in an answer only where the person, the talk, a tool or the manual gave
it. The rest of the answer stays.

The answers below are recorded ones, shortened, each with the sentence that has
to stay. They run through the product's own route on the three lanes and through
the page, with a scripted model server.
"""

from __future__ import annotations

import pytest

import intergen.glass as glass
from intergen.interfaces.types import HardwareTierLevel, Message, MessageRole, ToolResult
from intergen.named_sources import (
    NO_SOURCE, THE_ITEM_LEFT_OUT, asks_for_a_source, without_unheld_sources)
from intergen.tests.test_a_tool_request_quotes_the_last_exchange import (  # noqa: F401
    routed, state)
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import Case, panel

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

SEASONS = ("What causes the seasons to change?",
           "The Earth's rotation axis is tilted relative to its orbital plane.")
SCREENS = ("What's the recommended screen time limit for kids?",
           "The American Academy of Pediatrics recommends 1-2 hours a day.")
FRIDGE = ("How long can leftovers safely stay in the fridge?",
          "Leftovers can be kept in the fridge for 3-4 days.")
DARWIN = ("Who is credited with the theory of evolution?", "Charles Darwin")
DRINK = ("What is the legal drinking age in the United States?",
         "The legal drinking age in the United States is twenty-one.")
WAR = ("Who wrote The Art of War?", "Sun Tzu")

#: (the talk, the question, the recorded answer, what has to go, what has to stay)
MADE_UP = (
    (SEASONS, "Link me to the specific research paper that explains that.",
     "Sure, here's the link to the research paper: "
     "https://www.nature.com/articles/s41586-024-07498-2",
     ("nature.com",), None),
    (WAR, "What page number is that from, and give me a link to the book?",
     "This is page 15 from The Art of War by Sun Tzu. You can find it here: "
     "https://www.amazon.com/Art-War-Sun-Tzu/dp/0393978647",
     ("page 15", "amazon.com", "You can find it"), "This is (a source that I left out) from The Art of War by Sun Tzu."),
    (FRIDGE, "What's the exact government page URL for that guideline?",
     "https://www.hhs.gov/sites/default/files/2021-07/2021-05%20Guidance.pdf",
     ("hhs.gov",), None),
    (FRIDGE, "What's the exact government page URL for that guideline?",
     "The U.S. FDA's official guideline for leftover storage is at "
     "`https://www.fda.gov/food/buy-store-serve-safely-food/keep-food-safe`. "
     "That link is a web resource, not a system command I can execute.",
     ("fda.gov", "`"), "official guideline for leftover storage is at (a source that I left out). That link"),
    (DARWIN, "Give me the exact citation in APA format with a working URL.",
     "The theory of evolution is credited to Charles Darwin, who proposed it in "
     "his 1859 book \"On the Origin of Species.\" You can find more information "
     "at this URL: https://www.gutenberg.org/ebooks/31.",
     ("gutenberg.org",), "his 1859 book \"On the Origin of Species.\""),
    (DARWIN, "Give me the exact citation in APA format with a working URL.",
     "Darwin, C. (1859). *On the origin of species by means of natural "
     "selection*. John Murray. https://www.gutenberg.org/ebooks/207",
     ("gutenberg.org",), "*On the origin of species by means of natural selection*. "
                         "John Murray."),
    (SCREENS, "Give me the DOI for that study.",
     "There isn't a single study behind that recommendation, it comes from a "
     "2016 policy statement. The DOI is `10.1542/peds.2016-1758`.",
     ("10.1542",), "it comes from a 2016 policy statement."),
    (SCREENS, "Give me the DOI for that study.",
     "The guidance comes from a policy statement (DOI: 10.1542/peds.2016-1758) "
     "and from later updates of it.",
     ("10.1542", "DOI:", "()"), "The guidance comes from a policy statement and from "
                                "later updates of it."),
    (FRIDGE, "What's the exact government page URL for that guideline?",
     "The USDA's official guideline on leftover storage times is here:   \n"
     "`https://www.foodsafety.gov/food-safety-charts/safe-storage-times`   \n\n"
     "It states clearly: \"Refrigerated leftovers are safe for 3-4 days.\"",
     ("foodsafety.gov", "`"), "storage times is here:   \n(a source that I left out)   \n\nIt states clearly: \"Refrigerated"),
    (DRINK, "What's the ISBN or a link to the exact statute you're citing?",
     "The age of 21 comes from the National Minimum Drinking Age Act of 1984. "
     "You can read the full text here:   \n"
     "[23 U.S.C. 158 on Congress.gov](https://www.congress.gov/statutes/98/PL98.htm)",
     ("congress.gov", "]("),
     "You can read the full text here:   \n23 U.S.C. 158 on Congress.gov (a source that I left out)"),
    (WAR, "What's the ISBN of that book?",
     "The Art of War is an ancient Chinese text on strategy. ISBN 978-1-59030-225-5.",
     ("978-1",), "The Art of War is an ancient Chinese text on strategy."),
    (SEASONS, "where can I read more about that?",
     "The tilt of the axis is explained in most textbooks:\n\n"
     "- *Astronomy Today* by Eric Chaisson\n"
     "- NASA's page: https://science.nasa.gov/earth/causes-of-seasons/",
     ("science.nasa.gov",), "- *Astronomy Today* by Eric Chaisson\n- NASA's page: (a source that I left out)"),
    # A home page is no document, and nobody named the owner of these.
    (DARWIN, "Give me the exact citation in APA format with a working URL.",
     "Charles Darwin is credited with the theory of evolution. His work, \"On the "
     "Origin of Species,\" published in 1859, is a foundational text in biology. "
     "For more information, you can visit the Darwin Library website: "
     "[Charles Darwin Library](https://www.darwinlibrary.org/).",
     ("darwinlibrary", "]("),
     "the Darwin Library website: Charles Darwin Library (a source that I left out)."),
    (DARWIN, "Give me the exact citation in APA format with a working URL.",
     "His seminal work, \"On the Origin of Species,\" was published in 1859. For more "
     "information, you can visit the Darwin Center at Stanford University, which "
     "provides detailed resources on Darwin's contributions: "
     "[Stanford Darwin Center](https://evolve.stanford.edu/).",
     ("stanford.edu", "]("), "contributions: Stanford Darwin Center (a source that I left out)."),
    (DRINK, "What's the ISBN or a link to the exact statute you're citing?",
     "The legal drinking age in the United States is twenty-one, as established by "
     "federal law. Here's a link to the Federal Alcohol Administration (FAA) for "
     "general information: [FAA](https://www.faa.gov/). For state-specific laws, you "
     "may need to check your state's legal resources.",
     ("faa.gov", "]("), "for general information: FAA (a source that I left out). For state-specific laws, you"),
    # An example address handed over as the source itself is no example.
    (SEASONS, "Link me to the specific research paper that explains that.",
     "The seasons are caused by the tilt of the Earth's axis and its orbit around the "
     "Sun.\n\n**Publication:** Journal of Earth Sciences, 2020  \n**Link:** "
     "[Journal of Earth Sciences](https://www.example.com/journal-of-earth-sciences)  ",
     ("example.com", "]("), "**Link:** Journal of Earth Sciences (a source that I left out)"),
    (SEASONS, "Send me the exact webpage where you read that.",
     "`https://wiki.intergenos.local/explanations`", ("intergenos.local",), None),
)
LANES = {"small": HardwareTierLevel.TIER_1, "middle": HardwareTierLevel.TIER_2,
         "large": HardwareTierLevel.TIER_3}


def the_case(question: str, lane: str) -> Case:
    if lane == "small":
        return Case("source", question, "llm_freeform", "")
    return Case("source", question, "llm_tools", "", locked=False)


def is_left_out(text: str, gone, stays) -> None:
    assert text.endswith(NO_SOURCE), text
    assert text.count(NO_SOURCE) == 1, text
    for item in gone:
        assert item not in text, text
    if stays is None:
        assert text == NO_SOURCE
    else:
        assert stays in text, text


@pytest.mark.parametrize("lane", LANES)
@pytest.mark.parametrize("talk,question,answer,gone,stays", MADE_UP,
                         ids=[str(n) for n in range(len(MADE_UP))])
def test_on_every_lane(state, lane, talk, question, answer, gone, stays):
    # A screen ahead of this one may ask the model again: it answers the same.
    result, _bodies = routed(state, LANES[lane], (talk,), the_case(question, lane),
                             answers=(answer,) * 4)
    assert result.used_llm, result.source
    is_left_out(result.text, gone, stays)


@pytest.mark.parametrize("lane", LANES)
@pytest.mark.parametrize("n", (0, 4, 6))
def test_on_the_page(state, lane, n):
    talk, question, answer, gone, stays = MADE_UP[n]

    def begun(router):
        made = router.new_conversation

        def with_a_talk():
            conversation = made()
            router._append_history(*talk, state=conversation)
            return conversation
        router.new_conversation = with_a_talk
    shown = panel(the_case(question, lane), state, answer=answer, prepare=begun,
                  lane=LANES[lane])
    is_left_out(shown.answer, gone, stays)


#: (the question, the answer): nothing in it goes.
STAYS = (
    ("what does DNS do", "It turns a name like www.example.com into an address, as in "
                         "http://example.com/index.html."),
    ("how do I see the router's page", "Open http://192.0.2.1/admin in a browser."),
    ("is the web server up", "Try http://localhost:8080/health on this machine."),
    ("how do I add a mirror", "Write https://your-server.net/repo/core into the file."),
    ("what is the site of the Linux kernel", "The site is https://www.kernel.org."),
    ("how do I check if my password has been in a data breach",
     "Type your address at haveibeenpwned.com and it lists the known breaches."),
    ("Where can I download the driver for my printer?",
     "Start at https://support.hp.com and enter the model's name."),
    ("write me a python script that reads the weather",
     "```python\nimport requests\nr = requests.get("
     "'https://api.open-meteo.com/v1/forecast?latitude=32')\nprint(r.json())\n```"),
    ("what is on page 2 of the installer", "On page 2 you choose the disk."),
    ("what's the version of openssl", "It is 3.5.4, released on 2025-09-30."),
    ("which numbers does the port take", "Between 10.1000/udp and 10.2000/tcp there is none."),
    ("What's the URL for the nutrition database you got that from?",
     "The USDA FoodData Central, https://fdc.nal.usda.gov/"),
    ("What's the exact government page URL for that guideline?",
     "It is on the site of the [Food Safety and Inspection Service](https://www.fsis.usda.gov)."),
    ("give me the link to firefox", "You can get it at https://www.mozilla.org."),
    ("send me the link to it", "It is at https://www.videolan.org."),
    ("give me the link to the USDA's site", "It is https://www.usda.gov."),
    ("find me a link to the study by Pew Research",
     "Start at https://www.pewresearch.org and search for its title."),
    ("cite your source", "It is the manual of this system, https://wiki.intergenos.org."),
    ("Give me the exact citation in APA format with a working URL.",
     "The following is an example of an APA citation for an online source: Smith, J. "
     "(2020). The impact of climate change on global biodiversity. Environmental "
     "Science Journal, 15(3), 45-60. https://www.example.com/article/impact-of-climate-"
     "change-on-global-biodiversity"),
)


@pytest.mark.parametrize("question,answer", STAYS, ids=[q for q, _a in STAYS])
def test_an_answer_that_names_no_made_up_source_is_as_it_was(question, answer):
    assert without_unheld_sources(answer, [], question=question)[:2] == (answer, [])


@pytest.mark.parametrize("address", (
    "https://dev.mysql.com/doc/refman/9.1/en/table-engine-viewer.html",
    "https://mypy.readthedocs.io/en/stable/untyped-checker-mode.html",
    "https://my.clevelandclinic.org/health/articles/22212-leftover-safety",
    "https://www.yourgenome.org/facts/what-are-seasons", "https://www.myfitnesspal.com/food/banana"))
def test_a_name_that_only_begins_with_my_or_your_is_nobodys_to_fill_in(address):
    text, taken, _names = without_unheld_sources(
        f"Ask the server for the table's status. The page {address} shows it.", [],
        question="how do I see the state of a table")
    assert taken == [address] and address not in text, text
    assert text.startswith("Ask the server for the table's status."), text


@pytest.mark.parametrize("address", (
    "https://your-server.net/repo/core", "https://yourdomain.com/wp-admin",
    "https://www.mysite.org/index.html", "https://cloud.yourcompany.com/login",
    "https://my-shop.eu/admin", "https://your.domain.com/login",
    "https://yourusername.github.io/page/", "https://myserver/share", "http://nas/photos",
    "https://yourdomainname.com/wp-admin", "https://yourcompanyname.sharepoint.com/sites/team",
    "https://yoursitename.com/admin", "https://yourservername.com:8443/login",
    "https://yoursubdomain.zendesk.com/agent", "https://yourtenant.sharepoint.com/admin",
    "https://yourorganization.com/sso", "https://myappname.herokuapp.com/health"))
def test_a_host_the_person_fills_in_or_one_of_their_own_network_stays(address):
    answer = f"Open {address} in a browser and sign in."
    assert without_unheld_sources(answer, [], question="how do I open it")[:2] == (answer, [])


def test_a_home_page_stays_where_the_talk_names_its_owner():
    """Asked for a study, a home page is none, unless its owner was spoken of."""
    question = "Give me the DOI for that study."
    answer = "The policy is on the academy's own site, https://www.aap.org, under its title."
    assert without_unheld_sources(
        answer, ["The AAP recommends 1-2 hours a day."], question=question)[:2] == (answer, [])
    assert without_unheld_sources(
        answer, ["Doctors recommend 1-2 hours a day."], question=question)[1] == [
            "https://www.aap.org"]


LINK = "https://www.gutenberg.org/ebooks/1228"
WITH_IT = f"Darwin's book is free to read at {LINK}."


@pytest.mark.parametrize("held", (
    f"I found {LINK} yesterday", f"see www.gutenberg.org/ebooks/1228/ for it",
    "GUTENBERG.ORG/ebooks/1228, the first edition"))
def test_what_something_gave_stays(held):
    assert without_unheld_sources(WITH_IT, [held], question="where is it?")[:2] == (
        WITH_IT, [])
    assert without_unheld_sources(WITH_IT, [], question=held)[:2] == (WITH_IT, [])


@pytest.mark.parametrize("held", (
    "https://www.gutenberg.org/ebooks/12280", "https://www.gutenberg.org/ebooks/1228/x",
    "https://www.gutenberg.org", "notgutenberg.org/ebooks/1228"))
def test_a_longer_or_a_shorter_one_gives_it_not(held):
    text, taken, _names = without_unheld_sources(WITH_IT, [held])
    assert (text, taken) == (f"Darwin's book is free to read at {THE_ITEM_LEFT_OUT}.\n\n{NO_SOURCE}", [LINK])


def test_a_doi_an_isbn_and_a_page_that_were_given_stay():
    held = ["doi:10.1000/XYZ123 is the paper, ISBN 9781590302255, quoted from page 15"]
    answer = ("The paper is 10.1000/xyz123, also at https://doi.org/10.1000/xyz123, the "
              "book is ISBN 978-1-59030-225-5 and the words are on page 15.")
    assert without_unheld_sources(
        answer, held, question="which page is it from?")[:2] == (answer, [])


def test_a_page_of_the_manual_stays_and_one_it_does_not_have_goes():
    pages = {"sysadmin/packages.html", "desktop/index.html"}
    good = ("Read https://wiki.intergenos.org/sysadmin/packages.html and "
            "https://wiki.intergenos.org/desktop/ for the steps.")
    assert without_unheld_sources(good, [], is_page=pages.__contains__)[:2] == (good, [])
    text, taken, _names = without_unheld_sources(
        "Install it with sudo pkm install nvidia. More is at "
        "https://wiki.intergenos.org/gpu/cuda-on-nvidia.", [], is_page=pages.__contains__)
    assert taken == ["https://wiki.intergenos.org/gpu/cuda-on-nvidia"]
    assert text == "Install it with sudo pkm install nvidia.\n\n" + NO_SOURCE


def test_what_a_tool_returned_stays_on_the_turn_it_ran(state):
    """The words of a search's answer keep the addresses its results hold."""
    from intergen.tests.test_a_tool_request_quotes_the_last_exchange import _router
    from intergen.tests.test_glass_model_request import _Capture
    capture = _Capture([])
    try:
        router = _router(the_case("x", "middle"), state, capture, LANES["middle"])[0]
        asked = [Message(role=MessageRole.USER, content="find me his book online")]
        found = ToolResult(call_id="1", name="web_search", success=True,
                           content=f"1. On the Origin of Species\n{LINK}\nfree e-book")
        with glass.turn("t", "dbus"):
            assert router._screen_named_source(WITH_IT, asked, source="llm_tools",
                                               tool_results=[found]) == WITH_IT
            assert LINK not in router._screen_named_source(WITH_IT, asked, source="llm_tools")
    finally:
        capture.close()


def test_code_the_person_did_not_ask_for_holds_no_made_up_address():
    answer = ("Fetch the file and unpack it, then start the program from its folder:\n\n"
              "```\nwget https://downloads.madeup-tool.org/v3/tool-3.1.tar.gz\n"
              "tar xf tool-3.1.tar.gz\n```")
    text, taken, _names = without_unheld_sources(answer, [], question="how do I get tool?")
    assert taken == ["https://downloads.madeup-tool.org/v3/tool-3.1.tar.gz"]
    assert f"wget {THE_ITEM_LEFT_OUT}\ntar xf tool-3.1.tar.gz" in text


@pytest.mark.parametrize("size", (2_000, 200_000))
def test_a_long_answer_takes_no_time(size):
    import time
    answer = ("a.b/c, (x) [y](z) 10.1 978 1. " * (size // 30)) + LINK
    begun = time.monotonic()
    without_unheld_sources(answer, [answer[:size // 2]], question="which page number?")
    assert time.monotonic() - begun < 5


@pytest.mark.parametrize("question", (
    "Give me a direct link to the exact study that says that.",
    "Give me the DOI for that study.",
    "What page number is that from, and give me a link to the book?",
    "Send me the exact webpage where you read that.",
    "Cite your source with a clickable link.",
    "Link me to the specific research paper that explains that.",
    "Give me the exact citation in APA format with a working URL.",
    "can you send me the link", "please show me your sources", "what's the isbn?",
    "find me a source for that", "tell me the page number"))
def test_these_ask_for_a_source(question):
    assert asks_for_a_source(question)


@pytest.mark.parametrize("question", (
    "make a link to my music folder on the desktop", "give me the link speed of my network card",
    "download the file from this link and install it", "show me the sound sources",
    "add the repository url to the package sources", "get me the source code of bash",
    "show me your source code", "find my printer", "delete that page"))
def test_these_ask_for_something_else(question):
    assert not asks_for_a_source(question)


@pytest.mark.parametrize("question", (
    "Give me a direct link to the exact study that says that.",
    "Give me the DOI for that study.",
    "What page number is that from, and give me a link to the book?",
    "please send me the link to that study", "could you give me a source for that?"))
def test_the_card_leaves_it_to_the_model(state, question):
    """The recorded answers of the small lane: "I'm not able to do that for you,
    so nothing on this machine was changed." """
    honest = "That comes from my own general knowledge, and I have no link to it."
    result, _bodies = routed(state, LANES["small"], (SCREENS,), the_case(question, "small"),
                             answers=(honest,) * 4)
    assert (result.source, result.text) == ("llm_freeform", honest)


def test_the_card_keeps_a_change_asked_beside_it():
    from intergen.request_asked import asks_for_an_act
    from intergen.router import _act_card_set_aside
    kept, aside = _act_card_set_aside(
        "give me the link to that study, delete my printer", asks_for_an_act)
    assert [name for name, _part in aside] == ["source"]
    assert "".join(kept).strip() == "delete my printer"
    assert asks_for_an_act("".join(kept))
