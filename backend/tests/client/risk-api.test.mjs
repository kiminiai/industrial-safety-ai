import test from 'node:test';
import assert from 'node:assert/strict';
import {createRiskApi,RiskApiError,draftRequestFromSelection,assessmentUpdatePayload} from '../../clients/risk-api.mjs';
const KEY='synthetic-only-project-key-for-unit-test-123';
function setup(handler=()=>new Response('{}',{status:200}),options={}) {
 const calls=[];return {calls,api:createRiskApi({baseUrl:'http://127.0.0.1:8000',getProjectKey:()=>KEY,
 fetchImpl:async(...a)=>{calls.push(a);return handler(...a);},...options})};
}
const cases=[['health',[],'GET','/health'],['ready',[],'GET','/ready'],
 ['capabilities',[],'GET','/api/v1/capabilities'],['summary',[],'GET','/api/v1/data/summary'],
 ['listSites',[],'GET','/api/v1/sites'],['createSite',[{name:'합성 현장'}],'POST','/api/v1/sites'],
 ['listHazards',[],'GET','/api/v1/hazards'],['getHazard',['cat_1'],'GET','/api/v1/hazards/cat_1'],
 ['getEvidence',['chk_1'],'GET','/api/v1/sources/chunks/chk_1'],['search',['대차 & 물품',5],'GET','/api/v1/search'],
 ['searchRiskCandidates',[{query:'합성'}],'POST','/api/v1/search/risk-candidates'],
 ['clarify',[{work_text:'합성'}],'POST','/api/v1/search/clarify'],['refine',[{work_text:'합성',answers:[]}],'POST','/api/v1/search/refine'],
 ['createDraft',[{work_text:'합성',chunk_ids:['chk_1']},'draft-key-001'],'POST','/api/v1/drafts'],
 ['getDraft',['run_1'],'GET','/api/v1/drafts/run_1'],['createAssessment',[{title:'합성'},'create-key-001'],'POST','/api/v1/assessments'],
 ['updateAssessment',['a_1',{expected_version:2},'update-key-001'],'PUT','/api/v1/assessments/a_1'],
 ['listAssessments',[],'GET','/api/v1/assessments'],['getAssessment',['a_1'],'GET','/api/v1/assessments/a_1'],
 ['revisions',['a_1'],'GET','/api/v1/assessments/a_1/revisions'],['revision',['a_1',2],'GET','/api/v1/assessments/a_1/revisions/2']];
