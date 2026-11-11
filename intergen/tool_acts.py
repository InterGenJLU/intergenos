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

# The verbs the keyword tables lead a request with that are no declared act's
# own verb, each beside the declared act its table dispatches (the tool's own
# name for system_info, which the router answers with no registered tool), in
# the words a first-person sentence uses for it and whether its completed form
# claims an act on the machine with no object named. The act list and the
# tables were two sources: "I captured a screenshot.", "I created the file
# /tmp/note.txt." and "I fetched the package gimp." read clean on a turn that
# ran nothing, because the tables read capture, create and fetch and the act
# list held none of them (51 verbs, 2026-11-10). The noun beside each tool is
# the object its acts take, besides TOOL_ACTS' own. "I got it.", "I gave you
# the steps." and "I copied the lines below." claim no act, so get, give, grab
# and copy are read beside an object, as every act that narrates an answer is. The two are bound both
# ways by intergen/tests/test_the_act_list_and_the_keyword_tables_read_the_same_verbs.py:
# a table verb with no act here or in TOOL_ACTS turns it RED, and so does an
# act no table reads that READ_BY_NO_TABLE does not name.
TABLE_ACTS = {
    'analyze_file': ('file', (
        ('analyze_file', 'check', 'checked', 'checked', False),
        ('analyze_file', 'describe', 'described', 'described', False),
        ('analyze_file', 'diagnose', 'diagnosed', 'diagnosed', False),
        ('analyze_file', 'explain', 'explained', 'explained', False),
        ('analyze_file', 'summarize', 'summarized', 'summarized', False),
    )),
    'manage_packages': ('package', (
        ('info', 'check', 'checked', 'checked', False),
        ('info', 'see', 'saw', 'seen', False),
        ('search', 'find', 'found', 'found', False),
        ('install', 'fetch', 'fetched', 'fetched', True),
        ('install', 'get', 'got', 'gotten', False),
        ('install', 'give', 'gave', 'given', False),
        ('install', 'grab', 'grabbed', 'grabbed', False),
        ('remove', 'uninstall', 'uninstalled', 'uninstalled', True),
    )),
    'open_application': ('application', (
        ('open_application', 'launch', 'launched', 'launched', False),
        ('open_application', 'run', 'ran', 'run', False),
        ('open_application', 'show', 'showed', 'shown', False),
        ('open_application', 'start', 'started', 'started', False),
    )),
    'read_file': ('file', (
        ('read_file', 'display', 'displayed', 'displayed', False),
        ('read_file', 'print', 'printed', 'printed', False),
        ('read_file', 'show', 'showed', 'shown', False),
        ('read_file', 'view', 'viewed', 'viewed', False),
    )),
    'run_command': ('command', (
        ('run_command', 'execute', 'executed', 'executed', True),
        ('run_command', 'kill', 'killed', 'killed', True),
        ('run_command', 'copy', 'copied', 'copied', False),
        ('run_command', 'move', 'moved', 'moved', True),
        ('run_command', 'find', 'found', 'found', False),
        ('run_command', 'put', 'put', 'put', False),
    )),
    'system_info': ('system', (
        ('system_info', 'check', 'checked', 'checked', False),
        ('system_info', 'display', 'displayed', 'displayed', False),
        ('system_info', 'get', 'got', 'gotten', False),
        ('system_info', 'show', 'showed', 'shown', False),
    )),
    'take_screenshot': ('screen', (
        ('take_screenshot', 'capture', 'captured', 'captured', False),
        ('take_screenshot', 'get', 'got', 'gotten', False),
        ('take_screenshot', 'grab', 'grabbed', 'grabbed', False),
        ('take_screenshot', 'screenshot', 'screenshotted', 'screenshotted', False),
        ('take_screenshot', 'use', 'used', 'used', False),
    )),
    'web_search': ('search', (
        ('web_search', 'google', 'googled', 'googled', True),
        ('web_search', 'do', 'did', 'done', False),
        ('web_search', 'find', 'found', 'found', False),
        ('web_search', 'look', 'looked', 'looked', False),
        ('web_search', 'make', 'made', 'made', False),
        ('web_search', 'perform', 'performed', 'performed', False),
        ('web_search', 'run', 'ran', 'run', False),
        ('web_search', 'show', 'showed', 'shown', False),
    )),
    'write_file': ('file', (
        ('write_file', 'append', 'appended', 'appended', False),
        ('write_file', 'change', 'changed', 'changed', False),
        ('write_file', 'create', 'created', 'created', False),
        ('write_file', 'edit', 'edited', 'edited', False),
        ('write_file', 'modify', 'modified', 'modified', False),
        ('write_file', 'save', 'saved', 'saved', False),
        ('write_file', 'update', 'updated', 'updated', False),
    )),
}

# The acts a tool declares that no keyword table leads a request with: the
# screen reads them from TOOL_ACTS, and the binding allows exactly these.
READ_BY_NO_TABLE = (
    ('manage_packages', 'verify'),
    ('manage_services', 'check'),
    ('manage_services', 'list'),
    ('manage_services', 'mask'),
    ('manage_services', 'reload'),
    ('manage_services', 'show'),
    ('manage_services', 'unmask'),
)

UNITS = (
    'sshd', 'ssh', 'nginx', 'apache2', 'apache', 'httpd',
    'docker', 'bluetooth', 'cups', 'networkmanager', 'network-manager', 'firewalld',
    'ufw', 'crond', 'cron', 'postgresql', 'postgres', 'mariadb',
    'mysql', 'redis', 'mongodb', 'systemd-resolved', 'avahi-daemon', 'avahi',
    'smbd', 'nfs', 'libvirtd',
)
