import httpx
from scripts.check_integration import inspect_team_stack


def test_team_preflight_reports_mismatched_corpus_and_missing_routes_without_writes():
    observed=[]
    def server(request):
        observed.append((request.method,request.url.host,request.url.path,request.headers.get('X-Project-Key')))
        if request.url.path=='/ready': return httpx.Response(200,json={'status':'ready'})
        if request.url.path=='/openapi.json': return httpx.Response(200,json={'paths':{}})
        search={'engine':'e5','model_revision':'rev','analysis_commit':'abc','embedding_sha256':'embedding',
                'corpus_sha256':'different' if request.url.host=='ui.test' else 'corpus'}
        return httpx.Response(200,json={'storage':'mysql','search':search,'risk_candidates':{'enabled':True},
            'assessment_excel':{'enabled':True},'assessment_csv':{'enabled':True},'field_observations':{'enabled':True},
            'model_status':{'configured':True},'tbm_preparation':{'pptx':True,'conversational_input':True}})
    with httpx.Client(base_url='https://direct.test',transport=httpx.MockTransport(server)) as api, \
         httpx.Client(base_url='https://ui.test',transport=httpx.MockTransport(server)) as ui:
        result=inspect_team_stack(api,ui,'test-only')
    assert not result['ready'] and result['checks']['matching_search_identity']=='mismatch'
    assert result['checks']['api_routes']=='missing' and not result['model_inference_tested']
    assert all(method=='GET' for method,host,path,header in observed)
    assert all(header is None for method,host,path,header in observed if host=='ui.test')


def test_team_preflight_handles_unavailable_backend_and_html_proxy():
    def server(request):return httpx.Response(200,text='<html>unconfigured proxy</html>')
    with httpx.Client(base_url='https://test.invalid',transport=httpx.MockTransport(server)) as client:
        result=inspect_team_stack(client,client,'test-only')
    assert not result['ready'] and result['checks']['ui_api_proxy']!='ok'
