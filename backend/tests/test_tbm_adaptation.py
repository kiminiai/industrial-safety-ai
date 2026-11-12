from copy import deepcopy
import json

import pytest
from app.errors import DomainError
from app.tbm_adaptation import render_sections
from app.tbm_education import build_content
from app.tbm_format_examples import matched_examples
from scripts.local_model_protocol import generation_context, normalize_format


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
