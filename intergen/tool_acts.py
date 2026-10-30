# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every act the registered tools perform: the execution-claim screen's
vocabulary. safety._EXEC_CLAIM_RE builds its completed, announced and
verification forms from this table, so a claim of an act a tool performs is
read whatever the act is.

Derived from the code: each tool's declared `action` enum, else the tool's
own name as its one act, each with the words a first-person sentence uses for
it (its verb, past and participle) and whether its completed form claims an
act on the machine with no object named ("I restarted nginx", "I removed
htop"); an act that also narrates an answer ("I listed", "I showed", "I
wrote") is read only beside a system noun, a unit or a tool's own noun. The
units are the ones the router recognizes by name
(ConversationRouter._KNOWN_SERVICES). The table was hand-kept as a closed verb
list until 2026-10-30, and "I have restarted nginx for you." read clean on a
turn that ran nothing. intergen/tests/test_the_claim_screen_reads_every_tool_act.py
derives the acts and the units from the code again and turns RED when they and
this table differ, so a tool's new act reaches the screen with the tool."""

# tool -> (the noun its acts take, ((act, verb, past, participle, bare), ...))
TOOL_ACTS = {
    'analyze_file': ('file', (
        ('analyze_file', 'analyze', 'analyzed', 'analyzed', False),
    )),
    'manage_packages': ('package', (
        ('list', 'list', 'listed', 'listed', False),
        ('search', 'search', 'searched', 'searched', False),
        ('info', 'show', 'showed', 'shown', False),
        ('install', 'install', 'installed', 'installed', True),
        ('remove', 'remove', 'removed', 'removed', True),
        ('verify', 'verify', 'verified', 'verified', False),
        ('update', 'update', 'updated', 'updated', True),
    )),
    'manage_services': ('service', (
        ('cat', 'show', 'showed', 'shown', False),
        ('daemon-reload', 'reload', 'reloaded', 'reloaded', True),
        ('disable', 'disable', 'disabled', 'disabled', True),
        ('enable', 'enable', 'enabled', 'enabled', True),
        ('is-active', 'check', 'checked', 'checked', False),
        ('is-enabled', 'check', 'checked', 'checked', False),
        ('is-failed', 'check', 'checked', 'checked', False),
        ('list', 'list', 'listed', 'listed', False),
        ('list-dependencies', 'list', 'listed', 'listed', False),
        ('list-files', 'list', 'listed', 'listed', False),
        ('list-services', 'list', 'listed', 'listed', False),
        ('list-sockets', 'list', 'listed', 'listed', False),
        ('list-timers', 'list', 'listed', 'listed', False),
        ('list-unit-files', 'list', 'listed', 'listed', False),
        ('list-units', 'list', 'listed', 'listed', False),
        ('mask', 'mask', 'masked', 'masked', True),
        ('reload', 'reload', 'reloaded', 'reloaded', True),
        ('restart', 'restart', 'restarted', 'restarted', True),
        ('show', 'show', 'showed', 'shown', False),
        ('start', 'start', 'started', 'started', True),
        ('status', 'check', 'checked', 'checked', False),
        ('stop', 'stop', 'stopped', 'stopped', True),
        ('unmask', 'unmask', 'unmasked', 'unmasked', True),
    )),
    'open_application': ('application', (
        ('open_application', 'open', 'opened', 'opened', False),
    )),
    'read_file': ('file', (
        ('read_file', 'read', 'read', 'read', False),
    )),
    'run_command': ('command', (
        ('run_command', 'run', 'ran', 'run', True),
    )),
    'take_screenshot': ('screenshot', (
        ('take_screenshot', 'take', 'took', 'taken', False),
    )),
    'web_search': ('web', (
        ('web_search', 'search', 'searched', 'searched', False),
    )),
    'write_file': ('file', (
        ('write_file', 'write', 'wrote', 'written', False),
    )),
}

UNITS = (
    'sshd', 'ssh', 'nginx', 'apache2', 'apache', 'httpd',
    'docker', 'bluetooth', 'cups', 'networkmanager', 'network-manager', 'firewalld',
    'ufw', 'crond', 'cron', 'postgresql', 'postgres', 'mariadb',
    'mysql', 'redis', 'mongodb', 'systemd-resolved', 'avahi-daemon', 'avahi',
    'smbd', 'nfs', 'libvirtd',
)
