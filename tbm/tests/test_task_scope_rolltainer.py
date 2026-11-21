import asyncio,json,sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from tbm_reference_mvp.retrieval import retrieve,work_tags
from tbm_reference_mvp.generation import source_actions,compose_one,validate,Composition,Card,scenario_sentence
from tbm_reference_mvp.source_explanations import explanation_bounds
from test_handcart_source_bounds import Provider
ROWS=json.loads((ROOT/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
@pytest.mark.parametrize('location',['야외 적재장','지게차 적재장','랙 적재장','롤테이너 보관장'])
def test_location_does_not_invent_actions_or_equipment(location):
 work='작업: 작업장 바닥 청소 및 정리정돈\n사용 장비: 장비 없음\n작업 장소: '+location+'\n바닥이 젖음'
 assert {r['id'] for r in retrieve(work,ROWS)}=={'kosha-stacking-floor'}
 assert not work_tags(work)
@pytest.mark.parametrize('task',['야외 적재장 바닥 청소','적재하지 않음, 바닥 정리','쌓지 않음, 바닥 청소'])
def test_location_nouns_and_negated_actions_are_not_stacking(task):
 work='작업: '+task+'\n사용 장비: 장비 없음\n바닥이 젖음'
 assert {r['id']for r in retrieve(work,ROWS)}=={'kosha-stacking-floor'}
def test_real_stacking_still_gets_source_and_forklift_stays_forklift():
 work='작업: 적재\n사용 장비: 장비 없음\n작업 장소: 야외 적재장\n바닥이 젖음'
 assert {r['id']for r in retrieve(work,ROWS)}=={'kosha-stacking-floor','kosha-stacking-balance-height'}
 assert all(r['tag']=='지게차'for r in retrieve('작업: 화물 운반\n사용 장비: 지게차\n작업 장소: 창고 내부',ROWS))
def ref_action():
 ref=next(r for r in ROWS if r['id']=='nlic-rolltainer-balance');return ref,source_actions(ref)[0]
def test_rolltainer_exact_instruction_is_unchanged_and_bounded():
 ref,action=ref_action();bounds=explanation_bounds(action);assert bounds and bounds['strict_scenario']
 assert explanation_bounds(action.replace('고르게','고르지 않게')) is None
 provider=Provider(ref,action)
 card,audit,attempts=asyncio.run(compose_one(provider,'작업: 화물 운반\n사용 장비: 롤테이너\n작업 장소: 야외 적재장\n화물을 높게 쌓음','reviewed-action',{'text':action,'reference_id':ref['id']},ref))
 assert card['method']==action and audit['supported'];assert provider.calls==['draft_work_briefing_card','audit_conditional_risk']
 assert card['scenario']==scenario_sentence(bounds['condition'],bounds['consequence'])
 forged=Card.model_validate({k:card[k]for k in ['stage','scenario','check','method','question','reference_id']}).model_copy(update={'scenario':'고르게 적재하면 장비가 파손될 위험이 있습니다.'})
 with pytest.raises(ValueError):validate(Composition(cards=[forged],missing_information=[]),'롤테이너 운반',[ref])
@pytest.mark.parametrize('mode',['invert','injury','deny'])
def test_rolltainer_does_not_bypass_bad_output_or_independent_audit(mode):
 ref,action=ref_action();provider=Provider(ref,action,mode)
 with pytest.raises(ValueError,match='교육 내용·인용 검증 실패'):
  asyncio.run(compose_one(provider,'롤테이너로 화물을 운반합니다.','reviewed-action',{'text':action,'reference_id':ref['id']},ref))
 assert provider.calls.count('draft_work_briefing_card')==3
 if mode=='deny':assert provider.calls.count('audit_conditional_risk')==3
