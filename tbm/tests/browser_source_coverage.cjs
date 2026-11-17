const {createRequire}=require('node:module');
const path=require('node:path'),fs=require('node:fs/promises'),crypto=require('node:crypto');
async function main(){
 const [front,folder]=process.argv.slice(2),output=path.resolve(folder);
 const {chromium,expect}=createRequire(path.resolve(front,'package.json'))('@playwright/test');
 await fs.mkdir(output,{recursive:true});
 const origin='https://desktop-dvrjegp.tailf0cb1c.ts.net:8443';
 const scenarios=[
  {key:'rack',ref:'coverage-rack',work:'실내 물류창고의 랙과 선반에서 재고 상자를 정리하고 적재합니다. 화물 중량과 랙의 최대 적재 하중은 작업 전에 확인할 예정입니다.'},
  {key:'dock',ref:'coverage-dock',work:'물류창고 도크에서 트럭에 상자를 상차하고 하차합니다. 상하역 중에는 차량이 움직이지 않도록 통제할 계획이며 주변 작업자와 동선을 확인합니다.'},
  {key:'lift',ref:'coverage-cargo-lift',work:'실내 물류창고의 화물승강기로 박스를 위층으로 운반합니다. 화물 중량과 승강기의 적재하중은 운행 전에 확인할 예정입니다.'},
  {key:'battery',ref:'coverage-battery',work:'실내 물류창고에서 BPM16N 전동 팔레트 트럭의 배터리를 충전합니다. 사용 배터리에 적합한 충전기인지와 충전구역 환기장치 작동 여부를 작업 전에 확인할 예정입니다.'}
 ];
 const report={origin,real_model:true,completed:false,results:[],errors:[]};
 const requested=process.env.TBM_TEST_CASES?process.env.TBM_TEST_CASES.split(','):scenarios.map(x=>x.key);
 if(requested.some(key=>!scenarios.some(x=>x.key===key)))throw Error('Unknown coverage test case');
 report.requested_cases=requested;
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({acceptDownloads:true});page.setDefaultTimeout(20000);
 page.on('pageerror',e=>report.errors.push(e.message));
 const progress=async(stage,key)=>{report.stage=stage;report.current=key;await fs.writeFile(path.join(output,'progress.json'),JSON.stringify(report,null,2));console.log(stage,key);};
 try{
  for(const item of scenarios.filter(x=>requested.includes(x.key))){
   const started=Date.now();await progress('intake',item.key);
   await page.goto(origin);await expect(page.locator('#status')).toContainText('문서 10건 / 발췌 33건');
   await page.locator('#message').fill(item.work);
   let pending=page.waitForResponse(r=>r.url()===origin+'/api/intake',{timeout:300000});await page.locator('#classify').click();
   let response=await pending;expect(response.status()).toBe(200);const turn=await response.json();expect(turn.status).toBe('ready');
   await page.locator('#confirmed').check();
   pending=page.waitForResponse(r=>r.url()===origin+'/api/search');await page.locator('#search').click();response=await pending;
   expect(response.status()).toBe(200);const search=await response.json();expect(search.results.some(r=>r.id===item.ref)).toBe(true);
   const chosen=search.results.find(r=>r.id===item.ref);
   await page.locator('.reference[value="'+item.ref+'"]').check();
   await page.locator('#title').fill('[합성 보완검증] '+item.key+' '+crypto.randomUUID().slice(0,8));
   await page.locator('#date').fill('2026-11-17');await expect(page.locator('#preview')).toBeEnabled();
   await progress('real_generation',item.key);
   pending=page.waitForResponse(r=>r.url()===origin+'/api/preview',{timeout:600000});await page.locator('#preview').click();response=await pending;
   const preview=await response.json();if(response.status()!==200){report.failure={status:response.status(),detail:preview};throw Error(item.key+' generation failed: '+JSON.stringify(preview));}
   expect(preview.education_ready).toBe(true);expect(preview.lesson.version).toBe('tbm-rag-composition-v14-source-coverage');
   for(const card of preview.lesson.cards){expect(card.reference_id).toBe(item.ref);expect(chosen.text).toContain(card.method);}
   await progress('save_export',item.key);await page.locator('#reviewed').check();
   pending=page.waitForResponse(r=>r.url()===origin+'/api/documents'&&r.request().method()==='POST');await page.locator('#save').click();response=await pending;expect(response.status()).toBe(200);const saved=await response.json();
   const reread=await page.request.get(origin+'/api/documents/'+saved.tbm_id);expect(reread.status()).toBe(200);const stored=await reread.json();
   expect(stored.input.work_text).toContain(item.work);expect(stored.lesson).toEqual(preview.lesson);expect(stored.references.find(r=>r.id===item.ref).text).toBe(chosen.text);
   const waiting=page.waitForEvent('download');await page.locator('#download').click();const download=await waiting;
   const file=path.join(output,item.key+'.pptx');await download.saveAs(file);expect(await download.failure()).toBeNull();
   await fs.writeFile(path.join(output,item.key+'-document.json'),JSON.stringify(stored,null,2));
   report.results.push({key:item.key,reference_id:item.ref,search_status:200,generation_status:200,stored_id:saved.tbm_id,version:saved.version,cards:stored.lesson.cards.length,sha256:crypto.createHash('sha256').update(await fs.readFile(file)).digest('hex'),elapsed_seconds:(Date.now()-started)/1000});
   await progress('scenario_passed',item.key);
  }
  expect(report.errors).toEqual([]);report.completed=true;report.stage='complete';
 }finally{
  if(!report.completed)await page.screenshot({path:path.join(output,'failure.png')}).catch(()=>{});
  await fs.writeFile(path.join(output,'verification.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));await browser.close();
 }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
