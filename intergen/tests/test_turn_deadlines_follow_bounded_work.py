# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every overlapping turn deadline preserves work inside its stated bound."""

import asyncio
import csv
import json
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest

from intergen import glass, turn_work
from intergen.dbus_daemon import InterGenDaemon
from intergen.interfaces.types import RouteResult
from intergen.llm import TurnStopped, bound_turn_stop
from intergen.web_server import ConnectionContext, WebServer


TABLE = Path(__file__).with_name('turn_deadline_class_table.tsv')
with TABLE.open(newline='') as stream:
    CASES = list(csv.DictReader(stream, delimiter='\t'))

BUDGET = 0.05
WORK_TIME = 0.15


class _Route:
    def __init__(self, row):
        self.row = row
        self.observations = []

    def _record(self, mark):
        self.observations.append((mark is not None, bound_turn_stop().is_set(),
                                  mark.past_its_bound(0) if mark else None))

    def route(self, *args, **kwargs):
        if self.row['placement'] == 'after prior bounded work':
            with turn_work.under_way('prior part', 10):
                time.sleep(BUDGET / 2)
        with turn_work.under_way(self.row['tool_or_part'], float(self.row['own_bound_s'])) as mark:
            time.sleep(WORK_TIME)
            self._record(mark)
        return RouteResult(text='The bounded work finished.', source='keyword', handled=True)

    def _append_history(self, *args, **kwargs):
        pass


def _daemon(route, budget=BUDGET):
    daemon = InterGenDaemon()
    # The daemon builds the trace's logger at its start, before any turn. Built by a
    # first turn here, it would spend most of the reduced budget: it hashes every
    # file of the package.
    glass.get_glass()
    daemon._llm = SimpleNamespace(_turn_budget_seconds=budget)
    daemon._router = route
    daemon._review_callback_override = lambda *args, **kwargs: 'deny'
    return daemon


class _Socket:
    def __init__(self):
        self.frames = []

    async def send_json(self, frame):
        self.frames.append(frame)


async def _panel(row, *, bounded=True, after_work=0):
    route = _Route(row)
    socket = _Socket()
    panel = WebServer(router=route, llm=SimpleNamespace(_turn_budget_seconds=BUDGET))
    ctx = ConnectionContext(client_id='bounded-turn', source_interface='web', ws=socket)

    async def operation(ctx, data):
        if row['placement'] == 'after prior bounded work':
            with turn_work.under_way('prior part', 10):
                await asyncio.sleep(BUDGET / 2)
        bound = float(row['own_bound_s']) if bounded else None
        with turn_work.under_way(row['tool_or_part'], bound) as mark:
            await asyncio.sleep(WORK_TIME)
            route._record(mark)
        if after_work:
            await asyncio.sleep(after_work)
        if bound_turn_stop().is_set():
            raise TurnStopped()
        await socket.send_json({'type': 'stream_end', 'source': 'keyword',
                                'full_response': 'The bounded work finished.'})

    async def persisted(ctx):
        pass

    panel._handle_client_message = operation
    panel._persist_and_list = persisted
    await panel._run_turn(ctx, {'type': 'message', 'content': 'Finish the bounded work.'})
    return route, next(frame for frame in socket.frames if frame['type'] == 'stream_end')


@pytest.mark.parametrize('row', CASES, ids=lambda row: '-'.join(
    row[key] for key in ['case', 'surface', 'placement']))
def test_each_overlapping_deadline_keeps_the_bounded_result(row):
    """Scale only the turn budget; retain every table row's stated work bound.

    The synthetic part crosses the reduced turn deadline while staying far
    inside the real declared bound. No actual tool or live service is used.
    """
    if row['surface'] == 'panel':
        route, reply = asyncio.run(_panel(row))
        text = reply['full_response']
    else:
        route = _Route(row)
        work = turn_work.TurnWork()
        token = turn_work.bind(work) if row['surface'] == 'command line' else None
        try:
            reply = json.loads(_daemon(route).ask('Finish the bounded work.'))
        finally:
            if token is not None:
                turn_work.unbind(token)
        text = reply['response']
    assert route.observations == [(True, False, False)], route.observations
    assert reply['source'] == 'keyword', reply
    assert text == 'The bounded work finished.'


@pytest.mark.parametrize('surface', ['daemon Ask', 'command line', 'panel'])
def test_unbounded_work_still_spends_the_turn_budget(surface):
    row = {'tool_or_part': 'unbounded probe', 'placement': 'at turn start', 'own_bound_s': '10'}
    if surface == 'panel':
        _, reply = asyncio.run(_panel(row, bounded=False))
    else:
        class Unbounded(_Route):
            def route(self, *args, **kwargs):
                with turn_work.under_way('unbounded probe', None):
                    time.sleep(WORK_TIME)
                return RouteResult(text='Late result.', source='keyword', handled=True)
        token = turn_work.bind(turn_work.TurnWork()) if surface == 'command line' else None
        try:
            reply = json.loads(_daemon(Unbounded(row)).ask('Run the unbounded probe.'))
        finally:
            if token is not None:
                turn_work.unbind(token)
    assert reply['source'] == 'timeout'


