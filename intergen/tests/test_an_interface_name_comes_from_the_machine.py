# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Interface names are discovered at the turn, including virtual interfaces."""
from pathlib import Path
from unittest import mock
import pytest
from intergen import intents
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere


@pytest.mark.parametrize('name', ('tun0', 'wg0', 'docker0', 'br0', 'tailscale0',
    'wwan0', 'vlan10'))
def test_an_existing_interface_is_local_and_an_absent_one_is_not(name, tmp_path):
    (tmp_path / name).mkdir()
    original = Path.iterdir
    def entries(path):
        return original(tmp_path) if str(path) == '/sys/class/net' else original(path)
    with mock.patch.object(Path, 'iterdir', entries):
        assert intents.another_place_named("what's my ip on " + name + '?') is None
        assert intents.another_place_named("what's my ip on absent0?") == 'on absent0'
        assert intents.another_place_named("what's my ip on eth999?") == 'on eth999'


def test_the_answer_reads_the_named_interface_only():
    case = _Elsewhere()
    router = case._router()
    output = ('eth0: flags=4163<UP>\n        inet 192.0.2.5 netmask 255.255.255.0\n'
              'wg0: flags=4163<UP>\n        inet 192.0.2.9 netmask 255.255.255.0\n')
    with mock.patch.object(Path, 'iterdir', side_effect=lambda: iter([Path('/sys/class/net/wg0')])), \
            mock.patch.object(router, '_run_fixed_command', return_value=output) as read:
        result = case._turn(router, "what's my ip on wg0?")
    assert '192.0.2.9' in result.text
    assert '192.0.2.5' not in result.text
    assert 'wg0' in result.text
    assert read.call_args_list == [mock.call('/usr/sbin/ifconfig')]
