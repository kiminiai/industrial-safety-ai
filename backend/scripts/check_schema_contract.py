"""Inspect existing private MySQL schemas; export no business rows or secrets."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from app.access_store import AccessStore
from app.db import Database
from app.release import checkout_commit
from app.schema_contract import audit, render_markdown
from scripts.store import Settings


def write_report(folder, report):
    # Generate completely in memory first. Never overwrite earlier evidence.
    payload = json.dumps(report, ensure_ascii=False, indent=2)+'\n'
    markdown = render_markdown(report)
    folder.mkdir(parents=True, exist_ok=False)
    (folder/'schema-contract.json').write_text(payload, encoding='utf-8')
    (folder/'schema-contract.md').write_text(markdown, encoding='utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    business = access = None
    try:
        if args.output_dir.exists():
            raise ValueError('Output already exists.')
        cfg = Settings(args.runtime_dir/'store.json')
        private = json.loads((args.runtime_dir/'private-config.json').read_text(encoding='utf-8-sig'))
        business = Database(cfg.db_url)
        access = AccessStore(private['auth_database_url'])
        report = audit(business, access)
        report['inspected_at'] = datetime.now(timezone.utc).isoformat()
        report['backend_commit'] = checkout_commit(Path(__file__).resolve().parents[1])
        write_report(args.output_dir, report)
        print(json.dumps({'verified': True, 'database_writes_requested': False,
            'tables': {k: v['table_count'] for k, v in report['databases'].items()},
            'shape_sha256': report['shape_sha256'], 'versions': report['versions']}, ensure_ascii=False))
        return 0
    except Exception as exc:
        # Driver exceptions may contain addresses, SQL parameters or credentials.
        print(json.dumps({'verified': False, 'error_type': type(exc).__name__,
                          'database_writes_requested': False, 'details_redacted': True}))
        return 2
    finally:
        if access is not None: access.engine.dispose()
        if business is not None: business.close()


if __name__ == '__main__':
    raise SystemExit(main())
