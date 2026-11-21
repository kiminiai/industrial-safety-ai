"""Synthetic proof of existing selection/citation path, not actual case approval."""
import asyncio
import copy

from app.generation import DraftService
from app.models import DraftRequest
from app.public_corpus import ingest_public, public_chunk
from app.risk_candidate_api import RiskCandidateRequest, risk_candidates
from test_e5_candidates import bundle, provider
from test_public_pipeline import handoff


def test_reviewed_public_and_company_selection_preserves_top5_and_durable_citations(bundle,tmp_path):
    repo,_,_=bundle
    initial_search=provider(bundle)
    before=risk_candidates(repo,initial_search,RiskCandidateRequest(query='가상'))
    company_id=before['items'][0]['citation_chunk_id']
    company_before=copy.deepcopy(repo.chunk(company_id))
    reviewed,archive=handoff(tmp_path,usage='risk_assessment')
    imported=ingest_public(repo.db,reviewed,archive)
    public_id=imported['chunk_ids'][0]
    assert public_id!=company_id and public_id.startswith('pubchk_')
    # Recreate the company-only adapter after public insertion, not just reuse its memory.
    after=risk_candidates(repo,provider(bundle),RiskCandidateRequest(query='가상'))
    assert after==before
    assert repo.chunk(company_id)==company_before
    selected=[company_id,public_id]

    class LocalModel:
        name='synthetic-local';local_only=True;prompt_version='synthetic-mixed-v1'
        calls=0
        async def generate(self,*,work_text,evidence,schema):
            self.calls+=1
            assert [e['chunk_id'] for e in evidence]==selected
            assert evidence[0]==company_before
            assert evidence[1]['text']==reviewed.excerpts[0].text
            return {'candidates':[{'hazard':'합성 위험', 'suggested_current_measures':None,
                'proposed_reduction_measures':['합성 시험 권고'], 'citation_chunk_ids':selected}]}

    model=LocalModel();service=DraftService(repo,model)
    request=DraftRequest(work_text='합성 기업·공공 혼합 선택',chunk_ids=selected)
    result=asyncio.run(service.generate(request,'synthetic-mixed-selected'))
    assert result['data']['candidates'][0]['citation_chunk_ids']==selected
    stored=repo.draft_run(result['run_id'])
    assert stored['status']=='succeeded' and stored['data']==result['data']
    assert stored['evidence']==result['evidence']
    assert public_chunk(repo.db,public_id,'risk_assessment')['source_url']==reviewed.source.source_url
    assert repo.chunk(company_id)==company_before
    replay=asyncio.run(service.generate(request,'synthetic-mixed-selected'))
    assert replay==result and model.calls==1


def test_unselected_reviewed_public_excerpt_is_not_sent_or_cited(bundle,tmp_path):
    repo,_,_=bundle
    before=risk_candidates(repo,provider(bundle),RiskCandidateRequest(query='가상'))
    company_id=before['items'][0]['citation_chunk_id']
    reviewed,archive=handoff(tmp_path,usage='risk_assessment')
    public_id=ingest_public(repo.db,reviewed,archive)['chunk_ids'][0]
    class LocalModel:
        name='synthetic-local';local_only=True
        async def generate(self,*,work_text,evidence,schema):
            assert [e['chunk_id'] for e in evidence]==[company_id]
            assert all(e['chunk_id']!=public_id for e in evidence)
            return {'candidates':[{'hazard':'합성 위험','citation_chunk_ids':[company_id]}]}
    result=asyncio.run(DraftService(repo,LocalModel()).generate(
        DraftRequest(work_text='합성 선택',chunk_ids=[company_id])))
    assert public_id not in result['data']['candidates'][0]['citation_chunk_ids']
