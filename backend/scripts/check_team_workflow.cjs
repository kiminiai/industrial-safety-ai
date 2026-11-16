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
  const report = {scope: team ? 'team_https' : 'local_rehearsal', test_title:title, completed:false};
  await fs.mkdir(outputDir,{recursive:true});
  const output = await fs.mkdtemp(path.join(path.resolve(outputDir),'verification-'));
  let browser;
  try {
    report.stage='browser_start';
    browser = await chromium.launch({channel:'chrome',headless:true});
    const page = await browser.newPage({acceptDownloads:true});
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
      await button('PPTX 다운로드').click();
      const file = await waiting;
      const name = 'tbm-education-v'+doc.version+'.pptx';
      expect(file.suggestedFilename()).toBe(name);
      const saved = path.join(output,name);
      await file.saveAs(saved);
      const count = execFileSync(process.env.SAFEMATE_TEST_PYTHON || 'python',
        ['-m','scripts.check_tbm_download',saved],{cwd:path.resolve(__dirname,'..'),
          input:Buffer.from(JSON.stringify(doc)),encoding:'utf8'});
      return {version:doc.version, slides:Number(count.trim()), file:name,
              sha256:createHash('sha256').update(await fs.readFile(saved)).digest('hex')};
    }
    report.stage='connection';
    const response = await page.goto(url.origin,{timeout:15000});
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
    report.stage='assessment';
    await button('작성 시작').click();
    await label('새 현장명').fill(title);
    const site = await submit('현장 등록','POST','/api/v1/sites',201);
    await expect(label('현장')).toHaveValue(site.site_id);
    await label('작업명').fill(title);
    await label('작업 내용').fill('물류 창고에서 수동 운반 대차로 물품을 운반합니다. 작업자 충돌과 물품 낙하를 확인하는 시험입니다.');
    async function selectDraft() {
      report.stage='search';
      const results = await submit('위험요인 검색','POST','/api/v1/search/risk-candidates',200);
      expect(results.search_identity.engine).toBe('e5');
      await expect(page.getByRole('heading',{name:/^위험요인 검색 결과/})).toBeVisible();
      const source = results.items[0];
      expect(source?.citation_chunk_id).toEqual(expect.any(String));
      expect(source.citation_chunk_id).toBeTruthy();
      expect(source.evidence.chunk_id).toBe(source.citation_chunk_id);
      await label('후보 1 대표 근거 선택').check();
      report.stage='draft';
      const draft = await submit('선택한 근거로 AI 초안 생성','POST','/api/v1/drafts',200);
      const candidate = draft.data.candidates[0];
      expect(candidate?.citation_chunk_ids).toEqual([source.citation_chunk_id]);
      const draftSection = page.locator('section').filter({
        has: page.getByRole('heading',{name:'초안에서 사용할 위험요인 선택',exact:true})
      });
      await draftSection.getByRole('checkbox').first().check();
      const review = await submit('선택한 초안 검토·작성','POST','/api/v1/drafts/'+draft.run_id+'/assessment-preview',200);
      expect(review.review.items[0].citation_chunk_ids).toEqual([source.citation_chunk_id]);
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
    await expect(label('현재 안전보건조치')).toHaveValue('');
    await label('현재 안전보건조치').fill('시험 입력 · 통행로 구분');
    report.stage='save_assessment';
    await button('최종 검토').click();
    await label('저장 상태').selectOption('saved');
    await button('입력 누락 확인').click();
    await page.getByLabel('확인사항을 검토했습니다.').check();
    const assessment = await submit('서버에 저장','POST','/api/v1/assessments',201);
    expect(assessment.title).toBe(title);
    report.assessment_id=assessment.assessment_id;
    const stored = await get('/api/v1/assessments/'+assessment.assessment_id+'/revisions/'+assessment.version);
    expect(stored.document_state).toBe('saved');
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
    }
    report.stage='tbm';
    await page.goto(url.origin+'/tbm');
    await label('현장').selectOption(site.site_id);
    await label('자료 제목').fill(title+' 교육');
    await label('당일 작업 내용').fill('배포시험용 작업 전 대화');
    await label('참고할 저장 평가표').selectOption(assessment.assessment_id);
    const tbm = await submit('TBM 준비 정보 저장','POST','/api/v1/tbm/preparations',201);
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
    report.stage='complete';
    report.completed=true;
  } finally {
    await fs.writeFile(path.join(output,'verification.json'),JSON.stringify(report,null,2));
    console.log(JSON.stringify({output, ...report}));
    if (browser) await browser.close();
  }
}
main().catch(err=>{console.error(err.message);process.exitCode=1;});
