"""Prepare pseudonymous worker accounts; credentials never appear in CLI output."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import secrets
from sqlalchemy import insert, select
from app.access_store import AccessStore, users, password_hash


def prepare(store, output, *, test_date, count=4, apply=False):
    if type(count) is not int or not 1 <= count <= 7:
        raise ValueError('Use one to seven test participants')
    day=date.fromisoformat(test_date)
    names=[f'safemate_test_{day:%y%m%d}_{i:02d}' for i in range(1,count+1)]
    output=Path(output).absolute()
    if output.is_symlink() or any(p.is_symlink() or (p/'.git').exists() for p in output.parents):
        raise ValueError('Keep credentials outside Git in an operator-owned directory')
    store.check_ready()
    if output.exists():
        raise ValueError('Private account file already exists; never overwrite passwords')
    with store.engine.connect() as c:
        if c.execute(select(users.c.user_id).where(users.c.username.in_(names))).first():
            raise ValueError('Test accounts already exist; no existing account is changed')
    if not apply:
        return {'applied':False,'count':count,'role':'worker','usernames':names,'credentials_printed':False}
    if not output.parent.is_dir():
        raise ValueError('Create the private destination directory before applying')
    from app.access_backup import snapshot
    backup=output.with_suffix('.before.json')
    with backup.open('x',encoding='utf-8') as f:
        json.dump(snapshot(store),f,ensure_ascii=False)
        f.flush();os.fsync(f.fileno())
    # Reserve the file first, then commit all account rows in one transaction.
    # On failure only this newly reserved credential file is removed; backup stays.
    with output.open('x',encoding='utf-8') as f:
        try:
            rows=[];private=[]
            for index,name in enumerate(names,1):
                password=secrets.token_urlsafe(24)
                row={'user_id':'usr_'+secrets.token_hex(16),'username':name,
                     'display_name':f'{day:%m/%d} 시험 {index:02d}',
                     'password_hash':password_hash(password),'role':'worker','active':1}
                rows.append(row)
                private.append({k:v for k,v in row.items() if k!='password_hash'}|{'password':password})
            with store.transaction() as c:
                c.execute(insert(users),rows)
                json.dump({'test_date':day.isoformat(),'accounts':private,
                           'notice':'Private participant credentials; do not post to Git or Discord.'},f,ensure_ascii=False)
                f.flush();os.fsync(f.fileno())
        except BaseException:
            f.close();output.unlink(missing_ok=True)
            raise
    return {'applied':True,'count':count,'role':'worker','usernames':names,
            'backup_created':True,'credentials_printed':False,'existing_accounts_changed':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--private-config',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--test-date',required=True)
    p.add_argument('--count',type=int,default=4)
    p.add_argument('--apply',action='store_true')
    a=p.parse_args();cfg=json.loads(a.private_config.read_text(encoding='utf-8-sig'))
    store=AccessStore(cfg['auth_database_url'])
    try: print(json.dumps(prepare(store,a.output,test_date=a.test_date,count=a.count,apply=a.apply)))
    finally:store.engine.dispose()


if __name__=='__main__':
    try:main()
    except Exception:print('{"applied":false,"private_details_redacted":true}');raise SystemExit(2)
