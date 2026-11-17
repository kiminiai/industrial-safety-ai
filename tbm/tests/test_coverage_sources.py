import hashlib,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from tbm_reference_mvp.retrieval import retrieve,work_tags
from tbm_reference_mvp.intake import equipment_tags,missing_field
from tbm_reference_mvp.generation import source_actions,source_check_targets,source_check_candidate,Composition,Card,validate,compose_one

class Coverage(unittest.TestCase):
    def setUp(self):
        self.rows=json.loads((ROOT/'data/knowledge/corpus.json').read_text(encoding='utf-8'))

    def test_four_explicit_tasks_return_their_own_sources(self):
        for work,key in [('창고 랙과 선반 재고 상자 정리','coverage-rack'),
                         ('도크에서 트럭에 상자를 상차 하차','coverage-dock'),
                         ('화물승강기로 박스를 운반','coverage-cargo-lift'),
                         ('창고 전동 팔레트 트럭 배터리 충전','coverage-battery')]:
            with self.subTest(work=work):
                result=retrieve(work,self.rows)
                self.assertIn(key,[r['id'] for r in result])
                for r in result:self.assertEqual(hashlib.sha256(r['text'].encode()).hexdigest(),r['text_sha256'])

    def test_charging_does_not_substitute_forklift_driving_or_phone_battery(self):
        result=retrieve('전동 지게차 배터리를 충전합니다.',self.rows)
        self.assertEqual({r['id'] for r in result},{'coverage-battery'})
        self.assertNotIn('배터리충전',work_tags('휴대폰 배터리 충전'))
        self.assertNotIn('배터리충전',work_tags('지게차 배터리를 충전하지 않습니다.'))
        self.assertIn('지게차',work_tags('지게차로 팔레트를 운반하고 배터리 충전도 합니다.'))

    def test_negative_context_and_unconfirmed_dock_do_not_get_added(self):
        for text,tag in [('선반 없이 수작업으로 상자를 정리','랙·선반'),
                         ('도크는 사용하지 않습니다','도크'),
                         ('화물승강기를 사용하지 않고 손으로 운반','화물승강기')]:
            self.assertNotIn(tag,equipment_tags(text))
        self.assertNotIn('도크',equipment_tags('트럭에서 상자를 상하차합니다.'))

    def test_new_excerpts_have_source_derived_checks_and_immutable_limits(self):
        for row in self.rows:
            if not row['id'].startswith('coverage-'):continue
            self.assertIn('확인',row['limitation'])
            self.assertTrue(row['source_url'].endswith('#page='+str(row['page'])))
            for text in source_actions(row):
                self.assertIsNotNone(source_check_candidate(text))
                self.assertTrue(source_check_targets(text))

    def test_intake_recognizes_explicit_new_equipment_without_guessing(self):
        self.assertIsNone(missing_field('창고의 랙 선반 재고 상자를 정리합니다.',[]))
        self.assertIsNone(missing_field('창고에서 전동 팔레트 트럭의 배터리를 충전합니다.',[]))
        self.assertEqual(missing_field('배터리 충전',[]),'equipment')

    def test_charging_does_not_relax_unstated_hazard_validation(self):
        ref=next(r for r in self.rows if r['id']=='coverage-battery')
        method=source_actions(ref)[1]
        card=Card(stage='충전 전 확인',scenario='환기장치가 작동하지 않으면, 안전한 작업환경을 확보하기 어려울 수 있습니다.',
            check=source_check_candidate(method),method=method,question='오늘 충전구역 환기장치의 작동 여부를 어떻게 확인하나요?',reference_id=ref['id'])
        data=Composition(cards=[card],missing_information=[])
        validate(data,'창고 BPM16N 전동 팔레트 트럭 배터리 충전',[ref])
        for hazard in ('화재','폭발','중독'):
            changed=card.model_copy(update={'scenario':'환기장치가 작동하지 않으면, '+hazard+' 사고가 발생할 수 있습니다.'})
            with self.assertRaises(ValueError):validate(Composition(cards=[changed],missing_information=[]),'창고 BPM16N 전동 팔레트 트럭 배터리 충전',[ref])

    def test_unstated_cargo_lift_damage_is_rejected(self):
        ref=next(r for r in self.rows if r['id']=='coverage-cargo-lift')
        method=source_actions(ref)[0]
        card=Card(stage='화물 운반 중',scenario='적재하중을 초과하면, 승강기가 손상될 수 있습니다.',
            check=source_check_candidate(method),method=method,question='오늘 화물 중량과 승강기 적재하중을 어떻게 확인하나요?',reference_id=ref['id'])
        with self.assertRaisesRegex(ValueError,'물리적 사고|파손|손상|원문'):
            validate(Composition(cards=[card],missing_information=[]),'창고 화물승강기 박스 운반',[ref])

    def test_bounded_consequence_is_enforced_before_audit_not_replaced_afterward(self):
        import asyncio
        ref=next(r for r in self.rows if r['id']=='coverage-battery')
        action={'reference_id':ref['id'],'text':source_actions(ref)[1]}
        class Model:
            model='synthetic-test'
            calls=0
            async def json_chat(self,prompt,context,schema):
                self.calls+=1
                if context.get('task')=='audit_conditional_risk':raise AssertionError('invalid prose reached audit')
                assert schema['properties']['consequence']['enum']==context['consequence_candidates']
                return json.dumps({'action_id':'one','stage':'충전 중','unsafe_condition':'환기장치가 작동하지 않으면',
                    'consequence':'배터리가 손상될 수 있습니다.','check_target':context['check_target_candidates'][0]})
        provider=Model()
        with self.assertRaisesRegex(ValueError,'결과 설명 후보'):
            asyncio.run(compose_one(provider,'창고 BPM16N 전동 팔레트 트럭 배터리 충전','one',action,ref))
        self.assertEqual(provider.calls,3)

if __name__=='__main__':unittest.main()
