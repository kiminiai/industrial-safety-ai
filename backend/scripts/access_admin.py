"""Local operator setup only; never accepts passwords in command-line arguments."""
import argparse
import getpass
import json
from pathlib import Path
from sqlalchemy import select,func
from app.access_store import AccessStore,users,metadata


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['init','check','bootstrap-admin','backup'])
    parser.add_argument('--private-config',required=True,type=Path)
    parser.add_argument('--username')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    config=json.loads(args.private_config.read_text(encoding='utf-8-sig'))
    store=AccessStore(config['auth_database_url'])
    try:
        if args.command=='init':store.initialize()
        else:store.check_ready()
        if args.command=='bootstrap-admin':
            with store.engine.connect() as c:
                if c.execute(select(func.count()).select_from(users).where(users.c.role=='admin',users.c.active==1)).scalar():
                    raise ValueError('An active administrator already exists; use its authenticated user API')
            password=getpass.getpass('New application administrator password: ')
            if password!=getpass.getpass('Repeat password: '):raise ValueError('Password confirmation differs')
            store.create_user(args.username,password,'서비스 관리자','admin')
        elif args.command=='backup':
            path=args.output.resolve()
            if any((p/'.git').exists() for p in (path.parent,*path.parents)):
                raise ValueError('Keep account backups outside Git')
            with store.engine.connect() as c:
                snapshot={table.name:[dict(row) for row in c.execute(select(table)).mappings()] for table in metadata.sorted_tables}
            with path.open('x',encoding='utf-8') as f:json.dump({'format':'service-access-v1','tables':snapshot},f,ensure_ascii=False)
        print(json.dumps({'completed':True,'command':args.command,'credentials_printed':False}))
    finally:store.engine.dispose()


if __name__=='__main__':
    try:main()
    except Exception:print('{"completed":false,"private_details_redacted":true}');raise SystemExit(2)
