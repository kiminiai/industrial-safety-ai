const {createRequire}=require('node:module');
const path=require('node:path');
async function main(){
 const {chromium,expect}=createRequire(path.resolve(process.argv[2],'package.json'))('@playwright/test');
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:8056/tbm/');
  await expect(page.locator('#status')).toContainText('연결됨');
  await page.locator('#work').fill('지게차 없이 수작업으로 창고에서 선반 상자를 정리합니다.');
  await page.locator('#confirmed').check();await page.locator('#search').click();
  await expect(page.locator('#coverage-answer')).toBeVisible();
  await expect(page.locator('.reference:not(:disabled)')).toHaveCount(1); // general guide only
  await page.locator('#coverage-answer').fill('실제로는 지게차로 팔레트를 운반합니다. 실내 창고에서 보행자와 동선이 겹칩니다.');
  await page.locator('#coverage-send').click();
  await expect(page.locator('#classification')).toContainText('조건 확인 완료');
  await expect(page.locator('#work')).toHaveValue(/추가로 확인한 실제 작업/);
  await page.locator('#confirmed').check();await page.locator('#search').click();
  await expect(page.locator('#coverage-answer')).toHaveCount(0);
  await expect(page.locator('.reference:not(:disabled)')).toHaveCount(1); // confirmed forklift checklist
  await expect(page.locator('.reference:not(:disabled)')).toHaveValue('official-p4');
  expect(errors).toEqual([]);
  console.log('PASS browser: missing evidence -> question -> explicit actual equipment answer -> matching source');
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
