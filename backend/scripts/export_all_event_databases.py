"""Capture configured MySQL DBs read-only and prepare pseudonymous event files."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateTable, CreateIndex

from app.kpi_funnel import aggregate
from scripts.provision_login_database import root_url
from scripts.rehearse_complete_mysql_restore import capture, hashes, pack, service_databases
from scripts.rehearse_business_restore import private_runtime


def actor(value):
    return hashlib.sha256(value.encode()).hexdigest()


def purpose(row, participant=False):
    codes = [str(row.get(k, '')).casefold() for k in ('flow_version', 'ui_version', 'flow_id')]
    if any(any(tag in value for tag in ('verification', 'synthetic', 'qa-')) for value in codes):
        return 'automatic_verification'
    return 'participant_account_unverified' if participant else 'unclassified'


def csv_file(path, fields, rows):
    with path.open('x', encoding='utf-8-sig', newline='') as target:
        writer = csv.DictWriter(target, fields, extrasaction='ignore')
        writer.writeheader()
        # Prevent spreadsheet formulas without changing the private JSON backup.
        for row in rows:
            writer.writerow({k: ("'" + str(v) if isinstance(v, str) and v.lstrip().startswith(('=', '+', '-', '@')) else v)
                             for k, v in row.items()})


def attempt_categories(events, users, participants):
    """Keep trial-account eligibility attached when attempts are handed off alone."""
    categories = {}
    for event in events:
        key = (actor(event['user_id']), event['attempt_id'])
        user = users.get(event['user_id'], {})
        category = purpose(event, user.get('username') in participants)
        categories.setdefault(key, set()).add(category)
    return {key: next(iter(values)) if len(values) == 1 else 'mixed_requires_review'
            for key, values in categories.items()}


def run(runtime, destination, root_env_file=None):
    runtime = private_runtime(runtime)
    destination = Path(destination).resolve()
    if destination.exists() or any((p / '.git').exists() for p in (destination, *destination.parents)):
        raise ValueError('Use a new private folder outside Git')
    destination.mkdir(parents=True, exist_ok=False)
    raw_dir, analysis = destination / 'raw', destination / 'analysis'
    raw_dir.mkdir(); analysis.mkdir()
    private = json.loads((runtime / 'private-config.json').read_text(encoding='utf-8-sig'))
    config = json.loads((runtime / 'store.json').read_text(encoding='utf-8-sig'))
    paths = json.loads((runtime / 'runtime-paths.json').read_text(encoding='utf-8-sig'))
    active_auth = make_url(private['auth_database_url']).database
    participants = set()
    participant_file = runtime / 'participant-accounts-20261119.json'
    if participant_file.is_file():
        participants = {a['username'] for a in json.loads(participant_file.read_text(encoding='utf-8-sig')).get('accounts', [])}
    admin = create_engine(root_url(private, config, root_env_file), hide_parameters=True)
    summary = {'completed': False, 'source_writes_requested': False, 'cross_database_atomic': False,
               'snapshot_started_utc': datetime.now(timezone.utc).isoformat(), 'databases': []}
    events_out, cohorts, attempts_out = [], Counter(), []
    try:
        with admin.connect() as c:
            existing = set(c.execute(text('SHOW DATABASES')).scalars())
        names = service_databases(config, private, paths, existing)
        for index, name in enumerate(names, 1):
            engine = create_engine(admin.url.set(database=name), hide_parameters=True)
            try:
                metadata, rows = capture(engine)
                schema = []
                for table in metadata.sorted_tables:
                    schema.append(str(CreateTable(table).compile(dialect=engine.dialect)))
                    schema.extend(str(CreateIndex(i).compile(dialect=engine.dialect)) for i in table.indexes)
                raw = {'database': name, 'schema': schema,
                    'rows': {table: [{k: pack(v) for k, v in row.items()} for row in records] for table, records in rows.items()},
                    'hashes': {table: hashes(records) for table, records in rows.items()}}
                raw_path = raw_dir / f'database-{index}.json'
                raw_path.write_text(json.dumps(raw, ensure_ascii=False), encoding='utf-8')
                users = {r['user_id']: r for r in rows.get('service_users', [])}
                contexts = {(r['user_id'], r['event_id']): r for r in rows.get('service_event_context', [])}
                events = rows.get('service_step_events', [])
                for event in events:
                    user = users.get(event['user_id'], {})
                    category = purpose(event, user.get('username') in participants)
                    context = contexts.get((event['user_id'], event['event_id']), {})
                    item = {k: v for k, v in event.items() if k not in ('user_id', 'payload_hash')}
                    item.update(database=name, active_auth_database=name == active_auth,
                        actor_key=actor(event['user_id']), role=user.get('role', 'unknown'), category=category,
                        page_id=context.get('page_id'), target=context.get('target'))
                    events_out.append(item)
                    cohorts[(name, name == active_auth, category, event['flow_id'], event['flow_version'], event['ui_version'])] += 1
                if events:
                    calculated = aggregate(events, rows.get('service_attempt_links', []))
                    categories = attempt_categories(events, users, participants)
                    for item in calculated['items']:
                        attempts_out.append({'database': name, 'active_auth_database': name == active_auth,
                            **item, 'category': categories[(item['actor_key'], item['attempt_id'])]})
                summary['databases'].append({'database': name, 'active_auth_database': name == active_auth,
                    'tables': {k: len(v) for k, v in rows.items()}, 'step_events': len(events),
                    'raw_backup': raw_path.name, 'raw_sha256': hashlib.sha256(raw_path.read_bytes()).hexdigest()})
            finally:
                engine.dispose()
        events_out.sort(key=lambda r: (r['database'], r['sequence']))
        cohort_rows = [dict(zip(('database', 'active_auth_database', 'category', 'flow_id', 'flow_version', 'ui_version', 'events'), (*k, v))) for k, v in sorted(cohorts.items())]
        (analysis / 'events.json').write_text(json.dumps(events_out, ensure_ascii=False), encoding='utf-8')
        (analysis / 'attempts.json').write_text(json.dumps(attempts_out, ensure_ascii=False), encoding='utf-8')
        csv_file(analysis / 'events.csv', ['database', 'active_auth_database', 'category', 'actor_key', 'role',
            'sequence', 'event_id', 'session_id', 'attempt_id', 'flow_id', 'flow_version', 'ui_version', 'step_id',
            'step_visit_id', 'event_index', 'event_type', 'occurred_at', 'received_at', 'elapsed_ms', 'active_ms',
            'wait_ms', 'outcome', 'error_code', 'request_id', 'page_id', 'target'], events_out)
        csv_file(analysis / 'cohorts.csv', ['database', 'active_auth_database', 'category', 'flow_id', 'flow_version', 'ui_version', 'events'], cohort_rows)
        (analysis / 'README.txt').write_text(
            '비공개 분석 전달본. 전체 서비스 DB를 DB별 일관된 읽기 스냅샷으로 추출. DB간 동일시각 원자성은 보장하지 않음.\n'
            'active_auth_database=true가 현재 로그인 서비스 DB. 다른 DB의 기록과 중복 합산 금지.\n'
            'automatic_verification은 자동 시험 성과 제외. participant_account_unverified는 시험 계정일 뿐 실제 참가·동의·시나리오 확인 아님. unclassified는 임의 실사용 기록으로 분류하지 말 것.\n'
            'attempts.json은 기존 서버 계산식을 같은 스냅샷에 적용한 관측값. 완료 이벤트≠저장·승인·품질 검증.\n'
            'attempts.json에도 category를 보존. mixed_requires_review는 한 시도에 분류가 섞인 경우이며 자동 검토 후 실사용 성과에 포함하지 말 것. 참가자 확인은 별도 필요.\n'
            '원시 시간 누적값을 행별 합산하지 않음. 단계/방문별 최종 누적값과 버전·흐름을 구분. CSV의 수식 접두 문자열에는 안전 인용문자가 추가됨.\n'
            'raw 폴더의 전체 DB 백업에는 계정·업무자료가 포함되므로 분석 전달/공개/Git 업로드 금지. 이 analysis 폴더도 가명정보라 공개 금지.\n', encoding='utf-8')
        summary.update(completed=True, step_events=len(events_out), attempts=len(attempts_out),
            cohort_count=len(cohort_rows), snapshot_finished_utc=datetime.now(timezone.utc).isoformat())
        (analysis / 'manifest.json').write_text(json.dumps({k: v for k, v in summary.items() if k != 'databases'}, indent=2), encoding='utf-8')
        (analysis / 'sha256.json').write_text(json.dumps({p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in analysis.iterdir() if p.is_file()}, indent=2), encoding='utf-8')
        return summary
    finally:
        (destination / 'private-manifest.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
        admin.dispose()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--root-env-file', type=Path)
    args = parser.parse_args(argv)
    try:
        result = run(args.runtime_dir, args.output, args.root_env_file)
    except Exception as exc:
        print(json.dumps({'completed': False, 'error_type': type(exc).__name__, 'private_details_redacted': True}))
        return 2
    print(json.dumps({'completed': True, 'databases': len(result['databases']), 'step_events': result['step_events'],
        'attempts': result['attempts'], 'source_writes_requested': False}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
