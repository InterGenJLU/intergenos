# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Person-side readers agree about a command behind a wrapper prefix.

The table crosses each prefix with the input shapes each reader accepts.
Routing cases capture dispatch at the registry, so the real routing ladder
is exercised without calling a tool or a model. The exact-offer reader
keeps its narrower contract: a wrapper that changes an act is not silently
translated into a different offer.
"""
from __future__ import annotations

import pytest

from intergen import router as readers
from intergen.interfaces.types import HardwareTierLevel
from intergen.intents import _register_manage_packages
from intergen.semantic import SemanticMatcher
from intergen.tests.test_a_follow_up_that_asks_for_an_action_acts_on_it import (
    _router, capture, said)

PREFIXES = (
    '', 'sudo ', 'sudo -u root ', 'sudo -E ', 'sudo -Eu root ',
    'sudo -uroot ', 'sudo --user root ', 'sudo --user=root ',
    'doas ', 'doas -u root ', 'pkexec ', 'pkexec --user root ',
    'env ', 'env MODE=test ', 'nohup ',
    'sudo -u root env MODE=test ', '$ sudo -E ',
)
COMMAND = 'pkm install steam'


@pytest.mark.parametrize('prefix', PREFIXES)
def test_each_reader_reads_the_same_package_command(prefix):
    command = prefix + COMMAND
    for text in (command, f'`{command}`', f'\n{command}\n',
                 f'could you run {command} for me?'):
        assert readers._typed_package_command(text) == COMMAND, text
    for text in (f'`{command}`', f'```sh\n{command}\n```'):
        assert readers._commands_shown_in(text) == [COMMAND], text
    assert readers._package_of_command(command) == 'steam'
    assert readers._command_as_request(command) == COMMAND
    matcher = SemanticMatcher(embedder=None)
    _register_manage_packages(matcher)
    assert matcher._keyword_intents[0].patterns[0].search(command)


@pytest.mark.parametrize('prefix', PREFIXES)
def test_the_persons_typed_command_reaches_the_package_tool(prefix):
    router = _router(locked=True)
    router._hardware_tier = HardwareTierLevel.TIER_1
    calls = capture(router)
    result = router.route(prefix + COMMAND)
    assert calls == [('manage_packages', {'action': 'install', 'package': 'steam'})], result.text


@pytest.mark.parametrize('prefix', PREFIXES)
def test_run_that_uses_the_command_the_conversation_showed(prefix):
    router = _router(locked=True)
    router._hardware_tier = HardwareTierLevel.TIER_1
    calls = capture(router)
    said(router, 'How can I install steam?', f'Use `{prefix}{COMMAND}`.')
    result = router.route('run that for me')
    assert calls == [('manage_packages', {'action': 'install', 'package': 'steam'})], result.text


@pytest.mark.parametrize('text', (
    'are you able to run sudo -E pkm install steam?',
    'do you run sudo -u root pkm install steam?',
    'is it possible to run env MODE=test pkm install steam?',
    'sudo -u pkm install steam',
    'sudo --user pkm install steam',
    'pkexec --user pkm install steam',
    'env --unset pkm install steam',
))
def test_an_ability_question_or_prefix_option_value_is_not_a_typed_command(text):
    assert readers._typed_package_command(text) is None


@pytest.mark.parametrize('prefix', (
    'sudo -u nobody ', 'env MODE=test ', 'nohup ', 'doas ', 'pkexec ',
))
def test_the_exact_offer_reader_does_not_change_a_wrapped_act(prefix):
    assert readers._package_action_arguments(prefix + COMMAND) is None


def test_the_other_reader_contracts_stay_narrow():
    assert readers._commands_shown_in('please install steam') == []
    assert readers._package_of_command('please install steam') == ''
    assert readers._commands_shown_in('`sudo is a word`') == []
    assert readers._command_as_request('lpstat -p -d') == 'run lpstat -p -d'
    assert readers._package_action_arguments('sudo pkm install steam') == {
        'action': 'install', 'package': 'steam'}
