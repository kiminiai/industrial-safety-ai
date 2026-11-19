"""Add cohort labels to an existing private snapshot without reading live DBs."""
import argparse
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


def run(source, output):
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
    output.mkdir(parents=True, exist_ok=False)
    (output / 'attempts.json').write_text(json.dumps(attempts, ensure_ascii=False), encoding='utf-8')
    fields = ['database', 'active_auth_database', 'actor_key', 'attempt_id',
              'flow_id', 'flow_version', 'ui_version', 'status', 'category']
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
    args = parser.parse_args()
    try:
        print(json.dumps({'attempts': run(args.source, args.output), 'live_database_access': False}))
    except Exception as exc:
        print(json.dumps({'error_type': type(exc).__name__, 'completed': False}))
        raise SystemExit(2)
