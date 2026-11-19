const {chromium,expect}=require('@playwright/test');
const fs=require('node:fs/promises'),path=require('node:path'),http=require('node:http');
(async()=>{
 let base=process.env.SAFEMATE_TEST_URL,server;
 const out=path.resolve(process.env.SAFEMATE_TEST_OUTPUT||'output/tbm-review-event-1118/local');await fs.mkdir(out,{recursive:true});
 if(!base){const dist=path.resolve(process.env.SAFEMATE_TEST_DIST);server=http.createServer(async(req,res)=>{const name=new URL(req.url,'http://localhost').pathname;const file=name.startsWith('/assets/')?path.join(dist,name):path.join(dist,'index.html');if(!file.startsWith(dist+path.sep))return res.writeHead(403).end();try{res.setHeader('Content-Type',({'.js':'text/javascript','.css':'text/css','.html':'text/html','.png':'image/png'})[path.extname(file)]||'application/octet-stream');res.end(await fs.readFile(file));}catch{res.writeHead(404).end();}});await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));base='http://127.0.0.1:'+server.address().port;}
 const browser=await chromium.launch({channel:'chrome',headless:true});const context=await browser.newContext();const page=await context.newPage();page.setDefaultTimeout(20000);
 const measured=[],acks=new Set(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{if(new URL(r.url()).pathname==='/api/v1/telemetry/events/batch')measured.push(...(r.postDataJSON().events||[]));});
 page.on('response',async r=>{if(new URL(r.url()).pathname==='/api/v1/telemetry/events/batch'&&r.status()===200){try{for(const e of (await r.json()).items||[])acks.add(e.event_id);}catch{}}});
 const report={completed:false,business_api_responses:'synthetic',operating_collector:!!process.env.SAFEMATE_TEST_URL};
 try{
  if(server){await context.addInitScript(()=>sessionStorage.setItem('safemate-auth-token','synthetic'));await page.route('**/api/v1/**',async route=>{const u=new URL(route.request().url());let body={};if(u.pathname.endsWith('/auth/me'))body={username:'synthetic',user_id:'synthetic-worker',role:'worker'};else if(u.pathname.endsWith('/notifications'))body={items:[],total:0,offset:0,unread_count:0};else if(u.pathname.endsWith('/telemetry/events/batch'))body={success:true,atomic:true,items:route.request().postDataJSON().events.map(e=>({event_id:e.event_id,duplicate:false}))};await route.fulfill({json:body});});await page.route('**/ready',r=>r.fulfill({json:{status:'ready'}}));await page.goto(base+'/homepage?measurement=verification');}
  else{const {accounts}=JSON.parse(await fs.readFile(process.env.SAFEMATE_LOGIN_ACCOUNTS,'utf8'));const a=accounts[0];await page.goto(base+'/?measurement=verification');await page.getByPlaceholder('아이디를 입력하세요').fill(a.username);await page.getByPlaceholder('비밀번호를 입력하세요').fill(a.password);await page.getByRole('button',{name:'로그인',exact:true}).click();await expect(page).toHaveURL(base+'/homepage');const status=await page.request.get(base+'/tbm/api/status');expect(status.status()).toBe(200);report.actual_tbm_backend_status=200;}
  const ref={id:'synthetic-ref',tag:'S1',kind:'guide',title:'합성 참고자료',publisher:'합성 기관',page:1,license:'시험',limitation:'품질 판정 아님',source_url:'https://www.moel.go.kr/',text:'합성 원문',selectable:true};
  const preview={preview_id:'synthetic-preview',education_ready:true,notice:'합성 생성 초안',review_text:'합성 초안',lesson:{ready:true},review_basis:{references:[ref],ai_selections:[],insufficient:false},visual_assets:[]};let previewFail=true,saveFail=true,savedContext;
  await page.route('**/tbm/api/**',async route=>{const u=new URL(route.request().url());const name=u.pathname.slice('/tbm/api/'.length);let data;
   if(name==='status')data={token:'synthetic-session',database:'mysql',documents:1,passages:1,model:'synthetic'};
   else if(name==='search')data={results:[ref],general_guides:[],related_resources:[],insufficient:false};
   else if(name==='preview'){if(previewFail){previewFail=false;return route.fulfill({status:503,json:{detail:'합성 생성 실패'}});}data=preview;}
   else if(name==='documents'&&route.request().method()==='POST'){if(saveFail){saveFail=false;return route.fulfill({status:503,json:{detail:'합성 저장 실패'}});}const body=route.request().postDataJSON();savedContext=body.measurement_context;data={tbm_id:'synthetic-doc',version:1};}
   else throw Error('Unexpected synthetic API '+name);
   await route.fulfill({json:data});
  });
  await page.getByRole('link',{name:'TBM 자료 생성',exact:true}).click();const root=page.locator('.tbm-reference-page');
  await root.locator('#message').fill('합성 작업 설명');await root.locator('#title').fill('합성 검토 단계 시험');await root.locator('#date').fill('2026-11-19');await root.locator('#work').fill('합성 수동 대차 작업조건');await root.locator('#confirmed').check();
  await root.locator('[data-step-panel="1"]').getByRole('button',{name:/다음 단계/}).click();await root.locator('#search').click();await root.locator('.reference').check();
  await root.locator('#preview').click();await expect(root.locator('#preview-feedback')).toContainText('합성 생성 실패');expect(measured.some(e=>e.flow_id==='tbm'&&e.step_id==='tbm_reference_review')).toBe(false);
  await root.locator('#preview').click();await expect(root.locator('[data-step-panel="3"]')).toHaveAttribute('aria-hidden','false');
  await expect.poll(()=>measured.filter(e=>e.event_type==='step_enter'&&e.step_id==='tbm_reference_review').length).toBe(1);
  await root.locator('#save').click();await expect(root.locator('#save-feedback')).toContainText('합성 저장 실패');expect(measured.some(e=>e.flow_id==='tbm'&&e.event_type==='flow_complete')).toBe(false);
  await root.locator('#save').click();await expect(root.locator('#saved')).toContainText('저장 완료');
  await expect.poll(()=>measured.some(e=>e.event_type==='flow_complete'&&e.attempt_id===savedContext?.attempt_id&&acks.has(e.event_id))).toBe(true);
  const events=measured.filter(e=>e.attempt_id===savedContext.attempt_id);expect(events.filter(e=>e.event_type==='step_enter').map(e=>e.step_id)).toEqual(['tbm_reference_conditions','tbm_reference_sources','tbm_reference_review']);expect(errors).toEqual([]);
  Object.assign(report,{completed:true,context:savedContext,generation_failure_does_not_enter_review:true,review_entry_exactly_once:true,save_failure_does_not_complete:true,ordered_three_steps:true,collector_completion_ack:true,page_errors:errors});await fs.writeFile(path.join(out,'events.json'),JSON.stringify(events,null,2));
 }finally{await fs.writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2));await browser.close();if(server)await new Promise(resolve=>server.close(resolve));}
 console.log(JSON.stringify(report));
})().catch(e=>{console.error(e.message);process.exitCode=1;});

