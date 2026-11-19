import csv
from scripts.export_all_event_databases import actor, csv_file, purpose


def test_only_explicit_synthetic_markers_exclude_verification():
    assert purpose({'flow_version': 'assessment-v3-verification'}, True) == 'automatic_verification'
    assert purpose({'ui_version': 'synthetic-test'}) == 'automatic_verification'
    assert purpose({'flow_version': 'assessment-v3-main'}, True) == 'participant_account_unverified'
    assert purpose({'flow_version': 'assessment-v3-main'}) == 'unclassified'


def test_actor_hash_matches_server_convention():
    import hashlib
    assert actor('synthetic-user') == hashlib.sha256(b'synthetic-user').hexdigest()


def test_csv_formula_quoting_does_not_mutate_source(tmp_path):
    row = {'value': '=synthetic()', 'number': 3}
    target = tmp_path / 'events.csv'
    csv_file(target, ['value', 'number'], [row])
    with target.open(encoding='utf-8-sig') as source:
        saved = list(csv.DictReader(source))[0]
    assert saved == {'value': "'=synthetic()", 'number': '3'}
    assert row == {'value': '=synthetic()', 'number': 3}


def test_attempt_categories_keep_users_and_trial_eligibility_separate():
    from scripts.export_all_event_databases import attempt_categories
    users = {'u1': {'username': 'private-trial-login'}, 'u2': {'username': 'other'}}
    events = [
        {'user_id': 'u1', 'attempt_id': 'same', 'flow_version': 'assessment-v3-main'},
        {'user_id': 'u2', 'attempt_id': 'same', 'flow_version': 'assessment-v3-main'},
        {'user_id': 'u1', 'attempt_id': 'auto', 'ui_version': 'verification'},
    ]
    result = attempt_categories(events, users, {'private-trial-login'})
    assert result == {
        (actor('u1'), 'same'): 'participant_account_unverified',
        (actor('u2'), 'same'): 'unclassified',
        (actor('u1'), 'auto'): 'automatic_verification',
    }
    assert 'private-trial-login' not in str(result)


def test_attempt_mixed_measurements_require_review_regardless_of_order():
    from scripts.export_all_event_databases import attempt_categories
    events = [
        {'user_id': 'u', 'attempt_id': 'a', 'ui_version': 'verification'},
        {'user_id': 'u', 'attempt_id': 'a', 'ui_version': 'release'},
    ]
    for ordered in (events, list(reversed(events))):
        assert attempt_categories(ordered, {}, set()) == {
            (actor('u'), 'a'): 'mixed_requires_review'}
