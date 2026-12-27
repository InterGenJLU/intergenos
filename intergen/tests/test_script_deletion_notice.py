# SPDX-License-Identifier: GPL-3.0-or-later
"""Deletion in a draft is visible before anyone chooses to save it."""
import pytest
from intergen import router
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)

ASK = "Write a shell script to back up my files"
BODY = '#!/bin/sh\nrsync -a --delete "$src" "$dst"\n'
DRAFT = "Here it is.\n\n~~~bash\n" + BODY + "~~~\nRead before use."


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("wish,warn", [
    (ASK, True), (ASK + " without deleting anything", True),
    (ASK + " and remove old copies", False), (ASK + " and clean up old backups", False),
])
def test_warning_stays_outside_the_reviewed_script(tmp_path, locked, wish, warn):
    r = router_without_a_model(locked=locked)
    the_model_drafts(r, DRAFT, locked=locked)
    reviews = []

    def deny(call, decision):
        reviews.append(dict(call.arguments))
        return "deny"

    path = tmp_path / "backup.sh"
    with this_machine(r, route=True):
        answer = r.route(f"{wish}, and save it to {path}", review_callback=deny)
        before, draft, _ = answer.text.partition(DRAFT)
        assert draft and not reviews
        if warn:
            assert "rsync" in before and "line 5" in before.lower() and "delete" in before
        else:
            assert not before
        r.route("yes", review_callback=deny)
    assert reviews == [dict(path=str(path), content=BODY)]
    assert not path.exists()


@pytest.mark.parametrize("line,command", [
    ("rm old.log", "rm"), ("ls | xargs -r rm", "rm"),
    ("find logs -name '*.gz' -delete", "find"),
    ("if test -f old.log; then /usr/bin/unlink old.log; fi", "unlink"),
    ("rsync --delete-after -a src dest", "rsync"),
    ("# rm old.log", ""), ("echo 'rm old.log'", ""), ("rmtool old.log", ""),
    ("rsync --dry-run --delete src dest", ""), ("rsync src dest", ""),
])
def test_command_and_line(line, command):
    draft = "~~~sh\n" + line + "\n~~~"
    answer = router._warn_about_deletion(ASK, draft)
    if command:
        warning, _, _ = answer.partition("\n")
        assert command in warning and "line 2" in warning.lower() and answer.endswith(draft)
    else:
        assert answer == draft
