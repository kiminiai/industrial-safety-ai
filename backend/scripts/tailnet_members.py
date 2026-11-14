"""Provision approved Tailnet members locally, without application passwords."""
import argparse
import json
from pathlib import Path
import re
import secrets
from sqlalchemy import select, insert
from app.access_store import AccessStore, users


DISABLED_PASSWORD = '!tailscale-only'


def provision(store, members, allowed_logins):
    """Insert an exact approved roster atomically; never change existing accounts."""
    def login(value):
        if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.@-]{1,100}', value):
            raise ValueError('Invalid Tailnet login')
        return value.casefold()

    if not isinstance(allowed_logins, list) or not 1 <= len(allowed_logins) <= 1000:
        raise ValueError('An explicit approved roster is required')
    allowed = {login(value) for value in allowed_logins}
    if len(allowed) != len(allowed_logins):
        raise ValueError('Duplicate approved login')
    if not isinstance(members, list) or len(members) != len(allowed):
        raise ValueError('Supply exactly the approved members')
    roster = {}
    for member in members:
        if not isinstance(member, dict) or set(member) != {'username', 'display_name', 'role'}:
            raise ValueError('Invalid member fields')
        username = login(member['username'])
        name = member['display_name']
        if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 100
                or any(ord(c) < 32 for c in name)):
            raise ValueError('Invalid display name')
        if member['role'] not in ('admin', 'worker') or username in roster:
            raise ValueError('Invalid role or duplicate member')
        roster[username] = dict(username=username, display_name=name.strip(), role=member['role'])
    if set(roster) != allowed or not any(row['role'] == 'admin' for row in roster.values()):
        raise ValueError('The approved roster must match and include an administrator')
    store.check_ready()
    created = 0
    with store.transaction() as connection:
        existing = list(connection.execute(select(users).order_by(users.c.username).with_for_update()).mappings())
        indexed = {row['username'].casefold(): row for row in existing}
        if len(indexed) != len(existing) or set(indexed) - allowed:
            raise ValueError('Existing membership requires operator reconciliation')
        # Validate the whole roster before any insertion, preserving roles and history.
        for username, row in indexed.items():
            desired = roster[username]
            if (row['username'] != username or row['active'] != 1
                    or any(row[key] != desired[key] for key in ('role', 'display_name'))):
                raise ValueError('Existing member differs; no accounts were changed')
        for username in sorted(allowed - set(indexed)):
            connection.execute(insert(users).values(**roster[username], active=1,
                user_id='usr_' + secrets.token_hex(16), password_hash=DISABLED_PASSWORD))
            created += 1
    return {'created': created, 'unchanged': len(existing), 'approved_members': len(allowed),
            'passwords_created': False, 'existing_accounts_modified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('private-config', 'team-config', 'members'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    for path in (args.private_config, args.team_config, args.members):
        path = path.resolve(strict=True)
        if any((parent / '.git').exists() for parent in path.parents):
            raise ValueError('Keep real identities and configuration outside Git')
        if path.stat().st_size > 1024 * 1024:
            raise ValueError('Configuration exceeds 1 MiB')
    private = json.loads(args.private_config.read_text(encoding='utf-8-sig'))
    team = json.loads(args.team_config.read_text(encoding='utf-8-sig'))
    members = json.loads(args.members.read_text(encoding='utf-8-sig'))
    store = AccessStore(private['auth_database_url'])
    try:
        result = provision(store, members, team['allowed_logins'])
        print(json.dumps({'completed': True, **result, 'private_details_printed': False}))
    finally:
        store.engine.dispose()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('{"completed":false,"private_details_redacted":true}')
        raise SystemExit(2)
