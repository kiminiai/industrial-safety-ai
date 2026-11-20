import asyncio,json
from pathlib import Path
from tbm_reference_mvp.generation import source_actions,source_condition_candidates,compose_one,scenario_sentence
import pytest


def source():
    rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
    ref=next(r for r in rows if r['id']=='156775997-p4')
    action=next(a for a in source_actions(ref) if '관계자가 아닌 사람의 출입' in a)
    return ref,action


def test_source_access_violation_is_not_inverted_into_safe_condition():
    ref,action=source()
    assert source_condition_candidates(action)==['지게차의 부딪힘·끼임 위험구간에 관계자가 아닌 사람이 출입하는 경우']
    assert source_condition_candidates('지게차 위험구간에 관계자가 아닌 사람이 출입했습니다.')==[]
    assert source_condition_candidates('지게차 통로를 확인했습니까?')==[]
    assert '출입하는 경우에는' in scenario_sentence(source_condition_candidates(action)[0],'사람과 지게차가 부딪힐 수 있습니다.')


class Provider:
    model='synthetic-regression-only'
    def __init__(self,bad=False,deny=False):self.bad=bad;self.deny=deny;self.calls=[]
    async def json_chat(self,system,context,schema):
        self.calls.append(context['task'])
        if context['task']=='audit_conditional_risk':return json.dumps({'checks':[{'card_index':0,'supported':not self.deny,'reason':'synthetic audit'}]})
        enum=schema['properties']['unsafe_condition']['enum']
        assert enum==source_condition_candidates(source()[1])
        return json.dumps({'action_id':'access-action','stage':'지게차 운반','unsafe_condition':'관계자가 아닌 사람이 출입하지 않음' if self.bad else enum[0],'consequence':'사람과 지게차가 부딪힐 수 있습니다.','check_target':schema['properties']['check_target']['enum'][0]})


def run(provider):
    ref,action=source()
    return asyncio.run(compose_one(provider,'창고에서 지게차로 화물을 운반하며 보행자와 동선이 겹칩니다.','access-action',{'reference_id':ref['id'],'text':action},ref))


def test_source_condition_keeps_original_instruction_and_separate_audit():
    provider=Provider();card,audit,attempts=run(provider)
    assert card['method']==source()[1] and audit['supported'] and attempts==1
    assert provider.calls==['draft_work_briefing_card','audit_conditional_risk']


def test_safe_condition_as_hazard_cannot_pass_by_retry():
    provider=Provider(bad=True)
    with pytest.raises(ValueError):run(provider)
    assert provider.calls.count('draft_work_briefing_card')==3
    assert 'audit_conditional_risk' not in provider.calls


def test_audit_rejection_is_not_overridden_by_source_candidate():
    provider=Provider(deny=True)
    with pytest.raises(ValueError):run(provider)
    assert provider.calls.count('audit_conditional_risk')==3
