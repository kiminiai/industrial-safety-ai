"""Five independent risk edits/additions/deletions; synthetic API records only."""
import copy
import io
import openpyxl
import pytest

@pytest.fixture(autouse=True)
def enable_excel_before_app(monkeypatch):
    monkeypatch.setenv("ASSESSMENT_EXCEL_EXPORT_ENABLED","1")

BASE='/api/v1/assessments'
RISK_FIELDS=('risk_item_id','catalog_id','origin_run_id','hazard','current_measures','current_measure_items',
             'current_risk_level','expected_risk_level','assignee_name','assignee_department','due_date','completed_date')


def edit_payload(doc):
    body={k:doc[k] for k in ('site_id','title','assessment_date','author_name','document_state')}
    body['expected_version']=doc['version'];body['tasks']=[]
    for task in doc['tasks']:
        value={k:task[k] for k in ('task_id','name','description','conditions')}
        value['risk_items']=[]
        for risk in task['risk_items']:
            item={k:copy.deepcopy(risk[k]) for k in RISK_FIELDS if k in risk}
            item['measures']=[{k:copy.deepcopy(m[k]) for k in ('text','implementation') if k in m} for m in risk['measures']]
            value['risk_items'].append(item)
        body['tasks'].append(value)
    return body


def test_five_independent_risks_edit_reorder_add_delete_and_export(client,assessment_payload):
    payload=copy.deepcopy(assessment_payload)
    payload['tasks'][0].update(name='분리 작업명',description='분리된 작업 내용\n반복 작업',conditions='분리된 작업 조건')
    template=payload['tasks'][0]['risk_items'][0]
    payload['tasks'][0]['risk_items']=[{**copy.deepcopy(template),
        'hazard':'동일한 위험명' if i<2 else f'위험 {i}',
        'current_measures':f'현재 조치 {i}','current_measure_items':[f'현재 조치 {i}'],
        'current_risk_level':'상','expected_risk_level':'중','assignee_name':f'담당자 {i}',
        'assignee_department':f'부서 {i}','due_date':'2026-11-20','completed_date':None,
        'measures':[{'text':f'대책 {i}','implementation':{'status':'in_progress','note':f'기존 메모 {i}'}}]} for i in range(5)]
    headers={'Idempotency-Key':'five-risk-create-1117'}
    response=client.post(BASE,json=payload,headers=headers);assert response.status_code==201,response.text
    first=response.json();route=BASE+'/'+first['assessment_id'];assert len(first['tasks'][0]['risk_items'])==5
    body=edit_payload(first);old=body['tasks'][0]['risk_items'];manual={'hazard':'수동 추가 위험','measures':[]}
    body['tasks'][0]['risk_items']=[old[4],old[1],old[0],manual,old[3]]
    body['tasks'][0]['risk_items'][0].update(assignee_name='변경 담당자',due_date='2026-11-19')
    request_headers={'Idempotency-Key':'five-risk-update-1117'}
    response=client.put(route,json=body,headers=request_headers);assert response.status_code==200,response.text
    second=response.json();assert second['version']==2
    assert client.put(route,json=body,headers=request_headers).json()==second
    assert client.get(route).json()==second
    assert client.get(route+'/revisions/1').json()==first
    actual=second['tasks'][0]['risk_items'];before=first['tasks'][0]['risk_items']
    assert [r['risk_item_id'] for r in actual[:3]]==[before[i]['risk_item_id'] for i in (4,1,0)]
    for position,original in ((0,4),(1,1),(2,0),(4,3)):
        assert actual[position]['current_measure_items']==[f'현재 조치 {original}']
        assert actual[position]['measures'][0]['implementation']['note']==f'기존 메모 {original}'
        assert actual[position]['assignee_department']==f'부서 {original}'
    assert actual[0]['assignee_name']=='변경 담당자' and actual[0]['due_date']=='2026-11-19'
    assert actual[3]['current_measures'] is None and actual[3]['measures']==[]
    assert actual[3]['origin_run_id'] is None and actual[3]['current_risk_level'] is None
    assert before[2]['risk_item_id'] not in {r['risk_item_id'] for r in actual}
    assert second['tasks'][0]['description']=='분리된 작업 내용\n반복 작업'
    raw=client.get(route+'/export.xlsx?expected_version=2');assert raw.status_code==200
    book=openpyxl.load_workbook(io.BytesIO(raw.content),read_only=True)
    try: text='\n'.join(str(v) for sheet in book for row in sheet.values for v in row if v is not None)
    finally:book.close()
    for value in ['수동 추가 위험','변경 담당자','현재 조치 4','현재 조치 0','기존 메모 1','분리된 작업 조건']:
        assert value in text
    assert '위험 2' not in text
    assert client.put(route,json=body,headers={'Idempotency-Key':'stale-five-risk-1117'}).status_code==409
    assert client.get(route).json()==second


def test_duplicate_risk_ids_reject_without_mutating_latest_snapshot(client,assessment_payload):
    first=client.post(BASE,json=assessment_payload,headers={'Idempotency-Key':'duplicate-risk-create'}).json()
    route=BASE+'/'+first['assessment_id'];body=edit_payload(first)
    body['tasks'][0]['risk_items']*=2
    assert client.put(route,json=body,headers={'Idempotency-Key':'duplicate-risk-update'}).status_code==422
    assert client.get(route).json()==first
