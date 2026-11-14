import pytest
from sqlalchemy import select, update
from app.access_store import AccessStore, users, password_matches
from app.access_backup import snapshot, validate
from scripts.tailnet_members import provision


@pytest.fixture
def store(tmp_path):
    instance = AccessStore('sqlite:///' + str(tmp_path / 'members.sqlite'), test=True)
    instance.initialize()
    yield instance
    instance.engine.dispose()


def roster():
    return [{'username': 'owner@example.test', 'display_name': '합성 관리자', 'role': 'admin'},
            {'username': 'member@example.test', 'display_name': '합성 실무자', 'role': 'worker'}]


def test_approved_members_idempotent_without_passwords_and_backup_compatible(store):
    members = roster()
    allowed = ['OWNER@example.test', 'member@example.test']
    assert provision(store, members, allowed)['created'] == 2
    before = snapshot(store)
    assert provision(store, members, allowed)['unchanged'] == 2
    assert snapshot(store) == before
    validate(before)
    for row in before['tables']['service_users']:
        assert not password_matches('arbitrary-password', row['password_hash'])


@pytest.mark.parametrize('change', ['unapproved', 'missing', 'duplicate', 'no_admin', 'invalid_role', 'extra_field'])
def test_rejects_invalid_roster_without_partial_insertion(store, change):
    members = roster()
    allowed = [row['username'] for row in members]
    if change == 'unapproved': members[1]['username'] = 'stranger@example.test'
    elif change == 'missing': members.pop()
    elif change == 'duplicate': members[1]['username'] = members[0]['username'].upper()
    elif change == 'no_admin': members[0]['role'] = 'worker'
    elif change == 'invalid_role': members[1]['role'] = 'root'
    elif change == 'extra_field': members[0]['password'] = 'unexpected'
    before = snapshot(store)
    with pytest.raises(ValueError): provision(store, members, allowed)
    assert snapshot(store) == before


@pytest.mark.parametrize('change', ['role', 'disabled', 'display_name', 'outside_roster'])
def test_existing_account_conflicts_preserve_all_rows(store, change):
    members = roster()
    allowed = [row['username'] for row in members]
    store.create_user(members[0]['username'], 'synthetic-password-only', members[0]['display_name'], 'admin')
    if change == 'outside_roster':
        store.create_user('outside@example.test', 'synthetic-password-only', '기존 합성 사용자', 'worker')
    else:
        changes = {'role': 'worker'} if change == 'role' else {'active': 0} if change == 'disabled' else {'display_name': '다른 이름'}
        with store.transaction() as connection:
            connection.execute(update(users).values(**changes))
    before = snapshot(store)
    with pytest.raises(ValueError): provision(store, members, allowed)
    assert snapshot(store) == before


def test_existing_matching_member_is_not_reset(store):
    members = roster()
    existing = store.create_user(members[0]['username'], 'synthetic-password-only', members[0]['display_name'], 'admin')
    with store.engine.connect() as connection:
        before = dict(connection.execute(select(users)).mappings().one())
    assert provision(store, members, [row['username'] for row in members])['created'] == 1
    with store.engine.connect() as connection:
        after = dict(connection.execute(select(users).where(users.c.user_id == existing['user_id'])).mappings().one())
    assert before == after
