import asyncio
import json
from pathlib import Path
import pytest
from tbm_reference_mvp.generation import (source_actions, source_condition_candidates,
    source_check_targets, bounded_consequences, compose_one)
from tbm_reference_mvp.source_explanations import explanation_bounds


def reviewed_sources():
    rows=json.loads((Path(__file__).resolve().parents[1]/'data/knowledge/corpus.json').read_text(encoding='utf-8'))
    repair=next(r for r in rows if r['id']=='transport-2020-26-a13')
    strength=next(r for r in rows if r['id']=='transport-2020-26-a3')
    return [(repair,source_actions(repair)[0]),(strength,source_actions(strength)[2])]


@pytest.mark.parametrize('index',[0,1])
def test_complete_reviewed_instruction_limits_conditions_results_and_checks(index):
    ref,action=reviewed_sources()[index];bounds=explanation_bounds(action)
    assert bounds
    assert source_condition_candidates(action)==[bounds['condition']]
    assert bounded_consequences(action)==[bounds['consequence']]
    assert source_check_targets(action)==[bounds['target'], *bounds.get('alternate_targets', [])]
    assert explanation_bounds(action.replace('하여야 한다','하여서는 안 된다')) is None
    assert explanation_bounds(action+' 실제 현장에서는 완료되었습니다.') is None
    assert explanation_bounds(action.replace(' ', '  '))==bounds
    if index==0:
        assert '이상이 발견' in bounds['condition'] and '교체하지' in bounds['condition']
    else:
        assert not any(word in bounds['consequence'] for word in ['피로','실수','사고','부상'])


class Provider:
    model='test-only'
    def __init__(self,ref,action,mode='valid'):
        self.ref,self.action,self.mode,self.calls=ref,action,mode,[]
    async def json_chat(self,system,context,schema):
        self.calls.append(context['task']);bounds=explanation_bounds(self.action)
        if context['task']=='audit_conditional_risk':
            assert context['sources'][0]['text']==self.ref['text']
            assert context['sources'][0]['selected_instruction']==self.action
            assert context['cards'][0]['hypothetical_condition']==bounds['condition']
            return json.dumps({'checks':[{'card_index':0,'supported':self.mode!='deny','reason':'unit audit'}]})
        assert schema['properties']['unsafe_condition']['enum']==[bounds['condition']]
        assert schema['properties']['consequence']['enum']==[bounds['consequence']]
        condition=bounds['condition'] if self.mode!='invert' else '이상이 발견되지 않은 경우'
        outcome=bounds['consequence'] if self.mode!='injury' else '피로로 인해 사고와 골절이 발생할 수 있습니다.'
        return json.dumps({'action_id':'reviewed-action','stage':'운반 전 준비','unsafe_condition':condition,
                           'consequence':outcome,'check_target':bounds['target']})


@pytest.mark.parametrize('index',[0,1])
def test_valid_card_still_passes_independent_audit_and_keeps_source(index):
    ref,action=reviewed_sources()[index];provider=Provider(ref,action)
    card,audit,attempts=asyncio.run(compose_one(provider,'물류창고 내부에서 수동 대차로 상자를 운반합니다.',
                                              'reviewed-action',{'text':action,'reference_id':ref['id']},ref))
    assert provider.calls==['draft_work_briefing_card','audit_conditional_risk']
    assert audit['supported'] and attempts==1
    assert card['method']==action and card['quote']==ref['text'] and card['reference_id']==ref['id']
    assert '체력' not in card['scenario'] or '피로' not in card['scenario']


@pytest.mark.parametrize('index',[0,1])
@pytest.mark.parametrize('mode',['invert','injury','deny'])
def test_unsupported_output_or_audit_rejection_never_becomes_a_card(index,mode):
    ref,action=reviewed_sources()[index];provider=Provider(ref,action,mode)
    with pytest.raises(ValueError,match='교육 내용·인용 검증 실패'):
        asyncio.run(compose_one(provider,'물류창고 내부에서 수동 대차로 상자를 운반합니다.',
                                'reviewed-action',{'text':action,'reference_id':ref['id']},ref))
    assert provider.calls.count('draft_work_briefing_card')==3
    assert provider.calls.count('audit_conditional_risk')==(3 if mode=='deny' else 0)
