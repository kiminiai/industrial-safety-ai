"""Verify private initial admin/worker accounts over actual team HTTPS; redact credentials."""
import argparse,json,secrets
from pathlib import Path
from datetime import datetime,timedelta,timezone
import httpx


def main():
    p=argparse.ArgumentParser();p.add_argument('--runtime-dir',required=True,type=Path);p.add_argument('--origin',required=True);p.add_argument('--output',required=True,type=Path)
    p.add_argument('--verify-workflow',action='store_true',help='Create clearly named verification records and check role-specific exports')
    args=p.parse_args()
    from urllib.parse import urlsplit
    parsed=urlsplit(args.origin)
    if parsed.scheme!='https' or not (parsed.hostname or '').endswith('.ts.net') or parsed.path or parsed.username or parsed.query or parsed.fragment or parsed.port:
        raise ValueError('Use team HTTPS origin')
    private=json.loads((args.runtime_dir/'login-accounts.json').read_text(encoding='utf-8'))
    workflow=None
    with httpx.Client(base_url=args.origin,headers={'Origin':args.origin},trust_env=False,timeout=60) as c:
        for account in private['accounts']:
            role=account['role'];body={k:account[k] for k in ('username','password','role')}
            response=c.post('/api/v1/auth/login',json=body);assert response.status_code==200,response.status_code
            login=response.json();assert login['user']['role']==role
            assert response.headers['cache-control']=='no-store'
            h={'Authorization':'Bearer '+login['access_token']}
            assert c.get('/api/v1/auth/me',headers=h).json()['user_id']==account['user_id']
            assert c.get('/api/v1/sites',headers=h).status_code==200
            assert c.get('/api/v1/admin/overview',headers=h).status_code==(200 if role=='admin' else 403)
            workspace=c.get('/api/v1/workspace',headers=h).json()
            assert workspace['permissions']['manage_users']==(role=='admin')
            assert workspace['permissions']['assessment_export']==(role=='admin')
            if role=='worker':
                assert c.post('/api/v1/auth/login',json={**body,'role':'admin'}).status_code==401
                assert c.post('/api/v1/admin/users',headers=h,json={'username':'forbidden-test','password':'synthetic-test-password','display_name':'test','role':'admin'}).status_code==403
            assert c.post('/api/v1/auth/logout',headers=h).status_code==200
            assert c.get('/api/v1/auth/me',headers=h).status_code==401
        assert c.get('/api/v1/auth/me',headers={'Authorization':'Bearer invalid'}).status_code==401
        assert c.get('/api/v1/auth/me').status_code==200
        assert c.get('/api/v1/capabilities').json()['user_access']['workflow_enforced'] is True
        if args.verify_workflow:
            headers={}
            def checked(response,status=200):
                assert response.status_code==status,response.status_code
                return response.json()
            try:
                for account in private['accounts']:
                    login=checked(c.post('/api/v1/auth/login',json={k:account[k] for k in ('username','password','role')}))
                    headers[account['role']]={'Authorization':'Bearer '+login['access_token']}
                worker,admin=headers['worker'],headers['admin']
                name='[로그인 검증] worker-admin '+secrets.token_hex(5)
                search=checked(c.post('/api/v1/search/risk-candidates',headers=worker,json={'query':'물류센터 수동 대차 운반 작업'}))
                assert search['search_identity']['engine']=='e5' and search['items']
                candidate=search['items'][0]
                site=checked(c.post('/api/v1/sites',headers=worker,json={'name':name}),201)
                document=checked(c.post('/api/v1/assessments',headers={**worker,'Idempotency-Key':'login-check-'+secrets.token_hex(12)},json={
                    'site_id':site['site_id'],'title':name,'document_state':'saved',
                    'tasks':[{'name':'권한 연결 시험','description':'실제 현장이 아닌 역할별 기능 검증',
                        'risk_items':[{'hazard':candidate['metadata']['risk_factor'],'catalog_id':candidate['catalog_id'],
                            'current_measures':'[시험 입력] 로그인 검증용 조치'}]}]}),201)
                route='/api/v1/assessments/'+document['assessment_id']
                assert checked(c.get(route,headers=worker))==document
                output=args.output.parent/'role-workflow';output.mkdir(parents=True,exist_ok=True)
                for extension in ('xlsx','csv'):
                    path=route+'/export.'+extension
                    assert c.get(path,headers=worker,params={'expected_version':document['version']}).status_code==403
                    response=c.get(path,headers=admin,params={'expected_version':document['version']})
                    assert response.status_code==200 and response.content
                    (output/('assessment.'+extension)).write_bytes(response.content)
                    if extension=='csv':assert name in response.content.decode('utf-8-sig')
                    else:
                        from io import BytesIO
                        import openpyxl
                        book=openpyxl.load_workbook(BytesIO(response.content),read_only=True)
                        try:assert any(name==cell for sheet in book for row in sheet.values for cell in row)
                        finally:book.close()
                tbm=checked(c.post('/api/v1/tbm/preparations',headers={**worker,'Idempotency-Key':'login-check-'+secrets.token_hex(12)},json={
                    'site_id':site['site_id'],'title':name+' TBM','work_text':'역할별 TBM 출력 연결 시험',
                    'work_date':datetime.now(timezone(timedelta(hours=9))).date().isoformat(),
                    'reference_chunk_ids':[candidate['citation_chunk_id']],
                    'assessment_reference':{'assessment_id':document['assessment_id'],'version':document['version']}}),201)
                tbm_route='/api/v1/tbm/preparations/'+tbm['tbm_id']
                education=checked(c.post(tbm_route+'/education',headers={**worker,'Idempotency-Key':'login-check-'+secrets.token_hex(12)},json={'expected_version':tbm['version']}))
                response=c.get(tbm_route+'/education.pptx',headers=worker,params={'version':education['version']})
                assert response.status_code==200
                pptx=output/'worker-tbm.pptx';pptx.write_bytes(response.content)
                from scripts.check_tbm_download import checked_pages
                pages=checked_pages(pptx,education)
                workflow={'worker_search_save_and_retrieve':True,'worker_excel_csv_denied':True,
                    'admin_excel_csv_downloaded':True,'worker_tbm_pptx_verified':True,'pptx_pages':pages,
                    'assessment_id':document['assessment_id'],'tbm_id':tbm['tbm_id']}
            finally:
                for h in headers.values():assert c.post('/api/v1/auth/logout',headers=h).status_code==200
    report={'completed':True,'database':private['database'],'roles_verified':['admin','worker'],
        'worker_admin_escalation_blocked':True,'revoked_tokens_rejected':True,'tailnet_fallback_on_invalid_token':False,
        'legacy_team_access_preserved':True,'passwords_logged':False,'workflow':workflow}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))


if __name__=='__main__':main()
