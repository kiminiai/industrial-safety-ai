"""Read-only contract inspection of the separately deployed TBM MySQL schema."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL

from app.standalone_tbm_contract import audit


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir',required=True,type=Path)
    parser.add_argument('--output-dir',required=True,type=Path)
    parser.add_argument('--database-name',required=True)
    parser.add_argument('--mysql-user',required=True)
    parser.add_argument('--mysql-port',required=True,type=int)
    args=parser.parse_args(argv)
    engine=None
    try:
        if args.output_dir.exists():raise ValueError('Output exists')
        startup=json.loads((args.runtime_dir/'team-continuity-1119/startup.json').read_text(encoding='utf-8-sig'))
        private=json.loads(Path(startup['private_config']).read_text(encoding='utf-8-sig'))
        source=(Path(startup['tbm'])/'backend/tbm_reference_mvp/service.py').read_text(encoding='utf-8')
        url=URL.create('mysql+pymysql',username=args.mysql_user,password=private['mysql_password'],
            host='127.0.0.1',port=args.mysql_port,database=args.database_name,query={'charset':'utf8mb4'})
        engine=create_engine(url,hide_parameters=True)
        observed=[]
        def capture(conn,cursor,statement,*unused):observed.append(statement)
        with engine.connect() as connection:
            event.listen(connection,'before_cursor_execute',capture)
            connection.exec_driver_sql('START TRANSACTION READ ONLY')
            try:report=audit(connection,source)
            finally:connection.rollback()
        # Fail before exporting evidence if any unexpected command was requested.
        import re
        if any(not re.match(r'\s*(?:SELECT|SHOW|DESCRIBE|START TRANSACTION READ ONLY)\b',s,re.I) for s in observed):
            raise RuntimeError('Unexpected inspection SQL')
        if any(re.search(r'\bFROM\s+[`"]?tbm_mvp_',s,re.I) for s in observed):
            raise RuntimeError('Business row query requested')
        report['inspected_at']=datetime.now(timezone.utc).isoformat()
        report['mysql_read_only_transaction']=True
        args.output_dir.mkdir(parents=True,exist_ok=False)
        (args.output_dir/'standalone-tbm-contract.json').write_text(
            json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:report[k] for k in ('verified','table_count','observed_shape_sha256',
            'database_writes_requested','business_rows_read','mysql_read_only_transaction')}))
        return 0
    except Exception as exc:
        print(json.dumps({'verified':False,'error_type':type(exc).__name__,'details_redacted':True}))
        return 2
    finally:
        if engine is not None:engine.dispose()


if __name__=='__main__':raise SystemExit(main())
