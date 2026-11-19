"""Add cohort labels to an existing private snapshot without reading live DBs."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

from scripts.export_all_event_databases import csv_file


def annotate(events, attempts):
    categories = {}
    allowed = {'automatic_verification', 'participant_account_unverified', 'unclassified'}
    for event in events:
        key = tuple(event[k] for k in ('database', 'actor_key', 'attempt_id'))
        if event.get('category') not in allowed:
            raise ValueError('Unknown event category')
        categories.setdefault(key, set()).add(event['category'])
    output = []
    seen = set()
    for attempt in attempts:
        key = tuple(attempt[k] for k in ('database', 'actor_key', 'attempt_id'))
        if key in seen or key not in categories:
            raise ValueError('Duplicate attempt or missing source events')
        seen.add(key)
        values = categories[key]
        category = next(iter(values)) if len(values) == 1 else 'mixed_requires_review'
        output.append({**attempt, 'category': category})
    if seen != set(categories):
        raise ValueError('Incomplete attempt snapshot')
    return output


def reconcile_saved_results(attempts, revisions, assessment_database):
    """Resolve exact immutable versions only in the explicitly selected business DB."""
    index = {}
    for row in revisions:
        if row['database'] == assessment_database and row['table'] == 'assessment_revisions':
            index.setdefault((row['assessment_id'], str(row['version'])), []).append(row)
    output = []
    for attempt in attempts:
        results = []
        for link in attempt.get('result_links', []):
            matches = index.get((link['assessment_id'], str(link['assessment_version'])), [])
            state = ('missing' if not matches else 'ambiguous' if len(matches) > 1
                     else matches[0]['document_state'])
            results.append({**link, 'snapshot_state': state})
        states = {r['snapshot_state'] for r in results}
        status = ('unlinked' if not results else 'saved' if states == {'saved'}
                  else 'draft' if states == {'draft'} else 'requires_review')
        output.append({**attempt, 'saved_result_status': status, 'verified_result_links': results,
                       'assessment_database': assessment_database})
    return output


def run(source, output, assessment_database=None):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists() or any((p / '.git').exists() for p in (output, *output.parents)):
        raise ValueError('Use a new private output folder outside Git')
    expected = json.loads((source / 'sha256.json').read_text(encoding='utf-8-sig'))
    data, digests = {}, {}
    for name in ('events.json', 'attempts.json'):
        raw = (source / name).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if expected.get(name) != digest:
            raise ValueError('Source snapshot hash mismatch')
        digests[name] = digest
        data[name] = json.loads(raw.decode('utf-8-sig'))
    attempts = annotate(data['events.json'], data['attempts.json'])
    if assessment_database is not None:
        raw = (source / 'document_revisions.csv').read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if expected.get('document_revisions.csv') != digest:
            raise ValueError('Revision snapshot hash mismatch')
        digests['document_revisions.csv'] = digest
        revisions = list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
        if not any(r['database'] == assessment_database and r['table'] == 'assessment_revisions' for r in revisions):
            raise ValueError('Selected business database not present in snapshot')
        attempts = reconcile_saved_results(attempts, revisions, assessment_database)
    output.mkdir(parents=True, exist_ok=False)
    (output / 'attempts.json').write_text(json.dumps(attempts, ensure_ascii=False), encoding='utf-8')
    fields = ['database', 'active_auth_database', 'actor_key', 'attempt_id',
              'flow_id', 'flow_version', 'ui_version', 'status', 'category', 'saved_result_status']
    csv_file(output / 'attempt-categories.csv', fields, attempts)
    manifest = {'source_sha256': digests, 'attempts': len(attempts), 'live_database_access': False,
                'participant_eligibility_confirmed': False,
                'outputs': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir()}}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return len(attempts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--assessment-database', help='Explicit business database from the snapshot runtime configuration')
    args = parser.parse_args()
    try:
        print(json.dumps({'attempts': run(args.source, args.output, args.assessment_database), 'live_database_access': False}))
    except Exception as exc:
        print(json.dumps({'error_type': type(exc).__name__, 'completed': False}))
        raise SystemExit(2)
