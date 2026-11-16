// This new prototype test reads existing Playwright dependencies; edits no frontend code.
const {createRequire}=require('node:module');
const fs=require('node:fs/promises');
const path=require('node:path');
async function main(){
 const [frontendDir,outputDir,address='http://127.0.0.1:8051/']=process.argv.slice(2);
 const origin=new URL(address).origin;
 if(!/^http:\/\/127\.0\.0\.1:8051$/.test(origin)&&!/^https:\/\/[^/]+\.ts\.net:8443$/.test(origin))throw Error('Use isolated TBM local or private HTTPS origin');
 const {chromium,expect}=createRequire(path.resolve(frontendDir,'package.json'))('@playwright/test');
 await fs.mkdir(outputDir,{recursive:true});
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({acceptDownloads:true,viewport:{width:1280,height:900}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const report={origin,started_at:new Date().toISOString(),scenarios:[],downloads:[],errors};
 try{
  await page.goto(origin+'/');
  await expect(page.locator('#status')).toContainText('연결됨');
  // Exercise the actual LLM once, then use manual confirmation for the two other jobs.
  await page.locator('#message').fill('물류창고에서 지게차로 팔레트를 운반합니다. 보행자와 이동 동선이 겹칩니다.');
  await page.locator('#classify').click();
  await expect(page.locator('#feedback')).toContainText('조건 확인 완료',{timeout:240000});
  report.confirmed_condition_summary=await page.locator('#classification').innerText();
  for(const [tag,work] of [['지게차','물류창고에서 지게차로 팔레트를 운반합니다. 보행자 동선이 겹칩니다.'],['컨베이어','컨베이어 구동축 주변 이물질 제거 및 정비 작업을 합니다.'],['크레인','크레인으로 중량물을 인양하여 운반합니다.']]){
   await page.locator('#work').fill(work);await page.locator('#date').fill('2026-11-16');await page.locator('#title').fill('TBM 실제 시험 '+tag);
   await page.locator('#confirmed').check();await page.locator('#search').click();
   await expect(page.locator('#feedback')).toContainText('검색 완료');
   await page.locator('.reference:not(:disabled)').first().check();
   await page.locator('#preview').click();await expect(page.locator('#review')).not.toHaveValue('',{timeout:180000});
   const before=await page.locator('#review').inputValue();
   const reviewed=before+'\n\n[시험 진행자 검토] 작업 전 담당자와 현장 적용성을 확인합니다. 현재 조치 완료는 확인하지 않았습니다.';
   await page.locator('#review').fill(reviewed);await page.locator('#reviewed').check();await page.locator('#save').click();
   await expect(page.locator('#saved')).toContainText('저장 완료');
   const link=await page.locator('#download').getAttribute('href');
   const downloadPromise=page.waitForEvent('download');await page.locator('#download').click();const download=await downloadPromise;
   const destination=path.join(outputDir,tag+'-'+download.suggestedFilename());await download.saveAs(destination);
   expect(await download.failure()).toBeNull();
   const documentId=link.split('/')[3];const snapshot=await (await page.request.get(origin+'/api/documents/'+documentId)).json();
   expect(snapshot.education.sections[1].text).toBe(reviewed);expect(snapshot.meeting_completed).toBe(false);
   report.scenarios.push({tag,document_id:documentId,version:snapshot.version,review_text_matches:true,reference_ids:snapshot.references.map(r=>r.id)});
   report.downloads.push(destination);
  }
  await page.locator('#work').fill('이동식 보관 선반 재고 물품 정리');await page.locator('#confirmed').check();await page.locator('#search').click();
  await expect(page.locator('#intake-answer-box')).toBeVisible({timeout:180000});await expect(page.locator('#preview')).toBeDisabled();report.missing_source_clarification=true;
  await page.locator('#documents .docrow').last().getByRole('button').click();
  await expect(page.locator('#feedback')).toContainText('저장 버전');report.reopen=true;
  await page.screenshot({path:path.join(outputDir,'desktop.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});await page.screenshot({path:path.join(outputDir,'mobile.png'),fullPage:true});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  expect(errors).toEqual([]);report.completed=true;
 }finally{await fs.writeFile(path.join(outputDir,'browser-report.json'),JSON.stringify(report,null,2));await browser.close();}
 console.log(JSON.stringify(report,null,2));
}
main().catch(e=>{console.error(e);process.exitCode=1;});
