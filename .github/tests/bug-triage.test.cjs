const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const yaml = fs.readFileSync(path.join(__dirname,'../workflows/safemate-bug-triage.yml'),'utf8');
const script = yaml.split('          script: |\n')[1].split('\n').map(x=>x.startsWith('            ')?x.slice(12):x).join('\n');
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const runScript = new AsyncFunction('github','context','core',script);
async function run({labels=['bug'],body='',action='opened',eventLabel,pr=false}) {
  const current={number:42,labels:[...labels],body}; const writes=[];
  const github={rest:{issues:{
    get:async()=>({data:current}),
    removeLabel:async({name})=>{writes.push(['remove',name]);current.labels=current.labels.filter(x=>x!==name);},
    addLabels:async({labels})=>{writes.push(['add',...labels]);current.labels.push(...labels);}
  }}};
  await runScript(github,{repo:{owner:'synthetic',repo:'synthetic'},payload:{issue:{number:42,pull_request:pr?{}:undefined},action,label:eventLabel?{name:eventLabel}:undefined}},{info:()=>{},warning:()=>{}});
  return {labels:current.labels,writes};
}
test('new bug gains access, multiple feature labels and intake status',async()=>{
  const r=await run({body:'### 접속 방식\n\n워커\n\n### 발생 기능\n\nAI초안생성, 다운로드\n\n### 실제 결과\n\n합성 오류'});
  assert.deepEqual(new Set(r.labels),new Set(['bug','role:워커','area:AI초안생성','area:다운로드','status:접수']));
});
test('new status keeps unrelated labels and removes only previous states',async()=>{
  const r=await run({labels:['bug','role:QR','custom','status:접수','status:운영반영'],action:'labeled',eventLabel:'status:운영반영'});
  assert.deepEqual(new Set(r.labels),new Set(['bug','role:QR','custom','status:운영반영']));
});
test('reopening returns to intake, retaining original functional labels',async()=>{
  const r=await run({labels:['bug','area:TBM','status:재검증완료'],action:'reopened'});
  assert.deepEqual(new Set(r.labels),new Set(['bug','area:TBM','status:접수']));
});
test('body edits replace only managed role and feature classifications',async()=>{
  const r=await run({labels:['bug','role:관리자','area:TBM','custom','status:수정중'],action:'edited',body:'### 접속 방식\r\n\r\nQR\r\n\r\n### 발생 기능\r\n\r\n위험요인검색\r\n'});
  assert.deepEqual(new Set(r.labels),new Set(['bug','role:QR','area:위험요인검색','custom','status:수정중']));
});
test('untrusted prose is never executed or converted into arbitrary labels',async()=>{
  const r=await run({body:'### 접속 방식\n\n${process.exit()}\n\n### 발생 기능\n\ninvalid-label\n'});
  assert.deepEqual(new Set(r.labels),new Set(['bug','status:접수']));
});
test('non-bugs and PRs are left alone',async()=>{
  assert.equal((await run({labels:['documentation']})).writes.length,0);
  assert.equal((await run({pr:true})).writes.length,0);
});
