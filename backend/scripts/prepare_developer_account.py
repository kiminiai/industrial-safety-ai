"""Explicit local MySQL role migration and one private developer account."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
from sqlalchemy import inspect, select
from app.access_store import AccessStore, users
from app.access_backup import snapshot


def prepare(config_path, output):
    output=Path(output).absolute()
    if output.exists() or output.is_symlink() or any((p/'.git').exists() or p.is_symlink() for p in output.parents):
        raise ValueError('New private credential file outside Git required')
    cfg=json.loads(Path(config_path).read_text(encoding='utf-8-sig'))
    store=AccessStore(cfg['auth_database_url'])
    try:
        store.check_ready()
        if store.engine.dialect.name!='mysql':raise ValueError('Reviewed MySQL migration only')
        with store.engine.connect() as c:
            if c.execute(select(users.c.user_id).where(users.c.username=='safemate_developer')).first():
                raise ValueError('Developer exists; do not overwrite')
            checks=inspect(c).get_check_constraints('service_users')
        if len(checks)!=1 or not re.fullmatch(r'[A-Za-z0-9_]+',checks[0]['name']):
            raise ValueError('Unexpected account constraints; no change')
        values=set(re.findall(r"'([^']+)'",checks[0]['sqltext']))
        if values not in ({'admin','worker'},{'admin','worker','developer'}):
            raise ValueError('Unexpected role constraint; no change')
        with output.with_suffix('.before.json').open('x',encoding='utf-8') as f:
            json.dump(snapshot(store),f,ensure_ascii=False)
        if 'developer' not in values:
            with store.engine.begin() as c:
                c.exec_driver_sql('ALTER TABLE service_users DROP CHECK `'+checks[0]['name']+"`, ADD CONSTRAINT ck_service_users_role CHECK (role IN ('admin','worker','developer'))")
        password=secrets.token_urlsafe(24)
        with output.open('x',encoding='utf-8') as f:
            row=store.create_user('safemate_developer',password,'개발자','developer')
            json.dump({'accounts':[dict(row,password=password)]},f,ensure_ascii=False)
            f.flush();os.fsync(f.fileno())
        return {'created':True,'role':'developer','credentials_printed':False}
    finally:store.engine.dispose()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--private-config',required=True)
    p.add_argument('--output',required=True)
    a=p.parse_args()
    print(json.dumps(prepare(a.private_config,a.output)))
