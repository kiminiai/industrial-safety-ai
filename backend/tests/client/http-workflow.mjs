// Synthetic contract fixture. This is not the team's browser UI or a real LLM.
import assert from 'node:assert/strict';
import {createRiskApi,assessmentUpdatePayload} from '../../clients/risk-api.mjs';
import {assessmentDraftFromSelection} from '../../clients/assessment-draft.mjs';
const baseUrl=process.env.TEST_BASE_URL,key=process.env.TEST_PROJECT_KEY;
let requests=0;
const api=createRiskApi({baseUrl,getProjectKey:()=>key,fetchImpl:async(...a)=>{requests++;return fetch(...a);}});
assert.equal((await api.health()).status,'ok');assert.equal((await api.ready()).status,'ready');
assert.equal((await api.capabilities()).model_status.reachability,'not_probed');
assert.equal((await api.summary()).source_records,2);
const site=await api.createSite({name:'합성 시험 현장',location:'가상 위치'});
assert.ok((await api.listSites()).items.some(s=>s.site_id===site.site_id));
const siteBefore=await api.getSite(site.site_id);
const siteEdit={name:'수정한 합성 현장',location:null,expected_name:siteBefore.name,expected_location:siteBefore.location};
assert.equal((await api.updateSite(site.site_id,siteEdit)).name,siteEdit.name);
await assert.rejects(api.updateSite(site.site_id,siteEdit),e=>e.code==='SITE_CONFLICT'&&e.status===409);
const catalog=(await api.listHazards()).items;assert.equal(catalog.length,2);
const selected=await api.getHazard(catalog[0].catalog_id);
assert.equal((await api.getEvidence(selected.chunk_id)).chunk_id,selected.chunk_id);
assert.equal((await api.search('합성 작업',2)).items.length,2);
const clarification=await api.clarify({work_text:'합성 작업',requested_fields:['equipment'],answers:[]});
assert.equal(clarification.user_questions[0].field,'equipment');
const refined=await api.refine({work_text:'합성 작업',answers:[{field:'equipment',status:'provided',value:'합성 대차'}],limit:2});
assert.ok(refined.request_context.effective_query.includes('합성 대차'));
const draft=await api.draftFromSelection(refined.request_context.effective_query,[refined.items[0]],'fixture-draft-01');
assert.equal(draft.status,'draft');
const replay=await api.createDraft({work_text:refined.request_context.effective_query,chunk_ids:[refined.items[0].evidence.chunk_id]},'fixture-draft-01');
assert.equal(replay.run_id,draft.run_id);
const run=await api.getDraft(draft.run_id);assert.equal(run.status,'succeeded');assert.ok(run.model_name.includes('synthetic'));
// Explicit simulated human review. No automatic safety decision or submission.
const preview=assessmentDraftFromSelection(draft,[0],{site_id:site.site_id,title:'합성 검토 평가',
 author_name:'합성 작성자',task_name:'합성 작업',work_text:refined.request_context.effective_query,conditions:'별도 검토'});
assert.equal(preview.payload.document_state,'draft');assert.equal(preview.payload.tasks[0].risk_items[0].current_measures,null);
assert.ok(preview.review.items[0].citation_chunk_ids.includes(refined.items[0].evidence.chunk_id));
assert.deepEqual(preview.payload.tasks[0].risk_items[0].measures,[]);
const serverPreview=await api.previewAssessment(draft.run_id,{site_id:site.site_id,title:'합성 검토 평가',
 author_name:'합성 작성자',task_name:'합성 작업',conditions:'별도 검토',selected_candidate_indexes:[0]});
assert.equal(serverPreview.assessment_created,false);assert.equal(serverPreview.model_called,false);
// Server preview separates the copied task title from the body; the original
// generation input remains verbatim in the stored run.
assert.equal([serverPreview.payload.tasks[0].name,serverPreview.payload.tasks[0].description].join('\n'),refined.request_context.effective_query);
assert.equal(run.work_text,refined.request_context.effective_query);
assert.deepEqual(serverPreview.review.items[0].citation_chunk_ids,preview.review.items[0].citation_chunk_ids);
const payload=structuredClone(serverPreview.payload);payload.document_state='saved';
payload.tasks[0].risk_items[0].hazard='사람이 검토한 합성 위험';
payload.tasks[0].risk_items[0].measures=[{text:'사람이 입력한 합성 조치'}];
const checks=await api.checkAssessment(payload);
assert.ok(checks.warning_count>0);assert.equal(checks.safety_assessed,false);
assert.equal((await api.summary()).assessments,0); // Checks never save a document.
const saved=await api.createAssessment(payload,'fixture-save-01');
assert.equal((await api.createAssessment(payload,'fixture-save-01')).assessment_id,saved.assessment_id);
assert.equal((await api.listAssessments({site_id:site.site_id})).total,1);
const detail=await api.getAssessment(saved.assessment_id);assert.equal(detail.author_name,'합성 작성자');
const update=assessmentUpdatePayload(detail,{title:'수정 후 합성 평가'});
const changed=await api.updateAssessment(saved.assessment_id,update,'fixture-update-01');
assert.equal(changed.version,2);assert.equal(changed.author_name,'합성 작성자');
assert.equal((await api.revisions(saved.assessment_id)).items.length,2);
assert.equal((await api.revision(saved.assessment_id,1)).title,payload.title);
const storedChecks=await api.assessmentChecks(saved.assessment_id,1);
assert.equal(storedChecks.version,1);assert.equal(storedChecks.safety_assessed,false);
await assert.rejects(api.downloadAssessment(saved.assessment_id,1),e=>e.code==='VERSION_CONFLICT'&&e.status===409);
const workbook=await api.downloadAssessment(saved.assessment_id,2);
assert.equal(workbook.fileName,'risk-assessment-v2.xlsx');
const csvFile=await api.downloadAssessmentCsv(saved.assessment_id,2);
assert.equal(csvFile.fileName,'risk-assessment-v2.csv');
assert.ok((await csvFile.blob.text()).includes('사람이 검토한 합성 위험'));
await assert.rejects(api.downloadAssessmentCsv(saved.assessment_id,1),e=>e.code==='VERSION_CONFLICT'&&e.status===409);
assert.deepEqual(new Uint8Array(await workbook.blob.arrayBuffer()).slice(0,4),new Uint8Array([80,75,3,4]));
await assert.rejects(api.updateAssessment(saved.assessment_id,update,'fixture-update-02'),e=>e.code==='VERSION_CONFLICT'&&e.status===409);
await assert.rejects(api.createAssessment({...payload,title:'다른 내용'},'fixture-save-01'),e=>e.status===409);
await assert.rejects(api.getEvidence('missing_fixture_chunk'),e=>e.status===404);
const wrong=createRiskApi({baseUrl,getProjectKey:()=> 'wrong-synthetic-key-12345678901234567890'});
await assert.rejects(wrong.summary(),e=>e.status===401);
assert.equal((await api.search('SEARCH_FIXTURE_NO_RESULTS',1)).state,'no_results');
assert.equal((await api.summary()).assessments,1);
console.log(JSON.stringify({status:'passed',client_requests:requests,transport:'real_loopback_http',
 database:'sqlite_explicit_test_copy',search:'synthetic_contract_provider',model:'synthetic_contract_provider',
 actual_frontend_ui_tested:false,actual_mysql_tested:false,actual_llm_tested:false}));