for (const [name,args,method,path] of cases) test(`route ${name}`,async()=>{
 const {api,calls}=setup();await api[name](...args);assert.equal(calls.length,1);
 const [url,opts]=calls[0];assert.equal(new URL(url).pathname,path);assert.equal(opts.method,method);
 assert.equal(opts.credentials,'omit');assert.equal(opts.redirect,'error');assert.equal(opts.cache,'no-store');
 assert.equal(opts.headers['X-Project-Key'],['health','ready'].includes(name)?undefined:KEY);
});
test('Korean query encoded',async()=>{const {api,calls}=setup();await api.search('대차 & q=bad',7);const u=new URL(calls[0][0]);assert.equal(u.searchParams.get('q'),'대차 & q=bad');assert.equal(u.searchParams.get('limit'),'7');});
test('no retry; request key unchanged',async()=>{const {api,calls}=setup(()=>{throw Error('secret');});await assert.rejects(api.createAssessment({},'same-key-001'),e=>e.code==='NETWORK_ERROR'&&!e.message.includes('secret'));assert.equal(calls.length,1);assert.equal(calls[0][1].headers['Idempotency-Key'],'same-key-001');});
test('site retry uses the caller key without automatic resubmission',async()=>{
 const {api,calls}=setup(()=>{throw Error('synthetic disconnect');});
 for(let attempt=0;attempt<2;attempt++)await assert.rejects(api.createSite({name:'합성 현장'},{requestKey:'same-site-key-001'}),e=>e.code==='NETWORK_ERROR');
 assert.equal(calls.length,2);
 assert.ok(calls.every(([,options])=>options.headers['Idempotency-Key']==='same-site-key-001'));
 assert.equal(calls[0][1].body,calls[1][1].body);
});
test('typed HTTP error',async()=>{const {api}=setup(()=>new Response(JSON.stringify({error:{code:'VERSION_CONFLICT',message:'수정 충돌'}}),{status:409,headers:{'X-Request-ID':'trace','Retry-After':'2'}}));await assert.rejects(api.capabilities(),e=>e instanceof RiskApiError&&e.status===409&&e.code==='VERSION_CONFLICT'&&e.requestId==='trace'&&e.retryAfter==='2');});
test('HTML error redacted',async()=>{const {api}=setup(()=>new Response('private content',{status:502}));await assert.rejects(api.summary(),e=>e.code==='INVALID_RESPONSE'&&!e.message.includes('private'));});
test('timeout',async()=>{const {api,calls}=setup((u,{signal})=>new Promise((r,j)=>signal.addEventListener('abort',()=>j(Error()))),{timeoutMs:5});await assert.rejects(api.summary(),e=>e.code==='REQUEST_TIMEOUT');assert.equal(calls.length,1);});
test('caller cancellation',async()=>{const {api}=setup((u,{signal})=>new Promise((r,j)=>signal.addEventListener('abort',()=>j(Error()))));const c=new AbortController();const p=api.summary({signal:c.signal});setTimeout(()=>c.abort(),5);await assert.rejects(p,e=>e.code==='REQUEST_CANCELLED');});
test('pre-cancel sends nothing',async()=>{const {api,calls}=setup();const c=new AbortController();c.abort();await assert.rejects(api.summary({signal:c.signal}),e=>e.code==='REQUEST_CANCELLED');assert.equal(calls.length,0);});
test('citation not DOC and dedupe',()=>{const x={document_id:'DOC-00001',citation_chunk_id:'chk_1',evidence:{chunk_id:'chk_1'}};assert.deepEqual(draftRequestFromSelection('합성',[x,x]).chunk_ids,['chk_1']);});
test('old evidence response',()=>assert.deepEqual(draftRequestFromSelection('합성',[{evidence:{chunk_id:'chk_1'}}]).chunk_ids,['chk_1']));
test('mismatch blocked',()=>assert.throws(()=>draftRequestFromSelection('합성',[{citation_chunk_id:'chk_1',evidence:{chunk_id:'chk_2'}}])));
test('empty selection blocked',()=>assert.throws(()=>draftRequestFromSelection('합성',[])));
test('draft helper preserves current context',async()=>{const {api,calls}=setup();await api.draftFromSelection('확인된 장비',[{evidence:{chunk_id:'chk_1'}}],'draft-001');assert.deepEqual(JSON.parse(calls[0][1].body),{work_text:'확인된 장비',chunk_ids:['chk_1']});});
test('update preserves IDs author provenance',()=>{const d={site_id:'s',title:'합성',author_name:'가상작성자',version:2,assessment_id:'a',tasks:[{task_id:'t',name:'작업',risk_items:[{risk_item_id:'r',catalog_id:'c',origin_run_id:'run_1',hazard:'합성',version:1,measures:[{measure_id:'m',text:'조치'}]}]}]};const original=structuredClone(d);const p=assessmentUpdatePayload(d,{title:'수정'});assert.equal(p.author_name,'가상작성자');assert.equal(p.assessment_id,undefined);assert.equal(p.expected_version,2);assert.deepEqual(p.tasks[0].risk_items[0].measures,[{text:'조치'}]);assert.deepEqual(d,original);assert.throws(()=>assessmentUpdatePayload(d,{version:5}));});
for (const url of ['http://external.example','http://user:pass@localhost:8000','https://host/api/v1','https://host?secret=x','ftp://host']) test(`invalid root ${url}`,()=>assert.throws(()=>setup(undefined,{baseUrl:url})));
test('bad key sends nothing',async()=>{const {api,calls}=setup(undefined,{getProjectKey:()=>''});await assert.rejects(api.summary(),e=>e.code==='PROJECT_KEY_REQUIRED');assert.equal(calls.length,0);});
test('missing write key',()=>{const {api}=setup();assert.throws(()=>api.createAssessment({},undefined));});
test('invalid version blocked',()=>assert.throws(()=>setup().api.updateAssessment('a',{expected_version:0},'valid-key-001')));
test('ID path escape blocked',()=>assert.throws(()=>setup().api.getHazard('../secret')));
test('partial detail not deletion',()=>{assert.throws(()=>assessmentUpdatePayload({version:1,tasks:[{name:'작업'}]}));assert.throws(()=>assessmentUpdatePayload({version:1,tasks:[{risk_items:[{}]}]}));});
test('bad serialization not network error',async()=>{const {api,calls}=setup();const x={};x.self=x;await assert.rejects(api.createSite(x),e=>e.code==='INVALID_REQUEST_BODY');assert.equal(calls.length,0);});
