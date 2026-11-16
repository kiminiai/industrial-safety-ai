import test from 'node:test';
import assert from 'node:assert/strict';
import {assessmentUpdatePayload} from '../src/api/risk-api.mjs';
test('editing a saved assessment keeps its current-control list and each distinct implementation record',()=>{
 const detail={version:3,site_id:'s',title:'test',tasks:[{task_id:'t',name:'t',risk_items:[{
  risk_item_id:'r',hazard:'h',current_measures:'a\nb',current_measure_items:['a','b'],measures:[
   {measure_id:'m1',text:'same',implementation:{status:'implemented',confirmed_by:'tester',confirmed_on:'2026-11-16',note:'record'}},
   {measure_id:'m2',text:'same',implementation:{status:'not_started'}}]}]}]};
 const payload=assessmentUpdatePayload(detail);
 assert.equal(payload.expected_version,3);
 const risk=payload.tasks[0].risk_items[0];
 assert.deepEqual(risk.current_measure_items,['a','b']);
 assert.equal(risk.measures[0].implementation.confirmed_by,'tester');
 assert.equal(risk.measures[1].implementation.status,'not_started');
 assert.equal('measure_id' in risk.measures[0],false);
 risk.current_measure_items.push('c');risk.measures[0].implementation.note='changed';
 assert.equal(detail.tasks[0].risk_items[0].current_measure_items.length,2);
 assert.equal(detail.tasks[0].risk_items[0].measures[0].implementation.note,'record');
});
