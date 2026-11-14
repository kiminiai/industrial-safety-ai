import asyncio
from io import BytesIO
import json

import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from app.db import Database
from app.main import create_app
from app.migration import backup_snapshot
from app.tbm_assistant import explicit_date, LABELS, DATE_LABELS
from app.tbm_schema import initialize
from scripts.local_model_protocol import generation_context, normalize_suggestions

KEY='synthetic-tbm-input-date-'+'x'*32
PATH='/api/v1/tbm/assistant'


@pytest.mark.parametrize('value,expected', [
    ('2026-11-17','2026-11-17'),('2026-1-7','2026-01-07'),('2026/11/17','2026-11-17'),
    ('2026.11.17','2026-11-17'),('2026년 11월 17일','2026-11-17'),
    ('2026년1월7일','2026-01-07'),('2028년 2월 29일','2028-02-29'),
])
def test_explicit_date_formats(value,expected):
    assert explicit_date(value)==expected


@pytest.mark.parametrize('value', ['내일','오늘','다음 금요일','11월 17일','26-11-17',
    '2026-02-29','2026년 2월 30일','2026-13-01','0000-01-01','2026-1/7',
    '2026-11-17부터 2026-11-18까지','작업일은 2026-11-17입니다.','2026-11-17T09:00:00Z'])
def test_never_infer_or_repair_dates(value):
    with pytest.raises(ValueError):explicit_date(value)


class Model:
    local_only=True
    name='synthetic-date-NOT-LLM'
    output='{"proposals":[]}'
    calls=0
    async def json_chat(self,system,context,schema):
        self.calls+=1;self.context=context
        return self.output


@pytest.fixture
def env(tmp_path,monkeypatch):
    monkeypatch.setenv('TBM_PREPARATION_ENABLED','1')
    monkeypatch.setenv('TBM_PPTX_EXPORT_ENABLED','1')
    monkeypatch.delenv('TBM_INPUT_MODEL',raising=False)
    db=Database.for_test(tmp_path/'date.db');db.initialize();initialize(db)
    model=Model()
    with TestClient(create_app(database=db,api_key=KEY,draft_provider=model),headers={'X-Project-Key':KEY}) as client:
        yield client,db,model
    db.close()


def test_date_opt_in_preserves_quote_and_requires_explicit_save(env):
    c,db,model=env
    model.output=json.dumps({'proposals':[{'field':'work_date','quote':'2028년 2월 29일'}]})
    before=backup_snapshot(db)
    response=c.post(PATH,json={'message':'  작업일은 2028년 2월 29일입니다.\n','include_work_date':True,'filled_fields':['work_date']})
    assert response.status_code==200
    proposal=response.json()['proposals'][0]
    assert proposal=={'field':'work_date','label':'작업 날짜','text':'2028-02-29','source_quote':'2028년 2월 29일',
                      'normalization':'explicit_calendar_date','requires_confirmation':True,'action':'replace'}
    assert not response.json()['saved'] and not response.json()['facts_verified']
    assert response.headers['cache-control']=='no-store'
    assert model.context['message']=='  작업일은 2028년 2월 29일입니다.\n'
    assert model.context['field_labels']==DATE_LABELS
    assert backup_snapshot(db)==before
    # Only this separate explicit test submission creates a stored document.
    site=c.post('/api/v1/sites',json={'name':'합성 날짜 확인'}).json()
    document=c.post('/api/v1/tbm/preparations',json={'site_id':site['site_id'],'title':'[합성] 날짜 확인',
        'work_date':proposal['text'],'work_text':'[합성] 상자를 옮깁니다.'},headers={'Idempotency-Key':'date-create-0001'}).json()
    assert document['input']['work_date']=='2028-02-29'
    endpoint='/api/v1/tbm/preparations/'+document['tbm_id']
    generated=c.post(endpoint+'/education',json={'expected_version':1},headers={'Idempotency-Key':'date-generate-0001'})
    assert generated.status_code==200
    assert c.get(endpoint+'/revisions/1').json()['input']['work_date']=='2028-02-29'
    exported=c.get(endpoint+'/education.pptx?version=2')
    assert exported.status_code==200
    deck=Presentation(BytesIO(exported.content))
    assert all('2028-02-29' in '\n'.join(s.text for s in slide.shapes if s.has_text_frame) for slide in deck.slides)


