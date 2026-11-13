import json
import pytest
from scripts.local_model_protocol import normalize_content

def result():
    return {'candidates':[{'hazard':'시험 위험','suggested_current_measures':None,
            'proposed_reduction_measures':['시험 제안'],'citation_chunk_ids':['chk_selected']}]}

@pytest.mark.parametrize('fenced',[False,True])
def test_real_json_envelope_preserves_candidate_content(fenced):
    text=json.dumps(result(),ensure_ascii=False)
    if fenced:text='```json\n'+text+'\n```'
    assert json.loads(normalize_content(text,{'chk_selected'}))==result()

@pytest.mark.parametrize('text',['설명\n```json\n{}\n```','```json\n{}\n```\n설명','{"candidates":[','{"candidates":[],"approved":true}', '{"candidates":[{"hazard":"bad\ttext"}]}'])
def test_no_prose_fragment_control_or_extra_field_repair(text):
    with pytest.raises(ValueError):normalize_content(text,{'chk_selected'})

def test_no_citation_replacement():
    with pytest.raises(ValueError):normalize_content(json.dumps(result()),{'chk_other'})


def test_missing_proposals_are_not_silently_converted_to_an_empty_list():
    value=result();del value['candidates'][0]['proposed_reduction_measures']
    with pytest.raises(ValueError,match='explicitly'):normalize_content(json.dumps(value),{'chk_selected'})


def test_explicit_no_proposal_remains_empty_without_invention():
    value=result();value['candidates'][0]['proposed_reduction_measures']=[]
    assert json.loads(normalize_content(json.dumps(value),{'chk_selected'}))==value
