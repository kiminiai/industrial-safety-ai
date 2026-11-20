import copy
import hashlib
import json

import pytest

from scripts.audit_high_risk_coverage import audit, main


def document(ident='one', level='상', equipment='수동 운반 대차', sources=1):
    ids = [f'{ident}-{n}' for n in range(sources)]
    return {'document_id': ident, 'metadata': {'risk_level': level, 'work_step': equipment,
        'current_measure': None, 'additional_measure': 'synthetic proposal'},
        'source_count': sources, 'source_ids': ids,
        'source_records': [{'source_id': x, 'source_row': i+2} for i, x in enumerate(ids)]}


def test_historical_grade_and_source_rows_are_not_task_risk_or_relevance():
    docs = [document(sources=2), document('low', '하'), document('other', '상', '선반')]
    before = copy.deepcopy(docs)
    r = audit(docs, ['수동 운반 대차', '롤테이너'])
    assert docs == before
    assert r['source_record_count'] == 4 and r['historical_high_source_records'] == 3
    assert [x['eligible_document_count'] for x in r['equipment_coverage']] == [1, 0]
    assert r['equipment_coverage'][1]['zero_matches_means'].endswith('not_no_risk')
    assert not any(r[k] for k in ['ranker_called', 'model_called', 'relevance_or_safety_evaluated',
        'risk_grade_repredicted', 'production_api_changed', 'top5_comparison_performed'])


def test_matching_is_literal_like_proposal_not_silent_alias_or_normalized_grade():
    docs = [document(), document('space', ' 상'), document('alias', '상', '수동운반대차')]
    r = audit(docs, ['수동 운반 대차', '대차', '지게차'])
    assert [x['eligible_document_count'] for x in r['equipment_coverage']] == [1, 2, 0]
    assert r['historical_high_documents'] == 2


@pytest.mark.parametrize('change', ['duplicate', 'count', 'source', 'work_type', 'grade_type'])
def test_bad_source_references_fail_instead_of_silent_coverage_claim(change):
    docs = [document()]
    if change == 'duplicate': docs.append(copy.deepcopy(docs[0]))
    elif change == 'count': docs[0]['source_count'] = True
    elif change == 'source': docs[0]['source_records'][0]['source_id'] = 'different'
    elif change == 'work_type': docs[0]['metadata']['work_step'] = 1
    else: docs[0]['metadata']['risk_level'] = ['상']
    with pytest.raises(ValueError): audit(docs, ['대차'])


@pytest.mark.parametrize('names', [[], [''], ['  '], ['대차', '대차'], ['line\nbreak']])
def test_empty_or_ambiguous_equipment_input_rejected(names):
    with pytest.raises(ValueError): audit([document()], names)


def test_cli_hash_pins_corpus_preserves_source_and_refuses_output_overwrite(tmp_path, capsys):
    data = tmp_path/'private.jsonl'; data.write_text(json.dumps(document()), encoding='utf-8')
    raw = data.read_bytes(); digest = hashlib.sha256(raw).hexdigest()
    out = tmp_path/'output'
    args = ['--data', str(data), '--expected-sha256', digest, '--equipment', '대차', '--output', str(out)]
    assert main(args) == 0
    saved = (out/'coverage.json').read_bytes()
    assert json.loads((out/'sha256.json').read_text())['coverage.json'] == hashlib.sha256(saved).hexdigest()
    assert main(args) == 2
    assert (out/'coverage.json').read_bytes() == saved and data.read_bytes() == raw
    other = tmp_path/'rejected'
    args[3] = '0'*64; args[-1] = str(other)
    assert main(args) == 2 and not other.exists()
    assert 'private.jsonl' not in capsys.readouterr().out
