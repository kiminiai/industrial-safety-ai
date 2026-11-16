"""Restore rehearsal boundaries and real repository/export round trips (synthetic data)."""
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app import field_observations, tbm_schema
from app.db import Database
from app.migration import backup_snapshot
from app.models import SiteInput, AssessmentInput
from app.repository import Repository
from app.tbm_education import build_content
from app.tbm_models import PreparationInput, PreparationUpdate
from app.tbm_repository import TBMRepository
from scripts import rehearse_business_restore as rehearsal
from scripts.team_ops import write_backup, load_verified_backup


@pytest.mark.parametrize('name',['risk_app','risk_login_current','risk_test_a','risk_restore_',
                                'risk_restore_'+'a'*41,'risk_restore_x;DROP','risk_restore_ABC'])
def test_only_new_rehearsal_names_are_accepted(name):
    with pytest.raises(ValueError):
        rehearsal.validate_target(name, ['risk_app','risk_login_current'])


def test_active_db_cannot_be_used_even_when_named_like_a_rehearsal():
    with pytest.raises(ValueError):
        rehearsal.validate_target('risk_restore_live', ['RISK_RESTORE_LIVE'])
    rehearsal.validate_target('risk_restore_new', ['risk_app'])


def test_existing_target_is_rejected_without_ddl():
    engine = MagicMock()
    conn = engine.connect.return_value.__enter__.return_value
    conn.execute.return_value.first.return_value = ('risk_restore_old',)
    with pytest.raises(rehearsal.ExistingTarget, match='Existing database'):
        rehearsal.require_new_database(engine, 'risk_restore_old')
    conn.exec_driver_sql.assert_not_called()
    assert conn.execute.call_args.args[1] == {'name':'risk_restore_old'}


def test_repository_cannot_be_private_runtime(tmp_path):
    repo = tmp_path/'repo'; repo.mkdir(); (repo/'.git').write_text('gitdir: somewhere')
    child = repo/'runtime'; child.mkdir()
    with pytest.raises(ValueError):
        rehearsal.private_runtime(child)


@pytest.mark.parametrize('extensions',['none','tbm','observations','both'])
def test_restore_formats_do_not_claim_nonexistent_export_samples(client, tmp_path, extensions):
    source = client.app.state.repository.db
    if extensions in ('tbm','both'): tbm_schema.initialize(source)
    if extensions in ('observations','both'): field_observations.initialize(source)
    original = backup_snapshot(source)
    target = Database.for_test(tmp_path/'restored.sqlite')
    output = tmp_path/'exports'; output.mkdir()
    try:
        result = rehearsal.verify_restored_data(target, original, output)
        assert result['all_table_hashes_match'] and result['identical_restore_is_noop']
        assert result['assessment_exports'] == result['tbm_exports'] == []
        assert result['site_retry'] == 'no_sample'
        assert backup_snapshot(target)['hashes'] == original['hashes']
        assert backup_snapshot(source) == original
    finally:
        target.close()


def test_restored_assessment_tbm_and_site_retries_keep_original_content(client, tmp_path):
    source = client.app.state.repository.db
    tbm_schema.initialize(source); field_observations.initialize(source)
    repo = Repository(source)
    site = repo.create_site(SiteInput(name='합성 복원 현장'), 'restore-site-0001')
    doc = repo.save(AssessmentInput(site_id=site['site_id'], title='합성 복원 평가', document_state='saved',
        tasks=[{'name':'합성 작업','risk_items':[{'hazard':'합성 위험','current_measures':'시험 조치'}]}]), 'restore-assessment-001')
    tbm = TBMRepository(source)
    first = tbm.save(PreparationInput(site_id=site['site_id'], title='합성 복원 TBM', work_text='합성 작업 설명',
        work_date='2026-11-17', assessment_reference={'assessment_id':doc['assessment_id'],'version':doc['version']}), 'restore-tbm-001')
    tbm.save(PreparationUpdate(**first['input'], expected_version=first['version'],
        education=build_content(first)), 'restore-education-001', first['tbm_id'])
    private = tmp_path/'private'; private.mkdir()
    backup_file = Path(write_backup(source, private/'store.json')['backup_file'])
    original, verification = load_verified_backup(backup_file)
    assert verification['verified'] and not verification['restore_tested']
    before = backup_snapshot(source)
    target = Database.for_test(tmp_path/'restored.sqlite')
    output = tmp_path/'exports'; output.mkdir()
    try:
        result = rehearsal.verify_restored_data(target, original, output)
        assert result['site_retry'] == 'verified'
        assert len(result['assessment_exports']) == len(result['tbm_exports']) == 1
        assert result['tbm_exports'][0]['version'] == 2 and result['tbm_exports'][0]['pages'] > 0
        assert (output/'assessment-1.xlsx').is_file() and (output/'tbm-1.pptx').is_file()
        assert backup_snapshot(source) == before
        assert backup_snapshot(target)['hashes'] == before['hashes']
    finally:
        target.close()


def test_bad_backup_does_not_initialize_or_write_target(client, tmp_path):
    backup = backup_snapshot(client.app.state.repository.db)
    backup['tables']['sites'].append({'site_id':'invalid'})
    target = MagicMock()
    with pytest.raises(ValueError):
        rehearsal.verify_restored_data(target, backup, tmp_path)
    target.initialize.assert_not_called()


def test_cli_redacts_credentials_and_private_rows(monkeypatch, capsys):
    def fail(args):
        raise RuntimeError('synthetic-password-and-private-business-content')
    monkeypatch.setattr(rehearsal, 'run', fail)
    assert rehearsal.main(['--runtime-dir','private','--database','risk_restore_new']) == 2
    output = capsys.readouterr().out
    assert 'synthetic-password' not in output and 'private-business-content' not in output
    assert json.loads(output)['completed'] is False
