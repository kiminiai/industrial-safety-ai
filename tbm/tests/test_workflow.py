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
        if args[1].get('task')=='select_work_safety_actions':
            return json.dumps({'action_ids':[next(iter(args[1]['actions']))]})
        if args[1].get('task')=='draft_work_briefing_card':
            return json.dumps({'stage':'작업 전 점검','unsafe_condition':'작업 전 점검이 누락되면','consequence':'사고가 발생할 수 있습니다.',
                'action_id':next(iter(args[1]['selected_actions'])),
                'check_target':args[2]['properties']['check_target']['enum'][0]})
        if args[1].get('task')=='audit_conditional_risk':
            return json.dumps({'checks':[{'card_index':i,'supported':True,'reason':'Synthetic test fixture only'} for i,_ in enumerate(args[1]['cards'])]})
        if 'available_reference_topics' in args[1]:
            return json.dumps({'candidate':'지게차','quote':args[1]['description']})
        if 'missing_condition' in args[1]:
            questions={'equipment':'어떤 장비를 사용하거나 수작업으로 진행하시나요?',
                'method':'어떤 물품을 어떤 방법으로 적재하시나요?',
                'surroundings':'작업 장소와 주변 보행자 동선은 어떤가요?'}
            return json.dumps({'question':questions[args[1]['missing_condition']]})
        if 'items' in args[1]:
            return json.dumps({'item_ids':[next(iter(args[1]['items']))]})
        return json.dumps({'proposals':[{'field':'work_text','quote':'지게차 운반'}, {'field':'weather','quote':'없는 날씨'}]})

