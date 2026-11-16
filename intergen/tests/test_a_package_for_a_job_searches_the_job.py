# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request for a package for a job hands the package search the job.

The defect, measured 2026-11-02 against the keyword builders' enumeration:
"is there a package for compressing files" was handed to the package search
as "compressing". The one-word reader ("a package for/called/named X") ran
before the job reader, which lists "package" among its nouns and would have
kept the whole job.

The job reader's own history records a widening measured and backed out:
letting its program-kind phrase cross a hyphen made "is there a note-taking
app for linux" read "linux" as the job, because "for linux" is a qualifier
there. This change does not touch that reader: it reads "package for" alone,
hands the job when two to four words follow once a trailing qualifier ("on
linux", "for this system") and a leading article are set aside, and leaves a
single word ("a package for linux", "a package for vlc") to the one-word
reader as before.

THE TEST THAT FINDS THIS CLASS: each request is asked of the keyword stage
as a turn reaches it, with the tool registry recording every call it is
asked to make and running none; the job forms are handed the job, and the
one-word, named and program-kind forms keep the object they were handed at
the parent of the change.
"""

import pytest

from intergen.tests.test_the_keyword_builders_hand_each_tool_its_object import (  # noqa: F401
    _no_wiki_index, stage)

JOBS = (
    ("is there a package for compressing files", "compressing files"),
    ("is there a package for editing photos", "editing photos"),
    ("do you have a package for compressing files?", "compressing files"),
    ("is there a package for editing photos on linux", "editing photos"),
    ("is there a package for compressing files for this system",
     "compressing files"),
    ("is there a package for the gimp editor", "gimp editor"),
)

# Held as they were at the parent of the change: one word after "package
# for", a named package, and the program-kind and job readers' own rows,
# among them the qualifier record's "note-taking app for linux".
CONTROLS = (
    ("is there a package for linux", "linux"),
    ("is there a package for vlc", "vlc"),
    ("is there a package called vlc", "vlc"),
    ("is there a package named gimp", "gimp"),
    ("is there a note-taking app for linux", "note-taking app"),
    ("is there an app for editing pdfs", "editing pdfs"),
)


@pytest.mark.parametrize("request_,query", JOBS + CONTROLS,
                         ids=[r[0] for r in JOBS + CONTROLS])
def test_the_package_search_is_handed_what_the_request_asks_for(
        stage, request_, query):
    router, calls, _launcher = stage
    calls.clear()
    router._turn_typed_text = request_  # the turn's text as typed, as a routed turn holds it
    router._try_keyword_match(request_)
    assert calls == [("manage_packages",
                      {"action": "search", "query": query})], (request_, calls)
