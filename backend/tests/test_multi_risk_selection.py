import pytest
from fastapi.testclient import TestClient
from test_e5_candidates import bundle
from app.main import create_app
from app.models import GeneratedDraft
from app.draft_selection import preserve_selection,SOURCE_LABEL
from conftest import KEY


class OneCandidate:
    local_only=True;name='synthetic-one-candidate';calls=0
    async def generate(self,**kw):
        self.calls+=1
        return {'candidates':[{'hazard':'첫 근거 검토용 초안','citation_chunk_ids':[kw['evidence'][0]['chunk_id']],
            'suggested_current_measures':None,'proposed_reduction_measures':[]}]}


def test_five_selected_distinct_hazards_survive_one_model_candidate_preview_save_and_replay(bundle):
    repo,docs,sha=bundle
    p=OneCandidate()
    # The first three source records share a hazard. Use five distinct hazards.
    with repo.db.session() as c:
        from sqlalchemy import select
        from app.tables import hazard_catalog
        rows=[dict(r) for r in c.execute(select(hazard_catalog).order_by(hazard_catalog.c.work_step))]
    selected=[rows[i]['chunk_id'] for i in (0,3,4,5,6)]
    app=create_app(database=repo.db,api_key=KEY,draft_provider=p)
    with TestClient(app,headers={'X-Project-Key':KEY}) as client:
        request={'work_text':'합성 물류 작업','chunk_ids':selected};headers={'Idempotency-Key':'multi-reference-001'}
        response=client.post('/api/v1/drafts',json=request,headers=headers)
        assert response.status_code==200,response.text
        draft=response.json();assert len(draft['data']['candidates'])==5
        assert draft['selection_coverage']['source_reference_count']==4
        assert all(not row['proposed_reduction_measures'] for row in draft['data']['candidates'][1:])
        assert all(row['hazard'].startswith(SOURCE_LABEL) for row in draft['data']['candidates'][1:])
        assert set(selected)=={cid for row in draft['data']['candidates'] for cid in row['citation_chunk_ids']}
        replay=client.post('/api/v1/drafts',json=request,headers=headers).json()
        assert replay['data']==draft['data'] and p.calls==1
        site=client.post('/api/v1/sites',json={'name':'multi-risk-test'}).json()
        preview=client.post('/api/v1/drafts/'+draft['run_id']+'/assessment-preview',json={
            'site_id':site['site_id'],'title':'multi','task_name':'multi','selected_candidate_indexes':[0,1,2,3,4]})
        assert preview.status_code==200
        payload=preview.json()['payload'];assert len(payload['tasks'][0]['risk_items'])==5
        saved=client.post('/api/v1/assessments',json=payload,headers={'Idempotency-Key':'multi-save-001'})
        assert saved.status_code==201 and len(saved.json()['tasks'][0]['risk_items'])==5


def test_one_model_candidate_citing_every_source_does_not_replace_five_hazards(bundle):
    repo,_,_=bundle
    from sqlalchemy import select
    from app.tables import hazard_catalog
    with repo.db.session() as c:rows=[dict(r) for r in c.execute(select(hazard_catalog).order_by(hazard_catalog.c.work_step))]
    ids=[rows[i]['chunk_id'] for i in (0,3,4,5,6)]
    generated=GeneratedDraft.model_validate({'candidates':[{'hazard':'통합 초안','citation_chunk_ids':ids}]})
    result=preserve_selection(repo,generated,repo.chunks(ids))
    assert len(result.candidates)==5
