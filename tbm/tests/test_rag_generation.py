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
        if context['task']=='select_tbm_actions':
            return json.dumps({'action_ids':[next(iter(context['actions']))]})
        if context['task']=='compose_tbm_lesson':
            ref=context['sources'][0]
            return json.dumps({'cards':[{'stage':'물품 운반 준비','scenario':'통로에 장애물이 있으면 운반 중 부딪힘 위험이 있습니다.',
                'check':'작업 전에 운반 통로와 장애물을 확인합니다.','method':'근거에 없는 작업을 실행한다.' if self.invalid_action else ref['safe_actions'][0],
                'question':'오늘 운반 경로에 장애물이 있는지 확인했습니까?','reference_id':ref['id']}],'missing_information':[]})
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

    def test_local_model_configuration_rejects_external_endpoint(self):
        with patch.dict('os.environ',{'TBM_MVP_OLLAMA_ENDPOINT':'https://external.example/api/chat'}):
            with self.assertRaises(ValueError):LocalOllamaModel()
