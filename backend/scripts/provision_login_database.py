"""Create a new dedicated login DB, preserving the existing access DB and business DB."""
import argparse,json,re,secrets
from datetime import datetime
from pathlib import Path
from sqlalchemy import create_engine,select
from sqlalchemy.engine import URL,make_url
from app.access_store import AccessStore,metadata
from app.access_backup import snapshot,restore_empty


def root_url(private,config,env_file=None):
    """Read an existing local admin secret without duplicating it in runtime config."""
    port=config.get('mysql_port',3307)
    if env_file is None:
        password=private.get('mysql_root')
    else:
        if not env_file.is_file() or env_file.stat().st_size>65536:
            raise ValueError('Use the existing bounded local MySQL environment file')
        values={}
        for line in env_file.read_text(encoding='utf-8-sig').splitlines():
            if not line.strip() or line.lstrip().startswith('#'):continue
            key,separator,value=line.partition('=')
            if separator:
                value=value.strip()
                if len(value)>=2 and value[0] in ('\"',"'") and value[-1]==value[0]:value=value[1:-1]
                if key.strip() in values:raise ValueError('Duplicate environment key')
                values[key.strip()]=value
        if values.get('MYSQL_HOST')!='127.0.0.1' or values.get('MYSQL_PORT')!=str(port):
            raise ValueError('Admin environment must match the existing local database endpoint')
        password=values.get('MYSQL_ROOT_PASSWORD')
    if not isinstance(password,str) or not password or '\x00' in password:
        raise ValueError('Existing local MySQL administrator credential is required')
    return URL.create('mysql+pymysql',username='root',password=password,host='127.0.0.1',
                      port=port,query={'charset':'utf8mb4'})


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--runtime-dir',required=True,type=Path)
    parser.add_argument('--database',required=True)
    parser.add_argument('--root-env-file',type=Path,help='Existing local MySQL .env; no credentials in command arguments')
    args=parser.parse_args()
    if not re.fullmatch(r'risk_login_[a-z0-9_]{1,40}',args.database):raise ValueError('Use a new risk_login_ database')
    runtime=args.runtime_dir.resolve(strict=True)
    if any((p/'.git').exists() for p in (runtime,*runtime.parents)):
        raise ValueError('Keep login credentials and backups outside Git')
    private_path=runtime/'private-config.json';paths_path=runtime/'runtime-paths.json'
    private=json.loads(private_path.read_text(encoding='utf-8-sig'));paths=json.loads(paths_path.read_text(encoding='utf-8-sig'))
    source_url=make_url(private['auth_database_url']);store_config=json.loads((runtime/'store.json').read_text(encoding='utf-8-sig'))
    if args.database in (source_url.database,store_config['mysql_database']):raise ValueError('Target must be separate')
    credentials_path=runtime/'login-accounts.json'
    if credentials_path.exists():raise ValueError('Private login account file already exists; no overwrite')
    source=AccessStore(source_url)
    root=create_engine(root_url(private,store_config,args.root_env_file))
    target=None
    try:
        backup=snapshot(source);stamp=datetime.now().strftime('%Y%m%d-%H%M%S')
        (runtime/f'before-login-db-{stamp}.json').write_text(json.dumps(backup,ensure_ascii=False),encoding='utf-8')
        if not re.fullmatch(r'[A-Za-z0-9_]+',source_url.username):raise ValueError('Unexpected account DB user')
        with root.begin() as c:
            hosts=c.exec_driver_sql('SELECT Host FROM mysql.user WHERE User=%s',(source_url.username,)).scalars().all()
            if not hosts:raise ValueError('Account DB user missing')
            if any(host not in ('localhost','127.0.0.1') for host in hosts):raise ValueError('Unexpected DB access host')
            c.exec_driver_sql('CREATE DATABASE `'+args.database+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin')
            for host in hosts:
                c.exec_driver_sql('GRANT ALL PRIVILEGES ON `'+args.database+'`.* TO %s@%s',(source_url.username,host))
        target=AccessStore(source_url.set(database=args.database));target.initialize()
        restored=restore_empty(target,backup)
        # Restoration revokes password sessions; Tailnet users retain their account IDs.
        accounts=[]
        for role in ('admin','worker'):
            username='safemate_'+role;password=secrets.token_urlsafe(24)
            user=target.create_user(username,password,'대표자·관리자' if role=='admin' else '실무자',role)
            accounts.append({**user,'password':password})
        after=snapshot(target)
        for name,rows in backup['tables'].items():
            expected=[dict(r,revoked=1) for r in rows] if name=='service_sessions' else rows
            actual=after['tables'][name]
            if name=='service_users':
                actual=[r for r in actual if r['user_id'] not in {a['user_id'] for a in accounts}]
            if actual!=expected:raise RuntimeError('Account migration differs')
        with credentials_path.open('x',encoding='utf-8') as f:
            json.dump({'database':args.database,'accounts':accounts},f,ensure_ascii=False,indent=2)
        (runtime/f'private-config-before-login-{stamp}.json').write_bytes(private_path.read_bytes())
        (runtime/f'runtime-paths-before-login-{stamp}.json').write_bytes(paths_path.read_bytes())
        private['auth_database_url']=source_url.set(database=args.database).render_as_string(hide_password=False)
        paths.update(password_login_enabled=True,password_login_required=False,access_enforced=True)
        for path,value in ((private_path,private),(paths_path,paths)):
            temp=path.with_suffix('.login-tmp');temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)
        print(json.dumps({'created':True,'database':args.database,'initial_roles':['admin','worker'],
            'existing_access_rows_preserved':True,'old_database_unchanged':True,'business_database_modified':False,
            'passwords_saved_privately':True,'password_sessions_revoked':True}))
    finally:
        source.engine.dispose();root.dispose()
        if target is not None:target.engine.dispose()


if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(json.dumps({'created':False,'error_type':type(exc).__name__,'private_details_redacted':True}));raise SystemExit(2)
