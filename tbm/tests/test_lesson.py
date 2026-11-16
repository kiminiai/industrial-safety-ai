import unittest
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from legacy_lesson_fixture import build_lesson
import test_workflow as workflow

class EvidenceLesson(unittest.TestCase):
    def setUp(self):
        self.refs=json.loads((Path(__file__).parent/'fixtures'/'official_lessons.json').read_text(encoding='utf-8-sig'))

    def test_three_equipment_lessons_preserve_four_parts_and_exact_quotes(self):
        for ref in self.refs:
            lesson=build_lesson(ref['tag']+' 작업', [ref])
            self.assertTrue(lesson['ready'])
            self.assertEqual(len(lesson['sections']),4)
            self.assertFalse(lesson['expert_validated'])
            for card in lesson['cards']:
                self.assertTrue(card['quotes'])
                for quote in card['quotes']:self.assertIn(quote,ref['text'])

    def test_changed_source_and_unrelated_equipment_cannot_enable_lesson(self):
        for ref in self.refs:
            altered={**ref,'text':ref['text']+'\n새 기준'}
            self.assertFalse(build_lesson(ref['tag'],[altered])['ready'])
            self.assertFalse(build_lesson('수작업으로 박스 정리',[ref])['ready'])

    def test_conveyor_cleaning_uses_power_isolation_not_running_work(self):
        ref=next(r for r in self.refs if r['tag']=='컨베이어')
        lesson=build_lesson('컨베이어 정지 후 이물질 청소',[ref])
        self.assertTrue(lesson['ready'])
        self.assertIn('전원을 차단',lesson['cards'][0]['method'])
        self.assertIn('재가동',lesson['cards'][0]['question'])

    def test_missing_evidence_asks_followup_without_false_matching(self):
        fixture=workflow.Workflow('test_generic_work_dialogue_to_saved_pptx')
        fixture.setUp()
        try:
            response=fixture.post('search',{'work_text':'수작업으로 선반 박스 정리'}).json()
            self.assertTrue(response['insufficient'])
            self.assertIn('실제 작업',response['followup_question'])
            self.assertFalse(any(r['selectable'] for r in response['results']))
            matched=fixture.post('search',{'work_text':'추가 확인: 지게차로 팔레트 운반'}).json()
            self.assertFalse(matched['insufficient'])
            declined=fixture.post('search',{'work_text':'지게차 없이 수작업으로 정리'}).json()
            self.assertTrue(declined['insufficient'])
        finally:fixture.tearDown()
