import test from 'node:test';
import assert from 'node:assert/strict';
import {startTelemetry, telemetry} from '../src/telemetry/index.js';

test('logout stops old account delivery; another account never inherits its pending queue',async()=>{
 const data=new Map(),storage={getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,String(v)),removeItem:k=>data.delete(k)};
 globalThis.window=new EventTarget();window.sessionStorage=storage;window.location={search:'?measurement=verification'};
 globalThis.document=new EventTarget();document.visibilityState='visible';document.hasFocus=()=>true;
 globalThis.__UI_COMMIT__='test-ui';
 const delivered=[];let online=false;
 const api={sendEventBatch:async batch=>{if(!online)throw Error('offline');delivered.push(...structuredClone(batch));return {success:true,atomic:true,items:batch.map(e=>({event_id:e.event_id,duplicate:false}))};}};
 const useOwner=id=>{storage.setItem('safemate-auth-user-id',id);storage.setItem('safemate-auth-token','test-token-'+id);};
 try{
  storage.setItem('safemate-step-events-v1','legacy-unowned-queue');useOwner('account-a');startTelemetry(true,api,'account-a');
  telemetry.enter('assessment','task_input');await telemetry.flush();assert.equal(telemetry.status().pending,1);
  const old=JSON.parse(storage.getItem('safemate-step-events-v2-account-a')).queue[0];
  storage.removeItem('safemate-auth-user-id');storage.removeItem('safemate-auth-token');window.dispatchEvent(new Event('safemate-auth-changed'));
  assert.equal(telemetry.status().current,null);
  online=true;useOwner('account-b');startTelemetry(true,api,'account-b');telemetry.enter('assessment','task_input');await telemetry.flush();
  assert.equal(telemetry.status().pending,0);assert(!delivered.some(e=>e.event_id===old.event_id));
  assert.equal(JSON.parse(storage.getItem('safemate-step-events-v2-account-a')).queue.length,1);
  assert.equal(storage.getItem('safemate-step-events-v1'),'legacy-unowned-queue');
  useOwner('account-a');startTelemetry(true,api,'account-a');await telemetry.flush();
  assert(delivered.some(e=>e.event_id===old.event_id));assert.equal(telemetry.status().pending,0);
 } finally {
  storage.removeItem('safemate-auth-user-id');window.dispatchEvent(new Event('safemate-auth-changed'));
 }
});
