// Installed Playwright is read-only. All outputs remain below tbm/tests/.runtime.
const path=require('node:path'),fs=require('node:fs');
const {chromium}=require(path.resolve(process.argv[2]));
const output=path.resolve(__dirname,'.runtime');
fs.mkdirSync(output,{recursive:true});
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome',downloadsPath:output});
 try{
  const page=await browser.newPage({viewport:{width:1280,height:900}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const origin='http://127.0.0.1:8056';
  await page.goto(origin);
  await page.getByRole('button',{name:'AI 초안 생성',exact:true}).click();
  await page.waitForURL('**/assessment/draft');
  await page.getByRole('button',{name:'원본·AI 제안 비교',exact:true}).click();
  await page.getByText('원본 현재 조치',{exact:true}).waitFor();
  await page.getByText('AI 추가 대책',{exact:true}).waitFor();
  await page.getByRole('heading',{name:'근거 부족 · 추가 확인 필요'}).waitFor();
  await page.screenshot({path:path.join(output,'source-review.png')});
  await page.getByRole('button',{name:'비교창 닫기'}).click();
  await page.getByRole('link',{name:'기존 TBM 메뉴'}).click();
  await page.waitForURL('**/tbm/');
  await page.getByText(/연결됨/).waitFor();
  await page.locator('#message').fill('지게차 운반');
  await page.locator('#work').fill('지게차 운반');
  await page.locator('#confirmed').check();
  await page.locator('#date').fill('2026-11-16');
  await page.locator('#search').click();
  await page.locator('.reference:not([disabled])').first().check();
  await page.locator('#preview').click();
  await page.getByRole('heading',{name:/원본 참고자료/}).waitFor();
  await page.getByRole('heading',{name:'AI 선택 항목 · 원문을 선택한 제안'}).waitFor();
  await page.locator('#review').fill('진행자가 검토한 합성 교육 내용');
  await page.locator('#reviewed').check();
  await page.locator('#save').click();
  await page.getByText(/저장 완료 · 버전 1/).waitFor();
  const downloadPromise=page.waitForEvent('download');await page.locator('#download').click();
  const download=await downloadPromise;await download.saveAs(path.join(output,'synthetic-integrated.pptx'));
  await page.screenshot({path:path.join(output,'tbm-integrated.png'),fullPage:true});
  await page.getByRole('button',{name:'다시 열기',exact:true}).first().click();
  await page.getByText(/저장본 불러옴 · 버전 1/).waitFor();
  if(await page.locator('#review').inputValue()!=='진행자가 검토한 합성 교육 내용')throw Error('saved review lost');
  await page.locator('#message').fill('선반 정리');
  await page.locator('#work').fill('선반 정리');
  await page.locator('#confirmed').check();
  // Stub only the ready-dialogue response to reach the no-equipment UI branch.
  await page.route('**/tbm/api/intake',route=>route.fulfill({json:{turn_id:'00000000-0000-0000-0000-000000000001',status:'ready',work_text:'선반 정리',answers:[]}}));
  await page.locator('#classify').click();await page.locator('#confirmed').check();await page.locator('#search').click();
  await page.getByText(/작업별 자율점검 자료는 아직 없습니다/).waitFor();
  await page.setViewportSize({width:390,height:844});
  await page.screenshot({path:path.join(output,'tbm-mobile.png'),fullPage:true});
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
  if(overflow)throw Error('mobile overflow');
  if(errors.length)throw Error(errors.join('; '));
  console.log(JSON.stringify({review:true,navigation:true,preview:true,save:true,download:true,reopen:true,missingEvidence:true,mobile:true,pageErrors:errors}));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
