import test from 'node:test';
import assert from 'node:assert/strict';
import {createStepTracker} from '../src/telemetry/tracker.mjs';

function ack(batch) { return {success:true,atomic:true,items:batch.map(e=>({event_id:e.event_id,duplicate:false}))}; }

function setup(overrides={}) {
 let clock=0,id=0;const delivered=[],data=new Map();
 const storage={getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v)};
 const config={storage,send:async batch=>{delivered.push(...structuredClone(batch));return ack(batch);},
  uuid:()=>`uuid-${++id}`,now:()=>clock,utc:()=>1794783600000+clock,uiVersion:'ui-1',group:'verification',...overrides};
 return {config,delivered,storage,advance:n=>{clock+=n;},tracker:createStepTracker(config)};
}

test('one attempt follows A-B-C-D, repeated mount does not duplicate entry, success alone completes',async()=>{
 const {tracker:t,delivered,advance}=setup();
 t.enter('assessment','a');t.enter('assessment','a');advance(1000);
 t.enter('assessment','b');advance(2000);t.enter('assessment','c');advance(3000);
 t.enter('assessment','d');advance(500);t.finish('assessment');await t.flush();
 assert.deepEqual(delivered.filter(e=>e.event_type==='step_enter').map(e=>e.step_id),['a','b','c','d']);
 assert.equal(new Set(delivered.map(e=>e.attempt_id)).size,1);
 assert.equal(delivered.at(-1).event_type,'flow_complete');
 assert.equal(delivered.at(-1).elapsed_ms,500);
 assert(delivered.every(e=>e.flow_version==='assessment-v3-verification'));
 assert(delivered.every((e,i)=>e.event_index===i+1));
 t.enter('assessment','a');await t.flush();assert.notEqual(delivered.at(-1).attempt_id,delivered[0].attempt_id);
});

test('hidden time is elapsed only, waits are cumulative and do not double count',async()=>{
 const {tracker:t,delivered,advance}=setup();t.enter('assessment','a');advance(1000);
 t.setActive(false);advance(5000);t.setActive(true);
 await t.waitFor(async()=>{advance(2000);});t.heartbeat();await t.flush();
 const e=delivered.at(-1);assert.equal(e.elapsed_ms,8000);assert.equal(e.active_ms,1000);assert.equal(e.wait_ms,2000);
 assert(!delivered.some(e=>e.outcome==='abandoned'));
});

test('reference TBM is a separate contract and preserves wait exclusion and saved context',async()=>{
 const {tracker:t,delivered,advance}=setup();
 const options={contract:'tbm-reference-v1'};
 t.enter('tbm','tbm_reference_conditions',options);advance(1000);
 t.advance('tbm','tbm_reference_sources',options);
 await t.waitFor(async()=>advance(2000));
 t.advance('tbm','tbm_reference_review',options);advance(3000);
 const context=t.snapshot();
 assert.equal(context.flowVersion,'tbm-reference-v1-verification');
 assert.equal(context.contract,'tbm-reference-v1');
 t.finish('tbm');await t.flush();
 assert.deepEqual(delivered.filter(e=>e.event_type==='step_enter').map(e=>e.step_id),
  ['tbm_reference_conditions','tbm_reference_sources','tbm_reference_review']);
 assert.equal(delivered.filter(e=>e.event_type==='flow_complete').length,1);
 assert.equal(delivered.at(-1).active_ms,3000);
 assert(delivered.every(e=>e.flow_version===context.flowVersion&&e.attempt_id===context.attemptId));
 t.enter('tbm','tbm_basic_info');await t.flush();
 assert.equal(t.snapshot().flowVersion,'tbm-v4-verification');
 assert.notEqual(t.snapshot().attemptId,context.attemptId);
});

test('failed delivery retries the identical event, reload resumes attempt with new visit',async()=>{
 let online=false;const received=[];
 const s=setup({send:async batch=>{received.push(...structuredClone(batch));if(!online)throw Error('offline');return ack(batch);}});
 s.tracker.enter('assessment','a');await s.tracker.flush();const first=received[0];
 s.advance(1000);s.tracker.exit('unknown');await s.tracker.flush();online=true;
 const restored=createStepTracker(s.config);restored.enter('assessment','b');await restored.flush();
 assert.deepEqual(received.find(e=>e.event_id===first.event_id),first);
 assert.equal(received.at(-1).attempt_id,first.attempt_id);
 assert.notEqual(received.at(-1).step_visit_id,first.step_visit_id);
 assert.equal(restored.snapshot().pending,0);
});

test('business errors are rethrown, recorded as codes only and never completed',async()=>{
 const s=setup(),t=s.tracker;t.enter('assessment','d');
 const error=Object.assign(new Error('private work text'),{code:'VERSION_CONFLICT',requestId:'request-1'});
 await assert.rejects(t.waitFor(async()=>{s.advance(100);throw error;}),e=>e===error);await t.flush();
 assert.equal(s.delivered.at(-1).event_type,'error');assert.equal(s.delivered.at(-1).error_code,'VERSION_CONFLICT');
 assert(!JSON.stringify(s.delivered).includes('private work text'));
 assert(!s.delivered.some(e=>e.event_type==='flow_complete'));
});

