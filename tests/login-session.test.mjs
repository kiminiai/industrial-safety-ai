import test from 'node:test';
import assert from 'node:assert/strict';
import {createRiskApi} from '../src/api/risk-api.mjs';
import {storeSession,accessToken} from '../src/api/session.mjs';
const values=new Map();globalThis.sessionStorage={getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,String(v)),removeItem:k=>values.delete(k)};
globalThis.window=new EventTarget();globalThis.location={origin:'https://example.ts.net'};
const user={user_id:'usr_test_worker',username:'worker-test',role:'worker'};
test('password sent only to login and server session attached to API/logout',async()=>{
 values.clear();const calls=[];
 const api=createRiskApi({baseUrl:location.origin,sameOriginProxy:true,fetchImpl:async(url,options)=>{calls.push({url,options});return new Response('{}',{headers:{'Content-Type':'application/json'}});}});
 await api.login('worker-test','synthetic-password');assert.equal(calls[0].options.headers.Authorization,undefined);
 assert.deepEqual(JSON.parse(calls[0].options.body),{username:'worker-test',password:'synthetic-password'});
 storeSession('synthetic-token',user);await api.currentUser();await api.logout();
 assert.equal(calls[1].options.headers.Authorization,'Bearer synthetic-token');assert.equal(calls[2].options.method,'POST');
 assert.equal([...values.values()].includes('synthetic-password'),false);
});
test('401 from protected API clears stale token and display identity',async()=>{
 storeSession('expired-token',user);
 const api=createRiskApi({baseUrl:location.origin,sameOriginProxy:true,fetchImpl:async()=>new Response('{"error":{"code":"AUTH_REQUIRED"}}',{status:401})});
 await assert.rejects(api.currentUser(),e=>e.status===401);assert.equal(accessToken(),null);assert.equal(values.get('userRole'),undefined);
});
test('failed login does not send or silently reuse previous bearer token',async()=>{
 storeSession('previous-token',user);let authorization;
 const api=createRiskApi({baseUrl:location.origin,sameOriginProxy:true,fetchImpl:async(_,o)=>{authorization=o.headers.Authorization;return new Response('{"error":{"code":"LOGIN_FAILED"}}',{status:401});}});
 await assert.rejects(api.login('worker-test','bad'),e=>e.code==='LOGIN_FAILED');assert.equal(authorization,undefined);assert.equal(accessToken(),'previous-token');
});