class Workflow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        source = dict(id='official-p4', document_id='official', title='공식 점검표', publisher='고용노동부', page=4,
            tag='지게차', kind='자율점검', text='1. 지게차 운전 자격을 확인했습니까?', raw_page='원문 페이지',
            text_sha256=hashlib.sha256('1. 지게차 운전 자격을 확인했습니까?'.encode()).hexdigest(),
            pdf_sha256='a'*64, source_url='https://www.korea.kr/', license='텍스트 KOGL1', limitation='현장 검토 필요')
        corpus=Path(self.tmp.name)/'corpus.json'
        overview={**source,'id':'overview','tag':'TBM','kind':'진행기준','page':1,
            'text':'작업내용과 안전한 작업방법을 확인하고 논의·공유하는 활동입니다.'}
        overview['text_sha256']=hashlib.sha256(overview['text'].encode()).hexdigest()
        corpus.write_text(json.dumps([source,overview]),encoding='utf-8')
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

    def test_generation_timeout_does_not_save(self):
        from unittest.mock import patch
        import asyncio
        async def timed_out(awaitable, timeout):
            self.assertEqual(timeout,420)
            awaitable.close()
            raise asyncio.TimeoutError()
        with patch('tbm_reference_mvp.service.asyncio.wait_for',side_effect=timed_out):
            response=self.post('preview',self.data)
        self.assertEqual(response.status_code,504)
        self.assertEqual(self.client.get('/api/documents').json(),[])

    def test_retry_survives_removed_preview(self):
        from sqlalchemy import text
        saved=self.post('documents',self.save).json()
        with self.app.state.engine.begin() as conn:
            conn.execute(text('DELETE FROM tbm_mvp_previews'))
        self.assertEqual(self.post('documents',self.save).json(),saved)
        self.assertEqual(self.post('documents',{**self.save,'review_text':'changed'}).status_code,409)
        self.assertEqual(self.post('documents',{**self.save,'request_id':'another-request'}).status_code,409)

    def test_archive_restore_preserves_versions_and_export(self):
        saved=self.post('documents',self.save).json(); key=saved['tbm_id']
        path='documents/'+key
        response=self.post(path+'/archive',{'expected_version':1})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.post(path+'/archive',{'expected_version':1}).json(),response.json())
        self.assertEqual(self.client.get('/api/documents').json(),[])
        self.assertEqual(self.client.get('/api/documents?archived=true').json()[0]['id'],key)
        self.assertEqual(self.client.get('/api/'+path).json(),saved)
        self.assertEqual(self.client.get('/api/'+path+'/export.pptx?version=1').status_code,200)
        self.assertEqual(self.post(path+'/restore',{'expected_version':2}).status_code,409)
        self.assertEqual(self.client.post('/api/'+path+'/restore',json={'expected_version':1}).status_code,403)
        self.assertEqual(self.post(path+'/restore',{'expected_version':1}).status_code,200)
        self.assertEqual(self.client.get('/api/documents').json()[0]['id'],key)
        self.assertEqual(self.post('documents/missing/archive',{'expected_version':1}).status_code,404)

    def test_paginated_newest_list_and_legacy_unknown_dates(self):
        from sqlalchemy import text, event
        keys=[]
        for i in range(102):
            result=self.post('documents',{**self.save,'request_id':f'pagination-{i:04d}'})
            self.assertEqual(result.status_code,200,result.text)
            keys.append(result.json()['tbm_id'])
        first=self.client.get('/api/documents')
        self.assertEqual(len(first.json()),100)
        self.assertEqual(first.json()[0]['id'],keys[-1])
        self.assertEqual(first.headers['x-total-count'],'102')
        self.assertEqual(first.headers['x-next-offset'],'100')
        last=self.client.get('/api/documents?offset=100')
        self.assertEqual(len(last.json()),2)
        self.assertEqual(last.headers['x-has-more'],'false')
        self.assertFalse(set(r['id'] for r in first.json()) & set(r['id'] for r in last.json()))
        queries=[]
        def capture(*args):queries.append(args[2])
        event.listen(self.app.state.engine,'before_cursor_execute',capture)
        self.client.get('/api/documents')
        event.remove(self.app.state.engine,'before_cursor_execute',capture)
        self.assertEqual(len(queries),2)
        with self.app.state.engine.begin() as conn:
            conn.execute(text('DELETE FROM tbm_mvp_document_state WHERE document_id=:id'),{'id':keys[-1]})
        rows=self.client.get('/api/documents?offset=100').json()
        legacy=next(r for r in rows if r['id']==keys[-1])
        self.assertIsNone(legacy['created_at']);self.assertIsNone(legacy['last_saved_at'])
        self.assertEqual(self.client.get('/api/documents?limit=101').status_code,422)
        self.assertEqual(self.client.get('/api/documents?offset=-1').status_code,422)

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

    def test_reviewed_source_snapshot_survives_corpus_replacement(self):
        corpus=Path(self.tmp.name)/'corpus.json'
        corpus.write_text('[]',encoding='utf-8')
        replacement=create_app(db_url='sqlite:///'+str(Path(self.tmp.name)/'test.db'),
            corpus_path=corpus,provider=Provider(),testing=True)
        with TestClient(replacement) as client:
            token=client.get('/api/status').json()['token']
            response=client.post('/api/documents',json=self.save,headers={'X-TBM-Token':token})
            self.assertEqual(response.status_code,200,response.text)
            saved=response.json()
            self.assertEqual(saved['references'][0]['id'],'official-p4')
            self.assertIn('자격',saved['references'][0]['text'])
            export=client.get('/api/documents/'+saved['tbm_id']+'/export.pptx?version=1')
            self.assertEqual(export.status_code,200)
            notes=''.join(s.notes_slide.notes_text_frame.text for s in Presentation(io.BytesIO(export.content)).slides)
            self.assertIn('a'*64,notes)
        replacement.state.engine.dispose()

    def test_missing_or_tampered_preview_sources_require_regeneration(self):
        from sqlalchemy import text
        with self.app.state.engine.begin() as conn:
            raw=conn.execute(text('SELECT snapshot FROM tbm_mvp_previews WHERE id=:id'),{'id':self.save['preview_id']}).scalar_one()
            prepared=json.loads(raw)
            prepared['references'][0]['text']='다른 자료로 교체된 내용'
            conn.execute(text('UPDATE tbm_mvp_previews SET snapshot=:snapshot WHERE id=:id'),
                         {'id':self.save['preview_id'],'snapshot':json.dumps(prepared)})
        self.assertEqual(self.post('documents',self.save).status_code,409)
        with self.app.state.engine.begin() as conn:
            prepared.pop('references')
            conn.execute(text('UPDATE tbm_mvp_previews SET snapshot=:snapshot WHERE id=:id'),
                         {'id':self.save['preview_id'],'snapshot':json.dumps(prepared)})
        self.assertEqual(self.post('documents',self.save).status_code,409)

    def test_old_saved_unsupported_breakage_is_not_exported_again(self):
        from sqlalchemy import text
        saved=self.post('documents',self.save).json()
        saved['lesson']['version']='tbm-rag-composition-v2'
        saved['lesson']['cards'][0]['scenario']='지게차가 부서져 작업자가 부상당할 수 있습니다.'
        with self.app.state.engine.begin() as conn:
            conn.execute(text('UPDATE tbm_mvp_revisions SET snapshot=:snapshot WHERE id=:id AND version=1'),
                         {'id':saved['tbm_id'],'snapshot':json.dumps(saved)})
        response=self.client.get('/api/documents/'+saved['tbm_id']+'/export.pptx?version=1')
        self.assertEqual(response.status_code,422)

    def test_review_and_dates_and_token_required(self):
        self.assertEqual(self.post('documents',{**self.save,'reviewed':False}).status_code,422)
        self.assertEqual(self.post('preview',{**self.data,'conditions_confirmed':False}).status_code,422)
        self.assertEqual(self.post('preview',{**self.data,'work_date':'어제'}).status_code,422)
        self.assertEqual(self.client.post('/api/search',json={'work_text':'지게차'}).status_code,403)
        self.assertEqual(self.client.get('/api/status',headers={'Host':'attacker.example'}).status_code,403)
        self.assertEqual(self.client.get('/api/documents/missing/export.pptx?version=1').status_code,404)

    def test_frontend_476afab_generated_draft_save_preserves_unreviewed_state(self):
        self.assertEqual(self.client.get('/api/status').json()['save_contract'],'tbm-generated-draft-476afab-v1')
        data={**self.save,'reviewed':False,'review_text':'','request_id':'frontend-476afab-draft'}
        response=self.post('documents',data)
        self.assertEqual(response.status_code,200,response.text)
        saved=response.json()
        self.assertFalse(saved['reviewed']);self.assertFalse(saved['meeting_completed'])
        self.assertEqual(saved['review_status'],'not_reviewed')
        self.assertEqual(saved['education']['mode'],'generated_draft')
        self.assertEqual(saved['education']['sections'][1]['text'],saved['original_review_text'])
        self.assertEqual(self.post('documents',data).json(),saved)
        loaded=self.client.get('/api/documents/'+saved['tbm_id']).json()
        self.assertEqual(loaded,saved)
        context=self.client.get('/api/documents/'+saved['tbm_id']+'/measurement-context?version=1').json()
        self.assertFalse(context['reviewed']);self.assertEqual(context['review_status'],'not_reviewed')
        export=self.client.get('/api/documents/'+saved['tbm_id']+'/export.pptx?version=1')
        self.assertEqual(export.status_code,200,export.text[:100] if export.status_code!=200 else '')
        self.assertEqual(export.content[:2],b'PK')
        deck=Presentation(io.BytesIO(export.content))
        links={run.hyperlink.address for slide in deck.slides for shape in slide.shapes
               if shape.has_text_frame for paragraph in shape.text_frame.paragraphs
               for run in paragraph.runs if run.hyperlink.address}
        self.assertEqual(links,{'https://www.korea.kr/'})

    def test_empty_reviewed_text_and_unreviewed_client_edit_remain_rejected(self):
        for changes in ({'reviewed':True,'review_text':''},
                        {'reviewed':False,'review_text':'unconfirmed client edit'}):
            response=self.post('documents',{**self.save,**changes})
            self.assertEqual(response.status_code,422)
        self.assertEqual(self.client.get('/api/documents').json(),[])

    def test_fabricated_condition_is_removed(self):
        result=self.post('conditions',{'message':'지게차 운반'}).json()
        self.assertEqual(result['proposals'],[{'field':'work_text','quote':'지게차 운반'}])

    def test_idempotency_conflict_and_invalid_pptx_text(self):
        self.post('documents',self.save)
        self.assertEqual(self.post('documents',{**self.save,'review_text':'다른 내용'}).status_code,409)
        self.assertEqual(self.post('documents',{**self.save,'request_id':'invalid-text-request','review_text':'bad\u0001text'}).status_code,422)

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

    def test_answer_retry_returns_same_turn_and_conflicting_resubmit_is_blocked(self):
        first=self.post('intake',{'message':'물류 적재 작업'}).json()
        payload={'turn_id':first['turn_id'],'answer':'모름'}
        once=self.post('intake',payload)
        again=self.post('intake',{**payload,'answer':'모르겠습니다'})
        self.assertEqual(once.status_code,200)
        self.assertEqual(again.json()['turn_id'],once.json()['turn_id'])
        self.assertEqual(len(again.json()['answers']),1)
        self.assertEqual(self.post('intake',{**payload,'answer':'L카'}).status_code,409)

    def test_additional_detail_preserves_context_without_recursive_copy(self):
        ready=self.post('intake',{'message':'실내 창고에서 손수레로 박스 운반'}).json()
        self.assertEqual(ready['status'],'ready')
        payload={'context_id':ready['turn_id'],'answer':'통로에 사람이 함께 다닙니다.'}
        once=self.post('intake',payload).json()
        self.assertEqual(once['description'],ready['description'])
        self.assertEqual(once['work_text'].count('추가 확인 정보:'),1)
        self.assertEqual(self.post('intake',payload).json()['turn_id'],once['turn_id'])
        duplicate=self.post('intake',{'context_id':once['turn_id'],'answer':payload['answer']})
        self.assertEqual(duplicate.status_code,409)

    def test_lcart_alias_does_not_trigger_repeated_exact_name_question(self):
        result=self.post('intake',{'message':'물류창고에서 L카로 택배박스 이동합니다.'})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()['status'],'ready')
        self.assertEqual(result.json()['answers'],[])
        from tbm_reference_mvp.intake import equipment_tags,needs_equipment_name
        self.assertFalse(equipment_tags('L카'))
        self.assertFalse(needs_equipment_name('L카, 장갑'))

    def test_exact_lcart_legacy_input_is_cleaned_and_physical_choice_finds_evidence(self):
        from tbm_reference_mvp.intake import normalize_work_text
        raw='물류창고에서 L카로 택배박스 이동합니다.\n사용 장비: L카, 장갑\n정확한 장비명: L카\n사용 장비: L카, 장갑\n정확한 장비명: 모름\n사용 장비: 모름'
        cleaned=normalize_work_text(raw)
        self.assertEqual(cleaned.count('사용 장비:'),1)
        self.assertEqual(cleaned.count('정확한 장비명:'),1)
        self.assertIn('사용 장비: L카, 장갑',cleaned)
        self.assertIn('정확한 장비명: 모름',cleaned)
        self.assertNotIn('수동 대차',cleaned)
        self.assertEqual(normalize_work_text(cleaned),cleaned)
        source=__import__('json').loads((Path(__file__).parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
        from tbm_reference_mvp.retrieval import retrieve
        self.assertFalse(retrieve(cleaned,source))
        selected=cleaned+'\n확인한 운반도구: 수동 대차 (사람이 직접 밀어 이동)'
        self.assertTrue(any(row['tag']=='손수레' for row in retrieve(selected,source)))

    def test_duplicate_legacy_fields_render_once(self):
        from tbm_reference_mvp.intake import confirmed_text
        text=confirmed_text('물류 작업',[{'field':'equipment_name','answer':'L카'},{'field':'equipment_name','answer':'모름'}])
        self.assertEqual(text.count('정확한 장비명:'),1)
        self.assertIn('모름',text)

    def test_each_team_identity_can_generate_save_and_export(self):
        for index,login in enumerate(('owner@example.com','front@example.com','analyst@example.com')):
            h={'Host':'test.tailnet.ts.net:8443','Tailscale-User-Login':login,'Origin':'https://test.tailnet.ts.net:8443'}
            h['X-TBM-Token']=self.client.get('/api/status',headers=h).json()['token']
            preview=self.client.post('/api/preview',headers=h,json=self.data)
            self.assertEqual(preview.status_code,200,preview.text)
            saved=self.client.post('/api/documents',headers=h,json={**self.save,'preview_id':preview.json()['preview_id'],'request_id':'team-permission-test-'+str(index)})
            self.assertEqual(saved.status_code,200,saved.text)
            export=self.client.get('/api/documents/'+saved.json()['tbm_id']+'/export.pptx?version=1',headers=h)
            self.assertEqual(export.status_code,200)
            self.assertTrue(export.content.startswith(b'PK'))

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

    def test_generic_work_dialogue_to_saved_pptx(self):
        response=self.post('intake',{'message':'물류 적재 작업'})
        self.assertEqual(response.status_code,200,response.text)
        turn=response.json();self.assertEqual(turn['field'],'equipment')
        self.assertNotIn('지게차',turn['work_text'])
        answers=['지게차를 사용합니다.','팔레트에 박스를 적재합니다.','실내 창고이며 보행자 동선이 겹칩니다.']
        for answer in answers:
            turn=self.post('intake',{'turn_id':turn['turn_id'],'answer':answer}).json()
        self.assertEqual(turn['status'],'ready')
        self.assertEqual([x['answer'] for x in turn['answers']],answers)
        data={**self.data,'work_text':turn['work_text'],'intake_id':turn['turn_id']}
        self.assertEqual(self.post('preview',{**data,'work_text':'지게차 운반'}).status_code,409)
        preview=self.post('preview',data).json()
        saved=self.post('documents',{**self.save,**data,'preview_id':preview['preview_id']}).json()
        self.assertEqual(saved['intake']['description'],'물류 적재 작업')
        self.assertEqual(saved['intake']['answers'][0]['answer'],answers[0])
        result=self.client.get('/api/documents/'+saved['tbm_id']+'/export.pptx?version=1')
        self.assertEqual(result.status_code,200)
        deck=Presentation(io.BytesIO(result.content));notes=deck.slides[0].notes_slide.notes_text_frame.text
        self.assertIn('물류 적재 작업',notes);self.assertIn(answers[0],notes)
        links={run.hyperlink.address for slide in deck.slides for shape in slide.shapes
               if shape.has_text_frame for paragraph in shape.text_frame.paragraphs
               for run in paragraph.runs if run.hyperlink.address}
        self.assertEqual(links,{'https://www.korea.kr/'})
        reloaded=self.client.get('/api/documents/'+saved['tbm_id'],params={'version':1}).json()
        self.assertEqual(reloaded,saved)

    def test_intake_turn_integrity_and_unknown_conditions(self):
        turn=self.post('intake',{'message':'물류 적재 작업'}).json()
        self.assertEqual(self.post('intake',{'message':'작업','turn_id':turn['turn_id'],'answer':'혼합'}).status_code,422)
        self.assertEqual(self.post('intake',{'answer':'질문없는 답변'}).status_code,422)
        self.assertEqual(self.post('intake',{'turn_id':'0'*36,'answer':'수작업'}).status_code,404)
        for answer in ['수작업입니다.','상자를 손으로 쌓습니다.','주변 환경은 모릅니다.']:
            turn=self.post('intake',{'turn_id':turn['turn_id'],'answer':answer}).json()
        self.assertEqual(turn['status'],'ready');self.assertNotIn('지게차',turn['work_text'])
        self.assertTrue(self.post('search',{'work_text':turn['work_text']}).json()['insufficient'])
        data={**self.data,'work_text':turn['work_text'],'intake_id':turn['turn_id'],'reference_ids':['overview']}
        preview=self.post('preview',data).json()
        self.assertEqual(preview['mode'],'general_tbm_only')
        self.assertFalse(preview['education_ready'])
        saved=self.post('documents',{**self.save,**data,'preview_id':preview['preview_id'],'review_text':preview['review_text']}).json()
        self.assertEqual(saved['source_mode'],'general_tbm_only')
        self.assertEqual(self.client.get('/api/documents/'+saved['tbm_id']+'/export.pptx?version=1').status_code,422)

    def test_equipment_variants_and_negated_equipment(self):
        from tbm_reference_mvp.intake import equipment_tags
        for query,tag in [('forklift pallet loading','지게차'),('컨베어 청소','컨베이어'),('crane lifting','크레인')]:
            self.assertEqual(equipment_tags(query),{tag})
        for query in ('지게차 없이 수작업으로 상자 적재','without forklift, stack boxes by hand'):
            result=self.post('search',{'work_text':query}).json()
            self.assertTrue(result['insufficient']);self.assertTrue(result['general_guides'][0]['selectable'])

    def test_equipment_inference_requires_explicit_confirmation(self):
        first=self.post('intake',{'message':'물류 적재 작업'}).json()
        inferred=self.post('intake',{'turn_id':first['turn_id'],'answer':'앞에 포크 두 개가 달린 전동 운반장비입니다.'}).json()
        self.assertEqual(inferred['field'],'equipment_confirmation')
        self.assertNotIn('지게차',inferred['work_text'])
        accepted=self.post('intake',{'turn_id':inferred['turn_id'],'answer':'네 맞습니다.'}).json()
        self.assertTrue(accepted['equipment_inference']['confirmed'])
        self.assertIn('사용자가 확인한 장비명: 지게차',accepted['work_text'])
        self.assertEqual(self.post('intake',{'turn_id':inferred['turn_id'],'answer':'아니요 손수레입니다.'}).status_code,409)
        fresh=self.post('intake',{'message':'물류 적재 작업'}).json()
        other=self.post('intake',{'turn_id':fresh['turn_id'],'answer':'앞에 포크 두 개가 달린 전동 운반장비입니다.'}).json()
        rejected=self.post('intake',{'turn_id':other['turn_id'],'answer':'아니요 손수레입니다.'}).json()
        self.assertFalse(rejected['equipment_inference']['confirmed'])
        self.assertNotIn('사용자가 확인한 장비명: 지게차',rejected['work_text'])

    def test_irrelevant_question_uses_labelled_reviewed_fallback(self):
        original=Provider.json_chat
        async def irrelevant(self,*args):
            if 'missing_condition' in args[1]:return json.dumps({'question':'작업자 이름은 무엇인가요?'})
            return await original(self,*args)
        Provider.json_chat=irrelevant
        try:
            turn=self.post('intake',{'message':'물류 적재 작업'}).json()
            self.assertEqual(turn['question_origin'],'reviewed_question_fallback')
            self.assertIn('장비',turn['question'])
        finally:Provider.json_chat=original

    def test_model_endpoint_cannot_forward_to_external_host(self):
        from unittest.mock import patch
        from tbm_reference_mvp.model import TBMModel
        with patch.dict('os.environ',{'TBM_MVP_MODEL_ENDPOINT':'https://external.example/v1/chat/completions'}):
            with self.assertRaises(ValueError):TBMModel()

    def test_uncertain_equipment_gets_one_more_name_question(self):
        original=Provider.json_chat
        async def uncertain(self,*args):
            if 'available_reference_topics' in args[1]:return json.dumps({'candidate':'unknown','quote':args[1]['description']})
            if args[1].get('missing_condition')=='equipment_name':return json.dumps({'question':'실제 장비의 이름이나 명칭은 무엇인가요?'})
            return await original(self,*args)
        Provider.json_chat=uncertain
        try:
            turn=self.post('intake',{'message':'물류 적재 작업'}).json()
            turn=self.post('intake',{'turn_id':turn['turn_id'],'answer':'전동 운반장비입니다.'}).json()
            self.assertEqual(turn['field'],'equipment_name')
            turn=self.post('intake',{'turn_id':turn['turn_id'],'answer':'지게차입니다.'}).json()
            self.assertEqual(turn['field'],'method')
            for answer in ['팔레트를 적재합니다.','실내 창고입니다.']:
                turn=self.post('intake',{'turn_id':turn['turn_id'],'answer':answer}).json()
            self.assertEqual(turn['status'],'ready');self.assertIn('지게차입니다.',turn['work_text'])
        finally:Provider.json_chat=original

if __name__=='__main__':unittest.main()
