const {chromium,expect}=require('@playwright/test');
const fs=require('node:fs/promises'),path=require('node:path');
const {randomUUID}=require('node:crypto');
(async()=>{
 const base=process.argv[2],out=path.resolve(process.argv[3]);
 if(!/^http:\/\/127\.0\.0\.1:5187$|^https:\/\/[a-z0-9.-]+\.ts\.net$/.test(base))throw Error('Explicit local or team URL required');
 const {accounts}=JSON.parse(await fs.readFile(process.env.SAFEMATE_LOGIN_ACCOUNTS,'utf8'));
 const account=accounts.find(a=>a.role==='admin');await fs.mkdir(out,{recursive:true});
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({acceptDownloads:true});page.setDefaultTimeout(25000);
 const report={completed:false,actual_e5_and_model:true,synthetic_records:true,new_event_types_added:false};
 const acknowledged=[],failedBatches=[],eventErrors=[],pageErrors=[];
 page.on('pageerror',e=>pageErrors.push(e.message));
 page.on('response',async r=>{if(new URL(r.url()).pathname==='/api/v1/telemetry/events/batch'){
  if(r.ok()) acknowledged.push(...r.request().postDataJSON().events);else eventErrors.push(r.status());
 }});
 const token=()=>page.evaluate(()=>sessionStorage.getItem('safemate-auth-token'));
 const api=async(method,route,body,status=200)=>{
  const r=await page.request.fetch(base+route,{method,headers:{Origin:base,Authorization:'Bearer '+await token(),'Idempotency-Key':randomUUID()},data:body});
  expect(r.status(),route).toBe(status);return r.json();
 };
 const button=name=>page.getByRole('button',{name,exact:true});
 async function submit(name,method,route,status=200){
  const wait=page.waitForResponse(r=>r.url()===base+route&&r.request().method()===method,{timeout:195000});
  await button(name).click();const r=await wait;expect(r.status(),route).toBe(status);return r.json();
 }
 try{
  report.stage='login';await page.goto(base+'/?measurement=verification');
  await page.getByPlaceholder('아이디로 입력하세요').fill(account.username);
  await page.getByPlaceholder('비밀번호를 입력하세요').fill(account.password);
  await button('로그인').click();await expect(page).toHaveURL(base+'/homepage');
  await page.route('**/api/v1/telemetry/events/batch',route=>{failedBatches.push(...route.request().postDataJSON().events);return route.abort();},{times:1});
  report.stage='assessment';await button('작성 시작').click();
  const title='퍼널연결검증 '+randomUUID().slice(0,8);
  await page.locator('.chat-site-area .site-toggle').click();await page.getByPlaceholder('새 현장명',{exact:true}).fill(title);
  const site=await submit('현장 등록','POST','/api/v1/sites',201);
  await page.locator('.chat-input-area textarea').fill('작업명: '+title+'\n작업 내용: 수동 운반 대차로 물류 창고의 상자를 운반합니다.\n작업조건: 실내 통로에서 다른 작업자와 동선이 겹칠 수 있습니다.');
  report.stage='search';const search=await submit('전송','POST','/api/v1/search/risk-candidates');expect(search.search_identity.engine).toBe('e5');
  await page.locator('.api-candidate-group input[type=checkbox]').first().check();
  report.stage='draft';const draft=await submit('선택한 근거로 AI 초안 생성','POST','/api/v1/drafts');
  const section=page.locator('.hazard-recommendations').filter({has:page.getByRole('heading',{name:'AI 위험성평가 초안',exact:true})});
  await section.getByRole('checkbox').first().check();await submit('선택한 위험요인으로 평가표 작성','POST','/api/v1/drafts/'+draft.run_id+'/assessment-preview');
  await button('다음 단계').click();await page.getByRole('textbox',{name:/^(현재 안전보건조치|현재 시행 중인 조치)$/}).fill('테스트 입력 · 현장 조치 완료를 뜻하지 않음');
  await button('최종 검토').click();await page.getByRole('combobox',{name:/저장 상태/}).selectOption('saved');
  await button('서버에 저장').click();await page.getByLabel('확인사항을 검토했으며 저장 내용을 확인했습니다.',{exact:true}).check();
  report.stage='save_retry';
  await page.route(base+'/api/v1/assessments',r=>r.fulfill({status:503,json:{error:{code:'SYNTHETIC_SAVE_FAILURE',message:'퍼널 재시도 시험'}}}),{times:1});
  await submit('확인 후 저장','POST','/api/v1/assessments',503);
  expect(acknowledged.some(e=>e.event_type==='flow_complete')).toBe(false);
  const assessment=await submit('확인 후 저장','POST','/api/v1/assessments',201);report.assessment_id=assessment.assessment_id;
  const stored=await api('GET','/api/v1/assessments/'+assessment.assessment_id);expect(stored.document_state).toBe('saved');expect(stored.tasks[0].risk_items).toHaveLength(1);
  report.stage='excel';const row=page.getByRole('row').filter({hasText:title});
  const waiting=page.waitForEvent('download');await row.getByRole('button',{name:'Excel',exact:true}).click();const excel=await waiting;await excel.saveAs(path.join(out,'assessment.xlsx'));
  report.stage='tbm';await page.goto(base+'/tbm');await page.getByLabel('현장',{exact:true}).selectOption(site.site_id);await page.getByLabel('자료 제목',{exact:true}).fill(title+' 교육');
  await page.getByRole('button',{name:/^다음 단계/}).click();await page.getByLabel('당일 작업 내용',{exact:true}).fill('테스트 작업 · 실내 물류창고 수동 대차 운반');
  await page.getByLabel('참고할 저장 평가표',{exact:true}).selectOption(assessment.assessment_id);
  const tbm=await submit('교육자료 준비하기 →','POST','/api/v1/tbm/preparations',201);report.tbm_id=tbm.tbm_id;
  const initial=await submit('교육자료 템플릿 구성','POST','/api/v1/tbm/preparations/'+tbm.tbm_id+'/education');
  const download=page.waitForEvent('download');await page.getByRole('button',{name:/^(↓ )?PPTX 다운로드$/}).click();const file=await download;await file.saveAs(path.join(out,'education.pptx'));
  expect((await api('GET','/api/v1/tbm/preparations/'+tbm.tbm_id)).version).toBe(initial.version);
  report.stage='stored_events';
  await expect.poll(()=>acknowledged.some(e=>e.flow_id==='tbm'&&e.event_type==='flow_complete'),{timeout:15000}).toBe(true);
  await expect.poll(()=>page.evaluate(()=>Object.keys(sessionStorage).filter(k=>k.startsWith('safemate-step-events-v2-')).every(k=>JSON.parse(sessionStorage.getItem(k)).queue.length===0))).toBe(true);
  const stamp=Math.floor(Date.now()/1000),versions=[...new Set(acknowledged.map(e=>e.flow_version))],recorded=[];
  for(const version of versions){let after=0;do{
   const result=await api('GET','/api/v1/admin/telemetry/events?from_ts='+(stamp-3600)+'&to_ts='+(stamp+60)+'&flow_version='+version+'&limit=1000&after='+after);
   recorded.push(...result.items);after=result.next_after;
  }while(after!==null);}
  const ids=new Set(acknowledged.map(e=>e.event_id)),ours=recorded.filter(e=>ids.has(e.event_id));
  expect(new Set(ours.map(e=>e.event_id)).size).toBe(ids.size);expect(ours).toHaveLength(ids.size);
  expect(failedBatches.length).toBeGreaterThan(0);for(const e of failedBatches)expect(ours.some(r=>r.event_id===e.event_id)).toBe(true);
  for(const flow of ['assessment','tbm']){
   const required=flow==='assessment'?['task_input','hazard_search','draft_review','assessment_review']:['tbm_basic_info','tbm_work_info','tbm_education_review'];
   expect(ours.filter(e=>e.flow_id===flow&&e.event_type==='step_enter').map(e=>e.step_id)).toEqual(expect.arrayContaining(required));
   expect(ours.some(e=>e.flow_id===flow&&e.event_type==='flow_complete')).toBe(true);
  }
  for(const target of ['search_hazards','generate_draft','next_draft_section','go_to_review','check_assessment','save_assessment'])expect(ours.some(e=>e.target===target)).toBe(true);
  expect(ours.some(e=>e.event_type==='error'&&e.error_code==='SYNTHETIC_SAVE_FAILURE')).toBe(true);
  expect(ours.some(e=>e.step_id==='excel'&&e.event_type==='step_complete')).toBe(true);
  expect(ours.every(e=>e.active_ms<=e.elapsed_ms&&e.wait_ms<=e.elapsed_ms)).toBe(true);
  const duplicate=await api('POST','/api/v1/telemetry/events/batch',{events:acknowledged.slice(0,Math.min(acknowledged.length,100))});expect(duplicate.saved_count).toBe(0);expect(duplicate.duplicate_count).toBe(duplicate.received_count);
  expect(versions).toEqual(expect.arrayContaining(['assessment-v3-verification','tbm-v4-verification']));
  expect(ours.filter(e=>e.flow_id==='tbm').every(e=>e.flow_version==='tbm-v4-verification')).toBe(true);
  const ui=ours[0].ui_version;
  const summary=await api('GET','/api/v1/admin/telemetry/events/summary?from_ts='+(stamp-3600)+'&to_ts='+(stamp+60)+'&ui_version='+ui);
  expect(summary.duration_basis).toBe('last_event_index_per_visit_in_window');expect(summary.buttons.some(r=>r.target==='save_assessment'&&r.click_count>0)).toBe(true);
  const funnel=await api('GET','/api/v1/admin/kpi/funnel?from_ts='+(stamp-3600)+'&to_ts='+(stamp+60)+'&flow_version=tbm-v4-verification&ui_version='+ui);
  expect(funnel.items.length).toBeGreaterThan(0);
  expect(funnel.items.every(r=>r.flow_version==='tbm-v4-verification'&&r.activity_basis==='visible_focused_nonwaiting')).toBe(true);
  report.tbm_v4_kpi_funnel_verified=true;
  expect(eventErrors).toEqual([]);expect(pageErrors).toEqual([]);
  const pageIds=[...new Set(ours.map(e=>e.page_id).filter(Boolean))],targets=[...new Set(ours.map(e=>e.target).filter(Boolean))];
  report.telemetry={database_events:ours.length,exact_ids_preserved:true,failed_batch_recovered:true,duplicate_retry_no_new_rows:true,flow_versions:versions,ui_version:ui,page_ids:pageIds,button_targets:targets,summary_verified:true,error_statuses:eventErrors};
  report.excel_downloaded=true;report.tbm_pptx_downloaded=true;report.saved_snapshot_verified=true;report.false_completion_on_failed_save=false;report.completed=true;report.stage='complete';
 }finally{
  if(!report.completed)await page.screenshot({path:path.join(out,'failure.png'),fullPage:true}).catch(()=>{});
  await fs.writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2));await browser.close();
 }
 console.log(JSON.stringify(report));
})().catch(e=>{console.error(e.message);process.exitCode=1;});
