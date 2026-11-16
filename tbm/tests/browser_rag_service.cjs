const {createRequire}=require('node:module');
const path=require('node:path');const fs=require('node:fs/promises');
async function main(){
 const {chromium,expect}=createRequire(path.resolve(process.argv[2],'package.json'))('@playwright/test');
 const output=path.resolve('tbm/tests/.runtime/rag-browser-'+Date.now());await fs.mkdir(output,{recursive:true});
 const browser=await chromium.launch({channel:'chrome',headless:true});const page=await browser.newPage({acceptDownloads:true});page.setDefaultTimeout(240000);
 const report={origin:'http://127.0.0.1:8057',mock:false,results:[],errors:[]};page.on('pageerror',e=>report.errors.push(e.message));
 try{
  for(const c of [
   {name:'손수레',equipment:'손수레를 사용합니다.',method:'상자를 손수레에 싣고 입고장에서 보관구역으로 밀어서 운반합니다.',key:'handcart_transport'},
   {name:'수작업',equipment:'별도 장비 없이 수작업입니다.',method:'상자를 손으로 들어 입고장에서 보관구역으로 옮깁니다.',key:'manual_carry'}]){
   await page.goto(report.origin+'/tbm/');await expect(page.locator('#status')).toContainText('연결됨');
   await page.locator('#message').fill('물류 이동');let wait=page.waitForResponse(r=>r.url().endsWith('/api/intake'));await page.locator('#classify').click();let response=await wait;expect(response.status()).toBe(200);let turn=await response.json();
   const answers={equipment:c.equipment,method:c.method,surroundings:'실내 물류창고이며 통로에 다른 작업자가 지나다닙니다.'};
   const dialogue=[];
   while(turn.status==='asking'){
    expect(dialogue.length).toBeLessThan(5);const answer=answers[turn.field];expect(answer).toBeTruthy();
    await page.locator('#intake-answer').fill(answer);wait=page.waitForResponse(r=>r.url().endsWith('/api/intake'));await page.locator('#intake-send').click();response=await wait;expect(response.status()).toBe(200);dialogue.push({question:turn.question,answer});turn=await response.json();
   }
   await page.locator('#title').fill('물류 이동 · '+c.name+' · 서비스 브라우저 시험');await page.locator('#date').fill('2026-11-17');await page.locator('#confirmed').check();
   wait=page.waitForResponse(r=>r.url().endsWith('/api/search'));await page.locator('#search').click();const search=await(await wait).json();expect(search.insufficient).toBe(false);expect(search.results.some(r=>r.tag==='지게차')).toBe(false);
   for(const input of await page.locator('.reference:not(:disabled)').all())await input.check();
   wait=page.waitForResponse(r=>r.url().endsWith('/api/preview'));await page.locator('#preview').click();response=await wait;expect(response.status()).toBe(200);const preview=await response.json();expect(preview.education_ready).toBe(true);expect(preview.lesson.generation).toBe('llm_grounded_composition');
   expect(preview.visual_assets[0].key).toBe(c.key);const img=page.locator('#source-review figure img').first();await expect(img).toBeVisible();await expect.poll(()=>img.evaluate(e=>e.complete&&e.naturalWidth)).toBe(1200);
   await img.screenshot({path:path.join(output,c.name+'-도식.png')});
   await page.locator('#reviewed').check();wait=page.waitForResponse(r=>r.url().endsWith('/api/documents')&&r.request().method()==='POST');await page.locator('#save').click();response=await wait;expect(response.status()).toBe(200);const saved=await response.json();await expect(page.locator('#saved')).toContainText('저장 완료');
   wait=page.waitForEvent('download');await page.locator('#download').click();const download=await wait;await download.saveAs(path.join(output,c.name+'-서비스출력.pptx'));expect(await download.failure()).toBeNull();
   report.results.push({name:c.name,passed:true,dialogue,document_id:saved.tbm_id,image:c.key,download:c.name+'-서비스출력.pptx'});
  }
  expect(report.errors).toEqual([]);report.completed=true;
 }finally{await fs.writeFile(path.join(output,'report.json'),JSON.stringify(report,null,2));await browser.close();}
 console.log(JSON.stringify({output,report},null,2));
}
main().catch(e=>{console.error(e);process.exitCode=1;});
