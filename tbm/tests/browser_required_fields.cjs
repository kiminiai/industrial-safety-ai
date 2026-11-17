const {createRequire}=require('node:module');
const path=require('node:path'),fs=require('node:fs/promises');
(async()=>{
 const [front,output]=process.argv.slice(2);const {chromium,expect}=createRequire(path.resolve(front,'package.json'))('@playwright/test');
 await fs.mkdir(output,{recursive:true});const browser=await chromium.launch({channel:'chrome',headless:true});
 const base='https://desktop-dvrjegp.tailf0cb1c.ts.net:8443',reports=[];
 try{
  for(const width of [1100,390]){
   const page=await browser.newPage({viewport:{width,height:850}});let previews=0;page.on('request',r=>{if(new URL(r.url()).pathname==='/api/preview')previews++;});
   await page.goto(base);await expect(page.locator('#status')).toContainText('연결됨');
   await page.locator('#work').fill('물류창고에서 지게차로 팔레트를 운반합니다.');await page.locator('#confirmed').check();await page.locator('#search').click();
   await page.locator('.reference:not(:disabled)').first().check();const selected=await page.locator('.reference:checked').inputValue();
   await page.locator('#date').fill('');await page.locator('#preview').click();
   await expect(page.locator('#date')).toBeFocused();await expect(page.locator('#date-error')).toContainText('작업 날짜');
   await page.waitForTimeout(900); // Catch the delayed second smooth-scroll that originally pulled the user back down.
   const position=await page.locator('#date').evaluate(e=>({top:e.getBoundingClientRect().top,bottom:e.getBoundingClientRect().bottom,height:innerHeight,focused:document.activeElement===e}));
   expect(position.focused).toBe(true);expect(position.top).toBeGreaterThanOrEqual(0);expect(position.bottom).toBeLessThan(position.height);expect(previews).toBe(0);
   await page.screenshot({path:path.join(output,'date-error-'+width+'.png')});
   await page.locator('#date').fill('2026-11-17');await expect(page.locator('#date-error')).toBeEmpty();await expect(page.locator('#date')).not.toHaveAttribute('aria-invalid','true');
   expect(await page.locator('.reference:checked').inputValue()).toBe(selected);
   await page.locator('#title').fill('');await page.locator('#preview').click();await expect(page.locator('#title')).toBeFocused();await expect(page.locator('#title-error')).toContainText('제목');expect(previews).toBe(0);
   await page.locator('#title').fill('스크롤 검증');await expect(page.locator('#title-error')).toBeEmpty();
   await page.route(base+'/api/preview',r=>r.fulfill({status:503,json:{detail:'합성 서버 오류 시험'}}));
   await page.locator('#preview').click();await expect(page.locator('#preview-feedback')).toContainText('합성 서버 오류 시험');await expect(page.locator('#preview')).toBeEnabled();expect(previews).toBe(1);
   reports.push({width,missing_date_stays_visible:true,missing_title_focused:true,invalid_input_sent_no_preview_request:true,selection_preserved:true,generic_error_recovery:true});await page.close();
  }
 }finally{await browser.close();}
 await fs.writeFile(path.join(output,'report.json'),JSON.stringify(reports,null,2));console.log(JSON.stringify(reports));
})().catch(e=>{console.error(e.message);process.exitCode=1;});
