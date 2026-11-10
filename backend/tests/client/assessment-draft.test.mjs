import test from 'node:test';
import assert from 'node:assert/strict';
import {assessmentDraftFromSelection as convert} from '../../clients/assessment-draft.mjs';
const context=()=>({site_id:'site_1',title:'합성 평가표',task_name:'대차 이동',work_text:'사용자가 확인한 작업조건'});
const draft=()=>({run_id:'run_1',status:'draft',data:{candidates:[
  {hazard:'합성 접촉 위험',suggested_current_measures:'과거 사례에 있던 조치',proposed_reduction_measures:['AI 제안 조치'],citation_chunk_ids:['chk_1','chk_2']},
  {hazard:'합성 낙하 위험',suggested_current_measures:null,proposed_reduction_measures:[],citation_chunk_ids:['chk_2']}
]},evidence:[{chunk_id:'chk_1',text:'합성 근거1',source_row:2},{chunk_id:'chk_2',text:'합성 근거2',source_row:3}]});
test('only explicit selections are copied in user order with complete citations',()=>{
  const {payload,review}=convert(draft(),[1,0],context());
  assert.deepEqual(payload.tasks[0].risk_items.map(r=>r.hazard),['합성 낙하 위험','합성 접촉 위험']);
  assert.equal(payload.tasks[0].risk_items[0].origin_run_id,'run_1');
  assert.deepEqual(review.items[1].citation_chunk_ids,['chk_1','chk_2']);
  assert.equal(review.items[1].evidence[1].source_row,3);
});
test('AI proposals and historic measures never become actual measures, ratings or completion facts',()=>{
  const {payload,review}=convert(draft(),[0],context());
  const risk=payload.tasks[0].risk_items[0];
  for(const field of ['current_measures','current_risk_level','expected_risk_level','assignee_name','due_date','completed_date']) assert.equal(risk[field],null);
  assert.deepEqual(risk.measures,[]);assert.equal(risk.catalog_id,undefined);
  assert.equal(payload.document_state,'draft');assert.equal(payload.assessment_date,undefined);
  assert.equal(review.status,'needs_human_review');
  assert.equal(review.items[0].suggested_current_measures,'과거 사례에 있던 조치');
  assert.deepEqual(review.items[0].proposed_reduction_measures,['AI 제안 조치']);
});
test('input conditions stay explicit and are not inferred from reference text',()=>{
  const c={...context(),conditions:'사용자가 입력한 경사면',author_name:'합성 작성자'};
  const {payload}=convert(draft(),[0],c);
  assert.equal(payload.tasks[0].description,c.work_text);assert.equal(payload.tasks[0].conditions,c.conditions);
  assert.equal(payload.author_name,c.author_name);assert.equal(convert(draft(),[0],context()).payload.tasks[0].conditions,'');
});
test('mutating preview or review cannot mutate source responses or another preview',()=>{
  const d=draft(),c=context(),before=structuredClone(d);const result=convert(d,[0],c);
  result.review.items[0].evidence[0].text='edited';result.review.items[0].proposed_reduction_measures.push('edited');
  result.payload.tasks[0].risk_items[0].hazard='edited';assert.deepEqual(d,before);
  assert.equal(convert(d,[0],c).review.items[0].evidence[0].text,'합성 근거1');
});
test('running, failed or unknown run state cannot enter an assessment',()=>{
  for(const status of ['running','failed','saved',undefined]) assert.throws(()=>convert({...draft(),status},[0],context()));
  assert.equal(convert({...draft(),status:'succeeded'},[0],context()).payload.document_state,'draft');
});
test('empty, repeated, out of range and noninteger selections are rejected',()=>{
  for(const selection of [[],[0,0],[-1],[2],[0.5],['0'],null]) assert.throws(()=>convert(draft(),selection,context()));
});
test('foreign or missing citations cannot be silently dropped or replaced with first reference',()=>{
  for(const citations of [[],['chk_foreign'],['DOC-00001'],null]) {
    const d=draft();d.data.candidates[0].citation_chunk_ids=citations;assert.throws(()=>convert(d,[0],context()));
  }
  const d=draft();d.evidence.push({...d.evidence[0],text:'conflicting'});assert.throws(()=>convert(d,[0],context()));
});
test('missing work context and injected save state are rejected',()=>{
  for(const c of [{...context(),site_id:null},{...context(),work_text:' '},{...context(),task_name:''},
    {...context(),title:'x'.repeat(301)},{...context(),document_state:'saved'},{...context(),completed_date:'2026-11-10'}]) assert.throws(()=>convert(draft(),[0],c));
});
test('malformed selected model text and proposals are rejected',()=>{
  for(const changes of [{hazard:' '},{hazard:'\ud800'},{proposed_reduction_measures:'not a list'},
    {proposed_reduction_measures:['']},{suggested_current_measures:{text:'not text'}}]){
    const d=draft();Object.assign(d.data.candidates[0],changes);assert.throws(()=>convert(d,[0],context()));
  }
});
