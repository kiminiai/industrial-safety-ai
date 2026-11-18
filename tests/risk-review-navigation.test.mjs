import test from 'node:test';
import assert from 'node:assert/strict';
import {reviewSteps,reviewSignature,nextUnconfirmed,removeReviewAt} from '../src/utils/riskReviewNavigation.mjs';
const payload=()=>({tasks:[{name:'A',risk_items:[{hazard:'A1'},{hazard:'A2'},{hazard:'A3'}]},{name:'B',risk_items:[{hazard:'B1'}]}]});
test('sequential next reaches all risks and tasks before final review',()=>{
 const p=payload(),confirmed={};
 for(const [t,r,next] of [[0,0,[0,1]],[0,1,[0,2]],[0,2,[1,0]],[1,0,null]]){
  confirmed[`${t}:${r}`]=reviewSignature(p.tasks[t],p.tasks[t].risk_items[r]);
  const n=nextUnconfirmed(reviewSteps(p,confirmed),t,r);assert.deepEqual(n?[n.taskIndex,n.riskIndex]:null,next);
 }
});
test('manual jump to last risk returns to an unconfirmed earlier risk',()=>{
 const p=payload();const n=nextUnconfirmed(reviewSteps(p),1,0);assert.equal(n.key,'0:0');
});
test('editing risk or work conditions invalidates its confirmation',()=>{
 const p=payload();const c={'0:0':reviewSignature(p.tasks[0],p.tasks[0].risk_items[0])};
 assert.equal(reviewSteps(p,c)[0].confirmed,true);p.tasks[0].conditions='changed';assert.equal(reviewSteps(p,c)[0].confirmed,false);
});
test('deleting a reviewed row shifts confirmation with the surviving risk',()=>{
 const p=payload(),c={'0:0':reviewSignature(p.tasks[0],p.tasks[0].risk_items[0]),'0:1':reviewSignature(p.tasks[0],p.tasks[0].risk_items[1])};
 p.tasks[0].risk_items.splice(0,1);const next=removeReviewAt(c,0,0);assert.equal(reviewSteps(p,next)[0].confirmed,true);assert.equal(reviewSteps(p,next)[1].confirmed,false);
});
test('new risk is pending and an empty list cannot produce a next target',()=>{
 const p=payload(),c={'0:0':reviewSignature(p.tasks[0],p.tasks[0].risk_items[0])};p.tasks[0].risk_items.push({hazard:'new'});assert.equal(reviewSteps(p,c)[3].confirmed,false);assert.equal(nextUnconfirmed([],0,0),null);
});
