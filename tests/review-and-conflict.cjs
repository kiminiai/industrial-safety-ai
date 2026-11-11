const {chromium,expect}=require('@playwright/test');const fs=require('node:fs/promises');const path=require('node:path');
(async()=>{
 if(!process.env.SAFEMATE_RUNTIME_DIR)throw Error('Set SAFEMATE_RUNTIME_DIR.');
 const out=path.resolve(__dirname,'../../output/screen-integration-1111');
 const report=JSON.parse(await fs.readFile(path.join(out,'report.json'),'utf8'));
 const cfg=JSON.parse(await fs.readFile(path.join(process.env.SAFEMATE_RUNTIME_DIR,'private-config.json'),'utf8'));
 const {createRiskApi,assessmentUpdatePayload}=await import('../src/api/risk-api.mjs');
 const api=createRiskApi({baseUrl:'http://127.0.0.1:8000',getProjectKey:()=>cfg.api_key});
 const browser=await chromium.launch({channel:'chrome',headless:true});const page=await browser.newPage({viewport:{width:1280,height:900}});
 try{
  await page.goto('http://127.0.0.1:5173/');await page.getByLabel('작성자 이름').fill('통합 검증');await page.getByLabel('프로젝트 접근키').fill(cfg.api_key);await page.getByRole('button',{name:'서버 연결',exact:true}).click();
  await page.getByRole('button',{name:'목록 조회',exact:true}).click();await page.getByLabel('검색어').fill(report.saved_title);
  await expect(page.getByRole('button',{name:report.saved_title,exact:true})).toBeVisible();await page.screenshot({path:path.join(out,'05-list-layout.png'),fullPage:true});
  await page.getByRole('button',{name:report.saved_title,exact:true}).click();await page.getByLabel('현재 안전보건조치',{exact:true}).fill('충돌 시 보존할 사용자 입력');
  await page.getByRole('button',{name:'최종 검토',exact:true}).click();await page.getByRole('button',{name:'입력 누락 확인',exact:true}).click();await page.getByLabel('확인사항을 검토했습니다.').check();await page.screenshot({path:path.join(out,'06-review-layout.png'),fullPage:true});
  const item=(await api.listAssessments({q:report.saved_title})).items[0],detail=await api.getAssessment(item.assessment_id);
  await api.updateAssessment(item.assessment_id,assessmentUpdatePayload(detail,{author_name:'동시 수정 시험'}),crypto.randomUUID());
  await page.getByRole('button',{name:'서버에 저장',exact:true}).click();await expect(page.getByRole('alert')).toContainText('다른 수정이 먼저 저장');
  await page.getByRole('button',{name:'내용 수정',exact:true}).click();await expect(page.getByLabel('현재 안전보건조치',{exact:true})).toHaveValue('충돌 시 보존할 사용자 입력');
  const server=await api.getAssessment(item.assessment_id);expect(server.tasks[0].risk_items[0].current_measures).toBe('수정 후 현재 조치');
  await page.setViewportSize({width:390,height:844});await page.screenshot({path:path.join(out,'07-mobile.png'),fullPage:true});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  report.ui_conflict_preserves_input=true;report.mobile_document_overflow=false;
  await fs.writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2));console.log('Actual UI version conflict, input retention and mobile bounds passed.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
