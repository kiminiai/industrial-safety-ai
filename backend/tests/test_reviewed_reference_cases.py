import copy
import hashlib
import json

import pytest

from app import reviewed_reference_cases as cases
from app.risk_candidate_api import RiskCandidateRequest, risk_candidates
from app.candidate_api import digest
from test_e5_candidates import bundle, provider


def raw(value):return json.dumps(value,ensure_ascii=False).encode()


@pytest.fixture
def files():
    csv='재해구분(제목),재해발생 개요(내용),재해발생 원인,재해예방 대책\r\n가상 사고,가상 개요,가상 원인,가상 권고\r\n'.encode('cp949')
    candidate={'source_case_id':'K01-0001','source_csv_physical_row':2,
        'source_title':'가상 사고','source_url':cases.SOURCE_URL,'review_status':'not_approved'}
    handoff={'schema_version':'safemate-kosha-candidates-0.1','status':'analysis_only_not_deployed',
        'all_records_unapproved':True,'items':[{'source_id':'SYN-1','risk_level_original':'상',
            'current_measure_original':None,'review_status':'not_approved',
            'auto_apply_to_current_measure':False,'auto_append_to_llm_context':False,
            'reference_candidates':[candidate]}]}
    h=raw(handoff)
    approvals={'contract_version':'reviewed-kosha-references-v1','handoff_sha256':cases.sha(h),
        'source_sha256':cases.sha(csv),'reviews':[]}
    return handoff,csv,approvals


def index(files):
    h,c,a=files
    return cases.ReviewedReferenceCases(raw(h),c,raw(a),expected_source_sha256=cases.sha(c))


def approve(a,decision='approved_for_reference'):
    a['reviews']=[{'source_id':'SYN-1','source_case_id':'K01-0001','decision':decision,
        'reviewer':'synthetic reviewer','reviewed_at':'2026-01-01T09:00:00+09:00',
        'applicability_note':'합성 시험 조건에 대한 인적 검토 기록'}]


def test_unapproved_preliminary_candidates_are_not_published(files):
    i=index(files)
    assert i.summary['candidate_pairs']==1 and i.summary['approved_pairs']==0
    assert i.for_sources(['SYN-1'])==[]


@pytest.mark.parametrize('decision',['approved_for_reference','rejected','deferred'])
def test_explicit_human_decision_is_required_and_only_matching_source_is_returned(files,decision):
    approve(files[2],decision)
    i=index(files)
    assert i.for_sources(['unknown'])==[]
    rows=i.for_sources(['SYN-1','SYN-1'])
    assert len(rows)==(1 if decision=='approved_for_reference' else 0)
    if rows:
        assert rows[0]['auto_apply'] is False and rows[0]['current_measures_verified'] is False
        assert rows[0]['auto_append_to_llm_context'] is False
        assert 'reviewer' not in rows[0]
        rows[0]['source_title']='tampered'
        assert i.for_sources(['SYN-1'])[0]['source_title']=='가상 사고'


@pytest.mark.parametrize('change',['hash','title','row','url','auto','duplicate','unknown_review','incomplete_review'])
def test_stale_forged_or_incomplete_linkage_is_rejected(files,change):
    h,c,a=files;candidate=h['items'][0]['reference_candidates'][0]
    if change=='hash':a['handoff_sha256']='0'*64
    elif change=='title':candidate['source_title']='different'
    elif change=='row':candidate['source_csv_physical_row']=3
    elif change=='url':candidate['source_url']='https://example.com/private'
    elif change=='auto':h['items'][0]['auto_apply_to_current_measure']=True
    elif change=='duplicate':h['items'][0]['reference_candidates'].append(copy.deepcopy(candidate))
    else:
        approve(a)
        if change=='unknown_review':a['reviews'][0]['source_id']='unknown'
        else:a['reviews'][0]['reviewer']=''
    if change!='hash':a['handoff_sha256']=cases.sha(raw(h))
    with pytest.raises(ValueError):index(files)


def test_original_csv_hash_and_duplicate_json_keys_are_enforced(files):
    h,c,a=files
    with pytest.raises(ValueError):cases.ReviewedReferenceCases(raw(h),c+b'changed',raw(a))
    with pytest.raises(ValueError):cases.parse_json(b'{"reviews":[],"reviews":[]}')


def test_optional_api_keeps_default_response_snapshot_top5_and_measures(bundle,files,monkeypatch):
    repo,_,_=bundle;search=provider(bundle)
    base=risk_candidates(repo,search,RiskCandidateRequest(query='가상'))
    approve(files[2]);approved=index(files)
    monkeypatch.setattr(cases,'from_environment',lambda:approved)
    output=risk_candidates(repo,search,RiskCandidateRequest(query='가상',include_external_reference_cases=True))
    assert len(output['items'][0]['external_reference_cases'])==1 # supporting SYN-1, not just representative SYN-0
    assert output['items'][1]['external_reference_cases']==[]
    assert output['snapshot_id']!=base['snapshot_id']
    stripped=copy.deepcopy(output)
    stripped.pop('external_reference_case_review')
    for item in stripped['items']:item.pop('external_reference_cases')
    stripped.pop('snapshot_id')
    assert digest(stripped)==base['snapshot_id']
    assert risk_candidates(repo,search,RiskCandidateRequest(query='가상'))==base


def test_bad_optional_reference_configuration_does_not_block_search(bundle,monkeypatch):
    repo,_,_=bundle;search=provider(bundle)
    def invalid():raise ValueError('private-path or secret must never be exposed')
    monkeypatch.setattr(cases,'from_environment',invalid)
    output=risk_candidates(repo,search,RiskCandidateRequest(query='가상',include_external_reference_cases=True))
    assert len(output['items'])==5
    assert all(item['external_reference_cases']==[] for item in output['items'])
    assert output['external_reference_case_review']['status']=='unavailable'
    assert 'private-path' not in json.dumps(output)


def test_environment_is_opt_in_and_partial_configuration_fails_closed(monkeypatch):
    for name in ('SAFEMATE_KOSHA_CANDIDATES','SAFEMATE_KOSHA_SOURCE_CSV','SAFEMATE_KOSHA_REVIEWS'):
        monkeypatch.delenv(name,raising=False)
    assert cases.from_environment() is None
    monkeypatch.setenv('SAFEMATE_KOSHA_CANDIDATES','not-read')
    with pytest.raises(ValueError):cases.from_environment()


def test_http_optional_field_obeys_existing_auth_and_unapproved_data_stays_empty(bundle,files,monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from conftest import KEY
    repo,_,_=bundle
    files[0]['items'][0]['review_status']='pending_human_review'
    files[2]['handoff_sha256']=cases.sha(raw(files[0]))
    unapproved=index(files)
    monkeypatch.setattr(cases,'from_environment',lambda:unapproved)
    with TestClient(create_app(database=repo.db,api_key=KEY,search_provider=provider(bundle))) as client:
        payload={'query':'가상','include_external_reference_cases':True}
        assert client.post('/api/v1/search/risk-candidates',json=payload).status_code==401
        response=client.post('/api/v1/search/risk-candidates',headers={'X-Project-Key':KEY},json=payload)
        assert response.status_code==200
        assert response.headers['cache-control']=='no-store'
        assert len(response.json()['items'])==5
        assert all(i['external_reference_cases']==[] for i in response.json()['items'])
        assert response.json()['external_reference_case_review']['approved_pairs']==0
