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
                   'unsafe_condition':'운반통로를 확인하지 않으면','consequence':'통로의 장애물을 인식하지 못하고 안전한 운반을 할 수 없습니다.',
                   'check_target':'운반 경로의 장애물 유무'}

    def test_preparation_rule_does_not_require_inventing_an_accident(self):
        comp=assemble_source_bound(ProseComposition(cards=[self.card],missing_information=[]),self.actions)
        validate(comp,'물류센터에서 손으로 상자를 들어 선반에 적재',[self.ref])
        self.assertEqual(comp.cards[0].method,self.action)
        self.assertEqual(comp.cards[0].check,source_check_candidate(self.action))
        self.assertNotIn('하고 있습니다',comp.cards[0].check)

    def test_plain_work_description_is_still_rejected(self):
        comp=assemble_source_bound(ProseComposition(cards=[self.card|{'unsafe_condition':'물류센터에서 상자를 들어 올리는 경우','consequence':'보관 선반에 적재합니다.'}],missing_information=[]),self.actions)
        with self.assertRaises(ValueError):validate(comp,'손으로 상자를 선반에 적재',[self.ref])

    def test_source_text_and_check_cannot_be_overwritten_by_model(self):
        for field in ('method','check','reference_id'):
            with self.assertRaises(ValueError):ProseComposition(cards=[self.card|{field:'invented'}],missing_information=[])

    def test_missing_duplicate_or_foreign_action_is_rejected(self):
        for cards in ([self.card,self.card],[self.card|{'action_id':'foreign'}]):
            with self.assertRaises(ValueError):assemble_source_bound(ProseComposition(cards=cards,missing_information=[]),self.actions)

    def test_unsupported_breakage_remains_rejected(self):
        card=self.card|{'consequence':'선반이 부서져 작업자가 부상당할 수 있습니다.'}
        comp=assemble_source_bound(ProseComposition(cards=[card],missing_information=[]),self.actions)
        with self.assertRaisesRegex(ValueError,'파손'):validate(comp,'손으로 상자를 선반에 적재',[self.ref])

    def test_real_failure_condition_without_a_result_is_rejected(self):
        card=self.card|{'consequence':'물품을 손으로 들어 올리는 경우'}
        comp=assemble_source_bound(ProseComposition(cards=[card],missing_information=[]),self.actions)
        with self.assertRaisesRegex(ValueError,'consequence'):
            validate(comp,'손으로 상자를 선반에 적재',[self.ref])

    def test_real_source_supported_safety_threat_is_not_plain_work(self):
        rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
        ref=next(r for r in rows if r['id']=='transport-2020-26-a13')
        actions={'selected-a':{'reference_id':ref['id'],'text':source_actions(ref)[0]}}
        card=self.card|{'unsafe_condition':'손수레의 각부를 점검하지 않고 사용하는 경우',
            'consequence':'차체, 차륜의 이상이 발견되어 안전이 위협받을 수 있다.',
            'check_target':'차체와 바퀴의 이상 유무'}
        comp=assemble_source_bound(ProseComposition(cards=[card],missing_information=[]),actions)
        validate(comp,'수동 운반 대차로 상자를 운반',[ref])
        self.assertEqual(comp.cards[0].question,'오늘 차체와 바퀴의 이상 유무를 어떻게 확인하나요?')

    def test_manual_lifting_prioritizes_actual_work_exposure_over_general_ppe(self):
        from tbm_reference_mvp.retrieval import retrieve
        rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
        ids=[r['id'] for r in retrieve('물류창고에서 상자를 손으로 들어 올려 선반에 적재합니다.',rows,limit=3)]
        self.assertIn('manual-lifting-a663',ids)
        self.assertIn('manual-lifting-a666',ids)
        self.assertNotIn('transport-2020-26-a4',ids)

    def test_unrelated_shelf_stability_cannot_be_added_to_a_manual_weight_source(self):
        rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
        ref=next(r for r in rows if r['id']=='manual-lifting-a663')
        actions={'selected-a':{'reference_id':ref['id'],'text':source_actions(ref)[0]}}
        card=self.card|{'unsafe_condition':'물품의 무게가 과도하거나 선반의 위치가 불안정한 경우',
            'consequence':'목이나 허리에 부담이 발생할 수 있습니다.',
            'check_target':'물품 중량'}
        comp=assemble_source_bound(ProseComposition(cards=[card],missing_information=[]),actions)
        with self.assertRaisesRegex(ValueError,'선반 안정성'):
            validate(comp,'손으로 물품을 들어 선반에 적재',[ref])

    def test_body_center_of_gravity_is_not_cargo_balance(self):
        rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
        ref=next(r for r in rows if r['id']=='manual-lifting-a666')
        candidate=source_check_candidate(source_actions(ref)[0])
        self.assertIn('몸을 밀착',candidate)
        self.assertNotIn('균형 적재',candidate)

    def test_manual_action_context_keeps_verbatim_facts_and_excludes_other_scene_details(self):
        from tbm_reference_mvp.generation import work_quotes_for_action
        work='- 물품은 무게가 서로 다릅니다.\n- 손으로 들어 올려 선반에 적재합니다.\n- 선반 위치를 변경하는 경우가 있습니다.'
        quotes=work_quotes_for_action(work,'인력으로 들어올리는 작업의 근골격계 부담을 줄인다.')
        self.assertEqual(len(quotes),2)
        self.assertTrue(all(q in work for q in quotes))
        self.assertFalse(any('위치를 변경' in q for q in quotes))

    def test_real_nominal_condition_is_grammatically_connected_without_changing_claims(self):
        from tbm_reference_mvp.generation import scenario_sentence
        result=scenario_sentence('물품이 무겁거나 올바른 자세를 취하지 않음',
            '신체에 부담이 발생 수 있습니다.')
        self.assertEqual(result,'물품이 무겁거나 올바른 자세를 취하지 않으면, 신체에 부담이 발생할 수 있습니다.')
        with self.assertRaises(ValueError):scenario_sentence('작업장에 상자가','정리합니다.')

    def test_model_unsafe_statement_becomes_a_conditional_hypothesis(self):
        from tbm_reference_mvp.generation import scenario_sentence
        result=scenario_sentence('근로자가 과도한 무게의 물품을 인력으로 들어올린다.',
            '목이나 허리 등 근골격계에 부담을 주며 부상 위험이 있다')
        self.assertEqual(result,'근로자가 과도한 무게의 물품을 인력으로 들어올린다면, 목이나 허리 등 근골격계에 부담을 주며 부상 위험이 있다.')

    def test_prompt_ending_choices_cannot_leak_into_education(self):
        card=self.card|{'consequence':'안전한 운반을 할 수 없습니다. 또는 수 있습니다.'}
        comp=assemble_source_bound(ProseComposition(cards=[card],missing_information=[]),self.actions)
        with self.assertRaisesRegex(ValueError,'생성 지시'):
            validate(comp,'손으로 상자를 선반에 적재',[self.ref])

    def test_education_acronym_is_not_a_transport_equipment_actor(self):
        card=self.card|{'consequence':'TBM은 안정성이 저하되어 운반 중에 흔들리거나 뒤집힐 수 있습니다.'}
        comp=assemble_source_bound(ProseComposition(cards=[card],missing_information=[]),self.actions)
        with self.assertRaisesRegex(ValueError,'교육 활동'):
            validate(comp,'손으로 상자를 선반에 적재',[self.ref])

    def test_stopper_unwanted_motion_is_not_plain_work(self):
        rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
        ref=next(r for r in rows if r['id']=='nlic-rolltainer-stopper')
        actions={'selected-a':{'reference_id':ref['id'],'text':source_actions(ref)[0]}}
        card=self.card|{'unsafe_condition':'바퀴고정장치의 작동 상태를 확인하지 않으면',
            'consequence':'롤테이너가 원치 않게 이동하여 물품 운반 작업에 방해를 받을 수 있습니다.',
            'check_target':'바퀴고정장치의 작동 상태'}
        comp=assemble_source_bound(ProseComposition(cards=[card],missing_information=[]),actions)
        validate(comp,'롤테이너로 상자를 운반',[ref])

    def test_unknown_container_name_is_rejected(self):
        rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
        ref=next(r for r in rows if r['id']=='nlic-rolltainer-stopper')
        actions={'selected-a':{'reference_id':ref['id'],'text':source_actions(ref)[0]}}
        card=self.card|{'unsafe_condition':'바퀴고정장치의 작동 상태를 확인하지 않으면',
            'consequence':'로프테이너가 원치 않게 이동하여 충돌 위험이 있습니다.',
            'check_target':'바퀴고정장치의 작동 상태'}
        comp=assemble_source_bound(ProseComposition(cards=[card],missing_information=[]),actions)
        with self.assertRaisesRegex(ValueError,'확인된 운반장비'):
            validate(comp,'롤테이너로 상자를 운반',[ref])
