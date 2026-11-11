// Exercise the observer's tab on the synthetic E5 stack created by the live browser test.
const {chromium,expect}=require('@playwright/test');
const fs=require('node:fs/promises');
const path=require('node:path');

(async()=>{
  if(process.env.SAFEMATE_TEST_DATA_KIND!=='synthetic')throw Error('Use a synthetic test workspace.');
  const base=process.env.SAFEMATE_UI_URL;
  if(!base)throw Error('Set SAFEMATE_UI_URL.');
  const out=path.resolve(__dirname,'../../output',process.env.SAFEMATE_TEST_OUTPUT||'field-e5-browser');
  const report=JSON.parse(await fs.readFile(path.join(out,'report.json'),'utf8'));
  if(report.source!=='synthetic'||!report.paired_observation_saved)throw Error('Run the synthetic live workflow first.');
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try {
    const page=await browser.newPage({viewport:{width:390,height:844}});
    await page.goto(base+'/observations/new');
    await page.getByLabel('검증 계획 코드').fill('SYN-TIMER-'+Date.now());
    await page.getByLabel('참여자 코드').fill('SYN-TIMER');
    await page.getByLabel('작업 시나리오',{exact:true}).selectOption('handcart');
    await page.getByLabel('공통 작업조건').fill('합성 시험 · 시작 시 평가표 미선택');
    await page.getByRole('button',{name:'기존 방식 시간 측정 시작'}).click();
    await expect(page.getByRole('button',{name:'관찰 기록 저장'})).toBeDisabled();
    await page.getByRole('button',{name:'기존 방식 시간 측정 종료'}).click();
    const measured=Number(await page.getByLabel('기존 방식 작성 시간(초)',{exact:true}).inputValue());
    expect(measured).toBeGreaterThan(0);
    await page.getByLabel('기존 방식 작성 결과',{exact:true}).selectOption('stopped');
    await page.getByLabel('저장본 검색어').fill(report.saved_title);
    await page.getByRole('button',{name:'저장본 찾기',exact:true}).click();
    await page.getByRole('button',{name:report.saved_title+' · 버전 2 선택',exact:true}).click();
    expect(Number(await page.getByLabel('기존 방식 작성 시간(초)',{exact:true}).inputValue())).toBe(measured);
    await page.getByRole('button',{name:'관찰 기록 저장',exact:true}).click();
    await expect(page.getByRole('region',{name:'저장한 관찰 결과'}).getByText('미집계',{exact:true})).toHaveCount(4);
    console.log('Observer workflow passed: start before choosing a result, time, attach saved version and keep incomplete measures unscored.');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
