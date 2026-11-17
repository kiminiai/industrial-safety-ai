import csv,io
from app.migration import backup_snapshot
from test_access_api import access,auth
from test_workflow_requests import create,saved,transition

def test_approved_report_selection_export_version_and_original_preservation(access,monkeypatch):
    c,store,admin,worker,other,tokens=access
    request=create(access,measurement_group='verification').json();source=saved(access)
    before=backup_snapshot(c.app.state.repository.db)['hashes']
    body={'title':'synthetic report','approved_request_ids':[request['work_id']],'commentary':'synthetic summary'}
    def post(body,key='report-create-0001',who='admin'):
        return c.post('/api/v1/assessment-reports',json=body,headers={**auth(tokens,who),'Idempotency-Key':key})
    assert post(body).status_code==409
    submitted=transition(access,request,'submit','worker',assessment_id=source['assessment_id'],assessment_version=1).json()
    approved=transition(access,submitted,'approve').json()
    r=post(body);assert r.status_code==201,r.text
    report=r.json();assert report['selection_count']==1 and report['risk_item_count']==1
    assert report['official_template_confirmed'] is False and report['state']=='draft'
    assert report['selections'][0]['approved_request_version']==approved['version']
    assert post(body).json()==report
    assert post({**body,'title':'changed'}).status_code==409
    assert post(body,who='worker').status_code==403
    assert post({**body,'approved_request_ids':[request['work_id']]*2},key='duplicate-select-0001').status_code==422
    assert post({**body,'approved_request_ids':['absent']},key='missing-select-0001').status_code==404
    path='/api/v1/assessment-reports/'+report['work_id']
    assert c.get(path,headers=auth(tokens,'worker')).status_code==403
    assert c.get('/api/v1/assessment-reports',headers=auth(tokens)).json()['items'][0]['work_id']==report['work_id']
    assert c.get(path+'/export.csv?expected_version=1',headers=auth(tokens)).status_code==503
    monkeypatch.setenv('ASSESSMENT_CSV_EXPORT_ENABLED','1')
    r=c.get(path+'/export.csv?expected_version=1',headers=auth(tokens));assert r.status_code==200,r.text
    original_csv=r.text
    rows=list(csv.DictReader(io.StringIO(r.text.lstrip('\ufeff'))))
    assert len(rows)==1 and rows[0]['평가표ID']==source['assessment_id']
    assert rows[0]['보고서제목']==body['title'] and rows[0]['보고서설명']==body['commentary']
    amendment={'expected_version':1,'title':'synthetic amended','commentary':'new summary','correction_reason':'synthetic reason'}
    r=c.post(path+'/amendments',json=amendment,headers={**auth(tokens),'Idempotency-Key':'report-amend-0001'})
    assert r.status_code==200,r.text
    assert r.json()['version']==2 and r.json()['selections']==report['selections']
    assert c.get(path+'/revisions/1',headers=auth(tokens)).json()==report
    assert c.get(path+'/export.csv?expected_version=1',headers=auth(tokens)).text==original_csv
    amended_csv=c.get(path+'/export.csv?expected_version=2',headers=auth(tokens)).text
    amended_row=list(csv.DictReader(io.StringIO(amended_csv.lstrip('\ufeff'))))[0]
    assert amended_row['보고서제목']=='synthetic amended' and amended_row['보고서설명']=='new summary'
    assert backup_snapshot(c.app.state.repository.db)['hashes']==before

def test_csv_formula_protection_and_provisional_format():
    from app.assessment_reports import safe_cell
    for text in ('=1+1','+1','-1','@SUM(A1)','  =1','\t1','\r1','\n1'):
        assert safe_cell(text).startswith("'")
    assert safe_cell('normal')=='normal' and safe_cell(None)==''


def test_legacy_export_format_does_not_change_after_new_format_introduction():
    from app.assessment_reports import csv_content,LEGACY_FORMAT
    report={'work_id':'r','version':1,'format':LEGACY_FORMAT,'title':'not in legacy','commentary':'not in legacy',
        'selections':[{'request_id':'q','approved_request_version':4,'assessment':{
            'assessment_id':'a','version':1,'site_id':'s','title':'original','tasks':[{'name':'t',
                'risk_items':[{'risk_item_id':'risk','hazard':'h','measures':[]}]}]}}]}
    rows=list(csv.reader(io.StringIO(csv_content(report).lstrip('\ufeff'))))
    assert len(rows[0])==15 and '보고서설명' not in rows[0]
    assert rows[1]==['r','1','q','4','a','1','s','original','t','risk','h','','','',LEGACY_FORMAT]
