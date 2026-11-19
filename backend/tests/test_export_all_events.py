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
