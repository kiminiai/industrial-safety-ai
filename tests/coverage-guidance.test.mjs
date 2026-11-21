import test from 'node:test';
import assert from 'node:assert/strict';
import {equipmentAbsenceConfirmed,coverageGuidance} from '../src/tbm/coverage-guidance.mjs';
const work='작업: 적재\n사용 장비: 장비 없음\n작업 장소: 야외 적재장\n화물을 높게 쌓음\n바닥이 젖음';
test('exact outdoor scenario stops equipment questions but never authorizes generation',()=>{
 const data={insufficient:true,results:[],followup_question:'장비는?'};const before=structuredClone(data);
 const result=coverageGuidance(data,work);assert.equal(result.askEquipment,false);assert.match(result.warning,/생성을 보류/);assert.match(result.help,/열람/);assert.deepEqual(data,before);assert.equal('selectable' in result,false);
});
test('an unknown or omitted equipment value is not an explicit absence',()=>{
 for(const text of ['장비: 모름','사용 장비: 미확인','적재 작업','사용 장비: 지게차','장비 없음이면 어떻게 하나요?'])assert.equal(equipmentAbsenceConfirmed(text),false);
 assert.equal(coverageGuidance({insufficient:true},'사용 장비: 미확인').askEquipment,true);
});
test('latest explicit equipment field wins and does not infer manual lifting',()=>{
 assert.equal(equipmentAbsenceConfirmed(work+'\n사용 장비: 지게차'),false);
 assert.equal(equipmentAbsenceConfirmed('사용 장비：없음'),true);
 assert.doesNotMatch(coverageGuidance({insufficient:true},work).warning,/수작업|손으로|들어/);
});
test('available evidence is left on its existing selection flow',()=>{
 assert.deepEqual(coverageGuidance({insufficient:false},work),{askEquipment:false,warning:'',help:''});
});
