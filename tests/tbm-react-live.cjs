// Explicit verification document only; existing documents are never edited.
const {chromium,expect}=require('@playwright/test');
const fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const base=process.env.SAFEMATE_TEST_URL||'http://127.0.0.1:5192';
 const out=process.env.SAFEMATE_TEST_OUTPUT;
 const {accounts}=JSON.parse(await fs.readFile(process.env.SAFEMATE_LOGIN_ACCOUNTS,'utf8'));
 const account=accounts.find(x=>x.role==='admin');
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(25000);
 const report={completed:false,actual_local_model:true,database_mode:'isolated-sqlite',production_data_writes:false,existing_documents_edited:false};
 try{
  await fs.mkdir(out,{recursive:true});
  await page.goto(base+'/');
  await page.locator('input[autocomplete="username"]').fill(account.username);
  await page.locator('input[type="password"]').fill(account.password);
  await page.getByRole('button',{name:'로그인',exact:true}).click();
  await expect(page).toHaveURL(base+'/homepage');
  await page.getByRole('link',{name:'TBM 자료 생성',exact:true}).click();
  await expect(page).toHaveURL(base+'/tbm');
  const root=page.locator('[data-tbm-react]');await expect(root.locator('#status')).toContainText('연결됨');
  const isolated=await page.request.get(base+'/tbm/api/status');
  expect((await isolated.json()).database, 'Refuse TBM writes unless the backend is isolated SQLite').toBe('sqlite');
  await root.locator('#title').fill('verification React TBM '+Date.now());
  await root.locator('#date').fill('2026-11-19');
  await root.locator('#work').fill('물류창고에서 지게차로 팔레트를 운반합니다. 보행자와 이동 동선이 겹칩니다. 운전 자격과 작업구역 출입통제 방법을 확인합니다.');
  await root.locator('#confirmed').check();
  await root.locator('#search').click();
  const refs=root.locator('.reference:not([disabled])');await expect(refs.first()).toBeVisible();
  report.selectable_references=await refs.count();
  // Keep the same selection policy as the legacy screen: the user explicitly selects.
  await refs.first().check();
  const responsePromise=page.waitForResponse(r=>r.url().endsWith('/tbm/api/preview')&&r.request().method()==='POST',{timeout:450000});
  await root.locator('#preview').click();const response=await responsePromise;
  report.preview_http_status=response.status();
  if(response.status()!==200)throw Error('Live preview rejected: '+response.status());
  const data=await response.json();report.education_ready=data.education_ready===true;
  if(!report.education_ready)throw Error('Model did not produce a validated education draft');
  await expect(root.locator('#review')).not.toHaveValue('');await root.locator('#reviewed').check();
  const saveResponse=page.waitForResponse(r=>r.url().endsWith('/tbm/api/documents')&&r.request().method()==='POST');
  await root.locator('#save').click();const savedResponse=await saveResponse;
  expect(savedResponse.status()).toBe(200);const saved=await savedResponse.json();
  report.saved_document_id=saved.tbm_id;report.saved_version=saved.version;
  await expect(root.locator('#saved')).toContainText('저장 완료');
  const before=await root.locator('#review').inputValue();
  const downloading=page.waitForEvent('download');await root.locator('#download').click();
  const download=await downloading;await download.saveAs(path.join(out,'live-react-tbm.pptx'));
  report.pptx_bytes=(await fs.stat(path.join(out,'live-react-tbm.pptx'))).size;
  await root.locator('.docrow').filter({hasText:await root.locator('#title').inputValue()}).getByRole('button',{name:'다시 열기'}).click();
  await expect(root.locator('#review')).toHaveValue(before);report.saved_text_roundtrip=true;
  await root.locator('h1').scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(out,'live-react-tbm.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  report.mobile_no_document_overflow=true;report.completed=true;
 }finally{await browser.close();await fs.writeFile(path.join(out,'live-react-tbm-report.json'),JSON.stringify(report,null,2));}
 console.log(JSON.stringify(report));
})().catch(e=>{console.error(e.message);process.exitCode=1;});
