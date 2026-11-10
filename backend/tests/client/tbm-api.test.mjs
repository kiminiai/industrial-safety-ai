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
