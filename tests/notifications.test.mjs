import test from 'node:test';
import assert from 'node:assert/strict';
import {createRiskApi} from '../src/api/risk-api.mjs';
const values=new Map([['safemate-auth-token','synthetic-token']]);
globalThis.sessionStorage={getItem:k=>values.get(k)??null,removeItem:k=>values.delete(k)};
globalThis.window=new EventTarget();globalThis.location={origin:'https://example.ts.net'};
function client(calls){return createRiskApi({baseUrl:location.origin,sameOriginProxy:true,fetchImpl:async(url,options)=>{calls.push({url,options});return new Response('{}',{headers:{'Content-Type':'application/json'}});}});}
test('worker directory is server-owned and forced to worker role',async()=>{
 const calls=[];await client(calls).listWorkers({role:'admin',limit:100,offset:100});
 const url=new URL(calls[0].url);assert.equal(url.pathname,'/api/v1/admin/users');assert.equal(url.searchParams.get('role'),'worker');assert.equal(url.searchParams.get('offset'),'100');assert.equal(calls[0].options.headers.Authorization,'Bearer synthetic-token');
});
test('reminder uses explicit recipient IDs/current document version and stable retry key',async()=>{
 const calls=[],api=client(calls),body={assessment_id:'assessment-test',expected_version:2,recipient_ids:['usr_worker']};
 await api.sendReminder(body,'reminder-retry-001');await api.sendReminder(body,'reminder-retry-001');
 assert.equal(calls.length,2);assert.deepEqual(JSON.parse(calls[0].options.body),body);assert.equal(calls[0].options.headers['Idempotency-Key'],calls[1].options.headers['Idempotency-Key']);assert.equal(calls[0].options.method,'POST');
});
test('inbox and read mutation use authenticated backend instead of browser notifications',async()=>{
 const calls=[],api=client(calls);await api.listNotifications({limit:50,offset:50});await api.markNotificationRead('ntf_test');
 assert.equal(new URL(calls[0].url).searchParams.get('offset'),'50');assert.equal(new URL(calls[1].url).pathname,'/api/v1/notifications/ntf_test/read');assert.equal(calls[1].options.method,'PUT');assert.equal(calls[1].options.headers.Authorization,'Bearer synthetic-token');
});
