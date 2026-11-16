import json,unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from tbm_reference_mvp.intake import equipment_tags
from tbm_reference_mvp.retrieval import retrieve,related_resources,resource_catalog
from tbm_reference_mvp.visuals import select_visuals

class RolltainerIntegration(unittest.TestCase):
    def setUp(self):
        self.rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))

    def test_rolltainer_and_alias_retrieve_dedicated_official_excerpts(self):
        for work in ('롤테이너 적재','롤케이지에 상자 적재','rolltainer loading'):
            self.assertIn('롤테이너',equipment_tags(work))
            refs=retrieve(work,self.rows)
            self.assertTrue(any(r['id'].startswith('nlic-rolltainer-') for r in refs))
            self.assertFalse(any(r['tag']=='지게차' for r in refs))

    def test_negated_equipment_does_not_select_rolltainer_source_or_picture(self):
        work='롤테이너 없이 수작업으로 상자를 운반합니다.'
        refs=retrieve(work,self.rows)
        self.assertNotIn('롤테이너',equipment_tags(work))
        self.assertFalse(any(r['tag']=='롤테이너' for r in refs))
        snapshot={'input':{'work_text':work},'references':refs,'lesson':{'ready':True,'cards':[{'reference_id':refs[0]['id']}]}}
        self.assertEqual(select_visuals(snapshot)[0]['key'],'manual_carry')

    def test_rolltainer_picture_depicts_cage_and_does_not_fall_back_to_manual_carry(self):
        ref=next(r for r in self.rows if r['id']=='nlic-rolltainer-stopper')
        snapshot={'input':{'work_text':'롤테이너에 상자를 손으로 적재'},'references':[ref],
                  'lesson':{'ready':True,'cards':[{'reference_id':ref['id']}]}}
        image=select_visuals(snapshot)[0]
        self.assertEqual(image['key'],'rolltainer_loading')
        self.assertFalse(image['third_party_images_used'])
        source=(image['path'].with_suffix('.svg')).read_text(encoding='utf-8')
        self.assertIn('스토퍼',source);self.assertIn('쏠린 적재',source)

    def test_topic_links_are_catalogued_separately_from_generation_passages(self):
        catalog=resource_catalog();self.assertGreaterEqual(len(catalog),20)
        self.assertTrue(related_resources('롤테이너 적재'))
        self.assertTrue(all(not row['generation_allowed'] for row in catalog))
        self.assertTrue(all(row['url'].startswith('https://') for row in catalog))

    def test_rolltainer_sources_do_not_turn_example_capacity_into_universal_rating(self):
        text=' '.join(r['text'] for r in self.rows if r['tag']=='롤테이너')
        self.assertNotRegex(text,r'\d+\s*(?:kg|㎏|킬로그램|톤)')
        self.assertIn('최대 적재 하중',text)
