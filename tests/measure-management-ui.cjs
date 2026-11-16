const {chromium,expect}=require('@playwright/test');
const fs=require('node:fs/promises');
const path=require('node:path');
const {randomUUID}=require('node:crypto');
const {execFileSync}=require('node:child_process');
(async()=>{
 const origin=process.argv[2],output=path.resolve(process.argv[3]);
 if(!/^https:\/\/[a-z0-9.-]+\.ts\.net$/.test(origin))throw Error('Team HTTPS origin required');
 await fs.mkdir(output,{recursive:true});
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const report={completed:false,scope:'synthetic_measure_ui'};
 try{
  const page=await browser.newPage({acceptDownloads:true});page.setDefaultTimeout(20000);
  await page.goto(origin+'/?measurement=verification');
  const api=async(method,route,body,status)=>{
   const r=await page.request.fetch(origin+route,{method,headers:{Origin:origin,'Idempotency-Key':randomUUID()},data:body});
   expect(r.status()).toBe(status);return r.json();
  };
  const title='대책연결시험 '+randomUUID().slice(0,8);
  const site=await api('POST','/api/v1/sites',{name:title},201);
  const legacy=await api('POST','/api/v1/assessments',{site_id:site.site_id,title,document_state:'saved',tasks:[{name:'합성 운반 작업',risk_items:[{
   hazard:'합성 충돌 위험',current_measures:'기존 통로 구분',measures:[{text:'차단 시설 설치'},{text:'교육 실시'}]}]}]},201);
  const id=legacy.assessment_id;report.assessment_id=id;
  const editBody=doc=>({site_id:doc.site_id,title:doc.title,document_state:doc.document_state,expected_version:doc.version,tasks:doc.tasks.map(t=>({task_id:t.task_id,name:t.name,description:t.description,conditions:t.conditions,risk_items:t.risk_items.map(r=>({risk_item_id:r.risk_item_id,hazard:r.hazard,current_measures:r.current_measures,...(r.current_measure_items?{current_measure_items:r.current_measure_items}:{}),measures:r.measures.map(m=>({text:m.text,...(m.implementation?{implementation:m.implementation}:{})}))}))}))});
  // Existing extended records trigger 409 when an old editor changes only the text.
  const seed=editBody(legacy);Object.assign(seed.tasks[0].risk_items[0],{current_measures:'기존 통로 구분\n기존 표지 확인',current_measure_items:['기존 통로 구분','기존 표지 확인']});
  seed.tasks[0].risk_items[0].measures[1].implementation={status:'in_progress',note:'기존 진행 기록'};
  const tracked=await api('PUT','/api/v1/assessments/'+id,seed,200);
  const oldEditor=editBody(tracked);delete oldEditor.tasks[0].risk_items[0].current_measure_items;oldEditor.tasks[0].risk_items[0].current_measures='구형 편집기 수정';
  const rejected=await api('PUT','/api/v1/assessments/'+id,oldEditor,409);expect(rejected.error.code).toBe('MEASURE_REVIEW_REQUIRED');
  report.old_editor_409_reproduced=true;
  await page.goto(origin+'/assessments');
  await page.getByRole('button',{name:title,exact:true}).click();
  await page.getByRole('button',{name:'다음 단계',exact:true}).click();
  await expect(page.getByLabel('현재 안전보건조치',{exact:true})).toHaveValue('기존 통로 구분\n기존 표지 확인');
  await expect(page.getByLabel('이행 상태 2',{exact:true})).toHaveValue('in_progress');
  await page.getByLabel('현재 안전보건조치',{exact:true}).fill('수정한 통로 구분\n추가한 표지 확인');
  await page.getByLabel('이행 상태 1',{exact:true}).selectOption('implemented');
  await page.getByLabel('추가 위험 감소 대책 1',{exact:true}).fill('수정한 차단 시설 설치');
  await expect(page.getByLabel('이행 상태 1',{exact:true})).toHaveValue('unconfirmed');
  await expect(page.getByLabel('확인자 1',{exact:true})).toHaveCount(0);
  await page.getByLabel('이행 상태 1',{exact:true}).selectOption('implemented');
  await page.getByLabel('확인자 1',{exact:true}).fill('합성 확인자');
  await page.getByLabel('확인일 1',{exact:true}).fill('2026-11-16');
  await page.getByLabel('이행 메모 1',{exact:true}).fill('현장 검증이 아닌 합성 시험');
  await page.screenshot({path:path.join(output,'editor.png'),fullPage:true});
  async function save(){
   await page.getByRole('button',{name:'최종 검토',exact:true}).click();
   await page.getByRole('button',{name:'입력 누락 확인',exact:true}).click();
   await page.getByLabel('확인사항을 검토했습니다.').check();
   const pending=page.waitForResponse(r=>r.url()===origin+'/api/v1/assessments/'+id&&r.request().method()==='PUT');
   await page.getByRole('button',{name:'서버에 저장',exact:true}).click();
   const response=await pending;expect(response.status()).toBe(200);return response.json();
  }
  const saved=await save();expect(saved.version).toBe(3);
  const risk=saved.tasks[0].risk_items[0];expect(risk.current_measure_items).toEqual(['수정한 통로 구분','추가한 표지 확인']);
  expect(risk.measures[0].implementation.status).toBe('implemented');expect(risk.measures[1].implementation.note).toBe('기존 진행 기록');
  report.updated_without_spurious_409=true;
  report.changed_measure_requires_new_confirmation=true;
  // Reopen from a fresh document fetch: metadata must survive unrelated edits.
  await page.reload();await page.getByRole('button',{name:title,exact:true}).click();
  await page.getByRole('button',{name:'다음 단계',exact:true}).click();
  await expect(page.getByLabel('확인자 1',{exact:true})).toHaveValue('합성 확인자');
  await save();
  const old=await api('GET','/api/v1/assessments/'+id+'/revisions/2',undefined,200);
  expect(old.tasks[0].risk_items[0].current_measure_items).toEqual(['기존 통로 구분','기존 표지 확인']);
  await api('PUT','/api/v1/assessments/'+id,seed,409);report.real_version_conflict_retained=true;
  const row=page.getByRole('row').filter({has:page.getByRole('button',{name:title,exact:true})});
  const waiting=page.waitForEvent('download');await row.getByRole('button',{name:'Excel',exact:true}).click();
  const download=await waiting;const excel=path.join(output,'measures.xlsx');await download.saveAs(excel);
  const result=execFileSync(process.env.SAFEMATE_TEST_PYTHON||'python',['-c',"import sys,openpyxl;w=openpyxl.load_workbook(sys.argv[1]);s='\\n'.join(str(c.value or '') for a in w for row in a for c in row);assert all(v in s for v in ['수정한 통로 구분','추가한 표지 확인','이행 완료(사용자 기록)','합성 확인자','2026-11-16','진행 중']);print('verified')",excel],{encoding:'utf8'});
  expect(result.trim()).toBe('verified');
  const csvWait=page.waitForEvent('download');await row.getByRole('button',{name:'CSV',exact:true}).click();
  const csv=await csvWait;const csvPath=path.join(output,'measures.csv');await csv.saveAs(csvPath);
  const csvText=await fs.readFile(csvPath,'utf8');for(const term of ['합성 확인자','이행 완료(사용자 기록)','수정한 통로 구분'])expect(csvText).toContain(term);
  report.completed=true;report.saved_version=4;report.reopened_records_preserved=true;report.old_revision_unchanged=true;report.excel_csv_contents_verified=true;
 }finally{await fs.writeFile(path.join(output,'verification.json'),JSON.stringify(report,null,2));await browser.close();}
 console.log(JSON.stringify(report));
})().catch(e=>{console.error(e);process.exitCode=1;});
