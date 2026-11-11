const {chromium,expect} = require('@playwright/test');

(async () => {
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    const page = await browser.newPage();
    await page.route('**/api/v1/capabilities', route => route.fulfill({json:{storage:'synthetic'}}));
    await page.route('**/ready', route => route.fulfill({json:{status:'ready'}}));
    await page.route('**/api/v1/sites?**', route => route.fulfill({json:{items:[{site_id:'s',name:'시험 현장'}]}}));
    const base = process.env.SAFEMATE_UI_URL || 'http://127.0.0.1:5173';
    await page.goto(base + '/assessment/new');
    await page.getByLabel('작업명',{exact:true}).fill('직접 입력');
    await page.getByRole('button',{name:'위험요인 직접 작성'}).click();
    await expect(page.getByLabel('위험요인',{exact:true})).toHaveValue('');
    const risks = ['첫 항목','둘째 항목'].map(hazard=>({hazard,measures:[]}));
    const review = {items:risks.map((r,i)=>({risk_index:i,proposed_reduction_measures:[r.hazard+' 대책'],evidence:[]}))};
    const payload = {site_id:'s',title:'검증',document_state:'draft',tasks:[{name:'검증',risk_items:risks}]};
    // Seed the same React Router entry that the assessment-preview response supplies.
    await page.evaluate(usr=>history.replaceState({...history.state,usr},''), {review,payload});
    await page.reload();
    await page.getByRole('button',{name:'현재 위험요인 제외'}).click();
    await page.getByText('AI 제안·참고 근거 보기').click();
    await expect(page.getByText('AI 제안 대책: 둘째 항목 대책')).toBeVisible();
    await expect(page.getByText('AI 제안 대책: 첫 항목 대책')).toHaveCount(0);
    await page.getByRole('button',{name:'최종 검토'}).click();
    await page.getByRole('button',{name:'내용 수정'}).click();
    await page.getByText('AI 제안·참고 근거 보기').click();
    await expect(page.getByText('AI 제안 대책: 둘째 항목 대책')).toBeVisible();
    console.log('Manual entry and surviving evidence after exclusion: passed.');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
