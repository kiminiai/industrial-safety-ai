import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
sys.path.append(str(Path(__file__).resolve().parents[2]/'backend'))
from tbm_reference_mvp.accident_cases import load_cases, select_cases, SOURCE_URL
from tbm_reference_mvp.ppt_layout import build_field_pptx
from tbm_reference_mvp.service import create_app
from fastapi.testclient import TestClient
from pptx import Presentation
from test_workflow import Provider
from legacy_lesson_fixture import build_lesson


def record(**changes):
    return dict(case_id='K01-test-only',title='지게차 운반 중 충돌',
                overview='지게차로 화물을 운반하던 중 작업자와 충돌하여 부상하였다.',
                cause='보행 통로와 운반 통로가 분리되지 않았다.',
                prevention='운반 통로와 보행 통로를 구분한다.',
                publisher='한국산업안전보건공단',source_url=SOURCE_URL,
                source_sha256='a'*64,csv_record=1,images=[],**changes)


class AccidentCases(unittest.TestCase):
    def test_unconfigured_and_unverified_dataset(self):
        with patch.dict('os.environ',{},clear=True):self.assertEqual(load_cases(),[])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'bad.csv';path.write_text('unverified',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'hash'):load_cases(path)

    def test_equipment_and_operation_required_and_negation_respected(self):
        records=[record()]
        for work in ['상자 정리','지게차 없이 수작업 운반','지게차 배터리 충전','크레인 운반']:
            self.assertEqual(select_cases(work,records),[],work)
        self.assertEqual(select_cases('지게차 화물 운반',records)[0]['overview'],records[0]['overview'])
        wrong=record();wrong['overview']='지게차와 크레인을 이용해 운반하다 충돌'
        self.assertEqual(select_cases('지게차 화물 운반',[wrong]),[])
        wrong=record();wrong['overview']='지게차와 리프트를 이용해 운반하다 협착'
        self.assertEqual(select_cases('지게차 화물 운반',[wrong]),[])
        wrong=record();wrong['overview']='지게차 팔레트 위에 탑승하여 운반 중 추락'
        self.assertEqual(select_cases('지게차 화물 운반',[wrong]),[])

    def test_illustration_then_real_case_no_fabricated_date_or_image(self):
        refs=json.loads((Path(__file__).parent/'fixtures/official_lessons.json').read_text(encoding='utf-8-sig'))
        work='지게차로 팔레트 운반'
        data={'input':{'title':'팔레트 운반','work_date':'2026-11-21','work_text':work},
              'references':refs,'lesson':build_lesson(work,refs),
              'accident_cases':select_cases(work,[record()])}
        before=json.loads(json.dumps(data,ensure_ascii=False))
        deck=Presentation(io.BytesIO(build_field_pptx(data)))
        self.assertTrue(any(s.shape_type==13 for s in deck.slides[0].shapes))
        self.assertIn('실제 사고사례','\n'.join(s.text for s in deck.slides[1].shapes if s.has_text_frame))
        text='\n'.join(s.text for s in deck.slides[1].shapes if s.has_text_frame)
        self.assertNotIn('발생일:',text)
        self.assertNotIn('원문 미기재',text)
        self.assertEqual(data,before)
        self.assertIn(record()['overview'],text)
        self.assertNotIn('2026-11-21',text)  # Work date must not become accident date.
        self.assertNotIn('원문 미기재',text)
        self.assertEqual(sum(s.shape_type==13 for slide in deck.slides for s in slide.shapes),1)
        self.assertEqual(data,before)
        for slide in deck.slides:
            for s in slide.shapes:
                self.assertLessEqual(s.left+s.width,deck.slide_width)
                self.assertLessEqual(s.top+s.height,deck.slide_height)
        self.assertIn(SOURCE_URL,{r.hyperlink.address for slide in deck.slides for s in slide.shapes
                                 if s.has_text_frame for p in s.text_frame.paragraphs for r in p.runs})

    def test_empty_fields_and_no_matches_produce_no_placeholder_slides(self):
        from tbm_reference_mvp.ppt_layout import append_accident_slides
        deck=Presentation();append_accident_slides(deck,{'accident_cases':[]})
        self.assertEqual(len(deck.slides),0)
        case=record();case.update(overview='',cause='',prevention='')
        append_accident_slides(deck,{'accident_cases':[case]})
        self.assertEqual(len(deck.slides),0)

    def test_preview_save_reload_retry_and_edited_export_freeze_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            text='1. 지게차 운전 자격을 확인했습니까?'
            source=dict(id='official-p4',document_id='official',title='공식 점검표',publisher='고용노동부',
                        page=4,tag='지게차',kind='자율점검',text=text,raw_page=text,
                        text_sha256=hashlib.sha256(text.encode()).hexdigest(),pdf_sha256='b'*64,
                        source_url='https://www.korea.kr/',license='텍스트 KOGL1',limitation='현장 검토 필요')
            corpus=Path(tmp)/'corpus.json';corpus.write_text(json.dumps([source]),encoding='utf-8')
            args=dict(db_url='sqlite:///'+str(Path(tmp)/'db.sqlite'),corpus_path=corpus,provider=Provider(),testing=True)
            with patch('tbm_reference_mvp.service.load_cases',return_value=[record()]):app=create_app(**args)
            with TestClient(app) as client:
                headers={'X-TBM-Token':client.get('/api/status').json()['token']}
                data=dict(title='지게차 TBM',work_date='2026-11-21',work_text='지게차 운반',
                          reference_ids=['official-p4'],conditions_confirmed=True)
                preview=client.post('/api/preview',json=data,headers=headers)
                self.assertEqual(preview.status_code,200,preview.text)
                save={**data,'preview_id':preview.json()['preview_id'],'reviewed':False,'review_text':'',
                      'expected_version':0,'request_id':'accident-test-001'}
                saved=client.post('/api/documents',json=save,headers=headers)
                self.assertEqual(saved.status_code,200,saved.text)
                snapshot=saved.json();self.assertEqual(snapshot['accident_cases'][0]['overview'],record()['overview'])
                self.assertEqual(client.post('/api/documents',json=save,headers=headers).json(),snapshot)
                url='/api/documents/'+snapshot['tbm_id']
                ppt=client.get(url+'/export.pptx?version=1')
                self.assertEqual(ppt.status_code,200,ppt.text[:100] if ppt.status_code!=200 else '')
                deck=Presentation(io.BytesIO(ppt.content))
                self.assertIn(record()['overview'],'\n'.join(s.text for slide in deck.slides for s in slide.shapes if s.has_text_frame))
                edited={**save,'document_id':snapshot['tbm_id'],'expected_version':1,'request_id':'accident-test-002',
                        'reviewed':True,'review_text':'現場で確認するための編集内容。'}
                self.assertEqual(client.post('/api/documents',json=edited,headers=headers).status_code,200)
                edited_ppt=client.get(url+'/export.pptx?version=2')
                self.assertEqual(edited_ppt.status_code,200)
                self.assertIn(record()['overview'],'\n'.join(s.text for slide in Presentation(io.BytesIO(edited_ppt.content)).slides for s in slide.shapes if s.has_text_frame))
            app.state.engine.dispose()
            # Dataset disappearance/replacement cannot rewrite a saved version.
            with patch('tbm_reference_mvp.service.load_cases',return_value=[]):reopened=create_app(**args)
            with TestClient(reopened) as client:
                self.assertEqual(client.get(url+'?version=1').json(),snapshot)
                self.assertEqual(client.get(url+'/export.pptx?version=1').status_code,200)
            reopened.state.engine.dispose()
