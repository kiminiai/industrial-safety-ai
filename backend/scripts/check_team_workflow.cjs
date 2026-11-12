// Exercise only records created by this run, through the same origin opened by a teammate.
const {createRequire} = require('node:module');
const {execFileSync} = require('node:child_process');
const {randomUUID, createHash} = require('node:crypto');
const fs = require('node:fs/promises');
const path = require('node:path');

async function main() {
  const [address, frontendDir, outputDir] = process.argv.slice(2);
  if (!address || !frontendDir || !outputDir) throw Error('Usage: node check_team_workflow.cjs URL FRONTEND_DIR OUTPUT_DIR');
  const url = new URL(address);
  const team = url.protocol === 'https:' && url.hostname.endsWith('.ts.net') && !url.port;
  const local = url.protocol === 'http:' && url.hostname === '127.0.0.1';
  if ((!team && !local) || url.pathname !== '/' || url.search || url.hash || url.username || url.password)
    throw Error('Use the team HTTPS origin or an explicit local rehearsal origin.');
  const front = path.resolve(frontendDir);
  const {chromium, expect} = createRequire(path.join(front,'package.json'))('@playwright/test');
  const id = randomUUID().slice(0,12);
  const title = '배포시험 '+id;
  const report = {scope: team ? 'team_https' : 'local_rehearsal', test_title:title, completed:false};
  await fs.mkdir(outputDir,{recursive:true});
  const output = await fs.mkdtemp(path.join(path.resolve(outputDir),'verification-'));
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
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
        [path.join(front,'tests/check-tbm-pptx.py'),saved],{input:Buffer.from(JSON.stringify(doc)),encoding:'utf8'});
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
    expect(caps.search.engine).toBe('e5');
    expect(caps.tbm_preparation.request_adaptation).toBe(true);
    expect(caps.tbm_preparation.pptx).toBe(true);
    report.backend_commit=caps.backend_commit || null;
    report.stage='assessment';
    await button('작성 시작').click();
    await label('새 현장명').fill(title);
    const site = await submit('현장 등록','POST','/api/v1/sites',201);
    await expect(label('현장')).toHaveValue(site.site_id);
    await label('작업명').fill(title);
    await label('작업 내용').fill('서버 배포 검증용 대차 운반 사례');
    await button('위험요인 직접 작성').click();
    await label('위험요인').fill('배포시험용 대차 충돌');
    await label('현재 안전보건조치').fill('시험 입력 · 통행로 구분');
    await button('최종 검토').click();
    await label('저장 상태').selectOption('saved');
    await button('입력 누락 확인').click();
    await page.getByLabel('확인사항을 검토했습니다.').check();
    const assessment = await submit('서버에 저장','POST','/api/v1/assessments',201);
    expect(assessment.title).toBe(title);
    report.assessment_id=assessment.assessment_id;
    const stored = await get('/api/v1/assessments/'+assessment.assessment_id+'/revisions/'+assessment.version);
    expect(stored.document_state).toBe('saved');
    expect(stored.tasks[0].risk_items[0].current_measures).toBe('시험 입력 · 통행로 구분');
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
    expect(changed.education.sections[0].text).toContain('시험 입력 · 통행로 구분');
    expect(changed.education.sections[0].reference_ids).toEqual(['assessment:'+assessment.assessment_id+':v'+assessment.version]);
    expect(changed.education.sections.at(-1).title).toBe('작업자에게 묻기');
    expect((await get(route+'/revisions/'+initial.version)).education).toEqual(initial.education);
    expect((await get(route)).education).toEqual(changed.education);
    report.exports.push(await download(changed));
    report.stage='complete';
    report.completed=true;
  } finally {
    await browser.close();
    await fs.writeFile(path.join(output,'verification.json'),JSON.stringify(report,null,2));
    console.log(JSON.stringify({output, ...report}));
  }
}
main().catch(err=>{console.error(err.message);process.exitCode=1;});
