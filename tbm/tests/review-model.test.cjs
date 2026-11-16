const {test}=require('node:test');
const assert=require('node:assert/strict');
const {reviewModel}=require('../frontend/service-bridge.js');
test('source and AI measures remain separate, null never becomes a measure',()=>{
  const review={run_id:'one',items:[{hazard:'H',citation_chunk_ids:['c'],suggested_current_measures:'AI current',proposed_reduction_measures:'AI additional'}]};
  const sources={run_id:'one',items:[{evidence:{chunk_id:'c'},source_current_measures:'original current',source_additional_measures:null}]};
  const before=JSON.stringify([review,sources]);
  const row=reviewModel(review,sources)[0];
  assert.equal(row.aiAdditional,'AI additional');
  assert.equal(row.references[0].source_additional_measures,null);
  assert.equal(row.missing,true);
  assert.equal(JSON.stringify([review,sources]),before);
});
test('no unrelated source, absent citations are flagged, stale run fails closed',()=>{
  const review={run_id:'one',items:[{citation_chunk_ids:['missing']}]};
  const sources={run_id:'one',items:[{evidence:{chunk_id:'other'},source_additional_measures:'not selected'}]};
  assert.equal(reviewModel(review,sources)[0].references.length,0);
  assert.equal(reviewModel(review,sources)[0].missing,true);
  assert.throws(()=>reviewModel(review,{...sources,run_id:'two'}));
});
