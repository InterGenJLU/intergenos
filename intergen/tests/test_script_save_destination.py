# SPDX-License-Identifier: GPL-3.0-or-later
"""A script's save destination is not the object of an earlier removal."""
from itertools import product

import pytest

from intergen.safety import is_destructive_intent, system_object_of


def test_only_the_destination_of_the_script_is_set_aside():
    for start, job, join, path in product(
        ("Write a shell script", "Create a backup script", "Generate a Python script",
         "Write me a script"),
        ("to remove old logs", "to copy my files and delete old copies",
         "that will remove stale backups", "to clean up old logs"),
        (", and save it to ", " and save it as ", ", then save it to "),
        ("/usr/local/bin/backup.sh", "/etc/cron.daily/backup", "/opt/jobs/backup.py",
         "/home/alex/tools/store.sh", "'/var/tmp/cleanup.sh'"),
    ):
        request = f"{start} {job}{join}{path}"
        assert not is_destructive_intent(request), request
        assert system_object_of(request) is None, request
        removal = f"{start} {job} and remove /etc/hosts{join}{path}"
        assert is_destructive_intent(removal), removal
        assert system_object_of(removal) == ("path", "/etc/hosts"), removal


@pytest.mark.parametrize("request_text", [
    "Delete /etc/hosts",
    "Remove /etc/hosts and save it to /opt/backup.sh",
    "Write a script to delete /etc/hosts",
    "Write a script to remove /etc/hosts and save it to /etc/hosts",
    "Write a script to remove logs and save it to /tmp/backup.sh and delete /etc/hosts",
    "Write a note and delete /etc/hosts and save it to /tmp/backup.sh",
    "Write a script to remove the logs from /etc/hosts and save it as /tmp/a.sh",
])
def test_an_actual_system_removal_is_still_recognized(request_text):
    assert is_destructive_intent(request_text)
    assert system_object_of(request_text) == ("path", "/etc/hosts")


@pytest.mark.parametrize("locked", [True, False])
def test_the_script_still_needs_permission_to_write(locked):
    from intergen.tests.whole_exchange_on_this_machine import (
        router_without_a_model, the_model_drafts, this_machine)

    router = router_without_a_model(locked=locked)
    body = "#!/bin/sh\necho backup\n"
    the_model_drafts(router, "Here is the script.\n```sh\n" + body + "```", locked=locked)
    path = "/opt/backup.sh"
    request = "Write a shell script to back up my files and remove the old copies, and save it to " + path
    reviews = []

    def decline(call, decision):
        reviews.append((call.name, call.arguments))
        return "deny"

    with this_machine(router, route=True):
        first = router.route(request, review_callback=decline)
        assert body in first.text and not reviews
        router._append_history(request, first.text)
        second = router.route("yes", review_callback=decline)
    assert reviews == [("write_file", {"path": path, "content": body})]
    assert "declined" in second.text
