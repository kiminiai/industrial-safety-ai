import test from 'node:test';
import assert from 'node:assert/strict';
import {createRiskApi} from '../src/api/risk-api.mjs';

const origin = 'https://synthetic.ts.net';
globalThis.location = {origin};
globalThis.sessionStorage = {getItem: () => null};
const json = () => new Response('{"status":"draft"}', {headers:{'Content-Type':'application/json'}});
const flush = async () => { for(let i=0;i<12;i++) await Promise.resolve(); };
function setup(handler) {
    const calls=[];
    const api=createRiskApi({baseUrl:origin,sameOriginProxy:true,
        fetchImpl:(url,opts)=>{ calls.push({url,opts}); return handler(opts); }});
    return {api,calls};
}
function slow(ms) {
    return opts => new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>resolve(json()),ms);
        opts.signal.addEventListener('abort',()=>{clearTimeout(timer);reject(new Error('aborted'));},{once:true});
    });
}

for(const method of ['createDraft','draftFromSelection']) {
    test(`${method} receives a 64-second result past the former 45-second limit`, async t=>{
        t.mock.timers.enable({apis:['setTimeout']});
        const {api,calls}=setup(slow(64000));
        const args=method==='createDraft' ? [{work_text:'synthetic',chunk_ids:['chk_1']},'synthetic-draft-key']
            : ['synthetic',[{citation_chunk_id:'chk_1'}],'synthetic-draft-key'];
        let state='pending';
        const result=api[method](...args).then(v=>{state='done';return v;},e=>{state=e.code;throw e;});
        t.mock.timers.tick(45000); await flush();
        assert.equal(state,'pending'); assert.equal(calls[0].opts.signal.aborted,false);
        t.mock.timers.tick(19000); await flush();
        assert.equal((await result).status,'draft'); assert.equal(calls.length,1);
        assert.equal(calls[0].opts.headers['Idempotency-Key'],'synthetic-draft-key');
        assert.equal(new URL(calls[0].url).pathname,'/api/v1/drafts');
    });
}

test('ordinary requests still stop at 45 seconds',async t=>{
    t.mock.timers.enable({apis:['setTimeout']});
    const {api,calls}=setup(slow(64000));
    const check=assert.rejects(api.summary(),e=>e.code==='REQUEST_TIMEOUT');
    t.mock.timers.tick(45000); await check;
    assert.equal(calls.length,1); assert.equal(calls[0].opts.signal.aborted,true);
});

test('generation remains bounded at 200 seconds with no automatic resubmission',async t=>{
    t.mock.timers.enable({apis:['setTimeout']});
    const {api,calls}=setup(slow(250000));
    const check=assert.rejects(api.createDraft({},'synthetic-draft-key'),e=>e.code==='REQUEST_TIMEOUT');
    t.mock.timers.tick(199999); await flush(); assert.equal(calls[0].opts.signal.aborted,false);
    t.mock.timers.tick(1); await check;
    assert.equal(calls.length,1);
    assert.equal(calls[0].opts.headers['Idempotency-Key'],'synthetic-draft-key');
});

test('explicit caller cancellation still aborts generation immediately',async()=>{
    const {api,calls}=setup(slow(250000));
    const controller=new AbortController();
    const check=assert.rejects(api.createDraft({},'synthetic-draft-key',{signal:controller.signal}),e=>e.code==='REQUEST_CANCELLED');
    controller.abort(); await check;
    assert.equal(calls.length,1); assert.equal(calls[0].opts.signal.aborted,true);
});
