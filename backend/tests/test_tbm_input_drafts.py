from concurrent.futures import ThreadPoolExecutor
from test_access_api import access,auth

PATH='/api/v1/tbm/input-drafts/synthetic-draft-001'


def test_partial_input_preserved_resumed_updated_and_retried(access):
    client,store,admin,worker,other,tokens=access;h=auth(tokens,'worker')
    body={'expected_version':0,'input':{'work_text':'  미완성 작업\n입력  ','work_date':'2026-','weather':''}}
    first=client.put(PATH,headers=h,json=body);assert first.status_code==200
    data=first.json();assert data['input']['work_text']==body['input']['work_text'] and data['version']==1
    assert data['preparation_created'] is False and data['references_verified'] is False
    assert client.get(PATH,headers=h).json()['input']==data['input']
    assert client.put(PATH,headers=h,json=body).json()['duplicate'] is True
    body={'expected_version':1,'input':{**data['input'],'title':'새 제목','work_text':'이어서 작성'}}
    assert client.put(PATH,headers=h,json=body).json()['version']==2
    assert client.get('/api/v1/tbm/input-drafts',headers=h).json()['items'][0]['title']=='새 제목'
    assert client.put(PATH,headers=h,json={'expected_version':1,'input':{'title':'충돌'}}).status_code==409


def test_private_ownership_and_no_implicit_facts_or_missing_field_defaults(access):
    client,store,admin,worker,other,tokens=access
    assert client.put(PATH,json={'expected_version':0,'input':{}}).status_code==401
    assert client.put(PATH,headers=auth(tokens,'worker'),json={'expected_version':0,'input':{}}).status_code==200
    assert client.get(PATH,headers=auth(tokens,'other')).status_code==404
    assert client.get(PATH,headers=auth(tokens)).status_code==404
    assert client.get('/api/v1/tbm/input-drafts',headers=auth(tokens,'other')).json()['total']==0
    data=client.get(PATH,headers=auth(tokens,'worker')).json()
    assert data['input']['work_date'] is None and data['input']['weather'] is None
    # Same client-generated ID belongs separately to another user.
    assert client.put(PATH,headers=auth(tokens,'other'),json={'expected_version':0,'input':{'title':'다른 사람'}}).status_code==200
    assert client.get(PATH,headers=auth(tokens,'worker')).json()['input']['title'] is None


def test_invalid_fields_and_unknown_owner_are_rejected(access):
    client,store,admin,worker,other,tokens=access;h=auth(tokens,'worker')
    for extra in [{'weather':'x'*1001},{'work_text':12},{'work_text':'bad\x00'},{'completed':True},
                  {'reference_chunk_ids':['same','same']}]:
        assert client.put(PATH,headers=h,json={'expected_version':0,'input':extra}).status_code==422
    assert client.put(PATH,headers=h,json={'expected_version':True,'input':{}}).status_code==422
    assert client.put(PATH,headers=h,json={'expected_version':0,'input':{},'user_id':'someone'}).status_code==422
    large={key:'한'*size for key,size in [('work_text',7000),('company_rules',5000),('work_plan',5000),('changes',3000),('additional_notes',3000)]}
    assert client.put(PATH,headers=h,json={'expected_version':0,'input':large}).status_code==422
