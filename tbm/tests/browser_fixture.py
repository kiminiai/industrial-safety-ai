"""Local synthetic browser fixture. No production DB/model/network configuration."""
import json
from pathlib import Path
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_workflow as workflow
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from tbm_reference_mvp.integration import compose_service
import uvicorn

runtime=Path(__file__).parent/'.runtime'
runtime.mkdir(exist_ok=True)
tempfile.tempdir=str(runtime)
fixture=workflow.Workflow('test_generic_work_dialogue_to_saved_pptx')
fixture.setUp()
main=FastAPI()
@main.get('/')
@main.get('/assessment/draft')
def index():
    return HTMLResponse('''<!doctype html><html lang="ko"><head><title>Existing service fixture</title></head>
<body><a href="/tbm">기존 TBM 메뉴</a><button id="generate">AI 초안 생성</button>
<script src="/fixture.js"></script></body></html>''')

@main.get('/fixture.js')
def script():
    from fastapi.responses import Response
    return Response("document.getElementById('generate').onclick=async()=>{await fetch('/api/v1/drafts',{method:'POST'});history.pushState({},'', '/assessment/draft');};",media_type='application/javascript')

@main.post('/api/v1/drafts')
def generate(): return {'run_id':'run-synthetic-browser'}

@main.get('/api/v1/drafts/run-synthetic-browser/review')
def review():
    return {'run_id':'run-synthetic-browser','items':[{'hazard':'합성 위험','citation_chunk_ids':['c-1'],
        'suggested_current_measures':'AI가 제안한 현재 조치','proposed_reduction_measures':'AI 추가 대책'}]}

@main.get('/api/v1/drafts/run-synthetic-browser/source-measures')
def sources():
    return {'run_id':'run-synthetic-browser','items':[{'evidence':{'chunk_id':'c-1'},'work_step':'합성 작업',
        'source_current_measures':'원본 현재 조치','source_additional_measures':None,'review_flags':['SOURCE_ADDITIONAL_MEASURE_MISSING']}]}

if __name__=='__main__':
    try: uvicorn.run(compose_service(main,fixture.app),host='127.0.0.1',port=8056,access_log=False)
    finally: fixture.tearDown()
