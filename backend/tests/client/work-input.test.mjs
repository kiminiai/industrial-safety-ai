import test from 'node:test';
import assert from 'node:assert/strict';
import {createRiskApi} from '../../clients/risk-api.mjs';

test('work input preview preserves original text and never saves or retries automatically', async()=>{
  let calls=0;
  const body={message:'  현장명: 합성 창고\n',filled_fields:['site_name']};
  const api=createRiskApi({baseUrl:'http://localhost:8000',getProjectKey:()=> 'synthetic-key-'+'x'.repeat(32),
    fetchImpl:async(url,options)=>{
      calls++;assert.ok(url.endsWith('/api/v1/work-input/preview'));
      assert.equal(options.method,'POST');assert.equal(options.headers['Idempotency-Key'],undefined);
      assert.deepEqual(JSON.parse(options.body),body);
      return Response.json({error:{code:'MODEL_BUSY',message:'처리 중'}},{status:429});
    }});
  await assert.rejects(api.previewWorkInput(body),e=>e.status===429);
  assert.equal(calls,1);
});
