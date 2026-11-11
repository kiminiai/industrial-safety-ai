import test from 'node:test';
import assert from 'node:assert/strict';
import {createRiskApi} from '../../clients/risk-api.mjs';
const make=fetchImpl=>createRiskApi({baseUrl:'http://127.0.0.1:8000',getProjectKey:()=> 'synthetic-test-project-key-000000000',fetchImpl});

test('CSV client uses explicit version and returns text/csv Blob',async()=>{
  const api=make(async(url,o)=>{
    assert.equal(new URL(url).pathname,'/api/v1/assessments/a_1/export.csv');
    assert.equal(new URL(url).searchParams.get('expected_version'),'3');
    assert.equal(o.headers.Accept,'text/csv');
    return new Response('한글 CSV',{headers:{'Content-Type':'text/csv; charset=utf-8'}});
  });
  const file=await api.downloadAssessmentCsv('a_1',3);
  assert.equal(file.fileName,'risk-assessment-v3.csv');
  assert.equal(await file.blob.text(),'한글 CSV');
});

test('CSV errors remain errors and invalid versions do not send requests',async()=>{
  let calls=0;
  const api=make(async()=>{calls++;return new Response(JSON.stringify({error:{code:'VERSION_CONFLICT',message:'최신 버전 확인'}}),{status:409});});
  assert.throws(()=>api.downloadAssessmentCsv('a_1',0));
  assert.equal(calls,0);
  await assert.rejects(api.downloadAssessmentCsv('a_1',1),e=>e.code==='VERSION_CONFLICT');
  assert.equal(calls,1);
});

test('site update carries expected values and never retries a conflict',async()=>{
  let calls=0;
  const payload={name:'수정',location:null,expected_name:'이전',expected_location:'기존 위치'};
  const api=make(async(url,o)=>{
    calls++;assert.equal(o.method,'PUT');assert.deepEqual(JSON.parse(o.body),payload);
    return new Response(JSON.stringify({error:{code:'SITE_CONFLICT',message:'변경됨'}}),{status:409});
  });
  await assert.rejects(api.updateSite('site_1',payload),e=>e.code==='SITE_CONFLICT');
  assert.equal(calls,1);
});
