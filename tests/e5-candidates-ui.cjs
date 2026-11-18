// Actual browser/UI, explicitly synthetic API responses. NOT actual E5 inference.
const {chromium, expect} = require('@playwright/test');
const fs = require('node:fs/promises'), path = require('node:path');
(async () => {
    const out = path.resolve(__dirname, '../../output/e5-ui-contract-1111');
    await fs.mkdir(out, {recursive: true});
    const browser = await chromium.launch({channel: 'chrome', headless: true});
    const page = await browser.newPage({viewport: {width: 1280, height: 900}});
    let draftBody = null, legacySearches = 0, searches = 0, fail = false;

    function doc(i) {
        return {
            document_id: 'DOC-' + String(i).padStart(5, '0'), citation_chunk_id: 'chk_' + i,
            evidence: {
                chunk_id: 'chk_' + i,
                text: '문서 ' + i + ' 자체 안전조치',
                source_name: 'synthetic.xlsx',
                management_id: 'SYN-' + i,
                source_row: i + 1
            },
            metadata: {risk_factor: '가상 충돌', current_measure: '문서 ' + i + ' 조치'}, source_ids: ['SYN-' + i],
            source_records: [{source_row: i + 1, source_id: 'SYN-' + i, chunk_id: 'chk_' + i}], source_count: 1
        };
    }

    const candidate = {
        ...doc(1),
        candidate_id: 'synthetic-candidate',
        risk_factor: '가상 충돌',
        supporting_documents: Array.from({length: 12}, (_, i) => doc(i + 1)),
        group_source_count: 12
    };
    await page.route('**/api/v1/**', async route => {
        const req = route.request(), u = new URL(req.url());
        let body = {};
        if (u.pathname.endsWith('/capabilities')) body = {
            storage: 'synthetic',
            search_connected: true,
            model_connected: true,
            risk_candidates: {enabled: true}
        };
        else if (u.pathname.endsWith('/sites')) body = {items: [{site_id: 's1', name: '가상 현장'}]};
        else if (u.pathname.endsWith('/search/risk-candidates')) {
            searches++;
            expect(req.method()).toBe('POST');
            expect(req.postDataJSON().query).toContain('대차');
            if (fail) {
                await route.fulfill({status: 503, json: {error: {code: 'SEARCH_FAILED', message: '합성 검색 실패'}}});
                return;
            }
            body = {items: [candidate], notice: '합성 E5 후보 응답: 실제 추론 검증 아님'};
        } else if (u.pathname.endsWith('/search')) {
            legacySearches++;
            body = {items: []};
        } else if (u.pathname.endsWith('/drafts')) {
            draftBody = req.postDataJSON();
            body = {run_id: 'synthetic-run', data: {candidates: []}, notice: '합성 초안'};
        }
        await route.fulfill({status: 200, json: body});
    });
    await page.route('**/ready', r => r.fulfill({status: 200, json: {status: 'ready'}}));
    try {
        await page.goto(process.env.SAFEMATE_UI_URL || 'http://127.0.0.1:5173');
        await page.getByRole('button', {name: '작성 시작'}).click();
        await page.getByLabel('작업명', {exact: true}).fill('대차 운반');
        await page.getByLabel('작업 내용', {exact: true}).fill('합성 시험 입력');
        await page.getByRole('button', {name: '위험요인 검색', exact: true}).click();
        await page.getByLabel('후보 1 대표 근거 선택').check();
        await page.getByText('보조 문서 11개 보기 · 조치는 문서별 확인').click();
        await page.getByLabel('보조 근거 DOC-00002', {exact: true}).check();
        await expect(page.getByText('문서 2 자체 안전조치', {exact: true})).toBeVisible();
        await page.getByRole('button', {name: '선택한 근거로 AI 초안 생성', exact: true}).click();
        await expect(page.getByText('합성 초안', {exact: true})).toBeVisible();
        expect(draftBody.chunk_ids).toEqual(['chk_1', 'chk_2']);
        for (let i = 3; i <= 10; i++) await page.getByLabel('보조 근거 DOC-' + String(i).padStart(5, '0'), {exact: true}).check();
        await expect(page.getByLabel('보조 근거 DOC-00011', {exact: true})).toBeDisabled();
        await page.screenshot({path: path.join(out, 'desktop.png'), fullPage: true});
        await page.setViewportSize({width: 390, height: 844});
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await page.screenshot({path: path.join(out, 'mobile.png'), fullPage: true});
        fail = true;
        await page.getByRole('button', {name: '위험요인 검색', exact: true}).click();
        await expect(page.getByRole('alert')).toBeVisible();
        expect(legacySearches).toBe(0);
        expect(searches).toBe(2);
        await fs.writeFile(path.join(out, 'report.json'), JSON.stringify({
            status: 'passed',
            actual_frontend: true,
            synthetic_api: true,
            actual_e5_inference: false,
            explicit_support_selection: true,
            max10: true,
            no_silent_fallback: true,
            mobile_no_overflow: true
        }, null, 2));
        console.log('E5 UI contract: passed; synthetic API, actual Chrome; no E5 inference claim');
    } catch (e) {
        await page.screenshot({path: path.join(out, 'failure.png'), fullPage: true});
        throw e;
    } finally {
        await browser.close();
    }
})().catch(e => {
    console.error(e.message);
    process.exitCode = 1;
});
