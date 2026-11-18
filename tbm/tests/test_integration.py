import io
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_workflow as workflow
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response
from fastapi.testclient import TestClient
from pptx import Presentation
from tbm_reference_mvp.integration import compose_service


class IntegratedWorkflow(unittest.TestCase):
    def setUp(self):
        self.fixture = workflow.Workflow('test_generic_work_dialogue_to_saved_pptx')
        self.fixture.setUp()
        main = FastAPI()
        @main.get('/')
        @main.get('/assessment/new')
        def index():
            return HTMLResponse('<html><head><title>Existing</title></head><body>existing assessment UI</body></html>')
        @main.get('/api/v1/synthetic')
        def read(): return {'original': True}
        @main.post('/api/v1/synthetic')
        def save(body: dict): return body
        @main.get('/api/v1/export')
        def export(): return Response(b'unchanged-file', headers={'Content-Disposition':'attachment; filename=original.xlsx'})
        @main.get('/assets/original.js')
        def js(): return Response(b'original JS', media_type='application/javascript')
        self.client = TestClient(compose_service(main, self.fixture.app))
        self.client.__enter__()
        self.token = {'X-TBM-Token': self.client.get('/tbm/api/status').json()['token']}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.fixture.tearDown()

    def test_react_tbm_document_is_local_without_redirect_or_injection(self):
        main=FastAPI()
        @main.get('/')
        @main.get('/tbm')
        @main.get('/tbm/')
        def index():
            return HTMLResponse('<html><head></head><body>React TBM root</body></html>')
        with TestClient(compose_service(main,self.fixture.app,react_tbm=True)) as client:
            for path in ('/tbm','/tbm/','/'):
                response=client.get(path,follow_redirects=False)
                self.assertEqual(response.status_code,200)
                self.assertIn('React TBM root',response.text)
                self.assertNotIn('main-navigation.js',response.text)
                self.assertNotIn('location',response.headers)
            status=client.get('/tbm/api/status')
            self.assertEqual(status.status_code,200)
            self.assertIn('token',status.json())
            self.assertEqual(client.post('/tbm/api/search',json={'work_text':'synthetic'}).status_code,403)

    def test_reference_measurement_context_is_revision_bound_and_legacy_replay_compatible(self):
        from tbm_reference_mvp.service import Save,save_fingerprint,fingerprint
        old=Save(**self.fixture.save)
        legacy=old.model_dump(mode='json');legacy.pop('measurement_context')
        self.assertEqual(save_fingerprint(old),fingerprint(legacy))
        context={'attempt_id':'synthetic-attempt','flow_version':'tbm-reference-v1-verification','ui_version':'synthetic-ui'}
        body={**self.fixture.save,'measurement_context':context}
        saved=self.client.post('/tbm/api/documents',headers=self.token,json=body)
        self.assertEqual(saved.status_code,200,saved.text)
        doc=saved.json();self.assertEqual(doc['measurement_context'],context)
        path='/tbm/api/documents/'+doc['tbm_id']+'/measurement-context'
        result=self.client.get(path,params={'version':doc['version']}).json()
        self.assertEqual(result['measurement_context'],context)
        self.assertFalse(result['approval_verified']);self.assertFalse(result['actor_ownership_verified'])
        self.assertIsNone(result['preparation_activity_seconds'])
        self.assertEqual(self.client.post('/tbm/api/documents',headers=self.token,json=body).json(),doc)
        self.assertEqual(self.client.post('/tbm/api/documents',headers=self.token,
            json={**body,'measurement_context':{**context,'attempt_id':'changed'}}).status_code,409)
        self.assertEqual(self.client.post('/tbm/api/documents',headers=self.token,
            json={**body,'measurement_context':{**context,'attempt_id':'private text not allowed'}}).status_code,422)

    def test_existing_ui_api_assets_and_download_are_preserved(self):
        for path in ('/', '/assessment/new'):
            response = self.client.get(path)
            self.assertIn('existing assessment UI', response.text)
            self.assertIn('/tbm/assets/main-navigation.js', response.text)
            self.assertNotIn('/tbm/assets/service-bridge.js', response.text)
            self.assertEqual(int(response.headers['content-length']), len(response.content))
        self.assertEqual(self.client.get('/api/v1/synthetic').json(), {'original': True})
        self.assertEqual(self.client.post('/api/v1/synthetic', json={'keep':'value'}).json(), {'keep':'value'})
        self.assertEqual(self.client.get('/assets/original.js').content, b'original JS')
        self.assertEqual(self.client.get('/api/v1/export').content, b'unchanged-file')

    def test_tbm_mount_assets_and_revision_export(self):
        redirect = self.client.get('/tbm?from=menu', follow_redirects=False)
        self.assertEqual(redirect.headers['location'], '/tbm/?from=menu')
        html = self.client.get('/tbm/').text
        self.assertIn('href="assets/style.css"', html)
        self.assertIn('source-review', html)
        for path in ('/tbm/assets/app.js', '/tbm/assets/style.css', '/tbm/assets/main-navigation.js'):
            self.assertEqual(self.client.get(path).status_code, 200)
        preview = self.client.post('/tbm/api/preview', headers=self.token, json=self.fixture.data).json()
        basis = preview['review_basis']
        self.assertFalse(basis['insufficient'])
        self.assertFalse(basis['implementation_confirmed'])
        self.assertEqual(basis['references'][0]['text'], '1. 지게차 운전 자격을 확인했습니까?')
        saved = self.client.post('/tbm/api/documents', headers=self.token,
            json={**self.fixture.save, 'preview_id':preview['preview_id']}).json()
        self.assertEqual(saved['review_basis'], basis)
        file = self.client.get('/tbm/api/documents/'+saved['tbm_id']+'/export.pptx?version=1')
        self.assertEqual(file.status_code, 200)
        deck = Presentation(io.BytesIO(file.content))
        notes = ''.join(s.notes_slide.notes_text_frame.text for s in deck.slides)
        self.assertIn('review_basis', notes)
        self.assertIn('implementation_confirmed', notes)
        self.assertFalse(saved['meeting_completed'])

    def test_mounted_review_missing_evidence_and_changed_conditions(self):
        general = {**self.fixture.data, 'work_text':'선반 정리', 'reference_ids':['overview']}
        preview = self.client.post('/tbm/api/preview', headers=self.token, json=general).json()
        self.assertTrue(preview['review_basis']['insufficient'])
        changed = {**self.fixture.save, 'preview_id':preview['preview_id']}
        self.assertEqual(self.client.post('/tbm/api/documents', headers=self.token, json=changed).status_code, 409)
        self.assertEqual(self.client.post('/tbm/api/search',json={'work_text':'지게차 운반'}).status_code,403)

    def test_integrated_host_keeps_existing_identity_and_origin_checks(self):
        # Same-origin 443 is opt-in; unapproved hosts/users and cross-origin writes remain denied.
        from tbm_reference_mvp.service import create_app
        app = create_app(db_url='sqlite:///'+str(Path(self.fixture.tmp.name)/'integrated.db'),
            corpus_path=Path(self.fixture.tmp.name)/'corpus.json', provider=workflow.Provider(), testing=True,
            team_host='test.tailnet.ts.net', team_users={'owner@example.com'})
        with TestClient(app) as client:
            host={'Host':'test.tailnet.ts.net'}
            self.assertEqual(client.get('/api/status',headers=host).status_code,403)
            approved={**host,'Tailscale-User-Login':'owner@example.com'}
            token=client.get('/api/status',headers=approved).json()['token']
            headers={**approved,'X-TBM-Token':token,'Origin':'https://test.tailnet.ts.net'}
            self.assertEqual(client.post('/api/search',headers=headers,json={'work_text':'지게차 운반'}).status_code,200)
            self.assertEqual(client.post('/api/search',headers={**headers,'Origin':'https://other.example'},json={'work_text':'지게차 운반'}).status_code,403)
        app.state.engine.dispose()

    def test_real_existing_gateway_auth_and_upstream_are_not_bypassed(self):
        import httpx
        from app.team_gateway import make_gateway, GatewaySettings
        dist=Path(self.fixture.tmp.name)/'dist'
        dist.mkdir()
        (dist/'index.html').write_text('<html><head></head><body>existing UI</body></html>')
        def upstream(request):
            self.assertEqual(request.headers['X-Project-Key'], 's'*40)
            return httpx.Response(200,json={'unchanged_upstream':True})
        main=make_gateway(GatewaySettings(public_origin='https://test.tailnet.ts.net',
            api_origin='http://127.0.0.1:8000',project_key='s'*40,
            allowed_logins=['owner@example.com'],dist=dist),transport=httpx.MockTransport(upstream))
        with TestClient(compose_service(main,self.fixture.app),client=('127.0.0.1',50000)) as client:
            approved={'Host':'test.tailnet.ts.net','Tailscale-User-Login':'owner@example.com'}
            self.assertEqual(client.get('/').status_code,403)
            self.assertEqual(client.get('/',headers={**approved,'Tailscale-User-Login':'outsider@example.com'}).status_code,403)
            response=client.get('/',headers=approved)
            self.assertEqual(response.status_code,200)
            self.assertIn('/tbm/assets/main-navigation.js',response.text)
            self.assertEqual(client.get('/api/v1/ready',headers=approved).json(),{'unchanged_upstream':True})
            self.assertEqual(client.post('/api/v1/assessments',headers={**approved,'Origin':'https://attacker.example'},json={}).status_code,403)
