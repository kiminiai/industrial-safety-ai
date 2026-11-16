import hashlib
import json
import pytest
from sqlalchemy import select,func,insert
from app.access_store import events,event_context
from app.access_backup import snapshot,validate,digest
from test_access_api import access,auth
from test_step_events import event,send,query


def batch(access,items,who='worker'):
    return access[0].post('/api/v1/telemetry/events/batch',json={'events':items},headers=auth(access[-1],who))


def test_batch_preserves_order_retries_and_single_endpoint_compatibility(access):
    first=event(access[1]);second=event(access[1],event_id='event-2',event_index=2)
    assert send(access).status_code==200
    result=batch(access,[second,first,second]).json()
    assert result['saved_count']==1 and result['duplicate_count']==2 and result['received_count']==3
    assert [i['event_id'] for i in result['items']]==['event-2','event-001','event-2']
    assert batch(access,[second,first]).json()['saved_count']==0
    assert len(query(access).json()['items'])==2


def test_batch_conflict_rolls_back_events_and_context(access):
    first=event(access[1],event_type='page_enter',page_id='assessment_input')
    conflict={**first,'event_id':'other','event_index':2,'page_id':'tbm_input'}
    response=batch(access,[first,conflict]);assert response.status_code==409 and 'events[1]' in response.json()['error']['message']
    with access[1].engine.connect() as c:
        assert c.execute(select(func.count()).select_from(events)).scalar()==0
        assert c.execute(select(func.count()).select_from(event_context)).scalar()==0
    changed={**first,'event_index':2}
    assert batch(access,[first,changed]).status_code==409
    assert query(access).json()['items']==[]


def test_page_button_active_time_export_and_backup(access):
    base=event(access[1],page_id='assessment_input')
    items=[{**base,'event_type':'page_enter'},
           {**base,'event_id':'button-1','event_index':2,'event_type':'button_click','target':'search_hazards'},
           {**base,'event_id':'active-1','event_index':3,'event_type':'active_time','elapsed_ms':10000,'active_ms':5000},
           {**base,'event_id':'exit-1','event_index':4,'event_type':'page_exit','outcome':'unknown','elapsed_ms':12000,'active_ms':6000}]
    assert batch(access,items).json()['saved_count']==4
    stored=query(access).json()['items']
    assert stored[1]['target']=='search_hazards' and stored[2]['active_ms']==5000
    assert query(access,route='/api/v1/admin/telemetry/events.csv').text.find('search_hazards')>0
    data=snapshot(access[1]);assert len(validate(data)['service_event_context'])==4
    legacy={**data,'tables':{k:v for k,v in data['tables'].items() if k!='service_event_context'}}
    legacy['sha256']=digest({k:v for k,v in legacy.items() if k!='sha256'})
    assert validate(legacy)['service_event_context']==[]


@pytest.mark.parametrize('changes',[{'event_index':True},{'occurred_at':0},{'event_type':'button_click'},
    {'page_id':'/assessments/private-id'},{'metadata':{'text':'private'}},{'duration_ms':10},
    {'active_ms':1},{'event_type':'page_exit','page_id':'home','outcome':'completed'}])
def test_invalid_item_rejects_whole_batch_with_index(access,changes):
    response=batch(access,[event(access[1]),event(access[1],event_id='bad',event_index=2,**{k:v for k,v in changes.items() if k!='event_index'})|({'event_index':changes['event_index']} if 'event_index' in changes else {})])
    assert response.status_code==422
    assert query(access).json()['items']==[]


def test_limits_auth_and_user_isolation(access):
    item=event(access[1])
    for items in [[],[item]*101]:assert batch(access,items).status_code==422
    assert access[0].post('/api/v1/telemetry/events/batch',json={'events':[item]}).status_code==401
    assert batch(access,[item]*100).json()['duplicate_count']==99
    assert batch(access,[item],who='other').json()['saved_count']==1
    assert query(access,who='worker').status_code==403


def test_pre_batch_legacy_hash_remains_a_duplicate(access):
    value=event(access[1]);payload={**value,'wait_ms':0,'request_id':None,'error_code':None}
    with access[1].transaction() as c:
        c.execute(insert(events).values(**payload,user_id=access[3]['user_id'],received_at=int(access[1].clock()),
            payload_hash=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()))
    assert batch(access,[value]).json()['duplicate_count']==1
