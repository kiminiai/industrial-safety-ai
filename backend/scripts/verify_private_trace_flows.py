"""Real API/store flow with synthetic corpus; simulated model by default, isolated real model opt-in.

Only --send reads the explicitly chosen local key file and exports content-free
timing. Never loads an operating server configuration, corpus, DB or model.
"""
import argparse
import asyncio
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from fastapi.testclient import TestClient
from pptx import Presentation
from app import private_tracing as tracing
from app.db import Database
from app.ingest import HEADERS, ingest
from app.main import create_app
from app.providers import LocalChatProvider

CANARY = 'SYNTHETIC-PRIVATE-CONTENT-DO-NOT-EXPORT'
ACCOUNT_CANARY = 'synthetic-account-password-not-for-export'
API_KEY = 'synthetic-local-only-api-key-0000000001'
MODEL_DELAY = .08


def checked(response, expected=200):
    if response.status_code != expected:
        raise AssertionError('Synthetic API status did not match: ' + str(response.status_code))
    return response.json()


def attach_capture(live):
    wire = []
    if live:
        recorder = tracing._recorder
        if recorder is None:
            raise AssertionError('Development key/configuration unavailable.')
    else:
        transport = tracing.LangSmithTransport(tracing.Settings('synthetic-offline-key-0000001'),
            transport=httpx.MockTransport(lambda request: httpx.Response(202)))
        recorder = tracing.Recorder(transport)
        tracing._recorder = recorder
    def audit(request):
        text = request.content.decode()
        if CANARY in text or ACCOUNT_CANARY in text or API_KEY in text:
            raise AssertionError('Synthetic privacy marker reached exporter.')
        data = json.loads(text)
        if data.get('inputs', {}) != {} or data.get('outputs', {}) != {}:
            raise AssertionError('Exporter inputs/outputs must be empty.')
        wire.append({'method':request.method,'path':request.url.path,'data':data})
    statuses = []
    recorder.transport.client.event_hooks = {
        'request':[audit], 'response':[lambda response:statuses.append(response.status_code)]}
    return recorder, wire, statuses


def summarize(name, recorder, wire, statuses, api_steps, *, simulated=True):
    if not recorder.flush(timeout=30) or recorder.failed or recorder.dropped:
        raise AssertionError('Not all content-free timing events were delivered.')
    starts = {r['data']['id']:r['data'] for r in wire if r['method'] == 'POST'}
    ends = {r['path'].rsplit('/',1)[-1]:r['data'] for r in wire if r['method'] == 'PATCH'}
    if starts.keys() != ends.keys():
        raise AssertionError('A span start/end is missing.')
    spans = []
    for span_id, start in starts.items():
        end = ends[span_id]
        duration = end['extra']['metadata']['duration_ms']
        timestamp_ms = (datetime.fromisoformat(end['end_time'])-datetime.fromisoformat(start['start_time'])).total_seconds()*1000
        if duration < 0 or abs(duration-timestamp_ms) > 5 or end.get('error'):
            raise AssertionError('Span timing/status is inconsistent.')
        if start.get('parent_run_id'):
            parent = starts[start['parent_run_id']]
            if parent['trace_id'] != start['trace_id']:
                raise AssertionError('Trace hierarchy mismatch.')
        spans.append({'id':span_id,'trace_id':start['trace_id'],'parent_id':start.get('parent_run_id'),
                      'stage':start['name'],'start_time':start['start_time'],'end_time':end['end_time'],
                      'duration_ms':duration,'timestamp_duration_ms':round(timestamp_ms,3),'outcome':'ok'})
    roots = [x for x in spans if x['parent_id'] is None]
    if len(roots) != 1 or any(x['trace_id'] != roots[0]['id'] for x in spans):
        raise AssertionError('Each flow must have exactly one correctly linked root trace.')
    by_id = {x['id']:x for x in spans}
    for span in spans:
        if span['parent_id']:
            parent = by_id[span['parent_id']]
            if datetime.fromisoformat(span['start_time']) < datetime.fromisoformat(parent['start_time']) or datetime.fromisoformat(span['end_time']) > datetime.fromisoformat(parent['end_time']):
                raise AssertionError('Child span lies outside its parent timing interval.')
    model_spans = [x for x in spans if x['stage'] in ('model.chat','tbm.reference.model')]
    if not model_spans or (simulated and any(x['duration_ms'] < MODEL_DELAY*1000-2 for x in model_spans)):
        raise AssertionError('Controlled simulated-model latency is not reflected in spans.')
    if len(statuses) != 2*len(spans) or any(not 200 <= status < 300 for status in statuses):
        raise AssertionError('Ingestion did not accept all span events.')
    return {'flow':name,'api_steps':api_steps,'spans':spans,'ingestion_statuses':statuses,
            'sent':recorder.sent,'failed':recorder.failed,'dropped':recorder.dropped,
            'privacy_audit_passed':True,'timestamp_duration_match_within_ms':5}


