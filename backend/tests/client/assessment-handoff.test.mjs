import test from 'node:test';
import assert from 'node:assert/strict';
import {createRiskApi} from '../../clients/risk-api.mjs';
const mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
const make=fetchImpl=>createRiskApi({baseUrl:'http://localhost:8000',getProjectKey:()=> 'synthetic-project-key-0000000000000000',fetchImpl});

test('server preview is a read-only POST with explicit selection and no write key',async()=>{
  const payload={site_id:'site_1',title:'합성 평가',task_name:'합성 작업',selected_candidate_indexes:[1,0]};
  const api=make(async(url,o)=>{
    assert.equal(new URL(url).pathname,'/api/v1/drafts/run_1/assessment-preview');
    assert.equal(o.method,'POST');assert.deepEqual(JSON.parse(o.body),payload);
    assert.equal(o.headers['Idempotency-Key'],undefined);return Response.json({assessment_created:false});
  });
  assert.equal((await api.previewAssessment('run_1',payload)).assessment_created,false);
});

test('candidate window forwards query, exclusions and fingerprint without reranking',async()=>{
  const payload={query:'경사면 운반',limit:5,candidate_limit:20,exclude_document_uids:['a'.repeat(64)+':DOC-00001'],expected_search_fingerprint:'b'.repeat(64)};
  const result={items:[{rank:3,score:0.2}],search:{engine:'bm25'}};
  const api=make(async(url,o)=>{
    assert.equal(new URL(url).pathname,'/api/v1/search/candidates');
    assert.equal(o.method,'POST'); assert.deepEqual(JSON.parse(o.body),payload);
    assert.equal(o.headers['Idempotency-Key'],undefined);
    return Response.json(result);
  });
  assert.deepEqual(await api.searchCandidates(payload),result);
});
test('unsaved checks are read-only and preserve incomplete fields',async()=>{
  const payload={tasks:[],title:''};
  const result={warnings:[{code:'MISSING_HAZARD'}],safety_validated:false};
  const api=make(async(url,o)=>{
    assert.equal(new URL(url).pathname,'/api/v1/assessment-checks');
    assert.deepEqual(JSON.parse(o.body),payload);
    assert.equal(o.headers['Idempotency-Key'],undefined);
    return Response.json(result);
  });
  assert.deepEqual(await api.checkAssessment(payload),result);
});
test('stored checks request an explicit revision',async()=>{
  const api=make(async(url,o)=>{
    assert.equal(new URL(url).pathname,'/api/v1/assessments/a_1/checks');
    assert.equal(new URL(url).searchParams.get('version'),'3');
    assert.equal(o.method,'GET'); return Response.json({version:3});
  });
  assert.deepEqual(await api.assessmentChecks('a_1',3),{version:3});
});
test('Excel download preserves expected revision and ignores server supplied filename',async()=>{
  const api=make(async(url,o)=>{
    assert.equal(new URL(url).searchParams.get('expected_version'),'4');
    assert.equal(new URL(url).pathname,'/api/v1/assessments/a_1/export.xlsx');
    assert.equal(o.headers.Accept,mime);
    assert.equal(o.cache,'no-store');
    return new Response(new Uint8Array([80,75,3,4]),{headers:{'Content-Type':mime+'; charset=binary','Content-Disposition':'attachment; filename="../../bad.xlsx"','X-Request-ID':'trace-4'}});
  });
  const file=await api.downloadAssessment('a_1',4);
  assert.equal(file.fileName,'risk-assessment-v4.xlsx'); assert.equal(file.requestId,'trace-4');
  assert.deepEqual(new Uint8Array(await file.blob.arrayBuffer()),new Uint8Array([80,75,3,4]));
});
test('Excel version conflict is typed and does not retry',async()=>{
  let calls=0;
  const api=make(async()=>{calls++;return Response.json({error:{code:'VERSION_CONFLICT',message:'새 버전을 확인하세요.'}},{status:409});});
  await assert.rejects(api.downloadAssessment('a_1',2),e=>e.status===409&&e.code==='VERSION_CONFLICT');
  assert.equal(calls,1);
});
test('Excel JSON or HTML success is never offered as a workbook',async()=>{
  for(const type of ['application/json','text/html']){
    const api=make(async()=>new Response('{}',{headers:{'Content-Type':type}}));
    await assert.rejects(api.downloadAssessment('a_1',1),e=>e.code==='INVALID_RESPONSE');
  }
});
test('invalid check/download versions and IDs cause no requests',()=>{
  let calls=0;const api=make(async()=>{calls++;return Response.json({});});
  for(const version of [undefined,0,1.5,'2',2147483648]){
    assert.throws(()=>api.downloadAssessment('a_1',version));
    assert.throws(()=>api.assessmentChecks('a_1',version));
  }
  assert.throws(()=>api.downloadAssessment('../bad',1)); assert.equal(calls,0);
});
