import io
import json
import hashlib
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
sys.path.append(str(Path(__file__).resolve().parents[2]/'backend'))
from fastapi.testclient import TestClient
from pptx import Presentation
from tbm_reference_mvp.service import create_app

class Provider:
    model = 'test-only'
    async def json_chat(self, *args):
        if 'items' in args[1]:
            return json.dumps({'item_ids':['official-p4-item1']})
        return json.dumps({'proposals':[{'field':'work_text','quote':'지게차 운반'}, {'field':'weather','quote':'없는 날씨'}]})

class Workflow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        source = dict(id='official-p4', document_id='official', title='공식 점검표', publisher='고용노동부', page=4,
            tag='지게차', kind='자율점검', text='1. 지게차 운전 자격을 확인했습니까?', raw_page='원문 페이지',
            text_sha256=hashlib.sha256('1. 지게차 운전 자격을 확인했습니까?'.encode()).hexdigest(),
            pdf_sha256='a'*64, source_url='https://www.korea.kr/', license='텍스트 KOGL1', limitation='현장 검토 필요')
        corpus=Path(self.tmp.name)/'corpus.json'
        corpus.write_text(json.dumps([source]),encoding='utf-8')
        self.app=create_app(db_url='sqlite:///'+str(Path(self.tmp.name)/'test.db'), corpus_path=corpus,provider=Provider(),testing=True,
            team_host='test.tailnet.ts.net:8443',team_users={'owner@example.com','front@example.com','analyst@example.com'})
        self.client=TestClient(self.app)
        self.headers={'X-TBM-Token':self.client.get('/api/status').json()['token']}
        self.data=dict(title='지게차 TBM',work_date='2026-11-16',work_text='지게차 운반',reference_ids=['official-p4'],conditions_confirmed=True)
        preview=self.post('preview',self.data).json()
        self.save={**self.data,'preview_id':preview['preview_id'],'reviewed':True,'review_text':'자격 확인 질문을 공유합니다. 현장 조치 완료 여부는 미확인.', 'expected_version':0,'request_id':'request-0001'}

    def tearDown(self):
        self.client.close();self.app.state.engine.dispose();self.tmp.cleanup()

    def post(self,path,data):return self.client.post('/api/'+path,json=data,headers=self.headers)

    def test_real_roundtrip_revision_and_pptx_provenance(self):
        response=self.post('documents',self.save)
        self.assertEqual(response.status_code,200,response.text)
        saved=response.json();self.assertFalse(saved['meeting_completed'])
        self.assertEqual(self.post('documents',self.save).json(),saved)
        new={**self.save,'document_id':saved['tbm_id'],'expected_version':1,'request_id':'request-0002','review_text':'수정한 진행자 교육 내용'}
        self.assertEqual(self.post('documents',new).json()['version'],2)
        stale={**new,'request_id':'request-0003'}
        self.assertEqual(self.post('documents',stale).status_code,409)
        old=self.client.get('/api/documents/'+saved['tbm_id']+'?version=1').json()
        self.assertEqual(old['education']['sections'][1]['text'],self.save['review_text'])
        raw=self.client.get('/api/documents/'+saved['tbm_id']+'/export.pptx?version=1')
        self.assertEqual(raw.status_code,200)
        deck=Presentation(io.BytesIO(raw.content));text=''.join(s.text for slide in deck.slides for s in slide.shapes if s.has_text_frame)
        self.assertIn(self.save['review_text'],text)
        self.assertIn('https://www.korea.kr/',text)
        notes=''.join(slide.notes_slide.notes_text_frame.text for slide in deck.slides)
        self.assertIn('a'*64,notes);self.assertIn('"version": 1',notes)

    def test_source_mismatch_and_missing_source(self):
        self.assertTrue(self.post('search',{'work_text':'선반 물품 정리'}).json()['insufficient'])
        self.assertEqual(self.post('preview',{**self.data,'work_text':'선반 정리'}).status_code,422)
        self.assertEqual(self.post('preview',{**self.data,'reference_ids':['fake']}).status_code,422)
        self.assertEqual(self.post('preview',{**self.data,'reference_ids':['official-p4']*2}).status_code,422)

    def test_review_and_dates_and_token_required(self):
        self.assertEqual(self.post('documents',{**self.save,'reviewed':False}).status_code,422)
        self.assertEqual(self.post('preview',{**self.data,'conditions_confirmed':False}).status_code,422)
        self.assertEqual(self.post('preview',{**self.data,'work_date':'어제'}).status_code,422)
        self.assertEqual(self.client.post('/api/search',json={'work_text':'지게차'}).status_code,403)
        self.assertEqual(self.client.get('/api/status',headers={'Host':'attacker.example'}).status_code,403)
        self.assertEqual(self.client.get('/api/documents/missing/export.pptx?version=1').status_code,404)

    def test_fabricated_condition_is_removed(self):
        result=self.post('conditions',{'message':'지게차 운반'}).json()
        self.assertEqual(result['proposals'],[{'field':'work_text','quote':'지게차 운반'}])

    def test_idempotency_conflict_and_invalid_pptx_text(self):
        self.post('documents',self.save)
        self.assertEqual(self.post('documents',{**self.save,'review_text':'다른 내용'}).status_code,409)
        self.assertEqual(self.post('documents',{**self.save,'review_text':'bad\u0001text'}).status_code,422)

    def test_conditions_or_evidence_changed_after_preview(self):
        self.assertEqual(self.post('documents',{**self.save,'work_text':'지게차 야간 작업'}).status_code,409)
        self.assertEqual(self.post('documents',{**self.save,'preview_id':'missing-preview'}).status_code,409)
        self.assertTrue(self.post('search',{'work_text':'손수레와 롤테이너 운반'}).json()['insufficient'])
        self.assertEqual(self.post('conditions',{'message':'x'*2001}).status_code,422)

    def test_model_failure_is_not_reported_as_success(self):
        original=Provider.json_chat
        async def fail(*args):raise ValueError('test model failure')
        Provider.json_chat=fail
        try:
            self.assertEqual(self.post('preview',self.data).status_code,502)
            self.assertEqual(self.post('conditions',{'message':'지게차 운반'}).status_code,502)
            self.assertEqual(self.client.get('/api/documents').json(),[])
        finally:Provider.json_chat=original

    def test_approved_team_accounts_and_unapproved_requests(self):
        host={'Host':'test.tailnet.ts.net:8443'}
        self.assertEqual(self.client.get('/api/status',headers=host).status_code,403)
        self.assertEqual(self.client.get('/api/status',headers={**host,'Tailscale-User-Login':'outsider@example.com'}).status_code,403)
        for login in ('owner@example.com','front@example.com','analyst@example.com'):
            headers={**host,'Tailscale-User-Login':login}
            status=self.client.get('/api/status',headers=headers)
            self.assertEqual(status.status_code,200)
            token=status.json()['token']
            self.assertEqual(self.client.post('/api/search',headers={**headers,'X-TBM-Token':token,'Origin':'https://test.tailnet.ts.net:8443'},json={'work_text':'지게차 운반'}).status_code,200)
            self.assertEqual(self.client.post('/api/search',headers={**headers,'X-TBM-Token':token,'Origin':'https://attacker.example'},json={'work_text':'지게차 운반'}).status_code,403)

if __name__=='__main__':unittest.main()
