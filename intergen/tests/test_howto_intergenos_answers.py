# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""First-party capability and trust claims stay within the documented surface."""

from intergen.tests.howto_content_helpers import answer, commands, entry


def test_signing_and_installed_file_verification_are_distinct_claims():
    item = entry("igos-signing-trust")
    assert ["sudo", "pkm", "verify", "--all"] in commands(item.answer)
    assert item.action.command == "sudo pkm verify --all"
    assert "release" in item.answer.lower()
    assert "existence-only" in item.answer.lower()
    assert "undetermined" in item.answer.lower()
    assert "proves your on-disk files haven't changed" not in item.answer


def test_live_information_answer_acknowledges_explicit_web_search():
    text = answer("igos-live-web-and-realtime-data")
    assert "search the web for" in text.lower()
    assert "provider" in text.lower() and "query" in text.lower()
    assert "local" in text.lower()
    assert "don't browse the web" not in text.lower()
    assert "offline by design" not in text.lower()


def test_the_web_search_answer_names_the_page_fetch():
    # A search also fetches the first result's page from its own site; an
    # answer naming only the query sent to the provider left that out.
    text = answer("igos-live-web-and-realtime-data")
    assert "fetches the first result's page" in text
    assert "public addresses only" in text


def test_the_encryption_text_says_that_the_tpm_does_not_unlock_the_disk():
    text = entry("igos-fde-luks").answer
    assert "TPM2 auto-unlock is not offered in this release" in text
    # and it teaches no way to set one up
    for tool in ("systemd-cryptenroll", "clevis", "tpm2_"):
        assert tool not in text


def test_the_first_steps_are_steps_for_an_installed_system():
    item = entry("igos-first-steps")
    examples = commands(item.answer)
    order = [["sudo", "pkm", "sync"], ["sudo", "pkm", "upgrade", "--all"],
             ["sudo", "pkm", "verify", "--all"]]
    assert [e for e in examples if e in order] == order
    assert "Boot the InterGenOS ISO" not in item.answer
    assert item.action is None
