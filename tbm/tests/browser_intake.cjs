const {createRequire}=require('node:module');
const path=require('node:path');
const fs=require('node:fs/promises');
async function main(){
 const [front,output]=process.argv.slice(2);
 const {chromium,expect}=createRequire(path.resolve(front,'package.json'))('@playwright/test');
 await fs.mkdir(output,{recursive:true});
 const origin='https://desktop-dvrjegp.tailf0cb1c.ts.net:8443';
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({acceptDownloads:true,viewport:{width:1280,height:900}});
 const report={origin,started_at:new Date().toISOString(),initial_input:'물류 적재 작업',questions:[],scenarios:[],downloads:[],errors:[]};
 page.on('pageerror',error=>report.errors.push(error.message));
 try{
  await page.goto(origin+'/');await expect(page.locator('#status')).toContainText('연결됨');
  await page.locator('#message').fill(report.initial_input);await page.locator('#classify').click();
  for(const answer of ['지게차를 사용합니다.','팔레트에 박스를 적재하고 선반으로 옮깁니다.','실내 창고이며 보행자와 지게차 동선이 겹칩니다.']){
   await expect(page.locator('#intake-answer-box')).toBeVisible({timeout:180000});
   await expect(page.locator('#intake-send')).toBeEnabled({timeout:180000});
   const question=await page.locator('#intake-question').innerText();
   expect(question).toContain('?');report.questions.push({question,answer});
   await page.locator('#intake-answer').fill(answer);const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/intake'&&r.request().postDataJSON().answer===answer);await page.locator('#intake-send').click();expect((await response).status()).toBe(200);
   await expect(page.locator('#intake-send')).toBeEnabled({timeout:180000});
  }
  await expect(page.locator('#classification')).toContainText('조건 확인 완료',{timeout:180000});
  await expect(page.locator('#confirmed')).not.toBeChecked();
  await expect(page.locator('#work')).toHaveValue(/물류 적재 작업/);
  const work=await page.locator('#work').inputValue();
  for(const item of report.questions)expect(work).toContain(item.answer);
  await page.locator('#date').fill('2026-11-16');await page.locator('#title').fill('물류 적재 작업 · 추가 질문 실제 시험');
  await page.locator('#confirmed').check();await page.locator('#search').click();
  await expect(page.locator('.reference:not(:disabled)')).toHaveCount(1);
  await page.locator('.reference:not(:disabled)').check();await page.locator('#preview').click();
  await expect(page.locator('#review')).not.toHaveValue('',{timeout:180000});
  const review=await page.locator('#review').inputValue();
  await page.locator('#review').fill(review+'\n\n[검토] 추가 질문 답변과 원문을 대조했습니다. 실제 교육 실시나 조치 완료를 뜻하지 않습니다.');
  await page.locator('#reviewed').check();await page.locator('#save').click();
  await expect(page.locator('#saved')).toContainText('저장 완료');
  const href=await page.locator('#download').getAttribute('href');const id=href.split('/')[3];
  const snapshot=await (await page.request.get(origin+'/api/documents/'+id)).json();
  expect(snapshot.intake.description).toBe(report.initial_input);expect(snapshot.intake.answers).toHaveLength(3);
  for(let i=0;i<3;i++){expect(snapshot.intake.answers[i].question).toBe(report.questions[i].question);expect(snapshot.intake.answers[i].answer).toBe(report.questions[i].answer);}
  const pending=page.waitForEvent('download');await page.locator('#download').click();const download=await pending;
  const target=path.join(output,download.suggestedFilename());await download.saveAs(target);expect(await download.failure()).toBeNull();
  report.downloads.push(target);report.scenarios.push({tag:'일반 물류 적재 → 추가 질문 → 지게차 원문',document_id:id,version:snapshot.version});
  report.intake_id=snapshot.intake_id;report.saved_dialogue_matches=true;
  await page.locator('#intake-panel').screenshot({path:path.join(output,'dialogue.png')});
  // The same generic search button must start questions, not leave an empty result.
  await page.locator('#message').fill('물류 적재 작업');await page.locator('#work').fill('물류 적재 작업');await page.locator('#search').click();
  await expect(page.locator('#intake-answer-box')).toBeVisible({timeout:180000});report.search_also_starts_dialogue=true;
  expect(report.errors).toEqual([]);report.completed=true;
 }finally{await fs.writeFile(path.join(output,'browser-report.json'),JSON.stringify(report,null,2));await browser.close();}
 console.log(JSON.stringify(report,null,2));
}
main().catch(error=>{console.error(error);process.exitCode=1;});
