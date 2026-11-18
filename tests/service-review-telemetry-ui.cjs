// Production build, synthetic API: no company documents, accounts or production writes.
const {chromium,expect}=require('@playwright/test');
const http=require('node:http'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const dist=path.resolve(process.env.SAFEMATE_TEST_DIST||'dist'),events=[],links=[],results={};
 const doc={assessment_id:'synthetic-private-doc',version:1,site_id:'synthetic-site',title:'합성 검토 문서',document_state:'saved',tasks:[{task_id:'task1',name:'합성 작업',description:'PRIVATE-WORK-DESC',conditions:'PRIVATE-CONDITIONS',risk_items:[{risk_item_id:'r1',hazard:'합성 위험',measures:[],origin_run_id:'synthetic-run'}]}]};
 const report={cohort:'synthetic',protocol_version:'synthetic',results:[]};
 const packet={cohort:'synthetic',protocol_version:'synthetic'};
 const server=http.createServer(async(req,res)=>{const p=new URL(req.url,'http://localhost').pathname;const f=p.startsWith('/assets/')?path.join(dist,p):path.join(dist,'index.html');try{res.setHeader('Content-Type',({'.js':'text/javascript','.css':'text/css','.html':'text/html','.png':'image/png'})[path.extname(f)]||'application/octet-stream');res.end(await fs.readFile(f));}catch{res.writeHead(404).end();}});
 await new Promise(r=>server.listen(0,'127.0.0.1',r));const base='http://127.0.0.1:'+server.address().port;
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  for(const role of ['admin','worker','developer']){
   const context=await browser.newContext({viewport:{width:1280,height:900}}),page=await context.newPage();
   await context.addInitScript(role=>{sessionStorage.setItem('safemate-auth-token','synthetic-'+role);sessionStorage.setItem('safemate-measurement-group','verification');},role);
   const errors=[];page.on('pageerror',e=>errors.push(e.message));let firstLink=role==='admin',observationSaved=false;
   await page.route('**/ready',r=>r.fulfill({json:{status:'ready'}}));
   await page.route('**/api/v1/**',async route=>{
    const req=route.request(),p=new URL(req.url()).pathname;let value={};
    if(p.endsWith('/capabilities'))value={storage:'mysql',field_observations:{enabled:true},user_access:{password_login_required:true}};
    else if(p.endsWith('/auth/me'))value={user_id:'synthetic-'+role,username:'synthetic-'+role,role};
    else if(p.endsWith('/notifications'))value={items:[],unread_count:0,total:0};
    else if(p.endsWith('/telemetry/events/batch')){const batch=req.postDataJSON().events;events.push(...batch.map(e=>({...e,testRole:role})));value={success:true,atomic:true,items:batch.map(e=>({event_id:e.event_id,duplicate:false}))};}
    else if(p.endsWith('/telemetry/review-links')){
     const b=req.postDataJSON();expect(events.some(e=>e.testRole===role&&e.attempt_id===b.attempt_id&&e.page_id==='assessment_saved_review')).toBe(true);
     if(firstLink){firstLink=false;await route.fulfill({status:503,json:{error:{code:'SYNTHETIC_RETRY',message:'시험 재시도'}}});return;}
     links.push({role,...b});value={...b,duplicate:false,approval_verified:false};
    }
    else if(p.endsWith('/revisions/1')){await new Promise(r=>setTimeout(r,180));value=doc;}
    else if(p.endsWith('/drafts/synthetic-run')){await new Promise(r=>setTimeout(r,150));value={run_id:'synthetic-run',status:'succeeded',work_text:'PRIVATE-WORK',evidence:[],data:{candidates:[]}};}
    else if(p.endsWith('/observations')&&req.method()==='GET')value={items:[],has_more:false};
    else if(p.includes('/observations/')&&req.method()==='PUT'){observationSaved=true;const b=req.postDataJSON();value={observation:b.observation,observation_id:'synthetic-observation',version:1,difference:{seconds:0,rework_requests:null,missed_risks:null,unsuitable_measures:null}};}
    else if(p.endsWith('/kpi/calculate'))value=report;
    else if(p.includes('/kpi/packets/'))value={packet,report};
    else if(p.endsWith('/sites'))value={items:[],total:0};
    else if(p.endsWith('/assessments'))value={items:[],total:0};
    await route.fulfill({json:value});
   });
   await page.goto(base+'/homepage');await expect(page.getByRole('heading',{name:'안녕하세요!'})).toBeVisible();
   await page.getByRole('button',{name:'목록 조회',exact:true}).click();await expect(page).toHaveURL(base+'/assessments');
   await expect.poll(()=>events.some(e=>e.testRole===role&&e.target==='home_open_assessments')).toBe(true);
   await page.goto(base+'/assessments/'+doc.assessment_id+'/reviews/1');await expect(page.getByText(doc.title+' · 버전 1',{exact:true})).toBeVisible();
   if(role==='admin')await page.evaluate(()=>window.dispatchEvent(new Event('online')));
   await expect.poll(()=>links.some(l=>l.role===role),{timeout:15000}).toBe(true);
   await page.locator('.field-review details').first().locator('summary').click();await page.locator('.api-reference > summary').click();
   await expect.poll(()=>events.some(e=>e.testRole===role&&e.target==='review_open_evidence')).toBe(true);
   let r=events.filter(e=>e.testRole===role&&e.step_id==='saved_review');const attempt=r[0].attempt_id;
   expect(new Set(r.map(e=>e.attempt_id)).size).toBe(1);expect(r.some(e=>e.event_type==='step_exit')).toBe(false);
   expect(r.some(e=>e.target==='review_expand_task')).toBe(true);
   if(role==='developer'){
    await page.getByLabel('검증 계획 코드',{exact:true}).fill('synthetic-protocol');await page.getByLabel('참여자 코드',{exact:true}).fill('synthetic-P01');
    await page.getByLabel('작업 시나리오',{exact:true}).selectOption('handcart');await page.getByLabel('공통 작업조건',{exact:true}).fill('합성 조건');
    for(const name of ['기존 방식','SafeMate']){await page.getByRole('button',{name:name+' 시간 측정 시작',exact:true}).click();await page.getByRole('button',{name:name+' 시간 측정 종료',exact:true}).click();}
    await page.getByRole('button',{name:'관찰 기록 저장',exact:true}).click();await expect(page.getByRole('region',{name:'저장한 관찰 결과'})).toBeVisible();expect(observationSaved).toBe(true);
    await page.locator('a[href="/kpi"]').click();await page.locator('.kpi-input-details > summary').click();await page.getByLabel('측정 기록 JSON',{exact:true}).fill(JSON.stringify(packet));
    await page.getByRole('button',{name:'계산',exact:true}).click();await expect(page.getByRole('status')).toContainText('계산 완료');
    await page.getByPlaceholder('예: verification-1117-01').fill('synthetic-kpi');await page.getByRole('button',{name:'측정 기록 보관',exact:true}).click();await expect(page.getByRole('status')).toContainText('보관 완료');
   }
   await page.locator('a[href="/homepage"]').click();await expect(page.getByRole('heading',{name:'안녕하세요!'})).toBeVisible();
   await expect.poll(()=>events.some(e=>e.testRole===role&&e.attempt_id===attempt&&e.event_type==='page_exit')).toBe(true);
   r=events.filter(e=>e.testRole===role&&e.attempt_id===attempt);expect(r.at(-1).wait_ms).toBeGreaterThanOrEqual(150);
   expect(JSON.stringify(events)).not.toContain('PRIVATE-');expect(JSON.stringify(events)).not.toContain(doc.assessment_id);
   expect(errors).toEqual([]);results[role]={review_link:true,review_buttons:true,page_exit:true,wait_separate:true};
   await context.close();
  }
  for(const target of ['observation_timer_manual_start','observation_timer_manual_stop','observation_timer_assisted_start','observation_timer_assisted_stop','save_observation','calculate_kpi','save_kpi_packet'])expect(events.some(e=>e.target===target)).toBe(true);
  console.log(JSON.stringify({completed:true,roles:results,event_payload_privacy:true,observation_and_kpi_clicks:true,review_link_retry:true,synthetic_only:true}));
 }finally{await browser.close();await new Promise(r=>server.close(r));}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
