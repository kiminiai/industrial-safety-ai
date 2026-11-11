import assert from 'node:assert/strict';
import test from 'node:test';
import {compareAssessments} from '../src/utils/assessmentHistory.mjs';

const base = {assessment_id:'a',version:1,title:'운반 작업',document_state:'draft',tasks:[
  {task_id:'task',name:'대차 이동',risk_items:[
    {risk_item_id:'r1',hazard:'충돌',current_risk_level:'상',measures:[{measure_id:'m1',text:'경로 확인'}]},
    {risk_item_id:'r2',hazard:'충돌',current_risk_level:'중',measures:[]},
  ]},
]};
function next() {return {...structuredClone(base),version:2};}

test('matches duplicate hazard names by ID when one is removed and another is edited', () => {
  const later = next();
  later.tasks[0].risk_items.shift();
  later.tasks[0].risk_items[0].current_risk_level = '하';
  const changes = compareAssessments(base,later);
  assert.deepEqual(changes.map(g=>g.kind), ['변경','제외']);
  assert.deepEqual(changes[0].fields, [{label:'현재 위험성 수준',before:'중',after:'하'}]);
  assert.deepEqual(changes[1].fields.find(f=>f.label==='추가 위험 감소 대책').before,['경로 확인']);
});

test('new database IDs for unchanged measures and timestamps do not create a user-visible change', () => {
  const later = next();
  later.tasks[0].risk_items[0].measures[0].measure_id = 'regenerated';
  later.updated_at = '2026-11-12T00:00:00Z';
  assert.deepEqual(compareAssessments(base,later),[]);
});

test('compares non-adjacent snapshots, preserving added tasks, cleared fields, and measure boundaries', () => {
  const later = next(); later.version=4; later.document_state='saved';
  later.tasks.push({task_id:'t2',name:'정리',risk_items:[{risk_item_id:'r3',hazard:'낙하',measures:[]}]});
  const [risk] = later.tasks[0].risk_items;
  risk.current_risk_level=null;
  risk.measures=[{text:'이동 전 확인'},{text:'이동 후 확인'}];
  const changed = compareAssessments(base,later);
  assert.ok(changed.some(g=>g.fields.some(f=>f.before==='작성 중' && f.after==='저장본')));
  assert.ok(changed.some(g=>g.fields.some(f=>f.label==='현재 위험성 수준' && f.after==='')));
  assert.ok(changed.some(g=>g.fields.some(f=>Array.isArray(f.after) && f.after.length===2)));
  assert.equal(changed.filter(g=>g.kind==='추가').length,2);
});

test('reports an order change only for reordered surviving items', () => {
  const later = next(); later.tasks[0].risk_items.reverse();
  const order = compareAssessments(base,later)[0].fields[0];
  assert.equal(order.label,'순서');
  assert.deepEqual(order.before,['충돌 (이전 1번)','충돌 (이전 2번)']);
  assert.deepEqual(order.after,['충돌 (이전 2번)','충돌 (이전 1번)']);
  later.tasks[0].risk_items.pop();
  assert.ok(compareAssessments(base,later).every(g=>g.fields.every(f=>f.label!=='순서')));
});
