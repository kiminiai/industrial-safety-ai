// Real React/Vite browser, synthetic TBM responses; no business document writes.
const {chromium,expect}=require('@playwright/test');
const fs=require('node:fs/promises');
const path=require('node:path');

(async()=>{
 const base=process.env.SAFEMATE_TEST_URL||'http://127.0.0.1:5191';
 const out=process.env.SAFEMATE_TEST_OUTPUT;
 if(!out||!process.env.SAFEMATE_LOGIN_ACCOUNTS)throw Error('Private account/output paths required');
 const {accounts}=JSON.parse(await fs.readFile(process.env.SAFEMATE_LOGIN_ACCOUNTS,'utf8'));
 const role=process.env.SAFEMATE_TEST_ROLE||'admin';
 const candidates=accounts.filter(x=>x.role===role);
 const account=candidates[Number(process.env.SAFEMATE_TEST_ACCOUNT_INDEX||0)];
 if(!account)throw Error('Requested private test account missing');
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage();page.setDefaultTimeout(20000);
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const report={completed:false,account_role:role,synthetic_tbm_backend:true,business_document_writes:false};
 const component=path.resolve(__dirname,'../src/pages/TbmReferencePage.jsx');
 const original=await fs.readFile(component,'utf8');
 try{
  await fs.mkdir(out,{recursive:true});
  const measured=[],acknowledged=new Set();
  page.on('request',request=>{
    if(request.url().endsWith('/api/v1/telemetry/events/batch')) {
      const data=request.postDataJSON();measured.push(...(data?.events||[]));
    }
  });
  page.on('response',async response=>{
    if(response.url().endsWith('/api/v1/telemetry/events/batch')&&response.status()===200){
      try{for(const item of (await response.json()).items||[])acknowledged.add(item.event_id);}catch{}
    }
  });
  await page.goto(base+'/?measurement=verification');
  await page.locator('input[autocomplete="username"]').fill(account.username);
  await page.getByPlaceholder('비밀번호를 입력하세요').fill(account.password);
  await page.getByRole('button',{name:'로그인',exact:true}).click();
  await expect(page).toHaveURL(base+'/homepage');
  // Real API proxy GET, before synthetic routes. Token stays only in memory.
  const live=await page.request.get(base+'/tbm/api/status');
  expect(live.status()).toBe(200);expect((await live.json()).database).toBe('mysql');
  report.real_api_proxy_status=live.status();
  const denied=await page.request.post(base+'/tbm/api/search',{headers:{Origin:'https://attacker.invalid'},data:{work_text:'synthetic'}});
  expect(denied.status()).toBe(403);report.cross_origin_rejected=true;
  const ref={id:'synthetic-ref',tag:'S1',kind:'guide',title:'합성 시험 공식자료',publisher:'합성 기관',page:1,license:'시험',limitation:'현장 안전성 검증 아님',source_url:'https://www.moel.go.kr/',text:'합성 원문 수칙',selectable:true};
  const preview={preview_id:'synthetic-preview',education_ready:true,notice:'합성 교육안 검토 필요',review_text:'합성 원문에 근거한 시험 교육안',lesson:{ready:true},review_basis:{references:[{tag:'S1',text:ref.text,source_url:ref.source_url,page:1}],ai_selections:[],insufficient:false},visual_assets:[]};
  let saved=null,failSave=false,delayPreview=false,releasePreview,previewStarted;
  let calledPreviewResolve;
  const calls=[];
  await page.route('**/tbm/api/**',async route=>{
   const request=route.request(), u=new URL(request.url());
   const endpoint=u.pathname.slice('/tbm/api/'.length);
   const body=request.method()==='POST'?request.postDataJSON():null;
   calls.push({endpoint,method:request.method()});
   let data;
   if(endpoint==='status')data={token:'synthetic-session',database:'mysql',documents:1,passages:1,model:'synthetic'};
   else if(endpoint==='source-catalog')data={indexed_documents:1,indexed_passages:1,resources:[]};
   else if(endpoint==='intake')data=body.answer?{status:'ready',turn_id:'intake-ready',answers:[{question:'합성 조건?',answer:body.answer}],work_text:'수동 대차로 합성 시험 물품 운반'}:{status:'asking',turn_id:'intake-question',answers:[],question:'합성 조건?',question_origin:'reviewed_question_fallback'};
   else if(endpoint==='search')data={results:[ref],general_guides:[],related_resources:[],insufficient:false};
   else if(endpoint==='preview'){
    if(delayPreview){calledPreviewResolve();await new Promise(resolve=>{releasePreview=resolve;});}
    data=preview;
   }
   else if(endpoint==='documents'&&body){
    if(failSave){failSave=false;return route.fulfill({status:503,json:{detail:'합성 저장 실패'}});}
    saved={...preview,measurement_context:body.measurement_context,tbm_id:'synthetic-doc',version:(saved?.version||0)+1,input:{title:body.title,work_date:body.work_date,work_text:body.work_text},references:[ref],education:{sections:[{kind:'review_note',text:body.review_text}]}};
    data=saved;
   }
   else if(endpoint==='documents')data=saved?[{id:saved.tbm_id,title:saved.input.title,version:saved.version}]:[];
   else if(endpoint==='documents/synthetic-doc')data=saved;
   else if(endpoint==='documents/synthetic-doc/export.pptx')return route.fulfill({body:Buffer.from('synthetic-pptx-download'),headers:{'Content-Type':'application/vnd.openxmlformats-officedocument.presentationml.presentation','Content-Disposition':'attachment; filename=synthetic.pptx'}});
   else throw Error('Unexpected synthetic API path '+endpoint);
   await route.fulfill({json:data});
  });
  await page.getByRole('link',{name:'TBM 자료 생성',exact:true}).click();
  await expect(page).toHaveURL(base+'/tbm');await expect(page.locator('[data-tbm-react]')).toBeVisible();
  expect(await page.locator('iframe').count()).toBe(0);report.local_react_route=true;
  const root=page.locator('[data-tbm-react]');
  await expect(root.locator('#status')).toContainText('연결됨');
  await root.locator('#message').fill('합성 시험 작업');await root.locator('#classify').click();
  await expect(root.locator('#intake-question')).toHaveText('합성 조건?');
  await root.locator('#intake-answer').fill('수동 대차로 운반');await root.locator('#intake-send').click();
  await expect(root.locator('#work')).toHaveValue('수동 대차로 합성 시험 물품 운반');
  await root.locator('#date').fill('2026-11-19');
  await root.locator('#confirmed').check();await root.locator('#search').click();
  await expect(root.locator('.reference')).toBeVisible();await root.locator('.reference').check();
  await root.locator('#preview').click();await expect(root.locator('#review')).toHaveValue(preview.review_text);
  await expect(root.locator('#source-review')).toContainText(ref.text);
  await root.locator('#reviewed').check();failSave=true;await root.locator('#save').click();
  await expect(root.locator('#save-feedback')).toContainText('합성 저장 실패');
  await expect(root.locator('#review')).toHaveValue(preview.review_text);
  await root.locator('#save').click();await expect(root.locator('#saved')).toContainText('버전 1');
  const firstContext=saved.measurement_context;
  const download=page.waitForEvent('download');await root.locator('#download').click();
  const file=await download;await file.saveAs(path.join(out,'synthetic.pptx'));
  expect(await fs.readFile(path.join(out,'synthetic.pptx'),'utf8')).toBe('synthetic-pptx-download');
  await root.getByRole('button',{name:'다시 열기',exact:true}).click();
  await expect(root.locator('#saved')).toContainText('버전 1');
  await root.locator('#review').fill('사용자 검토 후 수정한 합성 교육안');
  await expect(root.locator('#save')).toBeDisabled();await root.locator('#reviewed').check();
  await root.locator('#save').click();await expect(root.locator('#saved')).toContainText('버전 2');
  report.dialogue_search_review_save_reopen_revision_download=true;
  await expect.poll(()=>measured.filter(e=>e.flow_version==='tbm-reference-v1-verification'&&e.event_type==='flow_complete').length).toBeGreaterThan(0);
  expect(saved.measurement_context?.flow_version).toBe('tbm-reference-v1-verification');
  await expect.poll(()=>measured.some(e=>e.event_type==='flow_complete'&&e.attempt_id===saved.measurement_context.attempt_id)).toBe(true);
  expect(measured.every(e=>!('work_text' in e)&&!('review_text' in e))).toBe(true);
  report.reference_contract_events_and_saved_attempt_link=true;
  await expect.poll(()=>measured.some(e=>e.event_type==='flow_complete'&&e.attempt_id===firstContext.attempt_id&&acknowledged.has(e.event_id))).toBe(true);
  report.verified_attempt_context=firstContext;
  report.real_collector_acknowledged_completion=true;
  // An old async generation must not overwrite changed title/work inputs.
  await root.locator('#title').fill('다시 생성할 합성 제목');
  delayPreview=true;previewStarted=new Promise(resolve=>{calledPreviewResolve=resolve;});
  await root.locator('#preview').click();await previewStarted;
  await root.locator('#work').fill('변경한 합성 작업조건');releasePreview();
  await expect(root.locator('#preview-feedback')).toContainText('변경');
  await expect(root.locator('#review')).toHaveValue('');await expect(root.locator('#save')).toBeDisabled();
  report.stale_generation_rejected=true;delayPreview=false;
  // Genuine Vite Fast Refresh: edit the local JSX file, see it without leaving localhost.
  if(process.env.SAFEMATE_SKIP_HMR!=='1'){
  await fs.writeFile(component,original.replace('오늘 작업에 맞는 자료부터,','로컬 수정 즉시 반영 시험,'));
  await expect(root.getByRole('heading',{level:1})).toContainText('로컬 수정 즉시 반영 시험', {timeout:20000});
  await expect(page).toHaveURL(base+'/tbm');report.local_jsx_hot_refresh=true;
  await fs.writeFile(component,original);
  await expect(root.getByRole('heading',{level:1})).toContainText('오늘 작업에 맞는 자료부터');
  }
  await page.screenshot({path:path.join(out,'react-tbm.png'),fullPage:true});
  await page.getByRole('link',{name:'홈',exact:true}).click();
  await expect(page).toHaveURL(base+'/homepage');
  await page.getByRole('link',{name:'TBM 자료 생성',exact:true}).click();
  await expect(root.locator('#status')).toContainText('연결됨');
  expect(errors).toEqual([]);report.no_page_errors=true;report.remount_after_navigation=true;
  report.completed=true;
 }finally{
  await fs.writeFile(component,original);await browser.close();
  await fs.mkdir(out,{recursive:true});await fs.writeFile(path.join(out,'react-tbm-report.json'),JSON.stringify(report,null,2));
 }
 console.log(JSON.stringify(report));
})().catch(e=>{console.error(e.message);process.exitCode=1;});
