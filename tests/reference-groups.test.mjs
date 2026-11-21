import test from 'node:test';
import assert from 'node:assert/strict';
import {groupReferences} from '../src/tbm/reference-groups.mjs';
const base={id:'a',document_id:'official-manual',pdf_sha256:'a'.repeat(64),title:'공식 운반 점검표',
    source_url:'https://example.test/manual.pdf#page=49',published:'2026',page:49,tag:'운반',kind:'안전작업지침',selectable:true,text:'바퀴 고정장치의 작동 상태를 확인합니다.'};

test('one PDF heading retains distinct stopper, load and balance checks and IDs',()=>{
    const rows=[base,{...base,id:'b',text:'장비의 허용하중을 초과하지 않습니다.'},{...base,id:'c',text:'화물의 무게중심과 균형을 확인합니다.'}];
    const before=structuredClone(rows);const g=groupReferences(rows);
    assert.equal(g.length,1);assert.deepEqual(g[0].rows.map(r=>r.id),['a','b','c']);assert.deepEqual(rows,before);
});
test('only exact text duplicates on the same source/page/eligibility are omitted',()=>{
    const g=groupReferences([base,{...base,id:'same',text:' 바퀴 고정장치의  작동\n상태를 확인합니다. '}]);
    assert.equal(g[0].rows.length,1);assert.deepEqual(g[0].duplicateReferenceIds,['same']);
});
test('different numbers and opposite instructions must not collapse',()=>{
    const rows=['하중 50kg을 확인합니다.','하중 500kg을 확인합니다.','바퀴를 고정합니다.','바퀴를 고정하지 않습니다.'].map((text,i)=>({...base,id:String(i),text}));
    assert.equal(groupReferences(rows)[0].rows.length,4);
});
test('identical titles from different documents or revisions remain separate',()=>{
    const rows=[base,{...base,id:'b',document_id:'different'},{...base,id:'c',pdf_sha256:'b'.repeat(64)}];
    assert.equal(groupReferences(rows).length,3);
});
test('page and selection eligibility changes do not silently remove a reference',()=>{
    const g=groupReferences([base,{...base,id:'b',page:50},{...base,id:'c',selectable:false}]);
    assert.equal(g[0].rows.length,3);
});
test('unidentified sources with same title are not assumed to be duplicates',()=>{
    assert.equal(groupReferences([{...base,document_id:null,pdf_sha256:null},{...base,id:'b',document_id:null,pdf_sha256:null}]).length,2);
});
