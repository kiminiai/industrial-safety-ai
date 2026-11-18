import {test} from 'node:test';
import assert from 'node:assert/strict';
import {addProposedMeasure, containsMeasure, reviewForRisk} from '../src/utils/aiMeasureAdoption.mjs';

test('AI review requires the same stored run and one matching risk, not just an index', () => {
    const item={risk_index:0,proposed_reduction_measures:['제안']};
    const review={run_id:'run-a',items:[item]};
    assert.equal(reviewForRisk(review,0,0,{origin_run_id:'run-a'}),item);
    assert.equal(reviewForRisk(review,1,0,{origin_run_id:'run-a'}),null);
    assert.equal(reviewForRisk(review,0,0,{origin_run_id:'run-b'}),null);
    assert.equal(reviewForRisk(review,0,0,{}),null);
    assert.equal(reviewForRisk({...review,items:[item,item]},0,0,{origin_run_id:'run-a'}),null);
});
test('explicit adoption adds an unconfirmed future measure and preserves site facts and original proposal', () => {
    const risk={current_measures:'실제 확인한 기존 조치',measures:[]};
    const source=structuredClone(risk);
    const result=addProposedMeasure(risk,'  검토할 추가 조치  ');
    assert.deepEqual(result,[{text:'검토할 추가 조치',implementation:{status:'unconfirmed'}}]);
    assert.deepEqual(risk,source);
    assert.equal(result[0].implementation.confirmed_by,undefined);
});
test('double-click and whitespace variants do not duplicate an already present measure', () => {
    const risk={measures:[{text:'검토한\n 대책',implementation:{status:'implemented',confirmed_by:'사람'}}]};
    assert.equal(containsMeasure(risk,'검토한 대책'),true);
    assert.equal(addProposedMeasure(risk,'검토한 대책'),null);
    assert.equal(risk.measures[0].implementation.status,'implemented');
});
test('blank, overlong and limit-exceeding proposals are never adopted', () => {
    for(const text of [undefined,null,'   ','a'.repeat(10001)]) assert.equal(addProposedMeasure({measures:[]},text),null);
    assert.equal(addProposedMeasure({measures:Array.from({length:30},()=>({text:'기존'}))},'신규'),null);
});
