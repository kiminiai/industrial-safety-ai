import unittest
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from legacy_lesson_fixture import build_lesson
from tbm_reference_mvp.visuals import select_visuals

class VisualEvidence(unittest.TestCase):
    def test_saved_diagram_remains_immutable_after_mapping_changes(self):
        refs=[{'id':'r','tag':'인력운반'}]
        snapshot={'input':{'work_text':'상자를 손으로 운반'},'references':refs,
                  'lesson':{'ready':True,'cards':[{'reference_id':'r'}]}}
        saved=select_visuals(snapshot)
        snapshot['visual_assets']=[{'key':v['key'],'sha256':v['sha256']} for v in saved]
        snapshot['input']['work_text']='롤테이너 적재'
        self.assertEqual(select_visuals(snapshot)[0]['key'],'manual_carry')
        snapshot['visual_assets'][0]['sha256']='bad'
        with self.assertRaises(ValueError):select_visuals(snapshot)

    def test_actual_task_selects_corresponding_image_not_another_equipment(self):
        refs=json.loads((Path(__file__).parent/'fixtures'/'official_lessons.json').read_text(encoding='utf-8-sig'))
        for work,key in [('지게차 팔레트 적재','forklift_loading'),('지게차 출하장 상차','forklift_dispatch'),
                         ('컨베이어 상자 이송','conveyor_running'),('컨베이어 청소','conveyor_cleaning'),('크레인 인양','crane_lifting')]:
            snapshot={'input':{'work_text':work},'references':refs,'lesson':build_lesson(work,refs)}
            images=select_visuals(snapshot)
            self.assertEqual([i['key'] for i in images],[key])
            self.assertFalse(images[0]['third_party_images_used'])
            self.assertEqual(len(images[0]['sha256']),64)
        self.assertEqual(select_visuals({'lesson':{'ready':False}}),[])