def assessment_flow(directory, live, real_provider=None):
    db = Database.for_test(directory/'assessment.sqlite3')
    async def model(request):
        await asyncio.sleep(MODEL_DELAY)
        data = json.loads(json.loads(request.content)['messages'][1]['content'])
        chunk = data['reference_passages'][0]['chunk_id']
        content = {'candidates':[{'hazard':'합성 접촉 위험', 'suggested_current_measures':None,
                   'proposed_reduction_measures':['합성 검토 대책'], 'citation_chunk_ids':[chunk]}]}
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(content)}}]})
    provider = real_provider or LocalChatProvider(base_url='http://127.0.0.1:12345/v1',model='synthetic-not-real-inference',
                                 egress_reviewed=True,transport=httpx.MockTransport(model))
    class Search:
        chunk_ids = []
        def search(self, query, limit): return [{'chunk_id':x} for x in self.chunk_ids[:limit]]
    search = Search()
    try:
        with TestClient(create_app(database=db,api_key=API_KEY,search_provider=search,draft_provider=provider,model_timeout_seconds=600 if real_provider else 30),
                        headers={'X-Project-Key':API_KEY}) as client:
            rows=[dict(zip(HEADERS,['SYNTHETIC-001','합성 지게차 운반','지게차와 보행자가 같은 통로를 사용하다 접촉할 위험','합성 접촉',None,'운반 전 주변을 확인하고 이동 통로를 구분한다.','미평가','합성 시험자료']))]
            ingest(db,{'source_name':'synthetic-trace-fixture.xlsx','sheet_name':'synthetic',
                       'sha256':hashlib.sha256(json.dumps(rows).encode()).hexdigest(),'headers':HEADERS,'records':rows})
            search.chunk_ids=[x['chunk_id'] for x in checked(client.get('/api/v1/hazards'))['items']]
            site=checked(client.post('/api/v1/sites',json={'name':'합성 시험 현장'}),201)
            recorder,wire,statuses=attach_capture(live)
            steps=[]
            @tracing.trace_stage('assessment.synthetic_flow')
            def run():
                hits=checked(client.get('/api/v1/search',params={'q':CANARY,'limit':1}));steps.append('search_200')
                run=checked(client.post('/api/v1/drafts',json={'work_text':'합성 창고에서 지게차로 상자를 운반하며 보행자와 이동 동선이 겹칩니다. '+CANARY,
                    'chunk_ids':[x['evidence']['chunk_id'] for x in hits['items']]},
                    headers={'Idempotency-Key':'synthetic-trace-draft-0001'}));steps.append('generate_200')
                packet=checked(client.post('/api/v1/drafts/'+run['run_id']+'/assessment-preview',json={
                    'site_id':site['site_id'],'title':'합성 평가표','task_name':'합성 작업',
                    'selected_candidate_indexes':list(range(len(run['data']['candidates'])))}));steps.append('preview_200')
                payload=packet['payload'];payload['document_state']='saved'
                saved=checked(client.post('/api/v1/assessments',json=payload,
                    headers={'Idempotency-Key':'synthetic-trace-assessment-save-0001'}),201);steps.append('save_201')
                checked(client.get('/api/v1/assessments/'+saved['assessment_id']));steps.append('readback_200')
            run()
            return summarize('assessment',recorder,wire,statuses,steps,simulated=real_provider is None)
    finally:
        db.close()


