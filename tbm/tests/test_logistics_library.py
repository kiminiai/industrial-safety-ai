import hashlib
import json
import sys
import unittest
import tempfile
import io
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'backend'))
sys.path.insert(0,str(HERE))
from acquire_logistics_library import usable_page
from tbm_reference_mvp.retrieval import retrieve,acquisition_inventory
from tbm_reference_mvp.service import create_app
from fastapi.testclient import TestClient
from pptx import Presentation
from test_workflow import Provider


class LogisticsLibrary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=json.loads((HERE.parent/'data/knowledge/corpus.json').read_text(encoding='utf-8'))

    def test_corrupted_encoding_is_not_usable_korean(self):
        self.assertTrue(usable_page('작업 전에 통로와 바닥의 상태를 점검하고 주변 작업자의 위치를 확인합니다.'))
        self.assertFalse(usable_page('폭염 예방 안내\n'+'࢑সद\x01஖\x01'*30))
        self.assertFalse(usable_page(''))

    def test_heat_and_fire_retrieve_only_confirmed_topics(self):
        for work,tag in [('폭염 속 물류창고 상자 분류','폭염'),('물류창고 화재 대피 교육','화재대응'),
                         ('물류창고 용접 작업','화기작업')]:
            refs=retrieve(work,self.rows)
            self.assertTrue(any(r['tag']==tag for r in refs),work)
            self.assertFalse(any(r['tag']=='지게차' for r in refs))
        self.assertFalse(any(r['tag'] in ('폭염','화기작업') for r in retrieve('실내에서 손수레로 상자를 운반',self.rows)))
        self.assertFalse(any(r['tag']=='화기작업' for r in retrieve('용접 없이 수작업으로 상자 정리',self.rows)))
        self.assertFalse(any(r['tag']=='화기작업' for r in retrieve('용접 작업은 하지 않습니다. 수작업 상자 정리',self.rows)))

    def test_every_new_excerpt_is_hashed_and_quotations_are_bounded(self):
        counts={}
        for row in self.rows:
            if not row['id'].startswith('logistics-reviewed-'):continue
            self.assertEqual(hashlib.sha256(row['text'].encode()).hexdigest(),row['text_sha256'])
            self.assertEqual(len(row['pdf_sha256']),64)
            self.assertGreater(row['page'],0)
            counts[row['document_id']]=counts.get(row['document_id'],0)+len(row['text'].split())
        self.assertEqual(len(counts),3)
        self.assertTrue(all(n<=25 for n in counts.values()))

    def test_inventory_does_not_confuse_acquisition_with_generation(self):
        inventory=acquisition_inventory(self.rows)
        self.assertFalse(inventory['exhaustive'])
        self.assertTrue(inventory['originals_stay_local'])
        case=next(s for s in inventory['sources'] if s['id']=='heat-cases-2026')
        self.assertEqual(case['indexed_excerpt_count'],0)
        self.assertEqual(case['usable_text_pages'],0)
        self.assertNotIn('local_file',case)

    def test_new_topics_roundtrip_sources_and_pptx_with_explicit_mock(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(db_url='sqlite:///'+str(Path(tmp)/'test.db'),testing=True,provider=Provider())
            with TestClient(app) as client:
                headers={'X-TBM-Token':client.get('/api/status').json()['token']}
                for index,work in enumerate(('폭염 속 물류창고 분류','물류창고 용접 작업','물류창고 화재 대피 교육')):
                    refs=client.post('/api/search',json={'work_text':work},headers=headers).json()['results']
                    data=dict(title=work,work_text=work,work_date='2026-11-17',conditions_confirmed=True,
                              reference_ids=[refs[0]['id']])
                    response=client.post('/api/preview',json=data,headers=headers)
                    self.assertEqual(response.status_code,200,response.text)
                    preview=response.json();self.assertTrue(preview['education_ready'])
                    saved=client.post('/api/documents',json={**data,'preview_id':preview['preview_id'],
                        'reviewed':True,'review_text':preview['review_text'],'request_id':'logistics-test-'+str(index),
                        'expected_version':0},headers=headers)
                    self.assertEqual(saved.status_code,200,saved.text)
                    snapshot=saved.json()
                    self.assertEqual(snapshot['references'],preview['references'])
                    exported=client.get('/api/documents/'+snapshot['tbm_id']+'/export.pptx?version=1')
                    self.assertEqual(exported.status_code,200,exported.text if exported.status_code!=200 else '')
                    deck=Presentation(io.BytesIO(exported.content))
                    notes=''.join(s.notes_slide.notes_text_frame.text for s in deck.slides)
                    self.assertIn(snapshot['references'][0]['pdf_sha256'],notes)
            app.state.engine.dispose()


if __name__=='__main__':unittest.main()
