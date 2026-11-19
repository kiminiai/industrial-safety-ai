import asyncio
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from tbm_reference_mvp.generation import (Card,Composition,source_actions,source_check_candidate,
    source_condition_candidates,scenario_sentence,validate,compose_one)


class VisibilityRegression(unittest.TestCase):
    def setUp(self):
        rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
        self.ref=next(r for r in rows if r['id']=='156775997-p4')
        self.action=next(a for a in source_actions(self.ref) if '운전자 시야를 가리지' in a)
        self.work='물류창고에서 지게차로 화물을 적재하고 운반합니다.'

    def card(self,consequence):
        return Card(stage='지게차 화물 적재',scenario=scenario_sentence(
            '한쪽으로 치우치지 않게, 운전자 시야를 가리지 않게 적재하지 않았다면',consequence),
            method=self.action,check=source_check_candidate(self.action),
            question='오늘 적재 상태를 어떻게 확인하나요?',reference_id=self.ref['id'])

    def test_reported_consequence_inflections_are_not_plain_work(self):
        for ending in ('안전운행이 어렵습니다.','안전운행이 어려워질 수 있습니다.','안전운행이 어려운 상황이 됩니다.'):
            with self.subTest(ending=ending):
                validate(Composition(cards=[self.card('운전자의 시야가 가려져 '+ending)],missing_information=[]),self.work,[self.ref])

    def test_work_description_and_unrelated_hazard_still_fail(self):
        for result in ('보관 구역에 화물을 적재합니다.','배터리가 폭발할 수 있습니다.'):
            with self.subTest(result=result),self.assertRaises(ValueError):
                validate(Composition(cards=[self.card(result)],missing_information=[]),self.work,[self.ref])

    def test_conditions_are_source_specific_hypotheses(self):
        self.assertEqual(source_condition_candidates(self.action),[
            '적재물이 운전자의 시야를 가리는 경우','화물을 한쪽으로 치우쳐 적재한 경우'])
        self.assertEqual(source_condition_candidates('안전띠를 착용했습니까?'),[])
        self.assertEqual(source_condition_candidates('시야를 가리지 않게 적재했습니까?'),[
            '적재물이 운전자의 시야를 가리는 경우'])
        with self.assertRaises(ValueError):scenario_sentence('운전자 시야 가림','안전운행이 어렵습니다.')

    def provider(self,*,bad_condition=False,deny=False):
        parent=self
        class Provider:
            model='explicit-synthetic-regression'
            calls=[]
            async def json_chat(self,system,context,schema):
                self.calls.append(context['task'])
                if context['task']=='audit_conditional_risk':
                    return json.dumps({'checks':[{'card_index':0,'supported':not deny,'reason':'synthetic audit'}]})
                conditions=schema['properties']['unsafe_condition']['enum']
                parent.assertEqual(conditions,source_condition_candidates(parent.action))
                condition='운전자 시야 가림' if bad_condition and len(self.calls)==1 else conditions[0]
                return json.dumps({'action_id':'reported-action','stage':'지게차 화물 적재',
                    'unsafe_condition':condition,'consequence':'운전자의 시야가 가려져 안전운행이 어려워질 수 있습니다.',
                    'check_target':schema['properties']['check_target']['enum'][0]})
        return Provider()

    def test_malformed_condition_is_retried_with_candidates_and_still_audited(self):
        provider=self.provider(bad_condition=True)
        card,audit,attempts=asyncio.run(compose_one(provider,self.work,'reported-action',
            {'reference_id':self.ref['id'],'text':self.action},self.ref))
        self.assertEqual(attempts,2)
        self.assertEqual(provider.calls,['draft_work_briefing_card','draft_work_briefing_card','audit_conditional_risk'])
        self.assertTrue(audit['supported'])
        self.assertEqual(card['method'],self.action)
        self.assertTrue(card['scenario'].startswith('적재물이 운전자의 시야를 가리는 경우에는,'))

    def test_negative_evidence_audit_is_never_bypassed(self):
        provider=self.provider(deny=True)
        with self.assertRaisesRegex(ValueError,'검증 실패'):
            asyncio.run(compose_one(provider,self.work,'reported-action',{'reference_id':self.ref['id'],'text':self.action},self.ref))
        self.assertEqual(provider.calls.count('audit_conditional_risk'),3)


if __name__=='__main__':unittest.main()
