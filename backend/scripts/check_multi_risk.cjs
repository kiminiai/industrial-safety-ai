const {createRequire}=require('node:module');
const path=require('node:path');const fs=require('node:fs/promises');const {randomUUID}=require('node:crypto');
const {execFileSync}=require('node:child_process');
(async()=>{
 const [origin,front,out]=process.argv.slice(2);
 const {chromium,expect}=createRequire(path.resolve(front,'package.json'))('@playwright/test');
 const browser=await chromium.launch({channel:'chrome',headless:true});const report={completed:false};
 await fs.mkdir(out,{recursive:true});
 try{
  const page=await browser.newPage();page.setDefaultTimeout(20000);
  if(process.argv[5]==='--resume-reopen'){
   Object.assign(report,JSON.parse(await fs.readFile(path.join(out,'verification.json'),'utf8')));
   if(report.saved_risk_count!==5||report.excel_all_five_verified!==true)throw Error('Only resume a completed save/export check');
   await page.goto(origin+'/?measurement=verification');
   const run=await(await page.request.get(origin+'/api/v1/drafts/'+report.run_id)).json();
   const title=run.work_text.split('\n')[0];
   await page.goto(origin+'/assessments');await page.getByRole('button',{name:title,exact:true}).click();
   await expect(page.getByLabel('위험요인 선택',{exact:true}).locator('option')).toHaveCount(5);
   report.reopened_risk_count=5;report.completed=true;report.resumed_reopen_assertion=true;return;
  }
  await page.goto(origin+'/?measurement=verification');await page.getByRole('button',{name:'작성 시작',exact:true}).click();
  await page.locator('.chat-site-area .site-toggle').click();
  const title='다중위험 시험 '+randomUUID().slice(0,8);
  await page.getByPlaceholder('새 현장명',{exact:true}).fill(title);
  const siteResponse=page.waitForResponse(r=>r.url()===origin+'/api/v1/sites'&&r.request().method()==='POST');
  await page.getByRole('button',{name:'현장 등록',exact:true}).click();expect((await siteResponse).status()).toBe(201);
  let results;
  for(const work of ['물류창고에서 수동 운반 대차로 물품을 운반합니다.','물류창고에서 지게차로 물품을 상하차하고 운반·적재합니다.','이동식 보관 선반을 이용해 재고를 정리합니다.']){
   await page.locator('.chat-input-area textarea').fill('작업명: '+title+'\n작업 내용: '+work+'\n작업조건: 통로에서 작업자와 운반 장비가 함께 이동합니다.');
   const search=page.waitForResponse(r=>r.url()===origin+'/api/v1/search/risk-candidates');
   await page.getByRole('button',{name:'전송',exact:true}).click();results=await(await search).json();
   if(results.items.length>=5)break;
  }
  report.search_candidates=results.items.length;
  expect(results.items.length).toBeGreaterThanOrEqual(5);
  const groups=page.locator('.api-candidate-group');
  for(let i=0;i<5;i++)await groups.nth(i).locator('input[type="checkbox"]').first().check();
  report.checked_references=await page.locator('.api-candidate-group input:checked').count();
  const generation=page.waitForResponse(r=>r.url()===origin+'/api/v1/drafts'&&r.request().method()==='POST',{timeout:195000});
  await page.getByRole('button',{name:'선택한 근거로 AI 초안 생성',exact:true}).click();
  const response=await generation;report.generate_status=response.status();report.request_reference_count=response.request().postDataJSON().chunk_ids.length;
  const draft=await response.json();
  if(!response.ok()){report.error_code=draft.error?.code;throw Error('Generation HTTP '+response.status());}
  report.run_id=draft.run_id;report.generated_candidates=draft.data.candidates.length;
  expect(report.generated_candidates).toBe(5);
  report.source_reference_count=draft.selection_coverage?.source_reference_count||0;
  report.citation_coverage=new Set(draft.data.candidates.flatMap(c=>c.citation_chunk_ids)).size;
  const section=page.locator('.hazard-recommendations').filter({has:page.getByRole('heading',{name:'AI 위험성평가 초안',exact:true})});
  const checkboxes=section.getByRole('checkbox');
  for(let i=0;i<await checkboxes.count();i++)await checkboxes.nth(i).check();
  const previewResponse=page.waitForResponse(r=>r.url()===origin+'/api/v1/drafts/'+draft.run_id+'/assessment-preview');
  await page.getByRole('button',{name:'선택한 위험요인으로 평가표 작성',exact:true}).click();
  const preview=await previewResponse;expect(preview.status()).toBe(200);
  report.preview_selected_count=preview.request().postDataJSON().selected_candidate_indexes.length;
  const data=await preview.json();report.preview_risk_count=data.payload.tasks[0].risk_items.length;
  report.editor_risk_count=await page.getByLabel('위험요인 선택',{exact:true}).locator('option').count();
  expect(report.preview_risk_count).toBe(5);expect(report.editor_risk_count).toBe(5);
  await page.screenshot({path:path.join(out,'editor.png'),fullPage:true});
  await page.getByRole('button',{name:'다음 단계',exact:true}).click();
  await page.getByRole('button',{name:'최종 검토',exact:true}).click();
  await expect(page.locator('.confirm-hazard-card')).toHaveCount(5);
  await page.getByLabel('저장 상태',{exact:true}).selectOption('saved');
  await page.getByRole('button',{name:'입력 누락 확인',exact:true}).click();
  await page.getByLabel('확인사항을 검토했습니다.').check();
  const saving=page.waitForResponse(r=>r.url()===origin+'/api/v1/assessments'&&r.request().method()==='POST');
  await page.getByRole('button',{name:'서버에 저장',exact:true}).click();
  const savedResponse=await saving;expect(savedResponse.status()).toBe(201);const saved=await savedResponse.json();
  report.saved_risk_count=saved.tasks[0].risk_items.length;expect(report.saved_risk_count).toBe(5);
  const row=page.getByRole('row').filter({has:page.getByRole('button',{name:title,exact:true})});
  const downloading=page.waitForEvent('download');await row.getByRole('button',{name:'Excel',exact:true}).click();
  const file=await downloading;const excel=path.join(path.resolve(out),'five-risks.xlsx');await file.saveAs(excel);
  execFileSync(process.env.SAFEMATE_TEST_PYTHON||'python',['-X','utf8','-c',
   "import sys,json,openpyxl;w=openpyxl.load_workbook(sys.argv[1]);s='\\n'.join(str(c.value or '') for a in w for row in a for c in row);assert all(v in s for v in json.load(sys.stdin))",excel],
   {input:JSON.stringify(saved.tasks[0].risk_items.map(r=>r.hazard)),encoding:'utf8'});
  report.excel_all_five_verified=true;
  await page.reload();await page.getByRole('button',{name:title,exact:true}).click();
  await expect(page.getByLabel('위험요인 선택',{exact:true}).locator('option')).toHaveCount(5);
  report.reopened_risk_count=5;
  report.completed=true;
 }finally{await fs.writeFile(path.join(out,'verification.json'),JSON.stringify(report,null,2));await browser.close();console.log(JSON.stringify(report));}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
