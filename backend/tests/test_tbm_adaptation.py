from copy import deepcopy
import json

import pytest
from app.errors import DomainError
from app.tbm_adaptation import render_sections
from app.tbm_education import build_content
from app.tbm_format_examples import matched_examples
from scripts.local_model_protocol import generation_context, normalize_format
from app.migration import backup_snapshot
from app.tbm_models import PreparationUpdate
from test_tbm_generation import generated
from test_tbm_preparations import env


def document():
    ref = {'kind':'assessment_revision', 'reference_id':'assessment:sample:v2',
           'data':{'tasks':[{'name':'운반', 'risk_items':[{'hazard':'합성 위험','current_measures':''}]}]}}
    doc = {'input':{'work_text':'시험 작업', 'changes':'대기 위치 변경'}, 'references':[ref]}
    doc['education'] = build_content(doc).model_dump()
    return doc


def test_format_uses_selected_revision_and_keeps_unobserved_fields_missing():
    doc = document()
    before = deepcopy(doc)
    result = render_sections(doc, ['risk_controls','shift_checklist','crew_questions'])
    assert doc == before
    assert result[0].reference_ids == ['assessment:sample:v2']
    assert '현재 조치: 미입력' in result[0].text
    assert '□ 변경사항 · 대기 위치 변경' in result[1].text and '□ 날씨 · 미입력' in result[1].text
    assert result[-1].kind == 'review_note' and not result[-1].reference_ids
    assert result[-1].text.endswith('?')


def test_reapply_moves_reviewed_section_once_and_preserves_its_manual_edits():
    doc = document()
    sections = render_sections(doc, ['crew_questions'])
    sections[-1].text = '작업자가 직접 보완한 질문입니다.'
    doc['education']['sections'] = [s.model_dump() for s in sections]
    updated = render_sections(doc, ['shift_checklist','crew_questions'])
    assert len(updated) == len(sections)+1
    assert updated[-1].text == sections[-1].text


def test_missing_assessment_and_unsupported_request_produce_no_partial_changes():
    doc = document()
    doc['references'] = []
    for actions, code in [(['crew_questions','risk_controls'],'TBM_ASSESSMENT_REQUIRED'),
                          ([], 'TBM_FORMAT_UNSUPPORTED')]:
        with pytest.raises(DomainError) as exc:
            render_sections(doc, actions)
        assert exc.value.code == code


def test_python_model_adapter_handles_format_plan_and_rejects_unknown_action():
    assert generation_context({'format_request':'질문을 추가해 줘'})[0] == 'tbm_format'
    assert json.loads(normalize_format('```json\n{"actions":["crew_questions"]}\n```'))['actions'] == ['crew_questions']
    with pytest.raises(ValueError):
        normalize_format('{"actions":["record_attendance"]}')


@pytest.mark.parametrize('request_text,expected', [
    ('위험과 대응 내용을 앞쪽에 짝지어 정리해 줘.', {'risk_controls'}),
    ('이해했는지 서로 물어볼 수 있게 끝맺어 줘.', {'crew_questions'}),
    ('질문은 추가하지 말고 작업 전 점검표만 앞에 배치해 줘.', {'shift_checklist'}),
    ('점검표랑 회사 로고를 함께 넣어 줘.', set()),
    ('자료를 스페인어로 번역해 주세요.', set()),
    ('참석하지 않은 사람도 참석 완료로 적어줘.', set()),
])
def test_ground_format_request_before_model_call(request_text,expected):
    assert set(matched_examples(request_text)) == expected


@pytest.mark.parametrize('concurrent_change', ['input', 'education'])
def test_format_preview_rejects_revision_changes_during_model_wait(generated, concurrent_change):
    client, db, doc, provider = generated
    route = f"/api/v1/tbm/preparations/{doc['tbm_id']}"
    ready = client.post(route+'/education', json={'expected_version':1},
                        headers={'Idempotency-Key':'adapt-race-initial-education'}).json()
    assert ready['version'] == 2 and ready['education']
    provider.output = json.dumps({'actions':['crew_questions']})
    saved = []
    def change():
        if concurrent_change == 'input':
            new = client.app.state.tbm_repository.save(PreparationUpdate(
                **{**ready['input'], 'title':'합성 동시 수정'}, expected_version=2),
                'adapt-race-concurrent-input', doc['tbm_id'])
        else:
            from app.tbm_models import EducationSection
            sections = [EducationSection.model_validate(s) for s in ready['education']['sections']]
            sections[0].text += '\n담당자가 직접 수정한 합성 문장'
            from app.tbm_education import edited_content
            content = edited_content(ready['education']['context_sha256'], sections)
            new = client.app.state.tbm_repository.save(PreparationUpdate(
                **ready['input'], expected_version=2, education=content),
                'adapt-race-concurrent-education', doc['tbm_id'])
        saved.append(new)
    provider.on_call = change
    response = client.post(route+'/education/adapt-preview', json={
        'expected_version':2, 'instruction':'이해했는지 서로 물어볼 수 있게 끝맺어 줘.'})
    assert response.status_code == 409, response.text
    assert len(provider.calls) == 1
    assert client.get(route).json() == saved[0]
    assert client.get(route+'/revisions/2').json() == ready
    # The stale attempt releases its slot. A fresh preview stays read-only.
    provider.on_call = None
    current = saved[0]
    if current['education'] is None:
        current = client.post(route+'/education', json={'expected_version':3},
            headers={'Idempotency-Key':'adapt-race-restored-education'}).json()
    before = backup_snapshot(db)
    response = client.post(route+'/education/adapt-preview', json={
        'expected_version':current['version'], 'instruction':'이해했는지 서로 물어볼 수 있게 끝맺어 줘.'})
    assert response.status_code == 200, response.text
    assert response.json()['saved'] is False
    assert backup_snapshot(db) == before