def test_explicit_stop_still_ends_bounded_work():
    class Stopped(_Route):
        def route(self, *args, **kwargs):
            with turn_work.under_way('bounded probe', 10):
                bound_turn_stop().cancel('stopped-by-user')
            return RouteResult(text='Finished at the boundary.', source='keyword', handled=True)
    reply = json.loads(_daemon(Stopped({})).ask('Run the bounded probe.'))
    assert reply['source'] == 'stopped-by-user'


@pytest.mark.parametrize('surface', ['daemon Ask', 'command line', 'panel'])
def test_the_budget_resumes_after_bounded_work(surface):
    row = {'tool_or_part': 'bounded probe', 'placement': 'at turn start', 'own_bound_s': '10'}
    if surface == 'panel':
        route, reply = asyncio.run(_panel(row, after_work=WORK_TIME))
    else:
        class Continued(_Route):
            def route(self, *args, **kwargs):
                result = super().route(*args, **kwargs)
                time.sleep(WORK_TIME)
                return result
        route = Continued(row)
        token = turn_work.bind(turn_work.TurnWork()) if surface == 'command line' else None
        try:
            reply = json.loads(_daemon(route).ask('Finish the work, then answer.'))
        finally:
            if token is not None:
                turn_work.unbind(token)
    assert route.observations == [(True, False, False)]
    assert reply['source'] == 'timeout'


@pytest.mark.parametrize('surface', ['daemon Ask', 'command line', 'panel'])
def test_a_part_past_its_bound_spends_the_budget(surface):
    row = {'tool_or_part': 'overdue probe', 'placement': 'at turn start', 'own_bound_s': '0.01'}
    if surface == 'panel':
        _, reply = asyncio.run(_panel(row))
    else:
        token = turn_work.bind(turn_work.TurnWork()) if surface == 'command line' else None
        try:
            reply = json.loads(_daemon(_Route(row)).ask('Run the overdue probe.'))
        finally:
            if token is not None:
                turn_work.unbind(token)
    assert reply['source'] == 'timeout'


def test_inherited_marks_are_reused_and_unbound_at_their_owner():
    inherited = turn_work.TurnWork()
    seen = []
    class Observed(_Route):
        def route(self, *args, **kwargs):
            seen.append(turn_work.current())
            return RouteResult(text='Finished.', source='keyword', handled=True)
    assert turn_work.current() is None
    daemon = _daemon(Observed({}))
    daemon.ask('Read the current marks.')
    assert isinstance(seen[-1], turn_work.TurnWork)
    assert turn_work.current() is None
    token = turn_work.bind(inherited)
    try:
        daemon.ask('Read the current marks.')
        assert seen[-1] is inherited and turn_work.current() is inherited
    finally:
        turn_work.unbind(token)


def test_a_budget_counts_nested_parts_once_and_no_work_before_its_start(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(turn_work, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    work = turn_work.TurnWork()
    token = turn_work.bind(work)
    try:
        with turn_work.under_way('earlier work', 100):
            now[0] = 5
        budget = turn_work.TurnBudget(work, 10)
        now[0] = 6
        with turn_work.under_way('outer', 4):
            now[0] = 8
            with turn_work.under_way(None, 10, turn_work.PICTURE):
                now[0] = 13
                assert budget.read()[0] == 9
            now[0] = 14
        assert budget.read()[0] == 8
        now[0] = 16
        assert budget.read()[0] == 6
    finally:
        turn_work.unbind(token)


@pytest.mark.parametrize('operation', ['snapshot', 'enter'])
def test_a_waiting_reader_never_credits_an_interval_twice(operation, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(turn_work, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    work = turn_work.TurnWork()
    waiting, entered, release = threading.Event(), threading.Event(), threading.Event()
    owner = threading.get_ident()

    class ContendedLock:
        def __init__(self):
            self.lock = threading.RLock()

        def __enter__(self):
            if threading.get_ident() != owner:
                waiting.set()
            self.lock.acquire()

        def __exit__(self, *args):
            self.lock.release()

    def contender():
        if operation == 'snapshot':
            work.snapshot()
            entered.set()
        else:
            bound = turn_work.bind(work)
            try:
                with turn_work.under_way('nested part', 10):
                    entered.set()
                    assert release.wait(2)
            finally:
                turn_work.unbind(bound)

    token = turn_work.bind(work)
    worker = None
    try:
        with turn_work.under_way('bounded part', 10):
            work._lock = ContendedLock()
            with work._lock:
                now[0] = 1
                worker = threading.Thread(target=contender)
                worker.start()
                assert waiting.wait(2)
                now[0] = 2
                assert work.snapshot()[1] == 2
            assert entered.wait(2)
            now[0] = 3
            assert work.snapshot()[1] == 3
    finally:
        release.set()
        if worker is not None:
            worker.join(2)
            assert not worker.is_alive()
        turn_work.unbind(token)