test('Excel is a separate completion on the saved attempt; invalid queues are bounded',async()=>{
 const s=setup(),t=s.tracker;t.enter('assessment','d');t.finish('assessment');
 t.enter('assessment','excel',{resume:true});t.finish('assessment',{whole:false});await t.flush();
 assert.equal(new Set(s.delivered.map(e=>e.attempt_id)).size,1);
 assert.equal(s.delivered.at(-1).event_type,'step_complete');
 const blocked=setup({send:async()=>({ok:false,status:503})});blocked.tracker.enter('tbm','a');
 for(let i=0;i<250;i++)blocked.tracker.heartbeat();await blocked.tracker.flush();
 assert(blocked.tracker.snapshot().pending<=200);assert(blocked.tracker.snapshot().lost>0);
});


test('partial or unrelated acknowledgements never discard queued events',async()=>{
 for (const invalid of [b=>({success:true,atomic:true,items:[]}),
   b=>({success:true,atomic:false,items:b.map(e=>({event_id:e.event_id,duplicate:false}))}),
   b=>({success:true,atomic:true,items:b.map(e=>({event_id:'wrong-id',duplicate:false}))})]) {
  let valid=false;const s=setup({send:async b=>valid?ack(b):invalid(b)});
  s.tracker.enter('assessment','task_input');await s.tracker.flush();assert.equal(s.tracker.snapshot().pending,1);
  valid=true;await s.tracker.flush();assert.equal(s.tracker.snapshot().pending,0);
 }
});

test('queued events keep exact IDs across atomic failure and duplicate acknowledgement',async()=>{
 let blocked=true;const batches=[];
 const s=setup({send:async b=>{batches.push(structuredClone(b));if(blocked)throw Error('422');return {...ack(b),items:b.map(e=>({event_id:e.event_id,duplicate:true}))};}});
 s.tracker.enter('assessment','task_input');await s.tracker.flush();const original=batches[0][0];
 blocked=false;await s.tracker.flush();assert.deepEqual(batches.at(-1)[0],original);assert.equal(s.tracker.snapshot().pending,0);
});

test('actual frontend page and button events retain context through batch delivery',async()=>{
 const s=setup(),t=s.tracker;t.enter('assessment','task_input');t.pageEnter('assessment_input');t.buttonClick('search_hazards');
 s.advance(250);t.advance('assessment','hazard_search');t.pageEnter('assessment_input');t.buttonClick('generate_draft');await t.flush();
 assert.deepEqual(s.delivered.filter(e=>e.event_type==='button_click').map(e=>e.target),['search_hazards','generate_draft']);
 assert(s.delivered.filter(e=>e.event_type==='button_click').every(e=>e.page_id==='assessment_input'));
 assert.equal(new Set(s.delivered.map(e=>e.event_id)).size,s.delivered.length);
 assert(s.delivered.every((e,i)=>e.event_index===i+1));assert.equal(t.snapshot().pending,0);
});

test('storage namespaces keep pending events isolated between login accounts',async()=>{
 const s=setup({storageKey:'test-owner-a',send:async()=>{throw Error('offline');}});
 s.tracker.enter('assessment','task_input');await s.tracker.flush();
 const other=createStepTracker({...s.config,storageKey:'test-owner-b',send:async b=>ack(b)});
 assert.equal(other.snapshot().pending,0);
 const restored=createStepTracker({...s.config,storageKey:'test-owner-a'});assert.equal(restored.snapshot().pending,1);
});


test('TBM descriptive stages use v4 and never resume the legacy v3 attempt',async()=>{
 const s=setup();const old={id:'legacy-tbm-attempt',index:1,version:'tbm-v3-verification',ui:'ui-1',closed:false};
 const legacy={event_id:'legacy-event',attempt_id:old.id,flow_id:'tbm',flow_version:old.version};
 s.storage.setItem('safemate-step-events-v1',JSON.stringify({version:1,session:'old-session',attempts:{tbm:old},queue:[legacy],lost:0}));
 const t=createStepTracker(s.config);t.enter('tbm','tbm_basic_info',{resume:true});t.pageEnter('tbm_basic_info');
 t.advance('tbm','tbm_work_info');t.pageEnter('tbm_work_info');t.enter('tbm','tbm_education_review');t.finish('tbm');await t.flush();
 assert.deepEqual(s.delivered[0],legacy);
 const fresh=s.delivered.filter(e=>e.event_id!=='legacy-event');
 assert(fresh.every(e=>e.flow_version==='tbm-v4-verification'&&e.attempt_id!==old.id));
 assert.equal(new Set(fresh.map(e=>e.attempt_id)).size,1);
 assert.deepEqual(fresh.filter(e=>e.event_type==='step_enter').map(e=>e.step_id),['tbm_basic_info','tbm_work_info','tbm_education_review']);
});
