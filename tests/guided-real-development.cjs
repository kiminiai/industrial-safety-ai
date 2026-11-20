const fs=require('node:fs/promises'),path=require('node:path');
const root=path.resolve(__dirname,'..');const {chromium,expect}=require('@playwright/test');
(async()=>{
 const runtime=process.env.GUIDED_ISOLATED_RUNTIME;if(!runtime)throw Error('Explicit private development runtime required');
 const cfg=JSON.parse(await fs.readFile(runtime+'/config.json','utf8'));if(cfg.database_engine!=='isolated_MySQL_8.4')throw Error('Separate MySQL required');
 const base='http://127.0.0.1:18310',out=process.env.GUIDED_TEST_OUTPUT;await fs.mkdir(out,{recursive:true});
 const browser=await chromium.launch({channel:'chrome',headless:true});const page=await browser.newPage({viewport:{width:390,height:844},acceptDownloads:true});page.setDefaultTimeout(20000);
 const report={completed:false,frontend_commit:cfg.frontend_commit,database:'dedicated MySQL 8.4 process on 18306',actual_E5:true,actual_model:true,corpus:'20 synthetic risk rows + public TBM references',production_modified:false,operations:[],browser_errors:[],blocked_origins:[]};
 const expected=[],receipts=[],pending=[];const save=()=>fs.writeFile(path.join(out,'browser-report.json'),JSON.stringify(report,null,2));
 async function mark(name,details={}){report.operations.push({name,...details});await save();console.log(JSON.stringify({checkpoint:name,...details}));}
 page.on('dialog',d=>d.accept());page.on('pageerror',e=>report.browser_errors.push(e.message));
 await page.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin===base)return route.continue();report.blocked_origins.push(u.origin);return route.abort();});
 page.on('response',r=>{if(new URL(r.url()).pathname==='/api/v1/telemetry/events/batch')pending.push((async()=>{const b=r.request().postDataJSON();expected.push(...b.events);receipts.push({status:r.status(),body:await r.json()});})());});
 const account=cfg.accounts.find(x=>x.role==='worker');
 try{
  await page.goto(base+'/?measurement=verification');await page.locator('input[autocomplete=username]').fill(account.username);await page.locator('input[type=password]').fill(account.password);await page.getByRole('button',{name:'로그인',exact:true}).click();await expect(page).toHaveURL(base+'/homepage');
  const token=await page.evaluate(()=>sessionStorage.getItem('safemate-auth-token'));const auth={Authorization:'Bearer '+token,Origin:base};
  const site=await page.request.post(base+'/api/v1/sites',{headers:{...auth,'Idempotency-Key':'guided-integration-site-1120'},data:{name:'합성 통합 시험 현장 1120'}});expect(site.status()).toBe(201);
  await page.locator('a[href="/assessment/new"]').click();
  const tabs=page.getByRole('region',{name:'작업정보 선택 입력'});await tabs.getByRole('button',{name:'화물 운반',exact:true}).click();await tabs.getByRole('button',{name:'수동 대차',exact:true}).click();await tabs.getByRole('tab',{name:'현장조건',exact:true}).click();await tabs.getByRole('button',{name:'창고 내부',exact:true}).click();await tabs.getByRole('button',{name:'보행자와 동선 겹침',exact:true}).click();await tabs.getByRole('tab',{name:'확인',exact:true}).click();
  const searchWait=page.waitForResponse(r=>r.url().endsWith('/search/risk-candidates')&&r.request().method()==='POST');await tabs.getByRole('button',{name:'이 내용으로 위험요인 검색'}).click();const search=await searchWait;expect(search.status()).toBe(200);const hits=await search.json();expect(hits.search_identity.engine).toBe('e5');
  await mark('actual_E5_search',{candidates:hits.items.length});
  const selections=page.locator('.api-candidate-group input[type=checkbox]');await selections.nth(0).check();if(await selections.count()>1)await selections.nth(1).check();
  const draftWait=page.waitForResponse(r=>r.url().endsWith('/api/v1/drafts')&&r.request().method()==='POST',{timeout:205000});const tick=Date.now();await page.getByRole('button',{name:'선택한 근거로 AI 초안 생성',exact:true}).click();const dr=await draftWait;expect(dr.status()).toBe(200);const draft=await dr.json();await mark('actual_assessment_model',{http_status:dr.status(),elapsed_ms:Date.now()-tick,candidates:draft.data.candidates.length,run_id:draft.run_id});
  const generated=page.locator('.hazard-recommendations').last().locator('input[type=checkbox]');for(let i=0;i<await generated.count();i++)await generated.nth(i).check();
  await page.getByRole('button',{name:'선택한 위험요인으로 평가표 작성',exact:true}).click();await expect(page).toHaveURL(base+'/assessment/draft');await page.getByRole('button',{name:'다음 단계',exact:true}).click();
  if(await page.locator('.risk-accordion-item').count()<2){await page.getByRole('button',{name:'위험요인 추가',exact:false}).click();await page.getByPlaceholder('추가할 위험요인을 입력해 주세요.').fill('합성 시험 수동 추가 위험');await page.getByRole('button',{name:'추가하기',exact:true}).click();}
  const risks=await page.locator('.risk-accordion-item').count();
  for(let i=0;i<risks;i++){
    const item=page.locator('.risk-accordion-item').nth(i);if(await item.locator('.risk-accordion-toggle').getAttribute('aria-expanded')!=='true')await item.locator('.risk-accordion-toggle').click();
    const adopt=item.locator('[data-telemetry-target="adopt_ai_measure"]:enabled');if(await adopt.count())await adopt.first().click();
    await item.locator('.risk-substep-next').click();
    await item.locator('.risk-level-field').nth(0).getByRole('button',{name:'중',exact:true}).click();await item.locator('.risk-level-field').nth(1).getByRole('button',{name:'하',exact:true}).click();
    await item.locator('.risk-substep-next').click();
  }
  await mark('latest_frontend_risk_substeps',{risk_items:risks});
  await page.getByRole('button',{name:'최종 검토',exact:true}).click();await expect(page.getByRole('heading',{name:'최종 검토 및 저장'})).toBeVisible();await page.locator('.confirm-save-section select').selectOption('saved');await page.getByRole('button',{name:'저장',exact:true}).click();await page.locator('.confirm-ack input').check();
  const savedWait=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/assessments'&&r.request().method()==='POST');await page.getByRole('button',{name:'확인 후 저장',exact:true}).click();const savedResponse=await savedWait;expect(savedResponse.status()).toBe(201);const saved=await savedResponse.json();report.assessment={id:saved.assessment_id,version:saved.version};await expect(page).toHaveURL(base+'/assessments');await mark('assessment_saved',{version:saved.version});
  const row=page.locator('tr').filter({has:page.locator('button[data-telemetry-target=download_assessment_excel]')}).first();
  for(const type of ['excel','csv']){const wait=page.waitForEvent('download');await row.locator('[data-telemetry-target="download_assessment_'+type+'"]').click();const file=await wait;await file.saveAs(path.join(out,'assessment.'+(type==='excel'?'xlsx':'csv')));}
  const reopened=await page.request.get(base+'/api/v1/assessments/'+saved.assessment_id,{headers:auth});expect(await reopened.json()).toEqual(saved);await mark('assessment_reopened_xlsx_csv_downloaded');
  await page.locator('a[href="/tbm"]').click();const tbm=page.locator('.tbm-reference-page');await expect(tbm.locator('#status')).toContainText('연결됨');
  const guided=page.getByRole('region',{name:'작업정보 선택 입력'});await guided.getByRole('button',{name:'화물 운반',exact:true}).click();await guided.getByRole('button',{name:'지게차',exact:true}).click();await guided.getByRole('tab',{name:'현장조건',exact:true}).click();await guided.getByRole('button',{name:'창고 내부',exact:true}).click();await guided.getByRole('button',{name:'보행자와 동선 겹침',exact:true}).click();await guided.getByRole('tab',{name:'확인',exact:true}).click();await guided.getByRole('button',{name:'이 내용으로 작업정보 반영',exact:true}).click();
  await tbm.locator('#title').fill('합성 통합 검증 TBM 1120');await tbm.locator('#date').fill('2026-11-20');await tbm.locator('#confirmed').check();await tbm.locator('[data-step-panel="1"]').getByRole('button',{name:/다음 단계/}).click();await tbm.locator('#search').click();const refs=tbm.locator('.reference:not([disabled])');await expect(refs.first()).toBeVisible();await refs.first().check();
  const previewWait=page.waitForResponse(r=>r.url().endsWith('/tbm/api/preview')&&r.request().method()==='POST',{timeout:450000});const start=Date.now();await tbm.locator('#preview').click();const response=await previewWait;expect(response.status()).toBe(200);const proposal=await response.json();expect(proposal.education_ready).toBe(true);await mark('actual_TBM_model',{elapsed_ms:Date.now()-start,education_ready:true});
  await expect(tbm.locator('[data-step-panel="3"]')).toBeVisible();
  const tbmSave=page.waitForResponse(r=>r.url().endsWith('/tbm/api/documents')&&r.request().method()==='POST');await tbm.locator('#save').click();const saveReply=await tbmSave;expect(saveReply.status()).toBe(200);const stored=await saveReply.json();report.tbm={id:stored.tbm_id,version:stored.version,measurement_context:stored.measurement_context};await expect(tbm.locator('#saved')).toContainText('저장 완료');
  const downloadWait=page.waitForEvent('download');await tbm.locator('#download').click();await (await downloadWait).saveAs(path.join(out,'tbm.pptx'));
  const reread=await page.request.get(base+'/tbm/api/documents/'+stored.tbm_id+'?version='+stored.version);expect(reread.status()).toBe(200);const restored=await reread.json();expect(restored.education).toEqual(stored.education);expect(restored.input).toEqual(stored.input);
  await tbm.getByRole('button',{name:/저장 자료 관리/}).click();await expect(page).toHaveURL(base+'/tbm-management');const card=page.locator('.management-document-card').filter({hasText:'합성 통합 검증 TBM 1120'}).first();await expect(card).toBeVisible();await card.getByRole('button',{name:'상세 보기'}).click();await mark('tbm_saved_reopened_pptx_downloaded',{version:stored.version});
  await page.locator('a[href="/homepage"]').click();await page.waitForTimeout(1600);await Promise.all(pending);
  report.unique_browser_events=new Map(expected.map(e=>[e.event_id,e])).size;report.atomic_batch_receipts=receipts.every(r=>r.status===200&&r.body.success&&r.body.atomic);expect(report.atomic_batch_receipts).toBe(true);
  await fs.writeFile(path.join(runtime,'expected-browser-events.json'),JSON.stringify([...new Map(expected.map(e=>[e.event_id,e])).values()]));
  report.completed=true;await save();console.log(JSON.stringify({completed:true,browser_events:report.unique_browser_events}));
 }catch(e){report.failure=e.message;await fs.writeFile(path.join(out,'failure-visible-text.txt'),await page.locator('body').innerText().catch(()=>''));await page.screenshot({path:path.join(out,'failure.png'),fullPage:true}).catch(()=>{});throw e;}
 finally{await Promise.allSettled(pending);await fs.writeFile(path.join(runtime,'expected-browser-events-last-attempt.json'),JSON.stringify([...new Map(expected.map(e=>[e.event_id,e])).values()]));await save();await browser.close();}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
