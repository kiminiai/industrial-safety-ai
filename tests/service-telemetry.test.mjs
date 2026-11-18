import test from 'node:test';
import assert from 'node:assert/strict';
import {servicePage,ownsCoreFlow} from '../src/telemetry/service-pages.mjs';
import {createReviewLinks} from '../src/telemetry/review-links.mjs';
import {createStepTracker} from '../src/telemetry/tracker.mjs';

test('dynamic review routes use static codes, preserve core ownership and separate common pages',()=>{
    assert.deepEqual(servicePage('/assessments/private-document/reviews/3'),{step:'saved_review',page:'assessment_saved_review'});
    for(const p of ['/homepage','/assessments','/kpi','/observations/new'])assert(servicePage(p));
    for(const p of ['/assessment/new','/assessment/draft','/assessment/confirm','/tbm','/tbm-classic'])assert(ownsCoreFlow(p));
    assert.equal(servicePage('/assessments/x/reviews/0'),null);
});

test('review intervals emit page exit with nonwaiting active time and cancellation is not a failure',async()=>{
    let t=0,n=0;const events=[];
    const tracker=createStepTracker({uuid:()=>`test-${++n}`,now:()=>t,utc:()=>1700000000000+t,uiVersion:'test-ui',group:'verification',
        send:async b=>{events.push(...b);return {success:true,atomic:true,items:b.map(e=>({event_id:e.event_id,duplicate:false}))};}});
    tracker.enter('service','saved_review',{fresh:true});tracker.pageEnter('assessment_saved_review');
    t+=100;await tracker.waitFor(async()=>{t+=500;});
    tracker.setActive(false);t+=1000;tracker.setActive(true);t+=200;
    await assert.rejects(tracker.waitFor(async()=>{throw Object.assign(Error('cancel'),{code:'REQUEST_CANCELLED'});}));
    tracker.exit();await tracker.flush();
    assert.deepEqual(events.filter(e=>e.event_type==='page_exit').map(e=>e.page_id),['assessment_saved_review']);
    assert.equal(events.at(-1).active_ms,300);assert.equal(events.at(-1).wait_ms,500);assert.equal(events.at(-1).elapsed_ms,1800);
    assert(!events.some(e=>e.event_type==='error'||e.event_type==='flow_complete'));
});

function setup(overrides={}) {
    const data=new Map(),sent=[];let owner=true,pending=0,online=true;
    const storage={getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)};
    const options={storage,key:'owned-review-queue',flushEvents:async()=>{},eventStatus:()=>({pending,lost:0}),isOwner:()=>owner,
        send:async v=>{if(!online)throw Error('offline');sent.push({...v});return {...v};},...overrides};
    return {data,sent,options,queue:createReviewLinks(options),owner:v=>owner=v,pending:v=>pending=v,online:v=>online=v};
}
const item={attempt_id:'review-1',assessment_id:'assessment-test',assessment_version:1};

test('review links wait for event ACK and persist exact values through retry',async()=>{
    const s=setup();s.pending(1);assert.equal(await s.queue.enqueue(item),false);assert.equal(s.sent.length,0);
    s.pending(0);s.online(false);assert.equal(await s.queue.flush(),false);assert.equal(s.queue.pending(),1);
    s.online(true);const restored=createReviewLinks(s.options);assert.equal(await restored.flush(),true);
    assert.deepEqual(s.sent,[item]);assert.equal(restored.pending(),0);
});

test('logout cannot transfer pending review links to another account',async()=>{
    const s=setup();s.owner(false);assert.equal(await s.queue.enqueue(item),false);assert.equal(s.sent.length,0);
    s.owner(true);await s.queue.flush();assert.deepEqual(s.sent,[item]);
});

test('review attempts cannot be rebound or malformed by local input',async()=>{
    const s=setup();s.online(false);await s.queue.enqueue(item);
    assert.equal(await s.queue.enqueue({...item,assessment_version:2}),false);
    assert.equal(await s.queue.enqueue({...item,assessment_version:true}),false);
    assert.equal(await s.queue.enqueue({...item,attempt_id:'not a code'}),false);
    assert.equal(s.queue.pending(),1);s.online(true);await s.queue.flush();assert.deepEqual(s.sent,[item]);
});

test('an unrelated link response cannot delete queued evidence',async()=>{
    const s=setup({send:async()=>({...item,assessment_id:'wrong-document'})});
    assert.equal(await s.queue.enqueue(item),false);assert.equal(s.queue.pending(),1);
});
