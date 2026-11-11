// Actual pinned analyst BM25; synthetic corpus, SQLite and OpenAI-protocol chat stub.
import assert from 'node:assert/strict';
import {createRiskApi,assessmentUpdatePayload} from '../../clients/risk-api.mjs';
const origin='http://localhost:5173';let requests=0;
const api=createRiskApi({baseUrl:process.env.TEST_BASE_URL,getProjectKey:()=>process.env.TEST_PROJECT_KEY,
  fetchImpl:async(url,options)=>{requests++;return fetch(url,{...options,headers:{...options.headers,Origin:origin}});}});
assert.equal((await api.health()).status,'ok');assert.equal((await api.ready()).status,'ready');
const caps=await api.capabilities();assert.equal(caps.search.engine,'bm25');
assert.equal(caps.search.mode,process.env.TEST_BM25_MODE);assert.equal(caps.search.quality_validated,false);
assert.equal((await api.summary()).source_records,5);
const site=await api.createSite({name:'합성 통신 시험 현장'});
const query='대차 운반',expected=JSON.parse(process.env.TEST_EXPECTED_SEARCH);
const search=await api.search(query,5);
assert.deepEqual(search.items.map(x=>[x.document_id,x.score]),expected);
const candidates=await api.searchCandidates({query,scenario_id:'SYNTHETIC',limit:5,candidate_limit:5});
assert.deepEqual(candidates.items.map(x=>[x.document_id,x.score]),expected);
const hit=candidates.items[0];assert.equal(hit.relevance,null);assert.equal(hit.evidence_relation,'unreviewed');
assert.equal((await api.getEvidence(hit.citation_chunk_id)).chunk_id,hit.citation_chunk_id);
const excluded=await api.searchCandidates({query,limit:5,candidate_limit:5,
  exclude_document_uids:[hit.document_uid],expected_search_fingerprint:candidates.search_fingerprint});
assert.ok(excluded.items.every(x=>x.document_uid!==hit.document_uid));
await assert.rejects(api.searchCandidates({query,limit:5,candidate_limit:5,
  exclude_document_uids:[hit.document_uid],expected_search_fingerprint:'0'.repeat(64)}),e=>e.code==='SEARCH_VERSION_CONFLICT');
const draft=await api.draftFromSelection(query,[hit],'actual-search-draft-0001');
assert.equal((await api.draftFromSelection(query,[hit],'actual-search-draft-0001')).run_id,draft.run_id);
assert.equal((await api.getDraft(draft.run_id)).status,'succeeded');
const preview=await api.previewAssessment(draft.run_id,{site_id:site.site_id,title:'합성 통신 평가표',
  task_name:'대차 운반',selected_candidate_indexes:[0]});
assert.equal(preview.model_called,false);assert.equal(preview.assessment_created,false);
assert.equal(preview.payload.tasks[0].risk_items[0].current_measures,null);
assert.deepEqual(preview.payload.tasks[0].risk_items[0].measures,[]);
assert.ok(preview.review.items[0].citation_chunk_ids.includes(hit.citation_chunk_id));
const checks=await api.checkAssessment(preview.payload);assert.ok(checks.warning_count>0);
assert.equal((await api.summary()).assessments,0);
// Explicit simulated human edits and save. Input presence is not a safety verdict.
const payload=structuredClone(preview.payload);payload.document_state='saved';
Object.assign(payload.tasks[0].risk_items[0],{current_measures:'작성자 입력 조치',current_risk_level:'중',
  expected_risk_level:'하',measures:[{text:'작성자 검토 후 선택한 대책'}]});
const saved=await api.createAssessment(payload,'actual-search-save-0001');
const detail=await api.getAssessment(saved.assessment_id);
assert.equal(detail.tasks[0].risk_items[0].origin_run_id,draft.run_id);
const checked=await api.assessmentChecks(saved.assessment_id,1);
assert.equal(checked.safety_assessed,false);assert.equal(checked.warning_count,0);
const updated=await api.updateAssessment(saved.assessment_id,
  assessmentUpdatePayload(detail,{title:'사람이 수정한 합성 평가표'}),'actual-search-update-0001');
assert.equal(updated.version,2);
await assert.rejects(api.downloadAssessment(saved.assessment_id,1),e=>e.status===409);
const workbook=await api.downloadAssessment(saved.assessment_id,2);
assert.equal(workbook.fileName,'risk-assessment-v2.xlsx');
assert.deepEqual(new Uint8Array(await workbook.blob.arrayBuffer()).slice(0,4),new Uint8Array([80,75,3,4]));
assert.equal((await api.summary()).source_records,5);
console.log(JSON.stringify({status:'passed',client_requests:requests,transport:'real_loopback_http',
  search:'actual_pinned_analysis_bm25',mode:process.env.TEST_BM25_MODE,ranking_preserved:true,
  corpus:'synthetic_only',model:'synthetic_http_protocol_stub_NOT_LLM',database:'sqlite_explicit_test_copy',
  actual_frontend_ui_tested:false,actual_mysql_tested:false,actual_llm_tested:false}));
