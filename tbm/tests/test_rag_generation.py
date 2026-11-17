import asyncio,json,unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from tbm_reference_mvp.generation import compose_lesson,Composition,validate,source_actions,action_applicable
from tbm_reference_mvp.retrieval import retrieve
from tbm_reference_mvp.model import LocalOllamaModel
from unittest.mock import patch

class Provider:
    model='explicit-unit-test-mock'
    deny=False
    invalid_action=False
    async def json_chat(self,system,context,schema):
        if context['task']=='select_work_safety_actions':
            return json.dumps({'action_ids':[next(iter(context['actions']))]})
        if context['task']=='draft_work_briefing_card':
            return json.dumps({'stage':'물품 운반 준비','unsafe_condition':'통로에 장애물이 있으면','consequence':'운반 중 부딪힐 수 있습니다.',
                'action_id':'foreign-action' if self.invalid_action else next(iter(context['selected_actions'])),
                'check_target':schema['properties']['check_target']['enum'][0]})
        return json.dumps({'checks':[{'card_index':0,'supported':not self.deny,'reason':'explicit test audit result'}]})

class RagService(unittest.TestCase):
    def test_unconfirmed_specialist_condition_does_not_enable_a_safety_action(self):
        action='분진이 발생하는 물건을 취급할 때에는 방진마스크를 착용한다.'
        self.assertFalse(action_applicable(action,'상자를 손으로 롤테이너에 적재'))
        self.assertTrue(action_applicable(action,'분진이 발생하는 물건을 취급'))
    def setUp(self):
        corpus=Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json'
        self.rows=json.loads(corpus.read_text(encoding='utf-8'))

    def test_handcart_and_manual_retrieve_real_guidance_without_forklift(self):
        for work in ('손수레로 상자를 밀어서 운반','수작업으로 상자를 들어 옮기기'):
            refs=retrieve(work,self.rows)
            self.assertTrue(refs)
            self.assertFalse(any(r['tag']=='지게차' for r in refs))
        self.assertEqual(retrieve('물류 이동',self.rows),[])
        self.assertFalse(any(r['tag']=='지게차' for r in retrieve('지게차 없이 수작업으로 상자 운반',self.rows)))

    def test_new_document_id_does_not_need_new_prose_template(self):
        ref=next(r for r in self.rows if r['id']=='transport-2020-26-a3')
        ref={**ref,'id':'added-document-without-new-code'}
        lesson=asyncio.run(compose_lesson(Provider(),'수작업으로 상자 운반',[ref]))
        self.assertTrue(lesson['ready'])
        self.assertEqual(lesson['generation'],'llm_grounded_composition')
        self.assertEqual(lesson['cards'][0]['reference_id'],ref['id'])
        self.assertIn(lesson['cards'][0]['method'],source_actions(ref))

    def test_unsupported_action_and_negative_audit_never_pass(self):
        ref=next(r for r in self.rows if r['id']=='transport-2020-26-a3')
        for attr in ('invalid_action','deny'):
            provider=Provider();setattr(provider,attr,True)
            with self.assertRaises(ValueError):asyncio.run(compose_lesson(provider,'수작업으로 상자 운반',[ref]))

    def test_no_evidence_does_not_call_model_or_fake_lesson(self):
        class Forbidden:
            async def json_chat(self,*args):raise AssertionError('No model call should occur')
        lesson=asyncio.run(compose_lesson(Forbidden(),'알 수 없는 작업',[]))
        self.assertFalse(lesson['ready']);self.assertEqual(lesson['cards'],[])

    def test_malformed_composition_can_retry_without_losing_the_original_error(self):
        class InitiallyMalformed(Provider):
            attempts=0
            async def json_chat(self,system,context,schema):
                if context['task']=='draft_work_briefing_card':
                    self.attempts+=1
                    if self.attempts==1:return '{invalid JSON'
                    self.recovery=context
                return await super().json_chat(system,context,schema)
        provider=InitiallyMalformed()
        ref=next(r for r in self.rows if r['id']=='transport-2020-26-a3')
        lesson=asyncio.run(compose_lesson(provider,'수작업으로 상자 운반',[ref]))
        self.assertTrue(lesson['ready'])
        self.assertEqual(provider.attempts,2)
        self.assertEqual(provider.recovery['previous_attempt']['invalid_json'],'{invalid JSON')

    def test_unsupported_breakage_and_missing_product_capacity_fail_without_an_llm_audit(self):
        ref=next(r for r in self.rows if r['id']=='nlic-rolltainer-load')
        card={'stage':'작업 전 확인','scenario':'허용하중을 넘으면 롤테이너가 부서져 작업자가 부상당할 수 있습니다.',
              'check':'상자 중량과 제품의 허용하중을 확인합니다.','method':source_actions(ref)[0],
              'question':'오늘 상자 중량과 제품 허용하중을 어디에서 확인하나요?','reference_id':ref['id']}
        work='롤테이너에 상자를 수작업으로 적재'
        with self.assertRaisesRegex(ValueError,'파손'):
            validate(Composition(cards=[card],missing_information=[]),work,[ref])
        card['scenario']='허용하중을 넘겨 적재하면 화물이 불안정해져 작업자가 다칠 위험이 있습니다.'
        card['check']='상자의 중량을 확인합니다.'
        with self.assertRaisesRegex(ValueError,'허용하중'):
            validate(Composition(cards=[card],missing_information=[]),work,[ref])
        card['check']='상자 중량과 제품의 허용하중을 확인합니다.'
        validate(Composition(cards=[card],missing_information=[]),work,[ref])
        card['scenario']='상자의 중량이 허용하중을 초과할 경우, 롤테이너의 구조가 손상될 수 있습니다.'
        with self.assertRaisesRegex(ValueError,'파손'):
            validate(Composition(cards=[card],missing_information=[]),work,[ref])
        card['question']='今天确认了哪些物品的重量和允许的最大重量？'
        with self.assertRaises(ValueError):Composition(cards=[card],missing_information=[])

    def test_unconfirmed_temperature_is_not_invented_from_a_heat_guidance_title(self):
        ref=next(r for r in self.rows if r['id']=='logistics-reviewed-heat-prevention-2026-temperature')
        card={'stage':'분류 전 확인','scenario':'기온이 40℃에 이르면 온열질환이 생길 위험이 있습니다.',
              'check':'작업장의 체감온도를 측정하여 기록합니다.','method':source_actions(ref)[0],
              'question':'오늘 체감온도를 어디에서 확인하나요?','reference_id':ref['id']}
        with self.assertRaises(ValueError):
            validate(Composition(cards=[card],missing_information=[]),'폭염 속 물류창고 상자 분류',[ref])

    def test_heat_health_decline_is_not_misclassified_as_a_mere_work_description(self):
        ref=next(r for r in self.rows if r['id']=='logistics-reviewed-heat-prevention-2026-temperature')
        card={'stage':'온도 확인','scenario':'체감온도가 높은 상태에서 작업을 진행하면 작업자의 신체 상태가 악화될 수 있습니다.',
              'check':'작업장 체감온도를 측정하고 조치사항을 기록합니다.','method':source_actions(ref)[0],
              'question':'오늘 측정한 작업장 체감온도는 어디에서 확인하나요?','reference_id':ref['id']}
        validate(Composition(cards=[card],missing_information=[]),'폭염 속 물류창고 상자 분류',[ref])
        card['check']='작업장소에 온습도계를 비치하여 체감온도를 측정하고 조치사항을 기록하고 있습니다.'
        with self.assertRaisesRegex(ValueError,'현장 상태'):
            validate(Composition(cards=[card],missing_information=[]),'폭염 속 물류창고 상자 분류',[ref])

    def test_over_capacity_is_a_grounded_risk_condition_even_without_the_word_danger(self):
        ref=next(r for r in self.rows if r['id']=='nlic-rolltainer-load')
        card={'stage':'하중 확인','scenario':'화물 중량이 아직 확인되지 않아 허용하중을 넘는 화물을 적재할 수 있습니다.',
              'check':'화물 중량과 롤테이너 허용하중을 확인합니다.','method':source_actions(ref)[0],
              'question':'오늘 적재할 화물의 중량은 어디에서 확인하나요?','reference_id':ref['id']}
        validate(Composition(cards=[card],missing_information=[]),'롤테이너에 상자 적재',[ref])

    def test_bystanders_do_not_cause_welding_sparks(self):
        ref=next(r for r in self.rows if r['id']=='logistics-reviewed-fire-explosion-2026-spark')
        card={'stage':'작업 준비','scenario':'화재위험작업을 진행할 때 작업 구역에 다른 작업자가 있어 불꽃이나 불티가 비산될 수 있습니다.',
              'check':'불꽃과 불티 비산을 막을 조치의 준비 여부를 확인합니다.','method':source_actions(ref)[0],
              'question':'오늘 불티 비산 방지 조치의 준비 상태는 어떠한가요?','reference_id':ref['id']}
        with self.assertRaisesRegex(ValueError,'발생 원인'):
            validate(Composition(cards=[card],missing_information=[]),'물류창고 용접 작업',[ref])
        card['scenario']='화기작업 중 불꽃과 불티가 비산되면 주변 작업자가 노출될 위험이 있습니다.'
        validate(Composition(cards=[card],missing_information=[]),'물류창고 용접 작업',[ref])

    def test_decoder_does_not_truncate_korean_at_character_limits(self):
        class CheckDecoder(Provider):
            async def json_chat(self,system,context,schema):
                if context['task']=='draft_work_briefing_card':
                    for field in ('stage','unsafe_condition','consequence','check_target'):
                        for key in ('pattern','minLength','maxLength'):
                            assert key not in schema['properties'][field]
                return await super().json_chat(system,context,schema)
        ref=next(r for r in self.rows if r['id']=='transport-2020-26-a3')
        lesson=asyncio.run(compose_lesson(CheckDecoder(),'수작업으로 상자 운반',[ref]))
        self.assertTrue(lesson['ready'])

    def test_audit_can_only_judge_the_one_card_actually_submitted(self):
        class CheckAudit(Provider):
            async def json_chat(self,system,context,schema):
                if context['task']=='audit_conditional_risk':
                    assert len(context['cards'])==1
                    assert 'hypothetical_condition' in context['cards'][0]
                    assert 'predicted_outcome' in context['cards'][0]
                    assert 'question' not in context['cards'][0]
                    assert schema['properties']['checks']['minItems']==1
                    assert schema['properties']['checks']['maxItems']==1
                    assert schema['$defs']['AuditItem']['properties']['card_index']['enum']==[0]
                return await super().json_chat(system,context,schema)
        ref=next(r for r in self.rows if r['id']=='transport-2020-26-a3')
        lesson=asyncio.run(compose_lesson(CheckAudit(),'수작업으로 상자 운반',[ref]))
        self.assertTrue(lesson['ready'])

    def test_local_model_configuration_rejects_external_endpoint(self):
        with patch.dict('os.environ',{'TBM_MVP_OLLAMA_ENDPOINT':'https://external.example/api/chat'}):
            with self.assertRaises(ValueError):LocalOllamaModel()
