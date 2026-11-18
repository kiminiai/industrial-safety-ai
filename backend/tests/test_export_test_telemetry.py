import csv
import hashlib
import json

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select, func

from app.access_store import events, sessions
from app.kpi_compare import Window
from scripts.export_test_telemetry import Selection, collect, write_packet
from test_access_api import access, auth, PASSWORD
from test_step_events import event


def account(role='developer'):
    return {'username': role, 'password': PASSWORD}


def selection(access, **changes):
    stamp = int(access[1].clock())
    return Selection(window=Window(from_ts=stamp-100, to_ts=stamp+100,
        flow_version='tbm-reference-v1-verification', ui_version='synthetic-ui'), flow_id='tbm',
        purpose='verification', actor_keys=[hashlib.sha256(access[3]['user_id'].encode()).hexdigest()], **changes)


def populate(access, who='worker', count=5):
    client, store, *_, tokens = access
    steps = ['tbm_reference_conditions', 'tbm_reference_sources', 'tbm_reference_review']
    for i in range(count):
        step = steps[min(i, 2)]
        data = event(store, event_id=f'event-{i}', event_index=i+1, flow_id='tbm',
            flow_version='tbm-reference-v1-verification', ui_version='synthetic-ui', step_id=step,
            step_visit_id=step, event_type='step_enter' if i < 3 else ('flow_complete' if i == count-1 else 'step_progress'),
            elapsed_ms=i*10, active_ms=i*5, wait_ms=i*2, outcome='completed' if i == count-1 and i>=3 else 'open')
        assert client.post('/api/v1/telemetry/events', json=data, headers=auth(tokens, who)).status_code == 200


def active_sessions(store):
    with store.engine.connect() as c:
        return c.execute(select(func.count()).select_from(sessions).where(sessions.c.revoked==0)).scalar()


def test_export_selects_actor_recalculates_last_visit_and_keeps_source_unchanged(access, tmp_path):
    populate(access)
    populate(access, 'other')  # Same event and attempt IDs across users must stay separate.
    before = active_sessions(access[1])
    report = collect(access[0], account(), selection(access))
    assert active_sessions(access[1]) == before
    assert report['event_count'] == 5 and len(report['attempts']) == 1
    assert report['attempts'][0]['activity_excluding_wait_ms'] == 25
    assert report['attempts'][0]['wait_ms'] == 10
    assert report['funnel_summary']['cohorts'][0]['observed_completed_started_attempts'] == 1
    assert report['quality_passed'] is None and not report['actual_human_experiment_verified']
    with access[1].engine.connect() as c:
        assert c.execute(select(func.count()).select_from(events)).scalar() == 10
    out = tmp_path/'packet'
    write_packet(report, out)
    rows = list(csv.DictReader((out/'events.csv').open(encoding='utf-8-sig')))
    assert len(rows) == 5 and 'username' not in (out/'report.json').read_text(encoding='utf-8')
    hashes = json.loads((out/'sha256.json').read_text())
    assert all(hashlib.sha256((out/name).read_bytes()).hexdigest() == value for name,value in hashes.items())
    with pytest.raises(FileExistsError):
        write_packet(report, out)


def test_missing_actor_remains_visible_and_not_failed_participant(access):
    report = collect(access[0], account(), selection(access))
    assert report['event_count'] == 0 and report['missing_actor_keys']
    assert report['attempts'] == [] and not report['automatic_dropout_inference']


@pytest.mark.parametrize('role', ['admin', 'worker'])
def test_non_developer_login_is_revoked_even_when_read_is_denied(access, role):
    before = active_sessions(access[1])
    with pytest.raises(ValueError, match='developer'):
        collect(access[0], account(role), selection(access))
    assert active_sessions(access[1]) == before


def test_selection_rejects_mixed_purpose_plain_accounts_and_wrong_flow(access):
    data = selection(access).model_dump()
    for changes in [{'purpose':'participant_test'}, {'actor_keys':['worker']},
                    {'actor_keys':data['actor_keys']*2}, {'flow_id':'assessment'}]:
        with pytest.raises(ValidationError):
            Selection.model_validate({**data, **changes})


def test_paginated_export_keeps_every_event(access):
    populate(access, count=1002)
    report = collect(access[0], account(), selection(access))
    assert report['event_count'] == 1002
    assert report['attempts'][0]['activity_excluding_wait_ms'] == 5010


@pytest.mark.parametrize('fault', ['cursor', 'duplicate', 'version', 'calculation'])
def test_inconsistent_snapshot_is_rejected_without_leaving_session(access, fault):
    populate(access)
    before = active_sessions(access[1])
    class Broken:
        def post(self, *args, **kwargs):
            return access[0].post(*args, **kwargs)
        def get(self, *args, **kwargs):
            response = access[0].get(*args, **kwargs)
            value = response.json()
            if 'telemetry/events' in args[0]:
                if fault == 'cursor':value['next_after'] = 0
                if fault == 'duplicate':value['items'].append(value['items'][-1])
                if fault == 'version':value['items'][0]['ui_version'] = 'other-ui'
            elif fault == 'calculation':value['items'][0]['wait_ms'] += 1
            return httpx.Response(200, json=value, request=response.request)
    with pytest.raises(ValueError):
        collect(Broken(), account(), selection(access))
    assert active_sessions(access[1]) == before
