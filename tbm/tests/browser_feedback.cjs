const {createRequire}=require('node:module');
const path=require('node:path');
const fs=require('node:fs/promises');
async function main(){
 const [front,output]=process.argv.slice(2);
 const {chromium,expect}=createRequire(path.resolve(front,'package.json'))('@playwright/test');
 await fs.mkdir(output,{recursive:true});
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1100,height:850}});
 const report={origin:'https://desktop-dvrjegp.tailf0cb1c.ts.net:8443',input:'물류 적재 작업'};
 try{
  await page.goto(report.origin+'/');await expect(page.locator('#status')).toContainText('연결됨');
  let requests=0;page.on('request',request=>{if(new URL(request.url()).pathname==='/api/search')requests++;});
  await page.locator('#work').fill('지게차로 팔레트를 적재합니다.');await page.locator('#search').click();
  await expect(page.locator('#search-feedback')).toContainText('검색이 아직 실행되지 않았습니다');
  await expect(page.locator('#results')).toContainText('작업조건을 직접 확인');
  expect(requests).toBe(0);report.unconfirmed_explained_without_request=true;
  await page.locator('#work').fill(report.input);await page.locator('#search').click();
  await expect(page.locator('#intake-answer-box')).toBeVisible({timeout:180000});
  await expect(page.locator('#intake-question')).toContainText('?');report.generic_work_starts_llm_questions=true;
  await page.screenshot({path:path.join(output,'generic-work-explanation.png'),fullPage:true});
  await page.locator('#work').fill('지게차로 팔레트를 적재합니다.');
  await expect(page.locator('#confirmed')).not.toBeChecked();
  await page.locator('#confirmed').check();await page.locator('#search').click();
  await expect(page.locator('.reference:not(:disabled)')).toHaveCount(1);
  await page.locator('.reference:not(:disabled)').check();await expect(page.locator('#preview')).toBeEnabled();report.specific_work_returns_selectable_source=true;
  await page.route('**/api/search',route=>route.fulfill({status:403,body:'Session token required'}),{times:1});
  await page.locator('#search').click();await expect(page.locator('.reference:not(:disabled)')).toHaveCount(1);
  await expect(page.locator('#work')).toHaveValue('지게차로 팔레트를 적재합니다.');report.session_refresh_preserves_input=true;
  await page.route('**/api/search',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'시험용 검색 장애'})}),{times:1});
  await page.locator('#search').click();await expect(page.locator('#search-feedback')).toContainText('시험용 검색 장애');
  await expect(page.locator('#results')).toContainText('시험용 검색 장애');report.network_failure_explained_in_results=true;
  report.completed=true;
 }finally{await fs.mkdir(output,{recursive:true});await fs.writeFile(path.join(output,'feedback-report.json'),JSON.stringify(report,null,2));await browser.close();}
 console.log(JSON.stringify(report,null,2));
}
main().catch(e=>{console.error(e);process.exitCode=1;});
