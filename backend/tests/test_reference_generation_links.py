import asyncio
import pytest

from app import reviewed_reference_cases as cases
from app.models import DraftRequest
from app.generation import DraftService
from app.public_corpus import PublicHandoff, ingest_public
from app.public_sources import stage_public_source
from app.risk_candidate_api import risk_candidates, RiskCandidateRequest
from test_public_pipeline import source
from test_reviewed_reference_cases import files, index, approve
from test_e5_candidates import bundle, provider


def ingest(repo,files,tmp_path,*,change=None):
    csv=files[1]
    original=tmp_path/'source.csv';original.write_bytes(csv)
    config=source(source_url=cases.SOURCE_URL,expected_sha256=cases.sha(csv),usage='risk_assessment')
    if change=='url':config=source(source_url='https://www.data.go.kr/data/15139398/openapi.do',usage='risk_assessment')
    if change=='purpose':config=source(source_url=cases.SOURCE_URL,usage='tbm')
    staged=stage_public_source(config,original,tmp_path/'archive')
    text='재해구분(제목): 가상 사고\n재해발생 개요(내용): 가상 개요\n재해발생 원인: 가상 원인\n재해예방 대책: 가상 권고'
    if change=='text':text='다른 합성 근거'
    h=PublicHandoff(source=config,raw_sha256=staged['raw_sha256'],extraction_version='synthetic-k01-v1',
        reviewed_by='synthetic reviewer',excerpts=[{'excerpt_id':'other' if change=='case' else 'K01-0001',
            'locator':'CSV 데이터행1/헤더포함2행','text':text}])
    imported=ingest_public(repo.db,h,tmp_path/'archive')
    return imported['chunk_ids'][0]


def bind(files,cid):
    approve(files[2],'approved_for_generation')
    files[2]['reviews'][0].update(generation_chunk_id=cid,generation_extraction_version='synthetic-k01-v1')


def test_reference_approval_does_not_automatically_grant_generation(bundle,files,tmp_path):
    repo,_,_=bundle;ingest(repo,files,tmp_path);approve(files[2])
    row=index(files).for_sources(['SYN-1'],repo)[0]
    assert not row['generation_ready'] and row['selectable_chunk_id'] is None
    assert row['generation_status']=='not_approved_for_generation'


def test_uningested_generation_binding_has_no_selectable_id(bundle,files):
    repo,_,_=bundle;bind(files,'pubchk_'+'a'*64)
    row=index(files).for_sources(['SYN-1'],repo)[0]
    assert not row['generation_ready'] and row['selectable_chunk_id'] is None


@pytest.mark.parametrize('change',['url','purpose','text','case','version'])
def test_wrong_original_purpose_text_case_or_extraction_version_is_not_selectable(bundle,files,tmp_path,change):
    repo,_,_=bundle;cid=ingest(repo,files,tmp_path,change=change);bind(files,cid)
    if change=='version':files[2]['reviews'][0]['generation_extraction_version']='different'
    row=index(files).for_sources(['SYN-1'],repo)[0]
    assert row['selectable_chunk_id'] is None and not row['generation_ready']
    assert row['generation_status']=='not_ingested_or_mismatched'


def test_ready_mapping_can_be_explicitly_selected_in_existing_draft_request(bundle,files,tmp_path,monkeypatch):
    repo,_,_=bundle;search=provider(bundle)
    before=risk_candidates(repo,search,RiskCandidateRequest(query='가상'))
    company=before['items'][0]['citation_chunk_id']
    original=repo.chunk(company)
    cid=ingest(repo,files,tmp_path);bind(files,cid)
    monkeypatch.setattr(cases,'from_environment',lambda:index(files))
    response=risk_candidates(repo,search,RiskCandidateRequest(query='가상',include_external_reference_cases=True))
    case=response['items'][0]['external_reference_cases'][0]
    assert case['generation_ready'] and case['selectable_chunk_id']==cid
    assert case['auto_apply'] is False and case['auto_append_to_llm_context'] is False
    assert risk_candidates(repo,provider(bundle),RiskCandidateRequest(query='가상'))==before
    selected=[company,case['selectable_chunk_id']]
    class LocalModel:
        name='synthetic-local';local_only=True
        async def generate(self,*,work_text,evidence,schema):
            assert [e['chunk_id'] for e in evidence]==selected
            return {'candidates':[{'hazard':'합성 위험','citation_chunk_ids':selected}]}
    generated=asyncio.run(DraftService(repo,LocalModel()).generate(DraftRequest(work_text='합성',chunk_ids=selected)))
    assert repo.draft_run(generated['run_id'])['data']==generated['data']
    assert repo.chunk(company)==original