def tbm_flow(directory, checkout, live, real_provider=None):
    sys.path.insert(0,str(checkout/'tbm/backend'))
    sys.path.insert(0,str(checkout/'tbm/tests'))
    from tbm_reference_mvp.service import create_app as tbm_app
    from test_workflow import Provider
    class Model(Provider):
        @tracing.trace_stage('tbm.reference.model')
        async def json_chat(self,*args):
            await asyncio.sleep(MODEL_DELAY)
            return await super().json_chat(*args)
    text='1. 지게차 운전 자격을 확인했습니까?' if real_provider is None else '1. 지게차로 화물을 운반하기 전에 운반 통로의 장애물을 확인한다.'
    source={'id':'synthetic-p4','document_id':'synthetic-doc','title':'합성 점검표','publisher':'합성 시험기관',
            'page':4,'tag':'지게차','kind':'자율점검','text':text,'raw_page':CANARY,
            'text_sha256':hashlib.sha256(text.encode()).hexdigest(),'pdf_sha256':'a'*64,
            'source_url':'https://example.invalid/synthetic','license':'synthetic','limitation':'합성 시험 전용'}
    corpus=directory/'synthetic-tbm-corpus.json';corpus.write_text(json.dumps([source]),encoding='utf-8')
    app=tbm_app(db_url='sqlite:///'+str(directory/'tbm.sqlite3'),corpus_path=corpus,provider=real_provider or Model(),testing=True)
    try:
        with TestClient(app) as client:
            token=checked(client.get('/api/status'))['token']
            headers={'X-TBM-Token':token}
            recorder,wire,statuses=attach_capture(live)
            steps=[]
            @tracing.trace_stage('tbm.reference.synthetic_flow')
            def run():
                hits=checked(client.post('/api/search',json={'work_text':'지게차 운반 '+CANARY},headers=headers));steps.append('search_200')
                data={'title':'합성 TBM','work_date':'2026-11-19','work_text':'지게차 운반 '+CANARY,
                      'reference_ids':[x['id'] for x in hits['results']],'conditions_confirmed':True}
                proposal=checked(client.post('/api/preview',json=data,headers=headers));steps.append('generate_preview_200')
                if not proposal['education_ready']: raise AssertionError('Synthetic TBM generation blocked.')
                saved=checked(client.post('/api/documents',json={**data,'preview_id':proposal['preview_id'],
                    'reviewed':True,'review_text':'합성 검토 기록 '+ACCOUNT_CANARY,
                    'expected_version':0,'request_id':'synthetic-trace-tbm-save-0001'},headers=headers));steps.append('save_200')
                deck=client.get('/api/documents/'+saved['tbm_id']+'/export.pptx?version=1')
                if deck.status_code != 200 or not Presentation(io.BytesIO(deck.content)).slides:
                    raise AssertionError('Synthetic PPTX export failed.')
                steps.append('pptx_export_200')
            run()
            return summarize('tbm',recorder,wire,statuses,steps,simulated=real_provider is None)
    finally:
        app.state.engine.dispose()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tbm-checkout',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--send',action='store_true')
    parser.add_argument('--key-file',type=Path)
    parser.add_argument('--real-model-url',help='Explicit reviewed numeric-loopback development model /v1 URL')
    args=parser.parse_args()
    os.environ['SAFEMATE_LANGSMITH_ENABLED']='1' if args.send else '0'
    os.environ['LANGSMITH_ENDPOINT']='https://api.smith.langchain.com'
    os.environ.pop('LANGSMITH_WORKSPACE_ID',None)
    if args.send:
        if args.key_file is None: raise ValueError('Explicit development key file required.')
        os.environ['LANGSMITH_API_KEY']=args.key_file.read_text(encoding='utf-8-sig').strip()
    os.environ['TBM_MVP_TRACE_DIR']=''
    try:
        with tempfile.TemporaryDirectory(prefix='safemate-synthetic-traces-') as temp:
            directory=Path(temp)
            provider = LocalChatProvider(base_url=args.real_model_url,model='safemate-dev-qwen7b',
                egress_reviewed=True,timeout=600,max_tokens=1800,structured_schema=True) if args.real_model_url else None
            flows=[]
            for name, execute in [('assessment',lambda:assessment_flow(directory,args.send,provider)),
                                  ('tbm',lambda:tbm_flow(directory,args.tbm_checkout.resolve(),args.send,provider))]:
                print(json.dumps({'flow_started':name,'real_model':provider is not None}),flush=True)
                result=execute();flows.append(result)
                print(json.dumps({'flow_completed':name,'spans':len(result['spans'])}),flush=True)
                args.output.with_suffix('.partial.json').write_text(json.dumps({'flows':flows},indent=2),encoding='utf-8')
        report={'mode':'synthetic_cloud' if args.send else 'offline_mock','project':tracing.PROJECT,
                'model_mode':'actual_local_Qwen2.5_7B_Instruct_Q4_K_M' if args.real_model_url else 'controlled_synthetic_response_NOT_real_LLM',
                'simulated_model_delay_ms':None if args.real_model_url else MODEL_DELAY*1000,
                'production_modified':False,'enterprise_data_used':False,'inputs_outputs_exported':False,
                'dashboard_detail_verified':False,'flows':flows}
        args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps({'mode':report['mode'],'flows':[{'flow':f['flow'],'spans':len(f['spans']),
            'sent':f['sent'],'failed':f['failed'],'privacy_audit_passed':f['privacy_audit_passed']} for f in flows]}))
    finally:
        tracing.shutdown();os.environ.pop('LANGSMITH_API_KEY',None)


if __name__=='__main__':
    main()
