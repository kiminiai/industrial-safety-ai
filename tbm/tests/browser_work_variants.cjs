const {createRequire}=require('node:module');
const path=require('node:path');
const fs=require('node:fs/promises');
async function main(){
 const [front,output]=process.argv.slice(2);const {chromium,expect}=createRequire(path.resolve(front,'package.json'))('@playwright/test');
 await fs.mkdir(output,{recursive:true});const origin='https://desktop-dvrjegp.tailf0cb1c.ts.net:8443';
 const browser=await chromium.launch({channel:'chrome',headless:true});const page=await browser.newPage({acceptDownloads:true});
 const report={origin,started_at:new Date().toISOString(),scenarios:[],downloads:[],errors:[]};
 page.on('pageerror',error=>report.errors.push(error.message));
 const cases=[
  {input:'보관 물건을 적재하려고 합니다.',equipment:'앞에 포크 두 개가 달린 전동 운반장비입니다.',equipment_confirmation:'네 맞습니다.',method:'팔레트 위에 박스를 올립니다.',surroundings:'실내 창고이며 보행자 동선이 겹칩니다.',mode:'grounded_llm_questions',reference_tag:'지게차'},
  {input:'택배 상자를 손으로 쌓는 작업',equipment:'별도 장비 없이 수작업입니다.',method:'상자를 바닥에서 들어 적재합니다.',surroundings:'실내 창고에서 보행자 통로 옆에 적재합니다.',mode:'general_tbm_only'},
  {input:'Can you prepare TBM for conveyor cleaning?',equipment:'conveyor를 사용합니다.',method:'정지한 컨베어 벨트의 이물질을 제거하는 청소입니다.',surroundings:'물류센터 실내에서 다른 작업자와 함께 진행합니다.',mode:'grounded_llm_questions'},
  {input:'이동식 선반 재고를 정리하려고 합니다.',equipment:'수작업으로 진행합니다.',method:'선반의 박스를 재배치하고 재고를 정리합니다.',surroundings:'실내 창고의 좁은 통로이며 다른 작업자가 지나다닙니다.',mode:'general_tbm_only'}
 ];
 try{
  for(const item of cases){
   await page.goto(origin+'/');await expect(page.locator('#status')).toContainText('연결됨');
   await page.locator('#message').fill(item.input);
   let pending=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/intake');await page.locator('#classify').click();let response=await pending;
   expect(response.status()).toBe(200);let turn=await response.json();const dialogue=[];
   while(turn.status==='asking'){
    expect(dialogue.length).toBeLessThan(4);await expect(page.locator('#intake-question')).toHaveText(turn.question);
    const answer=turn.field==='equipment_confirmation'&&!turn.question.includes('지게차')?'아니요, 실제로는 지게차입니다.':turn.field==='equipment_name'?(item.reference_tag||'정확한 장비명은 모릅니다.'):item[turn.field];expect(answer).toBeTruthy();await page.locator('#intake-answer').fill(answer);
    pending=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/intake');await page.locator('#intake-send').click();response=await pending;expect(response.status()).toBe(200);
    dialogue.push({field:turn.field,question:turn.question,answer});turn=await response.json();
   }
   await expect(page.locator('#classification')).toContainText('조건 확인 완료');
   await page.locator('#date').fill('2026-11-16');await page.locator('#title').fill('다양한 작업 입력 시험 '+item.input);
   await page.locator('#confirmed').check();await page.locator('#search').click();await expect(page.locator('.reference:not(:disabled)')).toHaveCount(1);
   await page.locator('.reference:not(:disabled)').check();await page.locator('#preview').click();await expect(page.locator('#review')).not.toHaveValue('',{timeout:180000});
   if(item.mode==='general_tbm_only')await expect(page.locator('#review')).toHaveValue(/기본 TBM 진행안/);
   await page.locator('#reviewed').check();await page.locator('#save').click();await expect(page.locator('#saved')).toContainText('저장 완료');
   const href=await page.locator('#download').getAttribute('href');const id=href.split('/')[3];const snapshot=await (await page.request.get(origin+'/api/documents/'+id)).json();
   expect(snapshot.source_mode).toBe(item.mode);if(item.reference_tag)expect(snapshot.references[0].tag).toBe(item.reference_tag);expect(snapshot.intake.description).toBe(item.input);expect(snapshot.intake.answers.map(({field,question,answer})=>({field,question,answer}))).toEqual(dialogue);
   pending=page.waitForEvent('download');await page.locator('#download').click();const download=await pending;const file=path.join(output,download.suggestedFilename());await download.saveAs(file);expect(await download.failure()).toBeNull();
   report.scenarios.push({tag:item.input,document_id:id,version:snapshot.version,mode:snapshot.source_mode,questions:dialogue});report.downloads.push(file);
  }
  expect(report.errors).toEqual([]);report.completed=true;
 }finally{await fs.writeFile(path.join(output,'browser-report.json'),JSON.stringify(report,null,2));await browser.close();}
 console.log(JSON.stringify(report,null,2));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