def test_old_client_receives_no_new_date_field_without_opt_in(env):
    c,db,model=env
    model.output=json.dumps({'proposals':[{'field':'work_date','quote':'2026-11-17'}, {'field':'weather','quote':'맑음'}]})
    response=c.post(PATH,json={'message':'2026-11-17 맑음'}).json()
    assert response=={'proposals':[{'field':'weather','label':'날씨','text':'맑음'}],
        'reply':'작성하신 내용에서 입력 후보를 찾았습니다. 다음으로 당일 작업에 대해 알려 주세요.','saved':False}
    assert model.context['field_labels']==LABELS


@pytest.mark.parametrize('quote',['내일','11월 17일','2026-02-29','2026-11-17부터 2026-11-18까지'])
def test_unusable_date_is_not_applied_but_other_verbatim_input_is_retained(env,quote):
    c,db,model=env
    model.output=json.dumps({'proposals':[{'field':'work_date','quote':quote},{'field':'weather','quote':'맑음'}]})
    before=backup_snapshot(db)
    response=c.post(PATH,json={'message':quote+' 맑음','include_work_date':True,'filled_fields':['work_text']})
    assert response.status_code==200
    assert response.json()['proposals']==[{'field':'weather','label':'날씨','text':'맑음'}]
    assert response.json()['issues'][0]['code']=='EXPLICIT_DATE_REQUIRED'
    assert '작업 날짜' in response.json()['reply']
    assert backup_snapshot(db)==before


def test_model_invented_iso_conversion_and_duplicate_date_are_not_accepted(env):
    c,db,model=env
    model.output=json.dumps({'proposals':[{'field':'work_date','quote':'2026-11-17'}]})
    r=c.post(PATH,json={'message':'2026년 11월 17일','include_work_date':True})
    assert r.status_code==200 and r.json()['proposals']==[]
    model.output=json.dumps({'proposals':[{'field':'work_date','quote':'2026-11-17'},{'field':'work_date','quote':'2026-11-18'}]})
    r=c.post(PATH,json={'message':'2026-11-17 또는 2026-11-18','include_work_date':True})
    assert r.status_code==200 and r.json()['proposals']==[] and len(r.json()['issues'])==1


@pytest.mark.parametrize('body',[{'message':'  '},{'message':'a\x00b'},{'message':'날짜','include_work_date':'true'},
    {'message':'날짜','filled_fields':['work_date','work_date']}])
def test_invalid_request_never_calls_model(env,body):
    c,db,model=env
    assert c.post(PATH,json=body).status_code==422
    assert model.calls==0


def test_cpu_envelope_keeps_date_quote_unmodified():
    assert generation_context({'message':'2026년 11월 17일','field_labels':DATE_LABELS})==('tbm','2026년 11월 17일')
    content='{"proposals":[{"field":"work_date","quote":"2026년 11월 17일"}]}'
    assert json.loads(normalize_suggestions(content,'2026년 11월 17일'))==json.loads(content)


def test_dedicated_input_provider_and_timeout_release(tmp_path,monkeypatch):
    import app.main as main
    monkeypatch.setenv('TBM_PREPARATION_ENABLED','1');monkeypatch.setenv('TBM_INPUT_MODEL','dedicated-input')
    monkeypatch.setenv('TBM_LLM_EDUCATION_ENABLED','0');monkeypatch.setenv('WORK_INPUT_ASSISTANT_ENABLED','0')
    draft=Model();model=Model()
    original=model.json_chat
    async def slow(*args):await asyncio.sleep(1)
    model.json_chat=slow
    monkeypatch.setattr(main,'local_model_from_env',lambda **kw:model if kw=={'model_override':'dedicated-input'} else None)
    db=Database.for_test(tmp_path/'timeout.db');db.initialize();initialize(db)
    try:
        with TestClient(create_app(database=db,api_key=KEY,draft_provider=draft,model_timeout_seconds=.01),headers={'X-Project-Key':KEY}) as c:
            assert c.post(PATH,json={'message':'내일','include_work_date':True}).status_code==504
            model.json_chat=original
            assert c.post(PATH,json={'message':'모름','include_work_date':True}).status_code==200
            assert draft.calls==0 and model.calls==1
            assert c.get('/api/v1/capabilities').json()['tbm_preparation']['input_model']==model.name
    finally:db.close()
