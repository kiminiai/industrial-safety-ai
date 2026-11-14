import test from 'node:test';
import assert from 'node:assert/strict';
import {createRiskApi} from '../../clients/risk-api.mjs';
const token='synthetic-project-key-0000000000000000';
const mime='application/vnd.openxmlformats-officedocument.presentationml.presentation';
const make=fetchImpl=>createRiskApi({baseUrl:'http://localhost:8000',getProjectKey:()=>token,fetchImpl});

test('TBM generation preserves write key and explicit revision',async()=>{
  const calls=[];
  const api=make(async(url,o)=>{calls.push([url,o]);return new Response(JSON.stringify({version:3}),{headers:{'Content-Type':'application/json'}});});
  assert.deepEqual(await api.generateTbmEducation('tbm_1',2,'tbm-generate-001'),{version:3});
  assert.equal(calls.length,1);
  assert.equal(calls[0][1].headers['Idempotency-Key'],'tbm-generate-001');
  assert.deepEqual(JSON.parse(calls[0][1].body),{expected_version:2});
});
test('LLM proposal preview carries the saved version and instruction without a write key or retry',async()=>{
  let calls=0;
  const api=make(async(url,o)=>{
    calls++;assert.ok(url.endsWith('/tbm/preparations/tbm_1/education/generate-preview'));
    assert.equal(o.method,'POST');assert.equal(o.headers['Idempotency-Key'],undefined);
    assert.deepEqual(JSON.parse(o.body),{expected_version:3,instruction:'두 항목으로 줄여 주세요'});
    return Response.json({error:{code:'MODEL_BUSY',message:'잠시 후 다시 요청하세요'}},{status:429});
  });
  await assert.rejects(api.previewTbmEducation('tbm_1',3,'두 항목으로 줄여 주세요'),e=>e.status===429);
  assert.equal(calls,1);
});
test('PPTX is returned as a Blob with a safe filename',async()=>{
  const api=make(async(url,o)=>{
    assert.equal(new URL(url).searchParams.get('version'),'7');
    assert.equal(o.headers['X-Project-Key'],token);
    assert.equal(o.credentials,'omit');
    return new Response(new Uint8Array([80,75,3,4]),{headers:{'Content-Type':mime}});
  });
  const file=await api.downloadTbmEducation('tbm_1',7);
  assert.equal(file.fileName,'tbm-education-v7.pptx');
  assert.deepEqual(new Uint8Array(await file.blob.arrayBuffer()),new Uint8Array([80,75,3,4]));
});
test('media selection preserves ordered fingerprints and the write key',async()=>{
  const body={expected_version:4,selections:[{media_id:'image_1',sha256:'a'.repeat(64)}]};
  const calls=[];
  const api=make(async(url,o)=>{calls.push([url,o]);return Response.json({version:5});});
  await api.listTbmMedia();await api.setTbmEducationMedia('tbm_1',body,'media-select-0001');
  assert.equal(calls[0][1].method,'GET');assert.ok(calls[0][0].endsWith('/tbm/media'));
  assert.equal(calls[1][1].method,'PUT');assert.equal(calls[1][1].headers['Idempotency-Key'],'media-select-0001');
  assert.ok(calls[1][0].endsWith('/tbm/preparations/tbm_1/education/media'));
  assert.deepEqual(JSON.parse(calls[1][1].body),body);
});
test('download JSON errors stay typed and are never saved as files',async()=>{
  const api=make(async()=>new Response(JSON.stringify({error:{code:'TBM_PPTX_DISABLED',message:'출력 비활성'}}),{status:503}));
  await assert.rejects(api.downloadTbmEducation('tbm_1',2),e=>e.code==='TBM_PPTX_DISABLED'&&e.status===503);
});
test('wrong successful content type is rejected',async()=>{
  const api=make(async()=>new Response('<html>login</html>',{headers:{'Content-Type':'text/html'}}));
  await assert.rejects(api.downloadTbmEducation('tbm_1',2),e=>e.code==='INVALID_RESPONSE');
});
test('invalid version or resource ID sends no request',async()=>{
  let calls=0;const api=make(async()=>{calls++;return new Response('{}');});
  assert.throws(()=>api.downloadTbmEducation('../other',2));
  assert.throws(()=>api.downloadTbmEducation('tbm_1',0));
  assert.equal(calls,0);
});

test('TBM input update preserves the complete explicit body and has no retry on conflict',async()=>{
  let calls=0;const payload={expected_version:2,site_id:'site_1',title:'합성 준비',work_date:'2026-11-10',
    work_text:'사용자 입력',weather:null,assessment_reference:{assessment_id:'a_1',version:1},reference_chunk_ids:[]};
  const api=make(async(url,o)=>{
    calls++;assert.equal(o.method,'PUT');assert.equal(o.headers['Idempotency-Key'],'tbm-input-update-001');
    assert.deepEqual(JSON.parse(o.body),payload);
    return Response.json({error:{code:'VERSION_CONFLICT',message:'새 버전 확인'}},{status:409});
  });
  await assert.rejects(api.updateTbmPreparation('tbm_1',payload,'tbm-input-update-001'),e=>e.status===409);
  assert.equal(calls,1);assert.equal(payload.expected_version,2);
});
test('TBM reference freshness is returned without updating preparation or education',async()=>{
  const calls=[],status={needs_refresh:true,reference_version:1,current_version:3};
  const api=make(async(url,o)=>{calls.push([url,o]);return Response.json(status);});
  assert.deepEqual(await api.tbmReferenceStatus('tbm_1'),status);
  assert.equal(calls.length,1);assert.equal(calls[0][1].method,'GET');
  assert.ok(calls[0][0].endsWith('/tbm/preparations/tbm_1/reference-status'));
});
test('TBM historical retrieval uses the requested version, not latest',async()=>{
  const api=make(async(url,o)=>{
    assert.ok(url.endsWith('/tbm/preparations/tbm_1/revisions/2'));
    assert.equal(o.method,'GET');return Response.json({version:2});
  });
  assert.equal((await api.tbmRevision('tbm_1',2)).version,2);
});
test('TBM invalid history versions and excessive list offset are blocked before transport',()=>{
  let calls=0;const api=make(async()=>{calls++;return Response.json({});});
  assert.throws(()=>api.tbmRevision('tbm_1',0));
  assert.throws(()=>api.updateTbmPreparation('tbm_1',{expected_version:0},'tbm-update-0001'));
  assert.throws(()=>api.listTbmPreparations({offset:100001}));assert.equal(calls,0);
});
