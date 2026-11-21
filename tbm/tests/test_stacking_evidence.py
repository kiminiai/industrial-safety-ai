import json,sys,unittest,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from tbm_reference_mvp.retrieval import retrieve
from tbm_reference_mvp.generation import source_actions,source_check_candidate,source_check_targets,source_condition_candidates,bounded_consequences,validate,Composition,Card
WORK='작업: 적재\n사용 장비: 장비 없음\n작업 장소: 야외 적재장\n화물을 높게 쌓음\n바닥이 젖음'
class Stacking(unittest.TestCase):
 def setUp(self):self.rows=json.loads((ROOT/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
 def test_exact_scenario_has_only_reviewed_equipment_independent_sources(self):
  rows=retrieve(WORK,self.rows);self.assertEqual({r['id'] for r in rows},{'kosha-stacking-balance-height','kosha-stacking-floor'})
  for r in rows:self.assertEqual(hashlib.sha256(r['text'].encode()).hexdigest(),r['text_sha256']);self.assertIn('page='+str(r['page']),r['source_url'])
 def test_other_tasks_do_not_receive_these_excerpts(self):
  for work in ['작업: 화학약품 혼합\n사용 장비: 장비 없음','지게차로 창고 화물 적재','작업: 적재\n사용 장비: 모름']:
   self.assertFalse(any(r['id'].startswith('kosha-stacking-')for r in retrieve(work,self.rows)))
 def test_source_bounds_do_not_add_equipment(self):
  refs=retrieve(WORK,self.rows);cards=[]
  for ref in refs:
   actions=source_actions(ref);self.assertEqual(len(actions),1);a=actions[0]
   cards.append(Card(stage='적재 작업 전',scenario=source_condition_candidates(a)[0]+', '+bounded_consequences(a)[0],check=source_check_candidate(a),method=a,question='오늘 작업조건을 어떻게 확인하나요?',reference_id=ref['id']))
  validate(Composition(cards=cards,missing_information=[]),WORK,refs)
  for c in cards:
   bad=c.model_copy(update={'scenario':'지게차를 이용하면 화물이 떨어져 위험합니다.'})
   with self.assertRaises(ValueError):validate(Composition(cards=[bad],missing_information=[]),WORK,refs)
