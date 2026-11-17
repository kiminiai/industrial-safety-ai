import sys,json,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from tbm_reference_mvp.generation import (ProseComposition,assemble_source_bound,validate,
    source_actions,source_check_candidate)

class SourceBound(unittest.TestCase):
    def test_original_manual_cart_name_retrieves_cart_sources_and_visual(self):
        from tbm_reference_mvp.retrieval import retrieve
        from tbm_reference_mvp.visuals import select_visuals
        from tbm_reference_mvp.intake import equipment_tags
        rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
        work='수동 운반 대차를 활용하여 물류센터 창고 내 물품을 운반합니다.'
        refs=retrieve(work,rows)
        self.assertTrue(any(r['tag']=='손수레' for r in refs))
        ref=next(r for r in refs if r['tag']=='손수레')
        snapshot={'input':{'work_text':work},'references':[ref],
                  'lesson':{'ready':True,'cards':[{'reference_id':ref['id']}]}}
        self.assertEqual([v['key'] for v in select_visuals(snapshot)],['handcart_transport'])
        self.assertNotIn('손수레',equipment_tags('수동 운반 대차 없이 수작업으로 옮깁니다.'))
    def setUp(self):
        rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
        self.ref=next(r for r in rows if r['id']=='transport-2020-26-a3')
        self.action=source_actions(self.ref)[1]
        self.actions={'selected-a':{'reference_id':self.ref['id'],'text':self.action}}
        self.card={'action_id':'selected-a','stage':'운반 준비',
                   'scenario':'운반통로를 확인하지 않으면 통로의 장애물을 인식하지 못하고 안전한 운반을 할 수 없습니다.',
                   'question':'오늘 운반 경로의 장애물은 어디에서 확인하나요?'}

    def test_preparation_rule_does_not_require_inventing_an_accident(self):
        comp=assemble_source_bound(ProseComposition(cards=[self.card],missing_information=[]),self.actions)
        validate(comp,'물류센터에서 손으로 상자를 들어 선반에 적재',[self.ref])
        self.assertEqual(comp.cards[0].method,self.action)
        self.assertEqual(comp.cards[0].check,source_check_candidate(self.action))
        self.assertNotIn('하고 있습니다',comp.cards[0].check)

    def test_plain_work_description_is_still_rejected(self):
        comp=assemble_source_bound(ProseComposition(cards=[self.card|{'scenario':'물류센터에서 상자를 들어 보관 선반에 적재합니다.'}],missing_information=[]),self.actions)
        with self.assertRaises(ValueError):validate(comp,'손으로 상자를 선반에 적재',[self.ref])

    def test_source_text_and_check_cannot_be_overwritten_by_model(self):
        for field in ('method','check','reference_id'):
            with self.assertRaises(ValueError):ProseComposition(cards=[self.card|{field:'invented'}],missing_information=[])

    def test_missing_duplicate_or_foreign_action_is_rejected(self):
        for cards in ([self.card,self.card],[self.card|{'action_id':'foreign'}]):
            with self.assertRaises(ValueError):assemble_source_bound(ProseComposition(cards=cards,missing_information=[]),self.actions)

    def test_unsupported_breakage_remains_rejected(self):
        card=self.card|{'scenario':'통로에 장애물이 있으면 선반이 부서져 작업자가 부상당할 수 있습니다.'}
        comp=assemble_source_bound(ProseComposition(cards=[card],missing_information=[]),self.actions)
        with self.assertRaisesRegex(ValueError,'파손'):validate(comp,'손으로 상자를 선반에 적재',[self.ref])
