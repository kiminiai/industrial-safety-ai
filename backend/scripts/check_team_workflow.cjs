// Exercise only records created by this run, through the same origin opened by a teammate.
const {createRequire} = require('node:module');
const {execFileSync} = require('node:child_process');
const {randomUUID, createHash} = require('node:crypto');
const fs = require('node:fs/promises');
const path = require('node:path');

async function main() {
  const [address, frontendDir, outputDir, mode] = process.argv.slice(2);
  if (mode && mode !== '--awaiting-corpus') throw Error('Unknown assessment verification mode.');
  const awaitingCorpus = mode === '--awaiting-corpus';
  if (!address || !frontendDir || !outputDir) throw Error('Usage: node check_team_workflow.cjs URL FRONTEND_DIR OUTPUT_DIR');
  const url = new URL(address);
  const team = url.protocol === 'https:' && url.hostname.endsWith('.ts.net') && !url.port;
  const local = url.protocol === 'http:' && url.hostname === '127.0.0.1';
  if ((!team && !local) || url.pathname !== '/' || url.search || url.hash || url.username || url.password)
    throw Error('Use the team HTTPS origin or an explicit local rehearsal origin.');
  const front = path.resolve(frontendDir);
  const {chromium, expect} = createRequire(path.join(front,'package.json'))('@playwright/test');
  const id = randomUUID().slice(0,12);
  const title = '배포시험 대차 운반 '+id;
  const description = '2. 롤테이너를 통해 택배상자를 이동합니다.\n3. 장갑을 끼고 물품을 정리합니다.';
  const report = {scope: team ? 'team_https' : 'local_rehearsal', test_title:title, completed:false};
  await fs.mkdir(outputDir,{recursive:true});
  const output = await fs.mkdtemp(path.join(path.resolve(outputDir),'verification-'));
  let browser;
  let page;
  try {
    report.stage='browser_start';
    browser = await chromium.launch({channel:'chrome',headless:true});
    page = await browser.newPage({acceptDownloads:true});
    const stepEvents=[],stepErrors=[];
    // One simulated telemetry network failure must not block the business flow.
    await page.route(/\/api\/v1\/telemetry\/events(?:\/batch)?$/,route=>route.abort(),{times:1});
    page.on('response',async response=>{
      if(['/api/v1/telemetry/events','/api/v1/telemetry/events/batch'].includes(new URL(response.url()).pathname)) {
        if(response.ok()) {
          const body=response.request().postDataJSON();stepEvents.push(...(body.events || [body]));
        }
        else stepErrors.push(response.status());
      }
    });
    page.setDefaultTimeout(20000);
    const get = async route => {
      const response = await page.request.get(url.origin+route,{maxRedirects:0});
      expect(response.status()).toBe(200);
      return response.json();
    };
    const button = name => page.getByRole('button',{name,exact:true});
    const label = name => page.getByLabel(name,{exact:true});
    async function submit(name, method, route, status) {
      const received = page.waitForResponse(r => r.url() === url.origin+route && r.request().method() === method,
                                            {timeout:195000});
      await button(name).click();
      const response = await received;
      expect(response.status()).toBe(status);
      if (team) expect(await response.headerValue('x-team-request-id')).toBeTruthy();
      return response.json();
    }
    async function download(doc) {
      const waiting = page.waitForEvent('download');
      const received = page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/education.pptx') && r.request().method()==='GET');
      await page.getByRole('button',{name:/^(↓ )?PPTX 다운로드$/}).click();
      const file = await waiting;
      const response = await received;
      expect(response.status()).toBe(200);
      const template = await response.headerValue('x-tbm-template');
      if(caps.tbm_preparation.pptx_template)expect(template).toBe(caps.tbm_preparation.pptx_template);
      const name = 'tbm-education-v'+doc.version+'.pptx';
      expect(file.suggestedFilename()).toBe(name);
      const saved = path.join(output,name);
      await file.saveAs(saved);
      const count = execFileSync(process.env.SAFEMATE_TEST_PYTHON || 'python',
        ['-m','scripts.check_tbm_download',saved],{cwd:path.resolve(__dirname,'..'),
          input:Buffer.from(JSON.stringify(doc)),encoding:'utf8'});
      return {version:doc.version, template, slides:Number(count.trim()), file:name,
              sha256:createHash('sha256').update(await fs.readFile(saved)).digest('hex')};
    }
    report.stage='connection';
    const response = await page.goto(url.origin+'/?measurement=verification',{timeout:15000});
    expect(response.status()).toBe(200);
    expect(new URL(page.url()).origin).toBe(url.origin);
    if (team) expect(await response.headerValue('x-team-request-id')).toBeTruthy();
    const caps = await get('/api/v1/capabilities');
    expect(caps.storage).toBe('mysql');
    expect(caps.search_connected).toBe(!awaitingCorpus);
    if (!awaitingCorpus) expect(caps.search.engine).toBe('e5');
    report.assessment_entry = awaitingCorpus ? 'manual_awaiting_corpus' : 'e5_draft';
    expect(caps.tbm_preparation.request_adaptation).toBe(true);
    expect(caps.tbm_preparation.pptx).toBe(true);
    report.backend_commit=caps.backend_commit || null;
    const workspace=await get('/api/v1/workspace');
    expect(workspace.contract).toBe('workspace-v1');
    const inbox=await get(workspace.notifications.inbox_url);
    expect(inbox.total).toBeGreaterThanOrEqual(inbox.items.length);
    if(workspace.administrator.available){
      const overview=await get(workspace.administrator.overview_url);
      const incomplete=await get(overview.incomplete_url+'?limit=1');
      expect(overview.assessment_counts.draft).toBe(incomplete.total);
    }
    const events=await page.request.get(url.origin+'/api/v1/notifications/events?once=true',{headers:{'Last-Event-ID':'0'}});
    expect(events.status()).toBe(200);
    expect(events.headers()['content-type']).toContain('text/event-stream');
    report.access_backend={workspace:true,inbox:true,sse:true,overview:workspace.administrator.available,
      notifications_sent:false,administrator_notification_ui_added:false};
    // Newer UI has a display-only login. Do not invent credentials or label
    // a direct workflow route as a successful server-authenticated login.
    if (await page.locator('form.login-form').count()) {
      report.login_ui='frontend_environment_comparison; server_auth_not_connected';
      await page.goto(url.origin+'/homepage?measurement=verification');
    }
    report.stage='assessment';
    await button('작성 시작').click();
    await expect(page.locator('textarea').first()).toBeVisible();
    const modern=await page.locator('.chat-site-area .site-toggle').count()>0;
    if(modern)await page.locator('.chat-site-area .site-toggle').click();
    await (modern?page.getByPlaceholder('새 현장명',{exact:true}):label('새 현장명')).fill(title);
    const site = await submit('현장 등록','POST','/api/v1/sites',201);
    if(modern) {
      await expect(page.locator('.chat-site-area .site-toggle')).toContainText(title);
      // Unlabelled input reproduces the reported title + full text duplication.
      await page.locator('.chat-input-area textarea').fill(title+'\n'+description);
    } else {
      await expect(label('현장')).toHaveValue(site.site_id);
      await label('작업명').fill(title);
      await label('작업 내용').fill('물류 창고에서 수동 운반 대차로 물품을 운반합니다. 작업자 충돌과 물품 낙하를 확인하는 시험입니다.');
    }
    async function selectDraft() {
      report.stage='search';
      const results = await submit(modern?'전송':'위험요인 검색','POST','/api/v1/search/risk-candidates',200);
      expect(results.search_identity.engine).toBe('e5');
      await expect(page.getByRole('heading',{name:modern?'추천 위험요인':/^위험요인 검색 결과/})).toBeVisible();
      const source = results.items[0];
      const bundle=source.evidence_bundle;
      expect(bundle.approved).toBe(false);expect(bundle.human_review_required).toBe(true);
      expect(bundle.draft).toEqual({current_measure:null,additional_measure:null,llm_suggestion:null});
      const documents=new Map(source.supporting_documents.map(d=>[d.document_id,d]));
      for(const [field,original] of [['current_measure_candidates','current_measure'],['additional_measure_candidates','additional_measure']]){
        for(const measure of bundle[field]){
          const doc=documents.get(measure.document_id);
          expect(measure.text).toBe(doc.metadata[original]);
          expect(measure.source_records).toEqual(doc.source_records);
          expect(measure.citation_chunk_id).toBe(doc.citation_chunk_id);
        }
      }
      report.analyst_evidence_bundle_verified=true;
      expect(source?.citation_chunk_id).toEqual(expect.any(String));
      expect(source.citation_chunk_id).toBeTruthy();
      expect(source.evidence.chunk_id).toBe(source.citation_chunk_id);
      await (modern?page.locator('.api-candidate-group input[type="checkbox"]').first():label('후보 1 대표 근거 선택')).check();
      report.stage='draft';
      const draft = await submit('선택한 근거로 AI 초안 생성','POST','/api/v1/drafts',200);
      const candidate = draft.data.candidates[0];
      expect(candidate?.citation_chunk_ids).toEqual([source.citation_chunk_id]);
      const draftSection = page.locator(modern?'.hazard-recommendations':'section').filter({
        has: page.getByRole('heading',{name:modern?'AI 위험성평가 초안':'초안에서 사용할 위험요인 선택',exact:true})
      });
      await draftSection.getByRole('checkbox').first().check();
      const review = await submit(modern?'선택한 위험요인으로 평가표 작성':'선택한 초안 검토·작성','POST','/api/v1/drafts/'+draft.run_id+'/assessment-preview',200);
      expect(review.review.items[0].citation_chunk_ids).toEqual([source.citation_chunk_id]);
      report.generated_proposal_count=review.review.items[0].proposed_reduction_measures.length;
      report.review=review.review.items[0];
      return {hazard:candidate.hazard, runId:draft.run_id, citationId:source.citation_chunk_id};
    }
    let selection;
    if (awaitingCorpus) {
      await button('위험요인 직접 작성').click();
      selection = {hazard:'배포시험용 대차 충돌',runId:null};
      await label('위험요인').fill(selection.hazard);
    } else {
      selection = await selectDraft();
    }
    if(modern) {
      await expect(label('작업 내용')).toHaveValue(description);
      await expect(label('작업명')).toHaveValue(title);
      await label('작업 내용').scrollIntoViewIfNeeded();
      await page.screenshot({path:path.join(output,'new-draft-no-duplicate.png'),fullPage:true});
      report.new_draft_description_verified=true;
      await button('다음 단계').click();
    }
    if (report.review) {
      const panel=page.locator('details.api-reference').filter({has:page.locator('summary',{hasText:'AI 제안 · 참고 근거 보기'})});
      await panel.locator('summary').click();
      for(const measure of report.review.proposed_reduction_measures) await expect(panel).toContainText(measure);
      for(const evidence of report.review.evidence) await expect(panel).toContainText(evidence.text);
      report.generated_proposals_and_evidence_visible=true;
      delete report.review;
    }
    const currentMeasure = page.getByRole('textbox',{name:/^(현재 안전보건조치|현재 시행 중인 조치)$/});
    await expect(currentMeasure).toHaveValue('');
    await currentMeasure.fill('시험 입력 · 통행로 구분');
    if(modern) {
      await button('이전 단계').click();await button('다음 단계').click();
      await expect(currentMeasure).toHaveValue('시험 입력 · 통행로 구분');
    }
    report.stage='save_assessment';
    await button('최종 검토').click();
    await page.getByRole('combobox',{name:/저장 상태/}).selectOption('saved');
    const modalSave = await button('입력 누락 확인').count() === 0;
    async function acknowledgeSave() {
      await button(modalSave?'서버에 저장':'입력 누락 확인').click();
      await page.getByLabel(modalSave?'확인사항을 검토했으며 저장 내용을 확인했습니다.':'확인사항을 검토했습니다.',{exact:true}).check();
    }
    await acknowledgeSave();
    if(modern) {
      await page.route(url.origin+'/api/v1/assessments',route=>route.fulfill({status:503,
        headers:{'Content-Type':'application/json','X-Team-Request-ID':'synthetic-save-failure'},
        body:JSON.stringify({error:{code:'SYNTHETIC_SAVE_FAILURE',message:'합성 저장 실패 시험'}})}),{times:1});
      await submit(modalSave?'확인 후 저장':'서버에 저장','POST','/api/v1/assessments',503);
      await expect(page.getByRole('alert')).toContainText('합성 저장 실패 시험');
      expect(stepEvents.some(e=>e.flow_id==='assessment'&&e.event_type==='flow_complete')).toBe(false);
      report.simulated_save_failure_preserved_input=true;
    }
    const assessment = await submit(modalSave?'확인 후 저장':'서버에 저장','POST','/api/v1/assessments',201);
    expect(assessment.title).toBe(title);
    report.assessment_id=assessment.assessment_id;
    const stored = await get('/api/v1/assessments/'+assessment.assessment_id+'/revisions/'+assessment.version);
    expect(stored.document_state).toBe('saved');
    if(modern)expect(stored.tasks[0].description).toBe(description);
    const risk = stored.tasks[0].risk_items[0];
    expect(risk.current_measures).toBe('시험 입력 · 통행로 구분');
    expect(risk.hazard).toBe(selection.hazard);
    expect(risk.origin_run_id).toBe(selection.runId);
    if (selection.runId) {
      const savedDraft = await get('/api/v1/drafts/'+selection.runId);
      expect(savedDraft.status).toBe('succeeded');
      expect(savedDraft.evidence.map(e=>e.chunk_id)).toEqual([selection.citationId]);
      report.search_engine='e5';
      report.saved_draft_id=selection.runId;
      report.selected_citation_verified=true;
      const sources=await get('/api/v1/drafts/'+selection.runId+'/source-measures');
      expect(sources.model_called).toBe(false);
      expect(sources.assessment_modified).toBe(false);
      expect(sources.items.map(row=>row.evidence.chunk_id)).toEqual(savedDraft.evidence.map(e=>e.chunk_id));
      for(const row of sources.items){
        if(row.catalog_id){
          const original=await get('/api/v1/hazards/'+row.catalog_id);
          expect(row.source_current_measures).toBe(original.current_measures);
          expect(row.source_additional_measures).toBe(original.additional_measures);
        }
      }
      report.source_measure_fields_verified=true;
    }
    if(modern) {
      report.stage='excel';
      const row=page.getByRole('row').filter({hasText:title});
      const waiting=page.waitForEvent('download');
      await row.getByRole('button',{name:'Excel',exact:true}).click();
      const file=await waiting,saved=path.join(output,'assessment.xlsx');await file.saveAs(saved);
      const checked=execFileSync(process.env.SAFEMATE_TEST_PYTHON||'python',['-X','utf8','-c',
        'import sys,json,openpyxl; w=openpyxl.load_workbook(sys.argv[1],read_only=True); values=[str(v) for s in w for row in s.values for v in row if v is not None]; expected=json.load(sys.stdin); assert all(any(v in cell for cell in values) for v in expected); print("verified")',saved],
        {input:JSON.stringify([title,risk.hazard,risk.current_measures,...(modern?[description]:[])]),encoding:'utf8'});
      expect(checked.trim()).toBe('verified');report.excel_content_verified=true;
    }
    report.stage='tbm';
    await page.goto(url.origin+'/tbm');
    await label('현장').selectOption(site.site_id);
    await label('자료 제목').fill(title+' 교육');
    const wizard=await page.locator('.tbm-wizard-form').count()>0;
    if(wizard)await page.getByRole('button',{name:/^다음 단계/}).click();
    await label('당일 작업 내용').fill('배포시험용 작업 전 대화');
    await label('참고할 저장 평가표').selectOption(assessment.assessment_id);
    const tbm = await submit(wizard?'교육자료 준비하기 →':'TBM 준비 정보 저장','POST','/api/v1/tbm/preparations',201);
    report.tbm_id=tbm.tbm_id;
    const route='/api/v1/tbm/preparations/'+tbm.tbm_id;
    const initial = await submit('교육자료 템플릿 구성','POST',route+'/education',200);
    report.exports=[await download(initial)];
    report.stage='format';
    await label('원하는 구성').fill('평가표의 위험요인과 현재 조치를 먼저 보여주고 끝에는 작업자에게 물어볼 질문을 넣어 줘.');
    const preview = await submit('변경안 미리보기','POST',route+'/education/adapt-preview',200);
    expect(preview.actions).toEqual(['risk_controls','crew_questions']);
    expect((await get(route)).version).toBe(initial.version);
    const changed = await submit('확인한 변경안 저장','PUT',route+'/education',200);
    expect(changed.version).toBe(initial.version+1);
    expect(changed.education.sections).toEqual(preview.sections);
    expect(changed.education.sections[0].text).toContain(risk.hazard);
    expect(changed.education.sections[0].text).toContain('시험 입력 · 통행로 구분');
    expect(changed.education.sections[0].reference_ids).toEqual(['assessment:'+assessment.assessment_id+':v'+assessment.version]);
    expect(changed.education.sections.at(-1).title).toBe('작업자에게 묻기');
    expect((await get(route+'/revisions/'+initial.version)).education).toEqual(initial.education);
    expect((await get(route)).education).toEqual(changed.education);
    report.exports.push(await download(changed));
    if(modern) {
      report.stage='telemetry';
      await expect.poll(()=>stepEvents.some(e=>e.flow_id==='tbm'&&e.event_type==='flow_complete'),{timeout:15000}).toBe(true);
      const attempts=[...new Set(stepEvents.map(e=>e.attempt_id))];
      const stamp=Math.floor(Date.now()/1000),recorded=[];
      const flowVersions=[...new Set(stepEvents.map(e=>e.flow_version))];
      for(const version of flowVersions) {
        let after=0;
        do {
          const result=await get('/api/v1/admin/telemetry/events?from_ts='+(stamp-3600)+'&to_ts='+(stamp+60)+'&limit=1000&flow_version='+encodeURIComponent(version)+'&after='+after);
          recorded.push(...result.items.filter(e=>attempts.includes(e.attempt_id)));after=result.next_after;
        }while(after!==null);
      }
      expect(stepErrors).toEqual([]);
      for(const flow of ['assessment','tbm']) {
        const descriptive=flow==='assessment'&&flowVersions.some(v=>v.startsWith('assessment-v2-'));
        const steps=descriptive?['task_input','hazard_search','draft_review','assessment_review']:['a','b','c','d'];
        expect([...new Set(recorded.filter(e=>e.flow_id===flow&&e.event_type==='step_enter').map(e=>e.step_id))]).toEqual(expect.arrayContaining(steps));
        expect(recorded.some(e=>e.flow_id===flow&&e.step_id===steps.at(-1)&&e.event_type==='flow_complete')).toBe(true);
      }
      expect(recorded.some(e=>e.step_id==='excel'&&e.event_type==='step_complete')).toBe(true);
      expect(recorded.some(e=>e.event_type==='error'&&e.error_code==='SYNTHETIC_SAVE_FAILURE')).toBe(true);
      expect(recorded.every(e=>e.active_ms<=e.elapsed_ms&&e.wait_ms<=e.elapsed_ms)).toBe(true);
      report.telemetry={browser_to_database_verified:true,events:recorded.length,groups:'verification',
        ui_versions:[...new Set(recorded.map(e=>e.ui_version))],automatic_customer_dropout_inference:false};
      const summary=await get('/api/v1/admin/telemetry/events/summary?from_ts='+(stamp-3600)+'&to_ts='+(stamp+60));
      expect(summary.duration_basis).toBe('last_event_index_per_visit_in_window');
      expect(summary.items.every(row=>row.reported_active_ms<=row.reported_elapsed_ms)).toBe(true);
      if(flowVersions.some(v=>v.startsWith('assessment-v2-'))) {
        expect(recorded.some(e=>e.event_type==='page_enter'&&e.page_id==='assessment_draft')).toBe(true);
        expect(summary.buttons.some(row=>row.target==='save_assessment'&&row.click_count>0)).toBe(true);
      }
      report.telemetry.event_summary_api_verified=true;
    }
    report.stage='complete';
    report.completed=true;
  } finally {
    if(page && !report.completed){
      report.last_url=page.url();
      await page.screenshot({path:path.join(output,'last-screen.png'),fullPage:true}).catch(()=>{});
    }
    await fs.writeFile(path.join(output,'verification.json'),JSON.stringify(report,null,2));
    console.log(JSON.stringify({output, ...report}));
    if (browser) await browser.close();
  }
}
main().catch(err=>{console.error(err.message);process.exitCode=1;});
