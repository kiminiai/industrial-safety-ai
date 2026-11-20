import test from 'node:test';
import assert from 'node:assert/strict';
import {emptyContext, buildWorkContext, normalizeContext, toggleChoice, saveContext, loadContext} from '../src/work-input/work-context.mjs';

test('empty selection invents no work, equipment, conditions or safety measures', () => {
  const info = buildWorkContext(emptyContext());
  assert.equal(info.title, ''); assert.equal(info.contextText, '');
  assert.equal(info.conditions, '');
});
test('equipment absence is explicit and mutually exclusive', () => {
  let d = toggleChoice(emptyContext(), 'equipment', '지게차');
  d = {...d, customEquipment:'다른 장비'};
  d = toggleChoice(d, 'equipment', '장비 없음');
  assert.deepEqual(d.equipment, ['장비 없음']); assert.equal(d.customEquipment, '');
  d = toggleChoice(d, 'equipment', '수동 대차');
  assert.deepEqual(d.equipment, ['수동 대차']);
  d = toggleChoice(d, 'equipment', '수동 대차'); assert.deepEqual(d.equipment, []);
});
test('only selected facts and verbatim notes reach existing API fields', () => {
  const d = {...emptyContext(), tasks:['화물 운반'], equipment:['지게차'], location:'창고 내부', conditions:['보행자와 동선 겹침'], notes:'작업명: 메모 속 글자\n안전모 여부 미확인'};
  const info = buildWorkContext(d);
  assert.equal(info.title, '화물 운반');
  assert.equal(info.work, '작업: 화물 운반\n사용 장비: 지게차\n작업 장소: 창고 내부');
  assert.equal(info.conditions, '보행자와 동선 겹침\n작업명: 메모 속 글자\n안전모 여부 미확인');
});
test('custom values survive, unsupported values and approval state do not', () => {
  const d = normalizeContext({...emptyContext(),tasks:['알수없음'],customTask:' 정비 ',customLocation:'옥상',location:'창고 내부',notes:'a'.repeat(900), confirmed:true});
  assert.deepEqual(d.tasks, []); assert.equal(d.customTask, '정비'); assert.equal(d.location, ''); assert.equal(d.notes.length,800); assert.equal(d.confirmed,undefined);
});
test('reuse is user scoped, expires, and excludes malformed / future records', () => {
  const entries = new Map(); const storage={getItem:k=>entries.get(k),setItem:(k,v)=>entries.set(k,v)};
  saveContext(storage,'u1',{...emptyContext(),tasks:['적재']},1000);
  assert.equal(loadContext(storage,'u1',1001).tasks[0], '적재');
  assert.equal(loadContext(storage,'u2',1001),null); assert.equal(loadContext(storage,null,1001),null);
  assert.equal(loadContext(storage,'u1',1000+86400001),null); assert.equal(loadContext(storage,'u1',999),null);
  entries.set('safemate:work-context:v1:u1','{broken'); assert.equal(loadContext(storage,'u1',1001),null);
});
test('blocked storage cannot break input', () => {
  const storage={getItem(){throw Error('blocked')},setItem(){throw Error('blocked')}};
  assert.doesNotThrow(()=>saveContext(storage,'u',emptyContext())); assert.equal(loadContext(storage,'u'),null);
});
