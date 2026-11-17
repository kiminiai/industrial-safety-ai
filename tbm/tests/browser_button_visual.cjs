// Production TBM regression: changing document metadata must not erase sources.
const {createRequire}=require('node:module');
const path=require('node:path'),fs=require('node:fs/promises'),crypto=require('node:crypto');
async function main(){
 const [front,output]=process.argv.slice(2);
 const {chromium,expect}=createRequire(path.resolve(front,'package.json'))('@playwright/test');
 await fs.mkdir(output,{recursive:true});
 const origin='https://desktop-dvrjegp.tailf0cb1c.ts.net:8443';
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({acceptDownloads:true});page.setDefaultTimeout(15000);
 const report={origin,completed:false,errors:[],mock_generation:false};
 page.on('pageerror',e=>report.errors.push(e.message));
 try{
  await page.goto(origin);await expect(page.locator('#status')).toContainText('연결됨');
  const work='실내 물류창고에서 수동 대차로 상자를 운반합니다. 다른 작업자가 통로를 함께 이용하며 상자 높이와 통로 장애물을 작업 전에 확인합니다.';
  const search=async()=>{const pending=page.waitForResponse(r=>r.url()===origin+'/api/search');await page.locator('#search').click();expect((await pending).status()).toBe(200);};
  const intake=page.waitForResponse(r=>r.url()===origin+'/api/intake',{timeout:320000});await page.locator('#message').fill(work);await page.locator('#classify').click();expect((await intake).status()).toBe(200);await page.locator('#confirmed').check();await search();
  await page.locator('.reference:not(:disabled)').first().check();
  const ids=await page.locator('.reference:checked').evaluateAll(es=>es.map(e=>e.value));
  await page.locator('#date').fill('2026-11-17');
  const title='[합성 버튼시험] 날짜·제목 변경 '+crypto.randomUUID().slice(0,8);
  await page.locator('#title').fill(title);
  expect(await page.locator('.reference:checked').evaluateAll(es=>es.map(e=>e.value))).toEqual(ids);
  await expect(page.locator('#preview')).toBeEnabled();
  await page.locator('#preview').scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(output,'metadata-selection-preserved.png')});
  report.metadata_selection_preserved=true;
  await page.locator('#date').fill('');await page.locator('#preview').click();
  await expect(page.locator('#preview-feedback')).toContainText('작업 날짜');
  await page.locator('#date').fill('2026-11-17');await expect(page.locator('#preview')).toBeEnabled();
  report.missing_date_recovery=true;
  await page.route(origin+'/api/preview',r=>r.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'합성 네트워크 오류 시험'})}),{times:1});
  await page.locator('#preview').click();await expect(page.locator('#preview-feedback')).toContainText('합성 네트워크 오류 시험');
  await expect(page.locator('#preview')).toBeEnabled();report.failure_retry_enabled=true;
  const pending=page.waitForResponse(r=>r.url()===origin+'/api/preview',{timeout:600000});
  await page.locator('#preview').click();
  const response=await pending;report.preview_status=response.status();
  const preview=await response.json();if(!response.ok())report.preview_error=preview;
  expect(response.status(),JSON.stringify(preview)).toBe(200);expect(preview.education_ready).toBe(true);
  report.education_version=preview.lesson?.version||preview.education_prompt_version||null;
  expect(preview.visual_assets.some(v=>v.key==='handcart_transport')).toBe(true);await expect(page.locator('#source-review img')).toBeVisible();report.visual='handcart_transport';await page.screenshot({path:path.join(output,'handcart-visible.png'),fullPage:true});
  await expect(page.locator('#save')).toBeDisabled();await page.locator('#reviewed').check();
  const savedResponse=page.waitForResponse(r=>r.url()===origin+'/api/documents'&&r.request().method()==='POST');
  await page.locator('#save').click();const saved=await savedResponse;expect(saved.status()).toBe(200);
  const doc=await saved.json();report.document_id=doc.tbm_id;report.document_version=doc.version;
  const waiting=page.waitForEvent('download');await page.locator('#download').click();const download=await waiting;
  const file=path.join(output,'metadata-fixed.pptx');await download.saveAs(file);expect(await download.failure()).toBeNull();
  const reread=await page.request.get(origin+'/api/documents/'+doc.tbm_id);expect(reread.status()).toBe(200);
  const stored=await reread.json();expect(stored.input.title).toBe(title);expect(stored.input.work_date).toBe('2026-11-17');
  await fs.writeFile(path.join(output,'document.json'),JSON.stringify(stored,null,2));
  report.download_sha256=crypto.createHash('sha256').update(await fs.readFile(file)).digest('hex');
  await page.locator('#title').fill(title+' 수정');
  await expect(page.locator('#save')).toBeDisabled();await expect(page.locator('#download')).toBeHidden();
  await expect(page.locator('#preview')).toBeEnabled();
  expect(await page.locator('.reference:checked').evaluateAll(es=>es.map(e=>e.value))).toEqual(ids);
  report.saved_preview_invalidated=true;
  await page.locator('#work').fill(work+' 작업조건을 다시 확인합니다.');
  await expect(page.locator('#preview')).toBeDisabled();await expect(page.locator('#confirmed')).not.toBeChecked();
  expect(await page.locator('.reference').count()).toBe(0);report.work_change_requires_research=true;
  expect(report.errors).toEqual([]);report.completed=true;
 }finally{
  if(!report.completed)await page.screenshot({path:path.join(output,'failure.png')}).catch(()=>{});
  await fs.writeFile(path.join(output,'verification.json'),JSON.stringify(report,null,2));
  console.log(JSON.stringify(report));await browser.close();
 }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
