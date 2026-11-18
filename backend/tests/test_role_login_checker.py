import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.access_store import sessions
from app.main import create_app
from scripts import check_role_login as checker
from test_access_api import access, auth, PASSWORD, KEY


def account(role):
    return dict(role=role, username=role, user_id=role+'-id', password=PASSWORD)


def test_private_account_files_allow_separate_developer_without_guessing(tmp_path):
    paths = [tmp_path/'base.json', tmp_path/'developer.json']
    for path, rows in zip(paths, [[account('admin'), account('worker')], [account('developer')]]):
        path.write_text(json.dumps({'accounts': rows}), encoding='utf-8-sig')
    assert [row['role'] for row in checker.load_accounts(paths)] == ['admin', 'worker', 'developer']


@pytest.mark.parametrize('change', ['same_role', 'same_id', 'same_username', 'bad_role', 'missing_password', 'no_worker'])
def test_account_validation_rejects_ambiguous_identity_before_login(tmp_path, change):
    rows = [account('admin'), account('worker')]
    if change == 'same_role': rows.append(account('admin'))
    elif change == 'same_id': rows[1]['user_id'] = rows[0]['user_id']
    elif change == 'same_username': rows[1]['username'] = rows[0]['username'].upper()
    elif change == 'bad_role': rows[1]['role'] = 'owner'
    elif change == 'missing_password': rows[1].pop('password')
    elif change == 'no_worker': rows.pop()
    path = tmp_path/'private.json'
    path.write_text(json.dumps({'accounts': rows}), encoding='utf-8')
    with pytest.raises(ValueError) as error:
        checker.load_accounts([path])
    assert PASSWORD not in str(error.value)


@pytest.mark.parametrize('role', ['admin', 'worker', 'developer'])
def test_live_checker_checks_the_real_role_protected_routes(access, role):
    client, store, *_, tokens = access
    result = checker.verify_permissions(client, role, auth(tokens, role))
    assert result['permissions']['telemetry_export'] is (role == 'developer')
    assert result['permissions']['assessment_export'] is (role != 'worker')
    assert len(result['protected_reads']) == 5


def test_session_checker_reports_missing_roles_and_revokes_on_failure(access, monkeypatch):
    client, store, admin, worker, _, tokens = access
    monkeypatch.setenv('PASSWORD_LOGIN_ENABLED', '1')
    monkeypatch.setenv('PASSWORD_LOGIN_REQUIRED', '1')
    app = create_app(database=client.app.state.repository.db, api_key=KEY,
                     access_store=store, enforce_user_auth=True)
    accounts = [dict(row, password=PASSWORD) for row in (admin, worker)]

    def live_tokens():
        with store.engine.connect() as conn:
            return set(conn.execute(select(sessions.c.token_hash).where(sessions.c.revoked == 0)).scalars())

    before = live_tokens()
    with TestClient(app, headers={'X-Project-Key': KEY}) as current:
        partial = checker.verify_sessions(current, accounts)
        assert partial['roles_not_verified'] == ['developer']
        assert partial['all_advertised_roles_verified'] is False
        developer = current.get('/api/v1/auth/me', headers=auth(tokens, 'developer')).json()
        complete = checker.verify_sessions(current, [*accounts, dict(developer, password=PASSWORD)])
        assert complete['all_advertised_roles_verified'] is True
        assert live_tokens() == before

        def fail(*args): raise AssertionError('injected permission failure')
        monkeypatch.setattr(checker, 'verify_permissions', fail)
        with pytest.raises(AssertionError, match='injected permission failure'):
            checker.verify_sessions(current, accounts)
        assert live_tokens() == before
