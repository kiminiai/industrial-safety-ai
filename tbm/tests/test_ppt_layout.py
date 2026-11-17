import io
import unittest
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from legacy_lesson_fixture import build_lesson
from tbm_reference_mvp.ppt_layout import build_field_pptx
from pptx import Presentation

class FieldLayout(unittest.TestCase):
    def snapshot(self):
        refs=json.loads((Path(__file__).parent/'fixtures'/'official_lessons.json').read_text(encoding='utf-8-sig'))
        work='지게차로 팔레트 운반'
        return {'input':{'title':'팔레트 운반','work_date':'2026-11-17','work_text':work},'references':refs,
                'lesson':build_lesson(work,refs)}

    def test_risk_and_measures_are_in_same_editable_table_row(self):
        data=self.snapshot();deck=Presentation(io.BytesIO(build_field_pptx(data)))
        tables=[s.table for slide in deck.slides for s in slide.shapes if s.has_table]
        self.assertEqual(len(tables),len(data['lesson']['cards']))
        for table,card in zip(tables,data['lesson']['cards']):
            self.assertEqual(len(table.columns),4)
            self.assertEqual(len(table.rows),2)
            self.assertEqual(table.cell(1,1).text,card['scenario'])
            self.assertEqual(table.cell(1,2).text,card['check'])
            self.assertIn(card['method'],table.cell(1,3).text)
            self.assertGreaterEqual(table.rows[1].height,4*914400)
        pictures=[s for slide in deck.slides for s in slide.shapes if s.shape_type==13]
        self.assertEqual(len(pictures),1)
        self.assertIn('forklift_loading',pictures[0].name)
        self.assertIn('third_party_images_used',deck.slides[0].notes_slide.notes_text_frame.text)
        for slide in deck.slides:
            for shape in slide.shapes:
                self.assertGreaterEqual(shape.left,0);self.assertGreaterEqual(shape.top,0)
                self.assertLessEqual(shape.left+shape.width,deck.slide_width)
                self.assertLessEqual(shape.top+shape.height,deck.slide_height)

    def test_missing_evidence_cannot_use_education_table_template(self):
        data=self.snapshot();data['lesson']=build_lesson('수작업',data['references'])
        with self.assertRaises(ValueError):build_field_pptx(data)
