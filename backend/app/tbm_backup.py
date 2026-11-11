"""Validate TBM extension snapshots before the existing atomic restore writes."""
from .tbm_repository import decode_snapshot
from .errors import DomainError


def verify_tbm_snapshot(tables):
    try:
        current = {r['tbm_id']: r for r in tables['tbm_preparations']}
        history = {(r['tbm_id'], r['version']): r for r in tables['tbm_preparation_revisions']}
        assessment_revisions = {(r['assessment_id'], r['version']): r for r in tables['assessment_revisions']}
        import json
        for key, row in history.items():
            data = decode_snapshot(row, tbm_id=key[0], version=key[1])
            if key[0] not in current:
                raise ValueError('TBM revision has no current document.')
            for ref in data['references']:
                if ref['kind'] == 'assessment_revision':
                    value = ref['data']
                    original = assessment_revisions.get((value['assessment_id'], value['version']))
                    if original is None or json.loads(original['snapshot_json']) != value:
                        raise ValueError('TBM assessment reference differs from the recorded revision.')
        for tbm_id, row in current.items():
            data = decode_snapshot(row, tbm_id=tbm_id, version=row['version'])
            if data['input']['site_id'] != row['site_id'] or data['input']['title'] != row['title'] or data['input']['work_date'] != row['work_date']:
                raise ValueError('TBM current metadata differs from snapshot.')
            versions = sorted(version for doc_id, version in history if doc_id == tbm_id)
            if len(versions) != row['version'] or any(v != index for index, v in enumerate(versions, 1)):
                raise ValueError('TBM revision history is incomplete.')
            latest = history[(tbm_id, row['version'])]
            if latest['snapshot_json'] != row['snapshot_json'] or latest['snapshot_sha256'] != row['snapshot_sha256']:
                raise ValueError('TBM current snapshot differs from latest revision.')
        for request in tables['tbm_preparation_requests']:
            if (request['tbm_id'], request['version']) not in history:
                raise ValueError('TBM request replay points to a missing revision.')
    except (DomainError, KeyError, TypeError, ValueError) as exc:
        raise ValueError('TBM backup failed consistency verification; no rows are written.') from exc
