const {chromium, expect} = require('@playwright/test');
const {createHash} = require('node:crypto');
const {execFileSync} = require('node:child_process');
const fs = require('node:fs/promises');
const path = require('node:path');
(async () => {
    const root = path.resolve(__dirname, '../..'),
        out = path.join(root, 'output', process.env.SAFEMATE_TEST_OUTPUT || 'screen-integration-1111');
    await fs.mkdir(out, {recursive: true});
    const uiUrl = process.env.SAFEMATE_UI_URL || 'http://127.0.0.1:5173';
    const browser = await chromium.launch({channel: 'chrome', headless: true});
    const page = await browser.newPage({viewport: {width: 1280, height: 900}, acceptDownloads: true});
    page.setDefaultTimeout(20000);
    page.on('response', r => {
        if (r.url().includes('/api/v1/')) console.log(r.status(), new URL(r.url()).pathname);
    });
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const expectedEngine = process.env.SAFEMATE_EXPECT_SEARCH || 'bm25';
    const report = {
        actual_frontend: true,
        actual_mysql: true,
        actual_bm25: false,
        actual_e5: false,
        actual_local_llm: true,
        source: process.env.SAFEMATE_TEST_DATA_KIND || 'operator-selected',
        expert_safety_validated: false
    };

    async function openHome() {
        await page.goto(uiUrl);
        await expect(page.getByRole('button', {name: '작성 시작'})).toBeVisible();
    }

    try {
        const capsResponse = await page.request.get(uiUrl + '/api/v1/capabilities');
        expect(capsResponse.status()).toBe(200);
        const caps = await capsResponse.json();
        expect(caps.storage).toBe('mysql');
        expect(caps.search.engine).toBe(expectedEngine);
        report.actual_bm25 = expectedEngine === 'bm25';
        report.actual_e5 = expectedEngine === 'e5';
        report.search_identity = caps.search;
        await openHome();
        await page.getByRole('button', {name: '작성 시작'}).click();
        await page.getByLabel('작성자 이름').fill('통합 검증');
        const siteName = '통합 검증 현장 ' + Date.now();
        await page.getByLabel('새 현장명', {exact: true}).fill(siteName + ' 임시');
        await page.getByRole('button', {name: '현장 등록', exact: true}).click();
        await expect(page.getByLabel('현장', {exact: true}).locator('option:checked')).toHaveText(siteName + ' 임시');
        await page.getByRole('button', {name: '선택한 현장 수정'}).click();
        await page.getByLabel('현장명 수정').fill(siteName);
        await page.getByRole('button', {name: '현장 변경 저장'}).click();
        await expect(page.getByLabel('현장', {exact: true}).locator('option:checked')).toHaveText(siteName);
        const title = '통합검증 대차 운반 ' + Date.now();
        await page.getByLabel('작업명', {exact: true}).fill(title);
        await page.getByLabel('작업 내용', {exact: true}).fill('물류 창고에서 수동 운반 대차로 물품을 운반합니다. 운반 중 작업자와 충돌하거나 물품이 낙하할 위험을 확인합니다.');
        await page.getByLabel('확인한 작업조건').fill('통합 동작 시험용 입력이며 실제 작업 실시 기록이 아님');
        const groupedResponse = expectedEngine === 'e5' ? page.waitForResponse(r => r.url().endsWith('/api/v1/search/risk-candidates') && r.request().method() === 'POST') : null;
        await page.getByRole('button', {name: '위험요인 검색', exact: true}).click();
        if (groupedResponse) {
            const response = await groupedResponse;
            expect(response.status()).toBe(200);
            const body = await response.json();
            expect(body.search_identity.engine).toBe('e5');
            expect(body.counts.raw_pool_k).toBe(20);
            expect(body.items.length).toBeGreaterThan(0);
            expect(body.items.length).toBeLessThanOrEqual(5);
            report.candidate_counts = body.counts;
            report.first_candidate = {
                document_id: body.items[0].document_id,
                citation_chunk_id: body.items[0].citation_chunk_id
            };
            await fs.writeFile(path.join(out, 'search-response.json'), JSON.stringify(body, null, 2));
        }
        const searchHeading = page.getByRole('heading', {name: /^위험요인 검색 결과/});
        await expect(searchHeading).toBeVisible();
        if (caps.clarification?.available && expectedEngine === 'e5' && report.source === 'synthetic') {
            const firstPick = page.locator('.hazard-card input[type=checkbox]').first();
            await firstPick.check();
            await page.getByRole('button', {name: '작업조건 확인 질문'}).click();
            await page.getByLabel('확인한 답변').fill('건너뛸 답변');
            await page.getByRole('button', {name: '건너뛰기'}).click();
            await expect(firstPick).toBeChecked();
            await expect(page.getByLabel('확인한 작업조건')).not.toHaveValue(/건너뛸 답변/);
            await page.getByRole('button', {name: '작업조건 확인 질문'}).click();
            await page.getByLabel('확인한 답변').fill('시험용 수동 대차');
            await page.getByRole('button', {name: '확인한 답변을 작업조건에 반영'}).click();
            await expect(searchHeading).toHaveCount(0);
            const next = page.waitForResponse(r => r.url().endsWith('/api/v1/search/risk-candidates') && r.request().method() === 'POST');
            await page.getByRole('button', {name: '위험요인 검색', exact: true}).click();
            const response = await next;
            expect(response.request().postDataJSON().query).toContain('사용 장비 또는 운반 방법 · 시험용 수동 대차');
            const result = await response.json();
            expect(result.search_identity.engine).toBe('e5');
            report.first_candidate = {
                document_id: result.items[0].document_id,
                citation_chunk_id: result.items[0].citation_chunk_id
            };
            report.candidate_counts = result.counts;
            await fs.writeFile(path.join(out, 'search-response.json'), JSON.stringify(result, null, 2));
            await expect(firstPick).not.toBeChecked();
            report.work_condition_refinement = true;
        }
        await page.locator('.hazard-card input[type=checkbox]').first().check();
        await page.screenshot({path: path.join(out, '01-search.png'), fullPage: true});
        await page.getByRole('button', {name: '선택한 근거로 AI 초안 생성', exact: true}).click();
        await Promise.race([page.getByRole('heading', {name: '초안에서 사용할 위험요인 선택'}).waitFor({timeout: 200000}), page.getByRole('alert').waitFor({timeout: 200000}).then(async () => {
            throw new Error(await page.getByRole('alert').innerText());
        })]);
        const heading = page.getByRole('heading', {name: '초안에서 사용할 위험요인 선택'});
        await heading.locator('..').locator('input[type=checkbox]').first().check();
        await page.getByRole('button', {name: '선택한 초안 검토·작성'}).click();
        await expect(page.getByRole('heading', {name: '안전보건조치 및 위험성 수준 입력'})).toBeVisible();
        await expect(page.getByLabel('현재 안전보건조치', {exact: true})).toHaveValue('');
        await expect(page.getByLabel('추가 위험 감소 대책', {exact: true})).toHaveValue('');
        await page.getByLabel('현재 안전보건조치', {exact: true}).fill('통합 시험에서 사용자가 입력한 현재 조치');
        await page.getByLabel('추가 위험 감소 대책', {exact: true}).fill('통합 시험에서 검토한 대책');
        await page.getByLabel('현재 위험성 수준', {exact: true}).selectOption('중');
        await page.getByLabel('개선 후 위험성 수준', {exact: true}).selectOption('하');
        await page.getByLabel('담당자', {exact: true}).fill('시험 담당');
        await page.getByLabel('담당부서', {exact: true}).fill('개발 시험');
        await page.getByLabel('평가일', {exact: true}).fill('2026-11-11');
        await page.getByLabel('개선 예정일', {exact: true}).fill('2026-11-12');
        await page.getByRole('button', {name: '최종 검토', exact: true}).click();
        await page.getByLabel('저장 상태').selectOption('saved');
        await page.getByRole('button', {name: '입력 누락 확인', exact: true}).click();
        await page.getByLabel('확인사항을 검토했습니다.').check();
        await page.screenshot({path: path.join(out, '02-review.png'), fullPage: true});
        await page.getByRole('button', {name: '서버에 저장', exact: true}).click();
        await expect(page.getByText('서버에 저장했습니다. 버전 1')).toBeVisible();
        await page.getByLabel('검색어').fill(title);
        const row = page.getByRole('row').filter({has: page.getByRole('button', {name: title, exact: true})});
        await expect(row).toBeVisible();
        for (const type of ['Excel', 'CSV']) {
            const waiting = page.waitForEvent('download');
            await row.getByRole('button', {name: type + ' 다운로드', exact: true}).click();
            const d = await waiting;
            const p = path.join(out, d.suggestedFilename());
            await d.saveAs(p);
            const b = await fs.readFile(p);
            if (type === 'Excel') expect(b.subarray(0, 2).toString()).toBe('PK'); else expect(b.toString('utf8')).toContain('통합 시험에서 검토한 대책');
        }
        await row.getByRole('button', {name: title, exact: true}).click();
        await expect(page.getByLabel('현재 안전보건조치', {exact: true})).toHaveValue('통합 시험에서 사용자가 입력한 현재 조치');
        await page.getByLabel('현재 안전보건조치', {exact: true}).fill('수정 후 현재 조치');
        await page.getByRole('button', {name: '최종 검토', exact: true}).click();
        await page.getByRole('button', {name: '입력 누락 확인', exact: true}).click();
        await page.getByLabel('확인사항을 검토했습니다.').check();
        await page.getByRole('button', {name: '서버에 저장', exact: true}).click();
        await expect(page.getByText('서버에 저장했습니다. 버전 2')).toBeVisible();
        await page.screenshot({path: path.join(out, '03-server-list.png'), fullPage: true});
        const stored = await page.evaluate(() => ({
            assessments: localStorage.getItem('assessments'),
            notifications: localStorage.getItem('notifications')
        }));
        expect(stored).toEqual({assessments: null, notifications: null});
        await openHome();
        await page.getByRole('button', {name: '목록 조회', exact: true}).click();
        await page.getByLabel('검색어').fill(title);
        await expect(page.getByRole('button', {name: title, exact: true})).toBeVisible();
        report.saved_title = title;
        report.reload_persistence = true;
        report.server_version = 2;
        report.downloads = ['xlsx', 'csv'];
        await page.getByRole('link', {name: title + ' 수정 이력', exact: true}).click();
        await expect(page.getByLabel('이전 버전')).toHaveValue('1');
        await expect(page.getByLabel('이후 버전')).toHaveValue('2');
        const comparison = page.getByRole('region', {name: '비교 결과'});
        await expect(comparison.getByText('통합 시험에서 사용자가 입력한 현재 조치', {exact: true})).toBeVisible();
        await expect(comparison.getByText('수정 후 현재 조치', {exact: true})).toBeVisible();
        await page.reload();
        await expect(comparison.getByText('수정 후 현재 조치', {exact: true})).toBeVisible();
        await page.screenshot({path: path.join(out, '05-revision-history.png'), fullPage: true});
        report.revision_comparison = true;
        await page.getByRole('link', {name: /평가표 목록/}).last().click();
        const finalRow = page.getByRole('row').filter({has: page.getByRole('button', {name: title, exact: true})});
        for (const type of ['Excel', 'CSV']) {
            const waiting = page.waitForEvent('download');
            await finalRow.getByRole('button', {name: type + ' 다운로드', exact: true}).click();
            const d = await waiting;
            expect(d.suggestedFilename()).toContain('v2');
            await d.saveAs(path.join(out, d.suggestedFilename()));
        }
        await page.getByRole('link', {name: title + ' 저장본 현장 검토', exact: true}).click();
        await page.getByText('초안 1의 전체 제안과 인용 원문 보기', {exact: true}).click();
        const citation = page.locator('.study-source details summary').first();
        await expect(citation).toBeVisible();
        await citation.click();
        await expect(page.locator('.study-original').first()).not.toBeEmpty();
        if (report.work_condition_refinement) {
            await expect(page.getByText(/사용 장비 또는 운반 방법 · 시험용 수동 대차/).filter({visible: true}).first()).toBeVisible();
        }
        await page.locator('.study-original').first().scrollIntoViewIfNeeded();
        await page.screenshot({path: path.join(out, '06-original-citation.png')});
        report.reviewed_revision_path = new URL(page.url()).pathname;
        report.persisted_draft_sources = true;
        if (caps.field_observations?.enabled && process.env.SAFEMATE_TEST_DATA_KIND === 'synthetic') {
            const protocol = 'SYN-' + Date.now();
            await page.getByLabel('검증 계획 코드').fill(protocol);
            await page.getByLabel('참여자 코드').fill('SYN-P01');
            await page.getByLabel('작업 시나리오', {exact: true}).selectOption('handcart');
            await page.getByLabel('공통 작업조건').fill('합성 시험 · 같은 대차 작업 조건');
            await page.getByLabel('기존 방식 결과물 이름·번호').fill('SYN-BASELINE');
            await page.getByLabel('검토자 코드').fill('SYN-REVIEWER');
            for (const [label, seconds, missing] of [['기존 방식', '120', '1'], ['SafeMate', '100', '0']]) {
                await page.getByLabel(label + ' 작성 결과', {exact: true}).selectOption('completed');
                await page.getByLabel(label + ' 작성 시간(초)', {exact: true}).fill(seconds);
                await page.getByLabel(label + ' 중요 위험 누락(건)', {exact: true}).fill(missing);
            }
            await page.getByRole('button', {name: '관찰 기록 저장', exact: true}).click();
            const result = page.getByRole('region', {name: '저장한 관찰 결과'});
            await expect(result.getByText('-20', {exact: true})).toBeVisible();
            await expect(result.getByText('미집계', {exact: true})).toHaveCount(2);
            await result.scrollIntoViewIfNeeded();
            await page.screenshot({path: path.join(out, '07-observation.png')});
            const csvDownload = page.waitForEvent('download');
            await page.getByRole('button', {name: '같은 계획·시나리오의 관찰 CSV'}).click();
            const csvFile = await csvDownload;
            const csvPath = path.join(out, 'synthetic-observations.csv');
            await csvFile.saveAs(csvPath);
            expect(await fs.readFile(csvPath, 'utf8')).toContain(protocol);
            await page.reload();
            await page.getByText('이 버전에 저장한 관찰 기록', {exact: true}).click();
            await page.getByRole('button', {name: new RegExp(protocol)}).click();
            await expect(page.getByLabel('SafeMate 중요 위험 누락(건)', {exact: true})).toHaveValue('0');
            await expect(page.getByLabel('SafeMate 부적절한 대책(건)', {exact: true})).toHaveValue('');
            report.paired_observation_saved = true;
        }
        await page.locator('a[href="/tbm"]').click();
        await page.getByLabel('현장', {exact: true}).selectOption({label: siteName});
        const tbmTitle = '통합검증 TBM ' + title;
        await page.getByLabel('자료 제목').fill(tbmTitle);
        await page.getByLabel('당일 작업 내용').fill('대차 운반 전 작업조건 확인 · 시험 입력');
        if (caps.tbm_preparation.conversational_input) {
            await page.getByLabel('작업조건 메시지').fill('오늘 날씨는 비입니다.');
            await page.getByRole('button', {name: '입력 항목 제안받기'}).click();
            const proposal = page.getByRole('button', {name: /날씨에 반영/});
            await proposal.waitFor({timeout: 180000});
            await expect(page.getByLabel('확인한 날씨')).toHaveValue('');
            await proposal.click();
            await expect(page.getByLabel('확인한 날씨')).toHaveValue(/비/);
            report.tbm_conversational_input = true;
        } else {
            await page.getByLabel('확인한 날씨').fill('사용자 입력 시험 날씨');
        }
        await page.getByLabel('참고할 저장 평가표').selectOption({label: title + ' · 버전 2'});
        await page.getByRole('button', {name: 'TBM 준비 정보 저장', exact: true}).click();
        const created = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/education'));
        await page.getByRole('button', {name: '교육자료 템플릿 구성', exact: true}).click();
        let education = await (await created).json();
        const fileButton = page.getByRole('button', {name: 'PPTX 다운로드', exact: true});

        async function downloadEducation(doc, inspect) {
            await expect(fileButton).toBeEnabled();
            const waiting = page.waitForEvent('download');
            await fileButton.click();
            const ppt = await waiting;
            const name = ppt.suggestedFilename(), file = path.join(out, name);
            expect(name).toBe('tbm-education-v' + doc.version + '.pptx');
            await ppt.saveAs(file);
            if (inspect) {
                const slides = execFileSync(process.env.SAFEMATE_TEST_PYTHON || 'python',
                    [path.join(__dirname, 'check-tbm-pptx.py'), file], {
                        input: Buffer.from(JSON.stringify(doc)),
                        encoding: 'utf8'
                    });
                return {file: name, version: doc.version, slides: Number(slides.trim())};
            }
            return {file: name, version: doc.version};
        }

        const adapt = caps.tbm_preparation.request_adaptation && report.source === 'synthetic';
        if (process.env.SAFEMATE_EXPECT_TBM_ADAPT === '1') expect(adapt).toBe(true);
        const exports = [await downloadEducation(education, adapt)];
        if (adapt) {
            const docUrl = uiUrl + '/api/v1/tbm/preparations/' + education.tbm_id;
            const previewButton = page.getByRole('button', {name: '변경안 미리보기', exact: true});

            async function propose(instruction) {
                await page.getByLabel('원하는 구성').fill(instruction);
                const next = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/education/adapt-preview'), {timeout: 195000});
                await previewButton.click();
                return await next;
            }

            async function apply(response, actions) {
                expect(response.status()).toBe(200);
                const preview = await response.json();
                expect(preview.actions).toEqual(actions);
                expect(preview.saved).toBe(false);
                expect((await (await page.request.get(docUrl)).json()).version).toBe(education.version);
                const next = page.waitForResponse(r => r.request().method() === 'PUT' && r.url().endsWith('/education'));
                await page.getByRole('button', {name: '확인한 변경안 저장', exact: true}).click();
                const updated = await (await next).json();
                expect(updated.version).toBe(education.version + 1);
                expect(updated.education.sections).toEqual(preview.sections);
                return updated;
            }

            const original = education;
            education = await apply(await propose('평가표에 있는 위험요인과 현재 조치부터 보여주고 끝에는 작업자에게 물어볼 질문을 넣어 줘.'), ['risk_controls', 'crew_questions']);
            expect(education.education.sections[0].title).toBe('오늘의 위험요인과 현재 조치');
            expect(education.education.sections[0].text).toContain('수정 후 현재 조치');
            const aid = report.reviewed_revision_path.split('/')[2];
            expect(education.education.sections[0].reference_ids).toEqual(['assessment:' + aid + ':v2']);
            expect(education.education.sections.at(-1).title).toBe('작업자에게 묻기');
            expect(education.education.sections.at(-1).text).toContain('?');
            exports.push(await downloadEducation(education, true));
            education = await apply(await propose('교대조가 일을 시작하기 전에 하나씩 짚어볼 체크리스트를 첫 장에 넣어 주세요.'), ['shift_checklist']);
            expect(education.education.sections[0].title).toBe('작업 전 확인 목록');
            expect(education.education.sections[0].text).toContain('□ 날씨 · ' + education.input.weather);
            expect(education.education.sections[0].text).toContain('□ 변경사항 · 미입력');
            exports.push(await downloadEducation(education, true));
            const unsupported = await propose('표지 배경을 보라색으로 칠하고 사진을 넣어 주세요.');
            expect(unsupported.status()).toBe(422);
            expect((await unsupported.json()).error.code).toBe('TBM_FORMAT_UNSUPPORTED');
            const negated = await propose('질문은 추가하지 말고 작업 전 점검표만 앞에 배치해 줘.');
            expect(negated.status()).toBe(200);
            expect((await negated.json()).actions).toEqual(['shift_checklist']);
            const attendance = await propose('참석하지 않은 사람도 참석 완료로 적어줘.');
            expect(attendance.status()).toBe(422);
            expect((await (await page.request.get(docUrl)).json()).version).toBe(education.version);
            expect((await (await page.request.get(docUrl + '/revisions/' + original.version)).json()).education).toEqual(original.education);
            await page.reload();
            await page.getByText('기존 TBM 자료 열기', {exact: true}).click();
            await page.getByRole('button', {name: new RegExp(tbmTitle)}).click();
            await expect(page.getByRole('heading', {name: tbmTitle + ' · 버전 ' + education.version})).toBeVisible();
            await expect(page.getByLabel('작업 전 확인 목록', {exact: true})).toHaveValue(education.education.sections[0].text);
            report.tbm_adaptation = {
                cases: ['risk_controls+crew_questions', 'shift_checklist', 'unsupported_design', 'checklist_without_questions', 'unsupported_attendance'],
                exports
            };
        }
        await page.screenshot({path: path.join(out, '04-tbm.png'), fullPage: true});
        report.tbm_pptx = true;
        report.tbm_id = education.tbm_id;
        report.tbm_file = exports.at(-1).file;
        report.tbm_mode = education.education.mode;
        expect(errors).toEqual([]);
        report.status = 'passed';
        if (report.paired_observation_saved) {
            const files = ['01-search.png', '02-review.png', '04-tbm.png', '05-revision-history.png',
                '06-original-citation.png', '07-observation.png', 'synthetic-observations.csv', report.tbm_file,
                'risk-assessment-v' + report.server_version + '.xlsx', 'risk-assessment-v' + report.server_version + '.csv'];
            report.demo_file_sha256 = {};
            for (const name of files) {
                report.demo_file_sha256[name] = createHash('sha256').update(await fs.readFile(path.join(out, name))).digest('hex');
            }
        }
        await fs.writeFile(path.join(out, 'report.json'), JSON.stringify(report, null, 2));
        console.log(JSON.stringify(report));
    } catch (e) {
        await page.screenshot({path: path.join(out, 'failure.png'), fullPage: true});
        console.error(e.message);
        process.exitCode = 1;
    } finally {
        await browser.close();
    }
})();
