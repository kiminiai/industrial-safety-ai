"""Verify selected-form save/edit/export on team HTTPS with synthetic records.

Requires private existing role accounts. Creates one labelled site/assessment,
retains three immutable revisions and writes private output; sends no reminders.
"""
import argparse
import copy
import hashlib
import io
import json
from pathlib import Path
import secrets
from urllib.parse import urlsplit

import httpx
import openpyxl

from app.assessment_export import TEMPLATE_VERSION
from app.company_assessment_export import FORM_SHEET
from scripts.check_role_login import checked, load_accounts, write_headers


def verify(client, headers, output):
    capabilities = checked(client.get('/api/v1/capabilities'))
    assert capabilities['assessment_excel']['template'] == TEMPLATE_VERSION
    name = '[양식 API 합성 검증] ' + secrets.token_hex(5)
    site = checked(client.post('/api/v1/sites', headers=write_headers(headers['worker']),
                               json={'name': name}), 201)
    risks = []
    for index, level in enumerate(['상', '중', '하', '판정 보류', '중']):
        risks.append({'hazard': f'[합성 {index+1}] 통로에서 대차와 작업자 접촉 가능',
            'current_measures': '합성 현재 조치\n통로 표시 확인', 'current_risk_level': level,
            'expected_risk_level': '미평가', 'assignee_name': '합성 담당', 'assignee_department': '검증 부서',
            'due_date': '2026-11-20', 'completed_date': None,
            'measures': [{'text': '합성 검토 대책: 통로 구분 여부를 확인한다.'}]})
    risks[-1]['hazard'] = '긴 내용 보존 확인\n' * 150
    payload = {'site_id': site['site_id'], 'title': name, 'assessment_date': '2026-11-19',
               'author_name': '합성 작성자', 'document_state': 'draft',
               'tasks': [{'name': '합성 물품 운반', 'description': '합성 작업 내용',
                          'conditions': '합성 조건: 작업자와 대차가 같은 통로 사용', 'risk_items': risks}]}
    first = checked(client.post('/api/v1/assessments', headers=write_headers(headers['worker']), json=payload), 201)
    route = '/api/v1/assessments/' + first['assessment_id']
    checked(client.get(route+'/export.xlsx',headers=headers['admin'],params={'expected_version':1}),409)
    saved_payload = {**payload, 'document_state':'saved', 'expected_version':1}
    second = checked(client.put(route, headers=write_headers(headers['worker']),json=saved_payload))
    assert second['version'] == 2 and second['document_state'] == 'saved'

    def export(document, role, filename):
        response = client.get(route+'/export.xlsx',headers=headers[role],params={'expected_version':document['version']})
        assert response.status_code == 200
        assert response.headers['X-Assessment-Template'] == TEMPLATE_VERSION
        book = openpyxl.load_workbook(io.BytesIO(response.content))
        try:
            assert book.sheetnames == [FORM_SHEET,'평가표','입력확인']
            sheet = book[FORM_SHEET]
            expected = document['tasks'][0]['risk_items']
            for index in range(4):
                assert sheet.cell(index+7,2).value == expected[index]['hazard']
                marks = [sheet.cell(index+7,c).value for c in (4,5,6)]
                assert marks == [['●',None,None],[None,'●',None],[None,None,'●'],[None,None,None]][index]
            assert ''.join(sheet.cell(r,2).value or '' for r in range(11,sheet.max_row+1)) == expected[4]['hazard']
            assert all(sheet.cell(r,c).value is None for r in range(7,sheet.max_row+1) for c in (9,12))
            assert sheet['K2'].value is sheet['L2'].value is None
            assert book['평가표']['C7'].value == payload['tasks'][0]['conditions']
            assert sheet.page_setup.orientation == 'landscape' and sheet.print_title_rows == '$1:$6'
            assert all(v.height <= 296 for r,v in sheet.row_dimensions.items() if r>=7)
            assert sheet.max_row>12 and '$L$'+str(sheet.max_row) in str(sheet.print_area)
            body_rows=sheet.max_row-6
        finally:
            book.close()
        (output/filename).write_bytes(response.content)
        return {'filename':filename,'sha256':hashlib.sha256(response.content).hexdigest(),
                'version':document['version'],'body_rows':body_rows,'role':role}

    files=[export(second,'admin','saved-v2.xlsx')]
    changed=copy.deepcopy(saved_payload)
    changed['expected_version']=2
    changed['tasks'][0]['risk_items'][0]['hazard']='[수정 저장] 변경한 위험요인 출력 확인'
    third=checked(client.put(route,headers=write_headers(headers['worker']),json=changed))
    assert third['version']==3
    checked(client.get(route+'/export.xlsx',headers=headers['admin'],params={'expected_version':2}),409)
    checked(client.get(route+'/export.xlsx',headers=headers['worker'],params={'expected_version':3}),403)
    files += [export(third,'admin','saved-v3.xlsx'),export(third,'developer','developer-v3.xlsx')]
    assert checked(client.get(route+'/revisions/1',headers=headers['worker']))==first
    assert checked(client.get(route+'/revisions/2',headers=headers['worker']))==second
    assert checked(client.get(route,headers=headers['worker']))==third
    (output/'saved-v3.json').write_text(json.dumps(third,ensure_ascii=False,indent=2),encoding='utf-8')
    return {'completed':True,'backend_commit':capabilities['backend_commit'],'template':TEMPLATE_VERSION,
            'assessment_id':third['assessment_id'],'site_id':site['site_id'],
            'saved_and_updated':True,'immutable_v1_v2_preserved':True,'draft_export_status':409,
            'stale_export_status':409,'worker_export_status':403,'developer_export_status':200,
            'long_text_preserved':True,'budget_and_signatures_empty':True,'files':files,
            'notifications_sent':False,'browser_ui_tested':False,'safety_quality_verified':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin',required=True)
    parser.add_argument('--accounts',action='append',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    parsed=urlsplit(args.origin)
    if (parsed.scheme!='https' or not (parsed.hostname or '').endswith('.ts.net') or
        parsed.path or parsed.username or parsed.query or parsed.fragment or parsed.port):
        raise ValueError('Use the team HTTPS origin.')
    accounts=load_accounts(args.accounts)
    args.output_dir.mkdir(parents=True,exist_ok=False)
    headers={}
    with httpx.Client(base_url=args.origin,headers={'Origin':args.origin},timeout=60,trust_env=False) as client:
        try:
            for role in ('admin','worker','developer'):
                account=next(a for a in accounts if a['role']==role)
                login=checked(client.post('/api/v1/auth/login',json={k:account[k] for k in ('username','password','role')}))
                headers[role]={'Authorization':'Bearer '+login['access_token']}
            report=verify(client,headers,args.output_dir)
        finally:
            for header in headers.values():
                checked(client.post('/api/v1/auth/logout',headers=header))
        for header in headers.values():
            checked(client.get('/api/v1/auth/me',headers=header),401)
    report['sessions_revoked']=True
    (args.output_dir/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()
