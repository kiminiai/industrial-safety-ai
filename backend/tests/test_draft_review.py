import csv
import io
import json
import pytest
from test_provider_security import generation_client, request_for


def test_source_measures_are_exact_separate_read_only_fields(generation_client):
    client,provider=generation_client
    run=client.post('/api/v1/drafts',json=request_for(client)).json()
    calls=provider.calls;before=client.get('/api/v1/assessments').json()
    response=client.get('/api/v1/drafts/'+run['run_id']+'/source-measures')
    assert response.status_code==200,response.text
    packet=response.json();assert packet['model_called'] is packet['assessment_modified'] is False
    assert packet['safety_assessed'] is packet['semantic_grounding_verified'] is False
    repo=client.app.state.repository
    expected=repo.source_measure_items([e['chunk_id'] for e in run['evidence']])
    assert len(packet['items'])==len(run['evidence'])
    for row in packet['items']:
        original=expected[row['evidence']['chunk_id']]
        assert row['source_current_measures']==original['current_measures']
        assert row['source_additional_measures']==original['additional_measures']
    assert provider.calls==calls and client.get('/api/v1/assessments').json()==before
    assert client.get('/api/v1/drafts/'+run['run_id']).json()['data']==run['data']


def test_source_measures_reject_snapshot_mismatch_and_unauthorized_access(generation_client,monkeypatch):
    client,provider=generation_client
    run=client.post('/api/v1/drafts',json=request_for(client)).json()
    url='/api/v1/drafts/'+run['run_id']+'/source-measures'
    assert client.get(url,headers={'X-Project-Key':'wrong'}).status_code==401
    repo=client.app.state.repository;original=repo.chunks
    monkeypatch.setattr(repo,'draft_run',lambda _:run)
    def changed(ids):
        rows=original(ids);rows[0]['text']='changed source';return rows
    monkeypatch.setattr(repo,'chunks',changed)
    assert client.get(url).status_code==409


@pytest.mark.parametrize('empty',[False,True])
def test_review_has_exact_generated_proposals_and_only_cited_evidence(generation_client,empty):
    client,provider=generation_client
    original=provider.generate
    async def generate(**kw):
        value=await original(**kw)
        value['candidates'][0]['proposed_reduction_measures']=[] if empty else ['=HYPERLINK("synthetic")','합성 제안']
        return value
    provider.generate=generate;provider.prompt_version='synthetic-prompt-v2'
    run=client.post('/api/v1/drafts',json=request_for(client)).json()
    before=client.get('/api/v1/assessments').json();calls=provider.calls
    url='/api/v1/drafts/'+run['run_id']
    response=client.get(url+'/review');assert response.status_code==200
    packet=response.json();item=packet['items'][0]
    assert packet['prompt_version']=='synthetic-prompt-v2'
    assert item['proposed_reduction_measures']==run['data']['candidates'][0]['proposed_reduction_measures']
    assert item['proposal_status']==('no_proposal' if empty else 'generated_unreviewed')
    assert [e['chunk_id'] for e in item['evidence']]==item['citation_chunk_ids']
    assert item['safety_assessed'] is False and item['grounding_verified'] is False
    assert response.headers['cache-control']=='no-store'
    exported=client.get(url+'/review.csv');assert exported.status_code==200
    row=list(csv.DictReader(io.StringIO(exported.content.decode('utf-8-sig'))))[0]
    assert json.loads(row['proposed_reduction_measures'])==item['proposed_reduction_measures']
    assert json.loads(row['evidence'])==item['evidence']
    assert client.get('/api/v1/assessments').json()==before and provider.calls==calls
    assert client.get(url).json()['data']==run['data']


def test_review_requires_same_api_auth_and_existing_successful_run(generation_client):
    client,provider=generation_client
    assert client.get('/api/v1/drafts/missing/review').status_code==404
    assert client.get('/api/v1/drafts/missing/review.csv',headers={'X-Project-Key':'wrong'}).status_code==401
    provider.mode='failure'
    client.post('/api/v1/drafts',json=request_for(client),headers={'Idempotency-Key':'failed-review-test'})
    from sqlalchemy import select
    from app.tables import ai_runs
    with client.app.state.repository.db.session() as c:run_id=c.execute(select(ai_runs.c.run_id)).scalar()
    assert client.get('/api/v1/drafts/'+run_id+'/review').status_code==409
