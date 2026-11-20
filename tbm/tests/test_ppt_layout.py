import io
import unittest
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from legacy_lesson_fixture import build_lesson
from tbm_reference_mvp.ppt_layout import build_field_pptx, official_source_link, link_reference_footers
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

    def test_official_reference_urls_are_clickable_without_changing_lesson(self):
        data=self.snapshot()
        before=json.loads(json.dumps(data,ensure_ascii=False))
        deck=Presentation(io.BytesIO(build_field_pptx(data)))
        references={c['reference_id'] for c in data['lesson']['cards']}
        expected={r['source_url'] for r in data['references'] if r['id'] in references}
        linked={run.hyperlink.address for slide in deck.slides for shape in slide.shapes
                if shape.has_text_frame for paragraph in shape.text_frame.paragraphs
                for run in paragraph.runs if run.hyperlink.address}
        self.assertEqual(linked,expected)
        self.assertEqual(data,before)
        for table,card in zip([shape.table for slide in deck.slides for shape in slide.shapes if shape.has_table],data['lesson']['cards']):
            self.assertEqual(table.cell(1,1).text,card['scenario'])
            self.assertIn(card['method'],table.cell(1,3).text)

    def test_unapproved_reference_stays_visible_but_is_not_an_active_link(self):
        data=self.snapshot()
        for ref in data['references']:ref['source_url']='https://example.invalid/unreviewed'
        deck=Presentation(io.BytesIO(build_field_pptx(data)))
        text='\n'.join(shape.text for slide in deck.slides for shape in slide.shapes if shape.has_text_frame)
        self.assertIn('https://example.invalid/unreviewed',text)
        linked=[run.hyperlink.address for slide in deck.slides for shape in slide.shapes
                if shape.has_text_frame for paragraph in shape.text_frame.paragraphs
                for run in paragraph.runs if run.hyperlink.address]
        self.assertEqual(linked,[])

    def test_only_exact_official_https_hosts_are_linked(self):
        for value in ['https://www.korea.kr/a?id=1#p4','https://portal.kosha.or.kr/video?id=1',
                      'https://moel.go.kr/a','https://www.law.go.kr:443/a']:
            with self.subTest(value=value):self.assertEqual(official_source_link(value),value)
        for value in ['https://kosha.or.kr.evil.invalid/a','https://evil.invalid/?next=kosha.or.kr',
                      'https://u@www.korea.kr/a','http://www.korea.kr/a','file:///a',
                      'javascript:alert(1)','https://www.korea.kr:444/a','https://www.korea.kr:bad/a',
                      'https://www.korea.kr/a\n',' https://www.korea.kr/a','https://www.korea.kr\\@evil.invalid/a',None]:
            with self.subTest(value=value):self.assertIsNone(official_source_link(value))

    def test_edited_footer_links_exact_ids_and_preserves_body_and_format(self):
        from pptx.util import Inches,Pt
        deck=Presentation();slide=deck.slides.add_slide(deck.slide_layouts[6])
        body=slide.shapes.add_textbox(Inches(1),Inches(1),Inches(8),Inches(3))
        body.text='출처: official'
        footer=slide.shapes.add_textbox(Inches(1),Inches(6.2),Inches(8),Inches(.35))
        footer.text='출처: official / unapproved / official-long'
        paragraph=footer.text_frame.paragraphs[0];paragraph.font.size=Pt(10);paragraph.space_after=Pt(3)
        refs=[{'id':'official','source_url':'https://www.korea.kr/'},
              {'id':'unapproved','source_url':'https://example.invalid/'},
              {'id':'official-long','source_url':'https://www.kosha.or.kr/'+('a'*300)}]
        before=[(s.text,s.left,s.top,s.width,s.height) for s in slide.shapes]
        link_reference_footers(deck,refs)
        self.assertEqual([(s.text,s.left,s.top,s.width,s.height) for s in slide.shapes],before)
        self.assertEqual(paragraph.font.size,Pt(10));self.assertEqual(paragraph.space_after,Pt(3))
        linked={run.text:run.hyperlink.address for run in paragraph.runs if run.hyperlink.address}
        self.assertEqual(linked,{'official':refs[0]['source_url'],'official-long':refs[2]['source_url']})
        self.assertTrue(all(run.hyperlink.address is None for p in body.text_frame.paragraphs for run in p.runs))
