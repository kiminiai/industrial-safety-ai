import test from 'node:test';
import assert from 'node:assert/strict';
import {createRiskApi} from '../src/api/risk-api.mjs';
globalThis.location={origin:'https://judge.example'};
globalThis.sessionStorage={getItem:()=>null};
test('HTML gateway errors retain HTTP status without automatic generation resubmission', async () => {
    let calls=0;
    const api=createRiskApi({baseUrl:location.origin,sameOriginProxy:true,fetchImpl:async()=>{
        calls++;return new Response('<html>Bad Gateway</html>',{status:502,headers:{'Content-Type':'text/html'}});
    }});
    const payload={work_text:'가상 작업',chunk_ids:['chk_example']};
    await assert.rejects(api.createDraft(payload,'test-key-12345'),error=>error.status===502 && error.code==='UPSTREAM_UNAVAILABLE' && error.message.includes('입력과 선택은 유지'));
    assert.equal(calls,1);
    assert.deepEqual(payload,{work_text:'가상 작업',chunk_ids:['chk_example']});
});
