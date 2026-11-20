// Isolated static builds + synthetic API only. No production proxy, accounts, DB or LLM calls.
const {chromium, expect} = require('@playwright/test');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
const assert = require('node:assert/strict');
const out = path.resolve(__dirname, process.env.GUIDED_UI_OUTPUT || '../../output/guided-work-input-1119');
const report = {baseline:'9a78aac', production_calls:0, blocked_external_origins:[], actual_llm_calls:0, checks:[], screenshots:[]};
const servers=[];
async function serve(root) {
  const server=http.createServer(async (req,res)=>{
    try {
      const pathname=decodeURIComponent(new URL(req.url,'http://localhost').pathname);
      if (/^\/(?:api\/|tbm\/api|ready|health)/.test(pathname)) {res.writeHead(500);return res.end('Unmocked API blocked');}
      let filename=path.resolve(root,'.'+pathname);
      if (!filename.startsWith(root+path.sep)) filename=path.join(root,'index.html');
      try {if (!(await fs.stat(filename)).isFile()) filename=path.join(root,'index.html');}catch {filename=path.join(root,'index.html');}
      res.setHeader('Content-Type',filename.endsWith('.js')?'text/javascript':filename.endsWith('.css')?'text/css':filename.endsWith('.png')?'image/png':'text/html');
      res.end(await fs.readFile(filename));
    }catch(error){res.writeHead(500);res.end(error.message);}
  });
  await new Promise(r=>server.listen(0,'127.0.0.1',r));servers.push(server);return `http://127.0.0.1:${server.address().port}`;
}
async function setup(browser,base,width=1280) {
  const context=await browser.newContext({viewport:{width,height:1000},serviceWorkers:'block'});
  await context.addInitScript(()=>{sessionStorage.setItem('safemate-auth-token','synthetic-ui-token');sessionStorage.setItem('safemate-auth-user-id','synthetic-user');sessionStorage.setItem('userRole','worker');sessionStorage.setItem('userId','synthetic-worker');});
  const page=await context.newPage(), calls=[], errors=[];
  let failRisk=false, releaseIntake;
  page.on('pageerror',e=>errors.push(e.message));
  await context.route('**/*',async route=>{
    const request=route.request(), url=new URL(request.url());
    if(url.origin!==base){report.blocked_external_origins.push(url.origin);return route.abort('blockedbyclient');}
    if(!/^\/(?:api\/|tbm\/api|ready|health)/.test(url.pathname))return route.continue();
    const body=request.method()==='POST'?request.postDataJSON():null;
    calls.push({path:url.pathname,body});let data;
    if(url.pathname==='/ready')data={status:'ready'};
    else if(url.pathname.endsWith('/capabilities'))data={risk_candidates:{enabled:true},telemetry:{enabled:false}};
    else if(url.pathname.endsWith('/auth/me'))data={user_id:'synthetic-user',username:'synthetic-worker',role:'worker'};
    else if(url.pathname.endsWith('/sites'))data={items:[{site_id:'synthetic-site',name:'합성 시험 현장'}]};
    else if(url.pathname.endsWith('/notifications'))data={items:[],unread_count:0};
    else if(url.pathname.endsWith('/telemetry/events/batch'))data={items:(body?.events||[]).map(e=>({event_id:e.event_id,accepted:true}))};
    else if(url.pathname.endsWith('/search/risk-candidates')){
      if(failRisk){failRisk=false;return route.fulfill({status:503,json:{error:{message:'합성 검색 실패'}}});}
      data={contract_version:'risk-candidates-v1',items:[],external_references:[],diagnostics:{documents:[]}};
    }
    else if(url.pathname==='/tbm/api/status')data={token:'synthetic-tbm-token',database:'synthetic',documents:1,passages:1,model:'mock',prompt_version:'test'};
    else if(url.pathname==='/tbm/api/search')data={results:[],general_guides:[],related_resources:[],insufficient:true};
    else if(url.pathname==='/tbm/api/intake'){
      await new Promise(resolve=>{releaseIntake=resolve;});
      data={status:'asking',turn_id:'synthetic-turn',answers:[],question:'작업 장소를 확인해 주세요.',question_origin:'synthetic'};
    }
    else throw Error('Unexpected isolated API '+url.pathname);
    await route.fulfill({json:data});
  });
  return {page,context,calls,errors,failNextRisk(){failRisk=true;},releaseIntake(){releaseIntake?.();}};
}
async function shot(page,name,selector){
  const target=selector?page.locator(selector):page;
  // Capture full source content, including nested scroll containers, without changing application code.
  const captureStyle=await page.addStyleTag({content:'.app-frame,.main-area,.main-content,.chat-page,.chat-messages,.tbm-reference-page,.tbm-content{height:auto!important;max-height:none!important;overflow:visible!important}'});
  await page.evaluate(()=>{window.scrollTo(0,0);document.querySelectorAll('*').forEach(el=>{if(el.scrollTop)el.scrollTop=0;});});
  await target.screenshot({path:path.join(out,name),...(selector?{}:{fullPage:true})});
  await captureStyle.evaluate(el=>el.remove());report.screenshots.push(name);
}
function check(name){report.checks.push(name);console.log('PASS '+name);}
(async()=>{
 await fs.mkdir(out,{recursive:true});
 const before=await serve(path.resolve(__dirname, process.env.GUIDED_UI_BASELINE || path.join(out,'before-dist'))), after=await serve(path.resolve(__dirname,'../dist'));
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try {
  for(const width of [1280,390]){
   const old=await setup(browser,before,width);
   await old.page.goto(before+'/assessment/new');await expect(old.page.locator('.chat-input-area textarea')).toBeVisible();
   await shot(old.page,`before-risk-${width}.png`);
   await old.page.goto(before+'/tbm');await expect(old.page.locator('#message')).toBeVisible();await shot(old.page,`before-tbm-${width}.png`);
   assert.deepEqual(old.errors,[]);await old.context.close();
  }
  const app=await setup(browser,after);const {page,calls}=app;
  await page.goto(after+'/assessment/new');
  const ui=page.getByRole('region',{name:'작업정보 선택 입력'});
  await expect(ui).toBeVisible();await expect(ui.getByRole('button',{name:'다음: 현장조건'})).toBeDisabled();
  assert.equal(await ui.locator('[aria-pressed=true]').count(),0);check('no default work facts; empty task cannot execute');
  await ui.getByRole('button',{name:'화물 운반',exact:true}).click();
  await ui.getByRole('button',{name:'지게차',exact:true}).click();
  await ui.getByRole('button',{name:'장비 없음',exact:true}).click();
  await expect(ui.getByRole('button',{name:'지게차',exact:true})).toHaveAttribute('aria-pressed','false');
  await ui.getByRole('button',{name:'지게차',exact:true}).click();
  await expect(ui.getByRole('button',{name:'장비 없음',exact:true})).toHaveAttribute('aria-pressed','false');
  await shot(page,'after-risk-step1-1280.png');
  await ui.getByRole('button',{name:'다음: 현장조건'}).click();
  await expect(ui.locator('[data-work-input-step="1"]')).toBeHidden();
  await ui.getByRole('button',{name:'창고 내부',exact:true}).click();
  await ui.getByRole('button',{name:'보행자와 동선 겹침',exact:true}).click();
  await ui.getByLabel('추가 설명 · 선택').fill('박스 크기와 무게가 일정하지 않습니다.');
  assert.equal(calls.filter(x=>/risk-candidates|\/intake|\/search$|\/drafts/.test(x.path)).length,0);check('selection and preview make zero search / model requests');
  const expected='작업: 화물 운반\n사용 장비: 지게차\n작업 장소: 창고 내부\n보행자와 동선 겹침\n박스 크기와 무게가 일정하지 않습니다.';
  await expect(ui.locator('pre')).toHaveText(expected);
  await shot(page,'after-risk-step2-1280.png');
  await ui.getByRole('button',{name:'다음: 전달 내용 확인'}).click();
  await shot(page,'after-risk-1280.png');
  check('one input panel at a time; previous/next preserve task and conditions');
  await ui.getByRole('button',{name:'이 내용으로 위험요인 검색'}).click();
  await expect(page.getByText('입력하신 작업 정보와 관련된 위험요인을 찾지 못했습니다.',{exact:false})).toBeVisible();
  assert.equal(calls.find(x=>x.path.endsWith('/risk-candidates')).body.query,expected);check('risk API receives selected facts in existing query contract');
  app.failNextRisk();await ui.getByRole('button',{name:'이 내용으로 위험요인 검색'}).click();
  await expect(page.locator('.chat-error')).toContainText('합성 검색 실패');
  await expect(ui.getByLabel('추가 설명 · 선택')).toHaveValue('박스 크기와 무게가 일정하지 않습니다.');
  await ui.getByRole('button',{name:'이 내용으로 위험요인 검색'}).click();await expect(page.locator('.chat-error')).toHaveCount(0);check('search failure preserves guided input and retry succeeds');
  await page.getByRole('button',{name:'문장으로 직접 입력',exact:true}).click();
  await page.locator('.chat-input-area textarea').fill('작업명: 설비 점검\n작업 내용: 설비 상태 확인\n작업 조건: 정지 상태');
  await page.getByRole('button',{name:'전송',exact:true}).click();
  await expect.poll(()=>calls.filter(x=>x.path.endsWith('/risk-candidates')).length).toBe(4);
  assert.equal(calls.filter(x=>x.path.endsWith('/risk-candidates')).at(-1).body.query,'설비 점검\n설비 상태 확인\n정지 상태');
  await page.getByRole('button',{name:'선택해서 입력',exact:true}).click();await expect(ui.locator('pre')).toHaveText(expected);check('free entry works and mode switch preserves guided values');
  await page.getByRole('link',{name:'TBM 자료 생성',exact:true}).click();await expect(page.locator('#status')).toContainText('연결됨');
  const tbm=page.getByRole('region',{name:'작업정보 선택 입력'});
  await tbm.getByRole('button',{name:'이전 작업정보 불러오기'}).click();await expect(tbm.locator('pre')).toHaveText(expected);
  await shot(page,'after-tbm-step1-1280.png');
  await tbm.getByRole('button',{name:'다음: 현장조건'}).click();
  await shot(page,'after-tbm-step2-1280.png');
  await tbm.getByRole('button',{name:'다음: 전달 내용 확인'}).click();
  await page.locator('#confirmed').check();await tbm.getByRole('button',{name:'이 내용으로 작업정보 반영'}).click();
  await expect(page.locator('#message')).toHaveValue(expected);await expect(page.locator('#work')).toHaveValue(expected);await expect(page.locator('#confirmed')).not.toBeChecked();
  assert.equal(calls.filter(x=>x.path==='/tbm/api/search'||x.path==='/tbm/api/intake').length,0);check('TBM explicit reuse maps both fields and clears previous confirmation without AI call');
  await tbm.getByRole('button',{name:'이전: 현장조건'}).click();
  await tbm.getByRole('button',{name:'바닥이 젖음',exact:true}).click();
  await expect(page.locator('#work')).toHaveValue('');await expect(page.locator('#confirmed')).not.toBeChecked();
  await tbm.getByRole('button',{name:'바닥이 젖음',exact:true}).click();
  await tbm.getByRole('button',{name:'다음: 전달 내용 확인'}).click();
  await tbm.getByRole('button',{name:'이 내용으로 작업정보 반영'}).click();
  await expect(page.locator('#work')).toHaveValue(expected);
  await shot(page,'after-tbm-1280.png');
  await page.locator('#classify').click();
  await expect.poll(()=>calls.filter(x=>x.path==='/tbm/api/intake').length).toBe(1);
  await expect(tbm.getByRole('button',{name:'화물 운반',exact:true,includeHidden:true})).toBeDisabled();
  await expect(tbm.locator('.work-context-submit')).toBeDisabled();
  app.releaseIntake();
  await expect(tbm.getByRole('button',{name:'화물 운반',exact:true,includeHidden:true})).toBeEnabled();
  await tbm.getByRole('button',{name:'이 내용으로 작업정보 반영'}).click();
  await expect(page.locator('#intake-panel')).toBeHidden();
  check('TBM action in progress locks guided input; applying changes invalidates previous intake');
  await page.locator('#date').fill('2026-11-19');await page.locator('#confirmed').check();
  await page.getByRole('button',{name:'다음 단계',exact:false}).first().click();
  await expect(page.locator('[data-step-panel="2"]')).toHaveAttribute('aria-hidden','false');
  await page.locator('#search').click();
  await expect.poll(()=>calls.filter(x=>x.path==='/tbm/api/search').length).toBe(1);
  assert.equal(calls.find(x=>x.path==='/tbm/api/search').body.work_text,expected);check('TBM existing stage and search receive exact reviewed work_text');
  assert.deepEqual(app.errors,[]);check('no browser runtime errors');
  await app.context.close();
  for(const route of ['assessment/new','tbm']){
   const mobile=await setup(browser,after,390);await mobile.page.goto(after+'/'+route);
   const form=mobile.page.getByRole('region',{name:'작업정보 선택 입력'});await expect(form).toBeVisible();
   await form.getByRole('button',{name:'적재',exact:true}).focus();await mobile.page.keyboard.press('Space');
   await expect(form.getByRole('button',{name:'적재',exact:true})).toHaveAttribute('aria-pressed','true');
   await expect(form.getByRole('tab',{name:'작업·장비',exact:true})).toHaveAttribute('aria-selected','true');
   const panelHeight=await form.evaluate(el=>el.getBoundingClientRect().height);assert.ok(panelHeight<560,`Mobile input too tall: ${panelHeight}`);
   await form.getByRole('tab',{name:'작업·장비',exact:true}).focus();await mobile.page.keyboard.press('ArrowRight');
   await expect(form.getByRole('tab',{name:'현장조건',exact:true})).toHaveAttribute('aria-selected','true');
   await mobile.page.keyboard.press('ArrowLeft');
   await shot(mobile.page,`after-${route==='tbm'?'tbm':'risk'}-step1-390.png`);
   const widths=await form.locator('[data-choice-group=equipment] button').evaluateAll(items=>items.map(el=>el.getBoundingClientRect().width));assert.ok(Math.max(...widths)-Math.min(...widths)<1,'Equipment choices must align in equal-width columns');
   await expect(form.getByRole('button',{name:'다음: 현장조건'})).toBeVisible();
   await form.getByRole('button',{name:'다음: 현장조건'}).click();
   await expect(form.getByRole('tab',{name:'현장조건',exact:true})).toHaveAttribute('aria-selected','true');
   await expect(form.getByRole('group',{name:'작업조건과 추가 설명'}).getByLabel('추가 설명 · 선택')).toBeVisible();
   await shot(mobile.page,`after-${route==='tbm'?'tbm':'risk'}-step2-390.png`);
   await form.getByRole('tab',{name:'확인',exact:true}).click();
   await form.locator('.work-context-submit').scrollIntoViewIfNeeded();
   await expect(form.locator('.work-context-submit')).toBeInViewport();
   const bounds=await form.evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth}));assert.ok(bounds.scroll<=bounds.client+1);
   await shot(mobile.page,`after-${route==='tbm'?'tbm':'risk'}-390.png`);
   assert.deepEqual(mobile.errors,[]);await mobile.context.close();
  }
  check('390px mobile input has no horizontal overflow; keyboard selects chips');
  const custom=await setup(browser,after);await custom.page.goto(after+'/assessment/new');
  const customForm=custom.page.getByRole('region',{name:'작업정보 선택 입력'});
  await customForm.getByRole('button',{name:'다른 작업 직접 입력',exact:true}).click();
  await customForm.getByLabel('다른 작업 직접 입력',{exact:true}).fill('설비 정비');
  await customForm.getByRole('button',{name:'다른 장비 직접 입력',exact:true}).click();
  await customForm.getByLabel('다른 장비 직접 입력',{exact:true}).fill('이동식 작업대');
  await customForm.getByRole('button',{name:'다음: 현장조건'}).click();
  await customForm.getByRole('button',{name:'다른 장소 직접 입력',exact:true}).click();
  await customForm.getByLabel('다른 장소 직접 입력',{exact:true}).fill('옥상');
  await customForm.getByLabel('추가 설명 · 선택').fill('작업명: 메모 속 표현\n안전모 착용 여부 미확인');
  await customForm.getByRole('button',{name:'다음: 전달 내용 확인'}).click();
  const customText=await customForm.locator('pre').innerText();
  await customForm.getByRole('button',{name:'이 내용으로 위험요인 검색'}).click();
  await expect.poll(()=>custom.calls.filter(x=>x.path.endsWith('/risk-candidates')).length).toBe(1);
  assert.equal(custom.calls.find(x=>x.path.endsWith('/risk-candidates')).body.query,customText);
  assert.ok(customText.includes('설비 정비'));assert.ok(customText.includes('안전모 착용 여부 미확인'));
  assert.deepEqual(custom.errors,[]);await custom.context.close();
  check('custom task / equipment / location and multiline notes survive unchanged');
  report.success=true;
 }finally{
  await browser.close();for(const server of servers)await new Promise(r=>server.close(r));
  await fs.writeFile(path.join(out,'ui-test-results.json'),JSON.stringify(report,null,2));
 }
})().catch(error=>{console.error(error);process.exitCode=1;});
