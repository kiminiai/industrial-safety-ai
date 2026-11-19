import hashlib
import json
import pytest
from scripts.annotate_attempt_handoff import annotate, run


def test_saved_resolution_requires_exact_database_and_immutable_version():
    from scripts.annotate_attempt_handoff import reconcile_saved_results
    attempt = {'status': 'completed', 'result_links': [{'assessment_id': 'doc', 'assessment_version': 1}]}
    revisions = [dict(database='business', table='assessment_revisions', assessment_id='doc', version='1', document_state='draft'),
                 dict(database='business', table='assessment_revisions', assessment_id='doc', version='2', document_state='saved'),
                 dict(database='other', table='assessment_revisions', assessment_id='doc', version='1', document_state='saved')]
    result = reconcile_saved_results([attempt], revisions, 'business')[0]
    assert result['saved_result_status'] == 'draft'
    assert attempt['status'] == result['status'] == 'completed'
    assert 'saved_result_status' not in attempt
    assert reconcile_saved_results([attempt], revisions, 'absent')[0]['saved_result_status'] == 'requires_review'
    assert reconcile_saved_results([attempt], revisions + [revisions[0]], 'business')[0]['verified_result_links'][0]['snapshot_state'] == 'ambiguous'


def test_missing_completion_event_does_not_hide_saved_version():
    from scripts.annotate_attempt_handoff import reconcile_saved_results
    attempt = {'status': 'open_or_unknown', 'result_links': [{'assessment_id': 'doc', 'assessment_version': 1}]}
    revisions = [dict(database='business', table='assessment_revisions', assessment_id='doc', version='1', document_state='saved')]
    result = reconcile_saved_results([attempt], revisions, 'business')[0]
    assert result['saved_result_status'] == 'saved'
    assert result['status'] == 'open_or_unknown'


def event(db='a', category='unclassified'):
    return dict(database=db, actor_key='hashed', attempt_id='same', category=category)


def test_database_boundaries_and_mixed_categories():
    attempts = [dict(database=db, actor_key='hashed', attempt_id='same') for db in ('a', 'b')]
    events = [event(), event(category='automatic_verification'), event('b', 'participant_account_unverified')]
    result = annotate(events, attempts)
    assert [r['category'] for r in result] == ['mixed_requires_review', 'participant_account_unverified']
    assert 'category' not in attempts[0]


@pytest.mark.parametrize('attempts', [[], [event(), event()], [event('missing')]])
def test_incomplete_or_duplicate_attempts_are_rejected(attempts):
    with pytest.raises(ValueError):
        annotate([event()], attempts)


def test_snapshot_hash_verified_and_originals_preserved(tmp_path):
    source = tmp_path / 'source'; source.mkdir()
    for name, data in [('events.json', [event()]), ('attempts.json', [dict(database='a', actor_key='hashed', attempt_id='same')])]:
        (source / name).write_text(json.dumps(data))
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.iterdir()}
    (source / 'sha256.json').write_text(json.dumps(hashes))
    output = tmp_path / 'output'
    assert run(source, output) == 1
    assert json.loads((output / 'attempts.json').read_text())[0]['category'] == 'unclassified'
    assert all(hashlib.sha256((source / name).read_bytes()).hexdigest() == digest for name, digest in hashes.items())
    with pytest.raises(ValueError):
        run(source, output)
    (source / 'events.json').write_text('[]')
    with pytest.raises(ValueError):
        run(source, tmp_path / 'invalid')
    assert not (tmp_path / 'invalid').exists()
